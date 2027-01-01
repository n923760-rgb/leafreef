"""Server-rendered no-JS fallbacks for storefront content pages."""
from html import escape
import re
import sqlite3
from urllib.parse import urlsplit

SOCIAL = (('tiktok', 'تيك توك'), ('instagram', 'إنستغرام'), ('snapchat', 'سناب شات'))
DEFAULTS = {
    'aboutTitle': 'عن ليف ريف',
    'about': 'ليف ريف يجهّز الخضار حسب اختيارك لتصل إلى مطبخك في أبها وخميس مشيط.',
    'journeyTitle': 'من التجهيز إلى مطبخك.',
    'journeySteps': ['اختر منتجاتك أو بوكسك', 'نجهّز الطلب حسب اختيارك', 'نغلّف الطلب', 'نوصله في الموعد المختار'],
    'orderTitle': 'كيف أطلب؟',
    'orderSteps': ['اختر منتجاتك أو بوكسك', 'أضفها إلى السلة وأكمل بياناتك', 'اختر من طرق الدفع المتاحة عند إتمام الطلب', 'نؤكد الطلب والموعد معك عبر واتساب'],
    'shippingNote': 'رسوم التوصيل حسب المدينة.',
}


def _text(value):
    return ' '.join(str(value or '').split())


def _paragraphs(value):
    return [line.strip() for line in str(value or '').splitlines() if line.strip()]


def _money(halalas):
    amount = f'{int(halalas or 0) / 100:,.2f}'
    return amount.translate(str.maketrans('0123456789', '٠١٢٣٤٥٦٧٨٩')) + ' ر.س'


def _valid_social(platform, url):
    if not url:
        return True
    if any(char.isspace() or ord(char) < 32 for char in url) or '\\' in url:
        return False
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    domain = f'{platform}.com'
    return parsed.scheme == 'https' and parsed.netloc.lower() in (domain, f'www.{domain}')


def _contact(cfg):
    phone = _text(cfg.get('whatsapp'))
    if cfg.get('whatsapp_active') == '1' and re.fullmatch(r'9665[0-9]{8}', phone):
        return 'https://wa.me/' + phone
    return ''


def _button(href, label, ghost=False):
    return f'<a class="{"btnGhost" if ghost else "btnPrimary"}" href="{escape(href, quote=True)}">{escape(label)}</a>'


def _contact_button(cfg, label='تواصل عبر واتساب', ghost=True):
    url = _contact(cfg)
    if not url:
        return ''
    return f'<a class="{"btnGhost" if ghost else "btnPrimary"}" href="{escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{escape(label)}</a>'


def _actions(*links):
    valid = [link for link in links if link]
    return '<div class="pageActions">' + ''.join(valid) + '</div>' if valid else ''


def _hero(kicker, title, intro=''):
    parts = ['<header class="pageHero">']
    if kicker:
        parts.append(f'<span class="pageKicker">{escape(kicker)}</span>')
    parts.append(f'<h1>{escape(title)}</h1>')
    if intro:
        parts.append(f'<p class="pageLead">{escape(intro)}</p>')
    parts.append('</header>')
    return ''.join(parts)


def _section(title, lines, ordered=False):
    parts = ['<section class="pageSection">']
    if title:
        parts.append(f'<h2>{escape(title)}</h2>')
    if ordered:
        parts.append('<ol class="pageStepsList">' + ''.join(f'<li>{escape(line)}</li>' for line in lines) + '</ol>')
    else:
        parts.extend(f'<p>{escape(line)}</p>' for line in lines)
    return ''.join(parts) + '</section>'


