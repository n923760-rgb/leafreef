'use strict';
(() => {
  const root=document.getElementById('bannerSettings');
  if(!root)return;
  const el=id=>document.getElementById(id);
  let doc=null, selected=null, busy=false, previewURL=null;
  const status=msg=>{el('bannerStatus').textContent=msg;};
  async function request(path,method='GET',body){
    const response=await adminFetch('/api/admin/banners'+path,method,body);
    const result=await response.json();
    if(!response.ok)throw Error(typeof result.detail==='string'?result.detail:'تعذر الحفظ؛ تحقق من الحقول وحاول مجددًا');
    return result;
  }
  function preview(){
    if(previewURL){URL.revokeObjectURL(previewURL);previewURL=null;}
    const file=el('bannerFile').files[0];
    if(file)previewURL=URL.createObjectURL(file);
    const item=doc?.items.find(x=>x.id===selected);
    const img=el('bannerPreviewImage');
    img.src=previewURL||item?.image||'';img.hidden=!img.getAttribute('src');
    img.alt=el('bannerAlt').value||el('bannerTitle').value;
    img.style.objectFit=el('bannerFit').value;img.style.objectPosition=el('bannerPosition').value;
    el('bannerPreviewTitle').textContent=el('bannerTitle').value||'عنوان البنر';
    el('bannerPreviewText').textContent=el('bannerText').value;
    const action=el('bannerPreviewAction');
    const actionLabel=el('bannerActionLabel').value.trim();
    action.firstElementChild.textContent=actionLabel;
    action.hidden=!actionLabel;
  }
  function edit(item){
    selected=item?.id||null;
    el('bannerForm').reset();
    for(const [key,id] of Object.entries({title:'bannerTitle',text:'bannerText',alt:'bannerAlt',sort:'bannerSort',fit:'bannerFit',position:'bannerPosition'}))
      el(id).value=item?.[key]??({sort:doc?.items.length||0,fit:'cover',position:'center'}[key]??'');
    el('bannerEnabled').checked=!!item?.enabled;
    el('bannerActionLabel').value=item?.action_label||'';
    const destination=el('bannerActionCategory');
    const savedCategory=item?.action_category_id||'';
    destination.replaceChildren(new Option('جميع المنتجات',''));
    for(const category of (typeof data==='undefined'?[]:data?.categories||[])){
      if(category.enabled&&!category.archived)destination.add(new Option(category.name,category.id));
    }
    if(savedCategory&&![...destination.options].some(option=>option.value===savedCategory)){
      destination.add(new Option('القسم المحدد غير متاح حاليًا',savedCategory));
    }
    destination.value=savedCategory;
    el('bannerStartsAt').value=item?.starts_at||'';
    el('bannerEndsAt').value=item?.ends_at||'';
    el('bannerSchedule').open=!!(item?.starts_at||item?.ends_at);
    const visibilityButton=el('bannerQuickVisibility');
    visibilityButton.hidden=!item?.image;
    visibilityButton.textContent=item?.enabled?'إخفاء البنر':'تفعيل البنر';
    el('bannerArchive').hidden=!item;
    el('bannerDuplicate').hidden=!item;
    el('bannerDuplicate').disabled=!doc.can_add;
    el('bannerEditorTitle').textContent=item?'تعديل البنر':'بنر جديد';
    preview();
  }
  const visibilityLabels={hidden:'مخفي',scheduled:'مجدول',visible:'ظاهر الآن',ended:'منتهي'};
  function list(){
    const box=el('bannerList'), archive=el('bannerArchivedItems');
    box.replaceChildren();archive.replaceChildren();
    for(const item of [...doc.items].sort((a,b)=>a.sort-b.sort||a.id.localeCompare(b.id))){
      const row=document.createElement('button');row.type='button';row.className='button outline bannerListItem';
      if(item.archived){
        row.className='button outline';
        row.textContent='استعادة '+item.title;
        row.onclick=()=>setArchive(item,false);
        archive.append(row);
      }else{
        row.textContent=item.title+' · '+(visibilityLabels[item.visibility_state]||'الحالة غير متاحة')+' · ترتيب '+item.sort;
        row.onclick=()=>{if(!busy&&confirmDiscard())edit(item);};box.append(row);
      }
    }
    if(!box.childElementCount)box.textContent='لا توجد بنرات خارج الأرشيف.';
    if(!archive.childElementCount)archive.textContent='لا توجد بنرات مؤرشفة.';
    el('bannerNew').disabled=!doc.can_add||busy;
  }
  let dirty=false;
  function confirmDiscard(){if(dirty&&!window.confirm('ترك التعديلات غير المحفوظة؟'))return false;dirty=false;return true;}
  async function load(){
    if(busy||!confirmDiscard())return;
    busy=true;el('bannerFields').disabled=true;
    try{doc=await request('');list();edit(null);status('تتحدّث حالة الظهور عند الحفظ أو تحديث القائمة.');}
    catch(error){status(error.message);}
    finally{busy=false;el('bannerFields').disabled=!doc;el('bannerNew').disabled=!doc||!doc.can_add;}
  }
  root.addEventListener('toggle',()=>{if(root.open&&!doc)load();});
  el('bannerRefresh').onclick=load;
  el('bannerNew').onclick=()=>{if(!busy&&confirmDiscard())edit(null);};
  async function setArchive(item, archived){
    if(busy||!item)return;
    if(dirty){status('احفظ تعديلات البنر أولًا.');return;}
    busy=true;el('bannerFields').disabled=true;
    try{
      doc=await request('/'+item.id+'/archive','PATCH',{revision:doc.revision,archived});
      list();
      if(archived){edit(null);el('bannerArchiveList').open=true;}
      else edit(doc.items.find(candidate=>candidate.id===item.id));
      status(archived?'تمت أرشفة البنر':'استُعيد البنر كمسودة مخفية');
    }catch(error){status(error.message);}
    finally{
      busy=false;el('bannerFields').disabled=false;el('bannerNew').disabled=!doc.can_add;
    }
  }
  el('bannerArchive').onclick=()=>setArchive(doc.items.find(item=>item.id===selected),true);
  el('bannerQuickVisibility').onclick=async()=>{
    const item=doc?.items.find(candidate=>candidate.id===selected);
    if(busy||!item)return;
    if(dirty){status('احفظ تعديلات البنر أولًا قبل تغيير ظهوره.');return;}
    busy=true;el('bannerFields').disabled=true;
    try{
      doc=await request('/'+selected+'/visibility','PATCH',{revision:doc.revision,enabled:!item.enabled});
      const saved=doc.items.find(candidate=>candidate.id===selected);
      list();edit(saved);
      status('حُدّث ظهور البنر · '+visibilityLabels[saved.visibility_state]);
    }catch(error){status(error.message);}
    finally{
      busy=false;el('bannerFields').disabled=false;el('bannerNew').disabled=!doc.can_add;
      el('bannerQuickVisibility').focus();
    }
  };
  el('bannerDuplicate').onclick=async()=>{
    if(busy||!selected||!doc.can_add)return;
    if(dirty&&!window.confirm('نسخ البنر المحفوظ وترك التعديلات غير المحفوظة؟'))return;
    busy=true;el('bannerFields').disabled=true;
    try{
      const previousIds=new Set(doc.items.map(item=>item.id));
      doc=await request('/'+selected+'/duplicate?revision='+encodeURIComponent(doc.revision),'POST');
      dirty=false;list();edit(doc.items.find(item=>!previousIds.has(item.id)));
      status('تم النسخ كمسودة مخفية');
    }catch(error){status(error.message);}
    finally{
      busy=false;el('bannerFields').disabled=false;el('bannerNew').disabled=!doc.can_add;
    }
  };
  el('bannerForm').addEventListener('input',()=>{dirty=true;preview();});
  el('bannerFile').addEventListener('change',()=>{dirty=true;preview();});
  window.addEventListener('beforeunload',event=>{if(dirty){event.preventDefault();event.returnValue='';}});
  el('bannerForm').addEventListener('submit',async event=>{
    event.preventDefault();if(busy||!doc)return;
    const file=el('bannerFile').files[0];
    if(file&&(!['image/jpeg','image/png','image/webp'].includes(file.type)||file.size>3*1024*1024)){status('اختر JPG أو PNG أو WEBP بحد أقصى 3 ميجابايت');return;}
    const values={title:el('bannerTitle').value.trim(),text:el('bannerText').value.trim(),alt:el('bannerAlt').value.trim(),
      sort:Number(el('bannerSort').value),fit:el('bannerFit').value,position:el('bannerPosition').value,enabled:el('bannerEnabled').checked};
    values.action_category_id=el('bannerActionCategory').value||null;
    values.action_label=el('bannerActionLabel').value.trim()||null;
    values.starts_at=el('bannerStartsAt').value||null;
    values.ends_at=el('bannerEndsAt').value||null;
    if(values.starts_at&&values.ends_at&&values.starts_at>=values.ends_at){status('وقت انتهاء البنر يجب أن يكون بعد وقت بدايته');return;}
    if(!values.title){status('اكتب عنوان البنر');return;}
    if(values.enabled&&!file&&!doc.items.find(x=>x.id===selected)?.image){status('ارفع صورة قبل إظهار البنر');return;}
    busy=true;el('bannerFields').disabled=true;status('جارٍ الحفظ…');
    let created=false;
    try{
      if(!selected){
        const previous=new Set(doc.items.map(x=>x.id));
        doc=await request('','POST',{...values,enabled:false,revision:doc.revision});
        selected=doc.items.find(x=>!previous.has(x.id)).id;created=true;
      }
      if(file){
        const form=new FormData();form.append('image',file);
        doc=await request('/'+selected+'/image?revision='+doc.revision,'POST',form);
        el('bannerFile').value='';
      }
      doc=await request('/'+selected,'PUT',{...values,revision:doc.revision});
      const saved=doc.items.find(x=>x.id===selected);
      dirty=false;list();edit(saved);
      status('حُفظ البنر · '+(visibilityLabels[saved.visibility_state]||'الحالة غير متاحة'));
    }catch(error){list();status((created?'حُفظت مسودة مخفية. ':'')+error.message+' — تعديلاتك باقية؛ عند تعارض التعديل حدّث القائمة.');}
    finally{busy=false;el('bannerFields').disabled=false;el('bannerNew').disabled=!doc.can_add;}
  });
})();
