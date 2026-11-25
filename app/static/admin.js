'use strict';
const $ = id => document.getElementById(id);
const esc = s => String(s ?? '').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const money = n => n === null || n === undefined ? '' : (Number(n)/100).toFixed(2);
function toHalalas(value,required=false){
  const txt=String(value??'').trim();
  if(!txt){if(required)throw Error('أدخل المبلغ المطلوب');return null;}
  if(!/^\d+(\.\d{1,2})?$/.test(txt))throw Error('المبلغ غير صالح؛ استخدم ريالًا وهللات (منزلتين كحد أقصى)');
  return Math.round(Number(txt)*100);
}
function weightValue(value,unit){
  const text=String(value??'').trim();let n;
  if(unit==='كجم'){
    if(!/^\d+(?:\.\d{1,3})?$/.test(text))throw Error('أدخل الوزن بالكيلوجرام حتى ثلاث خانات عشرية');
    const [whole,fraction='']=text.split('.');n=Number(whole)*1000+Number(fraction.padEnd(3,'0'));
  }else{
    if(!/^\d+(?:\.0+)?$/.test(text))throw Error('أدخل وزنًا صحيحًا بالجرام أو عددًا صحيحًا');
    n=Number(text);
  }
  if(!Number.isSafeInteger(n)||n<1||n>50000)throw Error('الوزن من 1 جرام إلى 50 كجم، أو عدد صحيح للبوكس');
  return n;
}
function formatWeight(weight,unit){return unit==='جم'&&weight>=1000?(weight/1000)+' كجم':weight+' '+unit;}
function weightEditor(weight,unit){const kg=unit!=='بوكس'&&weight>=1000;return {unit:unit==='بوكس'?'بوكس':kg?'كجم':'جم',value:kg?weight/1000:weight};}
function weightLimits(input,unit){input.min=unit==='كجم'?'0.001':'1';input.max=unit==='كجم'?'50':'50000';input.step=unit==='كجم'?'0.001':'1';input.dataset.unit=unit;}
function changeWeightUnit(input,unit){
  const previous=input.dataset.unit||'جم';
  if(input.value&&previous!=='بوكس'&&unit!=='بوكس'){
    try{const grams=weightValue(input.value,previous);input.value=unit==='كجم'?grams/1000:grams;}catch{}
  }
  weightLimits(input,unit);
}
function productDescriptionDraft(name,weight,unit){const title=String(name).trim();if(title.length<2)throw Error('أدخل اسم المنتج أولًا');return title+'. '+(unit==='بوكس'?'العبوة الأساسية: ':'وزن العبوة الأساسية: ')+formatWeight(weight,unit)+'.';}

function catalogNameKey(value){
  return String(value??'').normalize('NFKC').replace(/[\u064b-\u065f\u0670\u0640]/g,'').replace(/[أإآٱ]/g,'ا').replace(/ى/g,'ي').replace(/\s+/g,' ').trim().toLocaleLowerCase('ar');
}
function catalogDuplicateMatches(products,draft){
  if(!draft?.name||!draft?.cat||!draft?.unit||!Number.isInteger(draft.weight)||draft.weight<1)return [];
  const name=catalogNameKey(draft.name);
  if(!name)return [];
  return products.filter(p=>p.id!==draft.id&&p.cat===draft.cat&&p.unit===draft.unit&&p.weight===draft.weight&&catalogNameKey(p.name)===name);
}
function catalogDuplicateCount(products){
  const groups=new Map();
  for(const p of products){
    if(p.archived||!p.name||!p.cat||!p.unit||!Number.isInteger(p.weight)||p.weight<1)continue;
    const key=JSON.stringify([p.cat,p.unit,p.weight,catalogNameKey(p.name)]);
    groups.set(key,(groups.get(key)||0)+1);
  }
  return [...groups.values()].reduce((total,n)=>total+Math.max(0,n-1),0);
}
function catalogContentSummary(categories,products){const active=categories.filter(c=>!c.archived&&c.enabled!==0),ids=new Set(active.map(c=>c.id)),visible=products.filter(p=>!p.archived&&p.enabled&&p.price_approved&&p.price_halalas>0&&ids.has(p.cat));return {missingDescriptions:visible.filter(p=>!String(p.description||'').trim()).length,missingPhotos:visible.filter(p=>!p.image).length,emptyCategories:active.filter(c=>!visible.some(p=>p.cat===c.id)).length,duplicateProducts:catalogDuplicateCount(products.filter(p=>categories.some(c=>c.id===p.cat&&!c.archived)))};}
function inventoryStatus(p){
  const o=p.options||{},entries=[{name:'العبوة الأساسية',stock:o.stock},...(o.variants||[]).filter(v=>v.enabled)];
  return entries.filter(v=>Number.isInteger(v.stock)&&v.stock>=0&&v.stock<=5).map(v=>({name:v.name,stock:v.stock,empty:v.stock===0}));
}
function productPreviewMarkup(v){
  return `<div class="previewProductCard">${v.image?`<img src="${esc(v.image)}" alt="معاينة صورة المنتج">`:''}<h3>${esc(v.name||'اسم المنتج')}</h3><p>${esc(v.category)} · ${esc(v.weight)} ${esc(v.unit)}</p><strong>${v.price?esc(v.price)+' ر.س':'السعر غير محدد'}</strong><p>${esc(v.description||'لا يوجد وصف بعد')}</p><small>معاينة للتعديلات الحالية قبل الحفظ</small></div>`;
}
function preparationSummary(orders){
  const groups=new Map();let orderCount=0,invalid=0;
  for(const o of orders){
    if(['delivered','canceled'].includes(o.fulfilment_status))continue;
    orderCount++;let lines;try{lines=JSON.parse(o.items_json);if(!Array.isArray(lines))throw Error();}catch{invalid++;continue;}
    for(const x of lines){
      if(!x||!Number.isInteger(x.quantity)||x.quantity<1||!Number.isInteger(x.weight)||x.weight<1||!x.name){invalid++;continue;}
      const rawMods=x.modifiers??[];if(!Array.isArray(rawMods)||rawMods.some(m=>!m||typeof m.name!=='string')){invalid++;continue;}
      const mods=rawMods.map(m=>({id:m.id||'',name:m.name||''})).sort((a,b)=>a.id.localeCompare(b.id));
      const key=JSON.stringify([x.id,x.name,x.weight,x.unit,x.variant_id||'default',x.variant_name||'',mods]);
      if(!groups.has(key))groups.set(key,{name:x.name,weight:x.weight,unit:x.unit,variant:x.variant_id&&x.variant_id!=='default'?x.variant_name||'':'',modifiers:mods.map(m=>m.name).join('، '),quantity:0});
      groups.get(key).quantity+=x.quantity;
    }
  }
  return {rows:[...groups.values()],orderCount,invalid};
}

