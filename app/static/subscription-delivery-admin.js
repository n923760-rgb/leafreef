'use strict';
(() => {
  const el=id=>document.getElementById(id),dialog=el('subscriptionDeliveryDialog');
  if(!dialog)return;
  const privateView=el('subscriptionDeliveryPrivate'),status=el('subscriptionDeliveryStatus'),advance=el('subscriptionDeliveryAdvance');
  const base='/api/admin/subscription-deliveries';
  const next={scheduled:'preparing',preparing:'delivering',delivering:'delivered'};
  const labels={scheduled:'مجدول',preparing:'قيد التجهيز',delivering:'قيد التوصيل',delivered:'تم التوصيل',canceled:'ملغاة'};
  const actions={preparing:'بدء التجهيز',delivering:'تسجيل الخروج للتوصيل',delivered:'تأكيد التسليم'};
  let epoch=0,selection=null,busy=false;
  const id=v=>typeof v==='string'&&/^[A-Za-z0-9_-]{1,100}$/.test(v);
  const text=v=>typeof v==='string'&&v.trim().length>0;
  function erase(){
    ++epoch;selection=null;privateView.replaceChildren();privateView.hidden=true;
    advance.hidden=true;advance.disabled=true;status.textContent='';
  }
  function reset(){
    erase();
    if(dialog.open)dialog.close();
  }
  async function ready(){
    try{return (await call(base+'/availability'))?.ready===true;}catch{return false;}
  }
  function endpoint(d){return base+'/'+[d.contract_id,d.cycle_id,d.id].map(encodeURIComponent).join('/');}
  function render(d){
    const list=document.createElement('dl');
    for(const [label,value] of [['العميل',d.customer_name],['الجوال',d.customer_phone],['المدينة',d.city_id],
      ['العنوان المحفوظ',d.address],['تاريخ الشحنة',d.date],['الحالة',labels[d.status]]]){
      const dt=document.createElement('dt'),dd=document.createElement('dd');
      dt.textContent=label;dd.textContent=value;list.append(dt,dd);
    }
    privateView.replaceChildren(list);privateView.hidden=false;
  }
  async function open(d,refresh){
    if(busy||!d||d.requires_review||![d.id,d.cycle_id,d.contract_id].every(id)||!Object.hasOwn(next,d.status))return;
    erase();
    const token=epoch,url=endpoint(d);
    if(!dialog.open)dialog.showModal();
    status.textContent='جارٍ تحميل تفاصيل الشحنة…';
    try{
      const data=await call(url);
      if(epoch!==token||!dialog.open)return;
      if(!data||data.id!==d.id||data.cycle_id!==d.cycle_id||data.contract_id!==d.contract_id||
        data.date!==d.date||!Object.hasOwn(labels,data.status)||
        ![data.customer_name,data.customer_phone,data.city_id,data.address].every(text)||
        (data.next_status!==null&&(!Object.hasOwn(next,data.status)||data.next_status!==next[data.status])))throw Error();
      render(data);
      if(data.status!==d.status){status.textContent='تغيّرت حالة الشحنة. أغلق التفاصيل وحدّث الكشف.';return;}
      if(data.next_status===null){status.textContent='لا يوجد إجراء متاح لهذه الشحنة.';return;}
      selection={url,id:d.id,expected:data.status,target:data.next_status,refresh};
      advance.textContent=actions[data.next_status];advance.hidden=false;advance.disabled=false;
      status.textContent='راجع البيانات قبل تأكيد الإجراء.';
    }catch{
      if(epoch===token&&dialog.open)status.textContent='تعذّر تحميل تفاصيل الشحنة. أغلق النافذة وحدّث الكشف.';
    }
  }
  advance.addEventListener('click',async()=>{
    if(busy||!selection||!dialog.open||advance.disabled)return;
    const command=selection;
    if(!window.confirm(actions[command.target]+' لهذه الشحنة؟'))return;
    busy=true;advance.disabled=true;status.textContent='جارٍ تسجيل الحالة…';
    let message;
    try{
      const result=await call(command.url,'POST',{expected:command.expected,target:command.target,confirmed:true});
      if(result?.id!==command.id||result.status!==command.target)throw Error();
      message='تم تحديث حالة الشحنة.';
    }catch{
      message='تعذّر التحقق من نتيجة التحديث. راجع الحالة الجديدة قبل أي محاولة أخرى.';
    }
    try{
      reset();await command.refresh(message);
    }finally{busy=false;}
  });
  el('subscriptionDeliveryClose').addEventListener('click',reset);
  dialog.addEventListener('close',()=>{if(!dialog.open)erase();});
  window.addEventListener('pagehide',reset);
  window.leafreefDeliveryOperations={ready,open,reset};
})();
