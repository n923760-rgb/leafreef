"""Chromium acceptance on synthetic local data only; never accesses the live store."""
from io import BytesIO
import json
import os
import re
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import parse_qs, urlsplit

import httpx
from PIL import Image
from playwright.sync_api import sync_playwright, expect

AXE_PATH = Path(__file__).resolve().parent.parent / "tests" / "vendor" / "axe.min.js"

ADMIN_A11Y_AUDIT = """() => {
  const issues = [];
  const visible = el => {
    if (!el.getClientRects().length) return false;
    if (el.closest('[hidden]')) return false;
    const closedDetails = el.closest('details:not([open])');
    if (closedDetails && !el.closest('summary')) return false;
    const style = getComputedStyle(el);
    return style.visibility !== 'hidden' && style.display !== 'none';
  };
  const accessibleText = el => {
    const aria = (el.getAttribute('aria-label') || '').trim();
    if (aria) return aria;
    const labelledBy = (el.getAttribute('aria-labelledby') || '').trim();
    if (labelledBy) {
      const text = labelledBy.split(' ').map(id => {
        const node = document.getElementById(id);
        return node ? (node.innerText || node.textContent || '') : '';
      }).join(' ').trim();
      if (text) return text;
    }
    const text = (el.innerText || '').trim();
    if (text) return text;
    const title = (el.getAttribute('title') || '').trim();
    if (title) return title;
    const img = el.querySelector('img[alt]');
    return img ? (img.alt || '').trim() : '';
  };
  document.querySelectorAll('input, select, textarea').forEach(el => {
    if (el.type === 'hidden' || !visible(el)) return;
    const labelled = (el.getAttribute('aria-label') || '').trim()
      || (el.getAttribute('aria-labelledby') || '').trim();
    const id = el.id;
    const labelFor = id && Array.from(document.querySelectorAll('label'))
      .some(label => label.htmlFor === id || label.getAttribute('for') === id);
    const wrapped = el.closest('label');
    const title = (el.getAttribute('title') || '').trim();
    if (!labelled && !labelFor && !wrapped && !title) {
      issues.push('unlabelled-control:' + (el.id || el.name || el.tagName));
    }
  });
  document.querySelectorAll('button, a[href], [role="button"], [role="tab"]').forEach(el => {
    if (!visible(el)) return;
    if (!accessibleText(el)) issues.push('unnamed-interactive:' + el.tagName + ':' + (el.id || el.className || ''));
  });
  document.querySelectorAll('img').forEach(img => {
    if (visible(img) && !img.hasAttribute('alt')) issues.push('img-missing-alt:' + (img.id || img.getAttribute('src') || ''));
  });
  const ids = new Map();
  document.querySelectorAll('[id]').forEach(el => ids.set(el.id, (ids.get(el.id) || 0) + 1));
  [...ids].filter(([, count]) => count > 1).forEach(([id]) => issues.push('duplicate-id:' + id));
  if (!Array.from(document.querySelectorAll('h1')).some(visible)) issues.push('no-visible-h1');
  document.querySelectorAll('[aria-hidden="true"]').forEach(el => {
    if (visible(el) && el.querySelector('a[href], button, input, select, textarea, [tabindex]:not([tabindex="-1"])')) {
      issues.push('aria-hidden-focusable:' + (el.id || el.className || ''));
    }
  });
  return [...new Set(issues)];
}"""




def choose_delivery_slot(page):
    """Confirm a bookable slot in the picker, as a customer would.

    Selecting a city loads delivery options asynchronously and pre-selects
    the first available window; submitting before that load finishes is
    rejected for a missing slot instead of reaching the checks below, so
    wait for the pressed window chip and click it before submitting.
    """
    window = page.locator(
        '#deliverySlotOptions button[data-delivery-window][aria-pressed="true"]')
    expect(window).to_have_count(1)
    window.click()
    expect(page.locator('#deliverySlotMessage')).to_contain_text('موعدك:')
    expect(page.locator('#deliverySlotSummary')).not_to_have_text('يُختار قبل الدفع')


def first_delivery_slot(api, zone_id):
    """First bookable slot from the public options API, as a customer sees."""
    options = api.get('/api/delivery-options', params={'zone_id': zone_id})
    options.raise_for_status()
    for day in options.json()['days']:
        for window in day['windows']:
            if window['status'] == 'available':
                return {'delivery_date': day['date'],
                        'delivery_window_start': window['start'],
                        'delivery_window_end': window['end']}
    raise AssertionError('No available delivery slot in the fixture schedule')


def check_csrf_retry(page, api, product_id):
    path = '/api/admin/products/' + product_id
    pattern = '**' + path
    token_requests = []

    def observe_token(request):
        if request.url.endswith('/api/admin/csrf'):
            token_requests.append(request.url)

    page.on('request', observe_token)
    try:
        page.evaluate("() => { const now = Date.now; window.restoreTestClock = () => { Date.now = now; }; Date.now = () => now() + 11 * 60 * 1000; }")
        # The page was already authenticated. After a long idle period a real
        # authenticated save must succeed with a refreshed token.
        page.evaluate("path => call(path, 'PUT', {description: 'اختبار بعد الانتظار'})", path)
        assert len(token_requests) == 1
        attempts = []

        def reject_token_once(route):
            attempts.append(route.request.headers.get('x-csrf-token'))
            if len(attempts) == 1:
                route.fulfill(status=403, headers={'X-Leafreef-CSRF-Error': 'token-required'},
                              json={'detail': 'رمز منتهي في المحاكاة'})
            else:
                route.continue_()

        page.route(pattern, reject_token_once)
        try:
            page.evaluate("path => call(path, 'PUT', {description: 'اختبار بعد تحديث الرمز'})", path)
        finally:
            page.unroute(pattern, reject_token_once)
        assert len(attempts) == 2 and all(attempts)
        assert len(token_requests) == 2
        saved = next(p for p in api.get('/api/admin/data').json()['products'] if p['id'] == product_id)
        assert saved['description'] == 'اختبار بعد تحديث الرمز'

        forbidden_attempts = []

        def reject_operation(route):
            forbidden_attempts.append(route.request.method)
            route.fulfill(status=403, json={'detail': 'عملية مرفوضة'})

        page.route(pattern, reject_operation)
        try:
            error = page.evaluate("""async path => {
              try { await call(path, 'PUT', {description: 'طلب مرفوض'}); }
              catch (error) { return error.message; }
            }""", path)
            assert error == 'عملية مرفوضة'
        finally:
            page.unroute(pattern, reject_operation)
        assert forbidden_attempts == ['PUT'] and len(token_requests) == 2
    finally:
        page.evaluate('() => { window.restoreTestClock(); delete window.restoreTestClock; }')
        page.remove_listener('request', observe_token)
    print('PASS: authenticated_browser_refresh_and_scoped_retry')


def record_lab_performance(browser, base):
    """Bounded cold-context observations, not a production Web Vitals certification."""
    samples = []
    for width in (390, 1280):
        context = browser.new_context(viewport={'width':width,'height':900}, reduced_motion='reduce')
        try:
            context.add_init_script("""(() => {
                const metrics = {lcp_ms:null,cls:null,session:0,first:null,last:null};
                window.__leafreefLab = metrics;
                const types = PerformanceObserver.supportedEntryTypes || [];
                if (types.includes('largest-contentful-paint')) {
                    new PerformanceObserver(list => {
                        for (const entry of list.getEntries()) metrics.lcp_ms = entry.startTime;
                    }).observe({type:'largest-contentful-paint',buffered:true});
                }
                if (types.includes('layout-shift')) {
                    metrics.cls = 0;
                    new PerformanceObserver(list => {
                        for (const entry of list.getEntries()) {
                            if (entry.hadRecentInput) continue;
                            if (metrics.first===null || entry.startTime-metrics.last>=1000 ||
                                entry.startTime-metrics.first>=5000) {
                                metrics.first=entry.startTime;metrics.session=0;
                            }
                            metrics.session+=entry.value;metrics.last=entry.startTime;
                            metrics.cls=Math.max(metrics.cls,metrics.session);
                        }
                    }).observe({type:'layout-shift',buffered:true});
                }
            })();""")
            page = context.new_page()
            page.goto(base, wait_until='load')
            assert page.evaluate("typeof window.__leafreefLab === 'object' && window.__leafreefLab !== null"), "Performance observers were not initialized"
            expect(page.locator('.product')).to_have_count(4)
            page.evaluate('document.fonts.ready')
            page.locator('#landingMedia img').evaluate('img=>img.decode()')
            # A fixed observation window, not a readiness wait or a timing gate.
            page.wait_for_timeout(1000)
            sample = page.evaluate("""() => {
                const nav = performance.getEntriesByType('navigation')[0];
                const resources = performance.getEntriesByType('resource');
                return {lcp_ms:window.__leafreefLab.lcp_ms, cls:window.__leafreefLab.cls,
                    dom_content_loaded_ms:nav.domContentLoadedEventEnd,
                    response_start_ms:nav.responseStart,
                    resource_count:resources.length,
                    resource_transfer_bytes:resources.reduce((n,e)=>n+e.transferSize,0)};
            }""")
            assert sample['resource_count'] > 0
            for key, value in sample.items():
                assert value is None or (isinstance(value, (int,float)) and value >= 0), key
            samples.append({'viewport_width':width, **sample})
        finally:
            context.close()
    shots = Path('browser-evidence')
    shots.mkdir(exist_ok=True)
    report = {'scope':'local synthetic Chromium; fresh context per viewport; no throttling',
              'observation':'until catalog, fonts and hero image are ready plus one second',
              'samples':samples, 'inp_ms':None,
              'limitations':['single sample per viewport','four synthetic products',
                             'not production or field data','no INP measurement']}
    (shots/'storefront-lab-performance.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n', encoding='utf-8')
    print('PASS: lab performance evidence recorded; no field Web Vitals claim')


def check_image_priorities(browser, base, catalog):
    desktop = '/media/' + 'd' * 32 + '.webp'
    mobile = '/media/' + 'e' * 32 + '.webp'
    product_path = '/media/' + 'f' * 32 + '.webp'
    banner_path = '/media/' + '9' * 32 + '.webp'
    preview = {**catalog, 'shop_active': False, 'contact_url': '',
               'categories': [{'id': 'image', 'name': 'خضار'}],
               'products': [{'id': 'photo', 'cat': 'image', 'name': 'بصل',
                             'enabled': True, 'unit': 'جم', 'weight': 150,
                             'price_halalas': 500, 'image': product_path}],
               'banners': [{'enabled': True, 'image': banner_path, 'title': 'عرض اختبار'}],
               'storefront': {'hero_images': {'desktop': desktop, 'mobile': mobile}}}
    image = BytesIO()
    Image.new('RGB', (120, 50), '#e8efe3').save(image, format='WEBP')
    for width, selected in ((390, mobile), (1280, desktop)):
        page = browser.new_page(viewport={'width': width, 'height': 760})
        requests = []
        def route_media(route):
            requests.append(urlsplit(route.request.url).path)
            route.fulfill(body=image.getvalue(), content_type='image/webp')
        try:
            page.route('**/api/catalog', lambda route: route.fulfill(json=preview))
            page.route('**/media/*.webp', route_media)
            page.goto(base)
            hero = page.locator('#landingMedia img')
            expect(hero).to_have_attribute('fetchpriority', 'high')
            assert urlsplit(hero.evaluate('async img=>{await img.decode();return img.currentSrc}')).path == selected
            assert [path for path in requests if path in (mobile, desktop)] == [selected]
            for selector in ('#categories .categoryThumb', '#storeBanners img'):
                photo = page.locator(selector)
                expect(photo).to_have_attribute('fetchpriority', 'low')
                expect(photo).to_have_attribute('loading', 'lazy')
            expect(page.locator('#productsGrid img')).to_have_attribute('loading', 'lazy')
        finally:
            page.close()
    print('PASS: mobile and desktop request only their chosen hero, with lazy secondary images')


def check_catalog_retry(browser, base, catalog):
    fixture = {**catalog, 'shop_active': False, 'contact_url': '', 'banners': [],
               'categories': [{'id': 'retry', 'name': 'خضار'}],
               'products': [{'id': 'retry-onion', 'cat': 'retry', 'name': 'بصل',
                             'enabled': True, 'unit': 'جم', 'weight': 150, 'price_halalas': 500}]}
    page = browser.new_page(viewport={'width': 320, 'height': 760}, reduced_motion='reduce')
    attempts = []
    def route_catalog(route):
        attempts.append(route.request.url)
        if len(attempts) <= 2:
            route.fulfill(status=503, body='')
        else:
            route.fulfill(json=fixture)
    try:
        page.route('**/api/catalog', route_catalog)
        page.goto(base)
        feedback = page.locator('#catalogLoadStatus')
        retry = page.get_by_role('button', name='إعادة المحاولة')
        search = page.locator('#search')
        grid = page.locator('#productsGrid')
        expect(feedback).to_have_text('تعذّر تحميل المنتجات.')
        expect(feedback).to_have_attribute('role', 'status')
        expect(search).to_be_disabled()
        expect(grid).to_have_attribute('aria-busy', 'false')
        assert retry.bounding_box()['height'] >= 44
        retry.press('Enter')
        expect(retry).to_be_focused()
        expect(feedback).to_have_text('تعذّر تحميل المنتجات.')
        retry.press('Enter')
        expect(page.locator('#catalogLoad')).to_be_hidden()
        expect(search).to_be_enabled()
        expect(search).to_be_focused()
        expect(grid.locator('.productName')).to_have_text('بصل')
        expect(grid).to_have_attribute('aria-busy', 'false')
        assert len(attempts) == 3
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    finally:
        page.close()
    print('PASS: catalog errors and keyboard retry recover browsing at 320px')


def check_catalog_refinements(browser, base, catalog):
    # The isolated fixture leaves the live ordering gate closed.
    product = dict(id='sample', cat='sample', name='خضار', enabled=True,
                   unit='جم', weight=250, price_halalas=500, image=None)
    preview = {**catalog, 'shop_active': False, 'contact_url': '',
               'categories': [{'id': 'sample', 'name': 'خضار'}],
               'products': [
                   {**product, 'id': 'expensive', 'price_halalas': 900, 'name': 'بصل أحمر'},
                   {**product, 'id': 'sold', 'price_halalas': 100, 'name': 'بصل أصفر',
                    'options': {'stock': 0}},
                   {**product, 'id': 'cheap', 'price_halalas': 300, 'name': 'بصل أبيض'}]}
    for width in (320, 390, 1280):
        page = browser.new_page(viewport={'width': width, 'height': 900}, reduced_motion='reduce')
        try:
            page.route('**/api/catalog', lambda route: route.fulfill(json=preview))
            page.goto(base)
            cards = page.locator('#productsGrid .productName')
            def ids():
                return cards.evaluate_all('nodes=>nodes.map(n=>n.dataset.product)')
            expect(cards).to_have_count(3)
            assert ids() == ['expensive', 'sold', 'cheap']
            sort = page.locator('#catalogSort')
            expect(sort).to_be_visible()
            assert sort.bounding_box()['height'] >= 44
            sort.select_option('price-asc')
            assert ids() == ['cheap', 'expensive', 'sold']
            sort.select_option('price-desc')
            assert ids() == ['expensive', 'cheap', 'sold']
            page.locator('#catalogAvailableOnly').check()
            expect(cards).to_have_count(2)
            expect(page.locator('#resultCount')).to_have_text('النتائج: 2')
            page.locator('#search').fill('بصل أصفر')
            expect(page).to_have_url(re.compile(r'[?&]q='))
            expect(cards).to_have_count(0)
            expect(page.locator('#productsGrid')).to_contain_text('ألغِ تصفية التوفر')
            page.locator('#resetCatalogRefinements').click()
            expect(sort).to_be_focused()
            expect(sort).to_have_value('default')
            expect(cards).to_have_count(1)
            assert ids() == ['sold']
            expect(page.locator('#search')).to_have_value('بصل أصفر')
            expect(page.locator('#productsGrid [data-delta]')).to_have_count(0)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), width
        finally:
            page.close()
    print('PASS: catalog price ordering, availability, reset, search and closed preview at 320/390/1280')


