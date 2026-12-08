'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('app/static/subscription-collection-admin.js','utf8');
const tick=()=>new Promise(r=>setImmediate(r));
async function harness(responses=[]){
  const nodes=new Map(),writes=[];
  const get=id=>{if(!nodes.has(id))nodes.set(id,{value:'',checked:false,disabled:false,textContent:'',events:{},
    addEventListener(k,fn){this.events[k]=fn;},focus(){},click(){},fire(k,event={}){return this.events[k]?.(event);}});return nodes.get(id);};
  const window={addEventListener(){}};
  let ids=0;
  vm.runInNewContext(source,{document:{getElementById:get},window,call:async()=>({ready:true}),
    money:n=>(n/100).toFixed(2),crypto:{randomUUID:()=>String(++ids)},
    adminFetch:async(url,method,body)=>{writes.push({url,method,body:{...body}});const r=responses.shift();if(r instanceof Error)throw r;return r||{ok:true,json:async()=>({payment_id:'receipt'})};}});
  await tick();
  window.leafreefCollection.open('contract',{id:'cycle',index:0,remaining_halalas:10000});
  const amount=get('collectionAmount'),confirm=get('collectionConfirmed'),save=get('collectionSave'),form=get('collectionForm');
  return {get,amount,confirm,save,writes,set(value){amount.value=value;form.fire('input',{target:amount});},approve(){confirm.checked=true;confirm.fire('change');},submit(){return form.fire('submit',{preventDefault(){}});},open:window.leafreefCollection.open};
}
test('Arabic, Persian and ASCII decimals convert to the same exact integer halalas',async()=>{
  for(const value of ['٢٥٫٥٠','۲۵٫۵۰','25.50','٢٥.٥','25.5']){
    const h=await harness();h.set(value);assert.match(h.get('collectionAmountHint').textContent,/74\.50/);h.approve();assert.equal(h.save.disabled,false);await h.submit();
    assert.equal(h.writes.length,1);assert.equal(h.writes[0].body.amount_halalas,2550);assert.equal(h.writes[0].body.receipt_verified,true);
  }
});
test('invalid, ambiguous and excessive amounts never send a write',async()=>{
  for(const value of ['0','٠٫٠٠','١٬٠٠٠','25,50','1e1','-2','٢٥٫٥٠١','٢٥٫٥٠٫٠','100.01',' 25','25\n','１２']){
    const h=await harness();h.set(value);h.approve();assert.equal(h.save.disabled,true,value);await h.submit();assert.equal(h.writes.length,0,value);
  }
});
test('editing after confirmation requires a fresh receipt confirmation',async()=>{
  const h=await harness();h.set('٢٥');h.approve();h.set('٣٠');assert.equal(h.confirm.checked,false);assert.equal(h.save.disabled,true);await h.submit();assert.equal(h.writes.length,0);h.approve();await h.submit();assert.equal(h.writes[0].body.amount_halalas,3000);
});
test('uncertain network response retains exact request identity and amount even if input changes',async()=>{
  const h=await harness([new Error('network')]);h.set('٢٥٫٥٠');h.approve();await h.submit();assert.equal(h.get('collectionFields').disabled,true);h.set('40');h.open('other',{id:'other',index:1,remaining_halalas:5000});await h.submit();assert.equal(h.writes.length,2);assert.deepEqual(h.writes[0],h.writes[1]);
});
