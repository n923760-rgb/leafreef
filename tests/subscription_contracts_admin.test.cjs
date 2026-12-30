'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const script=fs.readFileSync('app/static/subscription-contracts-admin.js','utf8');
const html=fs.readFileSync('app/static/admin.html','utf8')+fs.readFileSync('app/static/admin-lazy.js','utf8');
function harness(replies, statusReady=false, confirm=false, collection=null){
  const elements=new Map(),calls=[],writes=[];
  function element(tag='div'){
    return {tag,hidden:false,open:false,value:'',children:[],events:{},dataset:{},textContent:'',
      append(...nodes){this.children.push(...nodes);},
      replaceChildren(...nodes){this.children=nodes;this.textContent='';},
      addEventListener(event,handler){this.events[event]=handler;},
      setAttribute(k,v){this[k]=v;},focus(){this.focused=true;},fire(event){return this.events[event]?.({preventDefault(){}});}};
  }
  const get=id=>{if(!elements.has(id))elements.set(id,element());return elements.get(id);};
  const root=get('subscriptionContractsSettings');root.hidden=true;
  vm.runInNewContext(script,{document:{getElementById:get,createElement:element},URLSearchParams,money:n=>(n/100).toFixed(2),
    window:{confirm:()=>confirm,leafreefCollection:collection},call:async (url,method='GET',body)=>{calls.push(url);if(method!=='GET')writes.push({url,method,body});if(url.endsWith('/subscription-status/availability'))return {ready:statusReady};if(url.endsWith('/summary'))return summary;if(!replies.length)throw Error('unexpected request');return await replies.shift();}});
  return {get,root,calls,writes};
}
const summary={as_of:'2027-01-01',active:1,pending:0,paused:0,renewal_due:1,renewal_overdue:0,open_deliveries_today:0,contracts_with_balance:1,due_halalas:5000,collected_halalas:1000,remaining_halalas:4000};
const tick=()=>new Promise(resolve=>setImmediate(resolve));
const row={id:'a',customer_name:'<img src=x onerror=bad>',plan_name:'خضار',cadence:'weekly',status:'active',agreed_cycle_halalas:5000,scheduled_due_halalas:5000,collected_halalas:1000,remaining_halalas:4000,earliest_open_delivery:'2027-01-01'};
test('disabled or unavailable subscriptions remain hidden and never fetch contract data',async()=>{
  const h=harness([{ready:false}]);await tick();
  assert.equal(h.root.hidden,true);assert.equal(h.calls.length,1);
  h.root.open=true;h.root.fire('toggle');await tick();assert.equal(h.calls.length,1);
});
test('lazy read, plain-text names, scoped cycle delivery and filter',async()=>{
  const h=harness([{ready:true},{items:[row],next_after:null},
    {items:[{id:'x',index:0,start_date:'2027-01-01',end_date:'2027-01-08',due_halalas:5000,collected_halalas:1000,remaining_halalas:4000,delivery_count:1,delivered_count:0,open_count:1,canceled_count:0}],next_after:0},
    [{id:'d',date:'2027-01-02',status:'scheduled'}],{items:[],next_after:null}]);
  await tick();assert.equal(h.root.hidden,false);assert.equal(h.calls.length,2);
  h.root.open=true;h.root.fire('toggle');await tick();
  const card=h.get('subscriptionContractList').children[0];assert.equal(card.children[0].children[0].tag,'h3');
  assert.equal(card.children[0].children[0].textContent,row.customer_name);
  assert.equal(card.children[0].children[1].textContent,'نشط');
  const amounts=card.children.find(x=>x.className==='subscriberAmounts');
  assert.equal(amounts.tag,'dl');
  assert.deepEqual(amounts.children.map(x=>x.children.map(y=>y.textContent)),[['المستحق','50.00 ر.س'],['المحصل','10.00 ر.س'],['المتبقي','40.00 ر.س']]);
  card.children.at(-1).fire('click');await tick();
  assert.equal(h.get('subscriptionCycleNext').hidden,false);
  h.get('subscriptionCycleList').children[0].children.at(-1).fire('click');await tick();
  assert.match(h.calls[5],/\/a\/cycles\/x\/deliveries$/);
  assert.equal(h.get('subscriptionDeliveryList').children[1].textContent,'2027-01-02 · مجدول');
  h.get('subscriptionContractFilter').value='paused';h.get('subscriptionContractFilter').fire('change');await tick();
  assert.match(h.calls.at(-1),/status=paused/);assert.equal(h.get('subscriptionContractDetail').hidden,true);
});
test('closing invalidates late results; unsafe HTML and unapproved writes are absent',async()=>{
  let resolve;const pending=new Promise(r=>resolve=r);
  const h=harness([{ready:true},pending]);await tick();
  h.root.open=true;h.root.fire('toggle');h.root.open=false;h.root.fire('toggle');
  resolve({items:[row],next_after:'a'});await tick();
  assert.equal(h.get('subscriptionContractList').children.length,0);
  assert.match(html,/id="subscriptionContractsSettings" hidden/);
  assert.equal((html.match(/subscription-contracts-admin\.js/g)||[]).length,1);
  assert.doesNotMatch(script,/innerHTML|insertAdjacentHTML|\bPUT\b|\bDELETE\b/);
  assert.equal(h.writes.length,0);
});

