const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const read=name=>fs.readFileSync(path.join(__dirname,'../app/static',name),'utf8');
const code=['shared-ui.js','shop-catalog.js','shop-cart-model.js','shop-coupons.js','shop-checkout.js','shop.js']
  .map(read).join('\n');

const options={
  city:'أبها',zone_id:'zone',schedule_enabled:true,using_defaults:true,
  cutoff:{time:'20:00',day_offset:-1,label:'يُغلق استقبال الطلبات الساعة 20:00 بتوقيت الرياض في مساء اليوم السابق للتوصيل'},
  days:[
    {date:'2026-12-30',weekday:2,weekday_name:'الأربعاء',is_delivery_day:true,status:'cutoff_passed',
     windows:[{start:'09:00',end:'12:00',capacity:10,booked:0,remaining:0,status:'cutoff_passed',label:'الأربعاء 30 ديسمبر، 09:00–12:00'}]},
    {date:'2027-01-01',weekday:4,weekday_name:'الجمعة',is_delivery_day:false,status:'unavailable_day',
     windows:[{start:'09:00',end:'12:00',capacity:10,booked:0,remaining:0,status:'unavailable_day',label:'الجمعة 1 يناير، 09:00–12:00'}]},
    {date:'2027-01-03',weekday:6,weekday_name:'الأحد',is_delivery_day:true,status:'available',
     windows:[
       {start:'09:00',end:'12:00',capacity:10,booked:10,remaining:0,status:'full',label:'الأحد 3 يناير، 09:00–12:00'},
       {start:'16:00',end:'19:00',capacity:10,booked:8,remaining:2,status:'available',label:'الأحد 3 يناير، 16:00–19:00'}]},
  ]};

async function fixture(){
  const nodes=new Map();
  function node(id){if(!nodes.has(id)){const classes=new Set();nodes.set(id,{value:'',textContent:'',innerHTML:'',hidden:true,disabled:false,open:false,attrs:{},style:{setProperty(){}},classList:{add:c=>classes.add(c),remove:c=>classes.delete(c),contains:c=>classes.has(c),toggle(c,v){if(v)classes.add(c);else classes.delete(c);}},addEventListener(){},setAttribute(k,v){this.attrs[k]=v;},getAttribute(k){return this.attrs[k]??null;},removeAttribute(k){delete this.attrs[k];},toggleAttribute(k,v){if(v)this.attrs[k]='';else delete this.attrs[k];},focus(){},reportValidity(){return true;}});}return nodes.get(id);}
  const catalog={shop_active:true,categories:[{id:'basics',name:'أساسيات'}],products:[{id:'onion',name:'بصل',cat:'basics',price_halalas:550,enabled:true,unit:'جم',weight:150}],cities:[{id:'zone',city:'أبها',fee_halalas:1000}],minimum_halalas:0};
  const requests=[];
  const context=vm.createContext({Intl,URL,console,clearTimeout(){},setTimeout(){},
    localStorage:{getItem:()=>null,setItem(){}},requests,
    document:{getElementById:node,addEventListener(){},activeElement:null,body:{style:{},children:[]},querySelector:()=>null},
    fetch:async url=>{requests.push(url);
      if(url==='/api/catalog')return{ok:true,json:async()=>catalog};
      if(String(url).startsWith('/api/delivery-options'))return{ok:true,json:async()=>options};
      throw Error('unexpected '+url);}});
  vm.runInContext(code,context);await new Promise(r=>setImmediate(r));
  return{node,run:s=>vm.runInContext(s,context),requests};
}

test('delivery chips show cutoff, no-delivery and full states and preselect first available',async()=>{
  const{node,run,requests}=await fixture();
  run("updateQty('onion',1)");node('basketCity').value='zone';
  await run('loadDeliveryOptions()');
  assert.ok(requests.some(url=>String(url).startsWith('/api/delivery-options?zone_id=zone')));
  const html=node('deliverySlotOptions').innerHTML;
  assert.match(html,/أُغلق الحجز/);
  assert.match(html,/لا توصيل/);
  assert.match(html,/ممتلئ/);
  assert.match(html,/تبقى 2/);
  // First available window is preselected and summarized before payment.
  assert.equal(run('deliverySelection.window_start'),'16:00');
  assert.equal(run('deliverySelection.date'),'2027-01-03');
  assert.match(node('deliverySlotMessage').textContent,/موعدك: الأحد 3 يناير/);
  run('calcUI()');
  assert.match(node('deliverySummary').textContent,/الأحد 3 يناير، 16:00–19:00/);
  assert.equal(node('deliverySlotSummary').textContent,'الأحد 3 يناير، 16:00–19:00');
  // Coupon quote carries the chosen slot so preview enforces it too.
  const cart=run('couponCart()');
  assert.equal(cart.delivery_date,'2027-01-03');
  assert.equal(cart.delivery_window_start,'16:00');
});

