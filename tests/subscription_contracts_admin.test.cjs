'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const script=fs.readFileSync('app/static/subscription-contracts-admin.js','utf8');
const html=fs.readFileSync('app/static/admin.html','utf8');
function harness(replies){
  const elements=new Map(),calls=[];
  function element(tag='div'){
    return {tag,hidden:false,open:false,value:'',children:[],events:{},textContent:'',
      append(...nodes){this.children.push(...nodes);},
      replaceChildren(...nodes){this.children=nodes;this.textContent='';},
      addEventListener(event,handler){this.events[event]=handler;},
      focus(){},fire(event){return this.events[event]?.();}};
  }
  const get=id=>{if(!elements.has(id))elements.set(id,element());return elements.get(id);};
  const root=get('subscriptionContractsSettings');root.hidden=true;
  vm.runInNewContext(script,{document:{getElementById:get,createElement:element},URLSearchParams,money:n=>(n/100).toFixed(2),
    call:async url=>{calls.push(url);if(!replies.length)throw Error('unexpected request');return await replies.shift();}});
  return {get,root,calls};
}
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
  await tick();assert.equal(h.root.hidden,false);assert.equal(h.calls.length,1);
  h.root.open=true;h.root.fire('toggle');await tick();
  const card=h.get('subscriptionContractList').children[0];assert.equal(card.children[0].textContent,row.customer_name);
  assert.ok(card.children.some(x=>x.textContent.includes('40.00')));
  card.children.at(-1).fire('click');await tick();
  assert.equal(h.get('subscriptionCycleNext').hidden,false);
  h.get('subscriptionCycleList').children[0].children.at(-1).fire('click');await tick();
  assert.match(h.calls[3],/\/a\/cycles\/x\/deliveries$/);
  assert.equal(h.get('subscriptionDeliveryList').children[1].textContent,'2027-01-02 · مجدول');
  h.get('subscriptionContractFilter').value='paused';h.get('subscriptionContractFilter').fire('change');await tick();
  assert.match(h.calls[4],/status=paused/);assert.equal(h.get('subscriptionContractDetail').hidden,true);
});
test('closing invalidates late results; all controls are read-only and initially hidden',async()=>{
  let resolve;const pending=new Promise(r=>resolve=r);
  const h=harness([{ready:true},pending]);await tick();
  h.root.open=true;h.root.fire('toggle');h.root.open=false;h.root.fire('toggle');
  resolve({items:[row],next_after:'a'});await tick();
  assert.equal(h.get('subscriptionContractList').children.length,0);
  assert.match(html,/id="subscriptionContractsSettings" hidden/);
  assert.equal((html.match(/subscription-contracts-admin\.js/g)||[]).length,1);
  assert.doesNotMatch(script,/innerHTML|insertAdjacentHTML|\bPOST\b|\bPUT\b|\bDELETE\b/);
});
