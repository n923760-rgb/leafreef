'use strict';
(() => {
  const el=id=>document.getElementById(id),root=el('subscriptionCollectionSettings');
  if(!root)return;
  const base='/api/admin/subscription-collection',form=el('collectionForm'),fields=el('collectionFields');
  const amount=el('collectionAmount'),confirm=el('collectionConfirmed'),save=el('collectionSave');
  let ready=false,busy=false,selected=null,pending=null,uncertain=false;
  const status=t=>{el('collectionStatus').textContent=t;};
  function halalas(value){
    // Decimal separator only: grouping, signs, exponent notation and rounding are not accepted.
    value=value.replace(/[٠-٩]/g,d=>String(d.charCodeAt(0)-0x660))
      .replace(/[۰-۹]/g,d=>String(d.charCodeAt(0)-0x6f0)).replace(/٫/g,'.');
    if(value!==value.trim()||!/^\d{1,7}(?:\.\d{1,2})?$/.test(value))return null;
    const [whole,fraction='']=value.split('.');
    return Number(whole)*100+Number(fraction.padEnd(2,'0'));
  }
  function controls(){
    const n=halalas(amount.value);
    const hint=el('collectionAmountHint');
    let message='';
    if(selected&&!pending){
      if(!n)message='أدخل مبلغًا موجبًا بالريال (مثل ٢٥٫٥٠ أو 25.50)، دون فواصل آلاف.';
      else if(n>selected.remaining)message='المبلغ أكبر من المتبقي: '+money(selected.remaining)+' ر.س';
      else message='المتبقي بعد تسجيل الدفعة: '+money(selected.remaining-n)+' ر.س';
    }
    if(hint.textContent!==message)hint.textContent=message;
    fields.disabled=busy||!!pending||!selected;
    save.disabled=busy||(!pending&&(!selected||!confirm.checked||!n||n>selected.remaining));
    save.textContent=pending?'إعادة محاولة تسجيل نفس الدفعة':'تسجيل المبلغ المستلم';
  }
  function open(contract,cycle){
    if(!ready||busy||pending||!Number.isSafeInteger(cycle.remaining_halalas)||cycle.remaining_halalas<=0)return;
    selected={contract,cycle:cycle.id,remaining:cycle.remaining_halalas};
    root.hidden=false;root.open=true;
    el('collectionSummary').textContent='المتبقي للدورة '+(cycle.index+1)+': '+money(selected.remaining)+' ر.س';
    amount.value=(selected.remaining/100).toFixed(2);confirm.checked=false;
    status('سجّل فقط المبلغ الذي استلمته فعليًا.');controls();
    amount.focus();
  }
  form.addEventListener('input',event=>{if(event.target!==confirm)confirm.checked=false;controls();});
  confirm.addEventListener('change',controls);
  form.addEventListener('submit',async event=>{
    event.preventDefault();
    if(busy||(!pending&&(!selected||!confirm.checked)))return;
    if(!pending){
      const n=halalas(amount.value);
      if(!n||n>selected.remaining)return;
      pending={url:base+'/'+encodeURIComponent(selected.contract)+'/'+encodeURIComponent(selected.cycle),
        body:{request_id:crypto.randomUUID(),amount_halalas:n,receipt_verified:true}};
    }
    busy=true;controls();status('جارٍ تسجيل التحصيل…');
    try{
      const response=await adminFetch(pending.url,'POST',pending.body);
      if(!response.ok){
        if(!uncertain&&[409,422].includes(response.status)){
          pending=null;selected=null;confirm.checked=false;
          status('لم تُسجل الدفعة. حدّث الاشتراك وراجع الرصيد قبل المحاولة.');return;
        }
        throw Error();
      }
      const result=await response.json();
      if(typeof result.payment_id!=='string'||!result.payment_id)throw Error();
      pending=null;selected=null;uncertain=false;amount.value='';confirm.checked=false;
      status('تم تسجيل التحصيل. المرجع: '+result.payment_id);
      try{el('subscriptionContractRefresh').click();}catch{/* Confirmed receipt remains successful even if refresh fails. */}
    }catch{
      uncertain=true;status('نتيجة التحصيل غير مؤكدة. أعد المحاولة بنفس الدفعة ولا تسجل دفعة جديدة. المرجع: '+pending.body.request_id);
    }finally{busy=false;controls();}
  });
  window.addEventListener('beforeunload',event=>{if(pending){event.preventDefault();event.returnValue='';}});
  window.leafreefCollection={open,available:()=>ready};
  call(base+'/availability').then(v=>{ready=v.ready===true;if(ready&&el('subscriptionContractsSettings').open)el('subscriptionContractRefresh').click();}).catch(()=>{ready=false;});
})();