test('summary renders and status mutation requires confirmation',async()=>{
  for(const confirmed of [false,true]){
    const h=harness([{ready:true},{items:[row],next_after:null},{status:'paused'},{items:[],next_after:null}],true,confirmed);
    await tick();h.root.open=true;h.root.fire('toggle');await tick();
    assert.equal(h.get('subscriptionSummaryMetrics').children.length,10);
    const card=h.get('subscriptionContractList').children[0];
    const pause=card.children.find(x=>x.textContent==='إيقاف مؤقت');
    assert.ok(pause);pause.fire('click');await tick();
    assert.equal(h.writes.length,confirmed?1:0);
    if(confirmed){
      assert.equal(h.writes[0].url,'/api/admin/subscription-status/a');
      assert.equal(h.writes[0].method,'POST');
      assert.equal(JSON.stringify(h.writes[0].body),JSON.stringify({expected:'active',target:'paused',confirmed:true}));
    }
  }
});

test('summary shortcuts filter subscribers without writes and clear on close',async()=>{
  const h=harness([{ready:true},{items:[row],next_after:null},{items:[row],next_after:null}]);
  await tick();h.root.open=true;h.root.fire('toggle');await tick();
  const metrics=h.get('subscriptionSummaryMetrics');
  assert.deepEqual(metrics.children.slice(0,4).map(x=>x.children[0].textContent),
    ['اشتراكات نشطة','بانتظار التفعيل','توصيلات اليوم المفتوحة','تجديد خلال 7 أيام']);
  assert.equal(metrics.children.filter(x=>x.className.includes('subscriptionFinancialMetric')).length,3);
  const card=h.get('subscriptionContractList').children[0];
  assert.equal(card.children[0].children[1].dataset.status,'active');
  metrics.children[0].children[1].children[0].fire('click');await tick();
  assert.equal(h.get('subscriptionContractFilter').value,'active');
  assert.equal(h.get('subscriptionContractFilter').focused,true);
  assert.match(h.calls.at(-1),/status=active/);
  assert.equal(h.writes.length,0);
  h.root.open=false;h.root.fire('toggle');
  assert.equal(metrics.children.length,0);
  assert.equal(h.get('subscriptionSummaryStatus').textContent,'');
});

