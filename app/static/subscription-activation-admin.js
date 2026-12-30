'use strict';
(() => {
  const root=document.getElementById('subscriptionActivationSettings');
  if(!root)return;
  const el=id=>document.getElementById(id);
  const endpoints={activation:'/api/admin/subscription-activation',renewal:'/api/admin/subscription-renewal'};
  const availability={activation:false,renewal:false};let mode='activation';
  const verb=()=>mode==='renewal'?'تجديد الاشتراك':'تفعيل الاشتراك';
  let busy=false,preview=null,pending=null,serial=0,uncertain=false;
  const status=t=>{el('activationStatus').textContent=t;};
  const fields=el('activationFields'), confirm=el('activationConfirmed'), save=el('activationSave');
  function controls(){
    fields.disabled=busy||!!pending||!preview;
    save.disabled=busy||(!pending&&(!preview||!confirm.checked));
    save.textContent=pending?'إعادة محاولة '+(mode==='renewal'?'التجديد':'التفعيل')+' بنفس الجدول':verb();
  }
  function dateAt(start,offset){
    const d=new Date(start+'T00:00:00Z');d.setUTCDate(d.getUTCDate()+offset);
    return d.toISOString().slice(0,10);
  }
  function validDate(value){
    if(typeof value!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(value))return false;
    const d=new Date(value+'T00:00:00Z');
    return Number.isFinite(d.getTime())&&d.toISOString().slice(0,10)===value;
  }
  function reveal(){
    el('subscriptionContractsSettings').open=true;root.hidden=false;root.open=true;
    root.querySelector('summary').focus();root.scrollIntoView({block:'nearest'});
  }
  function clearDraft(){
    preview=null;el('activationAddress').value='';confirm.checked=false;
    el('activationDates').replaceChildren();
  }
  async function open(id,kind='activation',name=''){
    if(busy||pending){reveal();return;}
    if(!availability[kind]||typeof id!=='string'||!/^[A-Za-z0-9_-]{1,100}$/.test(id))return;
    mode=kind;root.querySelector('summary').textContent=verb();
    el('activationSummary').textContent='';
    el('activationContract').textContent='المشترك: '+(typeof name==='string'&&name.trim()?name+' · ':'')+id;
    const current=++serial;clearDraft();reveal();controls();status('جارٍ تحميل الاتفاق…');
    try{
      const p=await call(endpoints[mode]+'/'+encodeURIComponent(id)+'/preview');
      if(current!==serial)return;
      const span=(Date.parse(p.end_date)-Date.parse(p.start_date))/86400000;
      if((mode==='renewal'&&(!Number.isSafeInteger(p.index)||p.index<1||p.index>1200))||
        p.contract_id!==id||typeof p.city_id!=='string'||!p.city_id.trim()||p.city_id.length>80||
        !validDate(p.start_date)||!validDate(p.end_date)||!Number.isInteger(span)||span<1||span>31||
        !Number.isInteger(p.delivery_count)||p.delivery_count<1||p.delivery_count>Math.min(span,28)||
        !Number.isSafeInteger(p.due_halalas)||p.due_halalas<=0)throw Error();
      preview=p;
      el('activationSummary').textContent='الفترة '+(mode==='renewal'?p.index+1:1)+': '+p.start_date+' إلى '+dateAt(p.end_date,-1)+' · المدينة: '+p.city_id+' · عدد التوصيلات: '+p.delivery_count+' · المستحق: '+money(p.due_halalas)+' ر.س'+(Number.isSafeInteger(p.balance_halalas)?' · المتبقي من الدورة الأولى: '+money(p.balance_halalas)+' ر.س':'');
      for(let i=0;i<p.delivery_count;i++){
        const label=document.createElement('label');label.textContent='التوصيل '+(i+1);
        const input=document.createElement('input');input.type='date';input.required=true;
        input.min=p.start_date;input.max=dateAt(p.end_date,-1);
        input.value=(Array.isArray(p.delivery_dates)&&validDate(p.delivery_dates[i]))?p.delivery_dates[i]:dateAt(p.start_date,Math.floor(i*span/p.delivery_count));
        label.append(input);el('activationDates').append(label);
      }
      status('راجع المواعيد المقترحة وعدّلها حسب اتفاق العميل.');
    }catch{if(current===serial)status('تعذّر تحميل اتفاق صالح لـ'+verb()+'.');}
    finally{if(current===serial)controls();}
  }
  el('activationForm').addEventListener('input',event=>{if(event.target!==confirm)confirm.checked=false;controls();});
  confirm.addEventListener('change',controls);
  el('activationForm').addEventListener('submit',async event=>{
    event.preventDefault();
    if(busy||(!pending&&(!preview||!confirm.checked)))return;
    if(!pending){
      if(!el('activationForm').reportValidity())return;
      const inputs=Array.from(el('activationDates').querySelectorAll('input'));
      const address=el('activationAddress').value.trim();
      if(address.length<5||address.length>500||/[\x00-\x1f\x7f-\x9f]/.test(el('activationAddress').value)){
        confirm.checked=false;controls();status('أدخل عنوانًا واضحًا من 5 إلى 500 حرف في سطر واحد.');el('activationAddress').focus();return;
      }
      if(inputs.length!==preview.delivery_count){confirm.checked=false;controls();status('راجع عدد مواعيد التوصيل.');return;}
      const seen=new Set();
      for(const input of inputs){
        if(!validDate(input.value)||input.value<preview.start_date||input.value>=preview.end_date){
          confirm.checked=false;controls();status('اختر تاريخًا داخل فترة الاشتراك.');input.focus();return;
        }
        if(seen.has(input.value)){confirm.checked=false;controls();status('اختر تاريخًا مختلفًا لكل توصيل.');input.focus();return;}
        seen.add(input.value);
      }
      const dates=inputs.map(n=>n.value).sort();
      pending={id:preview.contract_id,base:endpoints[mode],body:{...(mode==='renewal'?{index:preview.index}:{}),dates,city_id:preview.city_id,address,confirmed:true,payment_override:el('activationPaymentOverride')?.checked===true}};
    }
    busy=true;controls();status('جارٍ '+verb()+'…');
    try{
      const response=await adminFetch(pending.base+'/'+encodeURIComponent(pending.id),'POST',pending.body);
      if(!response.ok){
        if(!uncertain&&[409,422].includes(response.status)){
          pending=null;confirm.checked=false;
          if(response.status===409){clearDraft();status('تغيّر الاتفاق أو حالة الاشتراك. أعد اختيار المشترك لتحميل اتفاق حديث.');}
          else status('راجع المواعيد والعنوان قبل إعادة المحاولة.');
          return;
        }
        throw Error();
      }
      const result=await response.json();
      if(typeof result.cycle_id!=='string'||!result.cycle_id)throw Error();
      pending=null;uncertain=false;clearDraft();status(mode==='renewal'?'تم التجديد وجدولة الفترة التالية.':'تم التفعيل وجدولة الفترة الأولى.');
      el('subscriptionContractRefresh').click();
    }catch{uncertain=true;status('لم يتم التحقق من نتيجة '+verb()+'. أعد المحاولة بنفس الجدول، أو راجع الاشتراك قبل بدء عملية أخرى.');}
    finally{busy=false;controls();}
  });
  window.addEventListener('beforeunload',event=>{if(pending){event.preventDefault();event.returnValue='';}});
  window.leafreefActivation={open:(id,name)=>open(id,'activation',name),available:()=>availability.activation};
  window.leafreefRenewal={open:(id,name)=>open(id,'renewal',name),available:()=>availability.renewal};
  for(const kind of Object.keys(endpoints))call(endpoints[kind]+'/availability').then(v=>{availability[kind]=v.ready===true;if(availability[kind]&&el('subscriptionContractsSettings').open)el('subscriptionContractRefresh').click();}).catch(()=>{availability[kind]=false;});
})();
