const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const code=fs.readFileSync(require('node:path').join(__dirname,'../app/static/shop.js'),'utf8');
async function fixture(overrides={}){
  const nodes=new Map();
  function node(id){if(!nodes.has(id)){const classes=new Set();nodes.set(id,{value:'',textContent:'',innerHTML:'',hidden:true,disabled:false,open:false,attrs:{},style:{},classList:{add:c=>classes.add(c),remove:c=>classes.delete(c),contains:c=>classes.has(c),toggle(c,v){if(v)classes.add(c);else classes.delete(c);}},addEventListener(){},setAttribute(k,v){this.attrs[k]=v},removeAttribute(k){delete this.attrs[k]},toggleAttribute(k,v){if(v)this.attrs[k]='';else delete this.attrs[k]},focus(){},reportValidity(){return true},showModal(){this.open=true},close(){this.open=false}});}return nodes.get(id);}
  const catalog={shop_active:true,categories:[{id:'basics',name:'أساسيات',emoji:'🌱'}],products:[{id:'onion',name:'بصل',cat:'basics',price_halalas:550,enabled:true,unit:'جم',weight:150}],zones:[{id:'zone',fee_halalas:1000}],minimum_halalas:0};
  const context=vm.createContext({Intl,URL,console,clearTimeout(){},setTimeout(){},localStorage:{getItem:()=>null,setItem(){}},document:{getElementById:node,addEventListener(){},activeElement:null,body:{style:{},children:[]},querySelector:()=>null},fetch:async()=>({ok:true,json:async()=>catalog}),...overrides});
  vm.runInContext(code,context);await new Promise(r=>setImmediate(r));
  return {node,run:s=>vm.runInContext(s,context)};
}
test('quantity and shipping totals use integer halalas',async()=>{const {node,run}=await fixture();run("updateQty('onion',1);updateQty('onion',1)");assert.equal(run('subtotal()'),1100);node('zone').value='zone';run('calcUI()');assert.equal(run('deliveryFee()'),1000);assert.match(node('grandTotal').textContent,/٢١/);});
test('empty basket and minimum order gate continuation',async()=>{const {node,run}=await fixture();assert.equal(node('continueCheckout').disabled,true);run("app.catalog.minimum_halalas=1000;updateQty('onion',1)");assert.equal(node('continueCheckout').disabled,true);run("updateQty('onion',1)");assert.equal(node('continueCheckout').disabled,false);});
test('closed store cannot add or continue',async()=>{const {node,run}=await fixture();run("app.catalog.shop_active=false;updateQty('onion',1);calcUI()");assert.equal(run('count()'),0);assert.equal(node('continueCheckout').disabled,true);});
test('removing the last item returns to basket',async()=>{const {node,run}=await fixture();run("updateQty('onion',1);setCheckoutStep(true);updateQty('onion',-1)");assert.equal(node('checkoutDetails').classList.contains('hidden'),true);assert.equal(node('cartLines').classList.contains('hidden'),false);});
test('basket closes with hidden content and restores scroll',async()=>{const {node,run}=await fixture();run('showCart()');assert.equal(node('cartOverlay').hidden,false);run('closeCart()');assert.equal(node('cartOverlay').hidden,true);});
test('product copy escapes markup in dialog',async()=>{const {node,run}=await fixture();run("app.catalog.products[0].description='<img onerror=alert(1)>';showProduct('onion')");assert.match(node('customerProductContent').innerHTML,/&lt;img/);assert.doesNotMatch(node('customerProductContent').innerHTML,/<img onerror/);});
test('category labels retain accessible full names and selected state',async()=>{const {node,run}=await fixture();run("app.catalog.categories=[{id:'cut',name:'خضار مقطعة ومجهزة'},{id:'leaves',name:'الورقيات والأعشاب'}];app.category='cut';categoryUI()");const html=node('categories').innerHTML;assert.match(html,/aria-label="خضار مقطعة ومجهزة" aria-pressed="true"/);assert.match(html,/>خضار مقطعة ومجهزة<\/button>/);assert.match(html,/aria-label="الورقيات والأعشاب"/);assert.equal((html.match(/aria-pressed="true"/g)||[]).length,1);});
test('different weights and preparation choices remain separate cart lines',async()=>{const {run}=await fixture();run("app.catalog.products[0].options={stock:3,variants:[{id:'large',name:'كبيرة',weight:500,price_halalas:1200,stock:2,enabled:true}],modifiers:[{id:'sliced',name:'شرائح',extra_halalas:100,enabled:true,variant_ids:[]}]};updateQty('onion',1);updateQty('onion|large|sliced',1)");assert.equal(run('cartItems().length'),2);assert.equal(run('subtotal()'),1850);assert.equal(run("cartItems()[1].p.weight"),500);assert.equal(run("cartItems()[1].p.choice_label"),'كبيرة · شرائح');});
test('price changes block continuation until current prices are accepted',async()=>{const {node,run}=await fixture();run("updateQty('onion',1);app.catalog.products[0].price_halalas=650;cartUI()");assert.equal(run('cartBlocked()'),true);assert.equal(node('continueCheckout').disabled,true);assert.match(node('cartLines').innerHTML,/اعتماد الأسعار الحالية/);});
test('preparation choices cannot bypass shared package stock',async()=>{const {run}=await fixture();run("app.catalog.products[0].options={stock:1,variants:[],modifiers:[{id:'sliced',name:'شرائح',extra_halalas:100,enabled:true,variant_ids:[]}]};updateQty('onion',1);updateQty('onion|default|sliced',1)");assert.equal(run('count()'),1);});