test('attention shortcuts set the server filter, combine status and preserve pagination',async()=>{
  const h=harness([{ready:true},{items:[row],next_after:null},{items:[row],next_after:'a'},{items:[row],next_after:null},{items:[row],next_after:null},{items:[row],next_after:null}]);
  await tick();h.root.open=true;h.root.fire('toggle');await tick();
  const metrics=h.get('subscriptionSummaryMetrics');
  h.get('subscriptionContractFilter').value='paused';
  metrics.children[6].children[1].children[0].fire('click');await tick();
  assert.equal(h.get('subscriptionAttentionFilter').value,'balance');
  assert.equal(h.get('subscriptionAttentionFilter').focused,true);
  assert.equal(h.get('subscriptionContractFilter').value,'');
  assert.match(h.calls.at(-1),/attention=balance/);
  h.get('subscriptionContractNext').fire('click');await tick();
  assert.match(h.calls.at(-1),/attention=balance&after=a/);
  h.get('subscriptionContractFilter').value='active';h.get('subscriptionContractFilter').fire('change');await tick();
  assert.match(h.calls.at(-1),/status=active&attention=balance/);
  h.get('subscriptionSummaryMetrics').children[3].children[1].children[0].fire('click');await tick();
  assert.equal(h.get('subscriptionContractFilter').value,'');
  assert.match(h.calls.at(-1),/attention=renewal_due/);
  assert.equal(h.writes.length,0);
  assert.match(html,/id="subscriptionAttentionFilter"/);
  assert.match(html,/subscription-contracts-admin\.js\?v=[a-z0-9-]+/);
});

test('cycle cards distinguish collected balances and delivered/open/canceled shipments',async()=>{
  const collected=[],collection={available:()=>true,open:(contract,cycle)=>collected.push({contract,cycle})};
  const base={id:'x',index:0,start_date:'2027-01-01',end_date:'2027-01-08',due_halalas:5000,collected_halalas:1000,remaining_halalas:4000,delivery_count:4,delivered_count:2,open_count:1,canceled_count:1};
  const h=harness([{ready:true},{items:[row],next_after:null},{items:[base,
    {...base,id:'y',index:1,collected_halalas:5000,remaining_halalas:0},
    {...base,id:'z',index:2,collected_halalas:0,remaining_halalas:5000,delivery_count:0,delivered_count:0,open_count:0,canceled_count:0}],next_after:null},
    {items:[],next_after:null}],false,false,collection);
  await tick();h.root.open=true;h.root.fire('toggle');await tick();
  h.get('subscriptionContractList').children[0].children.at(-1).fire('click');await tick();
  const cards=h.get('subscriptionCycleList').children;
  assert.deepEqual(cards.map(c=>c.children[0].children[1].dataset.status),['partial','paid','unpaid']);
  const progress=cards[0].children.find(c=>c.className==='cycleDeliveryProgress');
  assert.equal(progress.children[1].tag,'progress');assert.equal(progress.children[1].max,4);assert.equal(progress.children[1].value,2);
  assert.equal(progress.children[2].textContent,'مفتوحة: 1 · ملغاة: 1');
  assert.equal(cards[2].children.find(c=>c.className==='cycleDeliveryProgress').children.some(c=>c.tag==='progress'),false);
  assert.equal(cards[1].children.some(c=>c.textContent==='تسجيل دفعة'),false);
  cards[0].children.find(c=>c.textContent==='تسجيل دفعة').fire('click');assert.equal(collected[0].contract,'a');assert.equal(collected[0].cycle.id,'x');
  cards[1].children.find(c=>c.textContent==='سجل الدفعات').fire('click');await tick();
  assert.match(h.calls.at(-1),/\/a\/payments\?limit=15&cycle_id=y$/);assert.equal(h.get('subscriptionDeliveryList').children[0].textContent,'سجل دفعات الفترة 2');
  assert.equal(h.writes.length,0);
});
test('inconsistent progress or financial data never creates misleading indicators or payment actions',async()=>{
  const h=harness([{ready:true},{items:[row],next_after:null},{items:[{id:'x',index:0,start_date:'2027-01-01',end_date:'2027-01-08',due_halalas:5000,collected_halalas:1000,remaining_halalas:0,delivery_count:2,delivered_count:3,open_count:0,canceled_count:0}],next_after:null}],false,false,{available:()=>true});
  await tick();h.root.open=true;h.root.fire('toggle');await tick();
  h.get('subscriptionContractList').children[0].children.at(-1).fire('click');await tick();
  const card=h.get('subscriptionCycleList').children[0];
  assert.equal(card.children[0].children[1].textContent,'الرصيد غير متاح');
  assert.equal(card.children.some(c=>c.textContent==='تسجيل دفعة'),false);
  assert.equal(card.children.find(c=>c.className==='cycleDeliveryProgress').children[0].textContent,'تقدم التوصيلات غير متاح');
  assert.match(html,/subscription-contracts-admin\.js\?v=completed-state-1/);
});

