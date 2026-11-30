'use strict';
// Category editing and visibility actions. Event binding stays in admin.js.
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
