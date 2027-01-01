const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const script=fs.readFileSync(path.join(__dirname,'../app/static/shared-ui.js'),'utf8')+'\n'+fs.readFileSync(path.join(__dirname,'../app/static/shop-catalog.js'),'utf8')+'\n'+fs.readFileSync(path.join(__dirname,'../app/static/shop-cart-model.js'),'utf8')+'\n'+fs.readFileSync(path.join(__dirname,'../app/static/shop-coupons.js'),'utf8')+'\n'+fs.readFileSync(path.join(__dirname,'../app/static/shop-checkout.js'),'utf8')+'\n'+fs.readFileSync(path.join(__dirname,'../app/static/shop.js'),'utf8');
async function fixture(){
 const nodes=new Map();const node=id=>{if(!nodes.has(id))nodes.set(id,{value:'',textContent:'',innerHTML:'',hidden:true,disabled:false,attrs:{},style:{setProperty(){}},classList:{add(){},remove(){},toggle(){},contains(){return false;}},addEventListener(){},setAttribute(name,value){this.attrs[name]=value;},getAttribute(name){return this.attrs[name]??null;},removeAttribute(name){delete this.attrs[name];},toggleAttribute(name,on){if(on)this.attrs[name]='';else delete this.attrs[name];},focus(){},reportValidity(){return true;}});return nodes.get(id);};
 const catalog={shop_active:true,categories:[{id:'basics',name:'أساسيات'}],products:[{id:'onion',name:'بصل',cat:'basics',price_halalas:550,enabled:true,unit:'جم',weight:150}],cities:[{id:'abha',city:'أبها',fee_halalas:1000},{id:'khamis',city:'خميس',fee_halalas:1500}],minimum_halalas:0};
 const requests=[];const timers=new Set();const context=vm.createContext({Intl,URL,console,clearTimeout(fn){timers.delete(fn)},setTimeout(fn,delay){if(delay===300)timers.add(fn);return fn;},localStorage:{getItem(){return null},setItem(){}},document:{getElementById:node,addEventListener(){},querySelector(){return null},body:{style:{},children:[]}},fetch:async(url,options)=>{if(url==='/api/catalog')return {ok:true,json:async()=>catalog};return new Promise(resolve=>requests.push({url,body:JSON.parse(options.body),resolve}));}});
 vm.runInContext(script,context);await new Promise(r=>setImmediate(r));const run=s=>vm.runInContext(s,context);
 run("updateQty('onion',1)");node('basketCity').value='abha';return {node,run,requests,flush:()=>{for(const fn of timers){timers.delete(fn);fn();}}};
}
test('server quote supplies percentage savings and final basket/checkout totals',async()=>{
 const {node,run,requests,flush}=await fixture();node('couponInput').value='leaf10';const pending=run('applyCoupon()');
 assert.equal(requests[0].url,'/api/checkout/quote');assert.equal(requests[0].body.coupon_code,'LEAF10');
 requests[0].resolve({ok:true,json:async()=>({total:1495,shipping:1000,discount_halalas:55,shipping_discount_halalas:0,coupon:{code:'LEAF10',kind:'percent',percent:10}})});await pending;
 assert.equal(node('basketDiscountRow').hidden,false);assert.equal(node('grandTotal').textContent,run('money(1495)'));
 assert.equal(node('basketGrandTotal').textContent,run('money(1495)'));
 run("updateQty('onion',1);updateQty('onion',1)");
 assert.equal(node('basketDiscountRow').hidden,true);
 assert.equal(node('basketGrandTotal').textContent,'جارٍ التحديث…');
 assert.equal(node('continueCheckout').disabled,true);
 assert.equal(requests.length,1);
 flush();
 assert.equal(requests.length,2);
 assert.equal(requests[1].body.items[0].quantity,3);
 requests[1].resolve({ok:true,json:async()=>({total:2485,shipping:1000,discount_halalas:165,shipping_discount_halalas:0,coupon:{code:'LEAF10',kind:'percent',percent:10}})});
 await new Promise(r=>setImmediate(r));
 assert.equal(node('basketGrandTotal').textContent,run('money(2485)'));
 assert.equal(node('continueCheckout').disabled,false);
});
test('free shipping is recalculated and rejected by the server after a city change',async()=>{
 const {node,run,requests,flush}=await fixture();node('couponInput').value='SHIPFREE';const pending=run('applyCoupon()');
 requests[0].resolve({ok:true,json:async()=>({total:550,shipping:0,discount_halalas:0,shipping_discount_halalas:1000,coupon:{code:'SHIPFREE',kind:'free_shipping',percent:0}})});await pending;
 assert.equal(node('grandTotal').textContent,run('money(550)'));assert.equal(node('basketDiscountLabel').textContent,'خصم التوصيل');
 node('basketCity').value='khamis';run('calcUI()');assert.equal(node('basketDiscountRow').hidden,true);assert.equal(node('grandTotal').textContent,'جارٍ التحديث…');
 flush();
 assert.equal(requests[1].body.zone_id,'khamis');
 requests[1].resolve({ok:false,json:async()=>({detail:'الكود غير صالح لهذه المدينة'})});
 await new Promise(r=>setImmediate(r));
 assert.equal(node('grandTotal').textContent,run('money(2050)'));
 assert.match(node('couponMessage').textContent,/غير صالح/);
});
test('a delayed old quote cannot overwrite a newer code',async()=>{
 const {node,run,requests}=await fixture();node('couponInput').value='OLD';const first=run('applyCoupon()');
 run("clearCoupon()");node('couponInput').value='NEW';const second=run('applyCoupon()');
 const result=code=>({ok:true,json:async()=>({total:1500,shipping:1000,discount_halalas:50,shipping_discount_halalas:0,coupon:{code,kind:'percent',percent:10}})});
 requests[1].resolve(result('NEW'));await second;requests[0].resolve(result('OLD'));await first;
 assert.equal(run('couponState.code'),'NEW');assert.equal(node('applyCoupon').disabled,false);
});
test('rejected code shows server reason and cannot discount the cart',async()=>{
 const {node,run,requests}=await fixture();node('couponInput').value='EXPIRED';const pending=run('applyCoupon()');
 requests[0].resolve({ok:false,json:async()=>({detail:'انتهت صلاحية كود الخصم'})});await pending;
 assert.equal(run('couponState.quote'),null);assert.equal(node('basketDiscountRow').hidden,true);assert.match(node('couponMessage').textContent,/انتهت/);
});

