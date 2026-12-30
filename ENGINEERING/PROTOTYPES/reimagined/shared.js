/* Leaf Reef reimagined prototypes — shared behaviour, no framework. */
'use strict';

const LEAF_PRODUCTS = {
  tomato: {name:'طماطم مقطّعة', latin:'Cherry tomato', price:1200, unit:'250 جم', category:'ثمار', image:'assets/tomato.webp', note:'حلوة، متماسكة، ومقطوفة هذا الأسبوع.'},
  onion: {name:'بصل أحمر', latin:'Red onion', price:750, unit:'500 جم', category:'جذور', image:'assets/onion.webp', note:'طبقات رقيقة وحدة متوازنة للسلطات.'},
  carrot: {name:'جزر مقطّع', latin:'Cut carrot', price:800, unit:'300 جم', category:'مجهّز', image:'assets/carrot.webp', note:'مقطّع جاهز للطبخ أو التقديم.'},
  pepper: {name:'فلفل أخضر', latin:'Sweet peppers', price:1400, unit:'250 جم', category:'ثمار', image:'assets/pepper.webp', note:'قرمشة خضراء واضحة.'},
  garlic: {name:'ثوم مقشّر', latin:'Peeled garlic', price:900, unit:'100 جم', category:'مجهّز', image:'assets/garlic.webp', note:'مقشّر وجاهز، بلا فوضى.'},
  ginger: {name:'زنجبيل مقطّع', latin:'Sliced ginger', price:850, unit:'100 جم', category:'جذور', image:'assets/ginger.webp', note:'شرائح رقيقة للشاي والطبخ.'},
  chili: {name:'فلفل حار', latin:'Hot chili', price:600, unit:'100 جم', category:'ثمار', image:'assets/chili.webp', note:'حرارة واضحة، استخدمه بحساب.'},
  mix: {name:'خلطة الطبخ اليومية', latin:'Daily cooking mix', price:1800, unit:'400 جم', category:'مجهّز', image:'assets/mix.webp', note:'بصل وجزر وكرفس، الأساس لأي طبق.'}
};

const LEAF_CART = new Map();
const money = n => new Intl.NumberFormat('ar-SA', {maximumFractionDigits:0}).format(n) + ' ر.س';
const byId = id => document.getElementById(id);

function leafToast(message) {
  let toast = byId('leafToast');
  if (!toast) {
    toast = document.createElement('div');
    toast.id = 'leafToast';
    toast.className = 'leafToast';
    toast.setAttribute('role', 'status');
    toast.setAttribute('aria-live', 'polite');
    document.body.appendChild(toast);
  }
  toast.textContent = message;
  toast.classList.add('is-visible');
  clearTimeout(window.__leafToastTimer);
  window.__leafToastTimer = setTimeout(() => toast.classList.remove('is-visible'), 2200);
}

function leafCount() {
  let count = 0;
  for (const item of LEAF_CART.values()) count += item.qty;
  document.querySelectorAll('[data-cart-count]').forEach(node => node.textContent = count);
  return count;
}

function leafAdd(id, qty = 1, options = {}) {
  const product = LEAF_PRODUCTS[id];
  if (!product) return;
  const key = id + '|' + (options.package || '') + '|' + (options.prep || '');
  const line = LEAF_CART.get(key) || {id, product, qty: 0, package: options.package || product.unit, prep: options.prep || 'طبيعي'};
  line.qty += qty;
  LEAF_CART.set(key, line);
  leafCount();
  leafToast('أُضيف ' + product.name + ' إلى السلة');
}

function leafCartMarkup() {
  if (!LEAF_CART.size) return '<div class="leafEmpty"><span>سلتك فارغة الآن.</span><button type="button" class="leafLink" data-close-cart>ابدأ من الحصاد</button></div>';
  let total = 0;
  const lines = [...LEAF_CART.entries()].map(([key, line]) => {
    total += line.product.price * line.qty;
    return `<li class="leafCartLine"><img src="${line.product.image}" alt="" width="56" height="56"><div><strong>${line.product.name}</strong><small>${line.package} · ${line.prep}</small></div><span>${line.qty} × ${money(line.product.price)}</span></li>`;
  }).join('');
  return `<ul class="leafCartLines">${lines}</ul><div class="leafCartTotal"><span>الإجمالي</span><strong>${money(total)}</strong></div><button type="button" class="leafPrimary" data-checkout>متابعة الطلب</button>`;
}

