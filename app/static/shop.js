'use strict';
const $ = id=>document.getElementById(id);
const money = formatCustomerMoney;
const app={catalog:null,category:'all',query:'',catalogOrder:'default',availableOnly:false,cart:{}};
try {const initialQuery=new URL(location.href).searchParams.get('q');if(initialQuery){app.query=initialQuery;if($('search'))$('search').value=initialQuery;}}catch{}
try {const c=JSON.parse(localStorage.getItem('leafreef_cart_v3')||'{}');if(c&&typeof c==='object'&&!Array.isArray(c))app.cart=c;}catch{}
function saveCart(){try{localStorage.setItem('leafreef_cart_v3',JSON.stringify(app.cart));}catch{}}
function syncCatalogQuery(){try{const url=new URL(location.href);const q=String(app.query||'').trim();if(q)url.searchParams.set('q',q);else url.searchParams.delete('q');history.replaceState(null,'',url.pathname+(url.search||'')+url.hash);}catch{}}
function deliveryCities(){return app.catalog.cities??app.catalog.zones??[];}
function selectedDeliveryCity(){return deliveryCities().find(city=>city.id===$('basketCity').value);}
function deliveryFee(){return selectedDeliveryCity()?.fee_halalas??null;}

function renderBasketDelivery(city, hasCities) {
  const select = $('basketCity');
  select.disabled = !hasCities;
  if (city || !hasCities) select.removeAttribute('aria-invalid');

  let text = 'اختر المدينة لعرض رسوم التوصيل.';
  if (!hasCities) text = 'التوصيل غير متاح حاليًا.';
  else if (city) text = 'رسوم التوصيل إلى ' + city.city + ': ' + money(city.fee_halalas);
  else if (select.getAttribute('aria-invalid') === 'true') text = 'اختر مدينة التوصيل للمتابعة.';

  const feedback = $('basketCityFeedback');
  if (feedback.textContent !== text) feedback.textContent = text;
}

function renderCatalogDelivery(){
  const details=$('catalogDelivery');
  const cities=deliveryCities();
  const minimum=app.catalog.minimum_halalas||0;
  details.hidden=!app.catalog.shop_active||!cities.length;
  // Compact summary before the cart: lowest city fee + minimum; full city fees stay in details.
  const minFee=Math.min(...cities.map(city=>Number(city.fee_halalas)||0));
  $('catalogDeliverySummary').textContent=cities.length?'رسوم التوصيل: من '+money(minFee)+(minimum>0?' · الحد الأدنى '+money(minimum):''):'';
  $('catalogDeliveryMinimum').textContent='';
  $('catalogDeliveryCities').innerHTML=details.hidden?'':cities.map(city=>
    `<div><dt>${esc(city.city)}</dt><dd>${money(city.fee_halalas)}</dd></div>`
  ).join('')+(minimum>0?`<div><dt>الحد الأدنى للطلب</dt><dd>${money(minimum)}</dd></div>`:'');
}
function selectedCat(){return app.catalog.categories.find(c=>c.id===app.category);}
function openSharedProduct(){
  if(typeof location==='undefined'||!location.href)return;
  try{
    let id=new URL(location.href).searchParams.get('product');
    const match=String(location.pathname||'').match(/^\/product\/([A-Za-z0-9_-]{3,40})\/?$/);
    if(match)id=match[1];
    if(id&&app.catalog.products.some(p=>p.id===id)){app.selection=null;showProduct(id);}
  }catch{}
}
async function copyStorefrontLink(parameter,id,confirmation){
  try{
    if(typeof navigator==='undefined'||!navigator.clipboard?.writeText)throw Error('Clipboard not supported');
    await navigator.clipboard.writeText(storefrontLink(parameter,id));
    toast(confirmation);
  }catch{toast('تعذر نسخ الرابط من المتصفح');}
}
function copyProductLink(id){
  if(toProduct(id))return copyStorefrontLink('product',id,'تم نسخ رابط المنتج');
}
function openSharedSubscription(){
  if(typeof location==='undefined'||!location.href)return false;
  const id=new URL(location.href).searchParams.get('plan');
  if(!id||!/^[a-zA-Z0-9_-]{1,40}$/.test(id))return false;
  const title=$('subscription-plan-'+id);
  if(!title){
    toast('هذه الباقة غير متاحة حاليًا');
    return false;
  }
  title.scrollIntoView({block:'start',behavior:'instant'});
  title.focus({preventScroll:true});
  return true;
}
function qtyUI(p,inCart=false){
  if(!inCart&&!p.product_id&&hasOptions(p)){
    if(!firstAvailablePackage(p))return '<button class="addBtn" disabled>نفدت الكمية</button>';
    return `<button class="addBtn" data-product="${esc(p.id)}">${opts(p).variants.some(v=>v.enabled)?'اختر العبوة':'اختر التجهيز'}</button>`;
  }
  const qty=storedQty(p.id),limit=quantityLimit(p.id,p.product_id?p:resolveChoice(p.id));
  const increase=`<button aria-label="زيادة ${esc(p.name)}" data-id="${esc(p.id)}" data-delta="1"${limit?' disabled':''}>+</button>`;
  if(qty)return `<div><div class="qtyRow"><button aria-label="تقليل ${esc(p.name)}" data-id="${esc(p.id)}" data-delta="-1">−</button><b>${qty}</b>${increase}</div>${limit?`<small class="micro">${limit}</small>`:''}</div>`;
  return limit?`<button class="addBtn" disabled>${limit}</button>`:
    `<button class="addBtn" data-id="${esc(p.id)}" data-delta="1" aria-label="أضف ${esc(p.name)} إلى السلة">أضف للسلة</button>`;
}
function catalogAction(product){
  if(!app.catalog.shop_active || !product.enabled) return '';
  const packs=availablePackages(product);
  if(!packs.some(pack=>pack.price_halalas>0)) return '';
  if(packs.length===1 && packs[0].id!=='default' && !hasOptions(product)){
    const choice=resolveChoice(choiceKey(product.id,packs[0].id,''));
    return qtyUI(choice);
  }
  return qtyUI(product);
}
function categoryUI(){
  const populatedCategoryIds = new Set();
  const categoryPhotos = new Map();
  for (const product of app.catalog.products) {
    populatedCategoryIds.add(product.cat);
    if (product.image && !categoryPhotos.has(product.cat)) categoryPhotos.set(product.cat, product.image);
  }
  const visibleCategories = app.catalog.categories.filter(category => populatedCategoryIds.has(category.id));
  if (app.category !== 'all' && !visibleCategories.some(category => category.id === app.category)) app.category = 'all';
  const cats = [{id:'all',name:'جميع المنتجات'}, ...visibleCategories];
  const categories=$('categories');
  const focused=document.activeElement?.closest?.('[data-category]');
  const focusedId=focused&&categories.contains(focused)?focused.dataset.category:null;
  const textOnly = app.catalog.storefront?.copy?.category_style === 'text';
  const categoryIcon = category => {
    if (textOnly) return '';
    if (category.id === 'all') return '<span class="categoryAllIcon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="4" y="4" width="6" height="6" rx="1.5"/><rect x="14" y="4" width="6" height="6" rx="1.5"/><rect x="4" y="14" width="6" height="6" rx="1.5"/><rect x="14" y="14" width="6" height="6" rx="1.5"/></svg></span>';
    const photo = categoryPhotos.get(category.id);
    if (photo) {
      const thumb = /^\/static\/assets\/[A-Za-z0-9_.-]+\.webp$/.test(photo) ? photo.replace(/\.webp$/, '-96.webp') : photo;
      return `<img class="categoryThumb" src="${esc(thumb)}" width="36" height="36" alt="" loading="lazy" decoding="async" fetchpriority="low">`;
    }
    return '<svg class="categoryFallbackIcon" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.7"><path d="M5 19C5 11 10 6 19 5c-1 9-6 14-14 14Z"/><path d="M5 19c3-5 7-8 11-10"/></svg>';
  };
  categories.innerHTML=cats.map(c=>`<button type="button" data-category="${esc(c.id)}" aria-label="${esc(c.name)}" aria-pressed="${app.category===c.id}" class="categoryChip ${app.category===c.id?'active':''}">${categoryIcon(c)}${esc(c.name)}</button>`).join('');
  if(focusedId){
    const target=Array.from(categories.querySelectorAll('[data-category]')).find(button=>button.dataset.category===focusedId)||categories.querySelector('[aria-pressed="true"]');
    target?.focus({preventScroll:true});
  }
}

