'use strict';
(() => {
  const el=id=>document.getElementById(id);
  const root=el('subscriptionEnrollmentSettings');
  if(!root)return;
  const base='/api/admin/subscription-enrollment', offers='/api/admin/subscription-offers';
  const form=el('enrollmentForm'), fields=el('enrollmentFields'), preview=el('enrollmentPreview');
  const planSelect=el('enrollmentPlan'), citySelect=el('enrollmentCity'), choicesBox=el('enrollmentChoices');
  const confirmed=el('enrollmentConfirmed'), accept=el('enrollmentAccept'), refresh=el('enrollmentRefresh');
  let metadata=null, choices=[], cities=[], busy=false, quote=null, pending=null, uncertain=false;
  const status=message=>{el('enrollmentStatus').textContent=message;};
  const node=(tag,value)=>{const n=document.createElement(tag);if(value!==undefined)n.textContent=value;return n;};
  const key=line=>JSON.stringify([line.product_id,line.variant_id,line.modifier_id||'']);
  const selectedPlan=()=>metadata?.offers.plans.find(p=>p.id===planSelect.value&&p.enabled);
  const checked=()=>Array.from(choicesBox.querySelectorAll('input:checked'),n=>JSON.parse(n.value));
  const today=()=>{
    const parts=new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Riyadh',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());
    const part=type=>parts.find(p=>p.type===type).value;
    return part('year')+'-'+part('month')+'-'+part('day');
  };
  const needed=()=>selectedPlan()?.selection?.pick_count||0;
  const sar=n=>money(n)+' ر.س';
  function controls(){
    fields.disabled=busy||!!pending||!metadata;
    refresh.disabled=busy||!!pending;
    confirmed.disabled=busy||!!pending;
    accept.disabled=busy||(!pending&&(!quote||!confirmed.checked));
    accept.textContent=pending?'إعادة محاولة الحفظ بنفس الاتفاق':'حفظ الاشتراك بانتظار التفعيل';
    el('enrollmentQuote').disabled=busy||!!pending||!metadata||!selectedPlan()||!citySelect.value||checked().length!==needed();
  }
  function invalidate(){
    if(pending)return;
    quote=null;confirmed.checked=false;preview.hidden=true;
    el('enrollmentTerms').replaceChildren();controls();
  }
  function option(select,value,label){
    const n=node('option',label);n.value=value;select.append(n);
  }
  function planChanged(){
    citySelect.replaceChildren();option(citySelect,'','اختر المدينة');
    choicesBox.replaceChildren();
    const plan=selectedPlan();
    if(plan){
      for(const city of cities){
        if(city.enabled&&(!plan.city_ids.length||plan.city_ids.includes(city.id)))option(citySelect,city.id,city.city);
      }
      if(needed()){
        choicesBox.append(node('p','اختر '+needed()+' من المنتجات المتاحة لكل توصيل.'));
        const allowed=new Set(plan.selection.choices.map(key));
        let count=0;
        for(const choice of choices){
          if(!allowed.has(key(choice)))continue;
          const label=node('label');label.className='inlineOption';
          const input=node('input');input.type='checkbox';input.value=key(choice);
          label.append(input,String(choice.label));choicesBox.append(label);count++;
        }
        if(count<needed())choicesBox.append(node('p','خيارات الباقة غير كافية حاليًا. راجع إعدادات الباقة.'));
      }
    }
    invalidate();
  }
  async function load(){
    if(busy||pending)return;
    el('enrollmentAnchor').min=today();
    if(!el('enrollmentAnchor').value)el('enrollmentAnchor').value=el('enrollmentAnchor').min;
    invalidate();metadata=null;busy=true;controls();status('جارٍ تحميل الباقات…');
    try{
      const [doc,items,zones]=await Promise.all([call(offers),call(offers+'/choices'),call(offers+'/cities')]);
      if(!doc.offers||!Array.isArray(doc.offers.plans)||!Array.isArray(items)||!Array.isArray(zones))throw Error();
      choices=items;cities=zones;metadata=doc;
      planSelect.replaceChildren();option(planSelect,'','اختر الباقة');
      const plans=doc.offers.enabled?doc.offers.plans.filter(p=>p.enabled):[];
      for(const plan of plans)option(planSelect,plan.id,plan.name+' · '+(plan.cadence==='weekly'?'أسبوعية':'شهرية'));
      planChanged();status(plans.length?'':'لا توجد باقات مفعّلة.');
    }catch{
      metadata=null;status('تعذّر تحميل الباقات. حاول التحديث.');
    }finally{busy=false;controls();}
  }
  function validQuote(data,request){
    return data&&data.terms&&data.terms.plan_id===request.plan_id&&data.anchor===request.anchor&&
      data.city_id===request.city_id&&typeof data.terms.plan_name==='string'&&
      ['weekly','monthly'].includes(data.terms.cadence)&&
      [data.terms.price_halalas,data.terms.delivery_fee_halalas,data.total_halalas].every(n=>Number.isSafeInteger(n)&&n>=0)&&
      Number.isSafeInteger(data.terms.deliveries)&&data.terms.deliveries>0&&
      Array.isArray(data.delivery_menus)&&data.delivery_menus.length===data.terms.deliveries&&
      data.delivery_menus.every(menu=>Array.isArray(menu)&&menu.every(line=>line&&typeof line.name==='string'&&
        Number.isSafeInteger(line.quantity)&&line.quantity>0))&&
      typeof data.quote_token==='string'&&/^[a-f0-9]{64}$/.test(data.quote_token);
  }
  function drawQuote(data){
    const t=data.terms, terms=el('enrollmentTerms');
    terms.replaceChildren(node('h3',t.plan_name),node('p','بدء الاشتراك: '+data.anchor),
      node('p','الدورة: '+(t.cadence==='weekly'?'أسبوعية':'شهرية')+' · '+t.deliveries+' توصيلات'),
      node('p','سعر الباقة: '+sar(t.price_halalas)),
      node('p','رسوم التوصيل لكل شحنة: '+(t.delivery_included?'مشمولة':sar(t.delivery_fee_halalas))),
      node('p','إجمالي الدورة: '+sar(data.total_halalas)));
    data.delivery_menus.forEach((lines,i)=>{
      const menu=node('details');menu.append(node('summary','محتويات التوصيل '+(i+1)));
      for(const line of lines){
        const parts=[line.name,line.variant_name,line.modifier_name,line.weight?line.weight+' '+(line.unit||''):null].filter(Boolean);
        if(Array.isArray(line.modifiers))for(const m of line.modifiers){if(typeof m==='string')parts.push(m);}
        menu.append(node('p',parts.join(' · ')+' × '+line.quantity));
      }
      terms.append(menu);
    });
    preview.hidden=false;
  }
  async function obtain(event){
    event.preventDefault();
    el('enrollmentAnchor').min=today();
    if(busy||pending||!metadata||!form.reportValidity()||!selectedPlan()||!citySelect.value||checked().length!==needed())return;
    invalidate();busy=true;controls();status('جارٍ احتساب الاتفاق…');
    try{
      const request={request_id:crypto.randomUUID(),customer_name:el('enrollmentName').value.trim(),
        customer_phone:el('enrollmentPhone').value.trim(),plan_id:planSelect.value,
        city_id:citySelect.value,revision:metadata.revision,anchor:el('enrollmentAnchor').value,selected:checked()};
      const data=await call(base+'/quote','POST',request);
      if(!validQuote(data,request))throw Error();
      drawQuote(data);quote={...request,quote_token:data.quote_token,accepted:true};
      status('راجع الاتفاق مع العميل ثم أكّد موافقته.');
    }catch{status('تعذّر احتساب الاتفاق. راجع البيانات أو حدّث الباقات وأعد المحاولة.');}
    finally{busy=false;controls();}
  }
  async function save(){
    if(busy||(!pending&&(!quote||!confirmed.checked)))return;
    pending=pending||quote;busy=true;controls();status('جارٍ حفظ الاشتراك…');
    let result;
    try{
      const response=await adminFetch(base+'/accept','POST',pending);
      if(!response.ok){
        if(!uncertain&&[409,422].includes(response.status)){
          pending=null;invalidate();status('لم يُحفظ الاشتراك. راجع البيانات وأعد احتساب الاتفاق.');return;
        }
        throw Error();
      }
      result=await response.json();
      if(typeof result.contract_id!=='string'||!result.contract_id)throw Error();

    }catch{
      uncertain=true;
      status('تعذّر التحقق من نتيجة الحفظ. لا تبدأ اشتراكًا جديدًا أو تغلق الصفحة. أعد المحاولة بنفس الاتفاق. مرجع المحاولة: '+pending.request_id);
      return;
    }finally{busy=false;controls();}
    pending=null;uncertain=false;form.reset();planChanged();
    status('تم حفظ الاشتراك بانتظار التفعيل. المرجع: '+result.contract_id);
    el('subscriptionContractFilter').value='pending';
    el('subscriptionContractRefresh').click();
  }
  // Never persist customer details or signed quotes in browser storage.
  window.addEventListener('beforeunload',event=>{
    if(pending){event.preventDefault();event.returnValue='';}
  });
  form.addEventListener('input',invalidate);
  form.addEventListener('submit',obtain);
  planSelect.addEventListener('change',planChanged);
  citySelect.addEventListener('change',invalidate);
  choicesBox.addEventListener('change',()=>{
    const inputs=Array.from(choicesBox.querySelectorAll('input'));
    for(const input of inputs)input.disabled=!input.checked&&checked().length>=needed();
    invalidate();
  });
  confirmed.addEventListener('change',controls);
  refresh.addEventListener('click',load);
  accept.addEventListener('click',save);
  root.addEventListener('toggle',()=>{if(root.open&&!root.hidden&&!metadata)load();});
  call(base+'/availability').then(value=>{root.hidden=value.ready!==true;}).catch(()=>{root.hidden=true;});
})();
