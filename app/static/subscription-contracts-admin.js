'use strict';
(() => {
  const el=id=>document.getElementById(id);
  const root=el('subscriptionContractsSettings');
  if(!root)return;
  const base='/api/admin/subscription-contracts';
  const labels={pending:'بانتظار التفعيل',active:'نشط',paused:'متوقف مؤقتًا',canceled:'ملغى',completed:'مكتمل',
    scheduled:'مجدول',preparing:'قيد التجهيز',delivering:'قيد التوصيل',delivered:'تم التوصيل'};
  const label=s=>labels[s]||'غير معروف';
  const sar=n=>Number.isSafeInteger(n)&&n>=0?money(n)+' ر.س':'غير متاح';
  const list=el('subscriptionContractList'),detail=el('subscriptionContractDetail');
  const cycleList=el('subscriptionCycleList'),deliveryList=el('subscriptionDeliveryList');
  const next=el('subscriptionContractNext'),cycleNext=el('subscriptionCycleNext');
  const prev=el('subscriptionContractPrev');
  const cyclePrev=el('subscriptionCyclePrev'),cycleFilter=el('subscriptionCyclePaymentFilter');
  const cycleFilters={outstanding:'عليها مبلغ متبقٍ',unpaid:'غير محصّلة',partial:'محصّلة جزئيًا',paid:'محصّلة بالكامل'};
  let cycleTrail=[null],contractTrail=[null];
  let revision=0,cycleRevision=0,deliveryRevision=0,after=null,cycleAfter=null,selected=null;
  function node(tag,text,className){
    const item=document.createElement(tag);
    if(text!==undefined)item.textContent=text;
    if(className)item.className=className;
    return item;
  }
  function action(text,run,className='button outline'){
    const button=node('button',text,className);
    button.type='button';button.addEventListener('click',run);return button;
  }
  function clearDetail(){
    ++cycleRevision;++deliveryRevision;selected=null;cycleAfter=null;cycleTrail=[null];cycleFilter.value='';
    detail.hidden=true;cycleList.replaceChildren();deliveryList.replaceChildren();
    cycleNext.hidden=true;cyclePrev.hidden=true;el('subscriptionCycleStatus').textContent='';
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
  function renewalInfo(c){
    if(c.status!=='active')return null;
    const group=node('div',undefined,'subscriptionRenewalInfo');
    const days=c.renewal_days,end=c.latest_cycle_end,state=c.renewal_state;
    if(state==='unscheduled'&&end===null&&days===null){
      group.append(node('p','لا توجد فترة مسجلة لتحديد موعد التجديد','micro'));
      return group;
    }
    if(typeof end!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(end)||!Number.isSafeInteger(days)||
      state!==(days<0?'overdue':days<=7?'due':'upcoming')){
      group.append(node('p','موعد التجديد غير متاح','micro'));return group;
    }
    const date=node('p','موعد التجديد: ','micro');date.append(node('bdi',end));
    const message=days<0?'أيام التأخر: '+Math.abs(days):days===0?'موعد التجديد اليوم':'الأيام المتبقية: '+days;
    const badge=node('span',message,'subscriberStatus renewalStatus');badge.dataset.status=state;
    group.append(date,badge);
    return group;
  }
  function drawContract(c){
    const card=node('article',undefined,'settingsCard subscriberCard');
    const heading=node('div',undefined,'subscriberHeading');
    const badge=node('span',label(c.status),'subscriberStatus');
    badge.dataset.status=Object.hasOwn(labels,c.status)?c.status:'unknown';
    heading.append(node('h3',c.customer_name),badge);
    const amounts=node('dl',undefined,'subscriberAmounts');
    for(const [title,value] of [['المستحق',c.scheduled_due_halalas],['المحصل',c.collected_halalas],['المتبقي',c.remaining_halalas]]){
      const metric=node('div');metric.append(node('dt',title,'micro'),node('dd',sar(value)));amounts.append(metric);
    }
    const reference=node('p','مرجع الاشتراك: ','micro subscriberReference');
    reference.append(node('bdi',c.id));
    card.append(heading,node('p',c.plan_name+' · '+(c.cadence==='weekly'?'أسبوعي':'شهري')),
      reference,node('p','عدد الفترات المسجلة: '+(Number.isSafeInteger(c.cycle_count)&&c.cycle_count>=0?c.cycle_count:'غير متاح'),'micro'),
      node('p','سعر فترة الاشتراك: '+sar(c.agreed_cycle_halalas),'micro'),amounts);
    const renewal=renewalInfo(c);if(renewal)card.append(renewal);
    card.append(node('p','أقدم شحنة مفتوحة: '+(c.earliest_open_delivery||'لا توجد'),'subscriberDelivery micro'),
      action('سجل الاشتراك والفترات',()=>openCycles(c),'button secondary'));
    if(c.status==='pending'&&typeof window!=='undefined'&&window.leafreefActivation?.available())card.append(action('تفعيل الاشتراك',()=>window.leafreefActivation.open(c.id,c.customer_name)));
    if(c.status==='active'&&typeof window!=='undefined'&&window.leafreefRenewal?.available())card.append(action('تجديد الاشتراك',()=>window.leafreefRenewal.open(c.id,c.customer_name)));
    if(statusReady){
      if(c.status==='active')card.append(action('إيقاف مؤقت',()=>changeStatus(c,'paused')));
      if(c.status==='active')card.append(action('إكمال الاشتراك',()=>changeStatus(c,'completed')));
      if(c.status==='paused')card.append(action('استئناف الاشتراك',()=>changeStatus(c,'active')));
      if(['pending','active','paused'].includes(c.status))card.append(action('إلغاء الاشتراك',()=>changeStatus(c,'canceled'),'button outline subscriberCancel'));
    }
    return card;
  }
  const attentionFilter=el('subscriptionAttentionFilter'),statusFilter=el('subscriptionContractFilter');
  const searchInput=el('subscriptionContractSearch');
  let activeSearch='';
  function resetSearch(){activeSearch='';searchInput.value='';}
  const attentionLabels={balance:'مبالغ متبقية',renewal_due:'تجديد خلال 7 أيام',
    renewal_overdue:'تجاوزت موعد التجديد',deliveries_today:'توصيلات اليوم المفتوحة'};
  function summaryShortcut(key){
    resetSearch();
    const target={contracts_with_balance:'balance',renewal_due:'renewal_due',
      renewal_overdue:'renewal_overdue',open_deliveries_today:'deliveries_today'}[key];
    if(target){statusFilter.value='';attentionFilter.value=target;attentionFilter.focus();}
    else{attentionFilter.value='';statusFilter.value=key;statusFilter.focus();}
    void loadContracts();
  }
  async function loadSummary(serial){
    const metrics=el('subscriptionSummaryMetrics'),status=el('subscriptionSummaryStatus');
    if(!metrics||!status)return;
    metrics.replaceChildren();status.textContent='جارٍ تحميل المؤشرات…';
    try{
      const summary=await call(base+'/summary');
      if(serial!==revision||!root.open)return;
      const fields=[['active','اشتراكات نشطة'],['pending','بانتظار التفعيل'],
        ['open_deliveries_today','توصيلات اليوم المفتوحة'],['renewal_due','تجديد خلال 7 أيام'],
        ['paused','متوقفة مؤقتًا'],['renewal_overdue','تجاوزت موعد التجديد'],
        ['contracts_with_balance','اشتراكات عليها مبالغ متبقية'],
        ['due_halalas','إجمالي المستحقات',true],['collected_halalas','إجمالي المحصل',true],
        ['remaining_halalas','إجمالي المتبقي',true]];
      if(fields.some(([key])=>!Number.isSafeInteger(summary[key])||summary[key]<0))throw Error();
      for(const [key,label,financial] of fields){
        const item=node('div',undefined,'settingsCard'+(financial?' subscriptionFinancialMetric':''));
        const value=node('dd',financial?sar(summary[key]):String(summary[key]));
        item.append(node('dt',label,'micro'),value);
        if(['active','pending','paused','contracts_with_balance','renewal_due','renewal_overdue','open_deliveries_today'].includes(key)){
          const link=action(key==='open_deliveries_today'?'عرض المشتركين لتوصيلات اليوم':'عرض '+label,()=>{
            if(!root.open||root.hidden)return;
            summaryShortcut(key);
          },'textButton subscriptionMetricAction');
          value.append(link);
        }
        metrics.append(item);
      }
      status.textContent='المؤشرات حتى '+summary.as_of+' · إجماليات جميع الفترات المسجلة';
    }catch{
      if(serial===revision&&root.open)status.textContent='تعذّر تحميل المؤشرات. حدّث القائمة للمحاولة.';
    }
  }
  async function loadContracts(trail=[null]){
    const cursor=trail.at(-1);contractTrail=trail;
    const serial=++revision;clearDetail();list.replaceChildren();next.hidden=true;prev.hidden=true;after=null;
    void loadSummary(serial);
    const status=el('subscriptionContractStatus');status.textContent='جارٍ التحميل…';
    const params=new URLSearchParams({limit:'15'});
    const filter=el('subscriptionContractFilter').value;
    if(filter)params.set('status',filter);
    const attention=attentionFilter.value;
    if(Object.hasOwn(attentionLabels,attention))params.set('attention',attention);
    if(cursor)params.set('after',cursor);
    try{
      const searching=Boolean(activeSearch);
      const page=searching?await call(base+'/search?'+params,'POST',{search:activeSearch}):await call(base+'?'+params);
      if(serial!==revision||!root.open)return;
      list.replaceChildren(...page.items.map(drawContract));
      status.textContent=page.items.length?(searching?'نتائج البحث'+(Object.hasOwn(attentionLabels,attention)?' · '+attentionLabels[attention]:''):(Object.hasOwn(attentionLabels,attention)?'نتائج المتابعة: '+attentionLabels[attention]:'')):'لا توجد اشتراكات مطابقة.';
      after=page.next_after;next.hidden=!after;prev.hidden=trail.length===1;
    }catch{
      if(serial!==revision)return;
      prev.hidden=trail.length===1;
      status.textContent='تعذّر تحميل المشتركين. حدّث القائمة للمحاولة مجددًا.';
    }
  }
  function openCycles(c){
    clearDetail();selected=c.id;detail.hidden=false;
    el('subscriptionContractDetailTitle').textContent='فترات اشتراك '+c.customer_name;
    el('subscriptionContractDetailTitle').focus();loadCycles();
  }
  function paymentState(c){
    const values=[c.due_halalas,c.collected_halalas,c.remaining_halalas];
    if(values.some(n=>!Number.isSafeInteger(n)||n<0)||c.due_halalas===0||
       c.due_halalas-c.collected_halalas!==c.remaining_halalas)return null;
    return c.remaining_halalas===0?'paid':c.collected_halalas===0?'unpaid':'partial';
  }
  function cycleProgress(c){
    const group=node('div',undefined,'cycleDeliveryProgress');
    const counts=[c.delivery_count,c.delivered_count,c.open_count,c.canceled_count];
    if(counts.some(n=>!Number.isSafeInteger(n)||n<0||n>28)||
       c.delivered_count+c.open_count+c.canceled_count!==c.delivery_count){
      group.append(node('p','تقدم التوصيلات غير متاح','micro'));return group;
    }
    group.append(node('p','تم توصيل '+c.delivered_count+' من '+c.delivery_count+' شحنة'));
    if(c.delivery_count>0){
      const progress=node('progress');progress.max=c.delivery_count;progress.value=c.delivered_count;
      progress.setAttribute('aria-label','الشحنات المسلّمة من إجمالي الشحنات المسجلة');
      group.append(progress);
    }
    group.append(node('p','مفتوحة: '+c.open_count+' · ملغاة: '+c.canceled_count,'micro'));
    return group;
  }
  function drawCycle(contract,c){
    const card=node('article',undefined,'settingsCard subscriberCard subscriptionCycleCard');
    const state=paymentState(c),heading=node('div',undefined,'subscriberHeading');
    const badge=node('span',({paid:'محصّل بالكامل',partial:'محصّل جزئيًا',unpaid:'غير محصّل'})[state]||'الرصيد غير متاح','subscriberStatus cyclePaymentStatus');
    badge.dataset.status=state||'unknown';
    heading.append(node('h4','الفترة '+(c.index+1)),badge);
    const amounts=node('dl',undefined,'subscriberAmounts');
    for(const [title,value] of [['المستحق',c.due_halalas],['المحصل',c.collected_halalas],['المتبقي',c.remaining_halalas]]){
      const metric=node('div');metric.append(node('dt',title,'micro'),node('dd',state?sar(value):'غير متاح'));amounts.append(metric);
    }
    card.append(heading,node('p',c.start_date+' — '+c.end_date+' (نهاية غير مشمولة)','micro'),
      amounts,cycleProgress(c),action('سجل الدفعات',()=>loadPayments(contract,c)),
      action('عرض الشحنات ('+c.delivery_count+')',()=>loadDeliveries(contract,c)));
    if(typeof window!=='undefined'&&window.leafreefCollection?.available()){
      if(state&&c.remaining_halalas>0)card.append(action('تسجيل دفعة',()=>window.leafreefCollection.open(contract,c)));
    }
    return card;
  }
  async function loadCycles(trail=[null]){
    if(!selected||!root.open)return;
    const cursor=trail.at(-1);cycleTrail=trail;cycleAfter=null;
    const serial=++cycleRevision,contract=selected;
    ++deliveryRevision;cycleList.replaceChildren();deliveryList.replaceChildren();cycleNext.hidden=true;cyclePrev.hidden=true;
    const status=el('subscriptionCycleStatus');status.textContent='جارٍ تحميل الفترات…';
    const params=new URLSearchParams({limit:'15'});
    const filter=Object.hasOwn(cycleFilters,cycleFilter.value)?cycleFilter.value:'';
    if(filter)params.set('payment_state',filter);
    if(cursor!==null)params.set('after',String(cursor));
    try{
      const page=await call(base+'/'+encodeURIComponent(contract)+'/cycles?'+params);
      if(serial!==cycleRevision||selected!==contract||!root.open)return;
      cycleList.replaceChildren(...page.items.map(c=>drawCycle(contract,c)));
      status.textContent=page.items.length?(filter?'فترات '+cycleFilters[filter]:''):(filter?'لا توجد فترات مطابقة لحالة السداد.':'لا توجد فترات مسجلة.');
      cycleAfter=page.next_after;cycleNext.hidden=cycleAfter===null;cyclePrev.hidden=trail.length===1;
    }catch{
      if(serial!==cycleRevision)return;
      cyclePrev.hidden=trail.length===1;
      status.textContent='تعذّر تحميل الفترات. حدّث الفترات للمحاولة.';
    }
  }
  async function loadPayments(contract,cycle=null,trail=[null]){
    if(!root.open||selected!==contract)return;
    const serial=++deliveryRevision;
    deliveryList.replaceChildren(node('p','جارٍ تحميل الدفعات…'));
    const title=cycle?'سجل دفعات الفترة '+(cycle.index+1):'سجل جميع دفعات الاشتراك';
    const params=new URLSearchParams({limit:'15'});
    if(cycle)params.set('cycle_id',cycle.id);
    const cursor=trail.at(-1);
    if(cursor)params.set('after',cursor);
    const current=()=>serial===deliveryRevision&&selected===contract&&root.open;
    try{
      const result=await call(base+'/'+encodeURIComponent(contract)+'/payments?'+params);
      if(!current())return;
      if(!Array.isArray(result.items)||result.items.length>15||
        result.items.some(p=>!Number.isSafeInteger(p.amount_halalas)||p.amount_halalas<=0||
          !Number.isSafeInteger(p.cycle_index)||p.cycle_index<0||
          typeof p.id!=='string'||typeof p.created!=='string'||typeof p.start_date!=='string'||
          typeof p.end_date!=='string'||(cycle&&p.cycle_index!==cycle.index))||
        (result.next_after!==null&&(!result.items.length||result.next_after!==result.items.at(-1).id)))throw Error();
      const sum=result.items.reduce((n,p)=>n+p.amount_halalas,0);
      if(!Number.isSafeInteger(sum))throw Error();
      const heading=node('h4',title);heading.setAttribute('tabindex','-1');
      deliveryList.replaceChildren(heading);
      if(!result.items.length)deliveryList.append(node('p','لا توجد دفعات مسجلة.'));
      else{
        deliveryList.append(node('p','إجمالي هذه الصفحة: '+sar(sum)+' · '+result.items.length+' دفعة','micro'));
        for(const p of result.items){
          const receipt=node('article',undefined,'subscriptionReceipt');
          const reference=node('p','مرجع الدفعة: ','micro');reference.append(node('bdi',p.id));
          const recorded=node('p','وقت التسجيل: ','micro');recorded.append(node('bdi',p.created));
          receipt.append(node('h5',sar(p.amount_halalas)),node('p','الفترة '+(p.cycle_index+1)+' · '+p.start_date+' — '+p.end_date,'micro'),recorded,reference);
          deliveryList.append(receipt);
        }
      }
      const controls=node('div',undefined,'subscriptionLedgerActions');
      if(trail.length>1)controls.append(action('الصفحة السابقة',()=>{if(current())loadPayments(contract,cycle,trail.slice(0,-1));}));
      if(result.next_after)controls.append(action('الصفحة التالية',()=>{if(current())loadPayments(contract,cycle,[...trail,result.next_after]);}));
      if(cycle)controls.append(action('جميع دفعات الاشتراك',()=>{if(current())loadPayments(contract);}));
      deliveryList.append(controls);
      heading.focus();
    }catch{
      if(current())deliveryList.replaceChildren(node('h4',title),node('p','تعذّر تحميل الدفعات. حاول مرة أخرى.'),
        action('إعادة المحاولة',()=>{if(current())loadPayments(contract,cycle,trail);}));
    }
  }
  async function loadDeliveries(contract,cycle){
    const serial=++deliveryRevision;deliveryList.textContent='جارٍ تحميل الشحنات…';
    try{
      const rows=await call(base+'/'+encodeURIComponent(contract)+'/cycles/'+encodeURIComponent(cycle.id)+'/deliveries');
      if(serial!==deliveryRevision||selected!==contract||!root.open)return;
      deliveryList.replaceChildren(node('h4','شحنات الفترة '+(cycle.index+1)));
      if(!rows.length)deliveryList.append(node('p','لا توجد شحنات.'));
      for(const d of rows)deliveryList.append(node('p',d.date+' · '+label(d.status)));
    }catch{
      if(serial===deliveryRevision)deliveryList.textContent='تعذّر تحميل الشحنات. حاول مرة أخرى.';
    }
  }
  root.addEventListener('toggle',()=>{
    if(root.open&&!root.hidden)loadContracts();
    else{++revision;resetSearch();clearDetail();list.replaceChildren();next.hidden=true;prev.hidden=true;contractTrail=[null];after=null;el('subscriptionContractStatus').textContent='';
      el('subscriptionSummaryMetrics')?.replaceChildren();
      if(el('subscriptionSummaryStatus'))el('subscriptionSummaryStatus').textContent='';}
  });
  el('subscriptionContractSearchForm').addEventListener('submit',event=>{
    event.preventDefault();
    if(!root.open||root.hidden)return;
    const term=searchInput.value.trim();
    if(!term||Array.from(term).length>100||/[\u0000-\u001f\u007f-\u009f]/u.test(term)){
      el('subscriptionContractStatus').textContent='أدخل عبارة بحث صالحة.';
      searchInput.focus();return;
    }
    activeSearch=term;void loadContracts();
  });
  el('subscriptionContractSearchClear').addEventListener('click',()=>{
    resetSearch();if(root.open&&!root.hidden){void loadContracts();searchInput.focus();}
  });
  statusFilter.addEventListener('change',()=>loadContracts());
  attentionFilter.addEventListener('change',()=>loadContracts());
  el('subscriptionContractRefresh').addEventListener('click',()=>loadContracts());
  prev.addEventListener('click',()=>{if(!prev.hidden&&contractTrail.length>1)loadContracts(contractTrail.slice(0,-1));});
  next.addEventListener('click',()=>{if(!next.hidden&&after)loadContracts([...contractTrail,after]);});
  el('subscriptionContractPayments').addEventListener('click',()=>{if(selected)loadPayments(selected);});
  cycleFilter.addEventListener('change',()=>loadCycles());
  el('subscriptionCycleRefresh').addEventListener('click',()=>loadCycles());
  cyclePrev.addEventListener('click',()=>{if(cycleTrail.length>1&&!cyclePrev.hidden)loadCycles(cycleTrail.slice(0,-1));});
  cycleNext.addEventListener('click',()=>{if(cycleAfter!==null&&!cycleNext.hidden)loadCycles([...cycleTrail,cycleAfter]);});
  call(base+'/availability').then(async value=>{
    if(value.ready!==true)return;
    try{
      const v=await call('/api/admin/subscription-status/availability');
      statusReady=v.ready===true;
    }catch{statusReady=false;}
    root.hidden=false;
  }).catch(()=>{root.hidden=true;});
})();