function productUI(){
  if(typeof queueContactGuard==='function')queueContactGuard();
  const category=selectedCat(),query=normalizeSearch(app.query);
  const products=app.catalog.products;
  const candidates=category?products.filter(product=>product.cat===category.id):products;
  const searched=searchCatalogProducts(candidates,app.catalog.categories,query);
  const matches=refineCatalogProducts(searched,app.catalogOrder,app.availableOnly);
  $('catalogRefinements').hidden=!products.length;
  $('catalogSort').value=app.catalogOrder;
  $('catalogAvailableOnly').checked=app.availableOnly;
  $('resetCatalogRefinements').hidden=app.catalogOrder==='default'&&!app.availableOnly;
  $('categoryTitle').textContent=category?category.name:'جميع المنتجات';
  $('categoryNote').textContent=category?category.description:'منتجات مجهزة بأوزان مناسبة للاستخدام';
  $('resultCount').textContent=query?'نتائج البحث: '+matches.length:app.availableOnly?'النتائج: '+matches.length:'';
  $('resultCount').hidden=!query&&!app.availableOnly;
  $('clearCatalogSearch').hidden=!app.query;
  syncCatalogQuery();
  if(matches.length){
    $('productsGrid').innerHTML=matches.map(product=>renderProductCard(product,
      catalogAction(product)
    )).join('');
    return;
  }
  const clear='<button class="button secondary" id="resetFilters">عرض جميع المنتجات</button>';
  if(app.availableOnly&&searched.length){
    $('productsGrid').innerHTML='<div class="emptyState"><strong>لا توجد منتجات مطابقة ومتوفرة حاليًا</strong><p>ألغِ تصفية التوفر لعرض بقية المنتجات.</p></div>';
  }else if(category&&query){
    $('productsGrid').innerHTML='<div class="emptyState"><strong>لم نجد منتجات مطابقة في هذا القسم</strong>'+
      '<button class="button secondary" id="searchAllCategories">ابحث في كل الأقسام</button></div>';
  }else if(category){
    $('productsGrid').innerHTML='<div class="emptyState"><strong>لا توجد منتجات متاحة في هذا القسم حاليًا</strong>'+clear+'</div>';
  }else if(products.length){
    $('productsGrid').innerHTML='<div class="emptyState"><strong>لم نجد منتجات مطابقة</strong><p>جرّب اسمًا آخر أو استعرض جميع المنتجات.</p>'+clear+'</div>';
  }else{
    $('productsGrid').innerHTML='<div class="emptyState"><strong>لا توجد منتجات متاحة حاليًا</strong><p>ستظهر المنتجات هنا عند إتاحتها من المتجر.</p></div>';
  }
}
function calcUI(){
  const n=count(),base=subtotal();
  const city=selectedDeliveryCity();
  const fee=city?.fee_halalas??null;
  const hasCities=deliveryCities().length>0;
  renderBasketDelivery(city,hasCities);
  refreshCoupon();
  const quote=currentCoupon();
  const discount=quote?quote.discount_halalas+quote.shipping_discount_halalas:0;
  const total=quote?quote.total:base+(fee||0);
  const totalLabel=couponState.busy?'جارٍ التحديث…':fee===null?'—':money(total);
  const note=app.catalog.shipping_note?.trim()||'';
  const deliveryNote=$('basketDeliveryNote');
  const genericNotes=['رسوم التوصيل حسب الحي','رسوم التوصيل حسب المدينة'];
  deliveryNote.textContent=city&&!genericNotes.includes(note)?note:'';
  deliveryNote.hidden=!deliveryNote.textContent;
  const slotLabel=typeof deliverySlotSummaryText==='function'?deliverySlotSummaryText():'';$('deliverySummary').textContent=city?'التوصيل إلى '+city.city+' — '+money(fee)+(slotLabel?' · '+slotLabel:''):'اختر مدينة التوصيل من السلة';if($('deliverySlotSummary'))$('deliverySlotSummary').textContent=slotLabel||'يُختار قبل الدفع';
  $('basketSubtotal').textContent=$('subtotal').textContent=money(base);
  $('basketShipping').textContent=fee===null?'يُحدد باختيار المدينة':money(fee);
  $('shipping').textContent=fee===null?'اختر المدينة':money(fee);
  $('basketGrandTotal').textContent=$('grandTotal').textContent=totalLabel;
  const minimum=app.catalog.minimum_halalas||0;
  const remaining=minimum-base;
  $('basketMinimumTarget').textContent=minimum>0?'الحد الأدنى للطلب (قيمة المنتجات): '+money(minimum):'';
  $('basketMinimumTarget').hidden=minimum<=0;
  const minimumNote=$('minimumNote');
  minimumNote.classList.toggle('minimumGap',remaining>0);
  minimumNote.textContent=remaining>0?'متبقي '+money(remaining)+' للوصول إلى الحد الأدنى للطلب.':
    !n?'أضف منتجات إلى السلة.':fee===null?'':'الإجمالي يشمل رسوم التوصيل للمدينة المختارة.';
  $('continueCheckout').disabled=!n||!hasCities||remaining>0||!app.catalog.shop_active||cartBlocked()||couponState.busy;
  $('cartCount').textContent=n;
  if($('cartCount').setAttribute)$('cartCount').setAttribute('data-empty',n?'0':'1');
  if($('basketBar'))$('basketBar').hidden=!n;
  $('mobileSummary').textContent=n+' عبوة';
  $('mobileTotal').textContent=n?money(base):'';
  for(const prefix of ['basket','checkout']){
    const row=$(prefix+'DiscountRow');
    if(row){
      row.hidden=!quote;
      $(prefix+'DiscountLabel').textContent=quote?.coupon.kind==='free_shipping'?'خصم التوصيل':'خصم الكود';
      $(prefix+'Discount').textContent='− '+money(discount);
    }
  }
  if($('removeCoupon'))$('removeCoupon').hidden=!couponState.code;
  if($('checkoutCouponNote'))$('checkoutCouponNote').textContent=quote?'الكود '+couponState.code+' · يمكنك تعديله من السلة':'';
  if(!checkoutPending)$('submitOrder').textContent=fee===null||couponState.busy?'إرسال الطلب':'إرسال الطلب — '+totalLabel;
}
let cartEditingKey=null;
function cartPriceMarkup(line){
  const {p,qty,available,price_changed,previous_unit_halalas}=line;
  if(!p.price_halalas)return '<div class="cartPrice">السعر غير متاح</div>';
  const current=money(p.price_halalas*qty);
  if(!price_changed)return `<div class="cartPrice">${current}</div>`;
  const previous=Number.isSafeInteger(previous_unit_halalas)&&previous_unit_halalas>=0
    ? `<small>السابق: <del>${money(previous_unit_halalas*qty)}</del></small>`:'';
  return `<div class="cartPrice">${previous}<strong>الحالي: ${current}</strong></div>`+
    (available?'<small class="optionError">تغيّر السعر؛ اعتمده قبل المتابعة.</small>':'');
}
function cartAvailabilityMarkup(line){
  const {p,qty,available,packageDemand,stockExcess}=line;
  if(available)return '';
  if(!stockExcess)return '<small class="optionError">هذا الخيار غير متاح حاليًا. عدّل خياراته أو أزله من السلة.</small>';
  const note=`<small class="optionError">في السلة ${packageDemand} عبوة من هذا الحجم، والمتاح ${p.stock}.</small>`;
  return stockExcess<qty?note+`<button type="button" class="textButton" data-fit-stock="${esc(p.id)}">خفّض إلى ${qty-stockExcess}</button>`:note;
}
function fitCartStock(key){
  const line=cartItems().find(candidate=>candidate.p.id===key);
  if(!line?.stockExcess||line.stockExcess>=line.qty)return;
  updateQty(key,-line.stockExcess);
  const controls=$('cartLines').querySelectorAll('button[data-id]:not(:disabled)');
  const decrease=[...controls].find(button=>button.dataset.id===key&&button.dataset.delta==='-1');
  (decrease||$('closeCart')).focus();
}
async function refreshCartCatalog(isCurrent=()=>true){
  const response=await fetch('/api/catalog',{cache:'no-store'});
  if(!response.ok)throw Error('تعذر تحديث السلة. حاول مرة أخرى.');
  const catalog=await response.json();
  if(!isCurrent())return false;
  app.catalog=catalog;
  setupForm();categoryUI();productUI();renderCatalogDelivery();cartUI();
  return true;
}
function returnToCartForReview(message){
  setCheckoutStep(false);
  const notice=$('basketReviewNotice');
  notice.textContent=message;notice.hidden=false;notice.focus();
}
function cartUI(){
  const items=cartItems();
  $('basketReviewNotice').hidden=true;
  if (!items.length) setCheckoutStep(false);
  $('basketActions').hidden = !items.length;
  $('continueShopping').textContent = items.length ? 'مواصلة التسوق' : 'تسوّق المنتجات';
  $('cartLines').innerHTML = items.length ? items.map(line => {
    const {p, qty} = line;
    const product = toProduct(p.id);
    const itemLabel = esc([p.name, p.choice_label].filter(Boolean).join('، '));
    return `<article class="cartItem">
      <div class="cartItemThumb">${p.image ? `<img src="${esc(p.image)}" alt="${esc(p.name)}" loading="lazy">` : `<span aria-hidden="true">${esc(p.emoji || '🌿')}</span>`}</div>
      <div class="cartItemDetails">
        <h3>${esc(p.name)}</h3>
        <p class="cartItemMeta">${weightLabel(p.weight, p.unit)} × ${qty}</p>
        ${p.choice_label ? `<p class="cartItemMeta">${esc(p.choice_label)}</p>` : ''}
        ${cartPriceMarkup(line)}
        ${cartAvailabilityMarkup(line)}
      </div>
      <div class="cartItemControls">
        ${qtyUI(p, true)}
        <div class="cartItemActions">
          ${product && hasOptions(product) ? `<button type="button" class="textButton" data-edit-choice="${esc(p.id)}" aria-label="تعديل خيارات ${itemLabel}">تعديل الخيارات</button>` : ''}
          ${p.is_box && p.box_plan?.selection ? `<button type="button" class="textButton" data-edit-box-choices="${esc(p.id)}" aria-label="تعديل مكونات ${itemLabel}">تعديل المكونات</button>` : ''}
          <button type="button" class="removeLine" data-remove="${esc(p.id)}" aria-label="إزالة ${itemLabel} من السلة">إزالة</button>
        </div>
      </div>
    </article>`;
  }).join('') : '<div class="emptyState"><strong>سلتك فارغة</strong><p>اختر منتجاتك لبدء الطلب.</p></div>';
  if(items.some(line=>line.available&&line.price_changed)){
    $('cartLines').innerHTML+='<button id="acceptCartPrices" class="button secondary full">اعتماد الأسعار الحالية</button>';
  }
  calcUI();
}
function removeCartLine(button) {
  const lines = $('cartLines');
  const index = Array.from(lines.querySelectorAll('[data-remove]')).indexOf(button);
  if (index < 0) return;
  delete app.cart[button.dataset.remove];
  saveCart();
  cartUI();
  productUI();
  const remaining = lines.querySelectorAll('[data-remove]');
  const next = remaining[Math.min(index, remaining.length - 1)] || $('continueShopping');
  next.focus();
}
function acceptCartPrices(){
  for(const line of cartItems()){
    if(line.available&&line.price_changed)app.cart[line.p.id]={qty:line.qty,unit_halalas:line.p.price_halalas};
  }
  saveCart();cartUI();
  const next=$('continueCheckout');
  (next.disabled?$('closeCart'):next).focus();
}
function updateQty(id,delta){
  const p=resolveChoice(id);if(delta>0&&(!app.catalog.shop_active||!p||!p.price_halalas))return;
  const q=storedQty(id)||0,v=Math.min(30,Math.max(0,q+delta));
  if(delta>0){
    const limit=quantityLimit(id,p,v-q||1);
    if(limit)return toast(limit);
  }
  if(v)app.cart[id]={qty:v,unit_halalas:typeof app.cart[id]==='object'?app.cart[id].unit_halalas:p?.price_halalas??0};else delete app.cart[id];
  const focused=document.activeElement,scope=$('customerProduct').open?$('customerProduct'):$('cartOverlay').hidden?$('productsGrid'):$('cartLines');
  saveCart();productUI();cartUI();if($('customerProduct').open)showProduct(decodeKey(id).pid);
  if(focused?.dataset?.delta){const candidates=[...scope.querySelectorAll('button[data-id]:not(:disabled)')];(candidates.find(b=>b.dataset.id===id&&b.dataset.delta===String(delta))||candidates.find(b=>b.dataset.id===id))?.focus();}
  if(delta>0&&v>q)toast('أُضيف '+p.name+' إلى السلة');
}
function cartChoiceError(message){const el=$('cartChoiceError');if(el){el.textContent=message;el.hidden=false;}else toast(message);}
function editCartChoice(id){
  if(!storedQty(id)||!toProduct(id))return;
  const choice=decodeKey(id);closeCart();cartEditingKey=id;
  app.selection={pid:choice.pid,vid:choice.vid,mid:choice.mid};
  if(!resolveChoice(id))app.selection={pid:choice.pid,vid:'default',mid:''};
  showProduct(choice.pid);
}
function saveCartChoice(){
  if(!cartEditingKey||!app.selection||!app.catalog.shop_active)return;
  const old=cartEditingKey,sel=app.selection,key=choiceKey(sel.pid,sel.vid,sel.mid),selected=resolveChoice(key);
  const quantity=storedQty(old),merged=quantity+(key===old?0:storedQty(key));
  if(!quantity||!selected||selected.price_halalas<=0)return cartChoiceError('الخيار غير متاح');
  if(merged>30)return cartChoiceError('الحد الأقصى 30 عبوة للصنف نفسه');
  const other=selected.stock==null?0:cartPackageQuantity(key,[old,key]);
  if(selected.stock!=null&&merged+other>selected.stock)return cartChoiceError('الكمية المتاحة لا تكفي؛ لم تتغير السلة');
  delete app.cart[old];app.cart[key]={qty:merged,unit_halalas:selected.price_halalas};
  saveCart();productUI();cartUI();$('customerProduct').close();
}
let boxChoiceEditingKey=null;
function openBoxChoiceEditor(key){
  const plan=boxPlan(key);if(!plan?.selection||!storedQty(key))return;
  boxChoiceEditingKey=key;
  const current=new Set(parseBoxKey(key).choices.map(c=>[c.product_id,c.variant_id,c.modifier_id].join('~')));
  $('boxChoiceTitle').textContent='مكونات '+plan.name;
  $('boxChoiceError').hidden=true;
  $('boxChoiceList').innerHTML=plan.selection.choices.map(choice=>{
    const value=[choice.product_id,choice.variant_id||'default',choice.modifier_id||''].join('~');
    return `<label class="choiceCard"><input type="checkbox" name="boxChoice" value="${esc(value)}" ${current.has(value)?'checked':''}><span class="choiceDetails"><strong>${esc(choice.name)}</strong><small>${esc([choice.variant_name,choice.weight+' '+choice.unit].filter(Boolean).join(' · '))}</small></span></label>`;
  }).join('');
  updateBoxChoiceStatus();
  const dialog=$('boxChoiceDialog');
  if(!dialog.open)dialog.showModal();
  dialog.querySelector('input[name=boxChoice]')?.focus();
}
function selectedBoxChoices(){
  return [...document.querySelectorAll('input[name=boxChoice]:checked')].map(input=>{
    const [product_id,variant_id='default',modifier_id='']=input.value.split('~');
    return {product_id,variant_id,modifier_id};
  });
}
function updateBoxChoiceStatus(){
  const plan=boxChoiceEditingKey?boxPlan(boxChoiceEditingKey):null;
  if(!plan?.selection)return;
  const pick=plan.selection.pick_count,count=selectedBoxChoices().length;
  $('boxChoiceStatus').textContent=count===pick?'اكتمل الاختيار · '+count+' من '+pick:'مطلوب '+pick+' · اخترت '+count;
  document.querySelectorAll('input[name=boxChoice]').forEach(input=>{
    input.disabled=count>=pick&&!input.checked;
  });
  $('saveBoxChoices').disabled=count!==pick;
}
function saveBoxChoices(){
  const old=boxChoiceEditingKey,plan=old?boxPlan(old):null;
  if(!plan?.selection||!storedQty(old))return;
  const choices=selectedBoxChoices();
  if(!boxChoicesValid(plan,choices)){
    $('boxChoiceError').textContent='اختر العدد المطلوب من المكونات المتاحة.';
    $('boxChoiceError').hidden=false;return;
  }
  const key=boxChoiceKey(plan.id,choices);
  const quantity=storedQty(old),merged=quantity+(key===old?0:storedQty(key));
  if(merged>5){
    $('boxChoiceError').textContent='الحد الأقصى ٥ بوكسات من النوع نفسه بالمكونات نفسها.';
    $('boxChoiceError').hidden=false;return;
  }
  delete app.cart[old];
  app.cart[key]={qty:merged,unit_halalas:plan.price_halalas};
  boxChoiceEditingKey=null;
  saveCart();cartUI();productUI();
  $('boxChoiceDialog').close();
  toast('حُدّثت مكونات البوكس.');
}
let cartReturnFocus=null;
let productReturnFocus=null;
let cartBackground=[];
function setCheckoutStep(delivery){
  $('cartLines').classList.toggle('hidden',delivery);
  $('basketActions').classList.toggle('hidden',delivery);
  $('continueShopping').hidden=delivery;
  $('checkoutDetails').classList.toggle('hidden',!delivery);
  $('cartTitle').textContent=delivery?'التوصيل والدفع':'سلة المشتريات';
  $('stepBasket').toggleAttribute('aria-current',!delivery);
  $('stepDelivery').toggleAttribute('aria-current',delivery);
  if(delivery)$('stepDelivery').setAttribute('aria-current','step');
  else $('stepBasket').setAttribute('aria-current','step');
}
function showCart(){if(!app.catalog)return;cartReturnFocus=document.activeElement;cartBackground=[...document.body.children].filter(el=>el.id!=='cartOverlay'&&el.id!=='toast'&&!el.inert);cartBackground.forEach(el=>el.inert=true);setCheckoutStep(false);cartUI();$('cartOverlay').hidden=false;$('cartOverlay').classList.add('open');document.body?.classList?.add('cart-open');document.body.style.overflow='hidden';$('closeCart').focus();}
function closeCart(){$('cartOverlay').classList.remove('open');$('cartOverlay').hidden=true;document.body?.classList?.remove('cart-open');document.body.style.overflow='';cartBackground.forEach(el=>el.inert=false);cartBackground=[];cartReturnFocus?.focus();}
function showProduct(id){const p=toProduct(id);if(!p)return;
  const openingNewProduct=app.selection?.pid!==p.id;
  // One predicate with the cart/catalog: no synthetic legacy default unless the
  // catalog marked the base price as approved and positive.
  const legacyDefault=legacyDefaultAvailable(p);
  if(openingNewProduct)app.selection={pid:p.id,vid:legacyDefault?'default':'',mid:''};
  const sel=app.selection,packages=availablePackages(p);
  // Choose an available package only on first opening; never override a deliberate selection
  // or an existing cart choice when stock changes while a product dialog is already open.
  if(openingNewProduct&&!cartEditingKey&&!packages.some(v=>v.id===sel.vid&&v.stock!==0)){
    const next=firstAvailablePackage(p);
    if(next){sel.vid=next.id;sel.mid='';}
  }
  const modifiers=packagePreparations(p,sel.vid);
  if(!modifiers.some(m=>m.id===sel.mid))sel.mid=modifiers[0]?.id||'';
  const key=choiceKey(p.id,sel.vid,sel.mid),selected=resolveChoice(key),ok=app.catalog.shop_active&&selected&&selected.price_halalas>0;
  const packageChoices = packages.length > 1 ? `
    <fieldset class="productChoiceGroup">
      <legend>اختر العبوة</legend>
      <div class="productChoices">${packages.map(pack => {
        const soldOut = pack.stock === 0;
        const packageName = packageDisplayName(pack);
        return `<label class="choiceCard${soldOut ? ' choiceUnavailable' : ''}">
          <input type="radio" name="variantChoice" value="${esc(pack.id)}" ${sel.vid === pack.id ? 'checked' : ''} ${soldOut ? 'disabled' : ''}>
          <span class="choiceDetails">
            <strong>${weightLabel(pack.weight, p.unit)}</strong>
            ${packageName ? `<small>${esc(packageName)}</small>` : ''}
            <bdi class="choicePrice">${packagePriceText(p, pack)}</bdi>
            ${soldOut ? '<small class="choiceStock">نفدت الكمية</small>' : ''}
          </span>
        </label>`;
      }).join('')}</div>
    </fieldset>` : '';
  const preparationChoices = modifiers.length ? `
    <fieldset class="productChoiceGroup">
      <legend>طريقة التقطيع والتجهيز</legend>
      <div class="productChoices">${modifiers.map(prep => `
        <label class="choiceCard">
          <input type="radio" name="modifierChoice" value="${esc(prep.id)}" ${sel.mid === prep.id ? 'checked' : ''}>
          <span class="choiceDetails">
            <strong>${esc(prep.name)}</strong>
            ${prep.extra_halalas ? `<bdi class="choicePrice">+ ${money(prep.extra_halalas)}</bdi>` : ''}
          </span>
        </label>`).join('')}</div>
    </fieldset>` : '';
  const singlePackage=packages.length===1?packages[0]:null;
  const singlePackageLabel=singlePackage?[packageDisplayName(singlePackage),weightLabel(singlePackage.weight,p.unit)].filter(Boolean).join(' · '):'';
  const priceLabel=selected?.modifier_ids.length?'سعر العبوة بعد التجهيز':'سعر العبوة';
  const availability=selected?.stock===0?'هذه العبوة غير متاحة حاليًا':!selected||selected.price_halalas<=0?'لا توجد عبوة بسعر متاح لهذا الاختيار':'';
  $('customerProductContent').innerHTML=`${p.image?`<img src="${esc(p.image)}" alt="${esc(p.name)}">`:`<div class="detailEmoji">${esc(p.emoji)}</div>`}<h2 id="customerProductTitle">${esc(p.name)}</h2><button type="button" class="textButton shareProduct" data-copy-product="${esc(p.id)}" aria-label="نسخ رابط المنتج — ${esc(p.name)}"><span class="shareIcon" aria-hidden="true">↗</span><span class="shareText">نسخ رابط المنتج</span></button>${singlePackage?`<p class="weightLabel">${esc(singlePackageLabel)} / عبوة</p>`:''}${p.description?`<p>${esc(p.description)}</p>`:''}${packageChoices}${preparationChoices}${availability?`<p class="productAvailability" role="status">${availability}</p>`:''}<div class="pBottom"><div class="priceBlock">${priceLabel?`<small>${priceLabel}</small>`: ''}<strong class="price">${selected?.price_halalas>0?money(selected.price_halalas):'السعر غير محدد'}</strong>${(()=>{const q=selected?(cartEditingKey?storedQty(cartEditingKey):storedQty(selected.id)):0;return q>0&&cartEditingKey?`<span class="lineTotal">إجمالي العبوات المعدّلة (${q}): ${money(selected.price_halalas*q)}</span>`:q>1?`<span class="lineTotal">الإجمالي ${money(selected.price_halalas*q)}</span>`:'';})()}</div>${cartEditingKey?'<p id="cartChoiceError" class="optionError" role="alert" hidden></p>':''}${ok?(cartEditingKey?'<button type="button" class="button primary" id="saveCartChoice">حفظ الاختيارات</button>':qtyUI(selected)):''}</div>`;
  if(!$('customerProduct').open){productReturnFocus={pid:p.id,kind:productButtonKind(document.activeElement),trigger:document.activeElement};$('customerProduct').showModal();}
}
// Remember which product control opened the dialog.
function productButtonKind(el){
  return ['productName', 'pImage', 'featuredProductAction']
    .find(kind => el?.classList?.contains(kind)) ?? null;
}
// The product grid is re-rendered by productUI() when the quantity changes, so
// the opener that was focused may have been replaced in the DOM. Keep the
// original opener when it stays connected and visible; otherwise re-select its
// re-drawn counterpart by the (product id, button kind) pair, with a visible
// fallback so keyboard users are never stranded.
function restoreProductFocus(){
  if(!productReturnFocus)return;
  const memo=productReturnFocus;productReturnFocus=null;
  const visible=el=>typeof el.focus==='function'&&el.isConnected&&el.getClientRects().length;
  if(memo.trigger&&memo.kind&&visible(memo.trigger)){memo.trigger.focus();return;}
  const pid=memo.pid,kind=memo.kind;
  if(pid&&kind){
    const candidates=document.querySelectorAll('.'+kind+'[data-product]');
    const match=[...candidates].find(el=>el.dataset.product===pid&&visible(el));
    if(match){match.focus();return;}
    // A product id that is not a choice key (plain data-id) can still be the
    // re-drawn quantity control for the same product.
    const qty=[...document.querySelectorAll('button[data-id]')].find(el=>{
      const key=el.dataset.id;if(!key)return false;
      try{return typeof decodeKey==='function'&&decodeKey(key).pid===pid;}catch{return key===pid;}
    });
    if(qty&&visible(qty)){qty.focus();return;}
  }
  const fallback=$('search')||$('productsGrid').querySelector('button:not([disabled])')||$('catalogStart')||$('categories');
  if(fallback&&visible(fallback))fallback.focus();
}
$('boxChoiceList')?.addEventListener('change',updateBoxChoiceStatus);
$('saveBoxChoices')?.addEventListener('click',saveBoxChoices);
$('cancelBoxChoices')?.addEventListener('click',()=>$('boxChoiceDialog').close());
$('closeBoxChoices')?.addEventListener('click',()=>$('boxChoiceDialog').close());
$('customerProductContent').addEventListener('change', event => {
  const {name, value} = event.target;
  if (!app.selection || !['variantChoice', 'modifierChoice'].includes(name)) return;
  app.selection[name === 'variantChoice' ? 'vid' : 'mid'] = value;
  showProduct(app.selection.pid);

  const content = $('customerProductContent');
  const checkedOption = content.querySelector(`input[name="${name}"]:checked`);
  checkedOption?.focus();
  const summary = content.querySelector('.priceBlock');
  const label = summary.querySelector('small').textContent;
  const price = summary.querySelector('.price').textContent;
  $('productChoiceStatus').textContent = label + '، ' + price;
});
function syncDeliveryRequirements(){const electronic=document.querySelector('input[name=paymentMethod]:checked')?.value==='moyasar';$('address').required=electronic;$('address').minLength=electronic?5:0;$('addressLabel').textContent=electronic?'عنوان التوصيل (مطلوب للدفع الإلكتروني)':'العنوان ووصف الموقع (اختياري)';if(electronic)$('optionalDelivery').open=true;}
$('paymentOptions').addEventListener('change',syncDeliveryRequirements);
function setupForm(){const zones=deliveryCities(),previous=$('basketCity').value;const previousMethod=document.querySelector('input[name=paymentMethod]:checked')?.value;const choices='<option value="">اختر المدينة</option>'+zones.map(z=>`<option value="${esc(z.id)}">${esc(z.city)} (${money(z.fee_halalas)})</option>`).join('');$('basketCity').innerHTML=choices;const selected=zones.some(z=>z.id===previous)?previous:'';$('basketCity').value=selected;const options=[];if(app.catalog.whatsapp_active)options.push(['whatsapp','إرسال الطلب والدفع بعد التواصل','يؤكد المتجر الطلب وطريقة السداد معك؛ لا يلزم دفع إلكتروني الآن']);if(app.catalog.bank_active){const accounts=app.catalog.transfer_accounts||[];if(accounts.length)accounts.forEach(a=>options.push(['bank:'+a.id,'تحويل إلى '+a.name,'المستفيد: '+a.owner+' — ينتظر تأكيد وصول التحويل']));else options.push(['bank','تحويل بنكي','ينتظر تأكيد وصول التحويل']);}if(app.catalog.moyasar_active)options.push(['moyasar',app.catalog.moyasar_test_mode?'💳 دفع تجريبي (ميسر Sandbox)':'💳 دفع إلكتروني','رابط دفع ميسر المستضاف، حسب الوسائل المفعلة']);const chosenMethod=options.some(option=>option[0]===previousMethod)?previousMethod:options[0]?.[0];$('paymentOptions').innerHTML=options.length?options.map(o=>`<label class="paymentOpt"><input type="radio" name="paymentMethod" value="${esc(o[0])}" ${o[0]===chosenMethod?'checked':''}><span>${esc(o[1])}<small class="paymentOptNote">${esc(o[2])}</small></span></label>`).join(''):'<div class="notice">طرق الطلب لم تُفعّل بعد.</div>';$('paymentOptionsHeading').hidden=options.length===1;if(options.length===1){const o=options[0];$('paymentOptions').innerHTML=`<input type="radio" name="paymentMethod" value="${esc(o[0])}" checked hidden><p class="micro">${esc(o[1])}</p>`;}$('notice').classList.toggle('hidden',app.catalog.shop_active);if(!app.catalog.shop_active)$('notice').textContent='نسخة عرض: الأسعار والمنتجات بانتظار اعتماد صاحب المتجر. لا تستقبل طلبات حقيقية.';$('submitOrder').disabled=!app.catalog.shop_active||!options.length;syncDeliveryRequirements();}
let toastTimer;
function toast(s){clearTimeout(toastTimer);$('toast').textContent=s;$('toast').classList.remove('hidden');toastTimer=setTimeout(()=>$('toast').classList.add('hidden'),2500);}
function readErrors(s){$('checkoutError').textContent=s;$('checkoutError').classList.remove('hidden');}
function renderAnnouncement(value){
  const announcement=$('storeAnnouncement');
  if(!announcement)return;
  const text=(value||'').trim();
  const code=text.match(/(?:^|\s)(?:كود(?:\s+(?:الخصم|خصم))?|رمز(?:\s+الخصم)?)(?:\s*[:：]\s*|\s+)([A-Z0-9_-]{3,32})(?![A-Z0-9_-])/i);
  let markup=esc(text);
  if(code){
    const codeStart=code.index+code[0].length-code[1].length;
    markup=esc(text.slice(0,codeStart))+
      `<bdi class="announcementCode" dir="ltr">${esc(code[1])}</bdi>`+
      esc(text.slice(codeStart+code[1].length));
  }
  $('announcementText').innerHTML=markup;
  $('announcementCopy').innerHTML=markup;
  $('announcementTrack').style.setProperty('--announcement-duration',`${Math.round(16+text.length/5)}s`);
  announcement.hidden=!text;
}

