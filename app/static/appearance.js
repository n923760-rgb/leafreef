'use strict';
(() => {
  const root=document.getElementById('appearanceSettings');
  if(!root)return;
  const el=id=>document.getElementById(id);
  const slots=['desktop','mobile'];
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
    drawPreview();
  }
  const defaultOrder='storeBanners,storePromo';
  const orderValue=()=>doc?.hero.sections?.filter(id=>id!=='preparationJourney').join(',')||defaultOrder;
  const hideIds=['preparationJourney','storeBanners','storePromo','featuredSection'];
  const hiddenValue=()=>hideIds.filter(id=>el('appearance-hide-'+id).checked);
  function drawPreview(){
    const device=el('appearancePreviewDevice').value;
    const preferred=field(device,'preview');
    const alternate=field(device==='mobile'?'desktop':'mobile','preview');
    const source=!preferred.hidden&&preferred.getAttribute('src')?preferred:alternate;
    const image=el('appearanceDraftImage');
    const box=el('appearanceDraftPreview');
    box.classList.toggle('previewMobile',device==='mobile');
    box.dataset.reading=el('appearanceReading').value==='large'?'large':'standard';
    box.dataset.palette=el('appearancePalette').value==='olive'?'olive':'fresh';
    if(!source.hidden&&source.getAttribute('src')){
      image.src=source.getAttribute('src');image.hidden=false;
    }else{image.removeAttribute('src');image.hidden=true;}
    el('appearanceDraftPlaceholder').hidden=!image.hidden;
    const label=el('appearanceButtonLabel').value.trim();
    const button=el('appearanceDraftButton');
    button.textContent=label;button.hidden=!el('appearanceButtonEnabled').checked||!label;
    const names={preparationJourney:'رحلة التجهيز',storeBanners:'البنرات',storePromo:'العروض',featuredSection:'المنتجات المميزة',catalog:'قائمة المنتجات'};
    const hidden=new Set(hiddenValue());
    const list=el('appearanceDraftSections');
    list.replaceChildren();
    for(const id of [...el('appearanceSectionOrder').value.split(','),'catalog','featuredSection','preparationJourney']){
      if(!Object.hasOwn(names,id)||hidden.has(id))continue;
      const item=document.createElement('li');item.textContent=names[id];list.append(item);
    }
    drawPublicationState();
  }
  for(const id of ['appearanceReading','appearancePalette','appearancePreviewDevice','appearanceButtonLabel','appearanceButtonEnabled','appearanceProofFirst','appearanceProofSecond','appearanceCopyEyebrow','appearanceCopyHeadline','appearanceCopySubtitle','appearanceCopyTagline','appearanceCopyCategoryStyle','appearanceCopyFootnote','appearanceSectionOrder',...hideIds.map(id=>'appearance-hide-'+id)]){
    el(id).addEventListener('input',drawPreview);
  }
  const orderDirty=()=>el('appearanceSectionOrder').value!==orderValue()||hideIds.some(id=>el('appearance-hide-'+id).checked!==!!doc?.hero.hidden_sections?.includes(id));
  // All JSON draft edits share revision checks, busy state and error handling.
  async function saveDraft(endpoint, payload, message, afterSave){
    if(busy||!doc)return;
    busy=true;el('appearanceFields').disabled=true;
    try{
      doc=await call('/api/admin/appearance/'+endpoint+'?revision='+encodeURIComponent(doc.revision),'PUT',payload());
      if(afterSave)afterSave();
      drawPublicationState();
      status(message);
    }catch(error){status(error.message);}
    finally{busy=false;el('appearanceFields').disabled=false;}
  }
  el('appearanceSectionSave').onclick=()=>saveDraft('sections',
    ()=>({order:[...el('appearanceSectionOrder').value.split(','),'preparationJourney'],hidden:hiddenValue()}),'حُفظ ترتيب الأقسام كمسودة.');
  function drawButton(){
    el('appearanceButtonLabel').value=doc.hero.button?.label??'تسوق الآن';
    el('appearanceButtonEnabled').checked=!!doc.hero.button?.enabled;
  }
  el('appearancePaletteSave').onclick=()=>saveDraft('palette',
    ()=>({palette:el('appearancePalette').value}),'حُفظت الألوان كمسودة.');
  el('appearanceReadingSave').onclick=()=>saveDraft('reading',
    ()=>({reading_size:el('appearanceReading').value}),'حُفظ حجم النصوص كمسودة.');
  function draftDirty(){
    return el('appearanceReading').value!==(doc?.hero.reading_size||'standard')||el('appearancePalette').value!==(doc?.hero.palette||'fresh')||orderDirty()||el('appearanceButtonLabel').value!==(doc?.hero.button?.label??'تسوق الآن')||el('appearanceButtonEnabled').checked!==!!doc?.hero.button?.enabled||el('appearanceProofFirst').value!==(doc?.hero.proof?.first||'')||el('appearanceProofSecond').value!==(doc?.hero.proof?.second||'')||el('appearanceCopyEyebrow').value!==(doc?.hero.copy?.eyebrow||'')||el('appearanceCopyHeadline').value!==(doc?.hero.copy?.headline||'')||el('appearanceCopySubtitle').value!==(doc?.hero.copy?.subtitle||'')||el('appearanceCopyTagline').value!==(doc?.hero.copy?.tagline||'')||el('appearanceCopyCategoryStyle').value!==(doc?.hero.copy?.category_style||'images')||el('appearanceCopyFootnote').value!==(doc?.hero.copy?.footnote||'');
  }
  function hasUnsavedChanges(){
    return (doc && draftDirty()) || slots.some(slot=>field(slot,'file').files.length);
  }
  function appearanceSignature(snapshot){
    const appearance=snapshot||{};
    return JSON.stringify([
      ...slots.map(slot=>appearance[slot]||''),
      appearance.palette==='olive'?'olive':'fresh',
      appearance.reading_size==='large'?'large':'standard',
      appearance.sections?.filter(id=>id!=='preparationJourney').join(',')||defaultOrder,
      hideIds.filter(id=>appearance.hidden_sections?.includes(id)),
      appearance.button?.enabled?appearance.button.label?.trim()||'':'',
      appearance.proof?.first?.trim()||'',appearance.proof?.second?.trim()||'',
      appearance.copy?.eyebrow?.trim()||'',appearance.copy?.headline?.trim()||'',
      appearance.copy?.subtitle?.trim()||'',appearance.copy?.tagline?.trim()||'',appearance.copy?.category_style?.trim()||'images',appearance.copy?.footnote?.trim()||'',
    ]);
  }
  function drawPublicationState(){
    if(!doc)return;
    const summary=el('appearancePublicationStatus');
    let state='current',message='المسودة تطابق التصميم المنشور.';
    if(hasUnsavedChanges()){
      state='unsaved';message='توجد تعديلات لم تُحفظ في المسودة.';
    }else if(appearanceSignature(doc.hero)!==appearanceSignature(doc.published)){
      state='draft';message='توجد مسودة محفوظة بانتظار النشر.';
    }else if(!doc.published){
      message='المظهر الافتراضي معروض للعملاء.';
    }
    summary.hidden=false;
    summary.dataset.state=state;
    if(summary.textContent!==message)summary.textContent=message;
    el('appearanceRestore').disabled=doc.previous==null;
  }
  el('appearanceCopySave').onclick=()=>saveDraft('copy',
    ()=>({eyebrow:el('appearanceCopyEyebrow').value,headline:el('appearanceCopyHeadline').value,
          subtitle:el('appearanceCopySubtitle').value,tagline:el('appearanceCopyTagline').value,category_style:el('appearanceCopyCategoryStyle').value,footnote:el('appearanceCopyFootnote').value}),
    'حُفظت نصوص الواجهة كمسودة.');
  el('appearanceProofSave').onclick=()=>saveDraft('proof',
    ()=>({first:el('appearanceProofFirst').value,second:el('appearanceProofSecond').value}),
    'حُفظ شريط الثقة كمسودة.');
  el('appearanceButtonSave').onclick=()=>saveDraft('button',
    ()=>({label:el('appearanceButtonLabel').value,enabled:el('appearanceButtonEnabled').checked}),
    'حُفظ الزر كمسودة.',()=>{drawButton();drawPreview();});
  async function load(){
    if(busy)return;
    if(hasUnsavedChanges()&&!confirm('تحديث التصميم وإلغاء التعديلات غير المحفوظة؟'))return;
    busy=true;el('appearanceFields').disabled=true;
    try{
      doc=await call('/api/admin/appearance');el('appearanceReading').value=doc.hero.reading_size||'standard';el('appearancePalette').value=doc.hero.palette||'fresh';drawButton();el('appearanceProofFirst').value=doc.hero.proof?.first||'';el('appearanceProofSecond').value=doc.hero.proof?.second||'';el('appearanceCopyEyebrow').value=doc.hero.copy?.eyebrow||'';el('appearanceCopyHeadline').value=doc.hero.copy?.headline||'';el('appearanceCopySubtitle').value=doc.hero.copy?.subtitle||'';el('appearanceCopyTagline').value=doc.hero.copy?.tagline||'';el('appearanceCopyCategoryStyle').value=doc.hero.copy?.category_style||'images';el('appearanceCopyFootnote').value=doc.hero.copy?.footnote||'';el('appearanceSectionOrder').value=orderValue();for(const id of hideIds)el('appearance-hide-'+id).checked=!!doc.hero.hidden_sections?.includes(id);
      for(const slot of slots){field(slot,'file').value='';render(slot);}
      status('يمكنك نشر التصميم المحفوظ بعد مراجعته.');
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
      const response=await adminFetch('/api/admin/appearance/hero/'+slot+'/image?revision='+encodeURIComponent(doc.revision),'POST',form);
      const result=await response.json();
      if(!response.ok)throw Error(typeof result.detail==='string'?result.detail:'تعذر حفظ الصورة');
      doc=result;field(slot,'file').value='';render(slot);
      status('حُفظت الصورة دون تغيير المتجر المنشور.');
    }catch(error){status(error.message+' — يمكنك تحديث الصور عند تعارض التعديلات.');}
    finally{busy=false;el('appearanceFields').disabled=false;}
  }
  async function publish(action){
    if(busy||!doc)return;
    if(hasUnsavedChanges()){status('احفظ التعديلات المختارة أولًا أو حدّث القائمة.');return;}
    if(!confirm(action==='publish'?'اعتماد التصميم المحفوظ للعملاء؟':'استعادة التصميم المنشور سابقًا؟'))return;
    busy=true;el('appearanceFields').disabled=true;
    try{
      doc=await call('/api/admin/appearance/'+action+'?revision='+encodeURIComponent(doc.revision),'POST');
      drawPublicationState();
      status(action==='publish'?'تم اعتماد التصميم.':'تم استعادة التصميم السابق.');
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
    if(hasUnsavedChanges()){event.preventDefault();event.returnValue='';}
  });
})();
