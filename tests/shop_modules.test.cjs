const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const read=name=>fs.readFileSync(path.join(__dirname,'../app/static',name),'utf8');
test('storefront catalog and cart model load without DOM, storage or network access',()=>{
 const ctx=vm.createContext({Intl});
 for(const name of ['shared-ui.js','shop-catalog.js','shop-cart-model.js'])vm.runInContext(read(name),ctx);
 assert.equal(vm.runInContext("normalizeSearch('إِكليل')",ctx),'اكليل');
 assert.equal(vm.runInContext("choiceKey('p','large','cut')",ctx),'p|large|cut');
 assert.equal(vm.runInContext("choiceKey('p')",ctx),'p');
 assert.equal(vm.runInContext("catalogPriceInfo({price_halalas:550}).price",ctx),550);
 assert.match(vm.runInContext("renderProductCard({id:'p',name:'<img>',weight:150,unit:'جم',price_halalas:550},'')",ctx),/&lt;img&gt;/);
});
test('storefront modules load once in dependency order before startup',()=>{
 const html=read('index.html');
 const scripts=['shared-ui.js','shop-catalog.js','shop-cart-model.js','landing.js','shop.js'];
 let previous=-1;
 for(const name of scripts){
  const src='/static/'+name;
  assert.equal(html.split(src).length-1,1);
  const pos=html.indexOf(src);assert.ok(pos>previous);previous=pos;
 }
 for(const [file,names] of [['shop-catalog.js',['catalogPriceInfo','renderProductCard','normalizeSearch','catalogAvailablePrice','refineCatalogProducts']],['shop-cart-model.js',['decodeKey','resolveChoice','cartItems','cartBlocked']]]){
  assert.ok(html.includes('src="/static/'+file+'?v='+(file==='shop-catalog.js'?'catalog-refinements-1':'stock-recovery-1')+'" defer'));
  for(const name of names){
   const re=new RegExp('function '+name+'\\s*\\(');
   assert.match(read(file),re);assert.doesNotMatch(read('shop.js'),re);
  }
 }
});
test('cart model preserves shared package stock and price snapshots without UI dependencies',()=>{
 const ctx=vm.createContext({app:{catalog:{products:[{id:'p',name:'خضار',enabled:true,weight:150,unit:'جم',price_halalas:550,options:{stock:1,variants:[],modifiers:[{id:'cut',name:'مكعبات',enabled:true,extra_halalas:100}]}}]},cart:{p:{qty:1,unit_halalas:550},'p|default|cut':{qty:1,unit_halalas:650}}}});
 for(const name of ['shop-catalog.js','shop-cart-model.js'])vm.runInContext(read(name),ctx);
 const run=code=>vm.runInContext(code,ctx);
 assert.equal(run('count()'),2);
 assert.equal(run('subtotal()'),1200);
 assert.equal(run('cartItems().every(x=>!x.available)'),true);
 assert.equal(run('cartBlocked()'),true);
 run("delete app.cart['p|default|cut']");
 assert.equal(run('cartBlocked()'),false);
 run('app.catalog.products[0].price_halalas=600');
 assert.equal(run('cartItems()[0].price_changed'),true);
 assert.equal(run('cartBlocked()'),true);
});
test('legacy default is only shown, priced and resolved when approved',()=>{
 const ctx=vm.createContext({Intl});
 for(const name of ['shared-ui.js','shop-catalog.js','shop-cart-model.js'])vm.runInContext(read(name),ctx);
 ctx.app={catalog:{products:[
  {id:'ok',name:'معتمد',enabled:true,weight:150,unit:'جم',price_halalas:550,legacy_default:true,options:{package_mode:'legacy',stock:null,variants:[],modifiers:[]}},
  {id:'bad',name:'غير معتمد',enabled:true,weight:150,unit:'جم',price_halalas:1000,legacy_default:false,options:{package_mode:'legacy',stock:null,variants:[{id:'v1',name:'كبيرة',weight:500,price_halalas:2000,enabled:true,stock:null}],modifiers:[]}}
 ]},cart:{}};
 const run=code=>vm.runInContext(code,ctx);
 assert.equal(run("availablePackages({id:'ok',legacy_default:true,options:{package_mode:'legacy'}}).map(v=>v.id).join(',')"),'default');
 assert.equal(run("availablePackages({id:'bad',legacy_default:false,options:{package_mode:'legacy',variants:[{id:'v1',enabled:true,price_halalas:2000}]}}).map(v=>v.id).join(',')"),'v1');
 assert.equal(run("resolveChoice('bad|default')"),null);
 assert.equal(run("resolveChoice('bad|v1').price_halalas"),2000);
 assert.equal(run("catalogPriceInfo({price_halalas:1000,legacy_default:false,options:{package_mode:'legacy',variants:[{id:'v1',enabled:true,price_halalas:2000}]}}).price"),2000);
});
test('shop.js delegates the synthetic legacy default to the shared predicate',()=>{
 const src=read('shop.js');
 assert.match(src,/const legacyDefault=legacyDefaultAvailable\(p\);/);
 assert.match(src,/packages=availablePackages\(p\)/);
});

test('all package consumers use the same explicit package eligibility',()=>{
 const ctx=vm.createContext({Intl});
 for(const name of ['shop-catalog.js','shop-cart-model.js'])vm.runInContext(read(name),ctx);
 ctx.product={id:'p',enabled:true,weight:100,unit:'جم',price_halalas:999,options:{package_mode:'explicit',variants:[{id:'good',enabled:true,weight:250,price_halalas:700},{id:'disabled',enabled:false,weight:500,price_halalas:800},{id:'bad',enabled:true,weight:750,price_halalas:7.5}]}};
 ctx.app={catalog:{products:[ctx.product]},cart:{}};
 const run=code=>vm.runInContext(code,ctx);
 assert.equal(run("availablePackages(product).map(v=>v.id).join(',')"),'good');
 assert.equal(run('catalogPriceInfo(product).price'),700);
 assert.equal(run('catalogPackageLabel(product)'),'250 جم / عبوة');
 assert.equal(run("resolveChoice('p|bad')"),null);
 assert.equal(run("resolveChoice('p|good').price_halalas"),700);
});
