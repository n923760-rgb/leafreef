'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('app/static/subscription-offers-admin.js','utf8');
function harness(){
  const elements=new Map();
  const get=id=>{if(!elements.has(id))elements.set(id,{addEventListener(){},textContent:''});return elements.get(id);};
  const context={document:{getElementById:get},window:{addEventListener(){}}};
  const instrumented=source.replace(/\}\)\(\);\s*$/, 'globalThis.testHooks={deliveryLimit,legacyDeliveryAllowed,validPlanStructure,setDoc:value=>{doc=value;}};})();');
  vm.runInNewContext(instrumented,context);
  return {...context.testHooks,status:get('subscriptionOffersStatus')};
}
const legacy={id:'old',cadence:'monthly',deliveries:31,name:'باقة قديمة',description:'وصف',price_halalas:5000,enabled:true,delivery_included:true,city_ids:[],contents:[],selection:null,delivery_menus:[]};
function rowFor(plan){
  const data=new Map();
  for(const [key,value] of Object.entries(plan)){
    const field={value:key==='price_halalas'?String(value/100):String(value),checked:value===true,closest(){return null;},focus(){this.focused=true;}};
    data.set('[data-field='+key+']',field);
    data.set('[data-field="'+key+'"]',field);
  }
  for(const key of ['restrict-cities','rotate','flexible'])data.set('[data-'+key+']',{checked:false});
  data.set('[data-contents]',{children:[]});
  return {dataset:{planId:plan.id},querySelector:s=>data.get(s)};
}
test('monthly and weekly limits are distinct',()=>{
  const h=harness();
  assert.equal(h.deliveryLimit('weekly'),7);
  assert.equal(h.deliveryLimit('monthly'),28);
});
test('legacy exemption only allows existing data unchanged or disabled',()=>{
  const h=harness();
  assert.equal(h.legacyDeliveryAllowed(legacy,legacy),true);
  assert.equal(h.legacyDeliveryAllowed({...legacy,enabled:false},legacy),true);
  assert.equal(h.legacyDeliveryAllowed({...legacy,price_halalas:6000},legacy),false);
  assert.equal(h.legacyDeliveryAllowed(legacy,{...legacy,enabled:false}),false);
  assert.equal(h.legacyDeliveryAllowed({...legacy,id:'copy'},legacy),false);
  assert.equal(h.legacyDeliveryAllowed(legacy,undefined),false);
});
test('save validation rejects new out-of-range plans, focuses count and permits boundary',()=>{
  const h=harness();h.setDoc({offers:{plans:[]}});
  for(const [cadence,deliveries] of [['weekly',8],['monthly',29]]){
    const row=rowFor({...legacy,id:'new',cadence,deliveries});
    assert.equal(h.validPlanStructure(row),false);
    assert.equal(row.querySelector('[data-field=deliveries]').focused,true);
    assert.match(h.status.textContent,cadence==='weekly'?/سبعة/:/28/);
  }
  assert.equal(h.validPlanStructure(rowFor({...legacy,deliveries:28})),true);
});
test('legacy save and disable remain valid, while duplicate and changes require correction',()=>{
  const h=harness();h.setDoc({offers:{plans:[legacy]}});
  assert.equal(h.validPlanStructure(rowFor(legacy)),true);
  assert.equal(h.validPlanStructure(rowFor({...legacy,enabled:false})),true);
  assert.equal(h.validPlanStructure(rowFor(legacy),false),false);
  assert.equal(h.validPlanStructure(rowFor({...legacy,price_halalas:6000})),false);
});
