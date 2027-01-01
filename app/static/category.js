(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  };
  const safeImage = value => typeof value === 'string' && /^(?:\/static\/assets\/[A-Za-z0-9_.-]+\.(?:webp|jpg|jpeg|png)|\/media\/[a-f0-9]{32}\.webp)$/.test(value) ? value : '';
  const safeContact = value => typeof value === 'string' && /^https:\/\/wa\.me\/9665[0-9]{8}$/.test(value) ? value : '';
  let catalog = null;
  let category = null;
  let products = [];
  let query = '';
  let order = 'default';

  const matchesQuery = (product, value) => {
    if (!value) return true;
    if (typeof normalizeSearch === 'function' && typeof searchCatalogProducts === 'function') {
      return searchCatalogProducts([product], catalog.categories || [], normalizeSearch(value)).length > 0;
    }
    return String(product.name || '').toLowerCase().includes(value.toLowerCase());
  };

  function filteredProducts() {
    const raw = value => String(value || '').trim();
    const term = raw(query);
    const list = products.filter(product => matchesQuery(product, term));
    if (order === 'price-asc' || order === 'price-desc') {
      return list.slice().sort((a, b) => {
        const pa = typeof catalogPriceInfo === 'function' ? catalogPriceInfo(a).price : a.price_halalas;
        const pb = typeof catalogPriceInfo === 'function' ? catalogPriceInfo(b).price : b.price_halalas;
        if (pa == null && pb == null) return 0;
        if (pa == null) return 1;
        if (pb == null) return -1;
        return order === 'price-asc' ? pa - pb : pb - pa;
      });
    }
    return list;
  }

  function renderGrid() {
    const grid = $('categoryGrid');
    const status = $('categoryStatus');
    const items = filteredProducts();
    grid.replaceChildren();
    status.hidden = true;
    if (!items.length) {
      status.textContent = products.length ? 'لا توجد منتجات تطابق بحثك في هذا القسم.' : 'لا توجد منتجات متاحة في هذا القسم حالياً.';
      status.hidden = false;
      return;
    }
    items.forEach(product => {
      const card = el('article', 'categoryCard');
      const link = el('a', 'categoryCardMedia'); link.href = '/product/' + encodeURIComponent(product.id); link.setAttribute('aria-label', product.name);
      const image = safeImage(product.image);
      if (image) {
        const img = el('img'); img.src = image; img.alt = product.name; img.loading = 'lazy'; img.decoding = 'async'; img.width = 400; img.height = 400;
        if (image.startsWith('/static/assets/') && image.endsWith('.webp')) {
          img.srcset = image.replace(/\.webp$/, '-400.webp') + ' 400w, ' + image + ' 720w';
          img.sizes = '(max-width:700px) 44vw, 300px';
        }
        link.append(img);
      } else link.append(el('span', 'categoryCardEmoji', Array.from(String(product.name || '').trim())[0] || 'ل'));
      card.append(link);
      const body = el('div', 'categoryCardBody');
      body.append(el('h2', '', product.name));
      const packageLabel = typeof catalogPackageLabel === 'function' ? catalogPackageLabel(product) : '';
      if (packageLabel) body.append(el('p', 'categoryCardNote', packageLabel));
      const info = typeof catalogPriceInfo === 'function' ? catalogPriceInfo(product) : {price: Number(product.price_halalas) || null, variable: false};
      const meta = el('div', 'categoryCardMeta');
      const price = el('b', '', info.price == null ? 'غير متاح' : (info.variable ? 'يبدأ من ' : '') + formatCustomerMoney(info.price));
      meta.append(price);
      const open = el('a', 'categoryCardLink', 'عرض المنتج'); open.href = '/product/' + encodeURIComponent(product.id);
      meta.append(open);
      body.append(meta);
      card.append(body);
      grid.append(card);
    });
    const firstImage = typeof grid.querySelector === 'function' ? grid.querySelector('.categoryCardMedia img') : null;
    if (firstImage) { firstImage.loading = 'eager'; firstImage.setAttribute('fetchpriority', 'high'); }
  }

  function renderChips() {
    const nav = $('categoryChips');
    nav.replaceChildren();
    const populated = new Set((catalog.products || []).filter(product => product && product.enabled).map(product => product.cat));
    const items = (catalog.categories || []).filter(item => item && populated.has(item.id));
    if (!items.length) return;
    items.forEach(item => {
      const link = el('a', 'categoryChipLink', item.name);
      link.href = '/category/' + encodeURIComponent(item.id);
      if (item.id === category.id) { link.classList.add('active'); link.setAttribute('aria-current', 'page'); }
      nav.append(link);
    });
  }

  function renderBreadcrumb() {
    const nav = $('categoryBreadcrumb');
    nav.replaceChildren();
    const home = el('a', '', 'الرئيسية'); home.href = '/'; nav.append(home);
    nav.append(el('span', '', '‹'));
    const all = el('a', '', 'المنتجات'); all.href = '/#catalogStart'; nav.append(all);
    nav.append(el('span', '', '‹'));
    nav.append(el('b', '', category.name));
    nav.hidden = false;
  }

  function init(data) {
    catalog = data || {};
    const contact = safeContact(catalog.contact_url);
    const footerContact = $('footerContact');
    if (contact && footerContact) { footerContact.href = contact; footerContact.hidden = false; }
    const match = String(location.pathname || '').match(/^\/category\/([A-Za-z0-9_-]{1,40})\/?$/);
    const id = match ? match[1] : '';
    category = (Array.isArray(catalog.categories) ? catalog.categories : []).find(item => item && item.id === id);
    if (!category) { $('categoryState').hidden = true; $('categoryEmpty').hidden = false; return; }
    products = (catalog.products || []).filter(product => product && product.enabled && product.cat === category.id);
    if (document.title && category.name) document.title = category.name + ' | ليف ريف';
    $('categoryTitle').textContent = category.name;
    $('categoryDescription').textContent = String(category.description || '').trim() || 'خضار مجهّزة حسب اختيارك، جاهزة لمطبخك.';
    const hero = typeof document.querySelector === 'function' ? document.querySelector('.categoryHero') : null;
    const visualProduct = products.find(item => safeImage(item.image));
    if (hero && visualProduct && !hero.querySelector('.categoryHeroVisual')) {
      const visual = el('img', 'categoryHeroVisual');
      visual.src = safeImage(visualProduct.image); visual.alt = visualProduct.name || ''; visual.width = 400; visual.height = 400;
      visual.loading = 'eager'; visual.decoding = 'async';
      hero.append(visual);
    }
    const count = products.length;
    const countText = !count ? 'لا توجد منتجات متاحة حالياً' : count === 1 ? 'منتج واحد متاح' : count === 2 ? 'منتجان متاحان' : count <= 10 ? count + ' منتجات متاحة' : count + ' منتجاً متاحاً';
    $('categoryCount').textContent = countText;
    $('categoryCount').textContent = $('categoryCount').textContent.replace(/\d/g, digit => '٠١٢٣٤٥٦٧٨٩'[Number(digit)]);
    renderBreadcrumb();
    renderChips();
    renderGrid();
    $('categorySearch').addEventListener('input', event => { query = event.target.value; renderGrid(); });
    $('categorySort').addEventListener('change', event => { order = event.target.value; renderGrid(); });
    $('categoryState').hidden = true;
    $('categoryContent').hidden = false;
  }

  fetch('/api/catalog', {headers: {Accept: 'application/json'}, credentials: 'same-origin'})
    .then(response => { if (!response.ok) throw new Error('catalog'); return response.json(); })
    .then(init)
    .catch(() => { $('categoryState').hidden = true; $('categoryEmpty').hidden = false; });
})();
