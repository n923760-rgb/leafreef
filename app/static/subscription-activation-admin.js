'use strict';
(() => {
  const root=document.getElementById('subscriptionActivationSettings');
  if(!root)return;
  const el=id=>document.getElementById(id);
  const base='/api/admin/subscription-activation';
  let ready=false,busy=false,preview=null,pending=null,serial=0,uncertain=false;
  const status=t=>{el('activationStatus').textContent=t;};
  const fields=el('activationFields'), confirm=el('activationConfirmed'), save=el('activationSave');
  function controls(){
    fields.disabled=busy||!!pending||!preview;
    save.disabled=busy||(!pending&&(!preview||!confirm.checked));
    save.textContent=pending?'إعادة محاولة التفعيل بنفس الجدول':'تفعيل الاشتراك';
  }
  function dateAt(start,offset){
    const d=new Date(start+'T00:00:00Z');d.setUTCDate(d.getUTCDate()+offset);
    return d.toISOString().slice(0,10);
  }
  async function open(id){
    if(!ready||busy||pending)return;
    const current=++serial;preview=null;root.hidden=false;root.open=true;
    el('activationAddress').value='';confirm.checked=false;
    el('activationDates').replaceChildren();controls();status('جارٍ تحميل الاتفاق…');
    try{
      const p=await call(base+'/'+encodeURIComponent(id)+'/preview');
      if(current!==serial)return;
      const span=(Date.parse(p.end_date)-Date.parse(p.start_date))/86400000;
      if(p.contract_id!==id||!Number.isInteger(span)||span<1||span>31||
        !Number.isInteger(p.delivery_count)||p.delivery_count<1||p.delivery_count>span||
        !Number.isSafeInteger(p.due_halalas)||p.due_halalas<=0)throw Error();
      preview=p;
      el('activationSummary').textContent='الدورة: '+p.start_date+' إلى '+dateAt(p.end_date,-1)+' · المستحق: '+money(p.due_halalas)+' ر.س';
      for(let i=0;i<p.delivery_count;i++){
        const label=document.createElement('label');label.textContent='التوصيل '+(i+1);
        const input=document.createElement('input');input.type='date';input.required=true;
        input.min=p.start_date;input.max=dateAt(p.end_date,-1);
        input.value=dateAt(p.start_date,Math.floor(i*span/p.delivery_count));
        label.append(input);el('activationDates').append(label);
      }
      status('راجع المواعيد المقترحة وعدّلها حسب اتفاق العميل.');
    }catch{status('تعذّر تحميل اتفاق صالح للتفعيل.');}
    finally{controls();}
  }
  el('activationForm').addEventListener('input',event=>{if(event.target!==confirm)confirm.checked=false;controls();});
  confirm.addEventListener('change',controls);
  el('activationForm').addEventListener('submit',async event=>{
    event.preventDefault();
    if(busy||(!pending&&(!preview||!confirm.checked)))return;
    if(!pending){
      if(!el('activationForm').reportValidity())return;
      const dates=Array.from(el('activationDates').querySelectorAll('input'),n=>n.value).sort();
      if(new Set(dates).size!==dates.length){status('اختر تاريخًا مختلفًا لكل توصيل.');return;}
      pending={id:preview.contract_id,body:{dates,city_id:preview.city_id,address:el('activationAddress').value.trim(),confirmed:true}};
    }
    busy=true;controls();status('جارٍ التفعيل…');
    try{
      const response=await adminFetch(base+'/'+encodeURIComponent(pending.id),'POST',pending.body);
      if(!response.ok){
        if(!uncertain&&[409,422].includes(response.status)){
          pending=null;confirm.checked=false;status('راجع المواعيد والعنوان وحالة العقد قبل إعادة المحاولة.');return;
        }
        throw Error();
      }
      const result=await response.json();
      if(typeof result.cycle_id!=='string'||!result.cycle_id)throw Error();
      pending=null;uncertain=false;preview=null;el('activationAddress').value='';confirm.checked=false;
      el('activationDates').replaceChildren();status('تم التفعيل وجدولة الدورة الأولى.');
      el('subscriptionContractRefresh').click();
    }catch{uncertain=true;status('لم يتم التحقق من نتيجة التفعيل. أعد المحاولة بنفس الجدول، أو راجع العقد قبل بدء عملية أخرى.');}
    finally{busy=false;controls();}
  });
  window.addEventListener('beforeunload',event=>{if(pending){event.preventDefault();event.returnValue='';}});
  window.leafreefActivation={open,available:()=>ready};
  call(base+'/availability').then(v=>{ready=v.ready===true;if(ready&&el('subscriptionContractsSettings').open)el('subscriptionContractRefresh').click();}).catch(()=>{ready=false;});
})();
