'use strict';
(() => {
  const root=document.getElementById('appearanceSettings');
  if(!root)return;
  const el=id=>document.getElementById(id);
  const slots=['desktop','mobile','journey-1','journey-2','journey-3','journey-4'];
  let doc=null,busy=false;
  const urls=new Map();
  const status=msg=>{el('appearanceStatus').textContent=msg;};
  const field=(slot,name)=>el('appearance-'+slot+'-'+name);
  function render(slot){
    if(urls.has(slot)){URL.revokeObjectURL(urls.get(slot));urls.delete(slot);}
    const file=field(slot,'file').files[0];
    if(file)urls.set(slot,URL.createObjectURL(file));
    const img=field(slot,'preview');
    const saved=doc?.hero[slot]||'';
    const src=urls.get(slot)||(/^\/media\/[a-f0-9]{32}\.webp$/.test(saved)?saved:'');
    if(src)img.src=src;else img.removeAttribute('src');
    img.hidden=!src;
  }
  const defaultOrder='preparationJourney,storeBanners,storePromo';
  const orderValue=()=>doc?.hero.sections?.join(',')||defaultOrder;
  const hideIds=['preparationJourney','storeBanners','storePromo','featuredSection'];
  const hiddenValue=()=>hideIds.filter(id=>el('appearance-hide-'+id).checked);
  const orderDirty=()=>el('appearanceSectionOrder').value!==orderValue()||hideIds.some(id=>el('appearance-hide-'+id).checked!==!!doc?.hero.hidden_sections?.includes(id));
  el('appearanceSectionSave').onclick=async()=>{
    if(busy||!doc)return;
    busy=true;el('appearanceFields').disabled=true;
    try{doc=await call('/api/admin/appearance/sections?revision='+encodeURIComponent(doc.revision),'PUT',{order:el('appearanceSectionOrder').value.split(','),hidden:hiddenValue()});status('حُفظ ترتيب الأقسام كمسودة.');}
    catch(error){status(error.message);}
    finally{busy=false;el('appearanceFields').disabled=false;}
  };
  function drawButton(){
    el('appearanceButtonLabel').value=doc.hero.button?.label||'تسوق الآن';
    el('appearanceButtonEnabled').checked=!!doc.hero.button?.enabled;
  }
  function buttonDirty(){
    return orderDirty()||el('appearanceButtonLabel').value!==(doc?.hero.button?.label||'تسوق الآن')||el('appearanceButtonEnabled').checked!==!!doc?.hero.button?.enabled;
  }
  async function saveButton(){
    if(busy||!doc)return;
    busy=true;el('appearanceFields').disabled=true;
    try{
      doc=await call('/api/admin/appearance/button?revision='+encodeURIComponent(doc.revision),'PUT',{label:el('appearanceButtonLabel').value,enabled:el('appearanceButtonEnabled').checked});
      drawButton();status('حُفظ الزر كمسودة.');
    }catch(error){status(error.message);}
    finally{busy=false;el('appearanceFields').disabled=false;}
  }
  el('appearanceButtonSave').onclick=saveButton;
  async function load(){
    if(busy)return;
    if((slots.some(slot=>field(slot,'file').files.length)||(doc&&buttonDirty()))&&!confirm('تحديث الصور وإلغاء الاختيارات غير المحفوظة؟'))return;
    busy=true;el('appearanceFields').disabled=true;
    try{
      doc=await call('/api/admin/appearance');drawButton();el('appearanceSectionOrder').value=orderValue();for(const id of hideIds)el('appearance-hide-'+id).checked=!!doc.hero.hidden_sections?.includes(id);
      for(const slot of slots){field(slot,'file').value='';render(slot);}
      status('يمكنك نشر الصور المحفوظة بعد مراجعتها.');
    }catch(error){status(error.message);}
    finally{busy=false;el('appearanceFields').disabled=!doc;}
  }
  async function save(slot){
    if(busy||!doc)return;
    const file=field(slot,'file').files[0];
    if(!file||!['image/jpeg','image/png','image/webp'].includes(file.type)||file.size>3*1024*1024){status('اختر JPG أو PNG أو WEBP بحد أقصى 3 ميجابايت');return;}
    busy=true;el('appearanceFields').disabled=true;status('جارٍ حفظ الصورة…');
    try{
      const form=new FormData();form.append('image',file);
      const response=await csrfRetry(async()=>{
        const token=await ensureCsrfToken();
        return fetch('/api/admin/appearance/hero/'+slot+'/image?revision='+encodeURIComponent(doc.revision),{method:'POST',headers:token?{'X-CSRF-Token':token}:{},body:form,cache:'no-store'});
      });
      const result=await response.json();
      if(!response.ok)throw Error(typeof result.detail==='string'?result.detail:'تعذر حفظ الصورة');
      doc=result;field(slot,'file').value='';render(slot);
      status('حُفظت الصورة دون تغيير المتجر المنشور.');
    }catch(error){status(error.message+' — يمكنك تحديث الصور عند تعارض التعديلات.');}
    finally{busy=false;el('appearanceFields').disabled=false;}
  }
  async function publish(action){
    if(busy||!doc)return;
    if(buttonDirty()||slots.some(slot=>field(slot,'file').files.length)){status('احفظ الصور المختارة أولًا أو حدّث القائمة.');return;}
    if(!confirm(action==='publish'?'اعتماد الصور المحفوظة للعملاء؟':'استعادة الصور المنشورة سابقًا؟'))return;
    busy=true;el('appearanceFields').disabled=true;
    try{
      doc=await call('/api/admin/appearance/'+action+'?revision='+encodeURIComponent(doc.revision),'POST');
      status(action==='publish'?'تم اعتماد الصور.':'تم استعادة الصور السابقة.');
    }catch(error){status(error.message);}
    finally{busy=false;el('appearanceFields').disabled=false;}
  }
  el('appearancePublish').onclick=()=>publish('publish');
  el('appearanceRestore').onclick=()=>publish('restore');
  root.addEventListener('toggle',()=>{if(root.open&&!doc)load();});
  el('appearanceRefresh').onclick=load;
  for(const slot of slots){
    field(slot,'file').addEventListener('change',()=>render(slot));
    field(slot,'save').onclick=()=>save(slot);
  }
  window.addEventListener('beforeunload',event=>{
    if((doc&&buttonDirty())||slots.some(slot=>field(slot,'file').files.length)){event.preventDefault();event.returnValue='';}
  });
})();