def article_html(slug, cfg, cities, minimum_halalas=0, shipping_note=''):
    if slug == 'about':
        title = _text(cfg.get('storefront_about_title')) or DEFAULTS['aboutTitle']
        body = _paragraphs(cfg.get('storefront_about')) or _paragraphs(DEFAULTS['about'])
        parts = [_hero('ليف ريف', title), _section('', body),
                 '<section class="pageSection pagePromise"><h2>تجهيز حسب اختيارك.</h2>'
                 '<p>اختر المنتج والعبوة وطريقة التجهيز المتاحة، وسنجهّز طلبك بناءً على اختيارك.</p></section>',
                 _actions(_button('/boxes', 'اكتشف بوكسات ليف ريف'), _button('/how-we-prepare', 'كيف نجهّز طلبك', True), _contact_button(cfg))]
    elif slug == 'how-we-prepare':
        journey = [line for line in (cfg.get('storefront_journey_steps') or '').splitlines() if line.strip()] or DEFAULTS['journeySteps']
        order = [line for line in (cfg.get('storefront_order_steps') or '').splitlines() if line.strip()] or DEFAULTS['orderSteps']
        title = _text(cfg.get('storefront_journey_title')) or DEFAULTS['journeyTitle']
        parts = [_hero('التجهيز', title, 'خطوات تجهيز طلبك من الاختيار حتى التوصيل.'),
                 _section('كيف نجهّز طلبك', journey, True),
                 _section(_text(cfg.get('storefront_order_title')) or DEFAULTS['orderTitle'], order, True),
                 _actions(_button('/boxes', 'اختر بوكسك'), _button('/delivery', 'التوصيل والمدن', True), _contact_button(cfg))]
    elif slug == 'delivery':
        note = shipping_note or DEFAULTS['shippingNote']
        parts = [_hero('التوصيل', 'التوصيل إلى مدننا.', note)]
        if cities:
            city_items = []
            for city in cities:
                fee = _money(city['fee_halalas']) if int(city['fee_halalas'] or 0) > 0 else 'مجاني'
                city_items.append(f'<li><span class="cityName">{escape(city["city"])}</span> <b class="cityFee">{escape(fee)}</b></li>')
            section = ['<section class="pageSection"><h2>المدن ورسوم التوصيل</h2><ul class="pageCityList">',
                       ''.join(city_items), '</ul>']
            if int(minimum_halalas or 0) > 0:
                section.append(f'<p class="pageNote">الحد الأدنى للطلب: {escape(_money(minimum_halalas))}</p>')
            section.append('</section>')
            parts.append(''.join(section))
        policy = _paragraphs(cfg.get('storefront_delivery_policy'))
        if policy:
            parts.append(_section('سياسة التجهيز والتوصيل', policy))
        parts.append(_actions(_button('/boxes', 'اكتشف بوكسات ليف ريف'), _contact_button(cfg, 'اسألنا عن التوصيل')))
    elif slug == 'contact':
        links = [_contact_button(cfg, 'تواصل عبر واتساب', False)]
        for platform, label in SOCIAL:
            url = _text(cfg.get(f'storefront_{platform}_url'))
            if url and _valid_social(platform, url):
                links.append(_button(url, label, True))
        links = [link for link in links if link]
        parts = [_hero('التواصل', 'نحن هنا لخدمتك.', 'لأي استفسار عن الطلب أو المنتجات أو بوكسات ليف ريف، تواصل معنا عبر واتساب.')]
        if links:
            parts.append('<section class="pageSection"><h2>قنوات التواصل</h2>' + _actions(*links) + '</section>')
        else:
            parts.append(_section('قنوات التواصل', ['قنوات التواصل غير مفعّلة حالياً. يمكنك العودة إلى المتجر في وقت لاحق.']))
        parts.append(_section('قبل أن تتواصل', ['اذكر رقم طلبك إن كان استفسارك عن طلب قائم، أو اسم البوكس الذي ترغب به إن كان استفسارك عن بوكسات ليف ريف.']))
        parts.append(_actions(_button('/delivery', 'التوصيل والمدن', True), _button('/policies', 'سياسات المتجر', True)))
    elif slug == 'policies':
        delivery = _paragraphs(cfg.get('storefront_delivery_policy'))
        returns = _paragraphs(cfg.get('storefront_returns_policy'))
        parts = [_hero('السياسات', 'سياسات المتجر بوضوح.', 'نحرص أن تعرف حقوقك والتزاماتك قبل الطلب.')]
        if delivery:
            parts.append(_section('سياسة التجهيز والتوصيل', delivery))
        if returns:
            parts.append(_section('الملاحظات على الطلب والاسترجاع', returns))
        if not delivery and not returns:
            parts.append(_section('', ['نصوص السياسات قيد الاعتماد من صاحب المتجر وستظهر هنا عند اعتمادها.']))
        parts.append(_section('الأسعار والدفع', ['الأسعار المعروضة بالريال السعودي. طرق الدفع المتاحة تظهر عند إتمام الطلب.']))
        parts.append(_actions(_button('/privacy', 'سياسة الخصوصية', True), _button('/terms', 'الشروط والأحكام', True)))
        parts.append(_actions(_contact_button(cfg, 'لديك استفسار؟ تواصل معنا'), _button('/delivery', 'التوصيل والمدن', True)))
    elif slug in ('privacy', 'terms'):
        privacy = slug == 'privacy'
        body = _paragraphs(cfg.get('storefront_privacy_policy' if privacy else 'storefront_terms'))
        parts = [_hero('الخصوصية' if privacy else 'الشروط', 'سياسة الخصوصية' if privacy else 'الشروط والأحكام')]
        if body:
            parts.append(_section('', body))
        else:
            parts.append(_section('', [
                'هذا النص افتراضي مؤقت بانتظار اعتماد صاحب المتجر، ولا يُعد سياسة معتمدة بعد.',
                'عند اعتماد النص النهائي سيوضح هنا ما البيانات التي تُجمع لإتمام الطلب وكيف تُستخدم وتُحفظ.'
                if privacy else
                'عند اعتماد النص النهائي ستوضح هنا شروط الشراء والتوصيل والدفع المعتمدة من صاحب المتجر.',
            ]))
        parts.append(_actions(_button('/policies', 'سياسات المتجر', True),
                              _button('/terms' if privacy else '/privacy', 'الشروط والأحكام' if privacy else 'سياسة الخصوصية', True),
                              _contact_button(cfg)))
    else:
        return ''
    return '<article class="pageArticle">' + ''.join(parts) + '</article>'


