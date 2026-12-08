'use strict';
(() => {
  const el=id=>document.getElementById(id);
  const root=el('subscriptionContractsSettings');
  if(!root)return;
  const base='/api/admin/subscription-contracts';
  const labels={pending:'بانتظار التفعيل',active:'نشط',paused:'متوقف مؤقتًا',canceled:'ملغى',
    scheduled:'مجدول',preparing:'قيد التجهيز',delivering:'قيد التوصيل',delivered:'تم التوصيل'};
  const label=s=>labels[s]||'غير معروف';
  const sar=n=>Number.isSafeInteger(n)&&n>=0?money(n)+' ر.س':'غير متاح';
  const list=el('subscriptionContractList'),detail=el('subscriptionContractDetail');
  const cycleList=el('subscriptionCycleList'),deliveryList=el('subscriptionDeliveryList');
  const next=el('subscriptionContractNext'),cycleNext=el('subscriptionCycleNext');
  let revision=0,cycleRevision=0,deliveryRevision=0,after=null,cycleAfter=null,selected=null;
  function node(tag,text,className){
    const item=document.createElement(tag);
    if(text!==undefined)item.textContent=text;
    if(className)item.className=className;
    return item;
  }
  function action(text,run){
    const button=node('button',text,'button outline');
    button.type='button';button.addEventListener('click',run);return button;
  }
  function clearDetail(){
    ++cycleRevision;++deliveryRevision;selected=null;cycleAfter=null;
    detail.hidden=true;cycleList.replaceChildren();deliveryList.replaceChildren();
    cycleNext.hidden=true;el('subscriptionCycleStatus').textContent='';
  }
  let statusReady=false,statusBusy=false;
  async function changeStatus(c,target){
    if(!statusReady||statusBusy)return;
    const message='تغيير حالة اشتراك '+c.customer_name+' إلى '+label(target)+'؟ لن تُلغى الشحنات أو تُرد المبالغ تلقائيًا.';
    if(!window.confirm(message))return;
    statusBusy=true;
    try{
      const result=await call('/api/admin/subscription-status/'+encodeURIComponent(c.id),'POST',
        {expected:c.status,target,confirmed:true});
      if(result.status!==target)throw Error();
      await loadContracts();
      el('subscriptionContractStatus').textContent='تم تغيير حالة الاشتراك.';
    }catch{
      await loadContracts();
      el('subscriptionContractStatus').textContent='تعذّر تأكيد تغيير الحالة. راجع الحالة الحالية والشحنات المفتوحة قبل إعادة المحاولة.';
    }finally{statusBusy=false;}
  }
  function drawContract(c){
    const card=node('article',undefined,'settingsCard subscriberCard');
    const heading=node('div',undefined,'subscriberHeading');
    heading.append(node('h3',c.customer_name),node('span',label(c.status),'subscriberStatus'));
    const amounts=node('dl',undefined,'subscriberAmounts');
    for(const [title,value] of [['المستحق',c.scheduled_due_halalas],['المحصل',c.collected_halalas],['المتبقي',c.remaining_halalas]]){
      const metric=node('div');metric.append(node('dt',title,'micro'),node('dd',sar(value)));amounts.append(metric);
    }
    card.append(heading,node('p',c.plan_name+' · '+(c.cadence==='weekly'?'أسبوعي':'شهري')),
      node('p','سعر فترة الاشتراك: '+sar(c.agreed_cycle_halalas),'micro'),amounts,
      node('p','أقدم شحنة مفتوحة: '+(c.earliest_open_delivery||'لا توجد'),'subscriberDelivery micro'),
      action('عرض فترات الاشتراك',()=>openCycles(c)));
    if(c.status==='pending'&&typeof window!=='undefined'&&window.leafreefActivation?.available())card.append(action('تفعيل الاشتراك',()=>window.leafreefActivation.open(c.id)));
    if(c.status==='active'&&typeof window!=='undefined'&&window.leafreefRenewal?.available())card.append(action('تجديد الاشتراك',()=>window.leafreefRenewal.open(c.id)));
    if(statusReady){
      if(c.status==='active')card.append(action('إيقاف مؤقت',()=>changeStatus(c,'paused')));
      if(c.status==='paused')card.append(action('استئناف الاشتراك',()=>changeStatus(c,'active')));
      if(['pending','active','paused'].includes(c.status))card.append(action('إلغاء الاشتراك',()=>changeStatus(c,'canceled')));
    }
    return card;
  }
  async function loadSummary(serial){
    const metrics=el('subscriptionSummaryMetrics'),status=el('subscriptionSummaryStatus');
    if(!metrics||!status)return;
    metrics.replaceChildren();status.textContent='جارٍ تحميل المؤشرات…';
    try{
      const summary=await call(base+'/summary');
      if(serial!==revision||!root.open)return;
      const fields=[['active','اشتراكات نشطة'],['pending','بانتظار التفعيل'],['paused','متوقفة مؤقتًا'],
        ['renewal_due','تجديد خلال 7 أيام'],['renewal_overdue','تجاوزت موعد التجديد'],
        ['open_deliveries_today','توصيلات اليوم المفتوحة'],['contracts_with_balance','اشتراكات عليها مبالغ متبقية'],
        ['due_halalas','إجمالي المستحقات',true],['collected_halalas','إجمالي المحصل',true],
        ['remaining_halalas','إجمالي المتبقي',true]];
      if(fields.some(([key])=>!Number.isSafeInteger(summary[key])||summary[key]<0))throw Error();
      for(const [key,label,financial] of fields){
        const item=node('div',undefined,'settingsCard');
        item.append(node('dt',label,'micro'),node('dd',financial?sar(summary[key]):String(summary[key])));
        metrics.append(item);
      }
      status.textContent='المؤشرات حتى '+summary.as_of+' · إجماليات جميع الدورات المسجلة';
    }catch{
      if(serial===revision&&root.open)status.textContent='تعذّر تحميل المؤشرات. حدّث القائمة للمحاولة.';
    }
  }
  async function loadContracts(cursor=null){
    const serial=++revision;clearDetail();list.replaceChildren();next.hidden=true;after=null;
    void loadSummary(serial);
    const status=el('subscriptionContractStatus');status.textContent='جارٍ التحميل…';
    const params=new URLSearchParams({limit:'15'});
    const filter=el('subscriptionContractFilter').value;
    if(filter)params.set('status',filter);
    if(cursor)params.set('after',cursor);
    try{
      const page=await call(base+'?'+params);
      if(serial!==revision||!root.open)return;
      list.replaceChildren(...page.items.map(drawContract));
      status.textContent=page.items.length?'':'لا توجد اشتراكات مطابقة.';
      after=page.next_after;next.hidden=!after;
    }catch{
      if(serial!==revision)return;
      status.textContent='تعذّر تحميل المشتركين. حدّث القائمة للمحاولة مجددًا.';
    }
  }
  function openCycles(c){
    clearDetail();selected=c.id;detail.hidden=false;
    el('subscriptionContractDetailTitle').textContent='فترات اشتراك '+c.customer_name;
    el('subscriptionContractDetailTitle').focus();loadCycles();
  }
  async function loadCycles(cursor=null){
    if(!selected)return;
    const serial=++cycleRevision,contract=selected;
    ++deliveryRevision;cycleList.replaceChildren();deliveryList.replaceChildren();cycleNext.hidden=true;
    const status=el('subscriptionCycleStatus');status.textContent='جارٍ تحميل الدورات…';
    const params=new URLSearchParams({limit:'15'});
    if(cursor!==null)params.set('after',String(cursor));
    try{
      const page=await call(base+'/'+encodeURIComponent(contract)+'/cycles?'+params);
      if(serial!==cycleRevision||selected!==contract||!root.open)return;
      cycleList.replaceChildren(...page.items.map(c=>{
        const card=node('article',undefined,'settingsCard');
        card.append(node('h4','الدورة '+(c.index+1)),
          node('p',c.start_date+' — '+c.end_date+' (نهاية غير مشمولة)','micro'),
          node('p','مستحق: '+sar(c.due_halalas)+' · محصل: '+sar(c.collected_halalas)),
          node('p','متبقي: '+sar(c.remaining_halalas)),
          action('عرض الشحنات ('+c.delivery_count+')',()=>loadDeliveries(contract,c.id)));
        if(typeof window!=='undefined'&&window.leafreefCollection?.available()){
          card.append(action('سجل الدفعات',()=>loadPayments(contract,c.id)));
          if(c.remaining_halalas>0)card.append(action('تسجيل دفعة',()=>window.leafreefCollection.open(contract,c)));
        }
        return card;
      }));
      status.textContent=page.items.length?'':'لا توجد دورات مسجلة.';
      cycleAfter=page.next_after;cycleNext.hidden=cycleAfter===null;
    }catch{
      if(serial!==cycleRevision)return;
      status.textContent='تعذّر تحميل الدورات. أعد اختيار المشترك.';
    }
  }
  async function loadPayments(contract,cycle){
    const serial=++deliveryRevision;deliveryList.textContent='جارٍ تحميل الدفعات…';
    try{
      const result=await call('/api/admin/subscription-collection/'+encodeURIComponent(contract)+'/'+encodeURIComponent(cycle)+'/payments');
      if(serial!==deliveryRevision||selected!==contract||!root.open)return;
      deliveryList.replaceChildren(node('h4','سجل دفعات الدورة'));
      if(!result.items.length)deliveryList.append(node('p','لا توجد دفعات مسجلة.'));
      for(const p of result.items)deliveryList.append(node('p',sar(p.amount_halalas)+' · '+p.created+' · '+p.id));
      if(result.truncated)deliveryList.append(node('p','يُعرض أحدث 100 دفعة فقط.'));
    }catch{
      if(serial===deliveryRevision)deliveryList.textContent='تعذّر تحميل الدفعات. حاول مرة أخرى.';
    }
  }
  async function loadDeliveries(contract,cycle){
    const serial=++deliveryRevision;deliveryList.textContent='جارٍ تحميل الشحنات…';
    try{
      const rows=await call(base+'/'+encodeURIComponent(contract)+'/cycles/'+encodeURIComponent(cycle)+'/deliveries');
      if(serial!==deliveryRevision||selected!==contract||!root.open)return;
      deliveryList.replaceChildren(node('h4','شحنات الدورة المختارة'));
      if(!rows.length)deliveryList.append(node('p','لا توجد شحنات.'));
      for(const d of rows)deliveryList.append(node('p',d.date+' · '+label(d.status)));
    }catch{
      if(serial===deliveryRevision)deliveryList.textContent='تعذّر تحميل الشحنات. حاول مرة أخرى.';
    }
  }
  root.addEventListener('toggle',()=>{
    if(root.open&&!root.hidden)loadContracts();
    else{++revision;clearDetail();list.replaceChildren();next.hidden=true;el('subscriptionContractStatus').textContent='';}
  });
  el('subscriptionContractFilter').addEventListener('change',()=>loadContracts());
  el('subscriptionContractRefresh').addEventListener('click',()=>loadContracts());
  next.addEventListener('click',()=>{if(after)loadContracts(after);});
  cycleNext.addEventListener('click',()=>{if(cycleAfter!==null)loadCycles(cycleAfter);});
  call(base+'/availability').then(async value=>{
    if(value.ready!==true)return;
    try{
      const v=await call('/api/admin/subscription-status/availability');
      statusReady=v.ready===true;
    }catch{statusReady=false;}
    root.hidden=false;
  }).catch(()=>{root.hidden=true;});
})();
