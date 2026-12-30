(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const arDigits = value => String(value).replace(/\d/g, digit => '٠١٢٣٤٥٦٧٨٩'[Number(digit)]);
  const money = halalas => {
    const value = (Number(halalas) || 0) / 100;
    return arDigits(value.toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2})) + ' ر.س';
  };
  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  };
  const paragraphs = (value) => String(value || '').split(/\n+/).map(line => line.trim()).filter(Boolean);
  const safeHttps = value => typeof value === 'string' && /^https:\/\/[^\s<>"']+$/i.test(value) ? value : '';
  const safeContact = value => typeof value === 'string' && /^https:\/\/wa\.me\/9665[0-9]{8}$/.test(value) ? value : '';
  const DEFAULTS = {
    aboutTitle: 'عن ليف ريف',
    about: 'ليف ريف يجهّز الخضار حسب اختيارك لتصل إلى مطبخك في أبها وخميس مشيط.',
    journeyTitle: 'من التجهيز إلى مطبخك.',
    journeySteps: ['اختر منتجاتك أو بوكسك', 'نجهّز الطلب حسب اختيارك', 'نغلّف الطلب', 'نوصله في الموعد المختار'],
    orderTitle: 'كيف أطلب؟',
    orderSteps: ['اختر منتجاتك أو بوكسك', 'أضفها إلى السلة وأكمل بياناتك', 'اختر من طرق الدفع المتاحة عند إتمام الطلب', 'نؤكد الطلب والموعد معك عبر واتساب'],
    shippingNote: 'رسوم التوصيل حسب المدينة.',
  };
  let catalog = {};

  const contactUrl = () => safeContact(catalog.contact_url);
  const copy = () => catalog.storefront || {};

  function button(href, label, ghost) {
    const link = el('a', ghost ? 'btnGhost' : 'btnPrimary', label);
    link.href = href;
    return link;
  }

  function contactButton(label = 'تواصل عبر واتساب', ghost = true) {
    const url = contactUrl();
    if (!url) return null;
    const link = button(url, label, ghost);
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    return link;
  }

  function articleHeader(kicker, title, intro) {
    const header = el('header', 'pageHero');
    if (kicker) header.append(el('span', 'pageKicker', kicker));
    header.append(el('h1', '', title));
    if (intro) header.append(el('p', 'pageLead', intro));
    // Decorative share image: never fetched on mobile (CSS hides it there).
    if (typeof matchMedia === 'function' && matchMedia('(min-width: 761px)').matches) {
      const visual = el('img', 'pageHeroVisual');
      visual.src = '/static/assets/storefront-share.jpg'; visual.alt = ''; visual.width = 1200; visual.height = 628;
      visual.loading = 'lazy'; visual.decoding = 'async'; visual.fetchPriority = 'low';
      header.append(visual);
    }
    return header;
  }

  function textSection(title, lines, listStyle = false) {
    const section = el('section', 'pageSection');
    if (title) section.append(el('h2', '', title));
    if (listStyle) {
      const list = el('ol', 'pageStepsList');
      lines.forEach(line => list.append(el('li', '', line)));
      section.append(list);
    } else {
      lines.forEach(line => section.append(el('p', '', line)));
    }
    return section;
  }

  function actions(...links) {
    const valid = links.filter(Boolean);
    if (!valid.length) return null;
    const box = el('div', 'pageActions');
    valid.forEach(link => box.append(link));
    return box;
  }

  function renderAbout() {
    const c = copy();
    const title = c.about_title || DEFAULTS.aboutTitle;
    const body = paragraphs(c.about).length ? paragraphs(c.about) : paragraphs(DEFAULTS.about);
    const article = el('article', 'pageArticle');
    article.append(articleHeader('ليف ريف', title));
    article.append(textSection('', body));
    const promise = el('section', 'pageSection pagePromise');
    promise.append(el('h2', '', 'تجهيز حسب اختيارك.'));
    promise.append(el('p', '', 'اختر المنتج والعبوة وطريقة التجهيز المتاحة، وسنجهّز طلبك بناءً على اختيارك.'));
    article.append(promise);
    article.append(actions(button('/boxes', 'اكتشف بوكسات ليف ريف'), button('/how-we-prepare', 'كيف نجهّز طلبك', true), contactButton()));
    return article;
  }

  function renderPrepare() {
    const c = copy();
    const journey = Array.isArray(c.journey_steps) && c.journey_steps.length ? c.journey_steps.filter(x => typeof x === 'string' && x.trim()) : DEFAULTS.journeySteps;
    const order = Array.isArray(c.order_steps) && c.order_steps.length ? c.order_steps.filter(x => typeof x === 'string' && x.trim()) : DEFAULTS.orderSteps;
    const article = el('article', 'pageArticle');
    article.append(articleHeader('التجهيز', c.journey_title || DEFAULTS.journeyTitle, 'خطوات تجهيز طلبك من الاختيار حتى التوصيل.'));
    article.append(textSection('كيف نجهّز طلبك', journey, true));
    article.append(textSection(c.order_title || DEFAULTS.orderTitle, order, true));
    article.append(actions(button('/boxes', 'اختر بوكسك'), button('/delivery', 'التوصيل والمدن', true), contactButton()));
    return article;
  }

  function renderDelivery() {
    const c = copy();
    const cities = Array.isArray(catalog.cities) ? catalog.cities.filter(city => city && city.enabled !== 0 && city.city) : [];
    const article = el('article', 'pageArticle');
    article.append(articleHeader('التوصيل', 'التوصيل إلى مدننا.', catalog.shipping_note || DEFAULTS.shippingNote));
    if (cities.length) {
      const section = el('section', 'pageSection');
      section.append(el('h2', '', 'المدن ورسوم التوصيل'));
      const list = el('ul', 'pageCityList');
      cities.forEach(city => {
        const item = el('li');
        item.append(el('span', 'cityName', city.city));
        item.append(el('b', 'cityFee', Number(city.fee_halalas) > 0 ? money(city.fee_halalas) : 'مجاني'));
        list.append(item);
      });
      section.append(list);
      if (Number(catalog.minimum_halalas) > 0) section.append(el('p', 'pageNote', 'الحد الأدنى للطلب: ' + money(catalog.minimum_halalas)));
      article.append(section);
    }
    const policy = paragraphs(c.delivery_policy);
    if (policy.length) article.append(textSection('سياسة التجهيز والتوصيل', policy));
    article.append(actions(button('/boxes', 'اكتشف بوكسات ليف ريف'), contactButton('اسألنا عن التوصيل')));
    return article;
  }

  function renderContact() {
    const c = copy();
    const article = el('article', 'pageArticle');
    article.append(articleHeader('التواصل', 'نحن هنا لخدمتك.', 'لأي استفسار عن الطلب أو المنتجات أو بوكسات ليف ريف، تواصل معنا عبر واتساب.'));
    const social = c.social && typeof c.social === 'object' ? c.social : {};
    const links = [];
    const whatsapp = contactButton('تواصل عبر واتساب', false);
    if (whatsapp) links.push(whatsapp);
    [['tiktok', 'تيك توك'], ['instagram', 'إنستغرام'], ['snapchat', 'سناب شات']].forEach(([key, label]) => {
      const url = safeHttps(social[key]);
      if (url) links.push(button(url, label, true));
    });
    if (links.length) {
      const section = el('section', 'pageSection');
      section.append(el('h2', '', 'قنوات التواصل'));
      const box = actions(...links);
      if (box) section.append(box);
      article.append(section);
    } else {
      article.append(textSection('قنوات التواصل', ['قنوات التواصل غير مفعّلة حالياً. يمكنك العودة إلى المتجر في وقت لاحق.']));
    }
    article.append(textSection('قبل أن تتواصل', ['اذكر رقم طلبك إن كان استفسارك عن طلب قائم، أو اسم البوكس الذي ترغب به إن كان استفسارك عن بوكسات ليف ريف.']));
    article.append(actions(button('/delivery', 'التوصيل والمدن', true), button('/policies', 'سياسات المتجر', true)));
    return article;
  }

  function renderPolicies() {
    const c = copy();
    const article = el('article', 'pageArticle');
    article.append(articleHeader('السياسات', 'سياسات المتجر بوضوح.', 'نحرص أن تعرف حقوقك والتزاماتك قبل الطلب.'));
    const delivery = paragraphs(c.delivery_policy);
    const returns = paragraphs(c.returns_policy);
    if (delivery.length) article.append(textSection('سياسة التجهيز والتوصيل', delivery));
    if (returns.length) article.append(textSection('الملاحظات على الطلب والاسترجاع', returns));
    if (!delivery.length && !returns.length) {
      article.append(textSection('', ['نصوص السياسات قيد الاعتماد من صاحب المتجر وستظهر هنا عند اعتمادها.']));
    }
    article.append(textSection('الأسعار والدفع', ['الأسعار المعروضة بالريال السعودي. طرق الدفع المتاحة تظهر عند إتمام الطلب.']));
    article.append(actions(button('/privacy', 'سياسة الخصوصية', true), button('/terms', 'الشروط والأحكام', true)));
    article.append(actions(contactButton('لديك استفسار؟ تواصل معنا'), button('/delivery', 'التوصيل والمدن', true)));
    return article;
  }

  function renderLegal(kind) {
    const c = copy();
    const isPrivacy = kind === 'privacy';
    const body = paragraphs(isPrivacy ? c.privacy_policy : c.terms);
    const article = el('article', 'pageArticle');
    article.append(articleHeader(isPrivacy ? 'الخصوصية' : 'الشروط',
      isPrivacy ? 'سياسة الخصوصية' : 'الشروط والأحكام'));
    if (body.length) {
      article.append(textSection('', body));
    } else {
      // Neutral placeholder, explicitly pending owner approval — never
      // presented as an approved legal text.
      article.append(textSection('', [
        'هذا النص افتراضي مؤقت بانتظار اعتماد صاحب المتجر، ولا يُعد سياسة معتمدة بعد.',
        isPrivacy
          ? 'عند اعتماد النص النهائي سيوضح هنا ما البيانات التي تُجمع لإتمام الطلب وكيف تُستخدم وتُحفظ.'
          : 'عند اعتماد النص النهائي ستوضح هنا شروط الشراء والتوصيل والدفع المعتمدة من صاحب المتجر.',
      ]));
    }
    article.append(actions(button('/policies', 'سياسات المتجر', true),
      button(isPrivacy ? '/terms' : '/privacy', isPrivacy ? 'الشروط والأحكام' : 'سياسة الخصوصية', true),
      contactButton()));
    return article;
  }

  const pages = {
    about: renderAbout,
    'how-we-prepare': renderPrepare,
    delivery: renderDelivery,
    contact: renderContact,
    policies: renderPolicies,
    privacy: () => renderLegal('privacy'),
    terms: () => renderLegal('terms'),
  };

  function showEmpty() {
    $('pageState').hidden = true;
    $('pageEmpty').hidden = false;
  }

  function init(data) {
    catalog = data || {};
    const slug = location.pathname.replace(/^\/+|\/+$/g, '');
    const render = pages[slug];
    $('footerContact')?.setAttribute('href', contactUrl() || '#');
    if ($('footerContact') && contactUrl()) $('footerContact').hidden = false;
    if (!render) return showEmpty();
    document.querySelectorAll('.cNav a').forEach(link => {
      if (new URL(link.href, location.origin).pathname === location.pathname) link.setAttribute('aria-current', 'page');
    });
    const article = render();
    const holder = $('pageArticle');
    holder.replaceChildren(article);
    $('pageState').hidden = true;
    holder.hidden = false;
  }

  if (!pages[location.pathname.replace(/^\/+|\/+$/g, '')]) {
    showEmpty();
    return;
  }
  fetch('/api/catalog', {headers: {Accept: 'application/json'}, credentials: 'same-origin'})
    .then(response => { if (!response.ok) throw new Error('catalog'); return response.json(); })
    .then(init)
    .catch(showEmpty);
})();