test('the code is retained below the order minimum and checked on recovery',async()=>{
 const {node,run,requests,flush}=await fixture();
 run('app.catalog.minimum_halalas=1000;calcUI()');
 node('couponInput').value='LEAF10';
 await run('applyCoupon()');
 assert.equal(requests.length,0);
 assert.match(node('couponMessage').textContent,/الحد الأدنى/);
 assert.equal(node('removeCoupon').hidden,false);
 run("updateQty('onion',1)");flush();
 assert.equal(requests[0].body.coupon_code,'LEAF10');
 run("clearCoupon();calcUI()");
 requests[0].resolve({ok:true,json:async()=>({total:1990,discount_halalas:110,shipping_discount_halalas:0,coupon:{code:'LEAF10',kind:'percent',percent:10}})});
 await new Promise(r=>setImmediate(r));
 assert.equal(node('basketDiscountRow').hidden,true);
 assert.equal(node('grandTotal').textContent,run('money(2100)'));
});

test('missing city explains the missing city when products are present',async()=>{
 const {node,run,requests}=await fixture();
 node('basketCity').value='';
 node('couponInput').value='LEAF10';
 await run('applyCoupon()');
 assert.equal(requests.length,0);
 assert.match(node('couponMessage').textContent,/مدينة التوصيل/);
 assert.doesNotMatch(node('couponMessage').textContent,/أضف المنتجات المتاحة/);
});