function preparationCopyText(report,copiedAt=''){
  if(!report||report.invalid||!Array.isArray(report.rows)||!report.rows.length)return '';
  const oneLine=value=>String(value??'').replace(/[\u0000-\u001f\u007f-\u009f\u2028-\u202e\u2066-\u2069]/g,' ').replace(/\s+/g,' ').trim();
  return [
    'Leaf reef — كشف تجهيز داخلي',
    ...(copiedAt?['وقت النسخ: '+oneLine(copiedAt)]:[]),
    'الطلبات المفتوحة المختارة: '+report.orderCount,
    'بنود التجهيز: '+report.rows.length,
    ...report.rows.map((x,i)=>(i+1)+'. '+oneLine(x.name)+' — '+oneLine(formatWeight(x.weight,x.unit))+(x.variant?' — '+oneLine(x.variant):'')+(x.modifiers?' — '+oneLine(x.modifiers):'')+' × '+x.quantity+' عبوة'),
    'تنبيه: هذا كشف من الطلبات المحمّلة حاليًا، وليس سجلًا نهائيًا لكل الطلبات. حدّث الطلبات وراجع الاستثناءات قبل التجهيز.'
  ].join('\n');
}
function orderNeedsReview(o,now=Date.now()){
 if(!['new','accepted'].includes(o.fulfilment_status))return false;
 if(['payment_setup_failed','expired','canceled','refunded'].includes(o.payment_status))return true;
 return ['awaiting_transfer','awaiting_confirmation','awaiting_payment'].includes(o.payment_status)&&!!o.review_due_at&&Number.isFinite(Date.parse(o.review_due_at))&&Date.parse(o.review_due_at)<=now;
}
function validationMessage(detail){
 if(typeof detail==='string')return detail;
 if(!Array.isArray(detail))return 'تعذر تنفيذ الطلب؛ حاول مرة أخرى';
 const labels={name:'الاسم',owner:'اسم المستفيد',reference:'الآيبان أو رقم جوال المحفظة',weight:'الوزن',price_halalas:'السعر',extra_halalas:'زيادة التجهيز',stock:'الكمية',cat:'القسم',sort:'الترتيب',pending_review_minutes:'مدة مراجعة الطلب',minimum_halalas:'الحد الأدنى للطلب',customer:'اسم المستلم',phone:'الجوال',address:'العنوان',whatsapp:'رقم واتساب',enabled:'التوفر'};
 const fields=[...new Set(detail.map(e=>labels[(e.loc||[]).filter(x=>typeof x==='string').at(-1)]||'الحقول المطلوبة'))];
 return 'راجع البيانات: '+fields.slice(0,4).join('، ');
}
const editState={product:false,settings:false,transfer:false,category:false};
function canDiscardChanges(dirty,ask){return !dirty||ask('لديك تعديلات لم تُحفظ. هل تريد إغلاقها دون حفظ؟');}
const quickProductDrafts=new Map(),quickProductSaving=new Set();
let adminReloadSerial=0;
let activeAdminPanel='home';
function couponEventSummary(note){
  try{const value=JSON.parse(note);return 'الكود '+value.code+' · '+(value.kind==='free_shipping'?'خصم التوصيل':'خصم المنتجات')+': '+money(value.discount_halalas+value.shipping_discount_halalas)+' ر.س';}
  catch{return 'حُفظ خصم الكود مع الطلب';}
}
let data,editingId=null;
let productCreationKey=null,createdInEditor=false;
function editError(s){const el=$('editFormMessage');el.textContent=s;el.classList.remove('hidden');el.scrollIntoView({block:'nearest'});}
function message(s,error=false){const el=$('adminMessage');el.classList.remove('hidden');el.style.background=error?'#fff1e8':'#e9f5eb';el.style.color=error?'#a13320':'#21623d';el.textContent=s;el.scrollIntoView({behavior:'smooth',block:'nearest'});}
async function call(url,method='GET',body){
  const r=await fetch(url,{method,headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined,cache:'no-store'});
  let d;try{d=await r.json()}catch{d={}}
  if(!r.ok)throw Error(validationMessage(d.detail));
  return d;
}
async function reload(){reload.pending=(reload.pending||0)+1;try{const serial=++adminReloadSerial;const next=await call('/api/admin/data');if(serial!==adminReloadSerial)return;data=next;loadCats();drawProducts();drawZones();drawOrders();drawPreparation();if(!editState.settings)drawConfig();drawAudit();drawHome();drawCategories();drawTransferAccounts();}finally{reload.pending--;}}
function loadCats(){
  const choices=data.categories.filter(c=>!c.archived).map(c=>`<option value="${esc(c.id)}">${esc(c.name)}${c.enabled===0?' — مخفي':''}</option>`).join('');
  const filter=$('categoryFilter').value;
  $('categoryFilter').innerHTML='<option value="all">جميع الأقسام</option>'+data.categories.map(c=>`<option value="${esc(c.id)}">${esc(c.name)}${c.archived?' — محذوف':c.enabled===0?' — مخفي':''}</option>`).join('');
  $('categoryFilter').value=data.categories.some(c=>c.id===filter)?filter:'all';
  $('bulkCategory').innerHTML=choices;
  if(!$('productEditor').open)$('editProductCat').innerHTML=choices;
}
function quickProductValues(p){return quickProductDrafts.get(p.id)||{price:money(p.price_halalas),enabled:!!p.enabled};}
function quickProductChanged(p,value){
  try{return toHalalas(value.price)!==(p.price_halalas??null)||value.enabled!==!!p.enabled;}catch{return true;}
}
function updateQuickEditsBanner(){
  const n=quickProductDrafts.size;$('quickEditsBanner').hidden=!n;
  $('quickEditsCount').textContent=n?'تعديلات غير محفوظة على '+n+' منتج. احفظ كل منتج من بطاقته.':'';
  $('discardQuickEdits').disabled=quickProductSaving.size>0;
}
function updateQuickProductRow(tr){
  const id=tr.dataset.pid,dirty=quickProductDrafts.has(id),busy=quickProductSaving.has(id);
  const archived=!!data.products.find(p=>p.id===id)?.archived;
  tr.classList.toggle('quickEdited',dirty);
  tr.querySelector('.quickSaveState').textContent=busy?'جارٍ الحفظ…':dirty?'تعديل غير محفوظ':'';
  tr.querySelectorAll('.prodPrice,.prodActive').forEach(el=>el.disabled=busy||archived);
  tr.querySelectorAll('button').forEach(el=>el.disabled=busy);
  const save=tr.querySelector('.productSave');if(save){save.disabled=busy||!dirty;save.hidden=!dirty;}
  const discard=tr.querySelector('.productDiscard');if(discard)discard.hidden=!dirty;
}
function trackQuickProductEdit(tr){
  const id=tr.dataset.pid,p=data.products.find(p=>p.id===id);if(!p||p.archived||quickProductSaving.has(id))return;
  const value={price:tr.querySelector('.prodPrice').value,enabled:tr.querySelector('.prodActive').checked};
  if(quickProductChanged(p,value))quickProductDrafts.set(id,value);else quickProductDrafts.delete(id);
  updateQuickProductRow(tr);updateQuickEditsBanner();
}
async function saveQuickProduct(tr){
  const id=tr.dataset.pid;if(quickProductSaving.has(id)||!quickProductDrafts.has(id))return;
  const value=quickProductDrafts.get(id);
  let saved=false;
  try{
    const price=toHalalas(value.price);if(value.enabled&&!price)throw Error('السعر مطلوب قبل التفعيل');
    quickProductSaving.add(id);updateQuickProductRow(tr);updateQuickEditsBanner();
    await call('/api/admin/products/'+encodeURIComponent(id),'PUT',{price_halalas:price,enabled:value.enabled});
    // Update the local saved baseline before a refresh, which can fail offline.
    const p=data.products.find(p=>p.id===id);if(p){p.price_halalas=price;p.enabled=value.enabled;}
    quickProductDrafts.delete(id);saved=true;
    await refreshAfterSave('حُفظ السعر والتوفر');
  }catch(e){message(e.message,true);}
  finally{
    quickProductSaving.delete(id);
    document.querySelectorAll('#productsRows tr[data-pid]').forEach(row=>{if(row.dataset.pid===id)updateQuickProductRow(row);});
    updateQuickEditsBanner();
    if(saved)updateQuickProductRow(tr);
  }
}
function discardQuickProduct(id){
  if(quickProductSaving.has(id)||!canDiscardChanges(true,confirm))return;
  quickProductDrafts.delete(id);drawProducts();
}
function drawProducts(){
  const q=$('productSearch').value.trim().toLocaleLowerCase('ar'), f=$('productFilter').value;
  const products=data.products.filter(p=>(f==='all'||(f==='archived'?p.archived:f==='low'?!p.archived&&inventoryStatus(p).length>0:f==='draft'?!p.archived&&!p.enabled:f==='enabled'?!p.archived&&p.enabled:!p.archived))&&($('categoryFilter').value==='all'||p.cat===$('categoryFilter').value)&&(!q||(p.name+' '+p.id).toLocaleLowerCase('ar').includes(q)));
  $('applyBulkProducts').disabled=true;$('bulkSelectionCount').textContent='لم تحدد منتجات';
  $('productCount').textContent='';
  $('productsRows').innerHTML=products.length?products.map(p=>`<tr data-pid="${esc(p.id)}" class="${quickProductDrafts.has(p.id)?'quickEdited':''}"><td>${!p.archived?`<label class="bulkPick"><input type="checkbox" class="bulkSelect" aria-label="تحديد ${esc(p.name)}" value="${esc(p.id)}"> تحديد</label>`:''}
    ${p.image?`<img class="productImageTiny" src="${esc(p.image)}" alt="">`:`<span style="font-size:23px">${esc(p.emoji)}</span>`}
    <b>${esc(p.name)}</b><span class="inlineWeight">${esc(p.weight)} ${esc(p.unit)}</span><small class="quickSaveState" role="status">${quickProductDrafts.has(p.id)?'تعديل غير محفوظ':''}</small><small class="productCode">${esc(p.id)}</small>
    ${!p.archived?inventoryStatus(p).map(v=>`<small class="stockWarning">${esc(v.name)}: ${v.empty?'نفدت':v.stock+' عبوات — كمية منخفضة'}</small>`).join(''):''}<small class="catalogStatus">${p.archived?'محذوف / قابل للاستعادة':p.enabled?'مفعّل':'مسودة / غير مفعّل'} · ${esc(data.categories.find(c=>c.id===p.cat)?.name||'')}${data.categories.some(c=>c.id===p.cat&&(c.archived||c.enabled===0))?' · مخفي بسبب القسم':''}</small></td>
    <td>${p.unit==='جم'?p.weight+' جم':'بوكس'}</td>
    <td><label class="mobileFieldLabel">سعر العبوة (ر.س)</label><input class="prodPrice" aria-label="سعر ${esc(p.name)}" type="number" step="0.01" min="0" value="${esc(quickProductValues(p).price)}" placeholder="بدون سعر" ${p.archived?'disabled':''}></td>
    <td><span class="mobileFieldLabel">متاح للبيع</span><input class="prodActive" aria-label="توفر ${esc(p.name)}" type="checkbox" ${quickProductValues(p).enabled?'checked':''} ${p.archived?'disabled':''}></td>
    <td><div class="productControl">${p.archived?'<button class="button secondary productRestore">استعادة</button>':`<button class="button secondary productSave" ${quickProductDrafts.has(p.id)?'':'disabled'}>حفظ السعر والتوفر</button><button type="button" class="textButton productDiscard" aria-label="إلغاء تعديل ${esc(p.name)}" ${quickProductDrafts.has(p.id)?'':'hidden'}>إلغاء التعديل</button><button class="button secondary productEdit">تعديل التفاصيل</button><details class="rowMore"><summary>المزيد</summary><button class="button outline productDuplicate">نسخ المنتج</button><button type="button" class="button outline productDelete">حذف المنتج</button></details>`}</div></td></tr>`).join(''):'<tr><td colspan="5">لا توجد منتجات تطابق التصفية.</td></tr>';
  document.querySelectorAll('#productsRows tr[data-pid]').forEach(updateQuickProductRow);updateQuickEditsBanner();
}

