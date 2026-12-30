'use strict';
// Catalog editing, option inputs and product presentation. Event binding stays in admin.js.
function loadCats(){
  const choices=data.categories.filter(c=>!c.archived).map(c=>`<option value="${esc(c.id)}">${esc(c.name)}${c.enabled===0?' — مخفي':''}</option>`).join('');
  const filter=$('categoryFilter').value;
  $('categoryFilter').innerHTML='<option value="all">جميع الأقسام</option>'+data.categories.map(c=>`<option value="${esc(c.id)}">${esc(c.name)}${c.archived?' — محذوف':c.enabled===0?' — مخفي':''}</option>`).join('');
  $('categoryFilter').value=data.categories.some(c=>c.id===filter)?filter:'all';
  $('bulkCategory').innerHTML=choices;
  if(!$('productEditor').open)$('editProductCat').innerHTML=choices;
}
function trackedProductStock(p){
  const options=p.options;
  if(!options)return [];
  const packages=options.variants.filter(variant=>variant.enabled);
  if(options.package_mode!=='explicit')packages.unshift({id:'default',name:'العبوة الأساسية',stock:options.stock});
  return packages.filter(pack=>Number.isInteger(pack.stock));
}
function quickStockMarkup(p){
  const packages=trackedProductStock(p);
  if(!packages.length)return '';
  const draft=quickProductDrafts.get(p.id);
  const revision=draft?.stockRevision??p.options.revision;
  return `<details class="rowMore quickStock" ${draft?.stock?'open':''}><summary>المخزون</summary>
    <div data-stock-revision="${revision}">${packages.map(pack=>`<label>${esc(pack.name)}<input type="number" class="prodStock" data-package="${esc(pack.id)}" aria-label="مخزون ${esc(pack.name)}" min="0" max="1000000" step="1" value="${esc(draft?.stock?.[pack.id]??pack.stock)}"></label>`).join('')}</div></details>`;
}
function quickProductValues(p){return quickProductDrafts.get(p.id)||{price:money(p.price_halalas),enabled:!!p.enabled};}
function quickProductChanged(p,value){
  try{return !!value.stock||toHalalas(value.price)!==(p.price_halalas??null)||value.enabled!==!!p.enabled;}catch{return true;}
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
  tr.querySelectorAll('.prodPrice,.prodActive,.prodStock').forEach(el=>el.disabled=busy||archived);
  tr.querySelectorAll('button').forEach(el=>el.disabled=busy);
  const save=tr.querySelector('.productSave');if(save){save.disabled=busy||!dirty;save.hidden=!dirty;}
  const discard=tr.querySelector('.productDiscard');if(discard)discard.hidden=!dirty;
}
function trackQuickProductEdit(tr){
  const id=tr.dataset.pid,p=data.products.find(p=>p.id===id);if(!p||p.archived||quickProductSaving.has(id))return;
  const value={price:tr.querySelector('.prodPrice').value,enabled:tr.querySelector('.prodActive').checked};
  const stockFields=tr.querySelector('[data-stock-revision]');
  if(stockFields?.dataset?.stockRevision!==undefined){
    const stock=Object.fromEntries(Array.from(stockFields.querySelectorAll('.prodStock'),field=>[field.dataset.package,field.value]));
    const stockChanged=trackedProductStock(p).some(pack=>stock[pack.id]===''||Number(stock[pack.id])!==pack.stock);
    if(stockChanged){
      value.stock=stock;
      value.stockRevision=Number(stockFields.dataset.stockRevision);
    }
  }
  if(quickProductChanged(p,value))quickProductDrafts.set(id,value);else quickProductDrafts.delete(id);
  updateQuickProductRow(tr);updateQuickEditsBanner();
}
async function saveQuickProduct(tr){
  const id=tr.dataset.pid;if(quickProductSaving.has(id)||!quickProductDrafts.has(id))return;
  const value=quickProductDrafts.get(id);
  let saved=false;
  try{
    const p=data.products.find(product=>product.id===id);
    const price=toHalalas(value.price);
    const commercialChange=price!==(p.price_halalas??null)||value.enabled!==!!p.enabled;
    if(commercialChange&&value.enabled&&!price)throw Error('السعر مطلوب قبل التفعيل');
    const changes=commercialChange?{price_halalas:price,enabled:value.enabled}:{};
    if(value.stock){
      if(value.stockRevision!==p.options.revision)throw Error('تغير المخزون؛ ألغِ التعديل وأعد تحميل القائمة');
      const stock=Object.fromEntries(trackedProductStock(p).map(pack=>{
        const raw=value.stock[pack.id], quantity=Number(raw);
        if(!raw?.trim()||!Number.isInteger(quantity)||quantity<0||quantity>1000000)throw Error('كمية المخزون غير صالحة');
        return [pack.id,quantity];
      }));
      changes.options={...p.options,stock:stock.default??p.options.stock,
        variants:p.options.variants.map(pack=>({...pack,stock:Object.hasOwn(stock,pack.id)?stock[pack.id]:pack.stock}))};
    }
    quickProductSaving.add(id);updateQuickProductRow(tr);updateQuickEditsBanner();
    await call('/api/admin/products/'+encodeURIComponent(id),'PUT',changes);
    if(commercialChange){p.price_halalas=price;p.enabled=value.enabled;}
    if(changes.options)p.options={...changes.options,revision:changes.options.revision+1};
    quickProductDrafts.delete(id);saved=true;
    await refreshAfterSave(value.stock?'حُفظ المخزون':'حُفظ السعر والتوفر');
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
let productEditorOpener=null;
function focusProductOpener(opener){
  if(!opener)return;
  if(opener.id){
    const row=[...$('productsRows').querySelectorAll('tr[data-pid]')].find(row=>row.dataset.pid===opener.id);
    const button=row?.querySelector('.productEdit');
    (button&&!button.disabled?button:$('productSearch')).focus({preventScroll:true});
  }else{
    $('newProductShortcut').focus({preventScroll:true});
  }
}
function drawProducts(){
  const focused=document.activeElement;
  const focusedProduct=focused?.matches('.productEdit')?focused.closest('tr[data-pid]').dataset.pid:null;
  const q=$('productSearch').value.trim().toLocaleLowerCase('ar'), f=$('productFilter').value;
  const products=data.products.filter(p=>(f==='all'||(f==='archived'?p.archived:f==='low'?!p.archived&&inventoryStatus(p).length>0:f==='untracked'?!p.archived&&p.enabled&&p.stock_untracked:f==='draft'?!p.archived&&!p.enabled:f==='enabled'?!p.archived&&p.enabled:!p.archived))&&($('categoryFilter').value==='all'||p.cat===$('categoryFilter').value)&&(!q||(p.name+' '+p.id).toLocaleLowerCase('ar').includes(q)));
  $('applyBulkProducts').disabled=true;$('bulkSelectionCount').textContent='لم تحدد منتجات';
  const count=$('productCount');count.hidden=false;count.textContent='عدد المنتجات المعروضة: '+products.length;
  $('resetProductFilters').disabled=!q&&f==='active'&&$('categoryFilter').value==='all';
  $('productsRows').innerHTML=products.length?products.map(p=>`<tr data-pid="${esc(p.id)}" class="${quickProductDrafts.has(p.id)?'quickEdited':''}"><td>${!p.archived?`<label class="bulkPick"><input type="checkbox" class="bulkSelect" aria-label="تحديد ${esc(p.name)}" value="${esc(p.id)}"> تحديد</label>`:''}
    ${p.image?`<img class="productImageTiny" src="${esc(p.image)}" alt="">`:`<span style="font-size:23px">${esc(p.emoji)}</span>`}
    <b>${esc(p.name)}</b><span class="inlineWeight">${esc(p.weight)} ${esc(p.unit)}</span><small class="quickSaveState" role="status">${quickProductDrafts.has(p.id)?'تعديل غير محفوظ':''}</small><small class="productCode">${esc(p.id)}</small>
    ${!p.archived?inventoryStatus(p).map(v=>`<small class="stockWarning">${esc(v.name)}: ${v.empty?'نفدت':v.stock+' عبوات — كمية منخفضة'}</small>`).join(''):''}${!p.archived&&p.enabled&&p.stock_untracked?'<small class="stockWarning">بلا تتبع مخزون</small>':''}<small class="catalogStatus">${p.archived?'محذوف / قابل للاستعادة':p.enabled?'مفعّل':'مسودة / غير مفعّل'} · ${esc(data.categories.find(c=>c.id===p.cat)?.name||'')}${data.categories.some(c=>c.id===p.cat&&(c.archived||c.enabled===0))?' · مخفي بسبب القسم':''}</small></td>
    <td>${p.unit==='جم'?p.weight+' جم':'بوكس'}</td>
    <td><label class="mobileFieldLabel">سعر العبوة (ر.س)</label><input class="prodPrice" aria-label="سعر ${esc(p.name)}" type="number" step="0.01" min="0" value="${esc(quickProductValues(p).price)}" placeholder="بدون سعر" ${p.archived?'disabled':''}></td>
    <td><span class="mobileFieldLabel">متاح للبيع</span><input class="prodActive" aria-label="توفر ${esc(p.name)}" type="checkbox" ${quickProductValues(p).enabled?'checked':''} ${p.archived?'disabled':''}></td>
    <td><div class="productControl">${p.archived?'<button class="button secondary productRestore">استعادة</button>':`<button class="button secondary productSave" ${quickProductDrafts.has(p.id)?'':'disabled'}>حفظ التعديلات</button><button type="button" class="textButton productDiscard" aria-label="إلغاء تعديل ${esc(p.name)}" ${quickProductDrafts.has(p.id)?'':'hidden'}>إلغاء التعديل</button><button class="button secondary productEdit">تعديل التفاصيل</button>${quickStockMarkup(p)}<details class="rowMore"><summary>المزيد</summary><button class="button outline productDuplicate">نسخ المنتج</button><button type="button" class="button outline productDelete">حذف المنتج</button></details>`}</div></td></tr>`).join(''):'<tr><td colspan="5">لا توجد منتجات تطابق التصفية.</td></tr>';
  document.querySelectorAll('#productsRows tr[data-pid]').forEach(updateQuickProductRow);updateQuickEditsBanner();
  if(focusedProduct)focusProductOpener({id:focusedProduct});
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
  if(id&&quickProductDrafts.has(id))return message('احفظ التعديلات أو ألغِها من بطاقة المنتج قبل فتح التفاصيل.',true);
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
  $('editProductImage').value='';$('editProductImageName').textContent='لم تُختر صورة';
  $('editCurrentImage').innerHTML=p.image?`<img src="${esc(p.image)}" alt="الصورة الحالية"><span>الصورة الحالية — يمكنك اختيار صورة بديلة</span>`:'لا توجد صورة حالية';
  loadProductOptions(p);
  populateStockAdjustment(p);
  drawProductDuplicateWarning();
  $('saveProductDetails').textContent=id?'حفظ التعديلات':'حفظ المنتج';
  document.querySelectorAll('#productEditor .editorExtras').forEach(el=>el.open=false);
  productEditorOpener={id};
  $('productEditor').showModal();$('editProductName').focus();
}
let stockAdjustmentKey=null;
function populateStockAdjustment(p){
  const panel=$('stockAdjustmentPanel'), select=$('stockAdjustVariant');
  if(!p||!p.id){panel.hidden=true;return;}
  const cfg=p.options||{};
  const tracked=[];
  if(cfg.stock!=null&&cfg.package_mode!=='explicit')tracked.push({id:'default',name:'العبوة الأساسية',stock:cfg.stock});
  (cfg.variants||[]).forEach(v=>{if(v.stock!=null)tracked.push({id:v.id,name:v.name||v.id,stock:v.stock});});
  panel.hidden=!tracked.length;
  select.innerHTML=tracked.map(v=>`<option value="${esc(v.id)}">${esc(v.name)} · ${Number(v.stock)} متاحة</option>`).join('');
  $('stockAdjustDelta').value='';$('stockAdjustNote').value='';$('stockAdjustStatus').textContent='';stockAdjustmentKey=null;
}
async function submitStockAdjustment(){
  if(!editingId)return message('احفظ المنتج أولًا قبل تسجيل حركة المخزون.',true);
  if(optionsDirty)return message('احفظ تعديلات العبوات أو ألغِها قبل تسجيل حركة المخزون؛ لن تُفقد تعديلاتك.',true);
  const button=$('saveStockAdjustment'),status=$('stockAdjustStatus');
  const optionsControls=[$('productOptions'),$('editProductUnit'),$('trackBaseStock'),$('baseStockField')].filter(Boolean);
  if(button.disabled)return;
  const delta=Number($('stockAdjustDelta').value);
  if(!Number.isInteger(delta)||delta===0){status.textContent='أدخل كمية صحيحة أكبر أو أصغر من صفر.';return;}
  button.disabled=true;optionsControls.forEach(element=>element.inert=true);status.textContent='جارٍ تسجيل الحركة…';
  if(!stockAdjustmentKey)stockAdjustmentKey=[...crypto.getRandomValues(new Uint8Array(16))].map(v=>v.toString(16).padStart(2,'0')).join('');
  try{
    const result=await call('/api/admin/products/'+encodeURIComponent(editingId)+'/stock-adjustment','POST',{
      operation_id:stockAdjustmentKey,variant_id:$('stockAdjustVariant').value,delta,
      reason:$('stockAdjustReason').value,note:$('stockAdjustNote').value.trim()
    });
    const success='تم تسجيل الحركة. الرصيد الحالي: '+Number(result.stock)+' عبوة.';
    status.textContent=success;
    await reload();
    const current=data.products.find(p=>p.id===editingId);
    stockAdjustmentKey=null;
    if(current){loadProductOptions(current);populateStockAdjustment(current);}
    status.textContent=success;
  }catch(error){status.textContent=error.message;}
  finally{button.disabled=false;optionsControls.forEach(element=>element.inert=false);}
}
function detailsBody(){
  const form=$('editProductForm');if(!form.reportValidity())throw Error('راجع الحقول المطلوبة');
  const optionsPart=optionsDirty?{options:collectOptions()}:{};
  const body={...optionsPart,name:$('editProductName').value.trim(),cat:$('editProductCat').value,description:$('editProductDescription').value.trim(),emoji:$('editProductEmoji').value||'🥬',sort:Number($('editProductSort').value),enabled:$('editProductEnabled').checked};
  const weight=$('editProductWeight').value.trim();
  const price=toHalalas($('editProductPrice').value);
  if(weight){body.weight=weightValue(weight,$('editProductUnit').value);body.unit=$('editProductUnit').value==='بوكس'?'بوكس':'جم';}
  if(price!==null)body.price_halalas=price;
  return body;
}
async function saveProduct(){
  const body=detailsBody();const explicit=body.options?.package_mode==='explicit';const explicitPrice=body.options?.variants?.some(v=>v.enabled&&v.price_halalas>0);if(body.enabled&&!body.price_halalas&&!explicit&&!explicitPrice)throw Error('أضف حزمة مفعّلة بسعر أو اعتمد السعر القديم قبل تفعيل البيع');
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
    const url='/api/admin/products/'+encodeURIComponent(editingId)+'/image';
    const r=await adminFetch(url,'POST',fd).catch(()=>{throw Error('حُفظت بيانات المنتج، لكن تعذر رفع الصورة. أعد المحاولة لرفعها.');});
    let response;try{response=await r.json()}catch{response={}};
    if(!r.ok)throw Error((response.detail||'فشل رفع الصورة')+'؛ تم حفظ بيانات المنتج الأخرى');
  }
  if(createdInEditor&&body.enabled)await call('/api/admin/products/'+encodeURIComponent(editingId),'PUT',{enabled:true});
  editState.product=false;$('productSaveState').textContent='';$('productEditor').close();await refreshAfterSave('حُفظ المنتج');
}

async function deleteProduct(id,button){
 if(!id||button?.disabled)return;
 if(quickProductSaving.has(id))return;
 if(!confirm('حذف المنتج وإخفاؤه عن العميل؟ يمكنك استعادته من قائمة المحذوفة. تبقى الطلبات السابقة محفوظة.'))return;
 quickProductSaving.add(id);if(button)button.disabled=true;
 try{await call('/api/admin/products/'+encodeURIComponent(id)+'/archive','POST');quickProductDrafts.delete(id);if(editingId===id){$('productEditor').close();editState.product=false;}await refreshAfterSave('تم حذف المنتج؛ يمكنك استعادته من قائمة المحذوفة.');}
 catch(e){message(e.message,true);}
 finally{quickProductSaving.delete(id);if(button)button.disabled=false;}
}

let optionsRevision=0,optionsDirty=false,optionCounter=0;
function optionStock(v){return v==null?'':Number(v);}
function variantRow(v,persisted=true){
  const measure=weightEditor(v.weight||'',$('editProductUnit').value==='بوكس'?'بوكس':'جم'),kg=measure.unit==='كجم';
  const summaryValue=`${measure.value||'—'} ${measure.unit} · ${v.price_halalas?money(v.price_halalas):'بدون سعر'}`;
  return `<details class="variantEdit optionEdit" data-vid="${esc(v.id)}" ${persisted?'':'open'}><summary class="optionSummary"><span class="optionTitle">عبوة</span><span class="optionSummaryValue">${summaryValue}</span><span class="optionChevron" aria-hidden="true">⌄</span></summary><div class="optionBody"><label class="inlineOption compact"><input class="vEnabled" type="checkbox" ${v.enabled?'checked':''}> متاحة للعميل</label><label class="optionNameRow"><span>اسم اختياري</span><input class="vName" value="${esc(v.name)}" maxlength="60" placeholder="مثال: العبوة العائلية"></label><div class="optionGrid optionGrid3"><label>الوزن / العدد<input class="vWeight" type="number" inputmode="decimal" dir="ltr" min="${kg?'0.001':'1'}" max="${kg?'50':'50000'}" step="${kg?'0.001':'1'}" data-unit="${measure.unit}" value="${measure.value}"></label><label>الوحدة<select class="vUnit">${measure.unit==='بوكس'?'<option value="بوكس">بوكس</option>':`<option value="جم" ${!kg?'selected':''}>جرام</option><option value="كجم" ${kg?'selected':''}>كيلوجرام</option>`}</select></label><label>السعر (ر.س)<input class="vPrice" type="number" min="0.01" step="0.01" value="${v.price_halalas?money(v.price_halalas):''}"></label></div><details class="optionAdvanced" ${v.stock!=null?'open':''}><summary>تحديد المخزون (اختياري)</summary><label>عدد العبوات<input class="vStock" type="number" min="0" max="1000000" value="${optionStock(v.stock)}" placeholder="بدون تتبع"></label><label>تكلفة العبوة (ر.س، اختياري للربحية)<input class="vCost" type="number" min="0" step="0.01" value="${v.cost_halalas!=null?money(v.cost_halalas):''}" placeholder="غير معروفة"></label></details>${persisted?'':'<button type="button" class="textButton removeUnsaved">إزالة العبوة</button>'}</div></details>`;
}
function variantTargets(){return [...$('variantRows').querySelectorAll('[data-vid]')].map(row=>({id:row.dataset.vid,name:row.querySelector('.vName').value||'عبوة جديدة'}));}
function modifierRow(m,persisted=true){const target=(m.variant_ids||[]).join(',');const summary=`${esc(m.name||'تجهيز جديد')}${m.extra_halalas?' · + '+money(m.extra_halalas):''}`;return `<details class="modifierEdit optionEdit" data-mid="${esc(m.id)}" ${persisted?'':'open'}><summary class="optionSummary"><span class="optionTitle">تجهيز</span><span class="optionSummaryValue">${summary}</span><span class="optionChevron" aria-hidden="true">⌄</span></summary><div class="optionBody"><label class="inlineOption compact"><input class="mEnabled" type="checkbox" ${m.enabled?'checked':''}> متاحة للعميل</label><div class="optionGrid"><label>طريقة التقطيع أو التجهيز<input class="mName" value="${esc(m.name)}" maxlength="60" placeholder="مثال: شرائح أو مكعبات"></label><label>زيادة السعر (ر.س)<input class="mExtra" type="number" min="0" step="0.01" value="${money(m.extra_halalas||0)}"></label></div><details class="optionAdvanced" ${target?'open':''}><summary>تخصيص العبوات (اختياري)</summary><label>تظهر مع<select class="mTargets"><option value="">كل العبوات</option><option value="default" ${target==='default'?'selected':''}>العبوة الأساسية</option>${variantTargets().map(v=>`<option value="${esc(v.id)}" ${target===v.id?'selected':''}>${esc(v.name)}</option>`).join('')}${target.includes(',')?`<option value="${esc(target)}" selected>عبوات محددة سابقًا</option>`:''}</select></label></details>${persisted?'':'<button type="button" class="textButton removeUnsaved">إزالة طريقة التجهيز</button>'}</div></details>`;}
function loadProductOptions(p){const o=p.options||{revision:0,package_mode:'legacy',stock:null,variants:[],modifiers:[]};optionsRevision=o.revision;optionsDirty=false;$('useExplicitPackages').checked=o.package_mode==='explicit';$('productOptions').open=true;$('baseStock').value=optionStock(o.stock);if($('baseCost'))$('baseCost').value=o.cost_halalas!=null?money(o.cost_halalas):'';$('trackBaseStock').checked=o.stock!=null;syncBaseStockTracking();$('variantRows').innerHTML=o.variants.map(v=>variantRow(v)).join('');$('modifierRows').innerHTML=o.modifiers.map(m=>modifierRow(m)).join('');}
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

function readStock(input){if(input.value.trim()==='')return null;const n=Number(input.value);if(!Number.isInteger(n)||n<0||n>1000000)throw Error('كمية المخزون غير صالحة');return n;}
function collectOptions(){return {revision:optionsRevision,package_mode:$('useExplicitPackages').checked?'explicit':'legacy',stock:baseStockValue(),cost_halalas:toHalalas($('baseCost')?.value),variants:[...$('variantRows').querySelectorAll('[data-vid]')].map(row=>({id:row.dataset.vid,name:row.querySelector('.vName').value.trim()||'عبوة إضافية',weight:weightValue(row.querySelector('.vWeight').value,row.querySelector('.vUnit').value),price_halalas:toHalalas(row.querySelector('.vPrice').value,true),stock:readStock(row.querySelector('.vStock')),cost_halalas:toHalalas(row.querySelector('.vCost')?.value),enabled:row.querySelector('.vEnabled').checked})),modifiers:[...$('modifierRows').querySelectorAll('[data-mid]')].map(row=>({id:row.dataset.mid,name:row.querySelector('.mName').value.trim(),extra_halalas:toHalalas(row.querySelector('.mExtra').value,true),enabled:row.querySelector('.mEnabled').checked,variant_ids:row.querySelector('.mTargets').value?row.querySelector('.mTargets').value.split(','):[]}))};}

let previewImageURL=null;
function releasePreviewImage(){if(previewImageURL){URL.revokeObjectURL(previewImageURL);previewImageURL=null;}}
function drawProductPreview(){
  const p=data.products.find(p=>p.id===editingId);
  $('productLivePreview').innerHTML=productPreviewMarkup({name:$('editProductName').value,category:data.categories.find(c=>c.id===$('editProductCat').value)?.name||'',weight:$('editProductWeight').value,unit:$('editProductUnit').value,price:$('editProductPrice').value,description:$('editProductDescription').value,image:previewImageURL||p?.image});
}

function selectedProductIds(){return [...$('productsRows').querySelectorAll('.bulkSelect:checked')].map(el=>el.value);}
function updateBulkSelection(){const n=selectedProductIds().length;$('bulkSelectionCount').textContent=n?'تم تحديد '+n+' منتج':'لم تحدد منتجات';$('applyBulkProducts').disabled=!n||n>50;}
