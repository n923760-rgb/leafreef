'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const script=fs.readFileSync('app/static/subscription-contracts-admin.js','utf8');
const html=fs.readFileSync('app/static/admin.html','utf8');
function harness(replies, statusReady=false, confirm=false){
  const elements=new Map(),calls=[],writes=[];
  function element(tag='div'){
    return {tag,hidden:false,open:false,value:'',children:[],events:{},dataset:{},textContent:'',
      append(...nodes){this.children.push(...nodes);},
      replaceChildren(...nodes){this.children=nodes;this.textContent='';},
      addEventListener(event,handler){this.events[event]=handler;},
      focus(){this.focused=true;},fire(event){return this.events[event]?.();}};
  }
  const get=id=>{if(!elements.has(id))elements.set(id,element());return elements.get(id);};
  const root=get('subscriptionContractsSettings');root.hidden=true;
  vm.runInNewContext(script,{document:{getElementById:get,createElement:element},URLSearchParams,money:n=>(n/100).toFixed(2),
    window:{confirm:()=>confirm},call:async (url,method='GET',body)=>{calls.push(url);if(method!=='GET')writes.push({url,method,body});if(url.endsWith('/subscription-status/availability'))return {ready:statusReady};if(url.endsWith('/summary'))return summary;if(!replies.length)throw Error('unexpected request');return await replies.shift();}});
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
    {items:[{id:'x',index:0,start_date:'2027-01-01',end_date:'2027-01-08',due_halalas:5000,collected_halalas:1000,remaining_halalas:4000,delivery_count:1}],next_after:0},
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
  assert.match(html,/subscription-contracts-admin\.js\?v=attention-1/);
});