let catalogRequestPending = false;

function setCatalogLoadState(state) {
  const loading = state === 'loading';
  const ready = state === 'ready';
  $('productsGrid').setAttribute('aria-busy', String(loading));
  const load = $('catalogLoad');
  if (load) {
    if (load.dataset) load.dataset.state = state;
    load.hidden = ready;
  }
  $('catalogLoadStatus').textContent = ready ? '' :
    loading ? 'جارٍ تحميل المنتجات…' : 'تعذّر تحميل المنتجات.';
  $('retryCatalog').hidden = state !== 'error';
  $('search').disabled = !ready;
}


function clearRepeatOrderQuery(){
  try{
    const page=new URL(location.href);
    page.searchParams.delete('repeat');page.searchParams.delete('token');
    history.replaceState(null,'',page.pathname+(page.search||'')+page.hash);
  }catch{}
}
async function openRepeatOrder(){
  let page;
  try{page=new URL(location.href);}catch{return;}
  const ref=page.searchParams.get('repeat'),token=page.searchParams.get('token');
  if(!ref||!token||!/^[A-Za-z0-9_-]{4,40}$/.test(ref))return;
  const dialog=$('repeatOrderDialog');
  let order;
  try{
    const response=await fetch('/api/orders/'+encodeURIComponent(ref)+'?token='+encodeURIComponent(token),{cache:'no-store'});
    if(!response.ok)throw Error();
    order=await response.json();
  }catch{
    toast('تعذر فتح الطلب السابق. اطلب من جديد من المتجر.');
    clearRepeatOrderQuery();return;
  }
  if(order.fulfilment==='canceled'||!Array.isArray(order.items)||!order.items.length){
    toast('هذا الطلب ملغى أو لا يحتوي منتجات يمكن إعادتها.');
    clearRepeatOrderQuery();return;
  }
  const {lines,issues}=repeatOrderAllocation(order.items,resolveChoice);
  $('repeatOrderIntro').textContent=lines.length
    ? 'راجعنا أسعار اليوم وتوفر العبوات. '+(count()?'ستستبدل هذه الإضافة سلتك الحالية.':'سنضيف المنتجات المتاحة إلى سلتك.')
    : 'لا توجد منتجات من هذا الطلب متاحة حاليًا.';
  $('repeatOrderItems').innerHTML=lines.map(line=>`<li><strong>${esc(line.name)}</strong>${line.choice?`<small>${esc(line.choice)}</small>`:''}<span>${line.qty} × ${money(line.price)}</span></li>`).join('')
    + issues.map(issue=>`<li class="repeatOrderIssue">${esc(issue)}</li>`).join('');
  $('repeatOrderNote').textContent=lines.length
    ? 'الأسعار والتوفر مُعاد التحقق منهما الآن. لن يُخصم أي مبلغ تلقائيًا؛ أكمل الطلب من السلة.'
    : 'لم نعدّل سلتك. يمكنك اختيار منتجات بديلة من المتجر.';
  $('confirmRepeatOrder').disabled=!lines.length;
  $('confirmRepeatOrder').onclick=()=>{
    if(!lines.length)return;
    app.cart={};
    for(const line of lines)app.cart[line.key]={qty:line.qty,unit_halalas:line.price};
    saveCart();cartUI();dialog.close();clearRepeatOrderQuery();toast('أضفنا المنتجات المتاحة إلى سلتك.');
    showCart();
  };
  $('cancelRepeatOrder').onclick=()=>{dialog.close();clearRepeatOrderQuery();};
  $('closeRepeatOrder').onclick=()=>{dialog.close();clearRepeatOrderQuery();};
  dialog.showModal();
  (lines.length?$('confirmRepeatOrder'):$('cancelRepeatOrder')).focus();
}