test('checkout without a chosen slot is blocked before any request',async()=>{
  const{node,run}=await fixture();
  run("document.querySelector=()=>({value:'whatsapp'});updateQty('onion',1)");
  for(const[id,value]of Object.entries({basketCity:'zone',customer:'عميل تجريبي',phone:'0500000000'}))node(id).value=value;
  run("fetch=async()=>{throw Error('must not submit')}");
  await run('checkout()');
  assert.match(node('checkoutError').textContent,/اختر موعد التوصيل/);
  assert.equal(run('count()'),1);
});

test('admin schedule editor renders per-city settings and defaults warning',()=>{
  const ctx=vm.createContext({});
  for(const name of['shared-ui.js','admin-helpers.js','admin-settings.js'])vm.runInContext(read(name),ctx);
  const nodes=new Map();
  ctx.$=id=>{if(!nodes.has(id))nodes.set(id,{innerHTML:'',textContent:''});return nodes.get(id);};
  ctx.data={delivery_schedule:{revision:'r1',weekday_names:['الاثنين','الثلاثاء','الأربعاء','الخميس','الجمعة','السبت','الأحد'],
    cities:[{city:'أبها',city_id:'z1',city_enabled:true,configured:false,
      settings:{enabled:true,weekdays:[6,2],windows:[{start:'09:00',end:'12:00',capacity:10},{start:'16:00',end:'19:00',capacity:10}],daily_capacity:20,cutoff_time:'20:00'}}]}};
  vm.runInContext('drawDeliverySchedule()',ctx);
  const html=nodes.get('deliveryScheduleRows').innerHTML;
  assert.match(html,/أبها/);
  assert.match(html,/الافتراضيات المحافظة/);
  assert.match(html,/الأحد/);
  assert.match(html,/السعة اليومية/);
  assert.match(html,/وقت القطع مساء اليوم السابق/);
  assert.match(html,/حفظ جدول أبها/);
  const prep=vm.runInContext("preparationSummary([{fulfilment_status:'new',delivery_city:'أبها',delivery_date:'2027-01-03',delivery_window_start:'09:00',delivery_window_end:'12:00',items_json:JSON.stringify([{id:'x',name:'بصل',weight:150,unit:'جم',quantity:2}])}])",ctx);
  assert.deepEqual(JSON.parse(JSON.stringify(prep.deliverySlots)),[{slot:'أبها 2027-01-03 09:00–12:00',count:1}]);
  assert.match(vm.runInContext('preparationCopyText('+JSON.stringify(prep)+')',ctx),/مواعيد التوصيل: أبها 2027-01-03/);
  const admin=read('admin.html');
  assert.match(admin,/id="deliveryScheduleSettings"/);
  assert.match(admin,/مواعيد التوصيل والسعة لكل مدينة/);
});

test('status page shows the saved delivery slot',async()=>{
  const code2=read('shared-ui.js')+'\n'+read('status.js');
  const nodes=new Map();
  const get=id=>{if(!nodes.has(id))nodes.set(id,{hidden:true,disabled:false,textContent:'',attrs:{},
    setAttribute(n,v){this.attrs[n]=v;},removeAttribute(n){delete this.attrs[n];},
    toggleAttribute(n,f){if(f)this.attrs[n]='';else delete this.attrs[n];}});return nodes.get(id);};
  const context=vm.createContext({document:{getElementById:get,addEventListener(){},visibilityState:'visible'},
    window:{addEventListener(){}},URL,URLSearchParams,Intl,
    location:{origin:'https://store.example',search:'?ref=ABC&token=<redacted>'},
    fetch:async()=>({ok:true,json:async()=>({id:'ABC',status:'awaiting_transfer',fulfilment:'new',
      method:'bank',total:1500,delivery:{city:'أبها',date:'2027-01-03',window_start:'09:00',
      window_end:'12:00',label:'الأحد 3 يناير، 09:00–12:00'}})})});
  vm.runInContext(code2,context);
  await new Promise(r=>setImmediate(r));
  assert.equal(get('deliverySlot').hidden,false);
  assert.match(get('deliverySlot').textContent,/موعد التوصيل: الأحد 3 يناير/);
  assert.match(get('deliverySlot').textContent,/أبها/);
});