function openLeafCart() {
  const panel = byId('leafCart');
  if (!panel) return;
  byId('leafCartBody').innerHTML = leafCartMarkup();
  panel.hidden = false;
  document.body.classList.add('leafNoScroll');
  byId('leafCartClose')?.focus();
}

function closeLeafCart() {
  const panel = byId('leafCart');
  if (!panel) return;
  panel.hidden = true;
  document.body.classList.remove('leafNoScroll');
}

function openLeafProduct(id) {
  const product = LEAF_PRODUCTS[id];
  if (!product) return;
  const dialog = byId('leafProduct');
  if (!dialog) return;
  byId('leafProductBody').innerHTML = `
    <div class="leafProductVisual"><img src="${product.image}" alt="${product.name}" width="600" height="400"></div>
    <div class="leafProductCopy"><p class="leafKicker">${product.category} · ${product.latin}</p><h2>${product.name}</h2><p class="leafProductNote">${product.note}</p>
    <label>العبوة<select id="leafPackage"><option>${product.unit}</option><option>${product.unit.replace(/\d+/, m => Number(m) * 2)} — عبوة أكبر</option></select></label>
    <label>التجهيز<select id="leafPrep"><option>طبيعي</option><option>مقطّع</option><option>مكعبات</option></select></label>
    <div class="leafProductBuy"><strong>${money(product.price)}</strong><button type="button" class="leafPrimary" data-add-dialog="${id}">أضف إلى السلة</button></div></div>`;
  dialog.hidden = false;
  document.body.classList.add('leafNoScroll');
  byId('leafProductClose')?.focus();
}

function closeLeafProduct() {
  const dialog = byId('leafProduct');
  if (!dialog) return;
  dialog.hidden = true;
  document.body.classList.remove('leafNoScroll');
}

function leafFilter(query, root = document) {
  const q = (query || '').trim().toLowerCase();
  let shown = 0;
  root.querySelectorAll('[data-product-card]').forEach(card => {
    const hay = (card.dataset.search || card.textContent || '').toLowerCase();
    const match = !q || hay.includes(q);
    card.hidden = !match;
    if (match) shown++;
  });
  root.querySelectorAll('[data-empty-search]').forEach(node => node.hidden = shown !== 0);
}

function initLeaf() {
  document.addEventListener('click', event => {
    const open = event.target.closest('[data-open-product]');
    if (open) { openLeafProduct(open.dataset.openProduct); return; }
    const add = event.target.closest('[data-add]');
    if (add) { leafAdd(add.dataset.add); return; }
    const dialogAdd = event.target.closest('[data-add-dialog]');
    if (dialogAdd) {
      leafAdd(dialogAdd.dataset.addDialog, 1, {package: byId('leafPackage')?.value, prep: byId('leafPrep')?.value});
      closeLeafProduct();
      return;
    }
    if (event.target.closest('[data-open-cart]')) { openLeafCart(); return; }
    if (event.target.closest('[data-close-cart]') || event.target.closest('[data-cart-close]')) { closeLeafCart(); return; }
    if (event.target.closest('[data-close-product]')) { closeLeafProduct(); return; }
    if (event.target.closest('[data-checkout]')) { leafToast('هذه نسخة تصميمية — الدفع غير مفعّل.'); return; }
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') { closeLeafCart(); closeLeafProduct(); }
  });
  document.querySelectorAll('input[data-search]').forEach(input => {
    input.addEventListener('input', () => leafFilter(input.value));
  });
  document.querySelectorAll('[data-filter]').forEach(button => {
    button.addEventListener('click', () => {
      const group = button.closest('[data-filter-group]');
      group?.querySelectorAll('[data-filter]').forEach(b => b.setAttribute('aria-pressed', String(b === button)));
      const category = button.dataset.filter;
      document.querySelectorAll('[data-product-card]').forEach(card => {
        card.hidden = category !== 'all' && card.dataset.category !== category;
      });
    });
  });
  leafCount();
}

document.addEventListener('DOMContentLoaded', initLeaf);