test('subscriber search is explicit, body-only, server-paged and reset on close or summary shortcut',async()=>{
  const page={items:[{...row,cycle_count:2}],next_after:'a'};
  const h=harness([{ready:true},page,page,page,page,page,page,page]);
  await tick();h.root.open=true;h.root.fire('toggle');await tick();
  const input=h.get('subscriptionContractSearch');
  const form=h.get('subscriptionContractSearchForm');
  input.value='  أحمد  ';
  assert.equal(h.writes.length,0);
  form.fire('submit');await tick();
  assert.equal(h.writes[0].method,'POST');
  assert.match(h.writes[0].url,/\/search\?limit=15$/);
  assert.equal(h.writes[0].body.search,'أحمد');
  assert.ok(h.calls.every(url=>!url.includes('أحمد')&&!url.includes('%D8')));
  const card=h.get('subscriptionContractList').children[0];
  assert.equal(card.children.find(n=>n.className==='micro subscriberReference').children[0].textContent,'a');
  assert.ok(card.children.some(n=>n.textContent==='عدد الفترات المسجلة: 2'));
  assert.equal(h.get('subscriptionContractStatus').textContent,'نتائج البحث');
  h.get('subscriptionContractNext').fire('click');await tick();
  assert.match(h.writes.at(-1).url,/after=a/);
  assert.equal(h.writes.at(-1).body.search,'أحمد');
  h.get('subscriptionContractFilter').value='active';h.get('subscriptionContractFilter').fire('change');await tick();
  assert.match(h.writes.at(-1).url,/status=active/);
  assert.doesNotMatch(h.writes.at(-1).url,/after=/);
  h.get('subscriptionSummaryMetrics').children[6].children[1].children[0].fire('click');await tick();
  assert.equal(input.value,'');assert.match(h.calls.at(-1),/attention=balance/);
  assert.doesNotMatch(h.calls.at(-1),/search/);
  input.value='Synthetic';form.fire('submit');await tick();
  h.get('subscriptionContractSearchClear').fire('click');await tick();
  assert.equal(input.value,'');assert.equal(input.focused,true);assert.doesNotMatch(h.calls.at(-1),/search/);
  assert.equal(h.get('subscriptionContractList').children.length,1);
  input.value='another';h.root.open=false;h.root.fire('toggle');
  assert.equal(input.value,'');
  assert.match(html,/id="subscriptionContractSearch" type="search" maxlength="100"/);
});

test('stale search reply cannot overwrite a newer search or repopulate a closed panel',async()=>{
  let older, newest;
  const pending=new Promise(r=>older=r), late=new Promise(r=>newest=r);
  const page={items:[row],next_after:null};
  const h=harness([{ready:true},page,pending,{items:[],next_after:null},late]);
  await tick();h.root.open=true;h.root.fire('toggle');await tick();
  const input=h.get('subscriptionContractSearch'),form=h.get('subscriptionContractSearchForm');
  input.value='First';form.fire('submit');await tick();
  input.value='Second';form.fire('submit');await tick();
  older(page);await tick();
  assert.equal(h.get('subscriptionContractList').children.length,0);
  assert.equal(h.get('subscriptionContractStatus').textContent,'لا توجد اشتراكات مطابقة.');
  input.value='Third';form.fire('submit');await tick();
  h.root.open=false;h.root.fire('toggle');newest(page);await tick();
  assert.equal(input.value,'');assert.equal(h.get('subscriptionContractList').children.length,0);
});

