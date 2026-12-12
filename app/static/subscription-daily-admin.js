'use strict';
(() => {
  const el=id=>document.getElementById(id);
  const parent=el('subscriptionContractsSettings'),root=el('subscriptionDailySettings');
  if(!parent||!root)return;
  const base='/api/admin/subscription-contracts/daily-operations';
  const labels={scheduled:'مجدول',preparing:'قيد التجهيز',delivering:'قيد التوصيل'};
  const day=el('subscriptionDailyDate'),status=el('subscriptionDailyStatus');
  const metrics=el('subscriptionDailyMetrics'),prep=el('subscriptionDailyPreparation');
  const delivery=el('subscriptionDailyDeliveryDetails'),copy=el('subscriptionDailyCopy');
  const copyStatus=el('subscriptionDailyCopyStatus');
  const PAGE_SIZE=25;
  const filter=el('subscriptionDailyDeliveryFilter');
  function filteredDeliveries(){
    const mode=filter.value;
    return (report?.deliveries||[]).filter(d=>mode==='overdue'?d.overdue:mode==='review'?d.requires_review:Object.hasOwn(labels,mode)?d.status===mode:true);
  }
  let serial=0,report=null,prepPage=0,deliveryPage=0,deliveryEnabled=false;
  const operations=()=>typeof window==='undefined'?null:window.leafreefDeliveryOperations;
  const visible=()=>parent.open&&!parent.hidden&&root.open;
  const count=n=>Number.isSafeInteger(n)&&n>=0;
  const positive=n=>count(n)&&n>0;
  const isDate=v=>typeof v==='string'&&/^\d{4}-\d{2}-\d{2}$/.test(v);
  const text=v=>typeof v==='string'&&v.trim().length>0;
  const id=v=>typeof v==='string'&&/^[A-Za-z0-9_-]{1,100}$/.test(v);
  function node(tag,value,cls){
    const item=document.createElement(tag);
    if(value!==undefined)item.textContent=value;
    if(cls)item.className=cls;
    return item;
  }
  function valid(r,requested){
    if(!r||!isDate(r.date)||(requested&&requested!==r.date)||!r.counts||
      typeof r.preparation_complete!=='boolean'||!count(r.overdue)||!count(r.requires_review)||
      !Array.isArray(r.deliveries)||r.deliveries.length>1000||
      !Array.isArray(r.preparation)||r.preparation.length>48000)return false;
    const totals={scheduled:0,preparing:0,delivering:0};
    const seen=new Set();
    for(const d of r.deliveries){
      if(!d||!id(d.id)||seen.has(d.id)||!isDate(d.date)||d.date>r.date||
        !Object.hasOwn(labels,d.status)||d.overdue!==(d.date<r.date)||typeof d.requires_review!=='boolean')return false;
      seen.add(d.id);totals[d.status]++;
    }
    if(Object.keys(labels).some(k=>r.counts[k]!==totals[k])||
       r.overdue!==r.deliveries.filter(d=>d.overdue).length||
       r.requires_review!==r.deliveries.filter(d=>d.requires_review).length||
       r.preparation_complete!==(r.requires_review===0)||(!r.preparation_complete&&r.preparation.length))return false;
    if(r.preparation_complete&&r.preparation.length===0&&totals.scheduled+totals.preparing>0)return false;
    return r.preparation.every(p=>p&&text(p.name)&&text(p.variant_name)&&text(p.unit)&&
      positive(p.weight)&&positive(p.quantity)&&positive(p.total_weight)&&
      p.total_weight===p.weight*p.quantity&&Array.isArray(p.modifiers)&&p.modifiers.every(text));
  }
  function clear(){
    ++serial;report=null;prepPage=0;deliveryPage=0;deliveryEnabled=false;operations()?.reset();
    metrics.replaceChildren();prep.hidden=true;delivery.hidden=true;
    el('subscriptionDailyPrepRows').replaceChildren();el('subscriptionDailyDeliveryRows').replaceChildren();
    el('subscriptionDailyDeliveryCount').textContent='';
    copy.disabled=true;copyStatus.textContent='';status.textContent='';
  }
  function metric(label,value){
    const item=node('div',undefined,'settingsCard');
    item.append(node('dt',label,'micro'),node('dd',String(value)));metrics.append(item);
  }
  function pageInfo(prefix,length,page){
    const start=page*PAGE_SIZE,end=Math.min(start+PAGE_SIZE,length);
    el('subscriptionDaily'+prefix+'Prev').hidden=page===0;
    el('subscriptionDaily'+prefix+'Next').hidden=end>=length;
    el('subscriptionDaily'+prefix+'Page').textContent=length?'عرض '+(start+1)+'–'+end+' من '+length:'';
    return [start,end];
  }
  function weight(value,unit){
    return unit==='جم'&&value>=1000?(value/1000)+' كجم':value+' '+unit;
  }
  function prepTitle(p){
    return [p.name,p.variant_name,weight(p.weight,p.unit),...p.modifiers].join(' · ');
  }
  function renderPrep(){
    if(!report||!report.preparation_complete)return;
    const list=el('subscriptionDailyPrepRows'),rows=report.preparation;
    const [start,end]=pageInfo('Prep',rows.length,prepPage);
    list.replaceChildren();
    if(!rows.length)list.append(node('p','لا توجد كميات تحتاج تجهيزًا.'));
    for(const p of rows.slice(start,end)){
      const card=node('article',undefined,'subscriptionDailyRow'),desc=node('div');
      desc.append(node('strong',prepTitle(p)),node('p','إجمالي: '+weight(p.total_weight,p.unit),'micro'));
      card.append(desc,node('strong',p.quantity+' عبوة'));list.append(card);
    }
  }
  function renderDelivery(){
    if(!report)return;
    const list=el('subscriptionDailyDeliveryRows'),rows=filteredDeliveries();
    el('subscriptionDailyDeliveryCount').textContent='الشحنات المطابقة: '+rows.length+' من '+report.deliveries.length;
    const [start,end]=pageInfo('Delivery',rows.length,deliveryPage);
    list.replaceChildren();
    if(!rows.length)list.append(node('p','لا توجد شحنات مطابقة للتصفية.'));
    for(const d of rows.slice(start,end)){
      const card=node('article',undefined,'subscriptionDailyRow'),desc=node('div');
      desc.append(node('strong',d.date+' · '+labels[d.status]),
        node('p',[d.overdue?'متأخرة':'',d.requires_review?'تحتاج مراجعة':''].filter(Boolean).join(' · '),'micro'),
        node('code',d.id));
      card.append(desc);
      if(deliveryEnabled&&!d.requires_review&&id(d.contract_id)&&id(d.cycle_id)){
        const button=node('button','تفاصيل الشحنة','button outline');
        button.type='button';button.addEventListener('click',()=>operations()?.open(d,message=>{if(visible())return load(message);}));
        card.append(button);
      }
      list.append(card);
    }
  }
  function clean(v){
    return String(v).replace(/[\u0000-\u001f\u007f-\u009f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069]/g,' ').trim();
  }
  async function copyReport(){
    if(!visible()||!report?.preparation_complete||!report.preparation.length)return;
    const current=report;
    const value=['كشف تجهيز الاشتراكات حتى '+current.date,
      ...current.preparation.map(p=>clean(prepTitle(p))+' — '+p.quantity+' عبوة — '+clean(weight(p.total_weight,p.unit)))].join('\n');
    try{
      await navigator.clipboard.writeText(value);
      if(report===current&&visible())copyStatus.textContent='تم نسخ كشف التجهيز.';
    }catch{
      if(report===current&&visible())copyStatus.textContent='تعذّر النسخ. يمكنك تحديد نص الكشف ونسخه يدويًا.';
    }
  }
  async function load(message){
    if(!visible())return;
    clear();
    const current=serial,requested=day.value;
    status.textContent='جارٍ تحميل كشف التجهيز…';
    try{
      const r=await call(base+(requested?'?day='+encodeURIComponent(requested):''));
      if(current!==serial||!visible())return;
      if(!valid(r,requested))throw Error();
      report=r;day.value=r.date;
      for(const [key,label] of Object.entries(labels))metric(label,r.counts[key]);
      metric('متأخرة',r.overdue);
      metric('تحتاج مراجعة',r.requires_review);
      delivery.hidden=false;renderDelivery();
      const ops=operations();
      if(ops)void ops.ready().then(ready=>{
        if(current===serial&&visible()&&report===r){deliveryEnabled=ready===true;renderDelivery();}
      }).catch(()=>{});
      if(!r.preparation_complete){
        status.textContent=(typeof message==='string'?message+' ':'')+'توجد '+r.requires_review+' شحنة تحتاج مراجعة. كشف الكميات غير مكتمل ولا يمكن نسخه.';
        return;
      }
      prep.hidden=false;renderPrep();copy.disabled=!r.preparation.length;
      status.textContent=(typeof message==='string'?message+' ':'')+'الكشف حتى '+r.date+' · يشمل المتأخرات.';
    }catch{
      if(current===serial&&visible())status.textContent=(typeof message==='string'?message+' ':'')+'تعذّر تحميل كشف صالح. حدّث الكشف للمحاولة مجددًا.';
    }
  }
  root.addEventListener('toggle',()=>{if(visible())load();else clear();});
  parent.addEventListener('toggle',()=>{if(!parent.open||parent.hidden){root.open=false;clear();}});
  delivery.addEventListener('toggle',()=>{if(!delivery.open)operations()?.reset();});
  day.addEventListener('change',()=>load());
  el('subscriptionDailyToday').addEventListener('click',()=>{day.value='';load();});
  el('subscriptionDailyRefresh').addEventListener('click',()=>load());
  copy.addEventListener('click',copyReport);
  el('subscriptionDailyPrepPrev').addEventListener('click',()=>{if(report&&prepPage>0){--prepPage;renderPrep();}});
  el('subscriptionDailyPrepNext').addEventListener('click',()=>{if(report&&(prepPage+1)*PAGE_SIZE<report.preparation.length){++prepPage;renderPrep();}});
  filter.addEventListener('change',()=>{deliveryPage=0;operations()?.reset();renderDelivery();});
  el('subscriptionDailyDeliveryPrev').addEventListener('click',()=>{if(report&&deliveryPage>0){--deliveryPage;renderDelivery();}});
  el('subscriptionDailyDeliveryNext').addEventListener('click',()=>{if(report&&(deliveryPage+1)*PAGE_SIZE<filteredDeliveries().length){++deliveryPage;renderDelivery();}});
})();
