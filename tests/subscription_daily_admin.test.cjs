'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('app/static/subscription-daily-admin.js','utf8');
const html=fs.readFileSync('app/static/admin.html','utf8')+fs.readFileSync('app/static/admin-lazy.js','utf8');
const tick=()=>new Promise(resolve=>setImmediate(resolve));
function report(date='2027-01-06',size=1){
  return {date,counts:{scheduled:1,preparing:0,delivering:0},overdue:1,requires_review:0,
    preparation_complete:true,deliveries:[{id:'ref-a',date:'2027-01-05',status:'scheduled',overdue:true,requires_review:false}],
    preparation:Array.from({length:size},(_,i)=>({name:'<img src=x> '+i,variant_name:'عبوة',weight:150,unit:'جم',
      quantity:2,total_weight:300,modifiers:[]}))};
}
function harness(replies){
  const elements=new Map(),calls=[],clipboard=[];
  const element=(tag='div')=>({tag,hidden:false,open:false,value:'',disabled:false,textContent:'',children:[],events:{},
    append(...items){this.children.push(...items);},replaceChildren(...items){this.children=items;this.textContent='';},
    addEventListener(k,fn){this.events[k]=fn;},fire(k){return this.events[k]?.();}});
  const get=k=>{if(!elements.has(k))elements.set(k,element());return elements.get(k);};
  const parent=get('subscriptionContractsSettings'),root=get('subscriptionDailySettings');
  parent.hidden=true;
  vm.runInNewContext(source,{document:{getElementById:get,createElement:element},
    navigator:{clipboard:{writeText:async value=>clipboard.push(value)}},
    call:async(...args)=>{calls.push(args);if(!replies.length)throw Error();return await replies.shift();}});
  return {get,parent,root,calls,clipboard,open(){parent.hidden=false;parent.open=true;root.open=true;root.fire('toggle');}};
}
test('daily report lazy loads; disabled parent makes no requests',async()=>{
  const h=harness([report()]);
  h.root.open=true;h.root.fire('toggle');await tick();
  assert.equal(h.calls.length,0);
  h.open();await tick();
  assert.equal(h.calls.length,1);assert.equal(h.calls[0][0],'/api/admin/subscription-contracts/daily-operations');
  assert.equal(h.get('subscriptionDailyDate').value,'2027-01-06');
  assert.equal(h.get('subscriptionDailyMetrics').children.length,5);
  assert.equal(h.get('subscriptionDailyMetrics').children[4].children[0].textContent,'تحتاج مراجعة');
  assert.equal(h.get('subscriptionDailyMetrics').children[4].children[1].textContent,'0');
  assert.equal(h.get('subscriptionDailyPrepRows').children[0].children[0].children[0].textContent,'<img src=x> 0 · عبوة · 150 جم');
});
test('complete report paginates and copies all groups without delivery identifiers',async()=>{
  const h=harness([report('2027-01-06',26)]);h.open();await tick();
  assert.equal(h.get('subscriptionDailyPrepRows').children.length,25);
  assert.equal(h.get('subscriptionDailyPrepNext').hidden,false);
  h.get('subscriptionDailyPrepNext').fire('click');
  assert.equal(h.get('subscriptionDailyPrepRows').children.length,1);
  assert.equal(h.get('subscriptionDailyPrepPrev').hidden,false);
  await h.get('subscriptionDailyCopy').fire('click');
  assert.equal(h.clipboard[0].split('\n').length,27);
  assert.doesNotMatch(h.clipboard[0],/ref-a/);
  assert.match(h.clipboard[0],/25 · عبوة/);
});
test('incomplete report and inconsistent data never show or copy totals',async()=>{
  const incomplete=report();incomplete.preparation_complete=false;incomplete.requires_review=1;
  incomplete.preparation=[];incomplete.deliveries[0].requires_review=true;
  const inconsistent=report();inconsistent.preparation[0].total_weight=301;
  const h=harness([incomplete,inconsistent]);h.open();await tick();
  assert.equal(h.get('subscriptionDailyPreparation').hidden,true);
  assert.equal(h.get('subscriptionDailyMetrics').children[4].children[1].textContent,'1');
  assert.equal(h.get('subscriptionDailyCopy').disabled,true);
  assert.equal(h.get('subscriptionDailyDeliveryDetails').hidden,false);
  await h.get('subscriptionDailyCopy').fire('click');assert.equal(h.clipboard.length,0);
  h.get('subscriptionDailyRefresh').fire('click');await tick();
  assert.equal(h.get('subscriptionDailyDeliveryDetails').hidden,true);
  assert.match(h.get('subscriptionDailyStatus').textContent,/تعذّر/);
});
test('changing date and closing invalidate late responses; refresh failures clear prior data',async()=>{
  let resolve;const slow=new Promise(r=>resolve=r);
  const h=harness([slow,report('2027-01-07'),report('2027-01-06')]);h.open();
  h.get('subscriptionDailyDate').value='2027-01-07';h.get('subscriptionDailyDate').fire('change');await tick();
  assert.match(h.calls[1][0],/day=2027-01-07$/);
  resolve(report());await tick();
  assert.equal(h.get('subscriptionDailyDate').value,'2027-01-07');
  h.get('subscriptionDailyToday').fire('click');
  h.parent.open=false;h.parent.fire('toggle');await tick();
  assert.equal(h.get('subscriptionDailyPreparation').hidden,true);
  assert.equal(h.root.open,false);
  assert.equal(h.get('subscriptionDailyCopy').disabled,true);
  h.open();await tick();assert.match(h.get('subscriptionDailyStatus').textContent,/تعذّر/);
});
test('initially collapsed, one script and no unsafe HTML or writes',()=>{
  assert.match(html,/<details[^>]+id="subscriptionDailySettings">/);
  assert.equal((html.match(/subscription-daily-admin\.js/g)||[]).length,1);
  assert.doesNotMatch(source,/innerHTML|insertAdjacentHTML|\bPOST\b|\bPUT\b|\bDELETE\b/);
});

test('delivery filter resets pagination and leaves preparation and copy intact',async()=>{
  const r=report();r.deliveries.push({id:'ref-b',date:r.date,status:'preparing',overdue:false,requires_review:false});r.counts.preparing=1;
  const h=harness([r]);h.open();await tick();
  const count=h.get('subscriptionDailyDeliveryCount');assert.equal(count.textContent,'الشحنات المطابقة: 2 من 2');
  const filter=h.get('subscriptionDailyDeliveryFilter');filter.value='overdue';filter.fire('change');
  assert.equal(count.textContent,'الشحنات المطابقة: 1 من 2');
  assert.equal(h.get('subscriptionDailyDeliveryRows').children.length,1);
  assert.equal(h.get('subscriptionDailyDeliveryRows').children[0].children[0].children[2].textContent,'ref-a');
  filter.value='preparing';filter.fire('change');assert.equal(h.get('subscriptionDailyDeliveryRows').children[0].children[0].children[2].textContent,'ref-b');
  filter.value='review';filter.fire('change');assert.match(h.get('subscriptionDailyDeliveryRows').children[0].textContent,/مطابقة/);
  assert.equal(count.textContent,'الشحنات المطابقة: 0 من 2');
  filter.value='';filter.fire('change');assert.equal(count.textContent,'الشحنات المطابقة: 2 من 2');
  assert.equal(h.get('subscriptionDailyPrepRows').children.length,1);await h.get('subscriptionDailyCopy').fire('click');assert.equal(h.clipboard.length,1);assert.equal(h.calls.length,1);
  h.parent.open=false;h.parent.fire('toggle');assert.equal(count.textContent,'');
});