async function init(retrying = false) {
  if (catalogRequestPending) return;
  catalogRequestPending = true;
  const status = $('catalogLoadStatus');
  const shouldRestoreFocus = () => retrying && document.activeElement === status;
  $('catalogDelivery').hidden = true;
  $('catalogRefinements').hidden = true;
  setCatalogLoadState('loading');
  if (retrying) status.focus();

  try {
    const response = await fetch('/api/catalog', {cache: 'no-store'});
    if (!response.ok) throw Error('Catalog unavailable');
    const catalog = await response.json();
    if (!Array.isArray(catalog?.products) || !Array.isArray(catalog.categories)) {
      throw Error('Invalid catalog');
    }
    app.catalog = catalog;
    if (typeof renderLanding === 'function') renderLanding(catalog);
    const currentPage = typeof location !== 'undefined' && location.href ? new URL(location.href) : null;
    const pathName = typeof location !== 'undefined' && location.pathname ? String(location.pathname) : '';
    const pathCategory = pathName.match(/^\/category\/([A-Za-z0-9_-]{1,40})\/?$/);
    const bannerCategory = currentPage?.searchParams.get('category') || (pathCategory ? pathCategory[1] : null);
    if (bannerCategory) app.category = bannerCategory;
    if (typeof renderBanners === 'function') {
      const populated = new Set(catalog.products.map(product => product.cat));
      renderBanners(catalog.banners, $('storeBanners'), populated);
    }
    const copy = catalog.storefront || {};
    const managedCopy = copy.copy || {};
    const eyebrow = String(managedCopy.eyebrow || '').trim();
    $('storeEyebrow').textContent = eyebrow;
    $('storeEyebrow').hidden = !eyebrow;
    let headlineText = (copy.headline ? (managedCopy.headline || copy.headline) : (copy.copy ? (managedCopy.headline || '') : '')) || 'خضار مقطّعة، جاهزة للطبخ.';
    if (headlineText === 'خضار مقطّعة، بطزاجة يومية.') headlineText = 'خضار مقطّعة، جاهزة للطبخ.';
    if (headlineText === 'العشاء يبدأ من هنا.') $('storeHeadline').innerHTML = '<span>العشاء يبدأ </span><em>من هنا.</em>';
    else $('storeHeadline').textContent = headlineText;
    $('storeSubtitle').textContent = managedCopy.subtitle || copy.subtitle || 'نجهّز خضارك حسب اختيارك لتكون جاهزة لمطبخك.';
    const proof = Array.isArray(copy.proof) ? copy.proof.filter(label => typeof label === 'string' && label.trim()).slice(0, 2) : [];
    $('storefrontProof').hidden = !proof.length;
    $('storefrontProofFirst').textContent = proof[0] || '';
    $('storefrontProofSecond').textContent = proof[1] || '';
    $('storefrontProofSecond').hidden = !proof[1];
    $('storeTagline').textContent = managedCopy.tagline || copy.tagline || 'تجهيز حسب اختيارك';
    $('storeFootnote').textContent = managedCopy.footnote || copy.footnote || 'الصور توضيحية · تعليمات الحفظ على العبوة';
    $('storePromoTitle').textContent = copy.promo_title || '';
    $('storePromoText').textContent = copy.promo_text || '';
    $('storePromoText').hidden = !copy.promo_text;
    $('storePromo').hidden = !(copy.promo_enabled && copy.promo_title?.trim());
    renderAnnouncement(catalog.announcement);
    categoryUI();
    productUI();
    setupForm();
    cartUI();
    renderCatalogDelivery();
    let openCartFromQuery = false;
    try { openCartFromQuery = new URL(location.href).searchParams.get('cart') === '1'; } catch {}
    if (openCartFromQuery) {
      try { history.replaceState(null, '', location.pathname + location.hash); } catch {}
      showCart();
    }

    const restoreFocus = shouldRestoreFocus();
    setCatalogLoadState('ready');
    if (typeof queueContactGuard === 'function') {
      queueContactGuard();
      if (typeof setTimeout === 'function') { setTimeout(queueContactGuard, 150); setTimeout(queueContactGuard, 600); }
    }
    if (!openSharedSubscription()) {
      const fromBanner = bannerCategory && currentPage.hash === '#catalogStart';
      if (fromBanner) {
        const catalogStart = $('catalogStart');
        catalogStart.focus({preventScroll: true});
        catalogStart.scrollIntoView({block: 'start', behavior: 'instant'});
      }
      openSharedProduct();
      void openRepeatOrder();
      if (restoreFocus && !fromBanner && !$('customerProduct').open) $('search').focus();
    }
  } catch {
    const restoreFocus = shouldRestoreFocus();
    app.catalog = null;
    $('catalogDelivery').hidden = true;
    $('catalogRefinements').hidden = true;
    $('productsGrid').innerHTML = '';
    setCatalogLoadState('error');
    if (restoreFocus) $('retryCatalog').focus();
  } finally {
    catalogRequestPending = false;
  }
}
$('categories').addEventListener('click',e=>{const b=e.target.closest('[data-category]');if(!b||!app.catalog)return;app.category=b.dataset.category;document.querySelectorAll('#categories button').forEach(el=>{const active=el.dataset.category===app.category;el.classList.toggle('active',active);el.setAttribute('aria-pressed',String(active));});productUI();b.scrollIntoView({block:'nearest',inline:'nearest',behavior:'auto'});$('categoryTitle').scrollIntoView({block:'start',behavior:'auto'});});
document.addEventListener('click', event => {
  const link = event.target.closest('#backToProducts, #featuredCatalogLink');
  if (!link || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  if (link.id === 'featuredCatalogLink' && app.catalog) {
    app.category = 'all';
    app.query = '';
    app.availableOnly = false;
    $('search').value = '';
    categoryUI();
    productUI();
  }
  const catalogStart = $('catalogStart');
  catalogStart.focus({preventScroll: true});
  catalogStart.scrollIntoView({block: 'start', behavior: 'instant'});
});
document.addEventListener('click',e=>{const fit=e.target.closest('[data-fit-stock]');if(fit){fitCartStock(fit.dataset.fitStock);return;}const share=e.target.closest('[data-copy-product]');if(share){copyProductLink(share.dataset.copyProduct);return;}if(e.target.id==='saveCartChoice'){saveCartChoice();return;}const editBox=e.target.closest('[data-edit-box-choices]');if(editBox){openBoxChoiceEditor(editBox.dataset.editBoxChoices);return;}const edit=e.target.closest('[data-edit-choice]');if(edit){editCartChoice(edit.dataset.editChoice);return;}if(e.target.id==='resetFilters'||e.target.id==='searchAllCategories'){app.category='all';if(e.target.id==='resetFilters'){app.query='';$('search').value='';app.catalogOrder='default';app.availableOnly=false;}categoryUI();productUI();$('search').focus();return;}const detail=e.target.closest('[data-product]');if(detail){app.selection=null;showProduct(detail.dataset.product);}const remove=e.target.closest('[data-remove]');if(remove){removeCartLine(remove);return;}if(e.target.id==='acceptCartPrices'){acceptCartPrices();return;}const btn=e.target.closest('button[data-delta]');if(btn)updateQty(btn.dataset.id,Number(btn.dataset.delta));});
$('clearCatalogSearch').addEventListener('click',()=>{
  app.query='';
  $('search').value='';
  productUI();
  $('search').focus();
});
$('catalogSort').addEventListener('change',e=>{
  if(!app.catalog)return;
  app.catalogOrder=['price-asc','price-desc'].includes(e.target.value)?e.target.value:'default';
  productUI();
});
$('catalogAvailableOnly').addEventListener('change',e=>{
  if(!app.catalog)return;
  app.availableOnly=e.target.checked;productUI();
});
$('resetCatalogRefinements').addEventListener('click',()=>{
  if(!app.catalog)return;
  app.catalogOrder='default';app.availableOnly=false;productUI();$('catalogSort').focus();
});
for(const id of ['customer','phone']){$(id).addEventListener('input',()=>{const e=$(id+'Error');if(e)e.hidden=true;$(id).removeAttribute('aria-invalid');});$(id).addEventListener('blur',()=>{if($(id).value.trim())validateCheckoutField(id);});}
$('search').addEventListener('input',e=>{if(!app.catalog)return;app.query=e.target.value;productUI();});$('basketCity').addEventListener('change',()=>{if(typeof loadDeliveryOptions==='function')loadDeliveryOptions();calcUI();});
$('openCart').onclick=showCart;$('mobileOpenCart').onclick=showCart;$('closeCart').onclick=closeCart;$('closeShade').onclick=closeCart;$('submitOrder').onclick=checkout;
$('retryCatalog').onclick = () => init(true);
let contactGuardQueued=false;
function guardFloatingContact(){
  contactGuardQueued=false;
  const contact=$('storeContact');
  if(!contact||contact.hidden||!document.body.classList.contains('storePage'))return;
  const r=contact.getBoundingClientRect();
  if(!r.width||!r.height){contact.classList.remove('contact-collision');return;}
  const targets='a[href],button,input,select,.product,.subscriptionPlan,#boxesCard';
  const points=[[r.left+r.width/2,r.top+r.height/2],[r.left+4,r.top+4],[r.right-4,r.top+4],[r.left+4,r.bottom-4],[r.right-4,r.bottom-4]];
  const hit=typeof document.elementsFromPoint==='function'&&points.some(([x,y])=>document.elementsFromPoint(x,y).some(el=>{
    if(el===contact||contact.contains(el)||el.closest('#storeContact'))return false;
    const target=el.closest(targets);
    return !!target&&!target.disabled&&target!==contact&&!contact.contains(target);
  }));
  contact.classList.toggle('contact-collision',hit);
}
function queueContactGuard(){if(contactGuardQueued||typeof requestAnimationFrame!=='function')return;contactGuardQueued=true;requestAnimationFrame(guardFloatingContact);}
if(typeof window!=='undefined'){
  window.addEventListener('scroll',queueContactGuard,{passive:true});
  window.addEventListener('resize',queueContactGuard);
  window.addEventListener('load',queueContactGuard);
  if(typeof document!=='undefined'&&document.fonts?.ready){document.fonts.ready.then(queueContactGuard).catch(()=>{});}
}

init();

function continueToCheckout() {
  if (!app.catalog.shop_active || !deliveryCities().length || couponState.busy || !count() ||
      cartBlocked() || subtotal() < (app.catalog.minimum_halalas || 0)) return;
  if (deliveryFee() === null) {
    const select = $('basketCity');
    select.setAttribute('aria-invalid', 'true');
    renderBasketDelivery(null, true);
    select.focus();
    return;
  }
  setCheckoutStep(true);
  if(typeof loadDeliveryOptions==='function')loadDeliveryOptions();
  $('customer').focus();
}
$('continueCheckout').onclick=continueToCheckout;
$('changeCity').onclick=()=>{setCheckoutStep(false);$('basketCity').focus();};
$('continueShopping').onclick = () => {
  const empty = !count();
  closeCart();
  if (empty) $('catalogStart').focus();
};
$('backToBasket').onclick=()=>{setCheckoutStep(false);$('continueCheckout').focus();};
$('closeProduct').onclick=()=>$('customerProduct').close();
$('customerProduct').addEventListener('close',()=>{$('productChoiceStatus').textContent='';if(cartEditingKey){cartEditingKey=null;showCart();return;}restoreProductFocus();});
document.addEventListener('keydown',e=>{
  if($('cartOverlay').hidden)return;
  if(e.key==='Escape'){e.preventDefault();closeCart();return;}
  if(e.key!=='Tab')return;
  const nodes=[...$('cartOverlay').querySelectorAll('button:not(:disabled),input,select,textarea,a[href]')].filter(el=>el.getClientRects().length);
  const first=nodes[0],last=nodes[nodes.length-1];
  if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus();}
  else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus();}
});

$('announcementPause')?.addEventListener('click',()=>{
 const b=$('announcementPause'),paused=b.getAttribute('aria-pressed')!=='true';
 b.setAttribute('aria-pressed',String(paused));
 b.setAttribute('aria-label',paused?'تشغيل حركة الإعلان':'إيقاف حركة الإعلان');
 $('storeAnnouncement').classList.toggle('announcementPaused',paused);
});


if($('applyCoupon'))$('applyCoupon').onclick=applyCoupon;
if($('removeCoupon'))$('removeCoupon').onclick=()=>{clearCoupon('أُزيل كود الخصم.');$('couponInput').value='';calcUI();};
if($('couponInput')){$('couponInput').addEventListener('input',()=>{clearCoupon('اضغط تطبيق للتحقق من الكود.');calcUI();});$('couponInput').addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();applyCoupon();}});}
