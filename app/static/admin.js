'use strict';
const $ = id => document.getElementById(id);
const money = n => n === null || n === undefined ? '' : (Number(n)/100).toFixed(2);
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
function drawZones(){const cities=data.cities||data.zones.filter(z=>!z.district);$('zonesRows').innerHTML=cities.length?cities.map(z=>`<tr data-zid="${esc(z.id)}"><td><input class="zoneCity" aria-label="اسم المدينة" maxlength="80" value="${esc(z.city)}"></td><td><input class="zoneFee" aria-label="رسوم توصيل ${esc(z.city)}" type="number" min="0" step="0.01" value="${money(z.fee_halalas)}"></td><td><input class="zoneActive" aria-label="تفعيل ${esc(z.city)}" type="checkbox" ${z.enabled?'checked':''}></td><td><button class="button secondary zoneSave" type="button">حفظ</button></td></tr>`).join(''):'<tr><td colspan="4">لا توجد مدن مضافة. أضف مدينة وحدد رسومها.</td></tr>';}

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

$('categoryView').addEventListener('change',drawCategories);
$('manageCategories').addEventListener('click',()=>{$('categoryManager').open=true;$('categoryManager').scrollIntoView({behavior:'smooth',block:'start'});});
$('categoryRows').addEventListener('click',e=>{const row=e.target.closest('[data-cid]');if(!row||categoryActionsPending.has(row.dataset.cid))return;if(e.target.closest('.categoryEditButton'))openCategoryEditor(row.dataset.cid);else if(e.target.closest('.categoryVisibilityButton'))categoryAction(row.dataset.cid,'visibility');else if(e.target.closest('.categoryArchiveButton'))categoryAction(row.dataset.cid,'archive');else if(e.target.closest('.categoryRestoreButton'))categoryAction(row.dataset.cid,'restore');});
$('categoryForm').addEventListener('submit',e=>{e.preventDefault();saveCategory();});
$('closeCategoryEditor').onclick=()=>attemptCloseEditor('categoryEditor','category','saveCategory');

$('trackBaseStock').addEventListener('change',syncBaseStockTracking);
$('editProductUnit').addEventListener('change',()=>{
  const unit=$('editProductUnit').value;changeWeightUnit($('editProductWeight'),unit);
  $('variantRows').querySelectorAll('[data-vid]').forEach(row=>{
    const select=row.querySelector('.vUnit'),input=row.querySelector('.vWeight');
    if(unit==='بوكس'){select.innerHTML='<option value="بوكس">بوكس</option>';select.value='بوكس';weightLimits(input,'بوكس');optionsDirty=true;}
    else if(select.value==='بوكس'){select.innerHTML='<option value="جم">جرام</option><option value="كجم">كيلوجرام</option>';select.value='جم';weightLimits(input,'جم');optionsDirty=true;}
  });
});
$('productOptions').addEventListener('input',()=>optionsDirty=true);
$('productOptions').addEventListener('change',e=>{optionsDirty=true;if(e.target.matches('.vUnit'))changeWeightUnit(e.target.closest('[data-vid]').querySelector('.vWeight'),e.target.value);});
$('productOptions').addEventListener('click',e=>{const b=e.target.closest('.removeUnsaved');if(b){b.closest('.optionEdit').remove();optionsDirty=true;}});
$('addVariant').onclick=()=>{if($('variantRows').querySelectorAll('[data-vid]').length>=8)return editError('الحد الأقصى 8 عبوات إضافية');$('variantRows').insertAdjacentHTML('beforeend',variantRow({id:'v-'+Date.now()+'-'+(++optionCounter),name:'',weight:'',stock:null,enabled:false},false));optionsDirty=true;};
$('addModifier').onclick=()=>{if($('modifierRows').querySelectorAll('[data-mid]').length>=8)return editError('الحد الأقصى 8 طرق تجهيز');$('modifierRows').insertAdjacentHTML('beforeend',modifierRow({id:'m-'+Date.now()+'-'+(++optionCounter),name:'',extra_halalas:0,enabled:false,variant_ids:[]},false));optionsDirty=true;};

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