test('contract and cycle payment history is read-only even with collection disabled, with reversible keyset paging',async()=>{
  const cycle={id:'x',index:0,start_date:'2027-01-01',end_date:'2027-01-08',due_halalas:5000,collected_halalas:1000,remaining_halalas:4000,delivery_count:0,delivered_count:0,open_count:0,canceled_count:0};
  const receipt={id:'p2',amount_halalas:700,created:'2027-01-02T12:00:00+00:00',cycle_index:0,start_date:cycle.start_date,end_date:cycle.end_date};
  const first={items:[receipt],next_after:'p2'},second={items:[{...receipt,id:'p1',amount_halalas:300}],next_after:null};
  const h=harness([{ready:true},{items:[row],next_after:null},{items:[cycle],next_after:null},first,second,first,second]);
  await tick();h.root.open=true;h.root.fire('toggle');await tick();
  h.get('subscriptionContractList').children[0].children.at(-1).fire('click');await tick();
  const card=h.get('subscriptionCycleList').children[0];
  assert.equal(card.children.some(c=>c.textContent==='تسجيل دفعة'),false);
  h.get('subscriptionContractPayments').fire('click');await tick();
  assert.match(h.calls.at(-1),/\/a\/payments\?limit=15$/);
  const list=h.get('subscriptionDeliveryList');
  assert.equal(list.children[0].textContent,'سجل جميع دفعات الاشتراك');
  assert.match(list.children[1].textContent,/إجمالي هذه الصفحة: 7.00/);
  assert.equal(list.children[2].children[0].textContent,'7.00 ر.س');
  list.children.at(-1).children[0].fire('click');await tick();
  assert.match(h.calls.at(-1),/after=p2/);
  assert.equal(list.children[2].children[0].textContent,'3.00 ر.س');
  list.children.at(-1).children[0].fire('click');await tick();
  assert.doesNotMatch(h.calls.at(-1),/after=/);
  card.children.find(c=>c.textContent==='سجل الدفعات').fire('click');await tick();
  assert.match(h.calls.at(-1),/cycle_id=x/);
  assert.equal(list.children[0].textContent,'سجل دفعات الفترة 1');
  assert.equal(h.writes.length,0);
  assert.match(html,/id="subscriptionContractPayments"/);
});
test('late or malformed ledger responses cannot replace shipments or show invented totals',async()=>{
  let resolve;
  const delayed=new Promise(r=>resolve=r);
  const cycle={id:'x',index:0,start_date:'2027-01-01',end_date:'2027-01-08',due_halalas:5000,collected_halalas:1000,remaining_halalas:4000,delivery_count:0,delivered_count:0,open_count:0,canceled_count:0};
  const h=harness([{ready:true},{items:[row],next_after:null},{items:[cycle],next_after:null},delayed,[],{items:[{id:'p',amount_halalas:-1}],next_after:null}]);
  await tick();h.root.open=true;h.root.fire('toggle');await tick();
  h.get('subscriptionContractList').children[0].children.at(-1).fire('click');await tick();
  h.get('subscriptionContractPayments').fire('click');await tick();
  h.get('subscriptionCycleList').children[0].children.at(-1).fire('click');await tick();
  resolve({items:[],next_after:null});await tick();
  const list=h.get('subscriptionDeliveryList');
  assert.equal(list.children[0].textContent,'شحنات الفترة 1');
  h.get('subscriptionContractPayments').fire('click');await tick();
  assert.match(list.children[1].textContent,/تعذّر تحميل الدفعات/);
  assert.equal(h.writes.length,0);
});