test('Arabic search ignores hamza forms and vowel marks',async()=>{const {node,run}=await fixture();run("app.catalog.products[0].name='أَوْراق';app.query='اوراق';productUI()");assert.match(node('productsGrid').innerHTML,/class="product"/);assert.equal(run("normalizeSearch('إكليل')"),'اكليل');});
test('malformed saved quantities do not inflate demand or totals',async()=>{const {run}=await fixture();run("app.cart={onion:{qty:'999',unit_halalas:550}};");assert.equal(run('count()'),0);run("updateQty('onion',1)");assert.equal(run('subtotal()'),550);});
test('empty search offers an actionable recovery',async()=>{const {node,run}=await fixture();run("app.query='missing';productUI()");assert.match(node('productsGrid').innerHTML,/id="resetFilters"/);assert.equal(node('resultCount').textContent,'');});
test('product photograph is an accessible details control',async()=>{const {node,run}=await fixture();run('productUI()');assert.match(node('productsGrid').innerHTML,/<button type="button" class="pImage" data-product="onion" aria-label="تفاصيل بصل">/);});
test('each transfer destination appears separately with escaped names',async()=>{const {node,run}=await fixture();run("app.catalog.bank_active=true;app.catalog.transfer_accounts=[{id:'bank1',kind:'bank',name:'بنك',owner:'المنشأة'},{id:'wallet1',kind:'wallet',name:'<img onerror=x>',owner:'المستفيد'}];setupForm()");const html=node('paymentOptions').innerHTML;assert.match(html,/value="bank:bank1"/);assert.match(html,/value="bank:wallet1"/);assert.match(html,/&lt;img onerror=x&gt;/);assert.doesNotMatch(html,/<img onerror=x>/);});
test('announcement renders as plain text and empty text hides strip',async()=>{const {node,run}=await fixture();run("app.catalog.announcement='<img onerror=alert(1)> إعلان';");await run('init()');assert.equal(node('announcementText').textContent,'<img onerror=alert(1)> إعلان');assert.equal(node('storeAnnouncement').innerHTML,'');assert.equal(node('storeAnnouncement').hidden,false);run("app.catalog.announcement='';");await run('init()');assert.equal(node('storeAnnouncement').hidden,true);});

test('manual order reaches tracking without storing a duplicate contact message',async()=>{
 const location={origin:'https://store.example',href:''};let sessionWrites=0;let submitted;
 const {node,run}=await fixture({location,crypto:require('node:crypto').webcrypto,TextEncoder,capture:options=>{submitted=JSON.parse(options.body)},localStorage:{getItem:()=>null,setItem(){throw Error('blocked')},removeItem(){throw Error('blocked')}},sessionStorage:{setItem(){sessionWrites++;throw Error('blocked')}}});
 run("document.querySelector=()=>({value:'whatsapp'});updateQty('onion',1)");
 for(const [id,value] of Object.entries({zone:'zone',customer:'عميل تجريبي',phone:'0500000000',address:''}))node(id).value=value;
 run("fetch=async(url,options)=>{capture(options);return {ok:true,json:async()=>({id:'ORDER-1',token:'tracking-token',total:1550,whatsapp:'966500000000',payment_url:null})}};");
 await run('checkout()');
 assert.equal(new URL(location.href).pathname,'/status');
 assert.equal(new URL(location.href).searchParams.get('ref'),'ORDER-1');
 assert.equal(new URL(location.href).searchParams.get('token'),'tracking-token');
 assert.equal(submitted.address,'');assert.equal(submitted.notes,'');assert.equal(submitted.method,'whatsapp');assert.match(submitted.request_key,/^[a-f0-9]{32}$/);assert.equal(run('count()'),0);
 assert.equal(sessionWrites,0);assert.equal(node('submitOrder').disabled,false);
});
test('empty catalog has an availability message rather than a misleading search reset',async()=>{
  const {node,run}=await fixture();run('app.catalog.products=[];productUI()');
  assert.match(node('productsGrid').innerHTML,/لا توجد منتجات متاحة/);
  assert.doesNotMatch(node('productsGrid').innerHTML,/resetFilters/);
});
test('catalog renders all supplied products and distinguishes filtered results',async()=>{
  const {node,run}=await fixture();
  run("app.catalog.products=Array.from({length:120},(_,i)=>({...app.catalog.products[0],id:'p'+i}));productUI()");
  assert.equal((node('productsGrid').innerHTML.match(/<article /g)||[]).length,120);
  run("app.query='لا يطابق';productUI()");assert.match(node('productsGrid').innerHTML,/resetFilters/);
});

