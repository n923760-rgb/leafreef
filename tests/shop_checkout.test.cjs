const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const read=name=>fs.readFileSync(path.join(__dirname,'../app/static',name),'utf8');
test('checkout and coupon controllers load without DOM, network or storage effects',()=>{
 const ctx=vm.createContext({});
 for(const name of ['shop-coupons.js','shop-checkout.js'])vm.runInContext(read(name),ctx);
 for(const name of ['couponCart','applyCoupon','checkoutItems','checkoutAttemptKey','checkout'])assert.equal(vm.runInContext('typeof '+name,ctx),'function');
 assert.equal(vm.runInContext('checkoutPending',ctx),false);
});
test('quote and checkout use identical line serialization',()=>{
 const lines=[{p:{product_id:'p',variant_id:'large',modifier_ids:['cut'],price_halalas:750},qty:2}];
 const ctx=vm.createContext({cartItems:()=>lines,$:()=>({value:'city'})});
 for(const name of ['shop-coupons.js','shop-checkout.js'])vm.runInContext(read(name),ctx);
 assert.equal(vm.runInContext('JSON.stringify(couponCart().items)',ctx),vm.runInContext('JSON.stringify(checkoutItems())',ctx));
 assert.equal(vm.runInContext('JSON.stringify(checkoutItems())',ctx),'[{"id":"p","variant_id":"large","modifier_ids":["cut"],"quantity":2,"expected_unit_halalas":750}]');
});
test('checkout and quote scripts load once before storefront startup',()=>{
 const html=read('index.html');
 for(const [file,names] of [['shop-coupons.js',['applyCoupon','currentCoupon']],['shop-checkout.js',['checkoutItems','checkoutAttemptKey','checkout']]]){
  const src='/static/'+file;
  assert.equal(html.split(src).length-1,1);
  assert.ok(html.indexOf('/static/shop-cart-model.js')<html.indexOf(src));
  assert.ok(html.indexOf(src)<html.indexOf('/static/shop.js'));
  assert.match(html.slice(html.indexOf(src)+src.length),/^\?v=\d+" defer/);
  for(const name of names){
   const re=new RegExp('function '+name+'\\s*\\(');
   assert.match(read(file),re);assert.doesNotMatch(read('shop.js'),re);
  }
 }
});
