const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const script=fs.readFileSync('app/static/subscription-enrollment-admin.js','utf8');
const html=fs.readFileSync('app/static/admin.html','utf8')+fs.readFileSync('app/static/admin-lazy.js','utf8');
const rev='a'.repeat(64);
const token='b'.repeat(64);
const base='/api/admin/subscription-enrollment';
class Element {
  constructor(tag='div'){this.tag=tag;this.children=[];this.listeners={};this.value='';this.checked=false;this.hidden=true;this.open=false;}
  append(...nodes){this.children.push(...nodes);}
  replaceChildren(...nodes){this.children=nodes;this.value='';}
  querySelectorAll(selector){
    return this.children.flatMap(n=>typeof n==='string'?[]:[
      ...(n.tag==='input'&&(selector==='input'||n.checked)?[n]:[]),...n.querySelectorAll(selector)]);
  }
  addEventListener(type,fn){this.listeners[type]=fn;}
  fire(type){return this.listeners[type]?.({preventDefault(){}});}
  click(){return this.fire('click');}
  reportValidity(){return true;}
  reset(){for(const n of this.fields||[]){n.value='';n.checked=false;}}
}
function setup({ready=true,accepts=[]}={}){
  const els=new Map(),calls=[],writes=[];
  const el=id=>{if(!els.has(id))els.set(id,new Element());return els.get(id);};
  const items=[{product_id:'abc',variant_id:'v1',modifier_id:'',label:'<خيار>'},
    {product_id:'def',variant_id:'v2',modifier_id:'cut',label:'خيار ثانٍ'}];
  const plan={id:'p1',name:'<باقة>',cadence:'monthly',enabled:true,city_ids:['abha'],selection:{pick_count:1,choices:items}};
  let id=0;
  el('enrollmentForm').fields=['enrollmentName','enrollmentPhone','enrollmentPlan','enrollmentCity','enrollmentAnchor'].map(el);
  const ctx={document:{getElementById:el,createElement:t=>new Element(t)},window:new Element(),
    crypto:{randomUUID:()=>String(++id)},money:n=>(n/100).toFixed(2),
    call:async(url,method,body)=>{
      calls.push({url,method,body});
      if(url.endsWith('/availability'))return {ready};
      if(url.endsWith('/choices'))return items;
      if(url.endsWith('/cities'))return [{id:'abha',city:'أبها',enabled:1},{id:'other',city:'أخرى',enabled:1}];
      if(url.endsWith('/quote'))return {terms:{plan_id:'p1',plan_name:'<باقة>',cadence:'monthly',deliveries:1,price_halalas:10000,delivery_fee_halalas:1000,delivery_included:false},total_halalas:11000,anchor:body.anchor,city_id:body.city_id,delivery_menus:[[{name:'<منتج>',variant_name:'عبوة',weight:150,unit:'غ',quantity:2,modifiers:['تقطيع']}]],quote_token:token};
      return {revision:rev,offers:{enabled:true,plans:[plan,{...plan,id:'disabled',enabled:false}]}};
    },
    adminFetch:async(url,method,body)=>{writes.push({url,method,body:JSON.stringify(body)});const next=accepts.shift();if(next==='lost')throw Error();return next===409?{ok:false,status:409}:{ok:true,json:async()=>({contract_id:'contract1'})};}};
  vm.runInNewContext(script,ctx);
  const open=async()=>{await Promise.resolve();el('subscriptionEnrollmentSettings').open=true;await el('subscriptionEnrollmentSettings').fire('toggle');await new Promise(r=>setImmediate(r));};
  const fill=async()=>{
    await open();
    el('enrollmentPlan').value='p1';el('enrollmentPlan').fire('change');
    el('enrollmentCity').value='abha';el('enrollmentName').value='عميل';el('enrollmentPhone').value='0501234567';el('enrollmentAnchor').value='2099-01-01';
    const choice=el('enrollmentChoices').querySelectorAll('input')[0];choice.checked=true;el('enrollmentChoices').fire('change');
    await el('enrollmentForm').fire('submit');
  };
  return {el,calls,writes,open,fill};
}
test('hidden when disabled; no customer or offer requests',async()=>{
  const a=setup({ready:false});await a.open();
  assert.equal(a.el('subscriptionEnrollmentSettings').hidden,true);assert.equal(a.calls.length,1);
});
test('filters options, shows literal server pricing and preparation; edits invalidate quote',async()=>{
  const a=setup();await a.fill();
  assert.equal(a.el('enrollmentPlan').children.length,2);
  assert.deepEqual(a.el('enrollmentCity').children.map(n=>n.value),['','abha']);
  assert.equal(a.el('enrollmentChoices').querySelectorAll('input')[1].disabled,true);
  assert.equal(a.el('enrollmentPreview').hidden,false);
  assert.equal(a.el('enrollmentAccept').disabled,true);
  assert.match(JSON.stringify(a.el('enrollmentTerms').children),/110\.00/);
  assert.match(JSON.stringify(a.el('enrollmentTerms').children),/تقطيع/);
  assert.match(JSON.stringify(a.el('enrollmentTerms').children),/<منتج>/);
  a.el('enrollmentForm').fire('input');assert.equal(a.el('enrollmentPreview').hidden,true);
  await a.el('enrollmentAccept').click();assert.equal(a.writes.length,0);
});
test('lost response freezes exact agreement; conflict after uncertainty does not permit new enrollment; retry clears PII',async()=>{
  const a=setup({accepts:['lost',409]});await a.fill();
  a.el('enrollmentConfirmed').checked=true;a.el('enrollmentConfirmed').fire('change');
  await a.el('enrollmentAccept').click();
  assert.equal(a.el('enrollmentFields').disabled,true);assert.equal(a.el('enrollmentRefresh').disabled,true);
  await a.el('enrollmentRefresh').click();
  await a.el('enrollmentForm').fire('submit');
  assert.equal(a.calls.filter(x=>x.url.endsWith('/quote')).length,1);
  await a.el('enrollmentAccept').click();
  assert.equal(a.el('enrollmentFields').disabled,true);
  await a.el('enrollmentAccept').click();
  assert.equal(a.writes.length,3);assert.equal(new Set(a.writes.map(x=>x.body)).size,1);
  const request=JSON.parse(a.writes[0].body);
  assert.equal(request.accepted,true);assert.equal(request.quote_token,token);
  assert.deepEqual(request.selected,[['abc','v1','']]);assert.equal(request.revision,rev);
  assert.equal(a.el('enrollmentName').value,'');assert.equal(a.el('enrollmentPhone').value,'');
  assert.equal(a.el('enrollmentPreview').hidden,true);assert.equal(a.el('subscriptionContractFilter').value,'pending');
});
test('first explicit stale response requires new quote; concurrent saves suppressed',async()=>{
  const a=setup({accepts:[409]});await a.fill();
  a.el('enrollmentConfirmed').checked=true;a.el('enrollmentConfirmed').fire('change');
  await Promise.all([a.el('enrollmentAccept').click(),a.el('enrollmentAccept').click()]);
  assert.equal(a.writes.length,1);assert.equal(a.el('enrollmentPreview').hidden,true);
  assert.equal(a.el('enrollmentFields').disabled,false);
});
test('form initially hidden and script loaded once after contracts',()=>{
  assert.match(html,/id="subscriptionEnrollmentSettings" hidden/);
  assert.equal((html.match(/subscription-enrollment-admin\.js\?/g)||[]).length,1);
  assert.ok(html.indexOf('subscription-contracts-admin.js')<html.indexOf('subscription-enrollment-admin.js'));
  assert.ok(!/localStorage|sessionStorage|innerHTML/.test(script));
});
