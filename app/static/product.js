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
  const arabicDigits = value => String(value).replace(/\d/g, digit => '٠١٢٣٤٥٦٧٨٩'[Number(digit)]);
  const safeContact = value => typeof value === 'string' && /^https:\/\/wa\.me\/9665[0-9]{8}$/.test(value) ? value : '';
  const STORAGE_KEY = 'leafreef_cart_v3';
  let catalog = null;
  let product = null;
  let selectedPackage = null;
  let selectedPreparation = '';
  let quantity = 1;
  let shopActive = false;

  const keyFor = (productId, variantId, modifierId) => variantId === 'default' && !modifierId ? productId : [productId, variantId, modifierId].join('|');
  const readCart = () => {
    try {
      const raw = JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}');
      return raw && typeof raw === 'object' && !Array.isArray(raw) ? raw : {};
    } catch { return {}; }
  };
  const storedQty = (cart, key) => {
    const raw = cart[key];
    const qty = typeof raw === 'object' && raw ? raw.qty : raw;
    return Number.isInteger(qty) && qty > 0 && qty <= 30 ? qty : 0;
  };
  const unitPrice = () => {
    if (!selectedPackage) return 0;
    const prep = packagePreparations(product, selectedPackage.id).find(item => item.id === selectedPreparation);
    return Number(selectedPackage.price_halalas) + (prep ? Number(prep.extra_halalas) || 0 : 0);
  };

  function showEmpty() {
    $('productState').hidden = true;
    $('productDetail').hidden = true;
    $('productEmpty').hidden = false;
  }

  function imageNode(className) {
    const image = safeImage(product.image);
    if (!image) {
      const fallback = el('span', className + ' productEmoji', Array.from(String(product.name || '').trim())[0] || 'ل');
      fallback.setAttribute('aria-hidden', 'true');
      return fallback;
    }
    const img = el('img', className);
    img.width = 400; img.height = 400;
    img.src = image;
    img.alt = product.name;
    if (className === 'productPhoto') { img.loading = 'eager'; img.setAttribute('fetchpriority', 'high'); }
    if (image.startsWith('/static/assets/') && image.endsWith('.webp')) {
      img.srcset = image.replace(/\.webp$/, '-400.webp') + ' 400w, ' + image + ' 720w';
      img.sizes = '(max-width:700px) 90vw, 460px';
    }
    return img;
  }

  function renderBreadcrumb() {
    const category = (catalog.categories || []).find(item => item.id === product.cat);
    const nav = $('productBreadcrumb');
    nav.replaceChildren();
    const home = el('a', '', 'الرئيسية'); home.href = '/'; nav.append(home);
    nav.append(el('span', '', '‹'));
    nav.append(el('a', '', 'المنتجات')); nav.lastChild.href = '/#catalogStart';
    if (category) {
      nav.append(el('span', '', '‹'));
      const cat = el('a', '', category.name); cat.href = '/category/' + encodeURIComponent(category.id); nav.append(cat);
    }
    nav.append(el('span', '', '‹'));
    nav.append(el('b', '', product.name));
    nav.hidden = false;
  }

  function renderPackages() {
    const holder = $('productPackages');
    if (!holder) return;
    holder.replaceChildren();
    const packages = availablePackages(product);
    if (!packages.length) {
      holder.append(el('p', 'productUnavailable', 'لا توجد عبوة متاحة لهذا المنتج حالياً.'));
      return;
    }
    packages.forEach(pack => {
      const soldOut = pack.stock === 0;
      const button = el('button', 'productOptionBtn');
      button.type = 'button';
      button.disabled = soldOut;
      button.setAttribute('aria-pressed', String(selectedPackage && selectedPackage.id === pack.id));
      const displayName = packageDisplayName(pack);
      const weightText = weightLabel(pack.weight, product.unit);
      const name = displayName || weightText;
      const metaText = soldOut
        ? 'نفدت الكمية'
        : ((displayName && weightText && displayName !== weightText) ? weightText + ' · ' : '') + formatCustomerMoney(pack.price_halalas);
      button.append(el('b', '', name), el('span', '', metaText));
      button.addEventListener('click', () => {
        selectedPackage = pack; selectedPreparation = ''; quantity = 1;
        renderPackages(); renderPreparations(); updateSummary();
      });
      holder.append(button);
    });
  }

  function renderPreparations() {
    const section = $('productPreparations');
    const holder = $('productPrepOptions');
    if (!section || !holder || !selectedPackage) return;
    holder.replaceChildren();
    const preps = packagePreparations(product, selectedPackage.id);
    section.hidden = !preps.length;
    if (!preps.length) return;
    preps.forEach(prep => {
      const button = el('button', 'productOptionBtn');
      button.type = 'button'; button.setAttribute('aria-pressed', String(selectedPreparation === prep.id));
      button.append(el('b', '', prep.name), el('span', '', prep.extra_halalas > 0 ? '+' + formatCustomerMoney(prep.extra_halalas) : 'بدون رسوم إضافية'));
      button.addEventListener('click', () => { selectedPreparation = selectedPreparation === prep.id ? '' : prep.id; renderPreparations(); updateSummary(); });
      holder.append(button);
    });
  }

  function updateSummary() {
    const priceNode = $('productPrice');
    if (priceNode) priceNode.textContent = selectedPackage ? formatCustomerMoney(unitPrice()) : 'غير متاح';
    const weight = $('productWeight');
    if (weight && selectedPackage) weight.textContent = weightLabel(selectedPackage.weight, product.unit) + ' · عبوة جاهزة للاستخدام';
    const qty = $('productQty');
    if (qty) qty.textContent = arabicDigits(quantity);
    const plus = $('productQtyPlus'), minus = $('productQtyMinus'), add = $('productAdd');
    const stock = selectedPackage ? selectedPackage.stock : 0;
    if (plus) plus.disabled = !selectedPackage || quantity >= (stock == null ? 30 : Math.min(30, stock));
    if (minus) minus.disabled = quantity <= 1;
    if (add) {
      add.disabled = !shopActive || !selectedPackage || stock === 0;
      add.textContent = shopActive ? (stock === 0 ? 'نفدت الكمية' : 'أضف إلى السلة') : 'المتجر غير مفعّل حالياً';
    }
    const stickyPrice = $('productStickyPrice'); if (stickyPrice) stickyPrice.textContent = selectedPackage ? formatCustomerMoney(unitPrice() * quantity) : 'غير متاح';
    const stickyMeta = $('productStickyMeta');
    if (stickyMeta) {
      const prep = selectedPackage ? packagePreparations(product, selectedPackage.id).find(item => item.id === selectedPreparation) : null;
      stickyMeta.textContent = selectedPackage
        ? [selectedPackage.name, weightLabel(selectedPackage.weight, product.unit), prep && prep.name].filter(Boolean).join(' · ')
        : '';
    }
    const stickyAdd = $('productStickyAdd');
    if (stickyAdd) {
      stickyAdd.disabled = !shopActive || !selectedPackage || stock === 0;
      stickyAdd.textContent = add ? add.textContent : 'أضف إلى السلة';
    }
  }

  function addToCart() {
    if (!shopActive || !selectedPackage) return;
    const message = $('productCartStatus');
    const prep = packagePreparations(product, selectedPackage.id).find(item => item.id === selectedPreparation);
    const key = keyFor(product.id, selectedPackage.id, prep ? prep.id : '');
    const price = unitPrice();
    const stock = selectedPackage.stock;
    const cart = readCart();
    const existing = storedQty(cart, key);
    const otherDemand = Object.keys(cart).reduce((sum, other) => {
      const [pid, vid] = other.split('|');
      return pid === product.id && (vid || 'default') === selectedPackage.id && other !== key ? sum + storedQty(cart, other) : sum;
    }, 0);
    const merged = existing + quantity;
    const cap = stock == null ? 30 : Math.min(30, stock);
    if (merged > cap) {
      message.textContent = stock == null ? 'الحد الأقصى ٣٠ عبوة من هذا المنتج.' : 'الكمية المتاحة من هذه العبوة ' + stock + ' فقط.';
      message.hidden = false;
      return;
    }
    if (merged + otherDemand > cap) {
      message.textContent = 'مجموع الكمية المطلوبة من هذه العبوة يتجاوز المتاح (' + cap + ').';
      message.hidden = false;
      return;
    }
    cart[key] = {qty: merged, unit_halalas: price};
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(cart)); } catch { message.textContent = 'تعذّر حفظ السلة في هذا المتصفح.'; message.hidden = false; return; }
    $('productCartStatus').replaceChildren(
      el('span', '', 'تمت إضافة ' + product.name + ' إلى السلة.'),
      Object.assign(el('a', 'btnPrimary', 'إكمال الطلب'), {href: '/?cart=1'}),
      Object.assign(el('a', 'btnGhost', 'متابعة التسوق'), {href: '/#catalogStart'})
    );
    message.hidden = false;
  }

  function renderRelated() {
    const section = $('productRelated');
    const items = (catalog.products || []).filter(item => item && item.enabled && item.cat === product.cat && item.id !== product.id).slice(0, 3);
    if (!items.length) { section.hidden = true; return; }
    section.replaceChildren(el('h2', '', 'منتجات من القسم نفسه'));
    const grid = el('div', 'productRelatedGrid');
    items.forEach(item => {
      const card = el('a', 'relatedCard'); card.href = '/product/' + encodeURIComponent(item.id);
      const image = safeImage(item.image);
      if (image) { const img = el('img'); img.width = 400; img.height = 400; img.src = image; img.alt = item.name; img.loading = 'lazy'; card.append(img); }
      else card.append(el('span', 'relatedEmoji', item.emoji || '🌿'));
      card.append(el('h3', '', item.name));
      const info = availablePackages(item).filter(pack => pack.stock !== 0);
      const price = info.length ? Math.min(...info.flatMap(pack => packagePreparations(item, pack.id).length ? packagePreparations(item, pack.id).map(prep => pack.price_halalas + prep.extra_halalas) : [pack.price_halalas])) : null;
      const weights = [...new Set(info.map(pack => weightLabel(pack.weight, item.unit)).filter(Boolean))];
      if (weights.length) card.append(el('span', 'weightLabel', weights.join(' / ')));
      card.append(el('b', '', price ? formatCustomerMoney(price) : 'غير متاح'));
      grid.append(card);
    });
    section.append(grid);
    section.hidden = false;
  }

  function renderProduct() {
    const category = (catalog.categories || []).find(item => item.id === product.cat);
    const article = $('productDetail');
    article.replaceChildren();
    const media = el('div', 'productGallery');
    media.append(imageNode('productPhoto'));
    article.append(media);
    const info = el('div', 'productInfo');
    if (category) {
      const catLink = el('a', 'productCatKicker', category.name);
      catLink.href = '/category/' + encodeURIComponent(category.id);
      info.append(catLink);
    }
    info.append(el('h1', '', product.name));
    if (product.description) info.append(el('p', 'productDescription', product.description));
    const priceRow = el('div', 'productPriceRow');
    priceRow.append(el('strong', 'productPrice', '—'), el('span', 'productWeight', '', ));
    priceRow.firstChild.id = 'productPrice';
    priceRow.lastChild.id = 'productWeight';
    info.append(priceRow);

    const packagesSection = el('section', 'productChoices');
    packagesSection.append(el('h2', '', availablePackages(product).length > 1 ? 'اختر العبوة' : 'العبوة'));
    const packagesHolder = el('div', 'productOptionGrid'); packagesHolder.id = 'productPackages';
    packagesSection.append(packagesHolder);
    info.append(packagesSection);

    const prepSection = el('section', 'productChoices');
    prepSection.id = 'productPreparations';
    prepSection.append(el('h2', '', 'التجهيز (اختياري)'));
    const prepHolder = el('div', 'productOptionGrid'); prepHolder.id = 'productPrepOptions';
    prepSection.append(prepHolder);
    info.append(prepSection);

    const buy = el('div', 'productBuyRow');
    const qty = el('div', 'productQtyBox');
    const minus = el('button', 'qtyStep', '−'); minus.type = 'button'; minus.id = 'productQtyMinus'; minus.setAttribute('aria-label', 'تقليل الكمية');
    const count = el('b', '', '1'); count.id = 'productQty';
    const plus = el('button', 'qtyStep', '+'); plus.type = 'button'; plus.id = 'productQtyPlus'; plus.setAttribute('aria-label', 'زيادة الكمية');
    qty.append(minus, count, plus);
    const qtyWrap = el('div', 'productQtyWrap');
    qtyWrap.append(el('span', 'productQtyLabel', 'الكمية'), qty);
    const add = el('button', 'btnPrimary productAdd', 'أضف إلى السلة'); add.type = 'button'; add.id = 'productAdd';
    buy.append(qtyWrap, add);
    info.append(buy);
    const status = el('div', 'productCartStatus'); status.id = 'productCartStatus'; status.hidden = true; status.setAttribute('role', 'status');
    info.append(status);

    const guarantees = el('ul', 'productGuarantees');
    guarantees.append(el('li', '', 'خضار تُغسل وتُقطّع بعناية في مطبخنا'), el('li', '', 'التوصيل متاح داخل مدننا حسب رسوم المدينة'), el('li', '', 'طرق الدفع المتاحة تظهر عند إتمام الطلب'));
    info.append(guarantees);
    article.append(info);

    const sticky = el('div', 'productStickyBar');
    sticky.id = 'productStickyBar';
    const stickyInfo = el('div', 'productStickyInfo');
    stickyInfo.append(el('small', '', 'الإجمالي'));
    const stickyPrice = el('strong', '', '—'); stickyPrice.id = 'productStickyPrice';
    stickyInfo.append(stickyPrice);
    const stickyMeta = el('small', 'productStickyMeta', ''); stickyMeta.id = 'productStickyMeta';
    stickyInfo.append(stickyMeta);
    const stickyAdd = el('button', 'btnPrimary', 'أضف إلى السلة'); stickyAdd.type = 'button'; stickyAdd.id = 'productStickyAdd';
    stickyAdd.addEventListener('click', addToCart);
    sticky.append(stickyInfo, stickyAdd);
    article.append(sticky);
    if (typeof window !== 'undefined' && add) {
      // Appear only after the primary add button has scrolled past the viewport,
      // so the fixed bar never covers package/preparation options on first screen.
      const syncSticky = () => {
        if (typeof IntersectionObserver === 'function') {
          const observer = new IntersectionObserver(entries => {
            const entry = entries[0];
            sticky.classList.toggle('is-visible', !entry.isIntersecting && entry.boundingClientRect.bottom <= 0);
          }, {threshold: 0});
          observer.observe(add);
          return;
        }
        const rect = add.getBoundingClientRect();
        sticky.classList.toggle('is-visible', rect.bottom <= 0);
      };
      if (typeof IntersectionObserver !== 'function') {
        window.addEventListener('scroll', syncSticky, {passive: true});
        window.addEventListener('resize', syncSticky);
        if (typeof requestAnimationFrame === 'function') requestAnimationFrame(syncSticky);
      }
      syncSticky();
    } else {
      sticky.classList.add('is-visible');
    }

    const packages = availablePackages(product);
    const inStock = packages.filter(pack => pack.stock !== 0);
    selectedPackage = (inStock.length ? inStock : packages)
      .slice()
      .sort((a, b) => Number(a.price_halalas) - Number(b.price_halalas))[0] || null;
    selectedPreparation = '';
    quantity = 1;
    minus.addEventListener('click', () => { if (quantity > 1) { quantity--; updateSummary(); } });
    plus.addEventListener('click', () => { const stock = selectedPackage ? selectedPackage.stock : 0; if (quantity < (stock == null ? 30 : Math.min(30, stock))) { quantity++; updateSummary(); } });
    add.addEventListener('click', addToCart);
    renderPackages();
    renderPreparations();
    updateSummary();
    renderRelated();
    article.hidden = false;
  }

  function init(data) {
    catalog = data || {};
    shopActive = Boolean(catalog.shop_active);
    const contact = safeContact(catalog.contact_url);
    const footerContact = $('footerContact');
    if (contact && footerContact) { footerContact.href = contact; footerContact.hidden = false; }
    const match = String(location.pathname || '').match(/^\/product\/([A-Za-z0-9_-]{3,40})\/?$/);
    const id = match ? match[1] : '';
    product = (Array.isArray(catalog.products) ? catalog.products : []).find(item => item && item.id === id && item.enabled);
    if (!product) return showEmpty();
    if (document.title && product.name && !document.title.startsWith(product.name)) document.title = product.name + ' | ليف ريف';
    renderBreadcrumb();
    renderProduct();
    $('productState').hidden = true;
  }

  const loadingState = $('productState');
  if (loadingState) loadingState.hidden = false;
  fetch('/api/catalog', {headers: {Accept: 'application/json'}, credentials: 'same-origin'})
    .then(response => { if (!response.ok) throw new Error('catalog'); return response.json(); })
    .then(init)
    .catch(showEmpty);
})();