STORE_PAGES = {
    'about': ('من نحن | ليف ريف', 'تعرّف على ليف ريف: خضار تُختار وتُغسل وتُقطّع بعناية لتصل طازجة إلى مطبخك في أبها وخميس مشيط.'),
    'how-we-prepare': ('كيف نجهّز طلبك | ليف ريف', 'اكتشف كيف نختار الخضار ونغسلها ونقطّعها ونجهّز الطلب بعناية قبل أن يصل إلى مطبخك.'),
    'delivery': ('التوصيل والمدن | ليف ريف', 'مدن التوصيل ورسومه وسياسة التجهيز والتوصيل في ليف ريف.'),
    'contact': ('التواصل والدعم | ليف ريف', 'تواصل مع ليف ريف عبر واتساب أو قنوات التواصل الاجتماعية للاستفسار عن الطلبات والبوكسات.'),
    'policies': ('سياسات المتجر | ليف ريف', 'سياسات التجهيز والتوصيل والملاحظات على الطلب والاسترجاع والأسعار والدفع في ليف ريف.'),
    'privacy': ('سياسة الخصوصية | ليف ريف', 'سياسة خصوصية ليف ريف كما يعتمدها صاحب المتجر.'),
    'terms': ('الشروط والأحكام | ليف ريف', 'شروط وأحكام الشراء من ليف ريف كما يعتمدها صاحب المتجر.'),
}


def page_html(slug: str, *, url, allow_checkout, db, config, root):
    title, description = STORE_PAGES[slug]
    tags = []
    if url:
        canonical = f'{url}{slug}'
        image = f'{url}static/assets/storefront-share.jpg'
        tags = [
            f'<link rel="canonical" href="{escape(canonical, quote=True)}">',
            '<meta property="og:type" content="website">',
            f'<meta property="og:title" content="{escape(title, quote=True)}">',
            f'<meta property="og:description" content="{escape(description, quote=True)}">',
            f'<meta property="og:url" content="{escape(canonical, quote=True)}">',
            f'<meta property="og:image" content="{escape(image, quote=True)}">',
            '<meta name="twitter:card" content="summary_large_image">',
        ]
    if not url or not allow_checkout:
        tags.append('<meta name="robots" content="noindex">')
    html = (root/'static/page.html').read_text(encoding='utf-8')
    html = re.sub(r'<title>.*?</title>', lambda _: f'<title>{escape(title)}</title>', html, count=1, flags=re.S)
    html = re.sub(r'<meta name="description" content="[^"]*">',
                  lambda _: f'<meta name="description" content="{escape(description, quote=True)}">', html, count=1)
    fallback = ''
    try:
        with db() as conn:
            cfg = config(conn)
            # City rows are the enabled zones without a district, matching /api/catalog.
            rows = conn.execute('SELECT city,fee_halalas,district FROM zones WHERE enabled=1 ORDER BY city,district').fetchall()
            cities = [{'city': row['city'], 'fee_halalas': row['fee_halalas']} for row in rows if not row['district']]
            shipping_note = ('رسوم التوصيل حسب المدينة' if cfg.get('shipping_note') == 'رسوم التوصيل حسب الحي'
                             else cfg.get('shipping_note', '')).strip()
            fallback = article_html(slug, cfg, cities,
                                                     int(cfg.get('minimum_halalas') or 0), shipping_note)
    except (sqlite3.Error, RuntimeError):
        fallback = ''
    if fallback:
        html = html.replace('<!-- page-ssr -->', f'<noscript>{fallback}</noscript>', 1)
    else:
        html = html.replace('<!-- page-ssr -->', '', 1)
    html = html.replace('<!-- storefront-public-metadata -->', '\n'.join(tags), 1)
    return html