def check_product_cards(browser, base, catalog):
    product = dict(cat='cards', enabled=True, unit='جم', weight=150, price_halalas=500, image=None)
    direct = {**product, 'id': 'direct', 'name': 'بصل مجهّز'}
    variable = {**product, 'id': 'variable', 'name': 'خلطة خضار للوصفات العائلية اليومية',
                'options': {'variants': [{'id': 'big', 'name': 'عبوة كبيرة', 'weight': 500,
                                          'enabled': True, 'price_halalas': 1500}]}}
    sold = {**product, 'id': 'sold', 'name': 'عبوة نفدت كميتها',
            'options': {'package_mode': 'explicit',
                        'variants': [{'id': 'sold-pack', 'name': 'عبوة 300 جم',
                                      'enabled': True, 'weight': 300, 'stock': 0, 'price_halalas': 1200}]}}
    preview = {**catalog, 'shop_active': True, 'contact_url': '',
               'categories': [{'id': 'cards', 'name': 'خضار'}],
               'products': [variable, direct, sold],
               'storefront': {'palette': 'olive', 'reading_size': 'large', 'featured_ids': ['variable']}}
    page = browser.new_page(viewport={'width': 320, 'height': 900}, reduced_motion='reduce')
    try:
        page.route('**/api/catalog', lambda route: route.fulfill(json=preview))
        page.goto(base)
        grid = page.locator('#productsGrid')
        main = grid.locator('article').nth(0)
        featured = page.locator('#featuredProducts article')
        expect(grid.locator('article')).to_have_count(3)
        expect(featured).to_have_count(1)
        page.evaluate('document.fonts.ready')
        for width in (320, 390, 768, 1280):
            page.set_viewport_size({'width': width, 'height': 900})
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), width
            for card in (main, featured):
                expect(card.locator('.weightLabel')).to_have_text('150 جم أو 500 جم')
                expect(card.locator('.price small')).to_have_text('يبدأ من')
                expect(card.locator('bdi.productPriceAmount')).to_have_count(1)
                title = card.locator('.productName').bounding_box()
                photo = card.locator('.pImage').bounding_box()
                action = card.locator('.productAction button').bounding_box()
                price = card.locator('.price').bounding_box()
                assert min(photo['height'], action['height']) >= 44 and title['height'] >= 20, width
                assert abs(photo['width']/photo['height']-(150/132 if width >= 900 else 1 if width <= 420 else 132/122)) <= .05, width  # final design horizontal card media
                if width <= 420:
                    assert action['x'] + action['width'] <= price['x'] + 1 or action['y'] >= price['y']+price['height'], width
                assert card.evaluate("e=>e.scrollWidth<=e.clientWidth"), width
        unavailable = grid.locator('article').nth(2)
        assert unavailable.locator('bdi').text_content() != grid.locator('article').nth(1).locator('bdi').text_content()
        expect(unavailable.locator('.addBtn')).to_be_disabled()
        page.set_viewport_size({'width': 320, 'height': 900})
        direct_card = grid.locator('article').nth(1)
        direct_card.locator('[data-delta="1"]').click()
        expect(direct_card.locator('.qtyRow b')).to_have_text('1')
        assert all(button.bounding_box()['width'] >= 44 for button in direct_card.locator('.qtyRow button').all())
        assert direct_card.evaluate("e=>e.scrollWidth<=e.clientWidth")
        direct_card.locator('[data-delta="-1"]').click()
        expect(direct_card.locator('.addBtn')).to_be_visible()
        featured_action = featured.locator('.featuredProductAction')
        featured_action.press('Enter')
        expect(page.locator('#customerProduct')).to_be_visible()
        page.keyboard.press('Escape')
        expect(featured_action).to_be_focused()

        page.locator('#categories [data-category="cards"]').click()
        page.locator('#catalogSort').select_option('price-desc')
        page.locator('#catalogAvailableOnly').check()
        page.locator('#search').fill('بصل مجهّز')
        expect(grid.locator('article')).to_have_count(1)
        all_products = page.get_by_role('link',name='جميع المنتجات',exact=True)
        assert all_products.bounding_box()['height'] >= 44
        all_products.press('Enter')
        expect(page.locator('#catalogStart')).to_be_focused()
        expect(page.locator('#categories [data-category="all"]')).to_have_attribute('aria-pressed','true')
        expect(page.locator('#search')).to_have_value('')
        expect(page.locator('#catalogAvailableOnly')).not_to_be_checked()
        expect(page.locator('#catalogSort')).to_have_value('price-desc')
        expect(grid.locator('article')).to_have_count(3)
    finally:
        page.close()
    print('PASS: shared product cards, price and package readability, and touch actions at 320/390/768/1280')


def check_basket_layout(browser, base, catalog):
    product = dict(cat='basket', enabled=True, unit='جم', weight=150, price_halalas=500, image=None)
    preview = {**catalog, 'shop_active': True, 'contact_url': '',
               'categories': [{'id': 'basket', 'name': 'خضار'}],
               'minimum_halalas': 0,
               'cities': [{'id': 'free', 'city': 'مدينة اختبار', 'fee_halalas': 0}],
               'shipping_note': '',
               'products': [{**product, 'id': 'onion', 'name': 'بصل مقطّع'},
                            {**product, 'id': 'mix', 'name': 'خلطة خضار للوصفات العائلية اليومية'}],
               'storefront': {'reading_size': 'large'}}
    page = browser.new_page(viewport={'width': 320, 'height': 760}, reduced_motion='reduce')
    try:
        page.route('**/api/catalog', lambda route: route.fulfill(json=preview))
        page.goto(base)
        expect(page.locator('#productsGrid article')).to_have_count(2)
        page.locator('#modernCartButton' if page.viewport_size['width'] <= 700 else '#openCart').click()
        expect(page.locator('#cartLines')).to_contain_text('سلتك فارغة')
        expect(page.locator('#basketActions')).to_be_hidden()
        shop = page.locator('#continueShopping')
        expect(shop).to_have_text('تسوّق المنتجات')
        shop.press('Enter')
        expect(page.locator('#catalogStart')).to_be_focused()
        for key in ('onion', 'mix'):
            page.locator(f'#productsGrid button[data-id="{key}"][data-delta="1"]').click()
        page.locator('#modernCartButton' if page.viewport_size['width'] <= 700 else '#openCart').click()
        expect(page.locator('#basketActions')).to_be_visible()
        expect(shop).to_have_text('مواصلة التسوق')
        expect(page.locator('#cartLines article')).to_have_count(2)
        for width in (320, 390, 768, 1280):
            page.set_viewport_size({'width': width, 'height': 760})
            assert page.locator('.cartContent').evaluate('e=>e.scrollWidth<=e.clientWidth'), width
            for line in page.locator('#cartLines article').all():
                assert line.evaluate('e=>e.scrollWidth<=e.clientWidth'), width
                expect(line.locator('.cartItemMeta')).to_contain_text('150 جم')
                assert all(button.bounding_box()['height'] >= 44 for button in line.get_by_role('button').all())
        page.set_viewport_size({'width': 320, 'height': 760})
        select = page.locator('#basketCity')
        next_step = page.locator('#continueCheckout')
        feedback = page.locator('#basketCityFeedback')
        expect(feedback).to_have_text('اختر المدينة لعرض رسوم التوصيل.')
        next_step.press('Enter')
        expect(select).to_be_focused()
        expect(select).to_have_attribute('aria-invalid', 'true')
        expect(feedback).to_have_text('اختر مدينة التوصيل للمتابعة.')
        select.select_option('free')
        expect(select).not_to_have_attribute('aria-invalid', 'true')
        expect(feedback).to_have_text('رسوم التوصيل إلى مدينة اختبار: '+page.evaluate('money(0)'))
        expect(page.locator('#basketGrandTotal')).to_have_text(page.evaluate('money(1000)'))
        next_step.click()
        expect(page.locator('#customer')).to_be_focused()
        page.locator('#changeCity').click()
        expect(select).to_be_focused()
        expect(select).to_have_value('free')
        page.evaluate("app.catalog.cities=[];setupForm();cartUI()")
        expect(select).to_be_disabled()
        expect(next_step).to_be_disabled()
        expect(feedback).to_have_text('التوصيل غير متاح حاليًا.')
        page.locator('#cartLines [data-remove="onion"]').press('Enter')
        expect(page.locator('#cartLines [data-remove="mix"]')).to_be_focused()
        page.locator('#cartLines [data-remove="mix"]').press('Enter')
        expect(shop).to_be_focused()
        expect(page.locator('#basketActions')).to_be_hidden()
        expect(page.locator('#cartLines article')).to_have_count(0)
    finally:
        page.close()
    print('PASS: basket reflow, city validation, zero fee, empty coverage and keyboard focus at 320/390/768/1280')


def check_storefront_design_system(browser, base, catalog):
    # Synthetic content and a local intercepted banner; no real customer or order.
    product = dict(id='design', cat='design', name='خضار اختبار', enabled=True,
                   unit='جم', weight=250, price_halalas=500, image=None)
    banner_path = '/media/' + 'a' * 32 + '.webp'
    image = BytesIO()
    Image.new('RGB', (120, 50), '#e8efe3').save(image, format='WEBP')
    for palette, green, pale, line in (
        ('fresh', 'rgb(46, 107, 69)', 'rgb(233, 243, 231)', 'rgb(231, 238, 227)'),
        ('olive', 'rgb(61, 73, 43)', 'rgb(233, 237, 218)', 'rgb(224, 227, 213)'),
    ):
        preview = {**catalog, 'shop_active': False, 'contact_url': '',
                   'categories': [{'id': 'design', 'name': 'خضار'}],
                   'products': [product],
                   'banners': [{'enabled': True, 'image': banner_path,
                                'title': 'بنر اختبار', 'text': 'محتوى تجريبي'}],
                   'storefront': {'palette': palette, 'reading_size': 'large' if palette == 'olive' else 'standard',
                                  'promo_enabled': True, 'promo_title': 'عرض اختبار',
                                  'promo_text': 'محتوى تجريبي', 'featured_ids': ['design'],
                                  'delivery_policy': 'سياسة اختبار'}}
        page = browser.new_page(viewport={'width': 320, 'height': 900}, reduced_motion='reduce')
        try:
            page.route('**/api/catalog', lambda route: route.fulfill(json=preview))
            page.route('**' + banner_path, lambda route: route.fulfill(
                body=image.getvalue(), content_type='image/webp'))
            page.goto(base, wait_until='load')
            expect(page.locator('body')).to_have_attribute('data-palette', palette)
            expect(page.locator('#storePromo')).to_be_visible()
            expect(page.locator('#storeBanners .imageBanner')).to_be_visible()
            expect(page.locator('#featuredSection')).to_be_visible()
            expect(page.locator('#deliveryPolicy')).to_be_visible()
            expect(page.locator('.landingProof span')).to_have_count(2)
            expect(page.locator('[data-category="all"] .categoryAllIcon')).to_have_count(1)
            expect(page.locator('label[for="catalogSort"]')).to_have_text('ترتيب حسب')
            page.evaluate('document.fonts.ready')
            for width in (320, 390, 768, 1280):
                page.set_viewport_size({'width': width, 'height': 900})
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), (palette, width)
                # Modern 4.0 intentionally uses a full-width sticky header and a centered main.
                if not page.evaluate("document.body.classList.contains('modern4')"):
                    assert page.evaluate("""() => {
                        const header=document.querySelector('.simpleHeader');
                        const main=document.querySelector('.simpleMain');
                        const hs=getComputedStyle(header),ms=getComputedStyle(main);
                        const h=header.getBoundingClientRect(),m=main.getBoundingClientRect();
                        return Math.abs(h.left+parseFloat(hs.paddingLeft)-m.left-parseFloat(ms.paddingLeft))<=1 &&
                               Math.abs(h.right-parseFloat(hs.paddingRight)-m.right+parseFloat(ms.paddingRight))<=1;
                    }"""), (palette, width)
                headings = page.locator('#storePromoTitle, #featuredTitle, #journeyTitle, #storeBanners h2')
                assert headings.evaluate_all('nodes=>nodes.map(n=>getComputedStyle(n).color)') == [green, green, 'rgb(18, 41, 27)', 'rgb(18, 41, 27)'], (palette, headings.evaluate_all('nodes=>nodes.map(n=>n.id+":"+getComputedStyle(n).color)'))
                sizes = headings.evaluate_all('nodes=>nodes.map(n=>parseFloat(getComputedStyle(n).fontSize))')
                assert sizes == [22, 22, 31 if width >= 1024 else 25, 31 if width >= 1024 else 25], (palette, width, headings.evaluate_all('nodes=>nodes.map(n=>n.id+":"+getComputedStyle(n).fontSize)'))
                footer_heading = page.locator('#storeAboutHeading')
                assert footer_heading.evaluate('n=>getComputedStyle(n).color') == 'rgb(255, 255, 255)', (palette, width)
                for selector in ('#storePromo',):
                    assert page.locator(selector).evaluate('n=>getComputedStyle(n).borderTopColor') == 'rgba(231, 238, 227, 0.65)', selector
                assert page.locator('#storePromo').evaluate('n=>getComputedStyle(n).backgroundColor') == 'rgb(255, 255, 255)'
                assert page.locator('#storeBanners .imageBanner').evaluate('n=>getComputedStyle(n).backgroundColor') == pale
                deep = 'rgb(29, 74, 48)' if palette == 'fresh' else 'rgb(46, 56, 32)'
                assert 'rgb(20, 83, 45)' in page.locator('.siteFooter').evaluate('n=>getComputedStyle(n).backgroundImage'), (palette, width)
                for selector in ('#catalogSort', '#deliveryPolicy summary', '#backToProducts'):
                    assert page.locator(selector).bounding_box()['height'] >= 44, (selector, width)
                cart_selector = '#modernCartButton' if width <= 700 else '#openCart'
                assert page.locator(cart_selector).bounding_box()['height'] >= 44, (cart_selector, width)
                assert page.locator('#productsGrid [data-delta]').count() == 0
            page.locator('#deliveryPolicy summary').click()
            expect(page.locator('#deliveryPolicyText')).to_be_visible()
        finally:
            page.close()
    print('PASS: shared storefront typography, palette, aligned gutters and touch targets at 320/390/768/1280')