function drawProductDuplicateWarning(){
  const target=$('productDuplicateWarning');
  if(!target||!data)return;
  let weight;
  try{weight=weightValue($('editProductWeight').value,$('editProductUnit').value);}catch{target.hidden=true;target.textContent='';return;}
  const draft={id:editingId,name:$('editProductName').value,cat:$('editProductCat').value,weight,unit:$('editProductUnit').value==='بوكس'?'بوكس':'جم'};
  const matches=catalogDuplicateMatches(data.products||[],draft);
  target.hidden=!matches.length;
  target.textContent=matches.length?'تنبيه: يوجد منتج مشابه بنفس الاسم والقسم والوزن: '+matches.slice(0,3).map(p=>p.name+' ('+p.id+')'+(p.archived?' — مؤرشف':'')).join('، ')+(matches.length>3?'، وغيرها':'')+'. راجع الموجود أو استعد المؤرشف بدل إضافة نسخة. التنبيه لا يمنع الحفظ.':'';
}
function openProduct(id=null){
  if(id&&quickProductDrafts.has(id))return message('احفظ تعديل السعر والتوفر أو ألغِه من بطاقة المنتج قبل فتح التفاصيل.',true);
  const p=id?data.products.find(x=>x.id===id):{id:null,name:'',cat:data.categories.find(c=>!c.archived)?.id||'',weight:150,unit:'جم',price_halalas:null,description:'',emoji:'🥬',enabled:false,sort:data.products.length};if(!p)return;
  if(!id&&!p.cat)return message('أضف قسمًا أو استعد قسمًا محذوفًا قبل إضافة منتج.',true);
  $('editProductCat').innerHTML=data.categories.filter(c=>!c.archived||c.id===p.cat).map(c=>`<option value="${esc(c.id)}">${esc(c.name)}${c.archived?' — محذوف':c.enabled===0?' — مخفي':''}</option>`).join('');
  productCreationKey=null;createdInEditor=false;$('productDialogTitle').textContent=id?'تعديل المنتج':'إضافة منتج';$('archiveProduct').hidden=!id;
  editingId=id;editState.product=false;$('productSaveState').textContent='';
  $('productLivePreview').hidden=true;
  $('toggleProductPreview').setAttribute('aria-expanded','false');
  $('editProductCode').textContent=id?'رمز المنتج: '+p.id:'أدخل بيانات المنتج ثم احفظه كمسودة أو فعّل توفره بعد المراجعة.';
  $('editProductName').value=p.name;
  $('editProductCat').value=p.cat;
  const measure=weightEditor(p.weight,p.unit);
  $('editProductWeight').value=measure.value;
  $('editProductUnit').value=measure.unit;weightLimits($('editProductWeight'),measure.unit);
  $('editProductPrice').value=money(p.price_halalas);
  $('editProductDescription').value=p.description||'';$('suggestDescription').disabled=!!String(p.description||'').trim();
  $('editProductEmoji').value=p.emoji||'🥬';
  $('editProductEnabled').checked=!!p.enabled;
  $('editProductSort').value=p.sort;
  $('editFormMessage').classList.add('hidden');
  $('editProductImage').value='';
  $('editCurrentImage').innerHTML=p.image?`<img src="${esc(p.image)}" alt="الصورة الحالية"><span>الصورة الحالية — يمكنك اختيار صورة بديلة</span>`:'لا توجد صورة حالية';
  loadProductOptions(p);
  drawProductDuplicateWarning();
  $('saveProductDetails').textContent=id?'حفظ التعديلات':'حفظ المنتج';
  document.querySelectorAll('#productEditor .editorExtras').forEach(el=>el.open=false);
  $('productEditor').showModal();$('editProductName').focus();
}
function detailsBody(){
  const form=$('editProductForm');if(!form.reportValidity())throw Error('راجع الحقول المطلوبة');
  const optionsPart=optionsDirty?{options:collectOptions()}:{};
  return {...optionsPart,name:$('editProductName').value.trim(),cat:$('editProductCat').value,weight:weightValue($('editProductWeight').value,$('editProductUnit').value),unit:$('editProductUnit').value==='بوكس'?'بوكس':'جم',price_halalas:toHalalas($('editProductPrice').value),description:$('editProductDescription').value.trim(),emoji:$('editProductEmoji').value||'🥬',sort:Number($('editProductSort').value),enabled:$('editProductEnabled').checked};
}
async function saveProduct(){
  const body=detailsBody();if(body.enabled&&!body.price_halalas)throw Error('أدخل سعرًا معتمدًا قبل تفعيل البيع');
  const file=$('editProductImage').files[0];
  if(file && (file.size>3*1024*1024 || !['image/jpeg','image/png','image/webp'].includes(file.type)))throw Error('اختر JPG أو PNG أو WEBP بحد 3 ميجابايت');
  if(!editingId){
    if(!productCreationKey)productCreationKey=[...crypto.getRandomValues(new Uint8Array(16))].map(v=>v.toString(16).padStart(2,'0')).join('');
    const result=await call('/api/admin/products','POST',{...body,enabled:false,create_key:productCreationKey});
    editingId=result.id;createdInEditor=true;$('editProductCode').textContent='حُفظت مسودة '+editingId+'؛ يجري استكمال التفاصيل والصورة.';$('archiveProduct').hidden=false;
  }
  await call('/api/admin/products/'+encodeURIComponent(editingId),'PUT',{...body,enabled:createdInEditor?false:body.enabled});
  if(optionsDirty){optionsRevision++;optionsDirty=false;}
  if(file){
    const fd=new FormData();fd.append('image',file);
    const r=await fetch('/api/admin/products/'+encodeURIComponent(editingId)+'/image',{method:'POST',body:fd}).catch(()=>{throw Error('حُفظت بيانات المنتج، لكن تعذر رفع الصورة. أعد المحاولة لرفعها.');});
    let response;try{response=await r.json()}catch{response={}};
    if(!r.ok)throw Error((response.detail||'فشل رفع الصورة')+'؛ تم حفظ بيانات المنتج الأخرى');
  }
  if(createdInEditor&&body.enabled)await call('/api/admin/products/'+encodeURIComponent(editingId),'PUT',{enabled:true});
  editState.product=false;$('productSaveState').textContent='';$('productEditor').close();await refreshAfterSave('حُفظ المنتج');
}
function drawZones(){const cities=data.cities||data.zones.filter(z=>!z.district);$('zonesRows').innerHTML=cities.length?cities.map(z=>`<tr data-zid="${esc(z.id)}"><td><input class="zoneCity" aria-label="اسم المدينة" maxlength="80" value="${esc(z.city)}"></td><td><input class="zoneFee" aria-label="رسوم توصيل ${esc(z.city)}" type="number" min="0" step="0.01" value="${money(z.fee_halalas)}"></td><td><input class="zoneActive" aria-label="تفعيل ${esc(z.city)}" type="checkbox" ${z.enabled?'checked':''}></td><td><button class="button secondary zoneSave" type="button">حفظ</button></td></tr>`).join(''):'<tr><td colspan="4">لا توجد مدن مضافة. أضف مدينة وحدد رسومها.</td></tr>';}

