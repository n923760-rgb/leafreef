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
  assert.ok(html.includes('src="/static/'+file+'?v='+(file==='shop-catalog.js'?'product-cards-2':'stock-recovery-1')+'" defer'));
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

test('banner collection preserves authored content, ordering and category actions; failed images collapse safely',()=>{
 function node(tag){
  return {tag,children:[],hidden:false,style:{},events:{},
   get childElementCount(){return this.children.length},
   append(...nodes){for(const child of nodes){child.parentElement=this;this.children.push(child)}},
   replaceChildren(){for(const child of this.children)child.parentElement=null;this.children=[]},
   setAttribute(name,value){this[name]=value},
   addEventListener(name,fn){this.events[name]=fn}
  };
 }
 const ctx=vm.createContext({document:{createElement:node},URLSearchParams});
 vm.runInContext(read('banner-shop.js'),ctx);
 const box=node('section');
 const banner={enabled:true,image:'/media/'+'a'.repeat(32)+'.webp',title:'<عرض>',text:'نص <آمن>',alt:'وصف الصورة',fit:'contain',position:'top',action_label:' تصفح ',action_category_id:'cut'};
 const render=items=>{ctx.items=items;ctx.box=box;vm.runInContext("renderBanners(items,box,new Set(['cut']))",ctx)};
 render([{...banner,enabled:false},banner,{...banner,title:'ثاني',action_category_id:'missing'},{...banner,image:'/wrong'}]);
 assert.equal(box.children.length,2);
 const [first,second]=box.children;
 assert.equal(first.children[0].alt,'وصف الصورة');
 assert.equal(first.children[0].fetchpriority,'low');
 assert.equal(first.children[0].style.objectFit,'contain');
 assert.equal(first.children[0].style.objectPosition,'top');
 assert.equal(first.children[1].children[0].textContent,'<عرض>');
 assert.equal(first.children[1].children[1].textContent,'نص <آمن>');
 assert.equal(first.children[1].children[2].children[0].href,'/?category=cut#catalogStart');
 assert.equal(second.children[1].children[2].children[0].href,'#catalogStart');
 first.children[0].events.error();
 assert.equal(first.hidden,true);assert.equal(box.hidden,false);
 second.children[0].events.error();
 assert.equal(box.hidden,true);
 render([{...banner,action_label:''}]);
 assert.equal(box.hidden,false);
 assert.equal(box.children[0].children[1].children.length,2);
 second.children[0].events.error();
 assert.equal(box.hidden,false);
 render([]);
 assert.equal(box.hidden,true);
});

test('repeat allocation shares current stock across preparation choices',()=>{
 const ctx=vm.createContext({Intl});
 for(const name of ['shared-ui.js','shop-catalog.js','shop-cart-model.js'])vm.runInContext(read(name),ctx);
 ctx.app={catalog:{products:[{id:'p',name:'خضار',enabled:true,weight:150,unit:'جم',price_halalas:550,legacy_default:true,
  options:{stock:5,variants:[],modifiers:[{id:'cut',name:'مكعبات',enabled:true,extra_halalas:100},{id:'dice',name:'شرائح',enabled:true,extra_halalas:150}]}}]},cart:{}};
 const items=[
  {id:'p',variant_id:'default',name:'خضار',quantity:4,modifiers:[{id:'cut'}]},
  {id:'p',variant_id:'default',name:'خضار',quantity:4,modifiers:[{id:'dice'}]},
 ];
 ctx.items=items;
 const result=vm.runInContext('repeatOrderAllocation(items,resolveChoice)',ctx);
 assert.equal(JSON.stringify(result.lines.map(line=>line.qty)),'[4,1]');
 assert.match(result.issues.join(' '),/المتاح الآن 1 فقط/);
});