def check_banner_collection(browser, base, catalog):
    # Owner-authored shapes, order, long copy and missing media; no order creation.
    image = BytesIO()
    Image.new('RGB', (120, 50), '#e8efe3').save(image, format='WEBP')
    good = '/media/' + 'b' * 32 + '.webp'
    missing = '/media/' + 'c' * 32 + '.webp'
    items = [
        {'enabled': True, 'image': good, 'title': 'العرض الأول', 'fit': 'contain',
         'text': 'تفاصيل ' * 20, 'action_label': 'تسوّق العرض الأول'},
        {'enabled': True, 'image': good, 'title': 'العرض الثاني', 'fit': 'cover',
         'text': 'مختصر', 'action_label': 'تسوّق العرض الثاني'},
        {'enabled': True, 'image': missing, 'title': 'صورة مفقودة'},
        {'enabled': False, 'image': good, 'title': 'بنر مخفي'},
    ]
    preview = {**catalog, 'shop_active': False, 'contact_url': '', 'banners': items}
    page = browser.new_page(viewport={'width': 320, 'height': 900}, reduced_motion='reduce')
    try:
        page.route('**/api/catalog', lambda route: route.fulfill(json=preview))
        page.route('**' + good, lambda route: route.fulfill(body=image.getvalue(), content_type='image/webp'))
        page.route('**' + missing, lambda route: route.fulfill(status=404, body=''))
        page.goto(base)
        cards = page.locator('#storeBanners .imageBanner')
        expect(cards).to_have_count(3)
        cards.locator('img').evaluate_all("imgs=>imgs.forEach(img=>img.loading='eager')")
        expect(cards.nth(2)).to_be_hidden()
        assert cards.locator('h2').all_text_contents() == ['العرض الأول', 'العرض الثاني', 'صورة مفقودة']
        for width in (320, 390, 768, 1280):
            page.set_viewport_size({'width': width, 'height': 900})
            page.evaluate('Promise.all(Array.from(document.querySelectorAll("#storeBanners img")).map(img=>img.decode().catch(()=>{})))')
            page.wait_for_timeout(120)
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), width
            first, second = [cards.nth(i).bounding_box() for i in (0, 1)]
            actions = [cards.nth(i).locator('a').bounding_box() for i in (0, 1)]
            assert all(a['height'] >= 44 for a in actions), width
            if width >= 768:
                assert abs(first['y']-second['y']) <= 1, (width, first, second)
                assert first['x'] > second['x'], width
                assert abs(first['width']-second['width']) <= 1, width
                assert abs(actions[0]['y']-actions[1]['y']) <= 1, width
            else:
                assert second['y'] >= first['y']+first['height'], width
            expect(cards.nth(0).locator('img')).to_have_css('object-fit', 'contain')
            expect(cards.nth(1).locator('img')).to_have_css('object-fit', 'cover')
        cards.nth(0).locator('a').press('Enter')
        expect(page.locator('#catalogStart')).to_be_focused()
        preview['banners'] = [items[0], items[2]]
        page.goto(base)
        expect(cards).to_have_count(2)
        cards.locator('img').evaluate_all("imgs=>imgs.forEach(img=>img.loading='eager')")
        expect(cards.nth(1)).to_be_hidden()
        assert abs(cards.nth(0).bounding_box()['width']-page.locator('#storeBanners').bounding_box()['width']) <= 1
        preview['banners'] = [items[2]]
        page.goto(base)
        expect(cards).to_have_count(1)
        cards.locator('img').evaluate_all("imgs=>imgs.forEach(img=>img.loading='eager')")
        expect(page.locator('#storeBanners')).to_be_hidden()
        preview['banners'] = []
        page.goto(base)
        expect(page.locator('#storeBanners')).to_be_hidden()
        expect(cards).to_have_count(0)
    finally:
        page.close()
    print('PASS: banner responsive collection, RTL order, CTA alignment and missing-image collapse')


def check_mobile_catalog_affordance(browser, base, catalog):
    """Verify the mobile category rail communicates horizontal continuation and
    the catalog add action keeps a comfortable touch target."""
    product = dict(id='affordance', cat='a', name='خضار طازجة', enabled=True,
                   unit='جم', weight=250, price_halalas=500, image=None)
    preview = {**catalog, 'shop_active': True, 'contact_url': '',
               'categories': [{'id': key, 'name': name} for key, name in
                              (('a', 'أساسيات الطبخ اليومية'), ('b', 'خضار مقطعة ومجهزة'),
                               ('c', 'فواكه موسمية طازجة'), ('d', 'تجهيزات الأسبوع'),
                               ('e', 'بوكسات العائلة'), ('f', 'عروض المتجر'))],
               'products': [dict(product, id='affordance-'+key, cat=key) for key in ('a','b','c','d','e','f')]}
    page = browser.new_page(viewport={'width': 390, 'height': 760}, reduced_motion='reduce')
    try:
        page.route('**/api/catalog', lambda route: route.fulfill(json=preview))
        page.goto(base)
        expect(page.locator('#productsGrid .product')).to_have_count(6)
        rail = page.locator('#categories')
        assert rail.evaluate('el=>el.scrollWidth>el.clientWidth'), 'mobile category rail should scroll'
        mask = rail.evaluate("el=>{const s=getComputedStyle(el);return s.maskImage||s.webkitMaskImage||'none'}")
        assert mask != 'none' and 'to right' in mask, 'missing RTL continuation affordance'
        assert rail.evaluate("el=>getComputedStyle(el).direction==='rtl'"), 'category rail must remain RTL'
        last = page.locator('#categories [data-category]').last
        last.scroll_into_view_if_needed()
        box = last.bounding_box()
        assert box and box['x'] >= -1 and box['x'] + box['width'] <= page.viewport_size['width'] + 1, 'last category clipped after scroll'
        add = page.locator('#productsGrid .addBtn').first
        add_box = add.bounding_box()
        assert add_box['height'] >= 44 and add_box['width'] >= 44, 'add action below touch target'
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    finally:
        page.close()
    print('PASS: mobile category rail continuation and add touch target')

def record_catalog_preview(browser, base, catalog):
    """Capture the shop with repository product photographs and sample prices."""
    seed = json.loads(Path('app/seed.json').read_text(encoding='utf-8'))
    products = [
        {**catalog['products'][0], **row, 'price_halalas': row['demo_price_halalas']}
        for row in seed['products'] if row.get('image')
    ]
    preview = {**catalog, 'categories': seed['categories'], 'products': products,
               'announcement': '', 'contact_url': '', 'shop_active': True}
    for width in (390, 1280):
        page = browser.new_page(viewport={'width': width, 'height': 900}, reduced_motion='reduce')
        try:
            page.route('**/api/catalog', lambda route: route.fulfill(json=preview))
            page.goto(base)
            expect(page.locator('#productsGrid article')).to_have_count(len(products))
            page.evaluate('document.fonts.ready')
            page.locator('#landingMedia img, #productsGrid img').evaluate_all(
                'imgs => Promise.all(imgs.map(img => img.decode()))')
            page.screenshot(path=f'browser-evidence/storefront-design-{width}.png')
        finally:
            page.close()


def check_published_appearance(page, api, base):
    """Exercise published appearance on real browser layouts, then restore baseline."""
    url = '/api/admin/appearance'
    doc = api.get(url).json()
    for endpoint, payload in (
        ('palette', {'palette':'olive'}),
        ('reading', {'reading_size':'large'}),
        ('button', {'label':'تسوّق الآن', 'enabled':True}),
        ('sections', {'order':['preparationJourney','storeBanners','storePromo'],
                      'hidden':['preparationJourney']}),
    ):
        response = api.put(url+'/'+endpoint, params={'revision':doc['revision']}, json=payload)
        response.raise_for_status()
        doc = response.json()
    response = api.post(url+'/publish', params={'revision':doc['revision']})
    response.raise_for_status()
    doc = response.json()
    shots = Path('browser-evidence')
    shots.mkdir(exist_ok=True)
    def open_appearance():
        page.goto(base+'/admin#admin/settings',wait_until='load')
        page.locator('#tabs [data-panel=settings]').click()
        page.locator('[data-settings-target=designSettingsHeading]').click()
        page.locator('#appearanceSettings > summary').click()
        expect(page.locator('#appearanceFields')).to_be_enabled()
        expect(page.locator('#appearanceProofFirst')).to_have_value('توصيل أبها وخميس مشيط')
        expect(page.locator('#appearanceProofSecond')).to_have_value('تجهيز حسب اختيارك')
        expect(page.locator('#appearanceCopyEyebrow')).to_have_value('حصاد هذا الأسبوع')
        expect(page.locator('#appearanceCopyHeadline')).to_have_value('خضار مقطّعة، جاهزة لطبخك')
        return page.locator('#appearancePublicationStatus')

    try:
        for width in (320,390,768,1280):
            page.set_viewport_size({'width':width,'height':900})
            page.goto(base,wait_until='load')
            expect(page.locator('body')).to_have_attribute('data-palette','olive')
            expect(page.locator('body')).to_have_attribute('data-reading','large')
            expect(page.locator('#preparationJourney')).to_be_hidden()
            expect(page.locator('.product')).to_have_count(4)
            page.evaluate('document.fonts.ready')
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), (f'Large reading overflow at {width}', page.evaluate("""Array.from(document.querySelectorAll('*')).filter(e=>e.getBoundingClientRect().right>innerWidth+1||e.getBoundingClientRect().left<-1).slice(0,8).map(e=>e.tagName+'.'+e.className+'#'+e.id+' '+Math.round(e.getBoundingClientRect().left)+'..'+Math.round(e.getBoundingClientRect().right))"""))
            assert page.locator('.productName').first.evaluate('e=>parseFloat(getComputedStyle(e).fontSize)') == 19
            button = page.locator('#heroShopButton')
            expect(button).to_be_visible()
            expect(page.locator('.catalogShortcut')).to_be_hidden()
            assert button.bounding_box()['height'] >= 44
            assert 'rgb(29, 74, 48)' in button.evaluate('e=>getComputedStyle(e).backgroundImage')
            # Contrast of actual computed CTA foreground/background, not a token-only assertion.
            assert button.evaluate("""e=>{
                const s=getComputedStyle(e);
                const luminance=c=>{const v=c.match(/[0-9.]+/g).slice(0,3).map(x=>Number(x)/255).map(x=>x<=0.04045?x/12.92:((x+0.055)/1.055)**2.4);
                return 0.2126*v[0]+0.7152*v[1]+0.0722*v[2];};
                const a=luminance(s.color),b=luminance('rgb(29, 74, 48)');
                return (Math.max(a,b)+0.05)/(Math.min(a,b)+0.05);
            }""") >= 4.5
            page.screenshot(path=str(shots/f'appearance-olive-large-{width}.png'))
            print(f'PASS: published_olive_large_layout_and_cta_contrast_{width}')
        page.set_viewport_size({'width':320,'height':900})
        summary=open_appearance()
        expect(summary).to_have_attribute('data-state','current')
        expect(summary).to_have_text('المسودة تطابق التصميم المنشور.')
        palette=page.locator('#appearancePalette')
        palette.locator('xpath=ancestor::details[1]/summary').click()
        palette.select_option('fresh')
        expect(summary).to_have_attribute('data-state','unsaved')
        page.locator('#appearancePublish').click()
        expect(page.locator('#appearanceStatus')).to_contain_text('احفظ التعديلات')
        assert api.get(url).json()['revision'] == doc['revision']
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        palette.select_option('olive')
        expect(summary).to_have_attribute('data-state','current')
    finally:
        restored = api.post(url+'/restore', params={'revision':doc['revision']})
        restored.raise_for_status()
    restored_doc = restored.json()
    assert restored_doc['hero']['palette'] == 'olive'
    assert (restored_doc['published'] or {}).get('palette', 'fresh') == 'fresh'
    # The editor is already open. Refresh its cached document after the API restore.
    page.locator('#appearanceRefresh').click()
    summary=page.locator('#appearancePublicationStatus')
    expect(summary).to_have_attribute('data-state','draft')
    expect(summary).to_have_text('توجد مسودة محفوظة بانتظار النشر.')
    page.set_viewport_size({'width':1280,'height':900})
    page.goto(base,wait_until='load')
    expect(page.locator('body')).to_have_attribute('data-palette','fresh')
    expect(page.locator('body')).to_have_attribute('data-reading','standard')
    expect(page.locator('#heroShopButton')).to_have_count(0)
    expect(page.locator('#preparationJourney')).to_be_visible()
    print('PASS: appearance_restore_in_browser')


def check_subscription_contribution_estimate(page, row):
    calculator = row.locator('[data-contribution-estimate]')
    calculator.locator('summary').click()
    results = calculator.locator('[data-estimate-results]')
    expect(results).to_be_hidden()
    calculator.locator('[data-estimate-count]').fill('10')
    costs = calculator.locator('[data-estimate-cost]').all()
    for field, value in zip(costs, ('25', '8', '5', '10'), strict=True):
        field.fill(value)
    expect(results).to_be_visible()
    for output, halalas in (
        ('revenue', 100500), ('total-cost', 96000), ('contribution', 4500),
    ):
        expected = page.evaluate('value => formatCustomerMoney(value)', halalas)
        expect(results.locator(f'[data-estimate-{output}]')).to_have_text(expected)
    rate = page.evaluate(
        "new Intl.NumberFormat('ar-SA', {style: 'percent', maximumFractionDigits: 1}).format(45 / 1005)"
    )
    expect(results.locator('[data-estimate-rate]')).to_have_text(rate)
    price = row.locator('[data-field=price_halalas]')
    price.fill('80')
    loss = page.evaluate('formatCustomerMoney(-16000)')
    expect(results.locator('[data-estimate-contribution]')).to_have_text(loss)
    price.fill('100.50')
    costs[0].fill('-1')
    expect(results).to_be_hidden()