const STATES={new:'جديد',accepted:'مقبول',preparing:'قيد التجهيز',delivering:'خرج للتوصيل',delivered:'تم التسليم',canceled:'ملغي'};
const PAYS={awaiting_payment:'بانتظار الدفع',awaiting_transfer:'بانتظار التحويل',awaiting_confirmation:'بانتظار تأكيد واتساب',paid:'مدفوع',test_paid:'اختبار دفع فقط',refunded:'مسترد',expired:'فاتورة منتهية',canceled:'ملغي',payment_setup_failed:'فشل إعداد الفاتورة'};
const NEXT_PROGRESS={new:['new','accepted','canceled'],accepted:['accepted','preparing','canceled'],preparing:['preparing','delivering','canceled'],delivering:['delivering','delivered','canceled'],delivered:['delivered'],canceled:['canceled']};
function orderItemsMarkup(raw){
  let lines;try{lines=JSON.parse(raw);}catch{return '<small class="stockWarning">تعذر قراءة أصناف الطلب؛ راجع بياناته قبل التجهيز.</small>';}
  if(!Array.isArray(lines)||!lines.length)return '<small class="stockWarning">أصناف الطلب غير مكتملة؛ راجع بياناته قبل التجهيز.</small>';
  return lines.map(x=>{
    if(!x||typeof x.name!=='string'||!Number.isInteger(x.weight)||x.weight<1||!Number.isInteger(x.quantity)||x.quantity<1||!Array.isArray(x.modifiers??[])||(x.modifiers??[]).some(m=>!m||typeof m.name!=='string'))return '<small class="stockWarning">صنف ببيانات غير مكتملة؛ راجع الطلب قبل التجهيز.</small>';
    return `${esc(x.name)} · ${esc(formatWeight(x.weight,x.unit))}${x.variant_id&&x.variant_id!=='default'?' · '+esc(x.variant_name):''}${x.modifiers?.length?' · '+x.modifiers.map(m=>esc(m.name)).join('، '):''} × ${x.quantity}`;
  }).join('<br>');
}
function orderTransferMarkup(raw){
  if(!raw||raw==='{}')return '';
  let account;try{account=JSON.parse(raw);}catch{}
  if(!account||typeof account.name!=='string'||typeof account.reference!=='string')return '<small class="stockWarning">تعذر قراءة حساب التحويل المحفوظ؛ راجع الطلب قبل تأكيد التحصيل.</small>';
  return `<small class="miniLine">حساب التحويل: ${esc(account.name)} · ${esc(account.reference)}</small>`;
}
const preparationExcluded=new Set();
const orderActionsPending=new Set(),orderNoteDrafts=new Map();
function orderNoteValue(id){return orderNoteDrafts.get(id)||'';}
function updateOrderDraftBanner(){
  const el=$('orderDraftBanner');el.hidden=!orderNoteDrafts.size;
  $('orderDraftCount').textContent='ملاحظات غير محفوظة على '+orderNoteDrafts.size+' طلب';
  $('discardOrderNotes').disabled=orderActionsPending.size>0;
}
function trackOrderNote(tr){
  const id=tr.dataset.oid;if(orderActionsPending.has(id))return;
  const text=(tr.querySelector('.orderNote')||tr.querySelector('.collectionNote')).value;
  if(text.trim())orderNoteDrafts.set(id,text);else orderNoteDrafts.delete(id);
  tr.querySelector('.orderNoteState').textContent=orderNoteDrafts.has(id)?'ملاحظة غير محفوظة':'';
  updateOrderDraftBanner();
}
function discardOrderNotes(){
  if(orderActionsPending.size||!canDiscardChanges(orderNoteDrafts.size>0,confirm))return;
  orderNoteDrafts.clear();drawOrders();
}
function setOrderBusy(tr,busy){
  tr.querySelectorAll('input,select,button').forEach(el=>el.disabled=busy);
  const closed=['canceled','delivered'].includes(data.orders.find(o=>o.id===tr.dataset.oid)?.fulfilment_status);
  const save=tr.querySelector('.orderSave');if(save)save.disabled=busy||closed;
  const preparation=tr.querySelector('.includePreparation');if(preparation)preparation.disabled=busy||closed;
  if(closed)tr.querySelectorAll('.orderNote,.fulfilment').forEach(el=>el.disabled=true);
}
async function saveOrderRow(tr){
  const id=tr.dataset.oid;if(orderActionsPending.has(id))return;
  const verify_bank_transfer=!!tr.querySelector('.bankVerified')?.checked;
  const confirm_collection=!!tr.querySelector('.manualVerified')?.checked;
  const note=tr.querySelector('.orderNote').value.trim(),fulfilment=tr.querySelector('.fulfilment').value;
  try{
    if(confirm_collection&&note.length<5)throw Error('اكتب كيف تأكدت من استلام المبلغ قبل تأكيد التحصيل');
    if(verify_bank_transfer&&!confirm('هل تحققت من وصول المبلغ إلى الحساب البنكي أو المحفظة؟'))return;
    if(confirm_collection&&!confirm('هل استلمت المبلغ فعلًا؟ الضغط سيُسجل التحصيل يدويًا.'))return;
    if(fulfilment==='canceled'&&!confirm('هل تريد إلغاء الطلب؟'))return;
    orderActionsPending.add(id);setOrderBusy(tr,true);updateOrderDraftBanner();
    await call('/api/admin/orders/'+encodeURIComponent(id),'PUT',{fulfilment,verify_bank_transfer,confirm_collection,note});
    orderNoteDrafts.delete(id);updateOrderDraftBanner();
    await refreshAfterSave('تم تحديث الطلب وحفظ الأحداث في السجل');
  }catch(e){message(e.message,true);}
  finally{orderActionsPending.delete(id);updateOrderDraftBanner();setOrderBusy(tr,false);document.querySelectorAll('#ordersRows tr[data-oid]').forEach(row=>{if(row.dataset.oid===id)setOrderBusy(row,false);});}
}
function manualOrderMarkup(o){
  const closed=['delivered','canceled'].includes(o.fulfilment_status);
  const pending=o.method==='bank'?o.payment_status==='awaiting_transfer':o.payment_status==='awaiting_confirmation';
  const canCollect=o.fulfilment_status!=='canceled'&&pending;
  const paymentLabel=pending?'لم يُؤكد التحصيل':PAYS[o.payment_status]||'حالة التحصيل غير متاحة';
  const phone=String(o.phone||'').replace(/[^0-9]/g,'').replace(/^05/,'9665');
  const contact=/^9665[0-9]{8}$/.test(phone)?`<a class="button primary" target="_blank" rel="noopener noreferrer" href="https://wa.me/${phone}?text=${encodeURIComponent('مرحبًا، بخصوص طلبك من ليف ريف رقم '+o.id)}">تواصل واتساب</a>`:'';
  const collection=canCollect?`<details class="manualCollectionDetails" ${orderNoteDrafts.has(o.id)?'open':''}><summary>تسجيل استلام المبلغ</summary><p class="micro">أكد فقط بعد التحقق من استلام كامل الإجمالي: ${money(o.total)} ر.س. إنهاء الطلب وحده لا يسجّل التحصيل.</p><label for="collection-note-${esc(o.id)}">كيف تحققت من استلام المبلغ؟</label><input id="collection-note-${esc(o.id)}" class="collectionNote" minlength="5" maxlength="250" value="${esc(orderNoteValue(o.id))}" placeholder="مثل: تحويل مطابق في كشف الحساب أو استلام نقدي"><button type="button" class="button outline confirmManualCollection">تأكيد استلام كامل المبلغ</button></details>`:'';
  return `<tr data-oid="${esc(o.id)}"><td class="orderCardCell"><details class="orderCard"><summary><span class="orderCardIdentity"><strong>#${esc(o.id)}</strong><small>${esc(o.customer)}</small></span><span class="orderCardTotal"><strong>${money(o.total)} ر.س</strong><small>${closed?(o.fulfilment_status==='delivered'?'مكتمل':'ملغي'):'طلب مفتوح'}</small></span><span class="statusPill ${o.payment_status==='paid'?'settled':pending?'pending':''}">${esc(paymentLabel)}</span><small class="orderNoteState">${orderNoteDrafts.has(o.id)?'ملاحظة غير محفوظة':''}</small><span class="orderCardPrompt">عرض التفاصيل</span></summary><div class="orderCardBody"><p class="micro">${esc(String(o.created||'').slice(0,16).replace('T',' '))}</p><section><h3>العميل والتوصيل</h3><p dir="ltr" class="orderPhone">${esc(o.phone)}</p><p>${esc(o.city||o.district||'')}</p><p>${esc(o.address||'العنوان يُنسّق عبر واتساب')}</p>${o.notes?`<p class="orderCustomerNote">${esc(o.notes)}</p>`:''}</section><section><h3>طلب العميل</h3><div>${orderItemsMarkup(o.items_json)}</div><p>المنتجات: ${money(o.subtotal)} ر.س · التوصيل: ${money(o.shipping)} ر.س</p>${o.discount?`<p class="couponSaving">الكود ${esc(o.discount.code)} · ${o.discount.kind==='free_shipping'?'توصيل مجاني':'خصم المنتجات'}: ${money(o.discount.discount_halalas+o.discount.shipping_discount_halalas)} ر.س</p>`:''}<strong>الإجمالي: ${money(o.total)} ر.س</strong>${orderTransferMarkup(o.transfer_account_json)}</section>${collection}<label class="inlineOption"><input type="checkbox" class="includePreparation" ${!preparationExcluded.has(o.id)?'checked':''} ${closed?'disabled':''}> ضمن كشف التجهيز</label><div class="orderButtons">${contact}${!closed?'<button type="button" class="button outline completeManualOrder">إنهاء الطلب</button>':''}${!closed&&!['paid','test_paid'].includes(o.payment_status)?'<button type="button" class="textButton cancelManualOrder">إلغاء الطلب</button>':''}<button type="button" class="button outline orderHistory">سجل الطلب</button></div>${!closed?'<p class="micro">بعد تسليم الطلب، اضغط «إنهاء الطلب» لإزالته من الطلبات المفتوحة. التحصيل يُؤكد بصورة مستقلة.</p>':''}</div></details></td></tr>`;
}
async function confirmManualCollection(tr){
  const id=tr.dataset.oid;if(orderActionsPending.has(id))return;
  const input=tr.querySelector('.collectionNote'),note=input?.value.trim()||'';
  if(note.length<5){message('اكتب كيف تحققت من استلام كامل المبلغ',true);input?.focus();return;}
  const order=data.orders.find(o=>o.id===id);if(!order)return;
  if(!confirm('هل تحققت من استلام كامل مبلغ الطلب: '+money(order.total)+' ر.س؟ سيُحفظ التأكيد في سجل الطلب.'))return;
  orderActionsPending.add(id);setOrderBusy(tr,true);updateOrderDraftBanner();
  try{
    await call('/api/admin/orders/'+encodeURIComponent(id)+'/confirm-collection','POST',{note});
    orderNoteDrafts.delete(id);updateOrderDraftBanner();
    await refreshAfterSave('تم تأكيد التحصيل وحفظه في سجل الطلب');
  }catch(e){message(e.message,true);}
  finally{orderActionsPending.delete(id);updateOrderDraftBanner();setOrderBusy(tr,false);document.querySelectorAll('#ordersRows tr[data-oid]').forEach(row=>{if(row.dataset.oid===id)setOrderBusy(row,false);});}
}
async function finishManualOrder(tr,cancel=false){
  const id=tr.dataset.oid;if(orderActionsPending.has(id))return;
  if(!confirm(cancel?'إلغاء هذا الطلب؟':'هل تم تسليم الطلب؟'))return;
  orderActionsPending.add(id);setOrderBusy(tr,true);
  try{
    const url='/api/admin/orders/'+encodeURIComponent(id);
    if(cancel)await call(url,'PUT',{fulfilment:'canceled'});
    else await call(url+'/complete-manual','POST');
    if(cancel){orderNoteDrafts.delete(id);updateOrderDraftBanner();}
    await refreshAfterSave(cancel?'أُلغي الطلب':'تم إنهاء الطلب');
  }catch(e){message(e.message,true);}
  finally{orderActionsPending.delete(id);setOrderBusy(tr,false);document.querySelectorAll('#ordersRows tr[data-oid]').forEach(row=>{if(row.dataset.oid===id)setOrderBusy(row,false);});}
}
function drawOrders(){
  const q=$('orderSearch').value.trim().toLocaleLowerCase('ar');
  const filter=$('orderFilter').value, payment=$('orderPaymentFilter').value;
  const orders=data.orders.filter(o=>{
    const matches=!q||[o.id,o.customer,o.district,o.city,o.phone].some(x=>String(x||'').toLocaleLowerCase('ar').includes(q));
    const payMatch=payment==='all'||(payment==='review'?orderNeedsReview(o):payment==='pending'?['awaiting_payment','awaiting_transfer','awaiting_confirmation'].includes(o.payment_status):payment==='other'?!['paid','test_paid','awaiting_payment','awaiting_transfer','awaiting_confirmation'].includes(o.payment_status):o.payment_status===payment);
    return matches&&(filter==='all'||o.fulfilment_status===filter)&&payMatch;
  });
  $('orderCount').textContent=`عرض ${orders.length} من ${data.orders.length} طلب (آخر 250 طلبًا)`;
  $('ordersRows').innerHTML=orders.length?orders.map(o=>{
    if(['whatsapp','bank'].includes(o.method))return manualOrderMarkup(o);
    const payPending=['awaiting_transfer','awaiting_confirmation','awaiting_payment'].includes(o.payment_status);
    const open=!['canceled','delivered'].includes(o.fulfilment_status);
    const options=(NEXT_PROGRESS[o.fulfilment_status]||[o.fulfilment_status]).map(id=>`<option value="${id}" ${o.fulfilment_status===id?'selected':''}>${STATES[id]}</option>`).join('');
    const check=o.method==='bank'&&o.payment_status==='awaiting_transfer'&&open?'<label class="orderAction"><input type="checkbox" class="bankVerified"> وصل مبلغ التحويل</label>':o.method==='whatsapp'&&o.payment_status==='awaiting_confirmation'&&open?'<label class="orderAction"><input type="checkbox" class="manualVerified"> تم تحصيل مبلغ طلب واتساب فعليًا</label>':'';
    return `<tr data-oid="${esc(o.id)}"><td class="orderCardCell"><details class="orderCard"><summary><span class="orderCardIdentity"><strong>#${esc(o.id)}</strong><small>${esc(o.customer)}</small></span><span class="orderCardTotal"><strong>${money(o.total)} ر.س</strong><small>${esc(STATES[o.fulfilment_status]||o.fulfilment_status)}</small></span><span class="statusPill ${o.payment_status==='paid'?'settled':payPending?'pending':o.payment_status==='test_paid'?'test':''}">${esc(PAYS[o.payment_status]||o.payment_status)}</span>${orderNeedsReview(o)?'<small class="stockWarning">يحتاج مراجعة</small>':''}<small class="orderNoteState">${orderNoteDrafts.has(o.id)?'ملاحظة غير محفوظة':''}</small><span class="orderCardPrompt">تفاصيل الطلب والإجراءات</span></summary>
    <div class="orderCardBody"><p class="micro">${esc(String(o.created||'').slice(0,16).replace('T',' '))}</p>
    <section><h3>التوصيل والعميل</h3><p dir="ltr" class="orderPhone">${esc(o.phone)}</p><p>${esc(o.city||'')} — ${esc(o.district)}</p><p>${esc(o.address)}</p>${o.notes?`<p class="orderCustomerNote">ملاحظة العميل: ${esc(o.notes)}</p>`:''}</section>
    <section><h3>أصناف الطلب</h3><div>${orderItemsMarkup(o.items_json)}</div><p class="micro">${o.discount?`الكود ${esc(o.discount.code)} · الخصم ${money(o.discount.discount_halalas+o.discount.shipping_discount_halalas)} ر.س · `:''}التوصيل: ${money(o.shipping)} ر.س · الإجمالي: ${money(o.total)} ر.س</p></section>
    <section><h3>الدفع</h3><p>${esc(PAYS[o.payment_status]||o.payment_status)}</p>${orderTransferMarkup(o.transfer_account_json)}${check}${orderNeedsReview(o)?'<p class="micro">راجع الدفع؛ الحجز لم يُحرّر.</p>':''}${o.review_due_at?`<p class="micro">موعد المراجعة: ${esc(new Date(o.review_due_at).toLocaleString('ar-SA'))}</p>`:''}</section>
    <section><h3>تحديث الطلب</h3><label>حالة التجهيز<select class="fulfilment" aria-label="حالة تجهيز الطلب ${esc(o.id)}">${options}</select></label><input class="orderNote" aria-label="ملاحظة الطلب ${esc(o.id)}" maxlength="250" placeholder="ملاحظة للتجهيز أو التحصيل" value="${esc(orderNoteValue(o.id))}" ${!open?'disabled':''}><div class="orderButtons"><button type="button" class="button primary orderSave" ${!open?'disabled':''}>حفظ التحديث</button>${o.method==='moyasar'&&o.invoice_id?'<button type="button" class="button outline checkOrderPayment">فحص الدفع</button>':''}<button class="button outline orderHistory" type="button">سجل الطلب</button></div></section></div></details></td></tr>`;
  }).join(''):'<tr><td>لا توجد طلبات مطابقة.</td></tr>';
  document.querySelectorAll('#ordersRows tr[data-oid]').forEach(tr=>{if(orderActionsPending.has(tr.dataset.oid))setOrderBusy(tr,true);});updateOrderDraftBanner();
}
async function openOrderHistory(id){
  const result=await call('/api/admin/orders/'+encodeURIComponent(id)+'/history');
  const notificationStates={queued:'في الانتظار',retry:'محاولة مؤجلة',sending:'جارٍ الإرسال',accepted:'قبله مزود واتساب',unknown:'نتيجة غير مؤكدة — تحتاج مراجعة',failed:'تعذر الإرسال',skipped:'تُرك لأن الطلب مغلق'};
  const labels={coupon_applied:'تطبيق كود خصم',owner_whatsapp_notification:'إشعار واتساب للمتجر',order_created:'إنشاء الطلب',invoice_created:'إنشاء فاتورة الدفع',payment_setup_failed:'تعذر إنشاء الفاتورة',provider_payment:'تحديث من مزود الدفع',bank_transfer_verified:'تحقق من وصول تحويل',manual_collection_verified:'تحصيل يدوي مؤكّد',fulfilment_changed:'تغيير حالة التجهيز',admin_note:'ملاحظة إدارية'};
  $('historyTitle').textContent='سجل الطلب #'+id;
  $('orderHistoryContent').innerHTML=result.events.length?result.events.map(e=>`<div class="historyEvent"><small>${esc(e.created.slice(0,19).replace('T',' '))}</small><strong>${esc(labels[e.event_type]||e.event_type)}</strong><div>${e.event_type==='coupon_applied'?'خصم محفوظ مع الطلب':esc(e.event_type==='owner_whatsapp_notification'?(notificationStates[e.previous]||''):e.previous)} ${e.event_type!=='coupon_applied'&&e.current&&e.current!==e.previous?'← '+esc(e.event_type==='owner_whatsapp_notification'?(notificationStates[e.current]||'تحتاج مراجعة'):e.current):''}</div>${e.note&&e.event_type!=='owner_whatsapp_notification'?`<p>${esc(e.event_type==='coupon_applied'?couponEventSummary(e.note):e.note)}</p>`:''}</div>`).join(''):'لا يوجد سجل تاريخي للطلب.';
  $('orderHistoryDialog').showModal();
}

