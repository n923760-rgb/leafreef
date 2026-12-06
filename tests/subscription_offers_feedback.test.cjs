const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../app/static/subscription-offers-admin.js'),'utf8');
function setup(){
 const nodes=new Map(),calls=[];
 const node=id=>{if(!nodes.has(id))nodes.set(id,{value:'',checked:false,children:[],disabled:false,addEventListener(){},focus(){this.focused=true},replaceChildren(){this.children=[]},querySelectorAll(){return []}});return nodes.get(id)};
 const offers={enabled:false,banner_enabled:false,headline:'اشتراكات',description:'باقات أسبوعية',plans:[]};
 const ctx=vm.createContext({document:{getElementById:node},window:{addEventListener(){}},confirm:()=>true,call:async(url,method,body)=>{calls.push({url,method,body});if(method==='PUT')return {revision:'new',offers:body};if(url.endsWith('/choices')||url.endsWith('/cities'))return [];if(url==='/api/catalog')return {};return {revision:'old',offers}}});
 vm.runInContext(source,ctx);
 return {node,calls};
}
test('save reports missing enabled plan without issuing PUT',async()=>{
 const {node,calls}=setup();
 await node('subscriptionOffersRefresh').onclick();
 node('subscriptionOffersEnabled').checked=true;
 await node('subscriptionOffersSave').onclick();
 assert.match(node('subscriptionOffersStatus').textContent,/فعّل باقة واحدة/);
 assert.equal(calls.filter(c=>c.method==='PUT').length,0);
 assert.equal(node('subscriptionOffersEnabled').focused,true);
});
test('invalid control opens ancestor disclosure and reports feedback',async()=>{
 const {node,calls}=setup();
 await node('subscriptionOffersRefresh').onclick();
 const parent={tagName:'DETAILS',open:false,parentElement:null};
 const invalid={parentElement:parent,willValidate:true,validity:{valid:false},validationMessage:'required',closest(selector){return selector==='label'?{textContent:'اسم الباقة'}:null},focus(){this.focused=true},reportValidity(){this.reported=true}};
 node('subscriptionOffersFields').querySelectorAll=()=>[invalid];
 await node('subscriptionOffersSave').onclick();
 assert.equal(parent.open,true);
 assert.equal(invalid.focused,true);
 assert.equal(invalid.reported,true);
 assert.match(node('subscriptionOffersStatus').textContent,/اسم الباقة/);
 assert.equal(calls.filter(c=>c.method==='PUT').length,0);
});
test('valid settings save uses current revision and reloads returned document',async()=>{
 const {node,calls}=setup();
 await node('subscriptionOffersRefresh').onclick();
 await node('subscriptionOffersSave').onclick();
 const writes=calls.filter(c=>c.method==='PUT');
 assert.equal(writes.length,1);
 assert.match(writes[0].url,/revision=old$/);
 assert.match(node('subscriptionOffersStatus').textContent,/تم حفظ الباقات/);
 assert.equal(node('subscriptionOffersFields').disabled,false);
 await node('subscriptionOffersSave').onclick();
 assert.match(calls.filter(c=>c.method==='PUT')[1].url,/revision=new$/);
});
