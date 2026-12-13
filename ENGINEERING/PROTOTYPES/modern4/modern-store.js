/* Modern 4.0 shared interaction layer. Prototype fixtures only. */
'use strict';

const ASSETS = '../../../app/static/assets/';

const CATALOG = {
  onion: {
    name: 'بصل أحمر مقطّع',
    latin: 'Red onion',
    category: 'cut',
    note: 'حبات حمراء، تقطيع مكعبات أو شرائح، مناسبة للطبخ اليومي.',
    image: ASSETS + 'onion.webp',
    packages: [
      { id: '250', label: '250 جم', price: 6.5 },
      { id: '500', label: '500 جم', price: 11 },
      { id: '1000', label: '1 كجم', price: 19 },
    ],
    preps: [
      { id: 'cube', label: 'مكعبات', extra: 0 },
      { id: 'slice', label: 'شرائح', extra: 1 },
      { id: 'whole', label: 'بدون تقطيع', extra: 0 },
    ],
  },
  tomato: {
    name: 'طماطم مقطّعة',
    latin: 'Tomato',
    category: 'cut',
    note: 'طماطم ناضجة، مقطعة حسب اختيارك، جاهزة للشكشوكة والصلصة.',
    image: ASSETS + 'tomato.webp',
    packages: [
      { id: '250', label: '250 جم', price: 5.5 },
      { id: '500', label: '500 جم', price: 9.5 },
      { id: '1000', label: '1 كجم', price: 17 },
    ],
    preps: [
      { id: 'cube', label: 'مكعبات', extra: 0 },
      { id: 'slice', label: 'شرائح', extra: 1 },
      { id: 'whole', label: 'بدون تقطيع', extra: 0 },
    ],
  },
  carrot: {
    name: 'جزر شرائح',
    latin: 'Carrot',
    category: 'cut',
    note: 'جزر مقشر ومقطع شرائح رفيعة، مناسب للسلطات والشوربة.',
    image: ASSETS + 'carrot.webp',
    packages: [
      { id: '300', label: '300 جم', price: 7.5 },
      { id: '600', label: '600 جم', price: 13 },
    ],
    preps: [
      { id: 'slice', label: 'شرائح', extra: 0 },
      { id: 'stick', label: 'أعواد', extra: 1 },
    ],
  },
  pepper: {
    name: 'فلفل ألوان',
    latin: 'Bell pepper',
    category: 'cut',
    note: 'فلفل أحمر وأصفر وأخضر، مقطع شرائح أو مكعبات.',
    image: ASSETS + 'pepper.webp',
    packages: [
      { id: '250', label: '250 جم', price: 8 },
      { id: '500', label: '500 جم', price: 14 },
    ],
    preps: [
      { id: 'slice', label: 'شرائح', extra: 0 },
      { id: 'cube', label: 'مكعبات', extra: 0 },
    ],
  },
  garlic: {
    name: 'ثوم مقشر',
    latin: 'Garlic',
    category: 'basics',
    note: 'فصوص ثوم مقشرة، جاهزة للتقطيع أو الاستخدام المباشر.',
    image: ASSETS + 'garlic.webp',
    packages: [
      { id: '100', label: '100 جم', price: 7 },
      { id: '250', label: '250 جم', price: 15 },
    ],
    preps: [
      { id: 'whole', label: 'فصوص', extra: 0 },
      { id: 'crush', label: 'مهروس', extra: 1 },
    ],
  },
  ginger: {
    name: 'زنجبيل طازج',
    latin: 'Ginger',
    category: 'basics',
    note: 'زنجبيل طازج، شرائح أو مبشور حسب الاستخدام.',
    image: ASSETS + 'ginger.webp',
    packages: [
      { id: '100', label: '100 جم', price: 8 },
      { id: '250', label: '250 جم', price: 17 },
    ],
    preps: [
      { id: 'slice', label: 'شرائح', extra: 0 },
      { id: 'grate', label: 'مبشور', extra: 1 },
    ],
  },
  chili: {
    name: 'فلفل حار',
    latin: 'Chili',
    category: 'basics',
    note: 'فلفل حار طازج، يُقطع حسب الرغبة.',
    image: ASSETS + 'chili.webp',
    packages: [
      { id: '50', label: '50 جم', price: 4 },
      { id: '100', label: '100 جم', price: 7 },
    ],
    preps: [
      { id: 'whole', label: 'صحيح', extra: 0 },
      { id: 'slice', label: 'شرائح', extra: 0 },
    ],
  },
  box: {
    name: 'بوكس العائلة',
    latin: 'Family box',
    category: 'boxes',
    note: 'تشكيلة أسبوعية: طماطم، جزر، بصل، فلفل، ثوم. تتغير المحتويات حسب الموسم.',
    image: ASSETS + 'storefront-share.jpg',
    packages: [
      { id: 'small', label: 'صغير · 5 أصناف', price: 69 },
      { id: 'family', label: 'عائلي · 8 أصناف', price: 99 },
    ],
    preps: [
      { id: 'prep', label: 'مجهز للطبخ', extra: 10 },
      { id: 'raw', label: 'خضار كاملة', extra: 0 },
    ],
  },
};