test('approved prices remain visible while checkout is closed and product count is hidden',async()=>{const {node,run}=await fixture();run('app.catalog.shop_active=false;productUI();showProduct("onion")');assert.ok(node('productsGrid').innerHTML.includes(run('money(550)')));assert.ok(node('customerProductContent').innerHTML.includes(run('money(550)')));assert.doesNotMatch(node('productsGrid').innerHTML,/data-delta/);assert.equal(node('resultCount').textContent,'');});
test('city selection controls delivery and submit total without district text',async()=>{const {node,run}=await fixture();run("app.catalog.cities=[{id:'abha',city:'أبها',fee_halalas:1000}];setupForm();updateQty('onion',1)");node('zone').value='abha';run('calcUI()');assert.equal(node('shipping').textContent,run('money(1000)'));assert.equal(node('grandTotal').textContent,run('money(1550)'));assert.ok(node('submitOrder').textContent.includes(run('money(1550)')));assert.doesNotMatch(node('zone').innerHTML,/undefined|الحي/);});

test('announcement is a single text node and brand copy describes prepared produce',()=>{const html=fs.readFileSync(require('node:path').join(__dirname,'../app/static/index.html'),'utf8');assert.equal((html.match(/id="announcementText"/g)||[]).length,1);assert.doesNotMatch(html,/announcementCopy/);assert.match(html,/جاهزة لوصفاتك/);assert.match(html,/خضار وفواكه مجهّزة/);});


test('checkout labels required contact and collapses optional delivery details',()=>{const html=fs.readFileSync(require('node:path').join(__dirname,'../app/static/index.html'),'utf8');assert.match(html,/<input required[^>]*id="customer"/);assert.match(html,/<input required[^>]*id="phone"/);assert.match(html,/<select required id="zone"/);assert.doesNotMatch(html,/<input required[^>]*id="address"/);assert.match(html,/<details[^>]*id="optionalDelivery"/);assert.doesNotMatch(html,/<details[^>]*id="optionalDelivery"[^>]* open/);});

test('enabled empty category shows an availability message instead of a failed search',async()=>{const {node,run}=await fixture();run("app.catalog.categories.push({id:'empty',name:'قسم فارغ'});app.category='empty';categoryUI();productUI()");assert.match(node('categories').innerHTML,/قسم فارغ/);assert.match(node('productsGrid').innerHTML,/لا توجد منتجات متاحة في هذا القسم/);assert.doesNotMatch(node('productsGrid').innerHTML,/لم نجد منتجات مطابقة/);});

test('removed category selection resets when the catalog refreshes',async()=>{const {node,run}=await fixture();run("app.category='removed';categoryUI();productUI()");assert.equal(run('app.category'),'all');assert.match(node('productsGrid').innerHTML,/بصل/);});

test('product preparation uses one radio group with escaped labels and clear extra prices',async()=>{const {node,run}=await fixture();run("app.catalog.products[0].options={stock:null,variants:[{id:'large',name:'عائلية',weight:1500,price_halalas:1200,stock:null,enabled:true}],modifiers:[{id:'cut',name:'<شرائح>',extra_halalas:100,enabled:true,variant_ids:[]}]};showProduct('onion')");const html=node('customerProductContent').innerHTML;assert.match(html,/type="radio" name="variantChoice"/);assert.match(html,/type="radio" name="modifierChoice"/);assert.match(html,/&lt;شرائح&gt;/);assert.doesNotMatch(html,/<select|<شرائح>/);assert.equal((html.match(/<legend>طريقة التقطيع/g)||[]).length,1);assert.ok(html.includes(run('money(100)')));assert.match(html,/كجم/);});
test('selected preparation respects package compatibility and updates final price',async()=>{const {node,run}=await fixture();run("app.catalog.products[0].options={stock:null,variants:[{id:'large',name:'عائلية',weight:1500,price_halalas:1200,stock:0,enabled:true}],modifiers:[{id:'cut',name:'شرائح',extra_halalas:100,enabled:true,variant_ids:['default']}]};app.selection={pid:'onion',vid:'default',mid:'cut'};showProduct('onion')");assert.ok(node('customerProductContent').innerHTML.includes(run('money(650)')));assert.match(node('customerProductContent').innerHTML,/value="large"[^>]*disabled/);run("app.selection.vid='large';showProduct('onion')");assert.equal(run('app.selection.mid'),'');assert.doesNotMatch(node('customerProductContent').innerHTML,/name="modifierChoice"/);});

test('preparation-only products ask for preparation rather than a different package',async()=>{const {node,run}=await fixture();run("app.catalog.products[0].options={variants:[],modifiers:[{id:'cut',name:'شرائح',enabled:true,extra_halalas:0}]};productUI()");assert.match(node('productsGrid').innerHTML,/اختر التجهيز/);assert.doesNotMatch(node('productsGrid').innerHTML,/اختر العبوة/);});
