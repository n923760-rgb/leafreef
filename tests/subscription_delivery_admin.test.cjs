'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('app/static/subscription-delivery-admin.js','utf8');
const daily=fs.readFileSync('app/static/subscription-daily-admin.js','utf8');
const html=fs.readFileSync('app/static/admin.html','utf8')+fs.readFileSync('app/static/admin-lazy.js','utf8');
const tick=()=>new Promise(r=>setImmediate(r));
const row={id:'d',contract_id:'c',cycle_id:'cy',date:'2027-01-06',status:'scheduled',requires_review:false,overdue:false};
const detail={...row,customer_name:'<img src=x>',customer_phone:'0500000000',city_id:'abha',address:'Synthetic private address',next_status:'preparing'};
function harness(replies,confirmed=true,includeDaily=false){
  const elements=new Map(),calls=[],refreshes=[],confirmations=[];
  const element=(tag='div')=>({tag,hidden:false,open:false,disabled:false,value:'',children:[],events:{},textContent:'',
    append(...items){this.children.push(...items);},replaceChildren(...items){this.children=items;this.textContent='';},
    addEventListener(k,fn){(this.events[k]??=[]).push(fn);},fire(k){return Promise.all((this.events[k]||[]).map(fn=>fn()));},
    showModal(){this.open=true;},close(){this.open=false;this.fire('close');}});
  const get=id=>{if(!elements.has(id))elements.set(id,element());return elements.get(id);};
  const window={addEventListener(){},confirm(msg){confirmations.push(msg);return confirmed;}};
  const context={window,document:{getElementById:get,createElement:element},navigator:{clipboard:{writeText:async()=>{}}},
    call:async(...args)=>{calls.push(args);if(!replies.length)throw Error('unexpected');return await replies.shift();}};
  if(includeDaily)vm.runInNewContext(daily,context);
  vm.runInNewContext(source,context);
  return {get,calls,refreshes,confirmations,ops:window.leafreefDeliveryOperations,
    open:d=>window.leafreefDeliveryOperations.open(d||row,msg=>refreshes.push(msg))};
}
test('detail is scoped, private text is literal and reset erases it',async()=>{
  const h=harness([detail]);await h.open();
  assert.equal(h.calls[0][0],'/api/admin/subscription-deliveries/c/cy/d');
  assert.equal(h.get('subscriptionDeliveryPrivate').children[0].children[1].textContent,'<img src=x>');
  assert.equal(h.get('subscriptionDeliveryAdvance').textContent,'بدء التجهيز');
  h.ops.reset();assert.equal(h.get('subscriptionDeliveryDialog').open,false);
  assert.deepEqual(h.get('subscriptionDeliveryPrivate').children,[]);
});
test('cancel confirmation and duplicate clicks never send duplicate writes',async()=>{
  const no=harness([detail],false);await no.open();
  await no.get('subscriptionDeliveryAdvance').fire('click');assert.equal(no.calls.length,1);
  let resolve;const pending=new Promise(r=>resolve=r);
  const yes=harness([detail,pending]);await yes.open();
  const button=yes.get('subscriptionDeliveryAdvance');
  const first=button.fire('click');await button.fire('click');
  assert.equal(yes.calls.length,2);assert.equal(yes.confirmations.length,1);
  assert.equal(yes.calls[1][1],'POST');
  assert.equal(JSON.stringify(yes.calls[1][2]),JSON.stringify({expected:'scheduled',target:'preparing',confirmed:true}));
  resolve({id:'d',status:'preparing'});await first;
  assert.equal(yes.refreshes.length,1);assert.match(yes.refreshes[0],/تم تحديث/);
  assert.equal(yes.get('subscriptionDeliveryPrivate').hidden,true);
});
test('lost or invalid responses demand fresh report, no automatic retry',async()=>{
  for(const reply of [null,{id:'wrong',status:'preparing'}]){
    const h=harness([detail,reply]);await h.open();
    await h.get('subscriptionDeliveryAdvance').fire('click');
    assert.equal(h.calls.length,2);assert.match(h.refreshes[0],/تعذّر التحقق/);
    assert.equal(h.get('subscriptionDeliveryAdvance').disabled,true);
  }
});
test('mismatched, stale or unavailable detail cannot advance; late PII ignored',async()=>{
  for(const data of [{...detail,id:'other'},{...detail,status:'preparing',next_status:'delivering'},{...detail,next_status:null},{...detail,next_status:'delivered'}]){
    const h=harness([data]);await h.open();assert.equal(h.get('subscriptionDeliveryAdvance').disabled,true);
  }
  let resolve;const h=harness([new Promise(r=>resolve=r)]);const opening=h.open();h.ops.reset();resolve(detail);await opening;
  assert.equal(h.get('subscriptionDeliveryPrivate').hidden,true);assert.equal(h.get('subscriptionDeliveryPrivate').children.length,0);
});
test('daily list only renders action after availability and valid scoped row',async()=>{
  const r={date:row.date,counts:{scheduled:1,preparing:0,delivering:0},overdue:0,requires_review:0,preparation_complete:true,
    deliveries:[row],preparation:[{name:'خضار',variant_name:'عبوة',weight:150,unit:'جم',quantity:1,total_weight:150,modifiers:[]}]};
  for(const ready of [false,true]){
    const h=harness([r,{ready}],true,true);
    h.get('subscriptionContractsSettings').open=true;h.get('subscriptionDailySettings').open=true;
    await h.get('subscriptionDailySettings').fire('toggle');await tick();
    assert.equal(h.get('subscriptionDailyDeliveryRows').children[0].children.length,ready?2:1);
    assert.equal(h.calls[1][0],'/api/admin/subscription-deliveries/availability');
  }
});
test('private dialog is separate, no unsafe rendering, no storage',()=>{
  assert.match(html,/<dialog id="subscriptionDeliveryDialog"/);
  assert.equal((html.match(/subscription-delivery-admin\.js/g)||[]).length,1);
  assert.doesNotMatch(source,/innerHTML|insertAdjacentHTML|localStorage|sessionStorage/);
});
