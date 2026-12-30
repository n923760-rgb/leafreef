'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('app/static/subscription-activation-admin.js','utf8');
const tick=()=>new Promise(resolve=>setImmediate(resolve));
const terms=(id='contract',extra={})=>({contract_id:id,index:1,city_id:'riyadh',start_date:'2027-01-01',end_date:'2027-01-08',delivery_count:2,due_halalas:13050,...extra});
async function harness({responses=[],preview=id=>terms(id),ready=true}={}){
  const nodes=new Map(),writes=[],reads=[];
  function node(){return {value:'',checked:false,disabled:false,hidden:true,open:false,textContent:'',children:[],events:{},
    addEventListener(k,fn){this.events[k]=fn;},focus(){this.focused=true;},scrollIntoView(){},click(){this.clicked=true;},
    append(...items){this.children.push(...items);},replaceChildren(...items){this.children=items;},
    querySelectorAll(){return this.children.map(label=>label.children[0]);},querySelector(){return get('summary');},
    reportValidity(){return true;},fire(k,event={}){return this.events[k]?.(event);}};}
  function get(id){if(!nodes.has(id))nodes.set(id,node());return nodes.get(id);}
  const window={addEventListener(){}};
  vm.runInNewContext(source,{document:{getElementById:get,createElement:node},window,money:n=>(n/100).toFixed(2),
    call:async url=>{reads.push(url);if(url.endsWith('/availability'))return {ready};return preview(url.split('/').at(-2),url);},
    adminFetch:async(url,method,body)=>{writes.push(JSON.parse(JSON.stringify({url,method,body})));const r=responses.shift();if(r instanceof Error)throw r;return r||{ok:true,json:async()=>({cycle_id:'cycle'})};}});
  await tick();
  const form=get('activationForm'),confirm=get('activationConfirmed'),address=get('activationAddress'),save=get('activationSave');
  return {get,window,writes,reads,confirm,address,save,open:(id='contract',name='عميل')=>window.leafreefRenewal.open(id,name),
    dates:()=>get('activationDates').querySelectorAll(),
    setAddress(v){address.value=v;form.fire('input',{target:address});},
    approve(){confirm.checked=true;confirm.fire('change');},
    submit(){return form.fire('submit',{preventDefault(){}});}};
}
test('renewal shows identified subscriber, next cycle, city, exact amount and inclusive last day',async()=>{
  const h=await harness();await h.open('contract','<b>عميل</b>');
  assert.match(h.get('activationContract').textContent,/<b>عميل<\/b> · contract/);
  assert.match(h.get('activationSummary').textContent,/الفترة 2.*2027-01-07.*riyadh.*130\.50/);
  assert.deepEqual(h.dates().map(d=>[d.min,d.max,d.value]),[['2027-01-01','2027-01-07','2027-01-01'],['2027-01-01','2027-01-07','2027-01-04']]);
  h.setAddress('الرياض شارع 10');await h.submit();assert.equal(h.writes.length,0);
  h.approve();await h.submit();
  assert.deepEqual(h.writes,[{url:'/api/admin/subscription-renewal/contract',method:'POST',body:{index:1,dates:['2027-01-01','2027-01-04'],city_id:'riyadh',address:'الرياض شارع 10',confirmed:true,payment_override:false}}]);
  assert.equal(h.address.value,'');assert.equal(h.get('subscriptionContractRefresh').clicked,true);
});
test('invalid dates, duplicate dates and control characters cannot submit',async()=>{
  for(const value of ['2027-01-08','2026-12-31','2027-02-30','2027-01-01']){
    const h=await harness();await h.open();h.setAddress('عنوان اختبار');h.dates()[1].value=value;h.approve();await h.submit();
    assert.equal(h.writes.length,0,value);assert.equal(h.confirm.checked,false);
  }
  const h=await harness();await h.open();h.setAddress('عنوان\nاختبار');h.approve();await h.submit();assert.equal(h.writes.length,0);
});
test('invalid previews and unavailable feature fail closed',async()=>{
  for(const extra of [{index:1201},{index:0},{city_id:''},{contract_id:'another'},{start_date:'2027-02-30',end_date:'2027-03-08'},{delivery_count:29},{due_halalas:0}]){
    const h=await harness({preview:id=>terms(id,extra)});await h.open();h.approve();await h.submit();assert.equal(h.save.disabled,true);assert.equal(h.writes.length,0);
  }
  const h=await harness({ready:false});await h.open();assert.equal(h.reads.length,2);assert.equal(h.get('subscriptionActivationSettings').hidden,true);
});
test('stale preview response cannot replace a newer subscriber',async()=>{
  let release;const h=await harness({preview:id=>id==='first'?new Promise(r=>{release=r;}):terms(id)});
  const first=h.open('first');await h.open('second');release(terms('first'));await first;
  assert.match(h.get('activationContract').textContent,/second/);h.setAddress('عنوان اختبار');h.approve();await h.submit();assert.match(h.writes[0].url,/second$/);
});
test('uncertain result freezes request even when another subscriber is selected',async()=>{
  const h=await harness({responses:[new Error('network'),{ok:false,status:409}]});await h.open();h.setAddress('عنوان اختبار');h.approve();await h.submit();
  assert.equal(h.get('activationFields').disabled,true);await h.open('other');h.setAddress('عنوان مختلف');await h.submit();
  assert.deepEqual(h.writes[0],h.writes[1]);assert.match(h.get('activationContract').textContent,/contract/);assert.equal(h.get('activationFields').disabled,true);
  await h.submit();assert.deepEqual(h.writes[0],h.writes[2]);assert.equal(h.address.value,'');
});
test('definitive conflict requires fresh preview; activation uses same validation without renewal index',async()=>{
  const h=await harness({responses:[{ok:false,status:409}]});await h.open();h.setAddress('عنوان اختبار');h.approve();await h.submit();
  assert.equal(h.save.disabled,true);assert.equal(h.address.value,'');h.approve();await h.submit();assert.equal(h.writes.length,1);
  await h.window.leafreefActivation.open('pending','عميل جديد');h.setAddress('عنوان اختبار');h.approve();h.setAddress('عنوان معدل');assert.equal(h.confirm.checked,false);await h.submit();assert.equal(h.writes.length,1);
  h.approve();await h.submit();assert.equal(h.writes[1].url,'/api/admin/subscription-activation/pending');assert.equal('index' in h.writes[1].body,false);
});
test('admin HTML provides identity and reviewed asset versions',()=>{
  const html=fs.readFileSync('app/static/admin.html','utf8')+fs.readFileSync('app/static/admin-lazy.js','utf8');
  assert.match(html,/id="activationContract"/);assert.match(html,/subscription-activation-admin\.js\?v=schedule-review-terms-4/);
  assert.match(html,/subscription-contracts-admin\.js\?v=[a-z0-9-]+/);
});
