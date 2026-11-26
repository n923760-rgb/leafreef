'use strict';
const $ = id=>document.getElementById(id);
const money = n=>new Intl.NumberFormat('ar-SA',{minimumFractionDigits:2,maximumFractionDigits:2}).format(n/100)+' ر.س';
const esc = v=>String(v??'').replace(/[&<>"']/g,s=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[s]));
function catalogPriceInfo(p){
  const o=p.options||{};
  const packages=[{id:'default',price_halalas:p.price_halalas,stock:o.stock},...(o.variants||[]).filter(v=>v.enabled)];
  const prices=[];
  for(const pack of packages){
    if(pack.stock===0||!Number.isInteger(pack.price_halalas)||pack.price_halalas<=0)continue;
    const mods=(o.modifiers||[]).filter(m=>m.enabled&&(!m.variant_ids?.length||m.variant_ids.includes(pack.id))&&Number.isInteger(m.extra_halalas)&&m.extra_halalas>=0);
    if(mods.length)prices.push(...mods.map(m=>pack.price_halalas+m.extra_halalas));
    else prices.push(pack.price_halalas);
  }
  return prices.length?{price:Math.min(...prices),variable:new Set(prices).size>1}:{price:p.price_halalas,variable:false};
}
function catalogPriceMarkup(p){
  const info=catalogPriceInfo(p);
  return info.price>0?(info.variable?'<small>يبدأ من</small> ':'')+money(info.price):'<small>السعر غير محدد</small>';
}
function weightLabel(weight,unit){return unit==='بوكس'?weight+' بوكس':weight>=1000?new Intl.NumberFormat('ar-SA',{maximumFractionDigits:3}).format(weight/1000)+' كجم':weight+' جم';}
function renderProductCard(product, action){
  const id=esc(product.id),name=esc(product.name);
  const photo=product.image
    ? `<img src="${esc(product.image)}" loading="lazy" alt="">`
    : `<span class="pEmoji" aria-hidden="true">${esc(product.emoji||'🌿')}</span>`;
  return `<article class="product">
    <button type="button" class="pImage" data-product="${id}" aria-label="تفاصيل ${name}">${photo}</button>
    <div class="productBody">
      <h3><button type="button" class="productName" data-product="${id}">${name}</button></h3>
      <p class="weightLabel">${weightLabel(product.weight,product.unit)} / عبوة</p>
      <div class="pBottom"><span class="price">${catalogPriceMarkup(product)}</span>${action}</div>
    </div>
  </article>`;
}
const app={catalog:null,category:'all',query:'',cart:{}};
const couponState={code:'',quote:null,key:'',busy:false,sequence:0};
try {const c=JSON.parse(localStorage.getItem('leafreef_cart_v3')||'{}');if(c&&typeof c==='object'&&!Array.isArray(c))app.cart=c;}catch{}
function saveCart(){try{localStorage.setItem('leafreef_cart_v3',JSON.stringify(app.cart));}catch{}}
function decodeKey(key){const [pid,vid='default',mid='']=key.split('|');return {pid,vid,mid};}
function choiceKey(pid,vid='default',mid=''){return vid==='default'&&!mid?pid:[pid,vid,mid].join('|');}
function toProduct(id){return app.catalog?.products.find(p=>p.id===decodeKey(id).pid);}
function opts(p){return {stock:null,variants:[],modifiers:[],...(p.options||{})};}
function hasOptions(p){const o=opts(p);return o.variants.some(v=>v.enabled)||o.modifiers.some(m=>m.enabled);}
function availablePackages(p){const o=opts(p);return [{id:'default',stock:o.stock},...o.variants.filter(v=>v.enabled)];}
function firstAvailablePackage(p){return availablePackages(p).find(v=>v.stock!==0)||null;}
function resolveChoice(key){
  const {pid,vid,mid}=decodeKey(key),p=toProduct(pid);if(!p||!p.enabled)return null;
  const o=opts(p),v=vid==='default'?{id:'default',name:'العبوة الأساسية',weight:p.weight,price_halalas:p.price_halalas,stock:o.stock}:o.variants.find(v=>v.id===vid&&v.enabled);
  const m=mid?o.modifiers.find(m=>m.id===mid&&m.enabled):null;
  if(!v||mid&&!m||m?.variant_ids?.length&&!m.variant_ids.includes(vid))return null;
  return {...p,id:key,product_id:pid,variant_id:vid,modifier_ids:mid?[mid]:[],weight:v.weight,stock:v.stock,price_halalas:v.price_halalas+(m?.extra_halalas||0),choice_label:[vid!=='default'?v.name:'',m?.name||''].filter(Boolean).join(' · ')};
}
function storedQty(key){const raw=app.cart[key],q=typeof raw==='object'&&raw?raw.qty:raw;return Number.isInteger(q)&&q>0&&q<=30?q:0;}
function normalizeSearch(value){return String(value).normalize('NFKD').replace(/[\u064b-\u065f\u0670ـ]/g,'').replace(/[أإآٱ]/g,'ا').replace(/ى/g,'ي').toLocaleLowerCase('ar').trim();}
function cartItems(){return Object.keys(app.cart).filter(key=>Number.isInteger(storedQty(key))&&storedQty(key)>0).map(key=>{
  const selected=resolveChoice(key),raw=app.cart[key],qty=storedQty(key),p=selected||{...(toProduct(key)||{name:'منتج غير متاح',weight:0,unit:'جم'}),id:key,price_halalas:0};
  const expected=typeof raw==='object'?raw.unit_halalas:p.price_halalas;
  const demand=Object.keys(app.cart).filter(k=>decodeKey(k).pid===decodeKey(key).pid&&decodeKey(k).vid===decodeKey(key).vid).reduce((n,k)=>n+(storedQty(k)||0),0);
  return {p,qty,available:!!selected&&p.price_halalas>0&&(p.stock==null||demand<=p.stock),price_changed:expected!==p.price_halalas};
});}
function cartBlocked(){return cartItems().some(x=>!x.available||x.price_changed);}
const count=()=>cartItems().reduce((a,x)=>a+x.qty,0);
const subtotal=()=>cartItems().reduce((a,x)=>a+x.qty*x.p.price_halalas,0);
function deliveryFee(){const z=(app.catalog.cities??app.catalog.zones).find(x=>x.id===$('basketCity').value);return z?z.fee_halalas:null;}
function selectedCat(){return app.catalog.categories.find(c=>c.id===app.category);}
function openSharedProduct(){
  if(typeof location==='undefined'||!location.href)return;
  try{
    const id=new URL(location.href).searchParams.get('product');
    if(id&&app.catalog.products.some(p=>p.id===id)){app.selection=null;showProduct(id);}
  }catch{}
}
async function copyProductLink(id){
  if(!toProduct(id)||typeof location==='undefined'||!location.origin)return;
  const url=new URL('/',location.origin);url.searchParams.set('product',id);
  try{
    if(typeof navigator==='undefined'||!navigator.clipboard?.writeText)throw Error('Clipboard not supported');
    await navigator.clipboard.writeText(url.toString());
    toast('تم نسخ رابط المنتج');
  }catch{toast('تعذر نسخ الرابط من المتصفح');}
}
function qtyUI(p){if(!p.product_id&&hasOptions(p)){if(!firstAvailablePackage(p))return '<button class="addBtn" disabled>نفدت الكمية</button>';return `<button class="addBtn" data-product="${esc(p.id)}">${opts(p).variants.some(v=>v.enabled)?'اختر العبوة':'اختر التجهيز'}</button>`;}const qty=Number(storedQty(p.id)||0);if(!qty&&(p.stock===0||(!p.product_id&&opts(p).stock===0)))return '<button class="addBtn" disabled>نفدت الكمية</button>';return qty?`<div class="qtyRow"><button aria-label="تقليل ${esc(p.name)}" data-id="${esc(p.id)}" data-delta="-1">−</button><b>${qty}</b><button aria-label="زيادة ${esc(p.name)}" data-id="${esc(p.id)}" data-delta="1">+</button></div>`:`<button class="addBtn" data-id="${esc(p.id)}" data-delta="1" aria-label="إضافة ${esc(p.name)} للسلة">+ أضف</button>`}
function categoryUI(){
  const populatedCategoryIds = new Set(app.catalog.products.map(product => product.cat));
  const visibleCategories = app.catalog.categories.filter(category => populatedCategoryIds.has(category.id));
  if (app.category !== 'all' && !visibleCategories.some(category => category.id === app.category)) app.category = 'all';
  const cats = [{id:'all',name:'جميع المنتجات'}, ...visibleCategories];
  $('categories').innerHTML=cats.map(c=>`<button type="button" data-category="${esc(c.id)}" aria-label="${esc(c.name)}" aria-pressed="${app.category===c.id}" class="categoryChip ${app.category===c.id?'active':''}">${c.id==='all'?'':`<span aria-hidden="true">${esc(c.emoji||'🌿')} </span>`}${esc(c.name)}</button>`).join('');}
function productUI(){const c=selectedCat();$('categoryTitle').textContent=c?c.name:'جميع المنتجات';$('categoryNote').textContent=c?c.description:'منتجات مجهزة بأوزان مناسبة للاستخدام';const q=normalizeSearch(app.query);const ps=app.catalog.products.filter(p=>(app.category==='all'||p.cat===app.category)&&(!q||normalizeSearch(p.name+' '+(p.description||'')+' '+p.id).includes(q)));$('resultCount').textContent='';$('productsGrid').innerHTML=ps.length?ps.map(p=>{const ok=app.catalog.shop_active&&p.enabled&&p.price_halalas>0;return renderProductCard(p,ok?qtyUI(p):'');}).join(''):(app.category!=='all'&&!q?'<div class="emptyState"><strong>لا توجد منتجات متاحة في هذا القسم حاليًا</strong><button class="button secondary" id="resetFilters">عرض جميع المنتجات</button></div>':app.catalog.products.length?'<div class="emptyState"><strong>لم نجد منتجات مطابقة</strong><p>جرّب اسمًا آخر أو استعرض جميع المنتجات.</p><button class="button secondary" id="resetFilters">عرض جميع المنتجات</button></div>':'<div class="emptyState"><strong>لا توجد منتجات متاحة حاليًا</strong><p>ستظهر المنتجات هنا عند إتاحتها من المتجر.</p></div>')}
function couponCart(){return {items:cartItems().map(x=>({id:x.p.product_id,variant_id:x.p.variant_id,modifier_ids:x.p.modifier_ids,quantity:x.qty,expected_unit_halalas:x.p.price_halalas})),zone_id:$('basketCity').value};}
function couponKey(){return JSON.stringify(couponCart());}
function clearCoupon(message=''){
  couponState.sequence++;couponState.code='';couponState.quote=null;couponState.key='';couponState.busy=false;
  if($('couponMessage'))$('couponMessage').textContent=message;
  if($('applyCoupon'))$('applyCoupon').disabled=false;
}
function currentCoupon(){
  if(couponState.quote&&couponState.key!==couponKey())clearCoupon('تغيرت السلة أو المدينة؛ أعد تطبيق الكود لمراجعة الخصم.');
  return couponState.quote;
}
async function applyCoupon(){
  if(couponState.busy)return;
  const code=$('couponInput').value.trim().toUpperCase();
  clearCoupon();
  if(!code){calcUI();return;}
  if(!count()||cartBlocked()||deliveryFee()===null){$('couponMessage').textContent='أضف المنتجات واختر مدينة التوصيل أولًا.';calcUI();return;}
  const key=couponKey(),sequence=++couponState.sequence;couponState.busy=true;$('applyCoupon').disabled=true;$('couponMessage').textContent='جارٍ التحقق من الكود…';
  try{
    const response=await fetch('/api/checkout/quote',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...couponCart(),coupon_code:code})});
    const data=await response.json();
    if(sequence!==couponState.sequence)return;
    if(key!==couponKey())throw Error('تغيرت السلة؛ أعد تطبيق الكود.');
    if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'تعذر تطبيق الكود؛ تحقق من كتابته وشروطه.');
    if(!data.coupon||!Number.isSafeInteger(data.total)||data.total<0)throw Error('تعذر التحقق من الخصم.');
    couponState.code=data.coupon.code;couponState.quote=data;couponState.key=key;
    $('couponMessage').textContent=data.coupon.kind==='free_shipping'?'تم تطبيق التوصيل المجاني.':'تم تطبيق خصم '+data.coupon.percent+'٪ على المنتجات.';
  }catch(error){if(sequence===couponState.sequence)$('couponMessage').textContent=error.message;}
  finally{if(sequence===couponState.sequence){couponState.busy=false;$('applyCoupon').disabled=false;calcUI();}}
}
function calcUI(){
  const n=count(),base=subtotal();
  const city=(app.catalog.cities??app.catalog.zones).find(z=>z.id===$('basketCity').value);
  const fee=city?.fee_halalas??null;
  const quote=currentCoupon(),discount=quote?quote.discount_halalas+quote.shipping_discount_halalas:0,total=quote?quote.total:base+(fee||0);
  const note=app.catalog.shipping_note?.trim()||'';
  const deliveryNote=$('basketDeliveryNote');
  const genericNotes=['رسوم التوصيل حسب الحي','رسوم التوصيل حسب المدينة'];
  deliveryNote.textContent=city&&!genericNotes.includes(note)?note:'';
  deliveryNote.hidden=!deliveryNote.textContent;
  $('deliverySummary').textContent=city?'التوصيل إلى '+city.city+' — '+money(city.fee_halalas):'اختر مدينة التوصيل من السلة';$('basketSubtotal').textContent=money(base);$('basketShipping').textContent=fee===null?'يُحدد باختيار المدينة':money(fee);$('basketGrandTotal').textContent=fee===null?'—':money(total);const minimum=app.catalog.minimum_halalas||0;$('minimumNote').textContent=base<minimum?'متبقي '+money(minimum-base)+' للوصول إلى الحد الأدنى للطلب.':fee===null?'اختر المدينة لمعرفة الإجمالي مع التوصيل.':'الإجمالي يشمل رسوم التوصيل للمدينة المختارة.';$('continueCheckout').disabled=!n||base<minimum||!app.catalog.shop_active||cartBlocked();$('cartCount').textContent=n;if($('basketBar'))$('basketBar').hidden=!n;$('mobileSummary').textContent=n+' عبوة';$('mobileTotal').textContent=n?money(base):'';$('subtotal').textContent=money(base);$('shipping').textContent=fee===null?'اختر المدينة':money(fee);$('grandTotal').textContent=fee===null?'—':money(total);for(const prefix of ['basket','checkout']){const row=$(prefix+'DiscountRow');if(row){row.hidden=!quote;$(prefix+'DiscountLabel').textContent=quote?.coupon.kind==='free_shipping'?'خصم التوصيل':'خصم الكود';$(prefix+'Discount').textContent='− '+money(discount);}}if($('removeCoupon'))$('removeCoupon').hidden=!quote;if($('checkoutCouponNote'))$('checkoutCouponNote').textContent=quote?'الكود '+couponState.code+' · يمكنك تعديله من السلة':'';if($('submitOrder').textContent!=='جاري إنشاء الطلب...')$('submitOrder').textContent=fee===null?'إرسال الطلب':'إرسال الطلب — '+money(total);
}
let cartEditingKey=null;
function cartUI(){const items=cartItems();if(!items.length)setCheckoutStep(false);
  $('cartLines').innerHTML=items.length?items.map(({p,qty,available,price_changed})=>`<div class="cartItem"><div><strong>${esc(p.name)}</strong><small>${weightLabel(p.weight,p.unit)} × ${qty}${p.choice_label?' · '+esc(p.choice_label):''}</small><div class="cartPrice">${money(p.price_halalas*qty)}</div>${!available?'<small class="optionError">الخيار أو الكمية لم تعد متاحة؛ احذف البند أو قلّل الكمية.</small>':''}${price_changed?'<small class="optionError">تغير السعر؛ يلزم اعتماده قبل المتابعة.</small>':''}</div><div>${qtyUI(p)}${toProduct(p.id)&&hasOptions(toProduct(p.id))?`<button type="button" class="textButton" data-edit-choice="${esc(p.id)}">تعديل الخيارات</button>`:''}<button class="removeLine" data-remove="${esc(p.id)}">إزالة</button></div></div>`).join(''):'<div class="emptyState">سلتك فارغة. اختر منتجًا لبدء الطلب.</div>';
  if(items.some(x=>x.price_changed))$('cartLines').innerHTML+='<button id="acceptCartPrices" class="button secondary full">اعتماد الأسعار الحالية</button>';
  calcUI();
}
function updateQty(id,delta){
  const p=resolveChoice(id);if(delta>0&&(!app.catalog.shop_active||!p||!p.price_halalas))return;
  const q=storedQty(id)||0,v=Math.min(30,Math.max(0,q+delta));
  if(delta>0&&p.stock!=null){const other=cartItems().filter(x=>x.p.id!==id&&decodeKey(x.p.id).pid===p.product_id&&decodeKey(x.p.id).vid===p.variant_id).reduce((n,x)=>n+x.qty,0);if(v+other>p.stock)return toast('الكمية المتاحة لا تكفي');}
  if(v)app.cart[id]={qty:v,unit_halalas:typeof app.cart[id]==='object'?app.cart[id].unit_halalas:p.price_halalas};else delete app.cart[id];
  const focused=document.activeElement,scope=$('customerProduct').open?$('customerProduct'):$('cartOverlay').hidden?$('productsGrid'):$('cartLines');
  saveCart();productUI();cartUI();if($('customerProduct').open)showProduct(decodeKey(id).pid);
  if(focused?.dataset?.delta){const candidates=[...scope.querySelectorAll('button[data-id]')];(candidates.find(b=>b.dataset.id===id&&b.dataset.delta===String(delta))||candidates.find(b=>b.dataset.id===id))?.focus();}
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
  const other=cartItems().filter(x=>x.p.id!==old&&x.p.id!==key&&decodeKey(x.p.id).pid===sel.pid&&decodeKey(x.p.id).vid===sel.vid).reduce((n,x)=>n+x.qty,0);
  if(selected.stock!=null&&merged+other>selected.stock)return cartChoiceError('الكمية المتاحة لا تكفي؛ لم تتغير السلة');
  delete app.cart[old];app.cart[key]={qty:merged,unit_halalas:selected.price_halalas};
  saveCart();productUI();cartUI();$('customerProduct').close();
}
let cartReturnFocus=null;
let cartBackground=[];
function setCheckoutStep(delivery){
  $('cartLines').classList.toggle('hidden',delivery);
  $('basketActions').classList.toggle('hidden',delivery);
  $('checkoutDetails').classList.toggle('hidden',!delivery);
  $('cartTitle').textContent=delivery?'التوصيل والدفع':'سلة المشتريات';
  $('stepBasket').toggleAttribute('aria-current',!delivery);
  $('stepDelivery').toggleAttribute('aria-current',delivery);
  if(delivery)$('stepDelivery').setAttribute('aria-current','step');
  else $('stepBasket').setAttribute('aria-current','step');
}
function showCart(){if(!app.catalog)return;cartReturnFocus=document.activeElement;cartBackground=[...document.body.children].filter(el=>el.id!=='cartOverlay'&&el.id!=='toast'&&!el.inert);cartBackground.forEach(el=>el.inert=true);setCheckoutStep(false);cartUI();$('cartOverlay').hidden=false;$('cartOverlay').classList.add('open');document.body.style.overflow='hidden';$('closeCart').focus();}
function closeCart(){$('cartOverlay').classList.remove('open');$('cartOverlay').hidden=true;document.body.style.overflow='';cartBackground.forEach(el=>el.inert=false);cartBackground=[];cartReturnFocus?.focus();}
function showProduct(id){const p=toProduct(id);if(!p)return;
  const openingNewProduct=app.selection?.pid!==p.id;
  if(openingNewProduct)app.selection={pid:p.id,vid:'default',mid:''};
  const o=opts(p),sel=app.selection,variants=o.variants.filter(v=>v.enabled);
  // Choose an available package only on first opening; never override a deliberate selection
  // or an existing cart choice when stock changes while a product dialog is already open.
  if(openingNewProduct&&!cartEditingKey&&o.stock===0){
    const next=firstAvailablePackage(p);
    if(next){sel.vid=next.id;sel.mid='';}
  }
  const modifiers=o.modifiers.filter(m=>m.enabled&&(!m.variant_ids?.length||m.variant_ids.includes(sel.vid)));
  if(!modifiers.some(m=>m.id===sel.mid))sel.mid=modifiers[0]?.id||'';
  const key=choiceKey(p.id,sel.vid,sel.mid),selected=resolveChoice(key),ok=app.catalog.shop_active&&selected&&selected.price_halalas>0;
  const variantChoices=[{id:'default',name:'العبوة الأساسية',weight:p.weight,price_halalas:p.price_halalas,stock:o.stock},...variants];
  const controls=`${variants.length?`<fieldset class="productChoiceGroup"><legend>اختر العبوة</legend><div class="productChoices">${variantChoices.map(v=>`<label class="choiceCard ${v.stock===0?'choiceUnavailable':''}"><input type="radio" name="variantChoice" value="${esc(v.id)}" ${sel.vid===v.id?'checked':''} ${v.stock===0?'disabled':''}><span><strong>${weightLabel(v.weight,p.unit)}</strong><small>${v.id!=='default'&&v.name!=='عبوة إضافية'?esc(v.name)+' · ':''}${money(v.price_halalas)}${v.stock===0?' · نفدت':''}</small></span></label>`).join('')}</div></fieldset>`:''}${modifiers.length?`<fieldset class="productChoiceGroup"><legend>طريقة التقطيع والتجهيز</legend><div class="productChoices">${modifiers.map(m=>`<label class="choiceCard"><input type="radio" name="modifierChoice" value="${esc(m.id)}" ${sel.mid===m.id?'checked':''}><span><strong>${esc(m.name)}</strong><small>${m.extra_halalas?'+ '+money(m.extra_halalas):'بدون زيادة'}</small></span></label>`).join('')}</div></fieldset>`:''}`;
  $('customerProductContent').innerHTML=`${p.image?`<img src="${esc(p.image)}" alt="${esc(p.name)}">`:`<div class="detailEmoji">${esc(p.emoji)}</div>`}<h2 id="customerProductTitle">${esc(p.name)}</h2><button type="button" class="textButton" data-copy-product="${esc(p.id)}" aria-label="نسخ رابط ${esc(p.name)}">نسخ رابط المنتج</button>${!variants.length?`<p class="weightLabel">${weightLabel(selected?.weight||p.weight,p.unit)} / عبوة</p>`:''}<p>${esc(p.description||'الصور توضيحية.')}</p>${controls}<div class="pBottom"><strong class="price">${selected?.price_halalas>0?money(selected.price_halalas):'السعر غير محدد'}</strong>${cartEditingKey?'<p id="cartChoiceError" class="optionError" role="alert" hidden></p>':''}${ok?(cartEditingKey?'<button type="button" class="button primary" id="saveCartChoice">حفظ الاختيارات</button>':qtyUI(selected)):''}</div>`;
  if(!$('customerProduct').open)$('customerProduct').showModal();
}
document.addEventListener('change',e=>{const name=e.target.name;if(!['variantChoice','modifierChoice'].includes(name))return;app.selection[name==='variantChoice'?'vid':'mid']=e.target.value;showProduct(app.selection.pid);[...$('customerProductContent').querySelectorAll('input[type=radio]')].find(input=>input.name===name&&input.checked)?.focus();});
function syncDeliveryRequirements(){const electronic=document.querySelector('input[name=paymentMethod]:checked')?.value==='moyasar';$('address').required=electronic;$('address').minLength=electronic?5:0;$('addressLabel').textContent=electronic?'عنوان التوصيل (مطلوب للدفع الإلكتروني)':'العنوان ووصف الموقع (اختياري)';if(electronic)$('optionalDelivery').open=true;}
$('paymentOptions').addEventListener('change',syncDeliveryRequirements);
function setupForm(){const zones=app.catalog.cities??app.catalog.zones,previous=$('basketCity').value;const choices='<option value="">اختر المدينة</option>'+zones.map(z=>`<option value="${esc(z.id)}">${esc(z.city)} (${money(z.fee_halalas)})</option>`).join('');$('basketCity').innerHTML=choices;const selected=zones.some(z=>z.id===previous)?previous:'';$('basketCity').value=selected;const options=[];if(app.catalog.whatsapp_active)options.push(['whatsapp','إرسال الطلب والدفع بعد التواصل','تحويل بنكي أو كاش بالتنسيق مع المتجر؛ لا يلزم دفع إلكتروني الآن']);if(app.catalog.bank_active){const accounts=app.catalog.transfer_accounts||[];if(accounts.length)accounts.forEach(a=>options.push(['bank:'+a.id,'تحويل إلى '+a.name,'المستفيد: '+a.owner+' — ينتظر تأكيد وصول التحويل']));else options.push(['bank','تحويل بنكي','ينتظر تأكيد وصول التحويل']);}if(app.catalog.moyasar_active)options.push(['moyasar',app.catalog.moyasar_test_mode?'💳 دفع تجريبي (ميسر Sandbox)':'💳 دفع إلكتروني','رابط دفع ميسر المستضاف، حسب الوسائل المفعلة']);$('paymentOptions').innerHTML=options.length?options.map((o,i)=>`<label class="paymentOpt"><input type="radio" name="paymentMethod" value="${esc(o[0])}" ${i===0?'checked':''}><span>${esc(o[1])}<small style="display:block;color:#829384;font-weight:500">${esc(o[2])}</small></span></label>`).join(''):'<div class="notice">طرق الطلب لم تُفعّل بعد.</div>';$('paymentOptionsHeading').hidden=options.length===1;if(options.length===1){const o=options[0];$('paymentOptions').innerHTML=`<input type="radio" name="paymentMethod" value="${esc(o[0])}" checked hidden><p class="micro">${esc(o[1])}</p>`;}$('notice').classList.toggle('hidden',app.catalog.shop_active);if(!app.catalog.shop_active)$('notice').textContent='نسخة عرض: الأسعار والمنتجات بانتظار اعتماد صاحب المتجر. لا تستقبل طلبات حقيقية.';$('submitOrder').disabled=!app.catalog.shop_active||!options.length;syncDeliveryRequirements();}
let toastTimer;
function toast(s){clearTimeout(toastTimer);$('toast').textContent=s;$('toast').classList.remove('hidden');toastTimer=setTimeout(()=>$('toast').classList.add('hidden'),2500);}
function readErrors(s){$('checkoutError').textContent=s;$('checkoutError').classList.remove('hidden');}
let lastCheckoutAttempt=null;
async function checkoutAttemptKey(payload){
  const digest=[...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(JSON.stringify(payload))))].map(x=>x.toString(16).padStart(2,'0')).join('');
  let prior=lastCheckoutAttempt;if(prior?.digest!==digest){try{prior=JSON.parse(localStorage.getItem('leafreef_checkout_attempt')||'null')||prior;}catch{}}
  if(prior?.digest===digest&&/^[a-f0-9]{32}$/.test(prior.key)){lastCheckoutAttempt=prior;return prior.key;}
  const key=[...crypto.getRandomValues(new Uint8Array(16))].map(x=>x.toString(16).padStart(2,'0')).join('');
  lastCheckoutAttempt={digest,key};try{localStorage.setItem('leafreef_checkout_attempt',JSON.stringify(lastCheckoutAttempt));}catch{}
  return key;
}
async function checkout(){if(couponState.busy)return readErrors('انتظر التحقق من كود الخصم');currentCoupon();if(!app.catalog.shop_active)return readErrors('المتجر غير مفعّل بعد');const lines=cartItems();const selectedMethod=document.querySelector('input[name=paymentMethod]:checked')?.value;const [method,accountId]=String(selectedMethod||'').split(':');if(!lines.length)return readErrors('أضف منتجات أولًا');if(cartBlocked())return readErrors('راجع الخيارات والكميات والأسعار في السلة أولًا');if(!method)return readErrors('اختر طريقة إتمام الطلب');if(deliveryFee()===null){setCheckoutStep(false);$('basketCity').focus();return toast('اختر مدينة التوصيل من السلة');}for(const id of ['customer','phone']){if(!$(id).reportValidity())return;}if(method==='moyasar'&&$('address').value.trim().length<5){$('optionalDelivery').open=true;return readErrors('أكمل عنوان التوصيل للدفع الإلكتروني');}if($('locationUrl').value.trim()){$('optionalDelivery').open=true;if(!$('locationUrl').reportValidity())return;}$('checkoutError').classList.add('hidden');const payload={items:lines.map(x=>({id:x.p.product_id,variant_id:x.p.variant_id,modifier_ids:x.p.modifier_ids,quantity:x.qty,expected_unit_halalas:x.p.price_halalas})),customer:$('customer').value.trim(),phone:$('phone').value.trim(),zone_id:$('basketCity').value,address:$('address').value.trim(),notes:$('notes').value.trim(),...($('locationUrl').value.trim()?{location_url:$('locationUrl').value.trim()}:{}),method,transfer_account_id:accountId||null};if(couponState.quote){payload.coupon_code=couponState.code;payload.expected_total_halalas=couponState.quote.total;}const btn=$('submitOrder');btn.disabled=true;btn.textContent='جاري إنشاء الطلب...';try{payload.request_key=await checkoutAttemptKey(payload);const res=await fetch('/api/checkout',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});const data=await res.json();if(!res.ok){let detail=data.detail;if(detail?.code==='quote_changed'){clearCoupon(detail.message);setCheckoutStep(false);detail=detail.message;}if(detail?.code==='price_changed'){app.catalog=await(await fetch('/api/catalog',{cache:'no-store'})).json();setupForm();categoryUI();productUI();cartUI();setCheckoutStep(false);detail=detail.message;}if(Array.isArray(detail))detail='تحقق من الاسم والجوال والمدينة';throw Error(typeof detail==='string'?detail:'تعذر إتمام الطلب')};lastCheckoutAttempt=null;try{localStorage.removeItem('leafreef_checkout_attempt');}catch{}app.cart={};saveCart();const u=new URL('/status',location.origin);u.searchParams.set('ref',data.id);u.searchParams.set('token',data.token);if(data.payment_url){location.href=data.payment_url;return;}location.href=u.toString();}catch(e){readErrors(e.message);}finally{btn.disabled=false;btn.textContent='إرسال الطلب';calcUI();}}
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