def check_subscription_offers(page, api, base):
    """Exercise the owner editor and inquiry cards without contacting WhatsApp."""
    url = '/api/admin/subscription-offers'
    original = api.get(url).json()
    assert not original['offers']['enabled']
    count = len(api.get('/api/admin/data').json()['orders'])
    page.set_viewport_size({'width':390,'height':900})
    page.goto(base+'/admin#admin/settings',wait_until='load')
    expect(page.locator('#panel-settings')).to_be_visible()
    settings = page.locator('#panel-settings')
    expect(settings.locator('.settingsGroup > h3')).to_have_text(
        ['الطلبات والتوصيل', 'العروض', 'واجهة المتجر']
    )
    expect(settings.locator('#operationsSettingsHeading')).to_be_in_viewport()
    expect(settings.locator('#cfg-whatsapp')).to_be_visible()
    # Task shortcuts navigate existing controls without submitting or resetting forms.
    settings.locator('[data-settings-target=campaignSettingsHeading]').click()
    expect(settings.locator('#campaignSettingsHeading')).to_be_focused()
    settings.locator('[data-settings-target=operationsSettingsHeading]').click()
    expect(settings.locator('#operationsSettingsHeading')).to_be_focused()
    page.locator('#tabs [data-panel=home]').click()
    page.locator('#panel-home [data-go=products]').click()
    expect(page.locator('#panel-products')).to_be_visible()
    page.locator('[data-product-task=productFilters]').click()
    expect(page.locator('#productFilters')).to_have_attribute('open','')
    product_count = page.locator('#productCount')
    initial_count = page.locator('#productsRows tr[data-pid]').count()
    expect(product_count).to_have_text(f'عدد المنتجات المعروضة: {initial_count}')
    reset = page.locator('#resetProductFilters')
    expect(reset).to_be_disabled()
    page.locator('#productSearch').fill('zz-no-matching-product-987654')
    expect(product_count).to_have_text('عدد المنتجات المعروضة: 0')
    expect(reset).to_be_enabled()
    reset.click()
    expect(page.locator('#productSearch')).to_be_focused()
    expect(product_count).to_have_text(f'عدد المنتجات المعروضة: {initial_count}')
    expect(reset).to_be_disabled()
    page.locator('[data-product-task=catalogTools]').click()
    expect(page.locator('#catalogTools > summary')).to_be_focused()
    page.locator('#tabs [data-panel=orders]').click()
    page.locator('[data-order-task=orderPreparationDisclosure]').click()
    expect(page.locator('#orderPreparationDisclosure')).to_have_attribute('open','')
    page.locator('[data-order-task=orderFiltersDisclosure]').click()
    expect(page.locator('#orderFiltersDisclosure > summary')).to_be_focused()
    reset_orders = page.locator('#resetOrderFilters')
    page.locator('#orderSearch').fill('zz-no-matching-order-987654')
    expect(page.locator('#orderCount')).to_contain_text('عرض 0 من')
    expect(reset_orders).to_be_enabled()
    reset_orders.click()
    expect(page.locator('#orderSearch')).to_be_focused()
    expect(page.locator('#orderFilter')).to_have_value('all')
    expect(page.locator('#orderPaymentFilter')).to_have_value('all')
    expect(reset_orders).to_be_disabled()
    page.locator('#tabs [data-panel=settings]').click()
    settings.locator('[data-settings-target=designSettingsHeading]').click()
    expect(settings.locator('#storefrontJourneySettings')).to_have_count(0)
    expect(settings.locator('#appearance-journey-1-file')).to_have_count(0)
    settings.locator('#appearanceSettings > summary').click()
    expect(settings.locator('#appearanceFields')).to_be_enabled()
    settings.locator('#appearance-hide-preparationJourney').locator(
        'xpath=ancestor::details[1]/summary'
    ).click()
    expect(settings.locator('#appearance-hide-preparationJourney')).to_be_visible()
    settings.locator('#appearanceSettings > summary').click()

    page.locator('#tabs [data-panel=subscriptions]').click()
    expect(page.locator('#panel-subscriptions')).to_be_visible()
    shortcut = page.locator('[data-subscription-target=subscriptionOffersSettings]')
    expect(shortcut).to_be_visible()
    for target in ('subscriptionEnrollmentSettings', 'subscriptionCollectionSettings', 'subscriptionActivationSettings'):
        expect(page.locator(f'[data-subscription-target={target}]')).to_be_hidden()
    shortcut.click()
    expect(page.locator('#subscriptionOffersSettings')).to_have_attribute('open', '')
    expect(page.locator('#subscriptionOffersSettings > summary')).to_be_focused()
    expect(page.locator('#subscriptionOffersFields')).to_be_enabled()
    page.locator('#subscriptionOfferAdd').click()
    row = page.locator('#subscriptionOffersList > fieldset')
    save = page.locator('#subscriptionOffersSave')
    status = page.locator('#subscriptionOffersStatus')
    expect(row.locator('[data-plan-editor]')).to_have_attribute('open','')
    expect(row.locator('[data-plan-advanced]')).not_to_have_attribute('open','')
    # Invalid drafts must explain the problem, reopen the editor and leave saved data untouched.
    row.locator('[data-plan-summary]').click()
    expect(row.locator('[data-field=name]')).to_be_hidden()
    save.click()
    expect(row.locator('[data-field=name]')).to_be_visible()
    expect(status).to_contain_text('راجع')
    assert api.get(url).json() == original
    row.locator('[data-field=name]').fill('باقة اختبار أسبوعية')
    row.locator('[data-field=description]').fill('خضار مجهزة للاختبار')
    row.locator('[data-field=deliveries]').fill('2')
    row.locator('[data-field=price_halalas]').fill('100.50')
    row.locator('[data-field=enabled]').check()
    deliveries = row.locator('[data-field=deliveries]')
    cadence = row.locator('[data-field=cadence]')
    limit_hint = row.locator('[data-delivery-limit]')
    expect(limit_hint).to_contain_text('7')
    deliveries.fill('8')
    expect(deliveries).to_have_attribute('aria-invalid', 'true')
    save.click()
    expect(status).to_contain_text('سبعة توصيلات')
    expect(deliveries).to_be_focused()
    assert api.get(url).json() == original
    cadence.select_option('monthly')
    expect(limit_hint).to_contain_text('28')
    deliveries.fill('29')
    expect(deliveries).to_have_attribute('aria-invalid', 'true')
    row.locator('[data-save-plan]').click()
    expect(status).to_contain_text('28 توصيلة')
    expect(deliveries).to_be_focused()
    assert api.get(url).json() == original
    deliveries.fill('28')
    expect(deliveries).to_have_attribute('aria-invalid', 'false')
    cadence.select_option('weekly')
    expect(deliveries).to_have_attribute('aria-invalid', 'true')
    expect(deliveries).to_have_value('28')
    deliveries.fill('2')
    expect(deliveries).to_have_attribute('aria-invalid', 'false')
    check_subscription_contribution_estimate(page, row)
    row.locator('[data-add-content]').click()
    content=row.locator('.subscriptionContentRow')
    content.locator('[data-choice]').select_option(index=1)
    content.locator('[data-quantity]').fill('2')
    row.locator('[data-plan-advanced] > summary').click()
    row.locator('[data-flexible]').check()
    row.locator('[data-add-choice]').click()
    row.locator('[data-add-choice]').click()
    for index, choice in enumerate(row.locator('[data-choices] [data-choice]').all(), start=2):
        choice.select_option(index=index)
    row.locator('[data-rotate]').check()
    row.locator('[data-add-menu]').click()
    row.locator('[data-add-menu]').click()
    for index, menu in enumerate(row.locator('[data-delivery-menus] > details').all(), start=1):
        menu.locator('[data-add-item]').click()
        menu.locator('[data-choice]').select_option(index=4)
        menu.locator('[data-quantity]').fill(str(index+2))
    page.context.grant_permissions(['clipboard-read','clipboard-write'],origin=base)
    row.locator('[data-share-plan]').click()
    expect(page.locator('#subscriptionOffersStatus')).to_contain_text('احفظ تعديلات الباقات أولًا')
    row.locator('[data-restrict-cities]').check()
    row.locator('[data-plan-cities]').get_by_label('مدينة اختبار', exact=True).check()
    # Saving one plan must not validate or persist an unrelated incomplete draft.
    page.locator('#subscriptionOfferAdd').click()
    draft = page.locator('#subscriptionOffersList > fieldset').last
    expect(draft.locator('[data-field=name]')).to_have_value('')
    first = page.locator('#subscriptionOffersList > fieldset').first
    expect(first.locator('[data-field=name]')).to_be_hidden()
    first.locator('[data-plan-summary]').press('Enter')
    expect(draft.locator('[data-field=name]')).to_be_hidden()
    expect(first.locator('[data-field=name]')).to_have_value('باقة اختبار أسبوعية')
    expect(first.locator('[data-plan-summary]')).to_contain_text('باقة اختبار أسبوعية')
    first.locator('[data-save-plan]').click()
    expect(page.locator('#subscriptionOffersStatus')).to_contain_text('تم حفظ هذه الباقة')
    independently_saved = api.get(url).json()
    assert independently_saved['offers']['enabled'] is False
    assert len(independently_saved['offers']['plans']) == 1
    assert independently_saved['offers']['plans'][0]['price_halalas'] == 10050
    expect(draft.locator('[data-field=name]')).to_have_value('')
    # Global settings can be saved despite an incomplete unsaved plan.
    display = page.locator('#subscriptionOfferDisplaySettings')
    expect(display.locator('#subscriptionOffersHeadline')).to_be_hidden()
    display.locator('summary').click()
    display.locator('#subscriptionOffersHeadline').fill('اشتراكات اختبار')
    display.locator('#subscriptionOfferSettingsSave').click()
    expect(page.locator('#subscriptionOffersStatus')).to_contain_text('تم حفظ إعدادات العرض')
    settings_saved = api.get(url).json()
    assert settings_saved['offers']['headline'] == 'اشتراكات اختبار'
    assert settings_saved['offers']['plans'] == independently_saved['offers']['plans']
    assert settings_saved['revision'] != independently_saved['revision']
    expect(draft.locator('[data-field=name]')).to_have_value('')
    draft.locator('[data-plan-summary]').click()
    expect(draft.locator('[data-field=name]')).to_be_visible()
    page.once('dialog',lambda dialog:dialog.accept())
    draft.locator('[data-delete-plan]').click()
    page.locator('#subscriptionOffersEnabled').check()
    expect(page.locator('#subscriptionBannerEnabled')).not_to_be_checked()
    page.locator('#subscriptionBannerEnabled').check()
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), 'Subscription editor overflow'
    page.once('dialog',lambda dialog:dialog.accept())
    page.locator('#subscriptionOffersSave').click()
    expect(page.locator('#subscriptionOffersStatus')).to_contain_text('تم حفظ الباقات')
    saved = api.get(url).json()
    first_city = next(city for city in api.get('/api/catalog').json()['cities'] if city['city']=='مدينة اختبار')
    assert saved['offers']['plans'][0]['city_ids']==[first_city['id']]
    assert saved['offers']['banner_enabled'] is True
    assert saved['offers']['plans'][0]['price_halalas']==10050
    expect(row.locator('[data-field=name]')).to_be_hidden()
    row.locator('[data-plan-summary]').click()
    expect(row.locator('[data-plan-advanced]')).not_to_have_attribute('open','')
    row.locator('[data-contribution-estimate] > summary').click()
    expect(row.locator('[data-estimate-count]')).to_have_value('1')
    for field in row.locator('[data-estimate-cost]').all():
        expect(field).to_have_value('')
    assert saved['offers']['plans'][0]['contents'][0]['quantity']==2
    assert len(saved['offers']['plans'][0]['selection']['choices'])==2
    assert [menu[0]['quantity'] for menu in saved['offers']['plans'][0]['delivery_menus']]==[3,4]
    try:
        row.locator('[data-share-plan]').click()
        expect(page.locator('#subscriptionOffersStatus')).to_contain_text('تم نسخ رابط الباقة')
        admin_shared=page.evaluate('navigator.clipboard.readText()')
        assert urlsplit(admin_shared).path=='/'
        assert parse_qs(urlsplit(admin_shared).query)=={'plan':[saved['offers']['plans'][0]['id']]}
        for width in (320,390,1280):
            page.set_viewport_size({'width':width,'height':900})
            page.goto(base,wait_until='load')
            expect(page.locator('#subscriptionOffers')).to_be_visible()
            banner=page.locator('#subscriptionBanner')
            expect(banner).to_have_text('بوكسات أسبوعية←')
            assert banner.bounding_box()['height']>=44
            banner.click()
            expect(page.locator('#subscriptionOffersTitle')).to_be_focused()
            expect(page.locator('#subscriptionOffersTitle')).to_be_in_viewport()
            expect(page.locator('.subscriptionPlan')).to_have_count(1)
            expect(page.locator('.subscriptionPlan h3')).to_have_text('باقة اختبار أسبوعية')
            expect(page.locator('.subscriptionPlanPrice')).to_contain_text('أسبوع')
            expect(page.locator('.subscriptionPlanSummary')).to_contain_text('عدد التوصيلات: ٢')
            expect(page.locator('.subscriptionEstimate dl')).to_be_hidden()
            expect(page.locator('.subscriptionPlan > ul li')).to_contain_text('× 2')
            menus=page.locator('.subscriptionDeliveryMenus details')
            expect(menus).to_have_count(2)
            expect(menus.first.locator('li')).to_contain_text('× 3')
            expect(menus.last.locator('li')).to_be_hidden()
            menus.last.locator('summary').click()
            expect(menus.last.locator('li')).to_contain_text('× 4')
            link=page.locator('.subscriptionPlan a')
            choices=page.locator('.subscriptionSelection input')
            assert link.get_attribute('href') is None
            choices.first.check()
            expect(choices.last).to_be_disabled()
            assert link.get_attribute('href') is None
            city=page.locator('.subscriptionCity select')
            expect(city.locator('option')).to_have_count(2)
            city.select_option(label='مدينة اختبار')
            inquiry = urlsplit(link.get_attribute('href'))
            assert (inquiry.scheme, inquiry.netloc, inquiry.path) == ('https','wa.me','/966500000000')
            message = parse_qs(inquiry.query)['text'][0]
            assert 'مدينة التوصيل: مدينة اختبار' in message
            assert page.locator('.subscriptionPlan strong').inner_text() in message
            assert 'عدد التوصيلات: ٢ · التوصيل يُحسب حسب المدينة' in message
            fee = first_city['fee_halalas']
            format_money = lambda amount: page.evaluate('amount => formatCustomerMoney(amount)', amount)
            for label, amount in (
                ('رسوم التوصيل لكل مرة', fee),
                ('مجموع التوصيل', fee * 2),
                ('الإجمالي التقديري للفترة', 10050 + fee * 2),
            ):
                expected = f'{label}: {format_money(amount)}'
                assert expected in message
                row = page.locator('.subscriptionEstimate dl > div', has=page.get_by_text(label, exact=True))
                expect(row.locator('dt')).to_have_text(label)
                expect(row.locator('dd')).to_have_text(format_money(amount))
            expect(page.locator('.subscriptionInquiryNote')).to_contain_text('لا ينشئ التزامًا ولا يتطلب الدفع')
            assert choices.first.locator('..').inner_text() in message
            assert choices.last.locator('..').inner_text() not in message
            choices.first.uncheck()
            expect(choices.last).to_be_enabled()
            assert link.get_attribute('href') is None
            assert link.bounding_box()['height']>=44
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), f'Subscription overflow at {width}'
            page.screenshot(path=f'browser-evidence/subscription-offers-{width}.png')
        city=page.locator('.subscriptionCity select')
        city.select_option(label='مدينة اختبار')
        page.locator('.subscriptionSelection input').first.check()
        page.get_by_role('button',name='نسخ رابط البوكس — باقة اختبار أسبوعية').click()
        expect(page.locator('#toast')).to_contain_text('تم نسخ رابط البوكس')
        shared=page.evaluate('navigator.clipboard.readText()')
        assert shared==admin_shared
        assert urlsplit(shared).path=='/'
        assert parse_qs(urlsplit(shared).query)=={'plan':[saved['offers']['plans'][0]['id']]}
        page.set_viewport_size({'width':390,'height':900})
        page.goto(shared,wait_until='load')
        title=page.locator('.subscriptionPlan h3')
        expect(title).to_be_focused()
        expect(title).to_be_in_viewport()
        expect(page.locator('.subscriptionCity select')).to_have_value('')
        expect(page.locator('.subscriptionSelection input').first).not_to_be_checked()
        assert page.locator('.subscriptionPlan a').get_attribute('href') is None
        page.goto(base+'/admin#admin/settings',wait_until='load')
        page.locator('#tabs [data-panel=subscriptions]').click()
        expect(page.locator('#panel-subscriptions')).to_be_visible()
        page.locator('#subscriptionOffersSettings > summary').click()
        rows=page.locator('#subscriptionOffersList > fieldset')
        expect(rows.first.locator('[data-field=name]')).to_be_hidden()
        rows.first.locator('[data-plan-summary]').click()
        rows.first.locator('[data-duplicate-plan]').click()
        expect(rows.first.locator('[data-field=name]')).to_be_hidden()
        expect(rows).to_have_count(2)
        expect(rows.last.locator('[data-field=name]')).to_be_focused()
        expect(rows.last.locator('[data-field=enabled]')).not_to_be_checked()
        page.once('dialog',lambda dialog:dialog.accept())
        page.locator('#subscriptionOffersSave').click()
        expect(page.locator('#subscriptionOffersStatus')).to_contain_text('تم حفظ الباقات')
        saved=api.get(url).json()
        source,duplicate=saved['offers']['plans']
        assert duplicate['id']!=source['id']
        assert duplicate=={**source,'id':duplicate['id'],'name':'نسخة من '+source['name'],'enabled':False}
        assert api.get('/api/catalog').json()['subscription_offers']['plans'][0]['id']==source['id']
        assert len(api.get('/api/catalog').json()['subscription_offers']['plans'])==1
        fixed = {**saved['offers']['plans'][0], 'selection':None, 'delivery_menus':[], 'city_ids':[]}
        updated = api.put(url,params={'revision':saved['revision']},json={**saved['offers'],'banner_enabled':False,'plans':[fixed]})
        updated.raise_for_status()
        saved = updated.json()
        page.goto(base,wait_until='load')
        city=page.locator('.subscriptionCity select')
        link=page.locator('.subscriptionPlan a')
        expect(city).to_be_visible()
        expect(page.locator('#subscriptionBanner')).to_be_hidden()
        expect(city.locator('option')).to_have_count(3)
        assert link.get_attribute('href') is None
        city.select_option(label='مدينة اختبار')
        assert 'مدينة التوصيل: مدينة اختبار' in parse_qs(urlsplit(link.get_attribute('href')).query)['text'][0]
        assert len(api.get('/api/admin/data').json()['orders'])==count
        def empty_delivery_cities(route):
            response=route.fetch()
            route.fulfill(response=response,json={**response.json(),'cities':[]})
        page.route('**/api/catalog',empty_delivery_cities)
        try:
            page.reload(wait_until='load')
            expect(page.locator('.productName').first).to_be_visible()
            expect(page.locator('#subscriptionOffers')).to_be_hidden()
            expect(page.locator('.subscriptionPlan')).to_have_count(0)
        finally:
            page.unroute('**/api/catalog',empty_delivery_cities)
        page.set_viewport_size({'width':390,'height':900})
        page.goto(base+'/admin#admin/settings',wait_until='load')
        page.locator('#tabs [data-panel=subscriptions]').click()
        expect(page.locator('#panel-subscriptions')).to_be_visible()
        page.locator('#subscriptionOffersSettings > summary').click()
        rows=page.locator('#subscriptionOffersList > fieldset')
        expect(rows).to_have_count(1)
        expect(rows.first.locator('[data-plan-up]')).to_be_disabled()
        expect(rows.first.locator('[data-plan-down]')).to_be_disabled()
        page.locator('#subscriptionOfferAdd').click()
        added=rows.last
        added.locator('[data-field=name]').fill('باقة اختبار شهرية')
        added.locator('[data-field=description]').fill('خضار مجهزة للتجربة')
        added.locator('[data-field=cadence]').select_option('monthly')
        added.locator('[data-field=price_halalas]').fill('200.00')
        added.locator('[data-field=enabled]').check()
        added.locator('[data-plan-up]').press('Enter')
        expect(rows.first.locator('[data-field=name]')).to_have_value('باقة اختبار شهرية')
        expect(rows.first.locator('[data-plan-down]')).to_be_focused()
        rows.first.locator('[data-plan-down]').press('Enter')
        expect(rows.last.locator('[data-field=name]')).to_have_value('باقة اختبار شهرية')
        expect(rows.last.locator('[data-plan-up]')).to_be_focused()
        rows.last.locator('[data-plan-up]').press('Enter')
        expect(rows.first.locator('[data-field=description]')).to_have_value('خضار مجهزة للتجربة')
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
        page.once('dialog',lambda dialog:dialog.accept())
        page.locator('#subscriptionOffersSave').click()
        expect(page.locator('#subscriptionOffersStatus')).to_contain_text('تم حفظ الباقات')
        saved=api.get(url).json()
        assert [plan['name'] for plan in saved['offers']['plans']]==['باقة اختبار شهرية','باقة اختبار أسبوعية']
        page.goto(base,wait_until='load')
        expect(page.locator('.subscriptionPlan h3')).to_have_text(['باقة اختبار شهرية','باقة اختبار أسبوعية'])
        prices = page.locator('.subscriptionPlanPrice')
        expect(prices.first).to_contain_text('شهر')
        expect(prices.last).to_contain_text('أسبوع')
        for width in (320, 1280):
            page.set_viewport_size({'width': width, 'height': 900})
            grid = page.locator('#subscriptionPlanCards')
            assert grid.evaluate("e=>getComputedStyle(e).gridTemplateColumns.split(' ').filter(v=>parseFloat(v)>0).length") == (1 if width == 320 else 2), (width, grid.evaluate("e=>getComputedStyle(e).gridTemplateColumns"))
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    finally:
        api.put(url,params={'revision':saved['revision']},json=original['offers']).raise_for_status()
    page.set_viewport_size({'width':390,'height':900})
    page.goto(shared,wait_until='load')
    expect(page.locator('#toast')).to_contain_text('هذه الباقة غير متاحة حاليًا')
    expect(page.locator('#subscriptionOffers')).to_be_hidden()
    print('PASS: subscription_offer_admin_inquiry_and_hide')