const money = value => new Intl.NumberFormat('ar-SA', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
}).format(value) + ' ر.س';

function esc(value) {
  return String(value).replace(/[&<>"']/g, char => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[char]));
}

const state = {
  cart: {},
  current: null,
  packageId: null,
  prepId: null,
  quantity: 1,
  step: 1,
  view: 'store',
};
try {
  const saved = JSON.parse(localStorage.getItem('leafreef_modern4_cart') || '{}');
  if (saved && typeof saved === 'object' && !Array.isArray(saved)) state.cart = saved;
} catch {}

function save() {
  try { localStorage.setItem('leafreef_modern4_cart', JSON.stringify(state.cart)); } catch {}
}

function cartCount() {
  return Object.values(state.cart).reduce((sum, line) => sum + line.qty, 0);
}

function cartSubtotal() {
  return Object.values(state.cart).reduce((sum, line) => {
    const product = CATALOG[line.id];
    if (!product) return sum;
    return sum + line.price * line.qty;
  }, 0);
}

function productDefault(id) {
  const product = CATALOG[id];
  if (!product) return null;
  return { package: product.packages[0], prep: product.preps[0] };
}

function openProduct(id) {
  const product = CATALOG[id];
  if (!product) return;
  state.current = id;
  state.packageId = product.packages[0].id;
  state.prepId = product.preps[0].id;
  state.quantity = 1;
  const sheet = document.querySelector('#modernProductSheet');
  if (!sheet) return;
  sheet.hidden = false;
  document.body.classList.add('sheet-open');
  renderSheet();
  sheet.querySelector('.sheetPanel').focus();
}

function currentChoice() {
  const product = CATALOG[state.current];
  if (!product) return null;
  const pack = product.packages.find(item => item.id === state.packageId) || product.packages[0];
  const prep = product.preps.find(item => item.id === state.prepId) || product.preps[0];
  return { product, pack, prep, price: pack.price + prep.extra };
}

function renderSheet() {
  const choice = currentChoice();
  if (!choice) return;
  const { product, pack, prep, price } = choice;
  const sheet = document.querySelector('#modernProductSheet');
  sheet.querySelector('[data-sheet-image]').src = product.image;
  sheet.querySelector('[data-sheet-image]').alt = product.name;
  sheet.querySelector('[data-sheet-kicker]').textContent = product.latin;
  sheet.querySelector('[data-sheet-title]').textContent = product.name;
  sheet.querySelector('[data-sheet-note]').textContent = product.note;
  sheet.querySelector('[data-package-list]').innerHTML = product.packages.map(item =>
    `<button type="button" class="choice ${item.id === pack.id ? 'is-selected' : ''}" data-package="${item.id}">${esc(item.label)}<small>${money(item.price)}</small></button>`
  ).join('');
  sheet.querySelector('[data-prep-list]').innerHTML = product.preps.map(item =>
    `<button type="button" class="choice ${item.id === prep.id ? 'is-selected' : ''}" data-prep="${item.id}">${esc(item.label)}${item.extra ? `<small>+ ${money(item.extra)}</small>` : '<small>بدون رسوم</small>'}</button>`
  ).join('');
  sheet.querySelector('[data-sheet-qty]').textContent = state.quantity;
  sheet.querySelector('[data-sheet-subtotal]').textContent = money(price * state.quantity);
}

function closeProduct() {
  const sheet = document.querySelector('#modernProductSheet');
  if (!sheet) return;
  sheet.hidden = true;
  document.body.classList.remove('sheet-open');
}

function addCurrent() {
  const choice = currentChoice();
  if (!choice) return;
  const key = [state.current, choice.pack.id, choice.prep.id].join('|');
  const existing = state.cart[key];
  state.cart[key] = {
    id: state.current,
    packageId: choice.pack.id,
    prepId: choice.prep.id,
    label: choice.pack.label + ' · ' + choice.prep.label,
    price: choice.price,
    qty: (existing?.qty || 0) + state.quantity,
  };
  save();
  renderCart();
  closeProduct();
  toast('أُضيفت العبوة إلى السلة');
}

function quickAdd(id) {
  const product = CATALOG[id];
  if (!product) return;
  state.current = id;
  state.packageId = product.packages[0].id;
  state.prepId = product.preps[0].id;
  state.quantity = 1;
  addCurrent();
}

function renderCart() {
  document.querySelectorAll('[data-cart-count]').forEach(el => el.textContent = cartCount());
  const body = document.querySelector('[data-cart-lines]');
  if (!body) return;
  const lines = Object.entries(state.cart).filter(([, line]) => CATALOG[line.id]);
  body.innerHTML = lines.length ? lines.map(([key, line]) => {
    const product = CATALOG[line.id];
    return `<article class="cartLine" data-line="${esc(key)}">
      <img src="${product.image}" alt="">
      <div><strong>${esc(product.name)}</strong><small>${esc(line.label)}</small><span>${money(line.price)}</span></div>
      <div class="cartLineControls"><button type="button" data-line-minus="${esc(key)}" aria-label="تقليل">−</button><b>${line.qty}</b><button type="button" data-line-plus="${esc(key)}" aria-label="زيادة">+</button></div>
      <button type="button" class="removeLine" data-line-remove="${esc(key)}" aria-label="إزالة">×</button>
    </article>`;
  }).join('') : '<div class="emptyCart"><b>السلة فارغة</b><p>ابدأ باختيار عبوة من المتجر.</p></div>';
  const subtotal = document.querySelector('[data-cart-subtotal]');
  if (subtotal) subtotal.textContent = money(cartSubtotal());
  const checkout = document.querySelector('[data-checkout]');
  if (checkout) checkout.disabled = !lines.length;
}

function openCart() {
  const drawer = document.querySelector('#modernCart');
  if (!drawer) return;
  drawer.hidden = false;
  document.body.classList.add('drawer-open');
  renderCart();
  drawer.querySelector('.drawerPanel').focus();
}

function closeCart() {
  const drawer = document.querySelector('#modernCart');
  if (!drawer) return;
  drawer.hidden = true;
  document.body.classList.remove('drawer-open');
}

function adjustLine(key, delta) {
  const line = state.cart[key];
  if (!line) return;
  line.qty += delta;
  if (line.qty <= 0) delete state.cart[key];
  save();
  renderCart();
}

function removeLine(key) {
  delete state.cart[key];
  save();
  renderCart();
}

function toast(message) {
  const el = document.querySelector('#modernToast');
  if (!el) return;
  el.textContent = message;
  el.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { el.hidden = true; }, 2400);
}

function switchView(view) {
  state.view = view;
  document.body.dataset.view = view;
  document.querySelectorAll('[data-view-target]').forEach(el => {
    el.hidden = el.dataset.viewTarget !== view;
  });
  document.querySelectorAll('[data-view-btn]').forEach(btn => {
    btn.setAttribute('aria-pressed', String(btn.dataset.viewBtn === view));
  });
  window.scrollTo({ top: 0, behavior: 'instant' });
}

function switchAdminTab(name) {
  document.querySelectorAll('[data-admin-panel]').forEach(panel => {
    panel.hidden = panel.dataset.adminPanel !== name;
  });
  document.querySelectorAll('[data-admin-tab]').forEach(tab => {
    tab.setAttribute('aria-selected', String(tab.dataset.adminTab === name));
  });
}

function startCheckout() {
  if (!cartCount()) return;
  closeCart();
  const overlay = document.querySelector('#modernCheckout');
  if (!overlay) return;
  overlay.hidden = false;
  document.body.classList.add('checkout-open');
  state.step = 1;
  renderCheckout();
  overlay.querySelector('.checkoutPanel').focus();
}

function renderCheckout() {
  const overlay = document.querySelector('#modernCheckout');
  if (!overlay) return;
  const step = state.step;
  overlay.querySelector('[data-checkout-step]').textContent = step === 1 ? '١' : '٢';
  overlay.querySelector('[data-checkout-title]').textContent = step === 1 ? 'أين نوصل طلبك؟' : 'راجع طلبك';
  overlay.querySelector('[data-checkout-body]').innerHTML = step === 1
    ? `<label>المدينة<select><option>أبها</option><option>خميس مشيط</option></select></label><label>الحي أو العنوان<input placeholder="مثال: حي المنسك"></label><p class="checkoutHint">هذه معاينة تجريبية؛ لا يُنشأ طلب حقيقي ولا يُخصم مبلغ.</p>`
    : `<div class="checkoutReview"><span>${cartCount()} عبوة</span><b>${money(cartSubtotal())}</b></div><div class="checkoutTrust"><span>✓ دفع عند الاستلام أو تحويل</span><span>✓ تصلك رسالة تأكيد</span></div><p class="checkoutHint">الخطوة التالية في النسخة الحقيقية تفتح تأكيد الطلب الآمن. هنا سنعرض نجاحًا تجريبيًا فقط.</p>`;
  overlay.querySelector('[data-checkout-next]').textContent = step === 1 ? 'متابعة إلى المراجعة' : 'إتمام تجريبي';
}

function nextCheckout() {
  if (state.step === 1) {
    state.step = 2;
    renderCheckout();
    return;
  }
  if (state.step === 2) {
    state.step = 3;
    const overlay = document.querySelector('#modernCheckout');
    overlay.querySelector('[data-checkout-title]').textContent = 'تمت المعاينة بنجاح';
    overlay.querySelector('[data-checkout-step]').textContent = '✓';
    overlay.querySelector('[data-checkout-body]').innerHTML = `<div class="checkoutSuccess"><div class="successMark">✓</div><p>هذه نهاية الرحلة التجريبية. لم يُنشأ طلب، ولم يُحفظ عنوان، ولم يُخصم أي مبلغ.</p></div>`;
    overlay.querySelector('[data-checkout-next]').textContent = 'العودة للمتجر';
  } else {
    document.querySelector('#modernCheckout').hidden = true;
    document.body.classList.remove('checkout-open');
  }
}

function filterCatalog(category) {
  document.querySelectorAll('[data-filter]').forEach(btn => {
    btn.setAttribute('aria-pressed', String(btn.dataset.filter === category));
    btn.classList.toggle('is-active', btn.dataset.filter === category);
  });
  document.querySelectorAll('[data-product-card]').forEach(card => {
    card.hidden = category !== 'all' && card.dataset.cat !== category;
  });
  const search = document.querySelector('[data-search]');
  if (search?.value.trim()) applySearch(search.value);
}

function applySearch(value) {
  const term = String(value || '').trim().toLocaleLowerCase('ar');
  document.querySelectorAll('[data-product-card]').forEach(card => {
    const haystack = (card.dataset.name || '') + ' ' + (card.dataset.keywords || '');
    const matches = (!term || haystack.toLocaleLowerCase('ar').includes(term));
    const category = document.querySelector('[data-filter].is-active')?.dataset.filter || 'all';
    card.hidden = !matches || (category !== 'all' && card.dataset.cat !== category);
  });
}

function bind() {
  document.addEventListener('click', event => {
    const open = event.target.closest('[data-open-product]');
    if (open) { event.preventDefault(); openProduct(open.dataset.openProduct); return; }
    const quick = event.target.closest('[data-quick-add]');
    if (quick) { event.preventDefault(); quickAdd(quick.dataset.quickAdd); return; }
    const cartOpen = event.target.closest('[data-cart-open]');
    if (cartOpen) { event.preventDefault(); openCart(); return; }
    const close = event.target.closest('[data-sheet-close], [data-cart-close], [data-checkout-close]');
    if (close) {
      if (close.closest('#modernProductSheet')) closeProduct();
      else if (close.closest('#modernCart')) closeCart();
      else if (close.closest('#modernCheckout')) {
        document.querySelector('#modernCheckout').hidden = true;
        document.body.classList.remove('checkout-open');
      }
      return;
    }
    const pack = event.target.closest('[data-package]');
    if (pack) { state.packageId = pack.dataset.package; renderSheet(); return; }
    const prep = event.target.closest('[data-prep]');
    if (prep) { state.prepId = prep.dataset.prep; renderSheet(); return; }
    if (event.target.closest('[data-sheet-plus]')) { state.quantity = Math.min(20, state.quantity + 1); renderSheet(); return; }
    if (event.target.closest('[data-sheet-minus]')) { state.quantity = Math.max(1, state.quantity - 1); renderSheet(); return; }
    if (event.target.closest('[data-sheet-add]')) { addCurrent(); return; }
    const plus = event.target.closest('[data-line-plus]');
    if (plus) { adjustLine(plus.dataset.linePlus, 1); return; }
    const minus = event.target.closest('[data-line-minus]');
    if (minus) { adjustLine(minus.dataset.lineMinus, -1); return; }
    const remove = event.target.closest('[data-line-remove]');
    if (remove) { removeLine(remove.dataset.lineRemove); return; }
    if (event.target.closest('[data-checkout]')) { startCheckout(); return; }
    if (event.target.closest('[data-checkout-next]')) { nextCheckout(); return; }
    const filter = event.target.closest('[data-filter]');
    if (filter) { filterCatalog(filter.dataset.filter); return; }
    const view = event.target.closest('[data-view-btn]');
    if (view) { switchView(view.dataset.viewBtn); return; }
    const tab = event.target.closest('[data-admin-tab]');
    if (tab) { switchAdminTab(tab.dataset.adminTab); return; }
    if (event.target.closest('[data-publish]')) {
      const status = document.querySelector('[data-publish-status]');
      if (status) status.textContent = 'نُشر للعملاء الآن';
      toast('تم النشر في المعاينة');
    }
  });

  document.addEventListener('input', event => {
    if (event.target.matches('[data-search]')) applySearch(event.target.value);
  });

  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      closeProduct(); closeCart();
      const checkout = document.querySelector('#modernCheckout');
      if (checkout && !checkout.hidden) { checkout.hidden = true; document.body.classList.remove('checkout-open'); }
    }
  });

  renderCart();
  switchAdminTab('overview');
  try { if (new URL(location.href).searchParams.get('admin') === '1') switchView('admin'); } catch {}
  const concept = document.body.dataset.concept || 'editorial';
  document.querySelectorAll('[data-concept-label]').forEach(el => el.textContent = concept === 'editorial' ? 'Editorial Commerce' : concept === 'minimal' ? 'Fresh Minimal' : 'Market Studio');
}

