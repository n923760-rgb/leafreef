(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const arDigits = value => String(value).replace(/\d/g, digit => '٠١٢٣٤٥٦٧٨٩'[Number(digit)]);
  const money = halalas => arDigits(((Number(halalas) || 0) / 100).toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2})) + ' ر.س';
  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  };
  const safeImage = value => typeof value === 'string' && /^(?:\/static\/assets\/[A-Za-z0-9_.-]+\.(?:webp|jpg|jpeg|png)|\/media\/[a-f0-9]{32}\.webp)$/.test(value) ? value : '';
  const safeContact = value => typeof value === 'string' && /^https:\/\/wa\.me\/9665[0-9]{8}$/.test(value) ? value : '';
  const cadenceUnit = c => c === 'daily' ? ' / يوم' : c === 'weekly' ? ' / أسبوع' : ' / شهر';

  function section(title) {
    const box = el('section', 'offersSection');
    box.append(el('h2', '', title));
    return box;
  }

  function productPrice(product) {
    if (Number(product.price_halalas) > 0) return Number(product.price_halalas);
    const variants = product.options && Array.isArray(product.options.variants) ? product.options.variants : [];
    const pack = variants.find(v => v && v.enabled !== false && Number(v.price_halalas) > 0);
    return pack ? Number(pack.price_halalas) : 0;
  }

  function buildPromo(catalog, hasBoxes) {
    const copy = catalog.storefront || {};
    if (!copy.promo_enabled || !String(copy.promo_title || '').trim()) return null;
    const promo = el('section', 'offersPromo');
    promo.append(el('span', 'pageKicker', 'عرض ترويجي'));
    promo.append(el('h2', '', String(copy.promo_title).trim()));
    if (String(copy.promo_text || '').trim()) promo.append(el('p', '', String(copy.promo_text).trim()));
    const link = el('a', 'btnPrimary', hasBoxes ? 'اكتشف بوكسات ليف ريف' : 'تسوّق المنتجات');
    link.href = hasBoxes ? '/boxes' : '/#catalogStart';
    const actions = el('div', 'pageActions'); actions.append(link); promo.append(actions);
    return promo;
  }

  function buildBoxes(catalog) {
    const offers = catalog.subscription_offers;
    if (!offers || offers.mode !== 'inquiry' || !Array.isArray(offers.plans) || !offers.plans.length) return null;
    const box = section('بوكسات ليف ريف');
    const grid = el('div', 'offersGrid');
    offers.plans.slice(0, 6).forEach(plan => {
      const card = el('article', 'offerCard');
      const media = el('a', 'offerMedia'); media.href = '/boxes/' + encodeURIComponent(plan.id); media.setAttribute('aria-label', plan.name);
      const image = safeImage(plan.image);
      if (image) { const img = el('img'); img.src = image; img.alt = plan.name; img.loading = 'lazy'; media.append(img); }
      else media.append(el('span', 'offerLetter', Array.from(String(plan.name || 'ب').trim())[0] || 'ب'));
      card.append(media);
      if (plan.badge) card.append(el('span', 'offerBadge', plan.badge));
      card.append(el('h3', '', plan.name));
      if (plan.description) card.append(el('p', '', plan.description));
      const meta = el('div', 'offerMeta');
      meta.append(el('b', '', money(plan.price_halalas) + cadenceUnit(plan.cadence)));
      const link = el('a', 'offerLink', 'اختر بوكسك'); link.href = '/boxes/' + encodeURIComponent(plan.id);
      meta.append(link);
      card.append(meta);
      grid.append(card);
    });
    box.append(grid);
    return box;
  }

  function buildBanners(catalog) {
    const banners = Array.isArray(catalog.banners) ? catalog.banners.filter(item => item && item.enabled && safeImage(item.image)) : [];
    if (!banners.length) return null;
    const box = section('عروض موسمية');
    const grid = el('div', 'offersGrid');
    banners.slice(0, 6).forEach(item => {
      const card = el('article', 'offerCard offerBanner');
      const img = el('img'); img.src = item.image; img.alt = item.alt || item.title || 'عرض ليف ريف'; img.loading = 'lazy'; card.append(img);
      card.append(el('h3', '', item.title || 'عرض ليف ريف'));
      if (item.text) card.append(el('p', '', item.text));
      const label = String(item.action_label || '').trim();
      if (label) {
        const link = el('a', 'offerLink', label);
        link.href = item.action_category_id ? '/?category=' + encodeURIComponent(item.action_category_id) + '#catalogStart' : '/#catalogStart';
        const meta = el('div', 'offerMeta'); meta.append(link); card.append(meta);
      }
      grid.append(card);
    });
    box.append(grid);
    return box;
  }

  function buildFeatured(catalog) {
    const copy = catalog.storefront || {};
    const ids = Array.isArray(copy.featured_ids) ? copy.featured_ids : [];
    if (!ids.length || !Array.isArray(catalog.products)) return null;
    const byId = new Map(catalog.products.map(product => [product.id, product]));
    const items = ids.map(id => byId.get(id)).filter(Boolean).slice(0, 6);
    if (!items.length) return null;
    const box = section('مختارات من المتجر');
    const grid = el('div', 'offersGrid');
    items.forEach(product => {
      const card = el('article', 'offerCard');
      const media = el('a', 'offerMedia'); media.href = '/product/' + encodeURIComponent(product.id); media.setAttribute('aria-label', product.name);
      const image = safeImage(product.image);
      if (image) { const img = el('img'); img.src = image; img.alt = product.name; img.loading = 'lazy'; media.append(img); }
      else media.append(el('span', 'offerLetter', String(product.name || 'ل').trim().charAt(0)));
      card.append(media);
      card.append(el('h3', '', product.name));
      const meta = el('div', 'offerMeta');
      const price = productPrice(product);
      meta.append(el('b', '', price > 0 ? money(price) : 'السعر عند الاختيار'));
      const link = el('a', 'offerLink', 'عرض المنتج'); link.href = '/product/' + encodeURIComponent(product.id);
      meta.append(link);
      card.append(meta);
      grid.append(card);
    });
    box.append(grid);
    return box;
  }

  function init(data) {
    const catalog = data || {};
    const contact = safeContact(catalog.contact_url);
    const footerContact = $('footerContact');
    if (contact && footerContact) { footerContact.href = contact; footerContact.hidden = false; }
    const offersContact = $('offersContact');
    if (contact && offersContact) { offersContact.href = contact; offersContact.hidden = false; }
    const content = $('offersContent');
    const promo = buildPromo(catalog, Boolean(catalog.subscription_offers?.plans?.length));
    const boxes = buildBoxes(catalog);
    const banners = buildBanners(catalog);
    const featured = buildFeatured(catalog);
    [promo, boxes, banners, featured].filter(Boolean).forEach(node => content.append(node));
    $('offersState').hidden = true;
    if (!content.childElementCount) { $('offersEmpty').hidden = false; return; }
    content.hidden = false;
  }

  fetch('/api/catalog', {headers: {Accept: 'application/json'}, credentials: 'same-origin'})
    .then(response => { if (!response.ok) throw new Error('catalog'); return response.json(); })
    .then(init)
    .catch(() => { $('offersState').hidden = true; $('offersEmpty').hidden = false; });
})();
