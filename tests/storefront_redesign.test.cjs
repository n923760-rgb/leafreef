const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const read=name=>fs.readFileSync(path.join(__dirname,'..','app','static',name),'utf8');
const PAGES=['index.html','boxes.html','category.html','product.html','search.html','offers.html','page.html','status.html','not-found.html'];

test('customer pages load the slim storefront stylesheet, admin keeps its own',()=>{
  for(const page of PAGES){
    assert.match(read(page),/\/static\/storefront\.css\?v=final-2/,page);
    assert.doesNotMatch(read(page),/design-system\.css/,page);
  }
  assert.match(read('admin.html'),/\/static\/admin\.css\?v=split-4/);
  assert.match(read('admin-login.html'),/\/static\/admin\.css\?v=split-4/);
  assert.equal(fs.existsSync(path.join(__dirname,'..','app','static','design-system.css')),false);
  assert.ok(Buffer.byteLength(read('admin.css'))<300000,'admin css stays under 300KB');
  const css=read('storefront.css');
  assert.ok(Buffer.byteLength(css)<112000,'storefront css under 112KB (v2 prototype layer replaces v1; ~21KB gzipped, was 62.6KB on main)');
  assert.ok((css.match(/!important/g)||[]).length<=5,'no important-layer pile-up');
});

test('home puts search, categories and delivery facts before the first product, trust after',()=>{
  const html=read('index.html');
  const at=needle=>{const i=html.indexOf(needle);assert.ok(i>=0,needle);return i;};
  assert.ok(at('id="search"')<at('id="productsGrid"'));
  assert.ok(at('id="categories"')<at('id="productsGrid"'));
  assert.ok(at('id="catalogDelivery"')<at('id="productsGrid"'),'delivery fees and minimum are early (M13)');
  assert.ok(at('id="productsGrid"')<at('class="homeTrust"'),'trust strip no longer buries products (H10)');
  assert.ok(at('id="productsGrid"')<at('class="boxesCard"'));
  assert.doesNotMatch(html,/cMealChips|cRecipeBanner|cHeroNote/);
});

test('bottom navigation is home, categories, boxes, cart on every customer page',()=>{
  for(const page of PAGES){
    const html=read(page);
    const nav=html.slice(html.indexOf('modernBottomNav'));
    for(const label of ['الرئيسية','الأقسام','البوكسات','السلة'])assert.ok(nav.includes(label),page+' '+label);
  }
});

test('primary touch targets and reduced motion are in the stylesheet',()=>{
  const css=read('storefront.css');
  assert.match(css,/\.addBtn\{[^}]*min-height:48px/);
  assert.match(css,/\.categoryChip[^{]*\{[^}]*min-height:46px/);
  assert.match(css,/#continueCheckout,#submitOrder\{min-height:56px/);
  assert.match(css,/@media\(prefers-reduced-motion:reduce\)/);
  assert.match(css,/:focus-visible\{outline:3px/);
});

test('design prototypes are not in the public static tree',()=>{
  assert.equal(fs.existsSync(path.join(__dirname,'..','app','static','prototypes')),false);
});

test('checkout shows a gentle Arabic error next to the invalid field',()=>{
  const nodes=new Map();
  const node=id=>{if(!nodes.has(id))nodes.set(id,{value:'',textContent:'',hidden:true,attrs:{},
    checkValidity(){return this.value.trim().length>=2;},
    setAttribute(k,v){this.attrs[k]=v;},focus(){this.focused=true;}});return nodes.get(id);};
  const ctx=vm.createContext({$:node});
  vm.runInContext(read('shop-checkout.js'),ctx);
  assert.equal(vm.runInContext("validateCheckoutField('customer')",ctx),false);
  assert.match(node('customerError').textContent,/اكتب اسمك/);
  assert.equal(node('customerError').hidden,false);
  assert.equal(node('customer').attrs['aria-invalid'],'true');
  node('customer').value='محمد';
  assert.equal(vm.runInContext("validateCheckoutField('customer')",ctx),true);
  assert.equal(node('customerError').hidden,true);
  const html=read('index.html');
  assert.match(html,/id="customerError"/);
  assert.match(html,/id="phoneError"/);
});