def check_storefront_axe(browser, base):
    """Run axe-core WCAG 2.0/2.1 A+AA on public customer pages at mobile width."""
    catalog = httpx.get(base + '/api/catalog', timeout=20).json()
    paths = ['/', '/boxes', '/offers', '/search?q=%D8%B7%D9%85%D8%A7%D8%B7%D9%85',
             '/about', '/how-we-prepare', '/delivery', '/contact', '/policies', '/privacy', '/terms']
    if catalog.get('categories'):
        paths.append('/category/' + catalog['categories'][0]['id'])
    if catalog.get('products'):
        paths.append('/product/' + catalog['products'][0]['id'])
    context = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=1)
    page = context.new_page()
    axe_source = AXE_PATH.read_text(encoding='utf-8')
    violations = []
    for path in paths:
        page.goto(base + path, wait_until='networkidle')
        page.wait_for_timeout(150)
        page.evaluate(axe_source)
        issues = page.evaluate(
            "async()=>{const r=await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}});"
            "return r.violations.map(v=>({id:v.id,impact:v.impact,nodes:v.nodes.length}))}"
        )
        if issues:
            violations.append({'path': path, 'issues': issues})
    context.close()
    assert not violations, f'Storefront axe violations: {violations}'
    print('PASS: storefront_axe_wcag21aa_390')