function drawAudit(){
  const labels={coupon_created:'إضافة كود خصم',coupon_updated:'تعديل كود خصم',product_updated:'تعديل منتج',product_created:'إضافة منتج',product_archived:'أرشفة',product_restored:'استعادة',product_image_updated:'تحديث الصورة',category_updated:'تعديل قسم',category_created:'إضافة قسم',category_archived:'حذف قسم',category_restored:'استعادة قسم',transfer_account_created:'إضافة حساب تحويل',transfer_account_updated:'تعديل حساب تحويل'};
  $('auditRows').innerHTML=(data.audit||[]).map(a=>{
    let before={},after={};try{before=JSON.parse(a.before_json||'{}');after=JSON.parse(a.after_json||'{}')}catch{}
    let change='';if(before.price_halalas!==after.price_halalas&&(before.price_halalas!==undefined||after.price_halalas!==undefined))change=`السعر: ${before.price_halalas==null?'—':money(before.price_halalas)+' ر.س'} ← ${after.price_halalas==null?'—':money(after.price_halalas)+' ر.س'}`;
    else if(a.action.startsWith('coupon_'))change='الكود '+after.code+' · '+(after.kind==='free_shipping'?'توصيل مجاني':'خصم '+after.percent+'٪')+' · '+(after.enabled?'مفعّل':'معطّل');
    else if(a.action==='category_updated')change=`الاسم: ${after.name} • الترتيب: ${before.sort} ← ${after.sort} • الظهور: ${after.enabled?'ظاهر':'مخفي'}`;
    else if(a.action==='category_archived'||a.action==='category_restored')change=a.action==='category_archived'?'إخفاء القسم ومنتجاته مع الاحتفاظ بها':'استعادة القسم مخفيًا';
    else if(before.name!==after.name&&after.name)change=`الاسم: ${before.name||'—'} ← ${after.name}`;
    else if(before.options_json!==after.options_json)change='تحديث العبوات أو التجهيز أو الكميات';
    else if(after.image)change='تم حفظ صورة جديدة';
    else if(after.archived!==undefined)change=after.archived?'إخفاء المنتج من الكتالوج':'إعادة المنتج غير مفعّل';
    else change='تعديل بيانات المنتج';
    return `<tr><td>${esc(a.created.slice(0,16).replace('T',' '))}</td><td>${esc(labels[a.action]||a.action)}</td><td>${esc(a.target)}</td><td>${esc(change)}</td></tr>`;
  }).join('')||'<tr><td colspan="4">لا توجد تغييرات مسجلة بعد.</td></tr>';
}
const footerSettings=['about','about_title','order_title','order_steps','tiktok_url','instagram_url','snapchat_url']
  .map(field=>'storefront_'+field);