test('cycle payment filters are server-backed and reversible paging includes zero cursor',async()=>{
  const cycle={id:'x',index:0,start_date:'2027-01-01',end_date:'2027-01-08',due_halalas:5000,collected_halalas:1000,remaining_halalas:4000,delivery_count:0,delivered_count:0,open_count:0,canceled_count:0};
  const first={items:[cycle],next_after:0},second={items:[{...cycle,id:'z',index:2}],next_after:null};
  const h=harness([{ready:true},{items:[row],next_after:null},first,first,second,first,{items:[],next_after:null},first]);
  await tick();h.root.open=true;h.root.fire('toggle');await tick();
  const card=h.get('subscriptionContractList').children[0];
  card.children.at(-1).fire('click');await tick();
  const filter=h.get('subscriptionCyclePaymentFilter'),prev=h.get('subscriptionCyclePrev'),next=h.get('subscriptionCycleNext');
  filter.value='outstanding';filter.fire('change');await tick();
  assert.match(h.calls.at(-1),/payment_state=outstanding$/);
  assert.equal(prev.hidden,true);assert.equal(next.hidden,false);
  next.fire('click');await tick();assert.match(h.calls.at(-1),/payment_state=outstanding&after=0$/);
  assert.equal(prev.hidden,false);assert.equal(next.hidden,true);
  prev.fire('click');await tick();assert.doesNotMatch(h.calls.at(-1),/after=/);
  assert.match(h.calls.at(-1),/payment_state=outstanding$/);
  filter.value='paid';filter.fire('change');await tick();
  assert.match(h.calls.at(-1),/payment_state=paid$/);
  assert.equal(h.get('subscriptionCycleStatus').textContent,'لا توجد فترات مطابقة لحالة السداد.');
  h.get('subscriptionCycleRefresh').fire('click');await tick();
  assert.match(h.calls.at(-1),/payment_state=paid$/);
  h.root.open=false;h.root.fire('toggle');assert.equal(filter.value,'');
  assert.equal(h.writes.length,0);
  assert.match(html,/id="subscriptionCyclePaymentFilter"/);
});
test('late cycle filter reply cannot repopulate after a new filter',async()=>{
  let resolve;
  const pending=new Promise(r=>resolve=r);
  const h=harness([{ready:true},{items:[row],next_after:null},pending,{items:[],next_after:null}]);
  await tick();h.root.open=true;h.root.fire('toggle');await tick();
  h.get('subscriptionContractList').children[0].children.at(-1).fire('click');await tick();
  const filter=h.get('subscriptionCyclePaymentFilter');filter.value='paid';filter.fire('change');await tick();
  resolve({items:[{id:'x',index:0}],next_after:0});await tick();
  assert.equal(h.get('subscriptionCycleList').children.length,0);
  assert.equal(h.get('subscriptionCycleNext').hidden,true);
});