def main():
    with tempfile.TemporaryDirectory(prefix='leafreef-browser-') as tmp:
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        base = f'http://127.0.0.1:{port}'
        password = secrets.token_hex(24)
        env = {**os.environ, 'ADMIN_USER': 'browser-qa', 'ADMIN_PASSWORD': password,
               'PUBLIC_URL': f'http://localhost:{port}', 'LEAFREEF_MEDIA': str(Path(tmp)/'media'), 'LEAFREEF_DB': str(Path(tmp)/'store.db'),
               'LEAFREEF_DB_BACKEND': 'sqlite', 'LEAFREEF_DATABASE_URL': '',
               'LEAFREEF_ALLOW_CHECKOUT': '1', 'LEAFREEF_ALLOW_LIVE_PAYMENTS': '0',
               'MOYASAR_SECRET_KEY': ''}
        server = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app',
                                   '--host', '127.0.0.1', '--port', str(port)],
                                  env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            with httpx.Client(base_url=base, timeout=10, trust_env=False, auth=('browser-qa', password), headers={'Origin': base}) as api:
                for _ in range(100):
                    try:
                        if api.get('/api/health').status_code == 200:
                            break
                    except httpx.RequestError:
                        pass
                    assert server.poll() is None, 'Disposable browser server stopped'
                    time.sleep(.1)
                else:
                    raise AssertionError('Disposable browser server did not start')
                ids = []
                for i, size in enumerate([(400,400), (240,600), (640,240), (300,400)]):
                    response = api.post('/api/admin/products', json={'name': f'منتج اختبار الصور {i}',
                        'cat': 'basics', 'weight':150, 'unit':'جم', 'price_halalas':500, 'enabled':True})
                    response.raise_for_status()
                    pid=response.json()['id'];ids.append(pid)
                    image=Image.new('RGBA',size,(0,0,0,0))
                    image.paste((60,130,75,255),(size[0]//4,size[1]//4,size[0]*3//4,size[1]*3//4))
                    stream=BytesIO();image.save(stream,format='PNG')
                    api.post(f'/api/admin/products/{pid}/image',files={'image':('qa.png',stream.getvalue(),'image/png')}).raise_for_status()
                api.put('/api/admin/config',json={'shop_active':False,'whatsapp_active':True,'bank_active':False,'moyasar_active':False,'minimum_halalas':0,'whatsapp':'966500000000','announcement_text':'إعلان اختبار المتجر · استخدم كود الخصم: LEAF10','announcement_enabled':True}).raise_for_status()
                appearance=api.get('/api/admin/appearance').json()
                proof=api.put('/api/admin/appearance/proof',params={'revision':appearance['revision']},json={'first':'توصيل أبها وخميس مشيط','second':'تجهيز حسب اختيارك'})
                proof.raise_for_status()
                copy=api.put('/api/admin/appearance/copy',params={'revision':proof.json()['revision']},json={'eyebrow':'حصاد هذا الأسبوع','headline':'خضار مقطّعة، جاهزة لطبخك','subtitle':'اختر العبوة والتجهيز، ونحن نجهّزها.','footnote':'الصور توضيحية · تعليمات الحفظ على العبوة'})
                copy.raise_for_status()
                api.post('/api/admin/appearance/publish',params={'revision':copy.json()['revision']}).raise_for_status()
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path=os.environ.get("LEAFREEF_BROWSER_EXECUTABLE"))
                    record_lab_performance(browser, base)
                    check_image_priorities(browser, base, api.get('/api/catalog').json())
                    record_catalog_preview(browser, base, api.get('/api/catalog').json())
                    check_catalog_retry(browser, base, api.get('/api/catalog').json())
                    check_catalog_refinements(browser, base, api.get('/api/catalog').json())
                    check_storefront_axe(browser, base)
                    check_storefront_design_system(browser, base, api.get('/api/catalog').json())
                    check_mobile_catalog_affordance(browser, base, api.get('/api/catalog').json())
                    check_product_cards(browser, base, api.get('/api/catalog').json())
                    check_basket_layout(browser, base, api.get('/api/catalog').json())
                    check_banner_collection(browser, base, api.get('/api/catalog').json())
                    context=browser.new_context(http_credentials={'username':'browser-qa','password':password,'origin':base}, reduced_motion='no-preference')
                    page=context.new_page()
                    errors=[];page.on('pageerror',lambda error: errors.append(str(error)))
                    for width in (320,390,768,1280):
                        page.set_viewport_size({'width':width,'height':900})
                        page.goto(base,wait_until='load')
                        page.evaluate('document.fonts.ready')
                        assert page.evaluate("document.fonts.check('400 16px Leafreef')")
                        expect(page.locator('.product')).to_have_count(4)
                        expect(page.locator('#categories [data-category]')).to_have_count(2)
                        expect(page.locator('#landingMedia img')).to_be_visible()
                        assert page.locator('#landingMedia img').get_attribute('src') == page.locator('.pImage img').first.get_attribute('src')
                        page.locator('#landingMedia img').evaluate('img=>img.decode()')
                        expect(page.locator('#search')).to_be_visible()
                        expect(page.locator('.storeQuickLinks a[href="#catalogStart"]')).to_be_visible()
                        assert page.locator('.storeQuickLinks a').first.bounding_box()['height'] >= 44
                        expect(page.locator('.crateShortcut')).to_have_attribute('href','/boxes')
                        page.locator('.catalogShortcut').press('Enter')
                        expect(page.locator('#catalogStart')).to_be_focused()
                        assert page.locator('#productsGrid').evaluate(
                            "grid => getComputedStyle(grid).gridTemplateColumns.split(' ').length"
                        ) == (2 if width >= 900 else 1)
                        journey = page.locator('#preparationJourney')
                        expect(journey).to_be_visible()
                        expect(journey.get_by_role('heading')).to_have_text('من التجهيز إلى مطبخك')
                        expect(journey.locator('.journeyTiles li')).to_have_count(6)
                        expect(journey.locator('.journeyTiles svg')).to_have_count(6)
                        expect(journey.get_by_role('listitem')).to_have_count(6)
                        assert journey.evaluate("section => Boolean(section.compareDocumentPosition(document.getElementById('productsGrid')) & Node.DOCUMENT_POSITION_PRECEDING)")
                        expect(page.locator('#announcementTrack > span')).to_have_count(2)
                        assert page.locator('#announcementText').text_content()=='إعلان اختبار المتجر · استخدم كود الخصم: LEAF10'
                        for image in page.locator('.pImage img').all():
                            image.scroll_into_view_if_needed()
                        page.wait_for_timeout(120)
                        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), f'Store overflow at {width}'
                        for frame in page.locator('.pImage').all():
                            box=frame.bounding_box()
                            assert abs(box['width']/box['height']-(150/132 if width>=900 else 1 if width<=420 else 132/122))<=.05
                        for img in page.locator('.pImage img').all():
                            assert img.evaluate("i=>getComputedStyle(i).objectFit==='cover' && ['normal','multiply'].includes(getComputedStyle(i).mixBlendMode) && i.complete && i.naturalWidth>0")
                        page.locator('.pImage').first.click()
                        expect(page.locator('#customerProduct')).to_be_visible()
                        # R3 compacts dialog media: a bounded, smaller image height.
                        assert 100 <= page.locator('#customerProduct img').bounding_box()['height'] <= 220
                        close_box=page.locator('#closeProduct').bounding_box()
                        assert close_box['width']>=44 and close_box['height']>=44
                        expect(page.locator('#resultCount')).not_to_be_visible()
                        assert page.locator('#customerProduct').evaluate('d=>d.scrollWidth<=d.clientWidth')
                        image_box=page.locator('#customerProductContent img').bounding_box()
                        assert image_box['height']<=220, 'Product photo must fit its viewport'
                        close_box=page.locator('#closeProduct').bounding_box()
                        assert close_box['width']>=44 and close_box['height']>=44
                        page.locator('#customerProduct').evaluate('d=>d.scrollTop=d.scrollHeight')
                        expect(page.locator('#customerProduct .pBottom')).to_be_in_viewport()
                        page.locator('#customerProduct').evaluate('d=>d.scrollTop=0')
                        page.locator('#closeProduct').click()
                        assert page.locator('.product').first.evaluate("e=>getComputedStyle(e).borderRadius") == '24px'
                        assert page.locator('.searchBox').evaluate("e=>getComputedStyle(e).borderRadius") == '999px'
                        print(f'PASS: store_and_photo_layout_{width}')
                    page.set_viewport_size({'width':320,'height':900})
                    page.locator('#search').fill('١ الصور ١٥٠جم')
                    expect(page.locator('.product')).to_have_count(1)
                    expect(page.locator('.productName')).to_have_text('منتج اختبار الصور 1')
                    expect(page.locator('#resultCount')).to_have_text('نتائج البحث: 1')
                    page.locator('#categories [data-category="basics"]').click()
                    page.locator('#search').fill('غير متوفر')
                    expect(page.locator('#resultCount')).to_have_text('نتائج البحث: 0')
                    page.locator('#searchAllCategories').click()
                    expect(page.locator('#search')).to_have_value('غير متوفر')
                    expect(page.locator('#search')).to_be_focused()
                    expect(page.locator('#categories [data-category="all"]')).to_have_attribute('aria-pressed','true')
                    page.locator('#resetFilters').click()
                    expect(page.locator('#resultCount')).to_be_hidden()
                    expect(page.locator('.product')).to_have_count(4)
                    check_published_appearance(page, api, base)
                    expect(page.locator('#storeAnnouncement')).to_be_visible()
                    expect(page.locator('#announcementTrack > span')).to_have_count(2)
                    expect(page.locator('#announcementCopy')).to_have_attribute('aria-hidden','true')
                    expect(page.locator('#announcementText bdi')).to_have_text('LEAF10')
                    expect(page.locator('#announcementText bdi')).to_have_attribute('dir','ltr')
                    assert page.locator('#announcementPause').bounding_box()['height'] >= 44
                    expect(page.locator('#storeHeadline')).to_contain_text('خضار مقطّعة، جاهزة لطبخك')
                    expect(page.locator('#storeEyebrow')).to_have_text('حصاد هذا الأسبوع')
                    expect(page.locator('#storeSubtitle')).to_contain_text('اختر العبوة والتجهيز')
                    track = page.locator('#announcementTrack')
                    assert track.evaluate('''async node => {
                        const start = node.getBoundingClientRect().x;
                        await new Promise(resolve => setTimeout(resolve, 150));
                        const track = node.getBoundingClientRect();
                        const window = node.parentElement.getBoundingClientRect();
                        const ok = track.x < start && track.left <= window.left + 1 && track.right >= window.right - 1;
                        if (!ok) node.dataset.debug = [start, track.x, track.left, window.left, track.right, window.right, getComputedStyle(node).animationName].join(',');
                        return ok;
                    }'''), ('Announcement should move horizontally', track.evaluate('n=>n.dataset.debug'))
                    page.set_viewport_size({'width':320,'height':900})
                    page.locator('#announcementPause').click()
                    expect(page.locator('#announcementPause')).to_have_attribute('aria-pressed','true')
                    assert page.locator('#announcementTrack').evaluate("e=>getComputedStyle(e).animationName") == 'none'
                    expect(page.locator('#announcementCopy')).to_be_hidden()
                    expect(page.locator('#announcementText bdi')).to_be_in_viewport()
                    page.locator('#announcementPause').click()
                    expect(page.locator('#announcementPause')).to_have_attribute('aria-pressed','false')
                    assert page.locator('#announcementTrack').evaluate("e=>getComputedStyle(e).animationPlayState") == 'running'
                    page.emulate_media(reduced_motion='reduce')
                    assert page.locator('#announcementTrack').evaluate("e=>getComputedStyle(e).animationName") == 'none'
                    expect(page.locator('#announcementPause')).to_be_hidden()
                    expect(page.locator('#announcementCopy')).to_be_hidden()
                    page.set_viewport_size({'width':390,'height':900})
                    page.goto(base+'/admin',wait_until='load')
                    page.locator('[data-panel="products"]').click()
                    page.locator('#manageCategories').click()
                    category=page.locator('.categoryItem[data-cid="basics"]')
                    category.locator('.categoryEditButton').click()
                    expect(page.locator('#categoryEditor')).to_be_visible()
                    page.locator('#categoryName').fill('أساسيات الاختبار')
                    page.locator('#categoryEmoji').fill('🥕')
                    page.locator('#categoryDescription').fill('خضار مجهزة للطبخ اليومي')
                    page.locator('#saveCategory').click()
                    expect(category.locator('strong')).to_have_text('🥕 أساسيات الاختبار')
                    expect(category.locator('.micro')).to_have_text('خضار مجهزة للطبخ اليومي')
                    persisted=next(c for c in api.get('/api/catalog').json()['categories'] if c['id']=='basics')
                    assert persisted['emoji']=='🥕'
                    assert persisted['description']=='خضار مجهزة للطبخ اليومي'
                    for width in (320,768):
                        page.set_viewport_size({'width':width,'height':900})
                        overflow = page.evaluate("""() => [...document.querySelectorAll('body *')].filter(e=>e.getBoundingClientRect().right>innerWidth+1||e.getBoundingClientRect().left<-1).slice(0,4).map(e=>e.tagName+'.'+e.className+':'+Math.round(e.getBoundingClientRect().left)+'..'+Math.round(e.getBoundingClientRect().right))""")
                        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), ('Category controls overflow', width, overflow)
                    category.locator('.categoryVisibilityButton').click()
                    expect(category.locator('.categoryState')).to_have_text('مخفي')
                    assert all(c['id']!='basics' for c in api.get('/api/catalog').json()['categories'])
                    category.locator('.categoryVisibilityButton').click()
                    expect(category.locator('.categoryState')).to_have_text('ظاهر للعميل')
                    page.locator('#addCategory').click()
                    page.locator('#categoryName').fill('قسم فارغ للاختبار')
                    expect(page.locator('#categoryEnabled')).not_to_be_checked()
                    page.locator('#saveCategory').click()
                    expect(page.locator('#categoryEditor')).not_to_be_visible()
                    empty=next(c for c in api.get('/api/admin/data').json()['categories'] if c['name']=='قسم فارغ للاختبار')
                    empty_row=page.locator('.categoryItem[data-cid="'+empty['id']+'"]')
                    empty_row.locator('.categoryVisibilityButton').click()
                    expect(empty_row.locator('.categoryState')).to_have_text('ظاهر للعميل')
                    assert any(c['id']==empty['id'] for c in api.get('/api/catalog').json()['categories'])
                    page.once('dialog',lambda dialog:dialog.accept())
                    category.locator('.categoryArchiveButton').click()
                    expect(category).to_have_count(0)
                    assert not api.get('/api/catalog').json()['products']
                    page.locator('#categoryView').select_option('archived')
                    expect(category.locator('.categoryState')).to_have_text('محذوف')
                    category.locator('.categoryRestoreButton').click()
                    expect(category).to_have_count(0)
                    page.locator('#categoryView').select_option('active')
                    expect(category.locator('.categoryState')).to_have_text('مخفي')
                    category.locator('.categoryVisibilityButton').click()
                    expect(category.locator('.categoryState')).to_have_text('ظاهر للعميل')
                    page.set_viewport_size({'width':390,'height':900})
                    print('PASS: category_create_edit_hide_show_archive_restore_mobile')
                    row=page.locator(f'[data-pid="{ids[0]}"]')
                    opener=row.locator('.productEdit')
                    opener.focus()
                    page.keyboard.press('Enter')
                    expect(page.locator('#editProductName')).to_be_focused()
                    page.keyboard.press('Escape')
                    expect(page.locator('#productEditor')).to_be_hidden()
                    expect(opener).to_be_focused()
                    opener.click()
                    page.locator('#closeProductEditor').click()
                    expect(opener).to_be_focused()
                    old_opener=opener.element_handle()
                    row.locator('.productEdit').click()
                    # productOptions is now an always-visible <section>, not a <details>.
                    expect(page.locator('#productOptions')).to_be_visible()
                    # Inventory/display is secondary; open it before editing stock.
                    page.locator('#productEditor details.editorExtras', has=page.locator('#trackBaseStock')).locator('summary').click()
                    expect(page.locator('#trackBaseStock')).to_be_visible()
                    expect(page.locator('#trackBaseStock')).not_to_be_checked()
                    expect(page.locator('#baseStock')).to_be_disabled()
                    page.locator('#trackBaseStock').check()
                    page.locator('#baseStock').fill('7')
                    page.locator('#saveProductDetails').click()
                    expect(page.locator('#productEditor')).not_to_be_visible()
                    page.wait_for_function('(old) => !old.isConnected', arg=old_opener)
                    expect(opener).to_be_focused()
                    print('PASS: product_editor_restores_focus_to_replaced_opener')
                    row.locator('.quickStock > summary').click()
                    stock_field = row.locator('.prodStock[data-package="default"]')
                    expect(stock_field).to_have_value('7')
                    stock_field.fill('8')
                    row.locator('.productSave').click()
                    expect(row.locator('.productSave')).to_be_hidden()
                    assert next(p for p in api.get('/api/admin/data').json()['products']
                                if p['id']==ids[0])['options']['stock']==8

                    page.locator(f'[data-pid="{ids[0]}"] .productEdit').click()
                    page.locator('#stockAdjustmentPanel > summary').click()
                    expect(page.locator('#stockAdjustmentPanel')).to_be_visible()
                    page.locator('#stockAdjustVariant').select_option('default')
                    page.locator('#stockAdjustDelta').fill('2')
                    page.locator('#stockAdjustReason').select_option('receipt')
                    page.locator('#stockAdjustNote').fill('استلام اختبار')
                    page.locator('#saveStockAdjustment').click()
                    page.wait_for_timeout(1500)
                    expect(page.locator('#stockAdjustStatus')).to_contain_text('تم تسجيل الحركة')
                    page.evaluate("document.getElementById('productEditor').close()")
                    expect(page.locator('#productEditor')).to_be_hidden()
                    page.reload(wait_until='load')
                    page.locator('[data-panel="products"]').click()
                    page.locator(f'[data-pid="{ids[0]}"] .productEdit').click()
                    # productOptions is now an always-visible <section>, not a <details>.
                    expect(page.locator('#productOptions')).to_be_visible()
                    # Inventory/display is secondary; open it before editing stock.
                    page.locator('#productEditor details.editorExtras', has=page.locator('#trackBaseStock')).locator('summary').click()
                    expect(page.locator('#trackBaseStock')).to_be_visible()
                    expect(page.locator('#trackBaseStock')).to_be_checked()
                    expect(page.locator('#baseStock')).to_have_value('10')
                    page.locator('#trackBaseStock').uncheck()
                    page.locator('#saveProductDetails').click()
                    expect(page.locator('#productEditor')).not_to_be_visible()
                    saved=next(p for p in api.get('/api/admin/data').json()['products'] if p['id']==ids[0])
                    assert saved['options']['stock'] is None
                    page.locator(f'[data-pid="{ids[1]}"] .productEdit').click()
                    page.locator('#productEditor details.editorExtras', has=page.locator('#editProductUnit')).locator('summary').click()
                    expect(page.locator('#editProductUnit')).to_be_visible()
                    page.locator('#editProductUnit').select_option('كجم')
                    expect(page.locator('#editProductWeight')).to_have_value('0.15')
                    page.locator('#editProductWeight').fill('1.5')
                    page.locator('#suggestDescription').click()
                    expect(page.locator('#editProductDescription')).to_have_value(re.compile('.*1.5 كجم.*'))
                    # productOptions is now an always-visible <section>, not a <details>.
                    expect(page.locator('#productOptions')).to_be_visible()
                    page.locator('#addVariant').click()
                    variant=page.locator('#variantRows [data-vid]').last
                    variant.locator('.vName').fill('عبوة صغيرة')
                    variant.locator('.vUnit').select_option('كجم')
                    variant.locator('.vWeight').fill('0.5')
                    variant.locator('.vPrice').fill('12')
                    variant.locator('.vEnabled').check()
                    page.locator('#addModifier').click()
                    modifier=page.locator('#modifierRows [data-mid]').last
                    modifier.locator('.mName').fill('شرائح')
                    modifier.locator('.mExtra').fill('1')
                    modifier.locator('.mEnabled').check()
                    page.locator('#saveProductDetails').click()
                    expect(page.locator('#productEditor')).not_to_be_visible()
                    weighted=next(p for p in api.get('/api/admin/data').json()['products'] if p['id']==ids[1])
                    assert weighted['weight']==1500 and weighted['unit']=='جم'
                    assert weighted['options']['variants'][0]['weight']==500
                    assert weighted['options']['variants'][0]['price_halalas']==1200
                    page.locator(f'[data-pid="{ids[1]}"] .productEdit').click()
                    page.locator('#productEditor details.editorExtras', has=page.locator('#editProductUnit')).locator('summary').click()
                    expect(page.locator('#editProductUnit')).to_be_visible()
                    expect(page.locator('#editProductUnit')).to_have_value('كجم')
                    expect(page.locator('#editProductWeight')).to_have_value('1.5')
                    expect(page.locator('#suggestDescription')).to_be_disabled()
                    page.locator('#editProductUnit').select_option('جم')
                    expect(page.locator('#editProductWeight')).to_have_value('1500')
                    page.locator('#editProductUnit').select_option('كجم')
                    expect(page.locator('#editProductWeight')).to_have_value('1.5')
                    page.locator('#saveProductDetails').click()
                    expect(page.locator('#productEditor')).not_to_be_visible()
                    print('PASS: kilogram_base_and_variant_editor_save_reload')
                    # Adding a package auto-switches to explicit packages and it persists;
                    # reverting to legacy keeps the configured package intact.
                    explicit=next(p for p in api.get('/api/admin/data').json()['products'] if p['id']==ids[1])
                    assert explicit['options']['package_mode']=='explicit'
                    assert explicit['options']['variants'][0]['enabled'] is True
                    page.locator(f'[data-pid="{ids[1]}"] .productEdit').click()
                    expect(page.locator('#useExplicitPackages')).to_be_checked()
                    page.locator('#useExplicitPackages').uncheck()
                    page.locator('#saveProductDetails').click()
                    expect(page.locator('#productEditor')).not_to_be_visible()
                    legacy=next(p for p in api.get('/api/admin/data').json()['products'] if p['id']==ids[1])
                    assert legacy['options']['package_mode']=='legacy'
                    assert legacy['options']['variants'][0]['enabled'] is True
                    print('PASS: explicit_packages_toggle_persists_and_reverts')
                    # R3.1 visual evidence: multiple collapsed packages, one expanded,
                    # preparation section, Arabic upload, and secondary delete.
                    current=next(p for p in api.get('/api/admin/data').json()['products'] if p['id']==ids[1])
                    options=current['options']
                    options['variants'].append({'id':'v2','name':'عبوة متوسطة','weight':750,'price_halalas':1800,'stock':None,'enabled':True})
                    options['variants'].append({'id':'v3','name':'عبوة كبيرة','weight':1000,'price_halalas':2400,'stock':None,'enabled':True})
                    api.put('/api/admin/products/'+ids[1],json={'options':options}).raise_for_status()
                    page.evaluate('reload()')
                    shots=Path('browser-evidence')
                    shots.mkdir(exist_ok=True)
                    page.locator(f'[data-pid="{ids[1]}"] .productEdit').click()
                    expect(page.locator('#productOptions')).to_be_visible()
                    assert page.locator('#variantRows details.variantEdit').count()>=3
                    assert page.locator('#productEditor .dialogActions #archiveProduct').count()==0
                    assert page.locator('#productEditor details',has=page.locator('#archiveProduct')).count()==1
                    expect(page.locator('#pickProductImage')).to_have_text('اختيار صورة من الجهاز')
                    for width in (320,390):
                        page.set_viewport_size({'width':width,'height':1200})
                        page.locator('#productOptions').scroll_into_view_if_needed()
                        page.screenshot(path=str(shots/f'admin-editor-{width}.png'))
                    first_variant=page.locator('#variantRows details.variantEdit').first
                    first_variant.locator(':scope > summary').click()
                    expect(first_variant.locator('.vName')).to_be_visible()
                    page.set_viewport_size({'width':390,'height':1200})
                    page.screenshot(path=str(shots/'admin-editor-expanded-390.png'))
                    page.locator('#modifierRows').scroll_into_view_if_needed()
                    expect(page.locator('#modifierRows details.modifierEdit').first.locator(':scope > summary')).to_be_visible()
                    page.screenshot(path=str(shots/'admin-preparation-390.png'))
                    upload=BytesIO();Image.new('RGB',(240,240),(234,154,44)).save(upload,'PNG')
                    page.locator('#editProductImage').set_input_files({'name':'qa-upload.png','mimeType':'image/png','buffer':upload.getvalue()})
                    expect(page.locator('#editProductImageName')).to_have_text('qa-upload.png')
                    page.locator('#saveProductDetails').click()
                    expect(page.locator('#productEditor')).not_to_be_visible()
                    uploaded=next(p for p in api.get('/api/admin/data').json()['products'] if p['id']==ids[1])
                    assert uploaded['image'].startswith('/media/')
                    page.locator(f'[data-pid="{ids[1]}"] .productEdit').click()
                    page.set_viewport_size({'width':390,'height':1200})
                    page.locator('#editCurrentImage').scroll_into_view_if_needed()
                    page.screenshot(path=str(shots/'admin-upload-390.png'))
                    page.keyboard.press('Escape')
                    expect(page.locator('#productEditor')).to_be_hidden()
                    print('PASS: admin_collapsed_packages_arabic_upload_and_secondary_delete')
                    page.locator('#newProductShortcut').click()
                    # productOptions is now an always-visible <section>, not a <details>.
                    expect(page.locator('#productOptions')).to_be_visible()
                    expect(page.locator('#trackBaseStock')).not_to_be_checked()
                    assert page.locator('#productEditor').evaluate('d=>d.scrollWidth<=d.clientWidth')
                    page.keyboard.press('Escape')
                    expect(page.locator('#newProductShortcut')).to_be_focused()
                    check_csrf_retry(page, api, ids[0])
                    assert not errors, 'Browser JavaScript errors occurred'
                    print('PASS: admin_optional_inventory_save_reload_and_new_product')
                    # Synthetic tracking response exercises the actual confirmation DOM only.
                    import json
                    tracking = {'id':'QA-ORDER','status':'awaiting_confirmation','fulfilment':'new',
                                'method':'whatsapp','subtotal':5000,'shipping':1000,'total':6000,
                                'items':[{'id':ids[0],'variant_id':'default','name':'منتج اختبار','quantity':2,'unit_halalas':500}],
                                'whatsapp_url':'https://wa.me/966500000000?text=QA-ORDER'}
                    page.route('**/api/orders/QA-ORDER?token=synthetic',lambda route:route.fulfill(
                        status=200,content_type='application/json',body=json.dumps(tracking)))
                    for width in (320,390,768,1280):
                        page.set_viewport_size({'width':width,'height':900})
                        page.goto(base+'/status?ref=QA-ORDER&token=synthetic',wait_until='load')
                        expect(page.locator('#priceSummary')).to_be_visible()
                        expect(page.locator('#trackingOverview')).to_be_visible()
                        expect(page.locator('#orderDiscountRow')).to_be_hidden()
                        assert page.locator('#refreshStatus').bounding_box()['height'] >= 44
                        expect(page.locator('#orderTitle')).to_have_text('استلمنا طلبك')
                        expect(page.locator('#waLink')).to_have_attribute('href',tracking['whatsapp_url'])
                        expect(page.locator('#orderProgress [aria-current="step"]')).to_have_text('الاستلام')
                        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                        expect(page.locator('#status')).not_to_be_visible()
                        expect(page.locator('#paymentHeading')).not_to_be_visible()
                        expect(page.locator('#repeatOrder')).to_be_visible()
                    page.set_viewport_size({'width':320,'height':900})
                    page.goto(base+'/?repeat=QA-ORDER&token=synthetic',wait_until='load')
                    expect(page.locator('#repeatOrderDialog')).to_be_visible()
                    expect(page.locator('#repeatOrderItems li')).to_have_count(1)
                    page.locator('#confirmRepeatOrder').click()
                    expect(page.locator('#cartCount')).to_have_text('2')
                    expect(page.locator('#repeatOrderDialog')).not_to_be_visible()
                    page.goto(base+'/status?ref=QA-ORDER&token=synthetic&extra=discard#ignored')
                    context.grant_permissions(['clipboard-read','clipboard-write'],origin=base)
                    copy_tracking = page.locator('#copyTrackingLink')
                    expect(copy_tracking).to_be_visible()
                    copy_tracking.click()
                    expect(page.locator('#trackingCopyFeedback')).to_have_text('تم نسخ رابط المتابعة.')
                    expected_tracking_url = base+'/status?ref=QA-ORDER&token=synthetic'
                    assert page.evaluate('navigator.clipboard.readText()') == expected_tracking_url
                    page.evaluate("Object.defineProperty(navigator,'clipboard',{value:{writeText:async()=>{throw Error('denied')}}})")
                    copy_tracking.click()
                    field = page.locator('#trackingCopyUrl')
                    expect(field).to_have_value(expected_tracking_url)
                    expect(field).to_be_focused()
                    assert field.evaluate('e=>e.readOnly&&e.selectionEnd===e.value.length')
                    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                    tracking['fulfilment']='accepted'
                    page.evaluate("""() => {
                        const now = Date.now;
                        Date.now = () => now() + 31_000;
                        document.dispatchEvent(new Event('visibilitychange'));
                    }""")
                    expect(page.locator('#orderProgress [aria-current="step"]')).to_have_text('القبول')
                    print('PASS: tracking_refresh_on_return_to_visible_page')
                    for state, label in (('preparing','التجهيز'),
                                         ('delivering','التوصيل'),('delivered','التسليم')):
                        tracking['fulfilment']=state
                        page.locator('#refreshStatus').click()
                        expect(page.locator('#orderProgress [aria-current="step"]')).to_have_text(label)
                        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                    expect(page.locator('#orderProgress [data-complete]')).to_have_count(4)
                    tracking['fulfilment']='canceled'
                    page.locator('#refreshStatus').click()
                    expect(page.locator('#orderProgress')).to_be_hidden()
                    expect(page.locator('#fulfilment')).to_have_text('أُلغي طلبك')
                    tracking['total'] = -1
                    page.locator('#refreshStatus').click()
                    expect(page.locator('#statusError')).to_be_visible()
                    expect(page.locator('#trackingOverview')).to_be_hidden()
                    expect(page.locator('#number')).to_be_hidden()
                    expect(page.locator('#priceSummary')).to_be_hidden()
                    expect(page.locator('#waLink')).to_be_hidden()
                    tracking['total'] = 6000
                    page.locator('#refreshStatus').click()
                    expect(page.locator('#trackingOverview')).to_be_visible()
                    expect(page.locator('#statusError')).to_be_hidden()
                    page.goto(base+'/status?ref=QA-ORDER')
                    expect(page.locator('#statusError')).to_contain_text('رسالة تأكيد الطلب')
                    expect(page.locator('#refreshStatus')).to_be_hidden()
                    print('PASS: confirmation_totals_layout_and_order_whatsapp_link')
                    # Full city administration -> checkout -> saved order, synthetic data only.
                    page.goto(base+'/admin#admin/shipping',wait_until='load')
                    page.locator('#newCity').fill('مدينة اختبار')
                    page.locator('#newFee').fill('10')
                    page.locator('#addZone').click()
                    expect(page.locator('#zonesRows .zoneCity').first).to_have_value('مدينة اختبار')
                    cities=api.get('/api/catalog').json()['cities']
                    assert len(cities)==1
                    settings={'shop_active':True,'whatsapp_active':True,'bank_active':False,
                              'moyasar_active':False,'minimum_halalas':0,'whatsapp':'966500000000',
                              'storefront_delivery_policy':'التوصيل في الموعد المختار',
                              'storefront_returns_policy':'الاسترجاع خلال يوم من الاستلام',
                              'storefront_privacy_policy':'خصوصية بيانات العميل محفوظة',
                              'storefront_terms':'شروط الشراء المعتمدة'}
                    opening=api.put('/api/admin/config',json=settings)
                    if opening.status_code==409:
                        # UI-created QA products may still lack launch content;
                        # the gate must say so, then the audited owner override
                        # (synthetic data only) lets the journey continue.
                        detail=opening.json()['detail']
                        assert detail['code']=='launch_blocked' and detail['blockers'], detail
                        print('PASS: launch gate blocks incomplete QA content:',
                              [b['code'] for b in detail['blockers']])
                        settings['launch_override_reason']='فتح متجر اصطناعي لاختبار المتصفح فقط'
                        api.put('/api/admin/config',json=settings).raise_for_status()
                    else:
                        opening.raise_for_status()
                    second_city={'city':'مدينة اشتراكات ثانية','fee_halalas':1200,'enabled':True}
                    created=api.post('/api/admin/cities',json=second_city)
                    created.raise_for_status()
                    try:
                        check_subscription_offers(page, api, base)
                    finally:
                        second_city['enabled']=False
                        api.put('/api/admin/cities/'+created.json()['id'],json=second_city).raise_for_status()
                    # Storefront focus: restore to the exact opener (name vs photo)
                    # after a plain close and after a quantity-change re-render,
                    # for both button kinds, asserted on the full selector.
                    page.set_viewport_size({'width':390,'height':900})
                    page.goto(base,wait_until='load')
                    assert any(p2['id']==ids[0] and p2['enabled'] and p2['price_halalas']>0
                               for p2 in api.get('/api/catalog').json()['products'])
                    for kind, selector in (('photo','.pImage'), ('name','.productName')):
                        # 1) close without a grid re-render: the same opener stays focused.
                        page.reload(wait_until='load')
                        opener=page.locator(f'{selector}[data-product="{ids[0]}"]')
                        opener.focus()
                        page.keyboard.press('Enter')
                        expect(page.locator('#customerProduct')).to_be_visible()
                        page.keyboard.press('Escape')
                        expect(page.locator('#customerProduct')).not_to_be_visible()
                        expect(page.locator(f'{selector}[data-product="{ids[0]}"]')).to_be_focused()
                        # 2) close after a quantity change re-renders the grid behind the dialog.
                        page.reload(wait_until='load')
                        opener=page.locator(f'{selector}[data-product="{ids[0]}"]')
                        opener.focus()
                        page.keyboard.press('Enter')
                        expect(page.locator('#customerProduct')).to_be_visible()
                        page.locator('#customerProduct button[data-delta="1"]').click()
                        expect(page.locator('#customerProduct')).to_be_visible()
                        page.keyboard.press('Escape')
                        expect(page.locator('#customerProduct')).not_to_be_visible()
                        expect(page.locator(f'{selector}[data-product="{ids[0]}"]')).to_be_focused()
                        page.evaluate('app.cart={}; saveCart();')
                    print('PASS: storefront_focus_restores_name_and_photo_after_plain_and_rerender')
                    page.set_viewport_size({'width':390,'height':900})
                    page.goto(base,wait_until='load')
                    page.locator(f'.pImage[data-product="{ids[1]}"]').click()
                    for width in (320,390,768):
                        page.set_viewport_size({'width':width,'height':900})
                        assert page.locator('#customerProduct').evaluate('d=>d.scrollWidth<=d.clientWidth')
                        grid = page.locator('#customerProduct .productChoices').first
                        cols = grid.evaluate("e=>getComputedStyle(e).gridTemplateColumns.split(' ').length")
                        assert cols == (1 if width <= 390 else 2), (width, cols)
                        assert all(card.bounding_box()['height'] >= 52 for card in grid.locator('.choiceCard').all())
                    page.set_viewport_size({'width': 768, 'height': 400})
                    expect(page.locator('#customerProduct .pBottom')).to_have_css('position', 'static')
                    page.set_viewport_size({'width':390,'height':900})
                    expect(page.locator('#customerProduct .pBottom')).to_have_css('position', 'sticky')
                    vid=weighted['options']['variants'][0]['id']
                    mid=weighted['options']['modifiers'][0]['id']
                    page.locator('input[name="variantChoice"][value="'+vid+'"]').check()
                    page.locator('input[name="modifierChoice"][value="'+mid+'"]').check()
                    selected_price = (weighted['options']['variants'][0]['price_halalas']+
                                      weighted['options']['modifiers'][0]['extra_halalas'])
                    expected_price = page.evaluate('amount => formatCustomerMoney(amount)', selected_price)
                    expect(page.locator('#customerProductContent .priceBlock')).to_contain_text('سعر العبوة بعد التجهيز')
                    expect(page.locator('#customerProductContent .priceBlock .price')).to_have_text(expected_price)
                    chosen_package = page.locator('.choiceCard', has=page.locator('input[name="variantChoice"][value="'+vid+'"]'))
                    expect(chosen_package.locator('.choicePrice')).to_have_text(expected_price)
                    expect(page.locator('#productChoiceStatus')).to_have_text('سعر العبوة بعد التجهيز، '+expected_price)
                    expect(page.locator('input[name="variantChoice"][value="'+vid+'"]')).to_be_checked()

                    shots=Path('browser-evidence')
                    shots.mkdir(exist_ok=True)
                    for shot_width in (320,390,768,1440):
                        page.set_viewport_size({'width':shot_width,'height':900})
                        page.locator('#customerProduct').evaluate('d=>d.scrollTop=0')
                        page.screenshot(path=str(shots/f'product-{shot_width}.png'))
                        page.locator('#customerProduct').evaluate('d=>d.scrollTop=d.scrollHeight')
                        page.screenshot(path=str(shots/f'product-{shot_width}-scrolled.png'))
                    page.set_viewport_size({'width':390,'height':900})
                    page.locator('#customerProduct').evaluate('d=>d.scrollTop=0')
                    expected_price=page.evaluate('money(1300)')
                    expect(page.locator('#customerProduct .price')).to_have_text(expected_price)
                    page.locator('#customerProduct .addBtn').click()
                    expect(page.locator('#customerProduct .qtyRow')).to_be_visible()
                    page.locator('#customerProduct button[data-delta="1"]').click()
                    expect(page.locator('#customerProduct .lineTotal')).to_be_visible()
                    page.evaluate("(pid) => { toProduct(pid).options.variants[0].stock=2; showProduct(pid); }", ids[1])
                    expect(page.locator('#customerProduct button[data-delta="1"]')).to_be_disabled()
                    expect(page.locator('#customerProduct')).to_contain_text('وصلت للكمية المتاحة')
                    page.locator('#customerProduct button[data-delta="-1"]').click()
                    expect(page.locator('#customerProduct button[data-delta="1"]')).to_be_enabled()
                    page.locator('#customerProduct button[data-delta="1"]').click()
                    expect(page.locator('#customerProduct button[data-delta="-1"]')).to_be_focused()
                    page.evaluate("(pid) => { toProduct(pid).options.variants[0].stock=null; showProduct(pid); }", ids[1])

                    for cart_width in (320,390):
                        page.set_viewport_size({'width':cart_width,'height':900})
                        page.locator('#customerProduct').evaluate('d=>d.scrollTop=d.scrollHeight')
                        page.screenshot(path=str(shots/f'product-cart-{cart_width}.png'))
                    page.set_viewport_size({'width':390,'height':900})
                    page.locator('#closeProduct').click()
                    page.locator('#modernCartButton' if page.viewport_size['width'] <= 700 else '#openCart').click()
                    page.locator('[data-edit-choice]').click()
                    page.locator('input[name="variantChoice"][value="default"]').check()
                    page.locator('#closeProduct').click()
                    expect(page.locator('#cartOverlay')).to_be_visible()
                    expect(page.locator('#basketSubtotal')).to_have_text(page.evaluate('money(2600)'))
                    page.locator('[data-edit-choice]').click()
                    page.locator('input[name="variantChoice"][value="default"]').check()
                    page.locator('#saveCartChoice').click()
                    expect(page.locator('#cartOverlay')).to_be_visible()
                    expect(page.locator('#basketSubtotal')).to_have_text(page.evaluate('money(1200)'))
                    page.locator('[data-edit-choice]').click()
                    page.locator('input[name="variantChoice"][value="'+vid+'"]').check()
                    page.locator('#saveCartChoice').click()
                    expect(page.locator('#basketSubtotal')).to_have_text(page.evaluate('money(2600)'))
                    expect(page.locator('#basketCity')).to_be_visible()
                    assert page.locator('#basketCity').bounding_box()['height']>=44
                    page.locator('#basketCity').select_option(cities[0]['id'])
                    expect(page.locator('#basketGrandTotal')).to_have_text(page.evaluate('money(3600)'))
                    page.evaluate("() => { app.cart[Object.keys(app.cart)[0]].unit_halalas=1200;cartUI(); }")
                    expect(page.locator('#cartLines .cartPrice del')).to_have_text(page.evaluate('money(2400)'))
                    expect(page.locator('#cartLines .cartPrice strong')).to_contain_text(page.evaluate('money(2600)'))
                    expect(page.locator('#continueCheckout')).to_be_disabled()
                    page.locator('#acceptCartPrices').click()
                    expect(page.locator('#cartLines .cartPrice del')).to_have_count(0)
                    expect(page.locator('#continueCheckout')).to_be_focused()
                    page.locator('#continueCheckout').click()
                    expect(page.locator('#basketCity')).not_to_be_visible()
                    expect(page.locator('#deliverySummary')).to_contain_text(cities[0]['city'])
                    page.locator('#changeCity').click()
                    expect(page.locator('#basketCity')).to_be_visible()
                    expect(page.locator('#basketCity')).to_have_value(cities[0]['id'])
                    page.locator('#continueCheckout').click()
                    expect(page.locator('#paymentOptionsHeading')).not_to_be_visible()
                    choose_delivery_slot(page)
                    page.locator('#customer').fill('عميل اختبار')
                    page.locator('#phone').fill('0500000000')
                    page.locator('.deliveryExtras summary').click()
                    page.locator('#locationUrl').fill('https://maps.app.goo.gl/synthetic')
                    expect(page.locator('#submitOrder')).to_contain_text('إرسال الطلب —')
                    product_path = '/api/admin/products/'+ids[1]
                    current_options = next(p['options'] for p in api.get('/api/admin/data').json()['products'] if p['id']==ids[1])
                    current_options['variants'][0]['stock'] = 1
                    api.put(product_path,json={'options': current_options}).raise_for_status()
                    page.locator('#submitOrder').click()
                    review_notice = page.locator('#basketReviewNotice')
                    expect(review_notice).to_be_focused()
                    expect(review_notice).to_contain_text('الكمية المطلوبة غير متوفرة')
                    expect(page.locator('#cartLines')).to_contain_text('في السلة 2 عبوة من هذا الحجم، والمتاح 1')
                    expect(page.locator('#continueCheckout')).to_be_disabled()
                    assert not api.get('/api/admin/data').json()['orders']
                    page.locator('[data-fit-stock]').click()
                    expect(page.locator('#cartLines [data-delta="-1"]')).to_be_focused()
                    expect(page.locator('#cartLines')).not_to_contain_text('المتاح 1')
                    expect(page.locator('#basketSubtotal')).to_have_text(page.evaluate('money(1300)'))
                    current_options = next(p['options'] for p in api.get('/api/admin/data').json()['products'] if p['id']==ids[1])
                    current_options['variants'][0]['stock'] = None
                    api.put(product_path,json={'options': current_options}).raise_for_status()
                    page.evaluate('refreshCartCatalog()')
                    page.locator('#cartLines [data-delta="1"]').click()
                    page.locator('#continueCheckout').click()
                    expect(page.locator('#customer')).to_have_value('عميل اختبار')
                    choose_delivery_slot(page)
                    page.locator('#submitOrder').click()
                    page.wait_for_url(re.compile(r'/status\?ref='))
                    expect(page.locator('#priceSummary')).to_be_visible()
                    expect(page.locator('#orderItems')).to_contain_text('شرائح')
                    saved_order=api.get('/api/admin/data').json()['orders'][0]
                    assert saved_order['shipping']==1000 and saved_order['total']==3600
                    assert saved_order['delivery_date'] and saved_order['delivery_city']==cities[0]['city']
                    line=json.loads(saved_order['items_json'])[0]
                    assert line['weight']==500 and line['variant_id']==vid and line['quantity']==2
                    assert line['modifiers'][0]['id']==mid and line['unit_halalas']==1300
                    assert saved_order['address']==''
                    assert 'maps.app.goo.gl/synthetic' in saved_order['notes']
                    assert saved_order['id'] in page.locator('#waLink').get_attribute('href')
                    page.goto(base+'/admin#admin/orders',wait_until='load')
                    card=page.locator('tr[data-oid="'+saved_order['id']+'"]')
                    card.locator('.orderCard > summary').click()
                    expect(card.locator('.manualVerified,.bankVerified,.orderSave,.orderNote')).to_have_count(0)
                    expect(card.locator('a[href^="https://wa.me/"]')).to_be_visible()
                    expect(page.locator('#preparationSummary')).to_contain_text('1 طلب مفتوح')
                    card.locator('.includePreparation').uncheck()
                    expect(page.locator('#preparationSummary')).to_contain_text('0 طلب مفتوح')
                    card.locator('.includePreparation').check()
                    expect(page.locator('#preparationSummary')).to_contain_text('1 طلب مفتوح')
                    page.once('dialog',lambda dialog:dialog.accept())
                    card.locator('.completeManualOrder').click()
                    expect(page.locator('tr[data-oid="'+saved_order['id']+'"] .orderCard > summary')).to_contain_text('مكتمل')
                    completed=api.get('/api/admin/data').json()['orders'][0]
                    assert completed['payment_status']=='awaiting_confirmation'
                    assert completed['fulfilment_status']=='delivered'
                    # Delivery completion alone leaves collection pending. Record it
                    # separately, with an explicit note and a cancelable confirmation.
                    card.locator('.orderCard > summary').click()
                    card.locator('.manualCollectionDetails > summary').click()
                    note='استلام كامل المبلغ نقدًا بعد التسليم'
                    card.locator('.collectionNote').fill(note)
                    for review_width in (320,390,768,1440):
                        page.set_viewport_size({'width':review_width,'height':900})
                        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
                        assert card.locator('.confirmManualCollection').bounding_box()['height']>=44
                        page.screenshot(path=str(shots/f'collection-{review_width}.png'))
                    page.set_viewport_size({'width':390,'height':900})
                    page.once('dialog',lambda dialog:dialog.dismiss())
                    card.locator('.confirmManualCollection').click()
                    assert api.get('/api/admin/data').json()['orders'][0]['payment_status']=='awaiting_confirmation'
                    # A failed request retains the note and allows an explicit retry.
                    page.route('**/api/admin/orders/*/confirm-collection',lambda route:route.abort(),times=1)
                    page.once('dialog',lambda dialog:dialog.accept())
                    card.locator('.confirmManualCollection').click()
                    expect(page.locator('#adminMessage')).to_contain_text('Failed to fetch')
                    expect(card.locator('.collectionNote')).to_have_value(note)
                    expect(card.locator('.confirmManualCollection')).to_be_enabled()
                    page.once('dialog',lambda dialog:dialog.accept())
                    card.locator('.confirmManualCollection').click()
                    expect(card.locator('.statusPill')).to_have_text('مدفوع')
                    expect(card.locator('.confirmManualCollection')).to_have_count(0)
                    card.locator('.orderCard > summary').click()
                    card.locator('.orderHistory').click()
                    expect(page.locator('#orderHistoryContent')).to_contain_text(note)
                    page.locator('#closeOrderHistory').click()
                    collected=api.get('/api/admin/data').json()['orders'][0]
                    assert collected['payment_status']=='paid' and collected['fulfilment_status']=='delivered'
                    assert collected['delivered_at']==completed['delivered_at']
                    print('PASS: manual_collection_after_delivery_note_decline_network_retry_and_history')
                    page.evaluate("async()=>{const original=call;call=async()=>({orders:[{...data.orders[0],id:'QA-NOTIFY',fulfilment_status:'new'},...data.orders]});try{await pollNewOrders();}finally{call=original;}}")
                    expect(page.locator('#newOrderNotice')).to_be_visible()
                    expect(page.locator('#newOrderText')).to_contain_text('1 طلب جديد')
                    # Disposable order: confirm cancellation through the owner UI
                    # and verify reservation restoration happens exactly once.
                    current=next(p for p in api.get('/api/admin/data').json()['products'] if p['id']==ids[0])
                    option_config=current['options']
                    option_config['stock']=3
                    api.put('/api/admin/products/'+ids[0],json={'options':option_config}).raise_for_status()
                    purchase={'items':[{'id':ids[0],'quantity':2,'expected_unit_halalas':current['price_halalas']}],
                              'customer':'عميل اختبار الإلغاء','phone':'0500000000','zone_id':cities[0]['id'],
                              'method':'whatsapp','address':'','notes':'اختبار معزول','request_key':'a'*32,
                              **first_delivery_slot(api,cities[0]['id'])}
                    created=api.post('/api/checkout',json=purchase)
                    created.raise_for_status()
                    cancel_id=created.json()['id']
                    def reserved_stock():
                        return next(p for p in api.get('/api/admin/data').json()['products'] if p['id']==ids[0])['options']['stock']
                    assert reserved_stock()==1
                    page.goto(base+'/admin#admin/orders',wait_until='load')
                    # Same-document hash navigation does not fetch orders.
                    page.evaluate('reload()')
                    cancel_card=page.locator('tr[data-oid="'+cancel_id+'"]')
                    cancel_card.locator('.orderCard > summary').click()
                    page.once('dialog',lambda dialog:dialog.dismiss())
                    cancel_card.locator('.cancelManualOrder').click()
                    expect(cancel_card.locator('.cancelManualOrder')).to_be_visible()
                    assert reserved_stock()==1
                    page.once('dialog',lambda dialog:dialog.accept())
                    cancel_card.locator('.cancelManualOrder').click()
                    expect(cancel_card.locator('.orderCard > summary')).to_contain_text('ملغي')
                    assert reserved_stock()==3
                    api.put('/api/admin/orders/'+cancel_id,json={'fulfilment':'canceled'}).raise_for_status()
                    assert reserved_stock()==3
                    canceled=next(o for o in api.get('/api/admin/data').json()['orders'] if o['id']==cancel_id)
                    assert canceled['payment_status']=='awaiting_confirmation'
                    assert canceled['total']==current['price_halalas']*2+1000
                    print('PASS: owner_cancel_dismiss_confirm_and_stock_restored_once')
                    shots=Path('browser-evidence')
                    shots.mkdir(exist_ok=True)
                    for review_width in (320,390,768,1440):
                        page.set_viewport_size({'width':review_width,'height':900})
                        scroll_padding = page.evaluate("parseFloat(getComputedStyle(document.documentElement).scrollPaddingBlockEnd) || 0")
                        if review_width <= 780:
                            nav_height = page.locator('.adminTabs').bounding_box()['height']
                            assert scroll_padding >= nav_height, f'Mobile admin focus clearance at {review_width}'
                        for panel in ('home','products','orders','settings'):
                            page.locator('.adminTabs [data-panel="'+panel+'"]').click()
                            expect(page.locator('#panel-'+panel)).to_be_visible()
                            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'), f'Admin {panel} overflow at {review_width}'
                            a11y_issues = page.evaluate(ADMIN_A11Y_AUDIT)
                            assert not a11y_issues, f'Admin accessibility {panel} at {review_width}: {a11y_issues[:8]}'
                            if str(review_width) == '390':
                                page.evaluate(AXE_PATH.read_text(encoding='utf-8'))
                                axe_issues = page.evaluate("async()=>{const r=await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa','wcag21a','wcag21aa']}});return r.violations.map(v=>({id:v.id,impact:v.impact,nodes:v.nodes.length}))}")
                                assert not axe_issues, f'Admin axe {panel} at {review_width}: {axe_issues}'
                            if panel=='home':
                                cards = page.locator('#operationSummary .metricCard')
                                expect(cards).to_have_count(8)
                                assert cards.evaluate_all('nodes=>nodes.every(node=>node.tagName==="BUTTON" && node.innerText.trim().length>0)')
                                if review_width <= 780:
                                    assert page.evaluate("parseFloat(getComputedStyle(document.body).paddingBottom)>=118"), f'Home bottom navigation clearance at {review_width}'
                            if panel=='settings':
                                page.locator('[data-settings-target=campaignSettingsHeading]').click()
                                announcement_settings = page.locator('#announcementSettings > summary')
                                announcement = page.locator('#cfg-announcement_text')
                                expect(announcement).to_be_hidden()
                                announcement_settings.click()
                                expect(announcement).to_be_visible()
                                assert announcement.bounding_box()['height'] >= 112
                                assert announcement.evaluate("e=>parseFloat(getComputedStyle(e).fontSize)>=16")
                                assert announcement.evaluate("e=>{const p=e.parentElement,s=getComputedStyle(p);return Math.abs(e.offsetWidth-(p.clientWidth-parseFloat(s.paddingLeft)-parseFloat(s.paddingRight)))<=1}"), 'Announcement must use available card width'
                                announcement_settings.click()
                                expect(announcement).to_be_hidden()
                                page.locator('#panel-settings > h2').scroll_into_view_if_needed()
                            page.screenshot(path=str(shots/f'admin-{panel}-{review_width}.png'))
                    print('PASS: admin_home_products_orders_settings_320_390_768_1440')
                    print('PASS: admin_accessibility_dom_audit_320_390_768_1440')
                    print('PASS: admin_axe_wcag2aa_390')
                    assert not errors
                    api.put('/api/admin/config',json={**settings,'shop_active':False}).raise_for_status()
                    print('PASS: city_admin_checkout_options_total_location_and_whatsapp')
                    browser.close()
                assert api.get('/api/catalog').json()['shop_active'] is False
        finally:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill();server.wait(timeout=10)


if __name__=='__main__':
    main()