async function init(){$('productsGrid').setAttribute('aria-busy','true');try{const res=await fetch('/api/catalog',{cache:'no-store'});if(!res.ok)throw Error();app.catalog=await res.json();
  if(typeof renderLanding==='function')renderLanding(app.catalog);
  if(typeof renderBanners==='function')renderBanners(app.catalog.banners,$('storeBanners'));
  const copy=app.catalog.storefront||{};
  $('storeHeadline').textContent=copy.headline||'خضار مقطّعة، جاهزة للطبخ';
  $('storeSubtitle').textContent=copy.subtitle||'وفّر وقت التقطيع.';
  $('storeFootnote').textContent=copy.footnote||'الصور توضيحية · تعليمات الحفظ على العبوة';
  $('storePromoTitle').textContent=copy.promo_title||'';
  $('storePromoText').textContent=copy.promo_text||'';
  $('storePromoText').hidden=!copy.promo_text;
  $('storePromo').hidden=!(copy.promo_enabled&&copy.promo_title?.trim());
  renderAnnouncement(app.catalog.announcement);categoryUI();productUI();setupForm();cartUI();openSharedProduct();}catch{$('productsGrid').innerHTML='<div class="emptyState">تعذر تحميل المنتجات.<br><button class="button secondary" id="retryCatalog">إعادة المحاولة</button></div>';$('retryCatalog').onclick=init;}finally{$('productsGrid').setAttribute('aria-busy','false');}}