function drawConfig(){const content=catalogContentSummary(data.categories||[],data.products||[]);$('contentReadiness').textContent=content.missingDescriptions+' منتجات تحتاج وصفًا · '+content.missingPhotos+' تحتاج صورة · '+content.emptyCategories+' أقسام ظاهرة فارغة'+(content.duplicateProducts?' · '+content.duplicateProducts+' نسخ منتجات محتملة التكرار':'');const c=data.config;for(const key of ['storefront_delivery_policy','storefront_returns_policy','shipping_note'])if($('cfg-'+key))$('cfg-'+key).value=c[key]||'';for(const key of footerSettings)$('cfg-'+key).value=c[key]||'';if($('featuredProductChoices')){let selected=[];try{selected=JSON.parse(c.storefront_featured_ids||'[]');}catch{}$('featuredProductChoices').innerHTML=(data.products||[]).filter(p=>!p.archived).map(p=>`<label class="inlineOption"><input type="checkbox" name="featuredProduct" id="cfg-featured-${esc(p.id)}" value="${esc(p.id)}" ${selected.includes(p.id)?'checked':''}> ${esc(p.name)}</label>`).join('');}for(const [key,fallback] of Object.entries({storefront_headline:'خضار مقطّعة، جاهزة للطبخ',storefront_subtitle:'وفّر وقت التقطيع.',storefront_footnote:'الصور توضيحية · تعليمات الحفظ على العبوة',storefront_promo_title:'',storefront_promo_text:''}))$('cfg-'+key).value=c[key]||fallback;$('cfg-storefront_promo_enabled').checked=c.storefront_promo_enabled==='1';$('storefrontCopyPreview').hidden=true;$('cfg-announcement_text').value=c.announcement_text||'';$('cfg-announcement_enabled').checked=c.announcement_enabled==='1';$('cfg-reviewMinutes').value=Number(c.pending_review_minutes)||0;['whatsapp'].forEach(k=>$('cfg-'+k).value=c[k]||'');$('cfg-minimum').value=money(Number(c.minimum_halalas)||0);['shop_active','whatsapp_active','bank_active','moyasar_active'].forEach(k=>$('cfg-'+k).checked=c[k]==='1');
  $('cfg-shop_active').disabled=!data.launch_gate_open;
  $('launchGateNote').textContent=data.launch_gate_open?'بوابة استقبال الطلبات متاحة تقنيًا، لكن لا تفتح المتجر قبل اعتماد الأسعار والتوصيل والدفع.':'استقبال الطلبات مقفل من إعدادات الخادم. تبقى لوحة الإدارة قابلة للتجربة وإدخال الأسعار دون بيع فعلي.';
}
function panelFromHash(hash){const name=String(hash||'').replace(/^#admin\//,'');return ['home','orders','products','settings','shipping','audit'].includes(name)?name:'home';}
function writePanelLocation(name,push){try{const hash='#admin/'+name;if(location.hash!==hash)history[push?'pushState':'replaceState'](null,'',hash);}catch{}}
function goPanel(name,push=true){
  if(!['home','orders','products','settings','shipping','audit'].includes(name))return false;
  if(name!=='settings'&&editState.settings){if(!canDiscardChanges(true,confirm))return false;editState.settings=false;drawConfig();$('settingsSaveState').textContent='';}
  const top=['shipping','audit'].includes(name)?'settings':name;
  document.querySelectorAll('#tabs button').forEach(el=>{const active=el.dataset.panel===top;el.classList.toggle('selected',active);if(active)el.setAttribute('aria-current','page');else el.removeAttribute('aria-current');});
  document.querySelectorAll('.adminPanel').forEach(el=>el.classList.toggle('hidden',el.id!=='panel-'+name));
  document.querySelector('#panel-'+name+' h2')?.setAttribute('tabindex','-1');
  document.querySelector('#panel-'+name+' h2')?.focus();
  activeAdminPanel=name;writePanelLocation(name,push);return true;
}
function restoreAdminRoute(){
  if(!data)return;
  const name=panelFromHash(location.hash);
  if(name===activeAdminPanel)return;
  if(document.querySelector('dialog[open]')||!goPanel(name,false))writePanelLocation(activeAdminPanel,false);
}
window.addEventListener('popstate',restoreAdminRoute);
window.addEventListener('hashchange',restoreAdminRoute);
$('tabs').addEventListener('click',e=>{const b=e.target.closest('[data-panel]');if(b)goPanel(b.dataset.panel);});
document.addEventListener('click',e=>{const b=e.target.closest('[data-go]');if(b)goPanel(b.dataset.go);});
function recentOrdersMarkup(orders){
  const recent=[...orders].sort((a,b)=>(Date.parse(b.created)||0)-(Date.parse(a.created)||0)).slice(0,5);
  return recent.length?recent.map(o=>`<button type="button" class="recentOrder" data-home-order="${esc(o.id)}" aria-label="فتح الطلب ${esc(o.id)}"><span><strong>#${esc(o.id)}</strong><small>${esc(o.customer)}${o.district?' · '+esc(o.district):''}</small></span><span class="recentOrderMeta"><strong>${money(o.total)} ر.س</strong><small>${esc(STATES[o.fulfilment_status]||o.fulfilment_status)}</small></span></button>`).join(''):'<div class="homeEmpty"><span aria-hidden="true">☷</span><strong>لا توجد طلبات بعد</strong><p>تظهر الطلبات الجديدة هنا عند وصولها.</p></div>';
}
function drawHome(){
  const open=data.orders.filter(o=>!['delivered','canceled'].includes(o.fulfilment_status));
  const cards=[['طلبات جديدة',open.filter(o=>o.fulfilment_status==='new').length],['طلبات مفتوحة',open.length]];
  $('operationSummary').innerHTML=cards.map(([label,n])=>`<button data-go="orders" class="metricCard"><span>${label}</span><strong>${n}</strong></button>`).join('');
  $('recentOrders').innerHTML=recentOrdersMarkup(data.orders);
}
$('recentOrders').addEventListener('click',e=>{const b=e.target.closest('[data-home-order]');if(!b)return;$('orderSearch').value=b.dataset.homeOrder;$('orderFilter').value='all';$('orderPaymentFilter').value='all';drawOrders();$('ordersRows').querySelector('.orderCard')?.setAttribute('open','');goPanel('orders');});

$('categoryFilter').addEventListener('change',drawProducts);
$('newProductShortcut').onclick=()=>openProduct();
$('addCategory').onclick=()=>openCategoryEditor();
$('productSearch').addEventListener('input',()=>drawProducts());
$('productFilter').addEventListener('change',()=>drawProducts());
$('productsRows').addEventListener('click',async e=>{
  const tr=e.target.closest('tr[data-pid]');if(!tr)return;
  const id=tr.dataset.pid;
  if(e.target.closest('.productDiscard'))return discardQuickProduct(id);
  if(e.target.closest('.productSave'))return saveQuickProduct(tr);
  if(quickProductSaving.has(id))return;
  if(e.target.closest('.productEdit'))return openProduct(id);
  if(e.target.closest('.productDelete'))return deleteProduct(id,e.target.closest('button'));
  if(e.target.closest('.productDuplicate')&&quickProductDrafts.has(id))return message('احفظ تعديل المنتج أو ألغِه قبل نسخه.',true);
  try{
    if(e.target.closest('.productDuplicate')){const b=e.target.closest('button');b.disabled=true;try{const result=await call('/api/admin/products/'+encodeURIComponent(id)+'/duplicate','POST');await reload();openProduct(result.id);message('نُسخت البيانات الأساسية والصورة كمسودة؛ راجع السعر وأضف الخيارات والكميات بصورة مستقلة');}finally{b.disabled=false;}return;}
    if(e.target.closest('.productRestore')){
      if(!confirm('استعادة المنتج بوضع غير متاح للبيع؟'))return;
      await call('/api/admin/products/'+encodeURIComponent(id)+'/restore','POST');message('تمت استعادة المنتج');await reload();return;
    }
  }catch(ex){message(ex.message,true);}
});
$('saveProductDetails').addEventListener('click',async()=>{const b=$('saveProductDetails');if(b.disabled)return;b.disabled=true;try{await saveProduct()}catch(ex){editError(ex.message)}finally{b.disabled=false;}});
async function deleteProduct(id,button){
 if(!id||button?.disabled)return;
 if(quickProductSaving.has(id))return;
 if(!confirm('حذف المنتج وإخفاؤه عن العميل؟ يمكنك استعادته من قائمة المحذوفة. تبقى الطلبات السابقة محفوظة.'))return;
 quickProductSaving.add(id);if(button)button.disabled=true;
 try{await call('/api/admin/products/'+encodeURIComponent(id)+'/archive','POST');quickProductDrafts.delete(id);if(editingId===id){$('productEditor').close();editState.product=false;}await refreshAfterSave('تم حذف المنتج؛ يمكنك استعادته من قائمة المحذوفة.');}
 catch(e){message(e.message,true);}
 finally{quickProductSaving.delete(id);if(button)button.disabled=false;}
}
$('archiveProduct').addEventListener('click',()=>deleteProduct(editingId,$('archiveProduct')));

$('addZone').addEventListener('click',async()=>{const b=$('addZone');if(b.disabled)return;b.disabled=true;try{await call('/api/admin/cities','POST',{city:$('newCity').value.trim(),fee_halalas:toHalalas($('newFee').value,true),enabled:true});$('newCity').value='';$('newFee').value='';await refreshAfterSave('تمت إضافة المدينة');}catch(e){message(e.message,true)}finally{b.disabled=false}});
$('zonesRows').addEventListener('click',async e=>{const b=e.target.closest('.zoneSave');if(!b||b.disabled)return;const tr=b.closest('tr');b.disabled=true;try{await call('/api/admin/cities/'+tr.dataset.zid,'PUT',{city:tr.querySelector('.zoneCity').value.trim(),fee_halalas:toHalalas(tr.querySelector('.zoneFee').value,true),enabled:tr.querySelector('.zoneActive').checked});await refreshAfterSave('تم حفظ المدينة');}catch(ex){message(ex.message,true)}finally{b.disabled=false}});
['orderSearch','orderFilter','orderPaymentFilter'].forEach(id=>$(id).addEventListener(id==='orderSearch'?'input':'change',drawOrders));
$('closeOrderHistory').addEventListener('click',()=>$('orderHistoryDialog').close());
$('ordersRows').addEventListener('click',async e=>{
  const tr=e.target.closest('tr[data-oid]');if(!tr)return;
  if(orderActionsPending.has(tr.dataset.oid))return;
  try{
    if(e.target.closest('.checkOrderPayment')){orderActionsPending.add(tr.dataset.oid);setOrderBusy(tr,true);try{const result=await call('/api/admin/orders/'+encodeURIComponent(tr.dataset.oid)+'/check-payment','POST');await refreshAfterSave(result.message);}finally{orderActionsPending.delete(tr.dataset.oid);setOrderBusy(tr,false);document.querySelectorAll('#ordersRows tr[data-oid]').forEach(row=>{if(row.dataset.oid===tr.dataset.oid)setOrderBusy(row,false);});}return;}
    if(e.target.closest('.confirmManualCollection')){await confirmManualCollection(tr);return;}
    if(e.target.closest('.completeManualOrder')){await finishManualOrder(tr);return;}
    if(e.target.closest('.cancelManualOrder')){await finishManualOrder(tr,true);return;}
    if(e.target.closest('.orderHistory')){await openOrderHistory(tr.dataset.oid);return;}
    if(!e.target.closest('.orderSave'))return;
    await saveOrderRow(tr);
  }catch(ex){message(ex.message,true);}
});
$('previewStorefrontCopy').addEventListener('click',()=>{
  const title=$('cfg-storefront_headline').value.trim()||'خضار مقطّعة، جاهزة للطبخ';
  const subtitle=$('cfg-storefront_subtitle').value.trim()||'وفّر وقت التقطيع.';
  const footnote=$('cfg-storefront_footnote').value.trim()||'الصور توضيحية · تعليمات الحفظ على العبوة';
  const promoTitle=$('cfg-storefront_promo_title').value.trim();
  const promoText=$('cfg-storefront_promo_text').value.trim();
  const promoEnabled=$('cfg-storefront_promo_enabled').checked&&!!promoTitle;
  $('storefrontCopyPreview').textContent=title+' — '+subtitle+(promoEnabled?' | العرض: '+promoTitle+(promoText?' — '+promoText:''):'')+' | '+footnote;
  $('storefrontCopyPreview').hidden=false;
});
$('saveSettings').addEventListener('click',async()=>{const b=$('saveSettings');if(b.disabled)return;if($('cfg-shop_active').checked&&!confirm('تفعيل المتجر سيتيح استقبال الطلبات الحقيقية وفق الأسعار والتوصيل اللذين ضبطتهما. هل تأكدت من البيانات؟'))return;
  b.disabled=true;try{const featured=[...document.querySelectorAll('input[name=featuredProduct]:checked')].map(x=>x.value);if(featured.length>6)throw Error('اختر ستة منتجات مميزة كحد أقصى');const body={storefront_delivery_policy:$('cfg-storefront_delivery_policy').value.trim(),storefront_returns_policy:$('cfg-storefront_returns_policy').value.trim(),shipping_note:$('cfg-shipping_note').value.trim(),storefront_featured_ids:featured,storefront_headline:$('cfg-storefront_headline').value.trim(),storefront_subtitle:$('cfg-storefront_subtitle').value.trim(),storefront_footnote:$('cfg-storefront_footnote').value.trim(),storefront_promo_title:$('cfg-storefront_promo_title').value.trim(),storefront_promo_text:$('cfg-storefront_promo_text').value.trim(),storefront_promo_enabled:$('cfg-storefront_promo_enabled').checked,announcement_text:$('cfg-announcement_text').value.trim(),announcement_enabled:$('cfg-announcement_enabled').checked,shop_active:$('cfg-shop_active').checked,whatsapp:$('cfg-whatsapp').value.trim(),whatsapp_active:$('cfg-whatsapp_active').checked,bank_active:$('cfg-bank_active').checked,moyasar_active:$('cfg-moyasar_active').checked,minimum_halalas:toHalalas($('cfg-minimum').value,true),pending_review_minutes:Number($('cfg-reviewMinutes').value)};
    for(const key of footerSettings)body[key]=$('cfg-'+key).value.trim();
    await call('/api/admin/config','PUT',body);editState.settings=false;$('settingsSaveState').textContent='';await refreshAfterSave('حُفظت الإعدادات');
  }catch(ex){message(ex.message,true)}finally{b.disabled=false;}
});
reload().then(()=>goPanel(panelFromHash(location.hash),false)).catch(e=>message('تعذر تحميل لوحة الإدارة: '+e.message,true));

const categoryActionsPending=new Set();
function categoryMarkup(c,products){
  const count=products.filter(p=>p.cat===c.id&&!p.archived).length;
  const hidden=c.enabled===0,archived=!!c.archived,busy=categoryActionsPending.has(c.id);
  return `<div class="categoryItem" data-cid="${esc(c.id)}"><div><strong>${c.emoji?esc(c.emoji)+' ':''}${esc(c.name)}</strong>${c.description?`<p class="micro">${esc(c.description)}</p>`:''}<small>${count} منتج · ترتيب ${Number(c.sort)||0}</small><span class="categoryState ${hidden||archived?'isHidden':''}">${archived?'محذوف':hidden?'مخفي':'ظاهر للعميل'}</span></div><div class="categoryActions">${archived?`<button type="button" class="button outline categoryRestoreButton" aria-label="استعادة قسم ${esc(c.name)}" ${busy?'disabled':''}>استعادة</button>`:`<button type="button" class="button outline categoryEditButton" data-cid="${esc(c.id)}" aria-label="تعديل قسم ${esc(c.name)}" ${busy?'disabled':''}>تعديل</button><button type="button" class="button secondary categoryVisibilityButton" aria-label="${hidden?'إظهار':'إخفاء'} قسم ${esc(c.name)}" ${busy?'disabled':''}>${hidden?'إظهار':'إخفاء'}</button><button type="button" class="textButton categoryArchiveButton" aria-label="حذف قسم ${esc(c.name)}" ${busy?'disabled':''}>حذف</button>`}</div></div>`;
}
function drawCategories(){
  const archived=$('categoryView').value==='archived';
  const categories=data.categories.filter(c=>!!c.archived===archived);
  $('categoryRows').innerHTML=categories.map(c=>categoryMarkup(c,data.products)).join('')||`<p class="micro">${archived?'لا توجد أقسام محذوفة.':'لا توجد أقسام. أضف قسمًا جديدًا.'}</p>`;
}
async function categoryAction(id,action){
  if(categoryActionsPending.has(id))return;
  const category=data.categories.find(c=>c.id===id);if(!category)return;
  if(action==='archive'&&!confirm('حذف قسم «'+category.name+'» وإخفاء منتجاته؟ تبقى المنتجات والطلبات محفوظة ويمكن استعادة القسم.'))return;
  categoryActionsPending.add(id);drawCategories();
  try{
    if(action==='visibility')await call('/api/admin/categories/'+encodeURIComponent(id)+'/visibility','PUT',{enabled:category.enabled===0});
    else await call('/api/admin/categories/'+encodeURIComponent(id)+'/'+action,'POST');
    await refreshAfterSave(action==='archive'?'حُذف القسم؛ يمكنك استعادته من المحذوفة':action==='restore'?'استُعيد القسم مخفيًا. اضغط إظهار عندما يكون جاهزًا':'حُفظ ظهور القسم للعميل');
  }catch(e){message(e.message,true);}
  finally{categoryActionsPending.delete(id);drawCategories();}
}
$('categoryView').addEventListener('change',drawCategories);
$('manageCategories').addEventListener('click',()=>{$('categoryManager').open=true;$('categoryManager').scrollIntoView({behavior:'smooth',block:'start'});});
let editingCategoryId=null;
function openCategoryEditor(id=null){
  const c=id?data.categories.find(c=>c.id===id&&!c.archived):null;if(id&&!c)return;
  editingCategoryId=id;editState.category=false;
  $('categoryEditorTitle').textContent=id?'تعديل القسم':'إضافة قسم';
  $('categoryName').value=c?.name||'';
  $('categoryEmoji').value=c?.emoji||'🌿';
  $('categoryDescription').value=c?.description||'';
  $('categorySort').value=c?.sort??Math.min(100000,Math.max(-1,...data.categories.map(c=>Number(c.sort)||0))+1);
  $('categoryEnabled').checked=!!c&&c.enabled!==0;
  $('categoryEditorError').textContent='';$('categoryEditor').showModal();$('categoryName').focus();
}
async function saveCategory(){
  if(!$('categoryForm').reportValidity())return;
  const b=$('saveCategory');if(b.disabled)return;
  const body={name:$('categoryName').value.trim(),emoji:$('categoryEmoji').value.trim()||'🌿',description:$('categoryDescription').value.trim(),sort:Number($('categorySort').value),enabled:$('categoryEnabled').checked};
  const old=data.categories.find(c=>c.id===editingCategoryId);
  if(old&&old.enabled!==0&&!body.enabled&&!confirm('إخفاء قسم «'+old.name+'» وجميع منتجاته عن العميل؟'))return;
  b.disabled=true;
  try{
    await call('/api/admin/categories'+(editingCategoryId?'/'+encodeURIComponent(editingCategoryId):''),editingCategoryId?'PUT':'POST',body);
    $('categoryView').value='active';editState.category=false;$('categoryEditor').close();await refreshAfterSave('حُفظ القسم');$('addCategory').focus();
  }catch(e){$('categoryEditorError').textContent=e.message;$('categoryEditorError').scrollIntoView({block:'nearest'});}finally{b.disabled=false;}
}
$('categoryRows').addEventListener('click',e=>{const row=e.target.closest('[data-cid]');if(!row||categoryActionsPending.has(row.dataset.cid))return;if(e.target.closest('.categoryEditButton'))openCategoryEditor(row.dataset.cid);else if(e.target.closest('.categoryVisibilityButton'))categoryAction(row.dataset.cid,'visibility');else if(e.target.closest('.categoryArchiveButton'))categoryAction(row.dataset.cid,'archive');else if(e.target.closest('.categoryRestoreButton'))categoryAction(row.dataset.cid,'restore');});
$('categoryForm').addEventListener('submit',e=>{e.preventDefault();saveCategory();});
$('closeCategoryEditor').onclick=()=>attemptCloseEditor('categoryEditor','category','saveCategory');

let optionsRevision=0,optionsDirty=false,optionCounter=0;
function optionStock(v){return v==null?'':Number(v);}
function variantRow(v,persisted=true){
  const measure=weightEditor(v.weight||'',$('editProductUnit').value==='بوكس'?'بوكس':'جم'),kg=measure.unit==='كجم';
  return `<div class="variantEdit optionEdit" data-vid="${esc(v.id)}"><label>اسم العبوة (اختياري)<input class="vName" value="${esc(v.name)}" maxlength="60" placeholder="مثال: العبوة العائلية؛ أو اتركه لعرض الوزن"></label><div class="optionGrid"><label>الوزن / العدد<input class="vWeight" type="number" inputmode="decimal" dir="ltr" min="${kg?'0.001':'1'}" max="${kg?'50':'50000'}" step="${kg?'0.001':'1'}" data-unit="${measure.unit}" value="${measure.value}"></label><label>الوحدة<select class="vUnit">${measure.unit==='بوكس'?'<option value="بوكس">بوكس</option>':`<option value="جم" ${!kg?'selected':''}>جرام</option><option value="كجم" ${kg?'selected':''}>كيلوجرام</option>`}</select></label><label>سعر العبوة (ر.س)<input class="vPrice" type="number" min="0.01" step="0.01" value="${v.price_halalas?money(v.price_halalas):''}"></label></div><label class="inlineOption"><input class="vEnabled" type="checkbox" ${v.enabled?'checked':''}> متاحة للعميل</label><details class="optionAdvanced" ${v.stock!=null?'open':''}><summary>تحديد المخزون (اختياري)</summary><label>عدد العبوات<input class="vStock" type="number" min="0" max="1000000" value="${optionStock(v.stock)}" placeholder="بدون تتبع"></label></details>${persisted?'':'<button type="button" class="textButton removeUnsaved">إزالة العبوة</button>'}</div>`;
}
function variantTargets(){return [...$('variantRows').querySelectorAll('[data-vid]')].map(row=>({id:row.dataset.vid,name:row.querySelector('.vName').value||'عبوة جديدة'}));}
function modifierRow(m,persisted=true){const target=(m.variant_ids||[]).join(',');return `<div class="modifierEdit optionEdit" data-mid="${esc(m.id)}"><div class="optionGrid"><label>طريقة التقطيع أو التجهيز<input class="mName" value="${esc(m.name)}" maxlength="60" placeholder="مثال: شرائح أو مكعبات"></label><label>زيادة السعر (ر.س)<input class="mExtra" type="number" min="0" step="0.01" value="${money(m.extra_halalas||0)}"></label></div><label class="inlineOption"><input class="mEnabled" type="checkbox" ${m.enabled?'checked':''}> متاحة للعميل</label><details class="optionAdvanced" ${target?'open':''}><summary>تخصيص العبوات (اختياري)</summary><label>تظهر مع<select class="mTargets"><option value="">كل العبوات</option><option value="default" ${target==='default'?'selected':''}>العبوة الأساسية</option>${variantTargets().map(v=>`<option value="${esc(v.id)}" ${target===v.id?'selected':''}>${esc(v.name)}</option>`).join('')}${target.includes(',')?`<option value="${esc(target)}" selected>عبوات محددة سابقًا</option>`:''}</select></label></details>${persisted?'':'<button type="button" class="textButton removeUnsaved">إزالة طريقة التجهيز</button>'}</div>`;}
function loadProductOptions(p){const o=p.options||{revision:0,stock:null,variants:[],modifiers:[]};optionsRevision=o.revision;optionsDirty=false;$('productOptions').open=false;$('baseStock').value=optionStock(o.stock);$('trackBaseStock').checked=o.stock!=null;syncBaseStockTracking();$('variantRows').innerHTML=o.variants.map(v=>variantRow(v)).join('');$('modifierRows').innerHTML=o.modifiers.map(m=>modifierRow(m)).join('');}
function syncBaseStockTracking(){
  const tracked=$('trackBaseStock').checked;
  $('baseStockField').hidden=!tracked;
  $('baseStock').disabled=!tracked;
  $('baseStock').required=tracked;
  $('trackBaseStock').setAttribute('aria-expanded',String(tracked));
}
function baseStockValue(){
  if(!$('trackBaseStock').checked)return null;
  const stock=readStock($('baseStock'));
  if(stock===null)throw Error('أدخل عدد العبوات أو أوقف تتبع المخزون');
  return stock;
}
$('trackBaseStock').addEventListener('change',syncBaseStockTracking);
$('editProductUnit').addEventListener('change',()=>{
  const unit=$('editProductUnit').value;changeWeightUnit($('editProductWeight'),unit);
  $('variantRows').querySelectorAll('[data-vid]').forEach(row=>{
    const select=row.querySelector('.vUnit'),input=row.querySelector('.vWeight');
    if(unit==='بوكس'){select.innerHTML='<option value="بوكس">بوكس</option>';select.value='بوكس';weightLimits(input,'بوكس');optionsDirty=true;}
    else if(select.value==='بوكس'){select.innerHTML='<option value="جم">جرام</option><option value="كجم">كيلوجرام</option>';select.value='جم';weightLimits(input,'جم');optionsDirty=true;}
  });
});
function readStock(input){if(input.value.trim()==='')return null;const n=Number(input.value);if(!Number.isInteger(n)||n<0||n>1000000)throw Error('كمية المخزون غير صالحة');return n;}
function collectOptions(){return {revision:optionsRevision,stock:baseStockValue(),variants:[...$('variantRows').querySelectorAll('[data-vid]')].map(row=>({id:row.dataset.vid,name:row.querySelector('.vName').value.trim()||'عبوة إضافية',weight:weightValue(row.querySelector('.vWeight').value,row.querySelector('.vUnit').value),price_halalas:toHalalas(row.querySelector('.vPrice').value,true),stock:readStock(row.querySelector('.vStock')),enabled:row.querySelector('.vEnabled').checked})),modifiers:[...$('modifierRows').querySelectorAll('[data-mid]')].map(row=>({id:row.dataset.mid,name:row.querySelector('.mName').value.trim(),extra_halalas:toHalalas(row.querySelector('.mExtra').value,true),enabled:row.querySelector('.mEnabled').checked,variant_ids:row.querySelector('.mTargets').value?row.querySelector('.mTargets').value.split(','):[]}))};}
$('productOptions').addEventListener('input',()=>optionsDirty=true);
$('productOptions').addEventListener('change',e=>{optionsDirty=true;if(e.target.matches('.vUnit'))changeWeightUnit(e.target.closest('[data-vid]').querySelector('.vWeight'),e.target.value);});
$('productOptions').addEventListener('click',e=>{const b=e.target.closest('.removeUnsaved');if(b){b.closest('.optionEdit').remove();optionsDirty=true;}});
$('addVariant').onclick=()=>{if($('variantRows').querySelectorAll('[data-vid]').length>=8)return editError('الحد الأقصى 8 عبوات إضافية');$('variantRows').insertAdjacentHTML('beforeend',variantRow({id:'v-'+Date.now()+'-'+(++optionCounter),name:'',weight:'',stock:null,enabled:false},false));optionsDirty=true;};
$('addModifier').onclick=()=>{if($('modifierRows').querySelectorAll('[data-mid]').length>=8)return editError('الحد الأقصى 8 طرق تجهيز');$('modifierRows').insertAdjacentHTML('beforeend',modifierRow({id:'m-'+Date.now()+'-'+(++optionCounter),name:'',extra_halalas:0,enabled:false,variant_ids:[]},false));optionsDirty=true;};

let previewImageURL=null;
function releasePreviewImage(){if(previewImageURL){URL.revokeObjectURL(previewImageURL);previewImageURL=null;}}
function drawProductPreview(){
  const p=data.products.find(p=>p.id===editingId);
  $('productLivePreview').innerHTML=productPreviewMarkup({name:$('editProductName').value,category:data.categories.find(c=>c.id===$('editProductCat').value)?.name||'',weight:$('editProductWeight').value,unit:$('editProductUnit').value,price:$('editProductPrice').value,description:$('editProductDescription').value,image:previewImageURL||p?.image});
}
$('toggleProductPreview').onclick=()=>{const el=$('productLivePreview');el.hidden=!el.hidden;$('toggleProductPreview').setAttribute('aria-expanded',String(!el.hidden));if(!el.hidden){drawProductPreview();el.scrollIntoView({block:'nearest'});}};
$('editProductForm').addEventListener('input',()=>{if(!$('productLivePreview').hidden)drawProductPreview();});
$('editProductImage').addEventListener('change',()=>{releasePreviewImage();const f=$('editProductImage').files[0];if(f&&f.size<=3*1024*1024&&['image/jpeg','image/png','image/webp'].includes(f.type))previewImageURL=URL.createObjectURL(f);if(!$('productLivePreview').hidden)drawProductPreview();});
$('productEditor').addEventListener('close',releasePreviewImage);

function transferAccountMarkup(a){return `<div class="transferRow"><div><strong>${esc(a.name)}</strong><small>${esc(a.owner)}</small><small dir="ltr">${esc(a.reference)}</small><span class="transferState">${a.enabled?'مفعّل':'غير مفعّل'}</span></div><button type="button" class="button outline editTransferAccount" data-account="${esc(a.id)}" aria-label="تعديل ${esc(a.name)}">تعديل</button></div>`;}
function drawTransferAccounts(){$('transferAccountRows').innerHTML=(data.transfer_accounts||[]).map(transferAccountMarkup).join('')||'<p class="micro">لا توجد حسابات. أضف حسابًا بنكيًا أو محفظة.</p>';}
let editingTransferId=null;
function openTransferEditor(id=null){
  const a=id?(data.transfer_accounts||[]).find(a=>a.id===id):null;
  if(id&&!a)return;
  editingTransferId=id;editState.transfer=false;
  $('transferEditorTitle').textContent=id?'تعديل الحساب':'إضافة حساب';
  $('accountName').value=a?.name||'';$('accountOwner').value=a?.owner||'';$('accountReference').value=a?.reference||'';$('accountEnabled').checked=!!a?.enabled;
  $('transferEditorError').textContent='';$('transferAccountEditor').showModal();$('accountName').focus();
}
$('newTransferAccount').onclick=()=>openTransferEditor();
$('closeTransferEditor').onclick=()=>attemptCloseEditor('transferAccountEditor','transfer','addTransferAccount');
$('transferAccountRows').addEventListener('click',e=>{const b=e.target.closest('.editTransferAccount');if(b)openTransferEditor(b.dataset.account);});
$('transferAccountForm').addEventListener('submit',async e=>{
  e.preventDefault();if(!$('transferAccountForm').reportValidity())return;
  const b=$('addTransferAccount');if(b.disabled)return;b.disabled=true;
  try{const body={name:$('accountName').value.trim(),owner:$('accountOwner').value.trim(),reference:$('accountReference').value.trim(),enabled:$('accountEnabled').checked};
    await call('/api/admin/transfer-accounts'+(editingTransferId?'/'+encodeURIComponent(editingTransferId):''),editingTransferId?'PUT':'POST',body);
    editState.transfer=false;$('transferAccountEditor').close();await refreshAfterSave('حُفظ الحساب');$('newTransferAccount').focus();
  }catch(e){$('transferEditorError').textContent=e.message;$('transferEditorError').scrollIntoView({block:'nearest'});}finally{b.disabled=false;}
});

function selectedProductIds(){return [...$('productsRows').querySelectorAll('.bulkSelect:checked')].map(el=>el.value);}
function updateBulkSelection(){const n=selectedProductIds().length;$('bulkSelectionCount').textContent=n?'تم تحديد '+n+' منتج':'لم تحدد منتجات';$('applyBulkProducts').disabled=!n||n>50;}
$('productsRows').addEventListener('change',e=>{if(e.target.classList.contains('bulkSelect'))updateBulkSelection();});
$('selectVisibleProducts').onclick=()=>{[...$('productsRows').querySelectorAll('.bulkSelect')].forEach((el,i)=>el.checked=i<50);updateBulkSelection();};
$('clearProductSelection').onclick=()=>{[...$('productsRows').querySelectorAll('.bulkSelect')].forEach(el=>el.checked=false);updateBulkSelection();};
$('bulkAction').onchange=()=>$('bulkCategoryField').hidden=$('bulkAction').value!=='move';
$('applyBulkProducts').onclick=async()=>{if(quickProductDrafts.size||quickProductSaving.size)return message('احفظ تعديلات الأسعار والتوفر أو ألغِها قبل التعديل الجماعي.',true);const ids=selectedProductIds();if(!ids.length||ids.length>50)return;const action=$('bulkAction').value,category_id=$('bulkCategory').value,cat=data.categories.find(c=>c.id===category_id);if(action==='move'&&!cat)return message('اختر قسمًا',true);const names=data.products.filter(p=>ids.includes(p.id)).map(p=>p.name);if(!confirm((action==='move'?'نقل إلى '+cat.name:'إيقاف توفر المنتجات')+' — '+ids.length+' منتج:\n'+names.join('، ')))return;const b=$('applyBulkProducts');b.disabled=true;try{const result=await call('/api/admin/products/bulk','PUT',{ids,action,category_id:action==='move'?category_id:null});await reload();message('تم تحديث '+result.updated+' منتج');}catch(e){message(e.message,true);}finally{updateBulkSelection();}};

function drawPreparation(){
  const report=preparationSummary((data.orders||[]).filter(o=>!preparationExcluded.has(o.id)));
  $('preparationSummary').textContent=report.orderCount+' طلب مفتوح مختار من أحدث '+data.orders.length+' طلبًا محمّلًا'+(report.invalid?' — توجد بيانات غير مكتملة؛ راجع تفاصيل الطلبات.':'');
  $('copyPreparationReport').disabled=!report.rows.length||!!report.invalid;
  $('preparationRows').innerHTML=report.rows.length?report.rows.map(x=>`<tr><td>${esc(x.name)}<small class="miniLine">${esc([x.variant,x.modifiers].filter(Boolean).join(' · '))}</small></td><td>${esc(formatWeight(x.weight,x.unit))}</td><td><strong>${x.quantity}</strong></td></tr>`).join(''):'<tr><td colspan="3">لا توجد أصناف للتجهيز حاليًا.</td></tr>';
}

async function copyCurrentPreparationReport(){
  const button=$('copyPreparationReport');
  if(button.disabled)return;
  const report=preparationSummary((data.orders||[]).filter(o=>!preparationExcluded.has(o.id)));
  const content=preparationCopyText(report,new Date().toLocaleString('ar-SA'));
  if(!content){message('لا يمكن نسخ الكشف قبل مراجعة البيانات الناقصة أو إضافة أصناف للتجهيز.',true);drawPreparation();return;}
  button.disabled=true;
  try{
    if(typeof navigator==='undefined'||!navigator.clipboard?.writeText)throw Error('Clipboard unavailable');
    await navigator.clipboard.writeText(content);
    message('نُسخ كشف التجهيز بالأصناف والكميات فقط، دون بيانات العملاء.');
  }catch{
    message('تعذر نسخ الكشف. افتح لوحة الإدارة عبر HTTPS ومنح المتصفح إذن النسخ.',true);
  }finally{drawPreparation();}
}
$('copyPreparationReport').onclick=copyCurrentPreparationReport;
$('refreshOrders').onclick=async()=>{const b=$('refreshOrders');b.disabled=true;try{await reload();message('حُدّثت الطلبات وكشف التجهيز')}catch(e){message(e.message,true)}finally{b.disabled=false;}};

async function refreshAfterSave(label){try{await reload();message(label);}catch{message(label+'، لكن تعذر تحديث العرض. حدّث الصفحة لعرض البيانات المحفوظة.',true);}}
function attemptCloseEditor(id,key,saveId){
 if($(saveId).disabled)return;
 if(canDiscardChanges(editState[key],confirm)){editState[key]=false;$(id).close();}
}
$('closeProductEditor').onclick=()=>attemptCloseEditor('productEditor','product','saveProductDetails');
for(const [id,key,saveId] of [['productEditor','product','saveProductDetails'],['transferAccountEditor','transfer','addTransferAccount'],['categoryEditor','category','saveCategory']]){
 $(id).addEventListener('cancel',e=>{e.preventDefault();attemptCloseEditor(id,key,saveId);});
 $(id).addEventListener('close',()=>{editState[key]=false;});
}
for(const event of ['input','change']){
 $('editProductForm').addEventListener(event,e=>{editState.product=true;$('productSaveState').textContent='تعديلات غير محفوظة';if(['editProductName','editProductCat','editProductWeight','editProductUnit'].includes(e.target.id))drawProductDuplicateWarning();});
 $('transferAccountForm').addEventListener(event,()=>editState.transfer=true);
 $('categoryForm').addEventListener(event,()=>editState.category=true);
 $('panel-settings').addEventListener(event,e=>{if(e.target.id.startsWith('cfg-')){editState.settings=true;$('settingsSaveState').textContent='تعديلات غير محفوظة';}});
}
$('productOptions').addEventListener('click',e=>{if(e.target.closest('#addVariant,#addModifier,.removeUnsaved')){editState.product=true;$('productSaveState').textContent='تعديلات غير محفوظة';}});
window.addEventListener('beforeunload',e=>{if(Object.values(editState).some(Boolean)||quickProductDrafts.size||quickProductSaving.size||orderNoteDrafts.size||orderActionsPending.size){e.preventDefault();e.returnValue='';}});

for(const event of ['input','change'])$('productsRows').addEventListener(event,e=>{if(e.target.matches('.prodPrice,.prodActive')){const tr=e.target.closest('tr[data-pid]');if(tr)trackQuickProductEdit(tr);}});
$('discardQuickEdits').onclick=()=>{if(quickProductSaving.size||!canDiscardChanges(quickProductDrafts.size>0,confirm))return;quickProductDrafts.clear();drawProducts();};

$('ordersRows').addEventListener('change',e=>{if(e.target.matches('.includePreparation')){const id=e.target.closest('tr[data-oid]').dataset.oid;if(e.target.checked)preparationExcluded.delete(id);else preparationExcluded.add(id);drawPreparation();}});
$('ordersRows').addEventListener('input',e=>{if(e.target.matches('.orderNote,.collectionNote')){const tr=e.target.closest('tr[data-oid]');if(tr)trackOrderNote(tr);}});
$('discardOrderNotes').onclick=discardOrderNotes;


function canPollOrders(){return !!data&&!document.hidden&&!reload.pending&&!document.querySelector('dialog[open],.manualCollectionDetails[open]')&&!Object.values(editState).some(Boolean)&&!quickProductDrafts.size&&!quickProductSaving.size&&!orderNoteDrafts.size&&!orderActionsPending.size&&!categoryActionsPending.size;}
let orderPollPending=false;
async function pollNewOrders(){
  if(orderPollPending||!canPollOrders())return;
  orderPollPending=true;
  try{
    const serial=adminReloadSerial,next=await call('/api/admin/data');
    if(!canPollOrders()||serial!==adminReloadSerial)return;
    const known=new Set(data.orders.map(o=>o.id)),incoming=next.orders.filter(o=>!known.has(o.id));
    const expanded=[...document.querySelectorAll('#ordersRows tr[data-oid]')].filter(row=>row.querySelector('.orderCard')?.open).map(row=>row.dataset.oid);
    data.orders=next.orders;drawOrders();drawHome();drawPreparation();
    document.querySelectorAll('#ordersRows tr[data-oid]').forEach(row=>{if(expanded.includes(row.dataset.oid))row.querySelector('.orderCard').open=true;});
    if(incoming.length){$('newOrderNotice').hidden=false;$('newOrderText').textContent='وصل '+incoming.length+' طلب جديد — راجع الطلبات';}
    $('orderConnection').textContent='تحديث تلقائي كل 30 ثانية';
  }catch{$('orderConnection').textContent='تعذر التحديث التلقائي؛ استخدم تحديث الطلبات';}
  finally{orderPollPending=false;}
}
window.setInterval(pollNewOrders,30000);
$('dismissOrderNotice').onclick=()=>$('newOrderNotice').hidden=true;

$('editProductDescription').addEventListener('input',()=>$('suggestDescription').disabled=!!$('editProductDescription').value.trim());
$('suggestDescription').onclick=()=>{if($('editProductDescription').value.trim())return;try{const unit=$('editProductUnit').value,weight=weightValue($('editProductWeight').value,unit);$('editProductDescription').value=productDescriptionDraft($('editProductName').value,weight,unit==='بوكس'?'بوكس':'جم');$('suggestDescription').disabled=true;editState.product=true;$('productSaveState').textContent='وصف مقترح؛ راجعه ثم احفظ المنتج';if(!$('productLivePreview').hidden)drawProductPreview();}catch(e){editError(e.message);}};
