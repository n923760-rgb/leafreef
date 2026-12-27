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
    about: 'ليف ريف يختار الخضار الطازجة بعناية، يغسلها ويقطّعها في مطبخنا، ثم يجهّزها لتصل إلى مطبخك في أبها وخميس مشيط.\nنؤمن أن الطزاجة في كل تفصيلة: من اختيار الحبة إلى التقطيع والتغليف وحتى وصول الطلب إليك.',
    journeyTitle: 'من اختيارنا إلى مطبخك.',
    journeySteps: ['نختار الخضار الطازجة بعناية', 'نغسلها ونقطّعها في مطبخنا', 'نجهّز الطلب ونغلّفه بعناية', 'نوصله إليك في وقته'],
    orderTitle: 'كيف أطلب؟',
    orderSteps: ['اختر منتجاتك أو بوكسك', 'أضفها إلى السلة وأكمل بياناتك', 'اختر طريقة الطلب: واتساب أو تحويل بنكي أو الدفع عند الاستلام', 'نؤكد الطلب والموعد معك عبر واتساب'],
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
    const visual = el('img', 'pageHeroVisual');
    visual.src = '/static/assets/storefront-share.jpg'; visual.alt = ''; visual.width = 1200; visual.height = 675;
    visual.loading = 'eager'; visual.decoding = 'async';
    header.append(visual);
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
    promise.append(el('h2', '', 'الطزاجة في كل تفصيلة.'));
    promise.append(el('p', '', 'خضار تُختار وتُغسل وتُقطّع يومياً في مطبخنا، ثم تُجهّز لتصل إلى مطبخك.'));
    article.append(promise);
    article.append(actions(button('/boxes', 'اكتشف بوكسات ليف ريف'), button('/how-we-prepare', 'كيف نجهّز طلبك', true), contactButton()));
    return article;
  }

  function renderPrepare() {
    const c = copy();
    const journey = Array.isArray(c.journey_steps) && c.journey_steps.length ? c.journey_steps.filter(x => typeof x === 'string' && x.trim()) : DEFAULTS.journeySteps;
    const order = Array.isArray(c.order_steps) && c.order_steps.length ? c.order_steps.filter(x => typeof x === 'string' && x.trim()) : DEFAULTS.orderSteps;
    const article = el('article', 'pageArticle');
    article.append(articleHeader('التجهيز', c.journey_title || DEFAULTS.journeyTitle, 'نعتني بكل خطوة قبل أن يصل الطلب إلى مطبخك.'));
    article.append(textSection('كيف نجهّز طلبك', journey, true));
    article.append(textSection(c.order_title || DEFAULTS.orderTitle, order, true));
    article.append(actions(button('/boxes', 'اختر بوكسك'), button('/delivery', 'التوصيل والمدن', true), contactButton()));
    return article;
  }

  function renderDelivery() {
    const c = copy();
    const cities = Array.isArray(catalog.cities) ? catalog.cities.filter(city => city && city.enabled !== 0 && city.city) : [];
    const article = el('article', 'pageArticle');
    article.append(articleHeader('التوصيل', 'نوصل الطزاجة إلى مدننا.', catalog.shipping_note || DEFAULTS.shippingNote));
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
    else article.append(textSection('سياسة التجهيز والتوصيل', ['تواصل معنا لمعرفة تفاصيل التوصيل والمواعيد المناسبة لمدينتك.']));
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
    article.append(textSection('سياسة التجهيز والتوصيل', delivery.length ? delivery : ['تواصل معنا لمعرفة تفاصيل التوصيل والمواعيد المناسبة لمدينتك.']));
    article.append(textSection('الملاحظات على الطلب والاسترجاع', returns.length ? returns : ['تواصل معنا ضمن ٢٤ ساعة من استلام الطلب إن كانت هناك ملاحظة، وسنراجعها معك.']));
    article.append(textSection('الأسعار والدفع', ['الأسعار المعروضة بالريال السعودي. يتم تأكيد الطلب وطريقة الدفع والتحويل البنكي أو الدفع عند الاستلام عبر واتساب.']));
    article.append(actions(contactButton('لديك استفسار؟ تواصل معنا'), button('/delivery', 'التوصيل والمدن', true)));
    return article;
  }

  const pages = {
    about: renderAbout,
    'how-we-prepare': renderPrepare,
    delivery: renderDelivery,
    contact: renderContact,
    policies: renderPolicies,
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
