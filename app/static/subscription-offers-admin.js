'use strict';
(() => {
  const el=id=>document.getElementById(id);
  const root=el('subscriptionOffersSettings');
  if(!root)return;
  const url='/api/admin/subscription-offers';
  const fields=el('subscriptionOffersFields'),list=el('subscriptionOffersList');
  let doc=null,busy=false,dirty=false;
  const status=message=>{el('subscriptionOffersStatus').textContent=message;};
  function planRow(plan){
    const row=document.createElement('fieldset');
    row.className='appearanceGroup';
    row.dataset.planId=plan.id;
    row.innerHTML='<legend>باقة اشتراك</legend>'+
      '<label>اسم الباقة<input data-field="name" maxlength="80" required></label>'+
      '<label>محتويات الباقة وتفاصيلها<textarea data-field="description" maxlength="400" required></textarea>'+
      '<label>الفترة<select data-field="cadence"><option value="weekly">أسبوعية</option><option value="monthly">شهرية</option></select></label>'+
      '<label>عدد التوصيلات في الفترة<input data-field="deliveries" type="number" min="1" max="31" step="1" required></label>'+
      '<label>إجمالي السعر (ر.س)<input data-field="price_halalas" type="number" min="0.01" max="10000" step="0.01" required></label>'+
      '<label class="inlineOption"><input type="checkbox" data-field="delivery_included"> السعر شامل التوصيل</label>'+
      '<label class="inlineOption"><input type="checkbox" data-field="enabled"> إظهار الباقة</label>'+
      '<button type="button" class="button outline">حذف الباقة</button>';
    for(const input of row.querySelectorAll('[data-field]')){
      const key=input.dataset.field;
      if(input.type==='checkbox')input.checked=plan[key]===true;
      else input.value=key==='price_halalas'?money(plan[key]):(plan[key]??'');
    }
    row.querySelector('button').onclick=()=>{if(confirm('حذف الباقة من القائمة؟')){row.remove();dirty=true;}};
    list.append(row);
  }
  function render(){
    el('subscriptionOffersEnabled').checked=doc.offers.enabled;
    el('subscriptionOffersHeadline').value=doc.offers.headline;
    el('subscriptionOffersDescription').value=doc.offers.description;
    list.replaceChildren();
    doc.offers.plans.forEach(planRow);
    dirty=false;
  }
  async function load(){
    if(busy||dirty&&!confirm('تجاهل تعديلات الباقات غير المحفوظة؟'))return;
    busy=true;fields.disabled=true;
    try{doc=await call(url);render();status('تم تحميل الباقات.');}
    catch(error){status(error.message);}
    finally{busy=false;fields.disabled=!doc;}
  }
  el('subscriptionOfferAdd').onclick=()=>{
    if(list.children.length>=20){status('يمكن إضافة 20 باقة كحد أقصى.');return;}
    planRow({id:crypto.randomUUID(),cadence:'weekly',deliveries:1,enabled:false,delivery_included:false});
    dirty=true;
    list.lastElementChild.querySelector('input').focus();
  };
  fields.addEventListener('input',()=>{dirty=true;});
  el('subscriptionOffersSave').onclick=async()=>{
    if(busy||!doc)return;
    for(const control of fields.querySelectorAll('input,textarea,select')){
      if(!control.reportValidity())return;
    }
    const plans=Array.from(list.children,row=>{
      const get=key=>row.querySelector('[data-field="'+key+'"]');
      return {id:row.dataset.planId,name:get('name').value.trim(),description:get('description').value.trim(),
        cadence:get('cadence').value,deliveries:Number(get('deliveries').value),
        price_halalas:Math.round(Number(get('price_halalas').value)*100),
        delivery_included:get('delivery_included').checked,enabled:get('enabled').checked};
    });
    const offers={enabled:el('subscriptionOffersEnabled').checked,headline:el('subscriptionOffersHeadline').value.trim(),
      description:el('subscriptionOffersDescription').value.trim(),plans};
    if(offers.enabled&&!confirm('اعتماد ظهور الباقات المفعلة للعملاء للاستفسار فقط؟'))return;
    busy=true;fields.disabled=true;
    try{
      doc=await call(url+'?revision='+encodeURIComponent(doc.revision),'PUT',offers);
      render();status('تم حفظ الباقات. لا تُنشأ اشتراكات أو مدفوعات تلقائية.');
    }catch(error){status(error.message);}
    finally{busy=false;fields.disabled=false;}
  };
  root.addEventListener('toggle',()=>{if(root.open&&!doc)load();});
  el('subscriptionOffersRefresh').onclick=load;
  window.addEventListener('beforeunload',event=>{if(dirty){event.preventDefault();event.returnValue='';}});
})();
