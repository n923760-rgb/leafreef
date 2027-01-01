(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  };
  const arDigits = value => String(value).replace(/\d/g, digit => '٠١٢٣٤٥٦٧٨٩'[Number(digit)]);
  const safeImage = value => typeof value === 'string' && /^(?:\/static\/assets\/[A-Za-z0-9_.-]+\.(?:webp|jpg|jpeg|png)|\/media\/[a-f0-9]{32}\.webp)$/.test(value) ? value : '';
  const safeContact = value => typeof value === 'string' && /^https:\/\/wa\.me\/9665[0-9]{8}$/.test(value) ? value : '';
  let catalog = null;

  function productCard(product) {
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
    const category = (catalog.categories || []).find(item => item && item.id === product.cat);
    const packageLabel = typeof catalogPackageLabel === 'function' ? catalogPackageLabel(product) : '';
    const note = [category && category.name, packageLabel].filter(Boolean).join(' · ');
    if (note) body.append(el('p', 'categoryCardNote', note));
    const info = typeof catalogPriceInfo === 'function' ? catalogPriceInfo(product) : {price: Number(product.price_halalas) || null, variable: false};
    const meta = el('div', 'categoryCardMeta');
    meta.append(el('b', '', info.price == null ? 'غير متاح' : (info.variable ? 'يبدأ من ' : '') + formatCustomerMoney(info.price)));
    const open = el('a', 'categoryCardLink', 'عرض المنتج'); open.href = '/product/' + encodeURIComponent(product.id);
    meta.append(open);
    body.append(meta);
    card.append(body);
    return card;
  }

  function setEmpty(title, text) {
    $('searchEmptyTitle').textContent = title;
    $('searchEmptyText').textContent = text;
    $('searchEmpty').hidden = false;
  }

  function renderSuggestions() {
    const holder = $('searchSuggestions');
    if (!holder) return;
    holder.replaceChildren();
    const products = (catalog.products || []).filter(product => product && product.enabled);
    const populated = new Set(products.map(product => product.cat));
    const seen = new Set();
    (catalog.categories || []).forEach(category => {
      if (!category || !populated.has(category.id) || seen.has(category.name)) return;
      seen.add(category.name);
      const chip = el('button', 'searchSuggestionChip', category.name);
      chip.type = 'button';
      chip.addEventListener('click', () => {
        $('searchInput').value = category.name;
        updateQueryInput(category.name);
        render(category.name);
        $('searchInput').focus();
      });
      holder.append(chip);
    });
    holder.hidden = holder.children.length === 0;
  }

  function render(query) {
    const grid = $('searchGrid');
    const status = $('searchStatus');
    const value = String(query || '').trim();
    grid.replaceChildren();
    grid.className = 'categoryGrid';
    status.hidden = true;
    $('searchEmpty').hidden = true;
    if (!value) {
      setEmpty('ابدأ البحث', 'أدخل كلمة للبحث في منتجات المتجر، أو اختر قسمًا من الاقتراحات.');
      if (typeof renderSuggestions === 'function') renderSuggestions();
      return;
    }
    const products = (catalog.products || []).filter(product => product && product.enabled);
    const normalized = typeof normalizeSearch === 'function' ? normalizeSearch(value) : value.toLowerCase();
    const results = typeof searchCatalogProducts === 'function'
      ? searchCatalogProducts(products, catalog.categories || [], normalized)
      : products.filter(product => String(product.name).toLowerCase().includes(normalized));
    const suggestions = $('searchSuggestions');
    if (suggestions) suggestions.hidden = true;
    if (!results.length) {
      setEmpty('لا توجد نتائج', 'لم نعثر على منتجات تطابق «' + value + '». جرّب كلمة أخرى أو اختر قسمًا من الاقتراحات.');
      if (suggestions) suggestions.hidden = suggestions.children.length === 0;
      return;
    }
    grid.className = 'categoryGrid' + (results.length === 1 ? ' is-single' : results.length === 2 ? ' is-few' : '');
    results.forEach(product => grid.append(productCard(product)));
    const firstImage = typeof grid.querySelector === 'function' ? grid.querySelector('.categoryCardMedia img') : null;
    if (firstImage) { firstImage.loading = 'eager'; firstImage.setAttribute('fetchpriority', 'high'); }
    status.textContent = 'عدد النتائج: ' + arDigits(results.length);
    status.hidden = false;
  }

  function updateQueryInput(query) {
    const input = $('searchInput');
    if (input.value !== query) input.value = query;
    const clear = $('searchClear');
    if (clear) clear.hidden = !input.value;
    const url = new URL(location.href);
    if (query) url.searchParams.set('q', query); else url.searchParams.delete('q');
    try { history.replaceState(null, '', url.pathname + url.search); } catch {}
  }

  function init(data) {
    document.body?.classList?.remove('search-pending');
    catalog = data || {};
    const contact = safeContact(catalog.contact_url);
    const footerContact = $('footerContact');
    if (contact && footerContact) { footerContact.href = contact; footerContact.hidden = false; }
    const searchContact = $('searchContact');
    if (searchContact) {
      if (contact) { searchContact.href = contact; searchContact.target = '_blank'; searchContact.rel = 'noopener noreferrer'; searchContact.hidden = false; }
      else { searchContact.hidden = true; }
    }
    renderSuggestions();
    const initial = new URL(location.href).searchParams.get('q') || '';
    updateQueryInput(initial);
    render(initial);
    $('searchInput').addEventListener('input', event => {
      const value = event.target.value;
      updateQueryInput(value);
      render(value);
    });
    const clear = $('searchClear');
    if (clear) clear.addEventListener('click', () => {
      const input = $('searchInput');
      input.value = '';
      updateQueryInput('');
      render('');
      input.focus();
    });
    $('searchForm').addEventListener('submit', event => {
      event.preventDefault();
      updateQueryInput($('searchInput').value.trim());
      render($('searchInput').value);
    });
  }

  document.body?.classList?.add('search-pending');
  fetch('/api/catalog', {headers: {Accept: 'application/json'}, credentials: 'same-origin'})
    .then(response => { if (!response.ok) throw new Error('catalog'); return response.json(); })
    .then(init)
    .catch(() => { document.body?.classList?.remove('search-pending'); setEmpty('البحث غير متاح حالياً', 'تعذّر تحميل المنتجات. حاول مرة أخرى أو تصفّح المتجر.'); });
})();