$('categories').addEventListener('click',e=>{const b=e.target.closest('[data-category]');if(!b)return;app.category=b.dataset.category;document.querySelectorAll('#categories button').forEach(el=>{const active=el.dataset.category===app.category;el.classList.toggle('active',active);el.setAttribute('aria-pressed',String(active));});productUI();b.scrollIntoView({block:'nearest',inline:'nearest',behavior:'auto'});$('categoryTitle').scrollIntoView({block:'start',behavior:'auto'});});
document.addEventListener('click', event => {
  if (!event.target.closest('#backToProducts')) return;
  if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  const catalogStart = $('catalogStart');
  catalogStart.focus({preventScroll: true});
  catalogStart.scrollIntoView({block: 'start', behavior: 'instant'});
});
document.addEventListener('click',e=>{const share=e.target.closest('[data-copy-product]');if(share){copyProductLink(share.dataset.copyProduct);return;}if(e.target.id==='saveCartChoice'){saveCartChoice();return;}const edit=e.target.closest('[data-edit-choice]');if(edit){editCartChoice(edit.dataset.editChoice);return;}if(e.target.id==='resetFilters'){app.category='all';app.query='';$('search').value='';categoryUI();productUI();$('search').focus();return;}const detail=e.target.closest('[data-product]');if(detail){app.selection=null;showProduct(detail.dataset.product);}const remove=e.target.closest('[data-remove]');if(remove){delete app.cart[remove.dataset.remove];saveCart();cartUI();productUI();}if(e.target.id==='acceptCartPrices'){for(const x of cartItems())app.cart[x.p.id]={qty:x.qty,unit_halalas:x.p.price_halalas};saveCart();cartUI();}const btn=e.target.closest('button[data-delta]');if(btn)updateQty(btn.dataset.id,Number(btn.dataset.delta));});
$('search').addEventListener('input',e=>{app.query=e.target.value;productUI();});$('basketCity').addEventListener('change',calcUI);
$('openCart').onclick=showCart;$('mobileOpenCart').onclick=showCart;$('closeCart').onclick=closeCart;$('closeShade').onclick=closeCart;$('submitOrder').onclick=checkout;init();

function continueToCheckout(){if(!count()||cartBlocked()||subtotal()<(app.catalog.minimum_halalas||0))return;if(deliveryFee()===null){$('basketCity').reportValidity();$('basketCity').focus();return;}setCheckoutStep(true);$('customer').focus();}
$('continueCheckout').onclick=continueToCheckout;
$('changeCity').onclick=()=>{setCheckoutStep(false);$('basketCity').focus();};
$('continueShopping').onclick=closeCart;
$('backToBasket').onclick=()=>{setCheckoutStep(false);$('continueCheckout').focus();};
$('closeProduct').onclick=()=>$('customerProduct').close();
$('customerProduct').addEventListener('close',()=>{if(cartEditingKey){cartEditingKey=null;showCart();}});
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
