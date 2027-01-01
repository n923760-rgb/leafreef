const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const read=name=>fs.readFileSync(path.join(__dirname,'../app/static',name),'utf8');
test('settings controller loads without DOM or network side effects',()=>{
 const ctx=vm.createContext({});
 vm.runInContext(read('admin-settings.js'),ctx);
 for(const name of ['drawConfig','previewStorefrontCopy','saveSettings','drawDeliverySchedule'])assert.equal(vm.runInContext('typeof '+name,ctx),'function');
});
test('settings controller loads once before admin startup and owns its functions',()=>{
 const html=read('admin.html'),src='/static/admin-settings.js';
 assert.equal(html.split(src).length-1,1);
 assert.ok(html.indexOf('/static/admin-helpers.js')<html.indexOf(src));
 assert.ok(html.indexOf(src)<html.indexOf('/static/admin.js'));
 assert.ok(html.includes('src="'+src+'?v=readiness-2" defer'));
 for(const name of ['drawConfig','previewStorefrontCopy','saveSettings']){
  const re=new RegExp('function '+name+'\\s*\\(');
  assert.match(read('admin-settings.js'),re);
  assert.doesNotMatch(read('admin.js'),re);
 }
});
test('settings save requires launch confirmation and suppresses overlapping submissions',async()=>{
 const nodes=new Map(),calls=[],messages=[];
 const $=id=>{if(!nodes.has(id))nodes.set(id,{value:'',checked:false,disabled:false,textContent:''});return nodes.get(id)};
 let release;
 const ctx=vm.createContext({$,document:{querySelectorAll:()=>[]},confirm:()=>false,toHalalas:()=>5000,editState:{settings:true},call:async(...args)=>{calls.push(args);await new Promise(resolve=>release=resolve)},message:(...args)=>messages.push(args),refreshAfterSave:async()=>{}});
 vm.runInContext(read('admin-settings.js'),ctx);
 $('cfg-shop_active').checked=true;
 await vm.runInContext('saveSettings()',ctx);
 assert.equal(calls.length,0);
 ctx.confirm=()=>true;
 $('cfg-storefront_hero_photo_mode').value='none';
 const saving=vm.runInContext('saveSettings()',ctx);
 await vm.runInContext('saveSettings()',ctx);
 assert.equal(calls.length,1);
 assert.equal(calls[0][0],'/api/admin/config');
 assert.equal(calls[0][1],'PUT');
 assert.equal(calls[0][2].minimum_halalas,5000);
 assert.equal(calls[0][2].storefront_hero_photo_mode,'none');
 assert.equal(calls[0][2].shop_active,true);
 for(const field of ['reservation_expiry_moyasar_minutes','reservation_expiry_bank_minutes','reservation_expiry_whatsapp_minutes','max_active_unpaid_orders_per_phone','max_orders_per_phone_per_day'])assert.equal(Object.hasOwn(calls[0][2],field),true);
 for(const field of ['title','steps','enabled']){
  assert.equal(Object.hasOwn(calls[0][2],'storefront_journey_'+field),false);
 }
 release();await saving;
 assert.equal(ctx.editState.settings,false);
 assert.equal($('saveSettings').disabled,false);
 assert.equal(messages.length,0);
});

test('payment readiness explains configuration without pretending provider qualification',()=>{
 const nodes=new Map();const $=id=>{if(!nodes.has(id))nodes.set(id,{checked:false,disabled:false,textContent:''});return nodes.get(id)};
 const ctx=vm.createContext({$});vm.runInContext(read('admin-settings.js'),ctx);
 const draw=reason=>vm.runInContext('drawPaymentReadiness('+JSON.stringify(reason)+')',ctx);
 draw('manual_backend');assert.equal($('cfg-moyasar_active').disabled,true);assert.match($('paymentReadinessNote').textContent,/الطلبات اليدوية/);
 $('cfg-moyasar_active').checked=true;draw('manual_backend');assert.equal($('cfg-moyasar_active').disabled,false);
 $('cfg-moyasar_active').checked=false;draw('test_configured');assert.equal($('cfg-moyasar_active').disabled,false);assert.match($('paymentReadinessNote').textContent,/لا تعني/);
 draw(undefined);assert.equal($('cfg-moyasar_active').disabled,true);
});

test('launch review displays saved counts and does not claim approval',()=>{
 const target={textContent:''};
 const ctx=vm.createContext({$:()=>target});vm.runInContext(read('admin-settings.js'),ctx);
 ctx.drawLaunchReview({saleable_products:2,hidden_enabled_products:1,unpriced_enabled_products:2,out_of_stock_enabled_products:0,enabled_delivery_zones:0,configured_methods:['bank'],delivery_policy_saved:true,returns_policy_saved:false,checkout_gate_open:false,shop_active_saved:false,subscription_review:{weekly_offers:1,monthly_offers:0,active_cities:1,inquiry_visible:true,admin_read:false,enrollment:false,activation:false,collection:false,renewal:false,delivery:false}});
 assert.match(target.textContent,/✓ منتجات متاحة للبيع \(2\)/);
 assert.match(target.textContent,/— مناطق توصيل مفعلة \(0\)/);
 assert.match(target.textContent,/— بوابة استقبال الطلبات/);
 assert.match(target.textContent,/✓ استفسار الاشتراكات ظاهر للعميل/);
 assert.match(target.textContent,/— بوابة تسجيل الاشتراك/);
 assert.match(target.textContent,/— لا توجد منتجات مفعلة في أقسام مخفية/);
 assert.match(target.textContent,/✓ لا توجد منتجات مفعلة نفد مخزونها/);
 assert.match(read('admin.html'),/لا تعني اعتماد التشغيل/);
 ctx.drawLaunchReview(null);assert.match(target.textContent,/تعذر/);
});