test('renewal badges are consistent with server days, scoped to active contracts, and never trigger writes',async()=>{
  const end='2027-01-15',variants=[
    {...row,id:'due',latest_cycle_end:end,renewal_state:'due',renewal_days:0},
    {...row,id:'overdue',latest_cycle_end:end,renewal_state:'overdue',renewal_days:-3},
    {...row,id:'soon',latest_cycle_end:end,renewal_state:'due',renewal_days:7},
    {...row,id:'later',latest_cycle_end:end,renewal_state:'upcoming',renewal_days:8},
    {...row,id:'new',latest_cycle_end:null,renewal_state:'unscheduled',renewal_days:null},
    {...row,id:'paused',status:'paused',latest_cycle_end:end,renewal_state:'inactive',renewal_days:null},
    {...row,id:'invalid',latest_cycle_end:end,renewal_state:'due',renewal_days:-1}
  ];
  const h=harness([{ready:true},{items:variants,next_after:null}]);
  await tick();h.root.open=true;h.root.fire('toggle');await tick();
  const groups=h.get('subscriptionContractList').children.map(card=>card.children.find(n=>n.className==='subscriptionRenewalInfo'));
  assert.equal(groups[0].children[0].children[0].textContent,end);
  assert.equal(groups[0].children[1].textContent,'موعد التجديد اليوم');
  assert.equal(groups[1].children[1].textContent,'أيام التأخر: 3');
  assert.equal(groups[1].children[1].dataset.status,'overdue');
  assert.equal(groups[2].children[1].textContent,'الأيام المتبقية: 7');
  assert.equal(groups[3].children[1].dataset.status,'upcoming');
  assert.match(groups[4].children[0].textContent,/لا توجد فترة مسجلة/);
  assert.equal(groups[5],undefined);
  assert.match(groups[6].children[0].textContent,/غير متاح/);
  assert.equal(h.writes.length,0);
});

 test('subscriber paging can return to prior cursor and resets on filter change',async()=>{
  const first={items:[row],next_after:'a'},second={items:[{...row,id:'b'}],next_after:null};
  const h=harness([{ready:true},first,first,second,first,second,first]);
  await tick();h.root.open=true;h.root.fire('toggle');await tick();
  const prev=h.get('subscriptionContractPrev'),next=h.get('subscriptionContractNext');
  h.get('subscriptionAttentionFilter').value='balance';h.get('subscriptionAttentionFilter').fire('change');await tick();
  assert.equal(prev.hidden,true);assert.equal(next.hidden,false);
  next.fire('click');await tick();assert.match(h.calls.at(-1),/attention=balance&after=a$/);
  assert.equal(prev.hidden,false);assert.equal(next.hidden,true);
  prev.fire('click');await tick();assert.match(h.calls.at(-1),/attention=balance$/);assert.equal(prev.hidden,true);
  next.fire('click');await tick();
  h.get('subscriptionContractFilter').value='active';h.get('subscriptionContractFilter').fire('change');await tick();
  assert.match(h.calls.at(-1),/status=active&attention=balance$/);assert.equal(prev.hidden,true);
  assert.equal(h.writes.length,0);
});

test('subscriber-facing administration copy consistently uses period terminology',()=>{
  const collection=fs.readFileSync('app/static/subscription-collection-admin.js','utf8');
  assert.match(collection,/المتبقي للفترة/);
  assert.doesNotMatch(collection,/المتبقي للدورة/);
  assert.doesNotMatch(script,/إجماليات جميع الدورات|جارٍ تحميل الدورات/);
  assert.match(script,/إجماليات جميع الفترات|جارٍ تحميل الفترات/);
  assert.doesNotMatch(html,/المستحقات تخص الدورات/);
  assert.match(html,/subscription-collection-admin\.js\?v=collection-terms-2/);
  for(const file of ['app/subscription_renewal_api.py','app/subscription_collection_api.py','scripts/check_catalog_browser.py','scripts/qa_subscription_customer_ui.cjs']){
    assert.doesNotMatch(fs.readFileSync(file,'utf8'),/الدورة|الدورات/,file);
  }
});

test('completion is explicit and posts completed state with confirmation',async()=>{
  const h=harness([{ready:true},{items:[row],next_after:null},{status:'completed'},
    {items:[{...row,status:'completed'}],next_after:null}],true,true);
  await tick();h.root.open=true;h.root.fire('toggle');await tick();
  const card=h.get('subscriptionContractList').children[0];
  const complete=card.children.find(x=>x.textContent==='إكمال الاشتراك');
  assert.ok(complete);complete.fire('click');await tick();
  assert.equal(h.writes.length,1);
  assert.equal(JSON.stringify(h.writes[0].body),JSON.stringify({expected:'active',target:'completed',confirmed:true}));
});