function injectOverlays() {
  let markup = `
  <div id="modernProductSheet" class="modernOverlay" hidden>
    <div class="sheetBackdrop" data-sheet-close></div>
    <section class="sheetPanel" role="dialog" aria-modal="true" aria-labelledby="modernSheetTitle" tabindex="-1">
      <button type="button" class="overlayClose" data-sheet-close aria-label="إغلاق">×</button>
      <div class="sheetMedia"><img data-sheet-image alt=""><span data-sheet-kicker></span></div>
      <div class="sheetCopy">
        <p class="sheetKicker">اختر العبوة والتجهيز</p>
        <h2 id="modernSheetTitle" data-sheet-title></h2>
        <p data-sheet-note></p>
        <div class="choiceGroup"><span>الوزن</span><div data-package-list class="choiceList"></div></div>
        <div class="choiceGroup"><span>طريقة التجهيز</span><div data-prep-list class="choiceList"></div></div>
        <div class="sheetBuy"><div><small>الإجمالي</small><b data-sheet-subtotal></b></div><div class="qtyControl"><button type="button" data-sheet-minus aria-label="تقليل">−</button><b data-sheet-qty>1</b><button type="button" data-sheet-plus aria-label="زيادة">+</button></div><button type="button" class="primaryButton" data-sheet-add>أضف إلى السلة</button></div>
        <p class="prototypeNote">بيانات واجهة تجريبية · لا يتم إنشاء طلب أو خصم مبلغ.</p>
      </div>
    </section>
  </div>
  <div id="modernCart" class="modernOverlay" hidden>
    <div class="sheetBackdrop" data-cart-close></div>
    <section class="drawerPanel" role="dialog" aria-modal="true" aria-labelledby="modernCartTitle" tabindex="-1">
      <div class="drawerHead"><div><small>طلبك</small><h2 id="modernCartTitle">السلة</h2></div><button type="button" class="overlayClose" data-cart-close aria-label="إغلاق">×</button></div>
      <div class="cartLines" data-cart-lines></div>
      <div class="drawerFoot"><div class="subtotalRow"><span>الإجمالي</span><b data-cart-subtotal>0 ر.س</b></div><p class="prototypeNote">الأسعار تجريبية؛ تُحسب نهائيًا من الخادم في المتجر الحقيقي.</p><button type="button" class="primaryButton" data-checkout>متابعة الطلب</button></div>
    </section>
  </div>
  <div id="modernCheckout" class="modernOverlay" hidden>
    <div class="sheetBackdrop" data-checkout-close></div>
    <section class="checkoutPanel" role="dialog" aria-modal="true" aria-labelledby="modernCheckoutTitle" tabindex="-1">
      <div class="checkoutTop"><span class="checkoutStep" data-checkout-step>١</span><small>خطوة تجريبية</small><button type="button" class="overlayClose" data-checkout-close aria-label="إغلاق">×</button></div>
      <h2 id="modernCheckoutTitle" data-checkout-title></h2>
      <div class="checkoutBody" data-checkout-body></div>
      <button type="button" class="primaryButton checkoutNext" data-checkout-next></button>
      <p class="prototypeNote">لا يتم إرسال بيانات أو إنشاء طلب في هذا النموذج.</p>
    </section>
  </div>
  <div id="modernToast" class="modernToast" role="status" hidden></div>`;
  document.body.insertAdjacentHTML('beforeend', markup);
}

document.addEventListener('DOMContentLoaded', () => {
  injectOverlays();
  bind();
});
