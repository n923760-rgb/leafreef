"""Synthetic mobile landing/admin/coupon journey; no VPS or provider access."""
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

import httpx
from playwright.sync_api import expect, sync_playwright


def main():
    with tempfile.TemporaryDirectory(prefix='leafreef-coupon-browser-') as folder:
        with socket.socket() as probe:
            probe.bind(('127.0.0.1',0));port=probe.getsockname()[1]
        base=f'http://127.0.0.1:{port}';password=secrets.token_hex(24)
        env={**os.environ,'ADMIN_USER':'qa','ADMIN_PASSWORD':password,
             'LEAFREEF_DB':str(Path(folder)/'qa.db'),'LEAFREEF_MEDIA':str(Path(folder)/'media'),
             'LEAFREEF_DB_BACKEND':'sqlite','LEAFREEF_DATABASE_URL':'',
             'PUBLIC_URL':f'http://localhost:{port}','LEAFREEF_ALLOW_CHECKOUT':'1',
             'LEAFREEF_ALLOW_LIVE_PAYMENTS':'0','MOYASAR_SECRET_KEY':'','LEAFREEF_WHATSAPP_NOTIFY_ENABLED':'0'}
        server=subprocess.Popen([sys.executable,'-m','uvicorn','app.main:app','--host','127.0.0.1','--port',str(port)],
                                env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            with httpx.Client(base_url=base,auth=('qa',password),trust_env=False) as api:
                for _ in range(100):
                    try:
                        if api.get('/api/health').status_code==200:break
                    except httpx.RequestError:pass
                    assert server.poll() is None;time.sleep(.1)
                else:raise AssertionError('Synthetic server unavailable')
                assert api.put('/api/admin/products/BAS-ONI-150',json={'enabled':True,'price_halalas':550}).status_code==200
                zones=[]
                for city,fee in [('أبها',1000),('خميس مشيط',1500)]:
                    response=api.post('/api/admin/cities',json={'city':city,'district':'','fee_halalas':fee,'enabled':True})
                    assert response.status_code==200;zones.append(response.json()['id'])
                config={'shop_active':True,'whatsapp':'966500000000','whatsapp_active':True,'bank_active':False,
                        'moyasar_active':False,'minimum_halalas':0,'storefront_about':'خضار مجهّزة لوصفاتك',
                        'storefront_featured_ids':['BAS-ONI-150']}
                assert api.put('/api/admin/config',json=config).status_code==200
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path=os.getenv('LEAFREEF_BROWSER_EXECUTABLE'))
                    context=browser.new_context(http_credentials={'username':'qa','password':password,'origin':base})
                    page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
                    page.set_viewport_size({'width':390,'height':850});page.goto(base+'/admin')
                    page.locator('[data-panel="settings"]').first.click();page.locator('#couponSettings summary').click()
                    expect(page.locator('#couponFields')).to_be_enabled()
                    page.locator('#couponCode').fill('LEAF10');page.locator('#couponPercent').fill('10');page.locator('#couponEnabled').check()
                    page.locator('#couponForm button[type=submit]').click();expect(page.locator('#couponStatus')).to_contain_text('حُفظ')
                    page.locator('#couponNew').click();page.locator('#couponCode').fill('SHIPFREE')
                    page.locator('#couponKind').select_option('free_shipping');page.locator('#couponEnabled').check()
                    page.locator('#couponForm button[type=submit]').click();expect(page.locator('#couponList')).to_contain_text('SHIPFREE')
                    for width in (320,390,768,1280):
                        page.set_viewport_size({'width':width,'height':850})
                        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),f'Admin overflow {width}'
                    store=context.new_page();store.on('pageerror',lambda e:errors.append(str(e)))
                    for width in (320,390,768,1280):
                        store.set_viewport_size({'width':width,'height':900});store.goto(base)
                        expect(store.locator('#featuredProducts article')).to_have_count(1)
                        expect(store.locator('#landingAbout')).to_have_text('خضار مجهّزة لوصفاتك')
                        assert store.locator('h1').count()==1
                        expect(store.locator('.landingHero a, .landingHero button')).to_have_count(0)
                        expect(store.locator('.landingHero img')).to_have_count(1)
                        expect(store.locator('#deliveryOverview')).to_have_count(0)
                        contact=store.locator('#storeContact')
                        expect(contact).to_be_in_viewport()
                        expect(contact).to_have_attribute('href','https://wa.me/966500000000')
                        assert contact.evaluate("node => getComputedStyle(node).position") == 'fixed'
                        assert contact.bounding_box()['height'] >= 44
                        assert store.locator('.simpleBrand img').bounding_box()['height'] >= 82
                        expect(store.locator('#search')).to_be_in_viewport()
                        if width<=390:
                            search_box=store.locator('#search').bounding_box()
                            assert search_box and search_box['y']+search_box['height']<=375, f'Search too far from top at {width}px'
                        assert store.locator('#featuredSection').bounding_box()['y']>store.locator('#productsGrid').bounding_box()['y']
                        assert store.evaluate('document.documentElement.scrollWidth<=innerWidth'),f'Store overflow {width}'
                    store.set_viewport_size({'width':390,'height':850});store.goto(base)
                    expect(store.locator('#productsGrid article')).to_have_count(1)
                    expect(store.locator('#search')).to_be_in_viewport()
                    store.set_viewport_size({'width':390,'height':480})
                    back=store.locator('#backToProducts')
                    # Simulate a long catalog with the single product in this fixture.
                    store.locator('#productsGrid').evaluate("grid => grid.style.minHeight = '100vh'")
                    store.evaluate("window.scrollTo({top: document.body.scrollHeight, behavior: 'instant'})")
                    expect(back).to_be_in_viewport()
                    catalog_start=store.locator('#catalogStart')
                    assert catalog_start.bounding_box()['y'] < 0
                    back.click()
                    expect(store.locator('#search')).to_be_in_viewport()
                    expect(catalog_start).to_be_focused()
                    assert 0 <= catalog_start.bounding_box()['y'] <= 24
                    assert store.locator('#catalogStart').evaluate("node => getComputedStyle(node).outlineStyle") == 'none'
                    store.set_viewport_size({'width':390,'height':850})
                    store.goto(base)
                    expect(store.locator('#productsGrid article')).to_have_count(1)
                    out=Path('browser-evidence');out.mkdir(exist_ok=True)
                    store.screenshot(path=str(out/'landing-mobile.png'),full_page=True)
                    store.set_viewport_size({'width':1280,'height':900})
                    store.screenshot(path=str(out/'landing-desktop.png'))
                    store.set_viewport_size({'width':390,'height':850})
                    store.locator('#productsGrid button[data-delta="1"]').click()
                    store.locator('#productsGrid button[data-delta="1"]').click()
                    basket_bar=store.locator('#basketBar')
                    expect(basket_bar).to_be_visible()
                    contact_box=contact.bounding_box()
                    assert contact_box['y'] + contact_box['height'] < basket_bar.bounding_box()['y']
                    store.locator('#openCart').click()
                    expect(contact).to_be_hidden()
                    store.locator('#basketCity').select_option(zones[0])
                    store.locator('.couponBox summary').click();store.locator('#couponInput').fill('WRONG')
                    store.locator('#applyCoupon').click();expect(store.locator('#couponMessage')).to_contain_text('غير صالح')
                    expect(store.locator('#basketDiscountRow')).to_be_hidden()
                    store.locator('#couponInput').fill('LEAF10');store.locator('#applyCoupon').click()
                    expect(store.locator('#basketDiscountRow')).to_be_visible()
                    store.locator('#basketCity').select_option(zones[1]);expect(store.locator('#basketDiscountRow')).to_be_hidden()
                    expect(store.locator('#couponMessage')).to_contain_text('تغيرت السلة')
                    store.locator('#couponInput').fill('SHIPFREE');store.locator('#applyCoupon').click()
                    expect(store.locator('#couponMessage')).to_contain_text('التوصيل المجاني')
                    expect(store.locator('#basketDiscountRow')).to_be_visible()
                    store.locator('#removeCoupon').click();expect(store.locator('#basketDiscountRow')).to_be_hidden()
                    store.locator('#couponInput').fill('LEAF10');store.locator('#applyCoupon').click()
                    expect(store.locator('#couponMessage')).to_contain_text('تم تطبيق خصم')
                    store.screenshot(path=str(out/'coupon-cart-mobile.png'),full_page=True)
                    store.locator('#continueCheckout').click();store.locator('#customer').fill('عميل اصطناعي');store.locator('#phone').fill('0500000000')
                    store.locator('#submitOrder').click();store.wait_for_url('**/status?**')
                    expect(store.locator('#orderDiscountRow')).to_be_visible()
                    expect(store.locator('#orderDiscountLabel')).to_contain_text('LEAF10')
                    expect(store.locator('#statusError')).to_be_hidden()
                    orders=api.get('/api/admin/data').json()['orders'];assert len(orders)==1
                    assert orders[0]['total']==2490 and orders[0]['discount']['discount_halalas']==110
                    assert orders[0]['payment_status']=='awaiting_confirmation'
                    page.locator('#storefrontContentSettings > summary').click()
                    page.locator('#cfg-storefront_headline').fill('خضار جاهزة لطبختك')
                    page.locator('#cfg-storefront_subtitle').fill('اختيارك من المكسات')
                    page.locator('#previewStorefrontCopy').click()
                    expect(page.locator('#storefrontCopyPreview')).to_contain_text('خضار جاهزة لطبختك')
                    page.once('dialog',lambda dialog:dialog.accept())
                    with page.expect_response(lambda response: response.url==base+'/api/admin/config' and response.request.method=='PUT') as saved:
                        page.locator('#saveSettings').click()
                    assert saved.value.ok
                    store.goto(base)
                    expect(store.locator('#storeHeadline')).to_have_text('خضار جاهزة لطبختك')
                    expect(store.locator('#storeSubtitle')).to_have_text('اختيارك من المكسات')
                    assert not errors,errors
                    browser.close()
            print('PASS: landing and admin at 320/390/768/1280, real coupon creation, invalid code, city invalidation, free shipping, removal, discounted order and tracking')
        finally:
            server.terminate()
            try:server.wait(timeout=10)
            except subprocess.TimeoutExpired:server.kill();server.wait(timeout=5)


if __name__=='__main__':main()
