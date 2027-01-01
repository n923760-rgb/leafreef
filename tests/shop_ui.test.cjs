const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const code=fs.readFileSync(require('node:path').join(__dirname,'../app/static/shared-ui.js'),'utf8')+'\n'+fs.readFileSync(require('node:path').join(__dirname,'../app/static/shop-catalog.js'),'utf8')+'\n'+fs.readFileSync(require('node:path').join(__dirname,'../app/static/shop-cart-model.js'),'utf8')+'\n'+fs.readFileSync(require('node:path').join(__dirname,'../app/static/shop-coupons.js'),'utf8')+'\n'+fs.readFileSync(require('node:path').join(__dirname,'../app/static/shop-checkout.js'),'utf8')+'\n'+fs.readFileSync(require('node:path').join(__dirname,'../app/static/shop.js'),'utf8');
async function fixture(overrides={},catalogOverrides={}){
  const nodes=new Map();
  function node(id){if(!nodes.has(id)){const classes=new Set();nodes.set(id,{value:'',textContent:'',innerHTML:'',hidden:true,disabled:false,open:false,attrs:{},style:{setProperty(name,value){this[name]=value}},classList:{add:c=>classes.add(c),remove:c=>classes.delete(c),contains:c=>classes.has(c),toggle(c,v){if(v)classes.add(c);else classes.delete(c);}},addEventListener(){},setAttribute(k,v){this.attrs[k]=v},getAttribute(k){return this.attrs[k]??null},removeAttribute(k){delete this.attrs[k]},toggleAttribute(k,v){if(v)this.attrs[k]='';else delete this.attrs[k]},focus(){},reportValidity(){return true},showModal(){this.open=true},close(){this.open=false}});}return nodes.get(id);}
  const catalog={shop_active:true,categories:[{id:'basics',name:'أساسيات',emoji:'🌱'}],products:[{id:'onion',name:'بصل',cat:'basics',price_halalas:550,enabled:true,unit:'جم',weight:150}],zones:[{id:'zone',fee_halalas:1000}],minimum_halalas:0,...catalogOverrides};
  const context=vm.createContext({Intl,URL,console,clearTimeout(){},setTimeout(){},localStorage:{getItem:()=>null,setItem(){}},document:{getElementById:node,addEventListener(){},activeElement:null,body:{style:{},children:[]},querySelector:()=>null},fetch:async()=>({ok:true,json:async()=>catalog}),...overrides});
  vm.runInContext(code,context);await new Promise(r=>setImmediate(r));
  return {node,run:s=>vm.runInContext(s,context)};
}
test('catalog loading and failure states allow a single retry and revive search on recovery',async()=>{
  let requests=0,respond;
  const catalog={shop_active:false,categories:[],products:[],cities:[]};
  const {node,run}=await fixture({fetch:async()=>{
    requests++;
    if(requests===1)return {ok:false};
    return new Promise(resolve=>{respond=resolve});
  }});
  assert.equal(node('catalogLoadStatus').textContent,'تعذّر تحميل المنتجات.');
  assert.equal(node('retryCatalog').hidden,false);
  assert.equal(node('search').disabled,true);
  assert.equal(node('productsGrid').getAttribute('aria-busy'),'false');
  const pending=run('init(true)');
  await run('init(true)');
  assert.equal(requests,2);
  assert.equal(node('catalogLoadStatus').textContent,'جارٍ تحميل المنتجات…');
  assert.equal(node('productsGrid').getAttribute('aria-busy'),'true');
  assert.equal(node('retryCatalog').hidden,true);
  respond({ok:true,json:async()=>catalog});
  await pending;
  assert.equal(node('catalogLoad').hidden,true);
  assert.equal(node('search').disabled,false);
  assert.equal(node('productsGrid').getAttribute('aria-busy'),'false');
  assert.match(node('productsGrid').innerHTML,/لا توجد منتجات متاحة حاليًا/);
});
test('catalog delivery lists the same enabled city options and minimum as the basket',async()=>{
  const {node,run}=await fixture({}, {
    cities:[{id:'abha',city:'أبها',fee_halalas:1000},{id:'khamis',city:'خميس مشيط',fee_halalas:1500}],
    zones:[{id:'district',city:'حي تجريبي',fee_halalas:2000}],
    minimum_halalas:5000,
  });
  assert.equal(node('catalogDelivery').hidden,false);
  assert.match(node('catalogDeliverySummary').textContent,/رسوم التوصيل: من/);assert.ok(node('catalogDeliverySummary').textContent.includes('الحد الأدنى '+run('money(5000)')));
  for(const [city,fee] of [['أبها',1000],['خميس مشيط',1500]]){
    const price=run('money('+fee+')');
    assert.ok(node('catalogDeliveryCities').innerHTML.includes('<dt>'+city+'</dt><dd>'+price+'</dd>'));
    assert.ok(node('basketCity').innerHTML.includes(city+' ('+price+')'));
  }
  assert.doesNotMatch(node('catalogDeliveryCities').innerHTML,/حي تجريبي/);
  run('app.catalog.cities=[];renderCatalogDelivery()');
  assert.equal(node('catalogDelivery').hidden,true);
  assert.equal(node('catalogDeliveryCities').innerHTML,'');
});

test('catalog delivery supports legacy zones and stays hidden when the shop is closed',async()=>{
  const {node,run}=await fixture({}, {zones:[{id:'legacy',city:'<مدينة>',fee_halalas:0}]});
  assert.equal(node('catalogDelivery').hidden,false);
  assert.doesNotMatch(node('catalogDeliverySummary').textContent,/الحد الأدنى/);
  assert.ok(node('catalogDeliveryCities').innerHTML.includes('&lt;مدينة&gt;'));
  run('app.catalog.shop_active=false;renderCatalogDelivery()');
  assert.equal(node('catalogDelivery').hidden,true);
});

test('basket delivery note appears with a city and omits generic fee text',async()=>{
 const {node,run}=await fixture();
 run("app.catalog.shipping_note='نؤكد الموعد بعد مراجعة الطلب';calcUI()");
 assert.equal(node('basketDeliveryNote').hidden,true);
 node('basketCity').value='zone';
 run('calcUI()');
 assert.equal(node('basketDeliveryNote').textContent,'نؤكد الموعد بعد مراجعة الطلب');
 assert.equal(node('basketDeliveryNote').hidden,false);
 run("app.catalog.shipping_note='  رسوم التوصيل حسب المدينة  ';calcUI()");
 assert.equal(node('basketDeliveryNote').hidden,true);
 assert.equal(node('basketDeliveryNote').textContent,'');
});
test('quantity and shipping totals use integer halalas',async()=>{const {node,run}=await fixture();run("updateQty('onion',1);updateQty('onion',1)");assert.equal(run('subtotal()'),1100);node('basketCity').value='zone';run('calcUI()');assert.equal(run('deliveryFee()'),1000);assert.match(node('grandTotal').textContent,/٢١/);});
test('empty basket and minimum order gate continuation',async()=>{const {node,run}=await fixture();assert.equal(node('continueCheckout').disabled,true);run("app.catalog.minimum_halalas=1000;updateQty('onion',1)");assert.equal(node('continueCheckout').disabled,true);run("updateQty('onion',1)");assert.equal(node('continueCheckout').disabled,false);});
test('closed store cannot add or continue',async()=>{const {node,run}=await fixture();run("app.catalog.shop_active=false;updateQty('onion',1);calcUI()");assert.equal(run('count()'),0);assert.equal(node('continueCheckout').disabled,true);});
test('empty basket shows the shop action and restores delivery and pricing controls when filled',async()=>{
 const {node,run}=await fixture();
 assert.equal(node('basketActions').hidden,true);
 assert.equal(node('continueShopping').textContent,'تسوّق المنتجات');
 run("updateQty('onion',1)");
 assert.equal(node('basketActions').hidden,false);
 assert.equal(node('continueShopping').textContent,'مواصلة التسوق');
 assert.match(node('cartLines').innerHTML,/aria-label="إزالة بصل من السلة"/);
 run('setCheckoutStep(true)');
 assert.equal(node('continueShopping').hidden,true);
 run("updateQty('onion',-1)");
 assert.equal(node('basketActions').hidden,true);
 assert.equal(node('continueShopping').hidden,false);
 assert.match(node('cartLines').innerHTML,/سلتك فارغة/);
});
test('removing the last item returns to basket',async()=>{const {node,run}=await fixture();run("updateQty('onion',1);setCheckoutStep(true);updateQty('onion',-1)");assert.equal(node('checkoutDetails').classList.contains('hidden'),true);assert.equal(node('cartLines').classList.contains('hidden'),false);});
test('basket closes with hidden content and restores scroll',async()=>{const {node,run}=await fixture();run('showCart()');assert.equal(node('cartOverlay').hidden,false);run('closeCart()');assert.equal(node('cartOverlay').hidden,true);});
test('product copy escapes markup in dialog',async()=>{const {node,run}=await fixture();run("app.catalog.products[0].description='<img onerror=alert(1)>';showProduct('onion')");assert.match(node('customerProductContent').innerHTML,/&lt;img/);assert.doesNotMatch(node('customerProductContent').innerHTML,/<img onerror/);});
test('category labels retain accessible full names and selected state',async()=>{const {node,run}=await fixture();run("app.catalog.categories=[{id:'cut',name:'خضار مقطعة ومجهزة'},{id:'leaves',name:'الورقيات والأعشاب'}];app.catalog.products=[{cat:'cut'},{cat:'leaves'}];app.category='cut';categoryUI()");const html=node('categories').innerHTML;assert.match(html,/aria-label="خضار مقطعة ومجهزة" aria-pressed="true"/);assert.equal((html.match(/class="categoryFallbackIcon"/g)||[]).length,2);assert.match(html,/aria-label="الورقيات والأعشاب"/);assert.equal((html.match(/aria-pressed="true"/g)||[]).length,1);});
test('different weights and preparation choices remain separate cart lines',async()=>{const {run}=await fixture();run("app.catalog.products[0].options={stock:3,variants:[{id:'large',name:'كبيرة',weight:500,price_halalas:1200,stock:2,enabled:true}],modifiers:[{id:'sliced',name:'شرائح',extra_halalas:100,enabled:true,variant_ids:[]}]};updateQty('onion',1);updateQty('onion|large|sliced',1)");assert.equal(run('cartItems().length'),2);assert.equal(run('subtotal()'),1850);assert.equal(run("cartItems()[1].p.weight"),500);assert.equal(run("cartItems()[1].p.choice_label"),'كبيرة · شرائح');});
test('price changes block continuation until current prices are accepted',async()=>{const {node,run}=await fixture();run("updateQty('onion',1);app.catalog.products[0].price_halalas=650;cartUI()");assert.equal(run('cartBlocked()'),true);assert.equal(node('continueCheckout').disabled,true);assert.match(node('cartLines').innerHTML,/اعتماد الأسعار الحالية/);});
test('preparation choices cannot bypass shared package stock',async()=>{const {run}=await fixture();run("app.catalog.products[0].options={stock:1,variants:[],modifiers:[{id:'sliced',name:'شرائح',extra_halalas:100,enabled:true,variant_ids:[]}]};updateQty('onion',1);updateQty('onion|default|sliced',1)");assert.equal(run('count()'),1);});

test('Arabic search ignores hamza forms and vowel marks',async()=>{const {node,run}=await fixture();run("app.catalog.products[0].name='أَوْراق';app.query='اوراق';productUI()");assert.match(node('productsGrid').innerHTML,/class="product"/);assert.equal(run("normalizeSearch('إكليل')"),'اكليل');});
test('malformed saved quantities do not inflate demand or totals',async()=>{const {run}=await fixture();run("app.cart={onion:{qty:'999',unit_halalas:550}};");assert.equal(run('count()'),0);run("updateQty('onion',1)");assert.equal(run('subtotal()'),550);});
test('empty search offers an actionable recovery',async()=>{const {node,run}=await fixture();run("app.query='missing';productUI()");assert.match(node('productsGrid').innerHTML,/id="resetFilters"/);assert.equal(node('resultCount').textContent,'نتائج البحث: 0');assert.equal(node('resultCount').hidden,false);run("app.query='بصل';productUI()");assert.equal(node('resultCount').textContent,'نتائج البحث: 1');run("app.query='';productUI()");assert.equal(node('resultCount').textContent,'');assert.equal(node('resultCount').hidden,true);});
test('product photograph is an accessible details control',async()=>{const {node,run}=await fixture();run('productUI()');assert.match(node('productsGrid').innerHTML,/<button type="button" class="pImage" data-product="onion" aria-label="تفاصيل بصل">/);});
test('each transfer destination appears separately with escaped names',async()=>{const {node,run}=await fixture();run("app.catalog.bank_active=true;app.catalog.transfer_accounts=[{id:'bank1',kind:'bank',name:'بنك',owner:'المنشأة'},{id:'wallet1',kind:'wallet',name:'<img onerror=x>',owner:'المستفيد'}];setupForm()");const html=node('paymentOptions').innerHTML;assert.match(html,/value="bank:bank1"/);assert.match(html,/value="bank:wallet1"/);assert.match(html,/&lt;img onerror=x&gt;/);assert.doesNotMatch(html,/<img onerror=x>/);});

test('owner storefront text and promotion are rendered as text only',async()=>{
 const {node,run}=await fixture();
 run("app.catalog.storefront={headline:'<script>عنوان</script>',subtitle:'خضار اليوم',footnote:'مبردة <img>',promo_title:'عرض <img onerror=x>',promo_text:'نص العرض',promo_enabled:true}");
 await run('init()');
 assert.equal(node('storeHeadline').textContent,'<script>عنوان</script>');
 assert.equal(node('storeSubtitle').textContent,'خضار اليوم');
 assert.equal(node('storeFootnote').textContent,'مبردة <img>');
 assert.equal(node('storePromoTitle').textContent,'عرض <img onerror=x>');
 assert.equal(node('storePromoText').textContent,'نص العرض');
 assert.equal(node('storePromoTitle').innerHTML,'');
 assert.equal(node('storePromo').hidden,false);
 run("app.catalog.storefront.promo_enabled=false");
 await run('init()');
 assert.equal(node('storePromo').hidden,true);
 run("app.catalog.storefront={headline:'',subtitle:'',footnote:'',promo_enabled:true,promo_title:'  '}");
 await run('init()');
 assert.equal(node('storePromo').hidden,true);
});
test('storefront layout keeps product search and category navigation unchanged',()=>{
 const html=fs.readFileSync(require('node:path').join(__dirname,'../app/static/index.html'),'utf8');
 for(const id of ['storeHeadline','storeSubtitle','storeFootnote','storePromo','storePromoTitle','storePromoText'])assert.equal((html.match(new RegExp('id="'+id+'"','g'))||[]).length,1);
 assert.ok(html.indexOf('id="search"')<html.indexOf('id="storePromo"'));
 assert.ok(html.indexOf('id="categories"')<html.indexOf('id="storePromo"'));
 assert.match(html,/id="categories"/);
});
test('announcement escapes owner text, highlights the coupon, and hides when empty',async()=>{
 const {node,run}=await fixture();
 run("renderAnnouncement('<img onerror=alert(1)> استخدم كود الخصم:LEAF10')");
 const markup=node('announcementText').innerHTML;
 assert.equal(markup,'&lt;img onerror=alert(1)&gt; استخدم كود الخصم:<bdi class="announcementCode" dir="ltr">LEAF10</bdi>');
 assert.equal(node('announcementCopy').innerHTML,markup);
 assert.equal(node('storeAnnouncement').hidden,false);
 run("renderAnnouncement('خضار جاهزة للطبخ')");
 assert.equal(node('announcementText').innerHTML,'خضار جاهزة للطبخ');
 run("renderAnnouncement('  ')");
 assert.equal(node('storeAnnouncement').hidden,true);
});

test('manual order reaches tracking without storing a duplicate contact message',async()=>{
 const location={origin:'https://store.example',href:''};let sessionWrites=0;let submitted;
 const {node,run}=await fixture({location,crypto:require('node:crypto').webcrypto,TextEncoder,capture:options=>{submitted=JSON.parse(options.body)},localStorage:{getItem:()=>null,setItem(){throw Error('blocked')},removeItem(){throw Error('blocked')}},sessionStorage:{setItem(){sessionWrites++;throw Error('blocked')}}});
 run("document.querySelector=()=>({value:'whatsapp'});updateQty('onion',1)");
 for(const [id,value] of Object.entries({basketCity:'zone',customer:'عميل تجريبي',phone:'0500000000',address:''}))node(id).value=value;
 run("deliverySelection={zone_id:'zone',date:'2027-01-03',window_start:'09:00',window_end:'12:00',label:'الأحد 3 يناير، 09:00–12:00'}");
 run("fetch=async(url,options)=>{capture(options);return {ok:true,json:async()=>({id:'ORDER-1',token:'tracking-token',total:1550,whatsapp:'966500000000',payment_url:null})}};");
 await run('checkout()');
 assert.equal(new URL(location.href).pathname,'/status');
 assert.equal(new URL(location.href).searchParams.get('ref'),'ORDER-1');
 assert.equal(new URL(location.href).searchParams.get('token'),'tracking-token');
 assert.equal(submitted.address,'');assert.equal(submitted.notes,'');assert.equal(submitted.method,'whatsapp');assert.equal(submitted.delivery_date,'2027-01-03');assert.equal(submitted.delivery_window_start,'09:00');assert.equal(submitted.delivery_window_end,'12:00');assert.match(submitted.request_key,/^[a-f0-9]{32}$/);assert.equal(run('count()'),0);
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
test('city selection controls delivery and submit total without district text',async()=>{const {node,run}=await fixture();run("app.catalog.cities=[{id:'abha',city:'أبها',fee_halalas:1000}];setupForm();updateQty('onion',1)");node('basketCity').value='abha';run('calcUI()');assert.equal(node('shipping').textContent,run('money(1000)'));assert.equal(node('grandTotal').textContent,run('money(1550)'));assert.ok(node('submitOrder').textContent.includes(run('money(1550)')));assert.doesNotMatch(node('basketCity').innerHTML,/undefined|الحي/);});

test('announcement exposes a single accessible copy and brand copy describes prepared produce',()=>{const html=fs.readFileSync(require('node:path').join(__dirname,'../app/static/index.html'),'utf8');assert.equal((html.match(/id="announcementText"/g)||[]).length,1);assert.match(html,/id="announcementCopy"[^>]+aria-hidden="true"/);assert.match(html,/خضار مقطّعة، جاهزة للطبخ\./);assert.match(html,/نجهّز خضارك حسب اختيارك/);});


test('checkout labels required contact and collapses optional delivery details',()=>{const html=fs.readFileSync(require('node:path').join(__dirname,'../app/static/index.html'),'utf8');assert.match(html,/<input required[^>]*id="customer"/);assert.match(html,/<input required[^>]*id="phone"/);assert.match(html,/<select id="basketCity" required/);assert.doesNotMatch(html,/id="zone"/);assert.doesNotMatch(html,/<input required[^>]*id="address"/);assert.match(html,/<details[^>]*id="optionalDelivery"/);assert.doesNotMatch(html,/<details[^>]*id="optionalDelivery"[^>]* open/);});

test('category icons render safely without affecting accessible category names',async()=>{const {node,run}=await fixture();run("app.catalog.categories=[{id:'cut',name:'مقطعة',emoji:'🥕'},{id:'other',name:'قسم',emoji:'<script>'}];app.catalog.products=[{cat:'cut'},{cat:'other'}];categoryUI()");const html=node('categories').innerHTML;assert.match(html,/class="categoryFallbackIcon"/);assert.equal(html.includes('🥕'),false);assert.equal(html.toLowerCase().includes('<script'),false);assert.equal(html.includes('&lt;script&gt;'),false);assert.match(html,/aria-label="مقطعة"/);});
test('empty category stays hidden until its first product is published',async()=>{
 const {node,run}=await fixture();
 run("app.catalog.categories.push({id:'empty',name:'قسم فارغ'});app.category='empty';categoryUI();productUI()");
 assert.doesNotMatch(node('categories').innerHTML,/قسم فارغ/);
 assert.equal(run('app.category'),'all');
 assert.match(node('productsGrid').innerHTML,/بصل/);
 run("app.catalog.products.push({cat:'empty'});categoryUI()");
 assert.match(node('categories').innerHTML,/قسم فارغ/);
});

test('removed category selection resets when the catalog refreshes',async()=>{const {node,run}=await fixture();run("app.category='removed';categoryUI();productUI()");assert.equal(run('app.category'),'all');assert.match(node('productsGrid').innerHTML,/بصل/);});

test('product preparation uses one radio group with escaped labels and clear extra prices',async()=>{const {node,run}=await fixture();run("app.catalog.products[0].options={stock:null,variants:[{id:'large',name:'عائلية',weight:1500,price_halalas:1200,stock:null,enabled:true}],modifiers:[{id:'cut',name:'<شرائح>',extra_halalas:100,enabled:true,variant_ids:[]}]};showProduct('onion')");const html=node('customerProductContent').innerHTML;assert.match(html,/type="radio" name="variantChoice"/);assert.match(html,/type="radio" name="modifierChoice"/);assert.match(html,/&lt;شرائح&gt;/);assert.doesNotMatch(html,/<select|<شرائح>/);assert.equal((html.match(/<legend>طريقة التقطيع/g)||[]).length,1);assert.ok(html.includes(run('money(100)')));assert.match(html,/كجم/);});
test('selected preparation respects package compatibility and updates final price',async()=>{const {node,run}=await fixture();run("app.catalog.products[0].options={stock:null,variants:[{id:'large',name:'عائلية',weight:1500,price_halalas:1200,stock:0,enabled:true}],modifiers:[{id:'cut',name:'شرائح',extra_halalas:100,enabled:true,variant_ids:['default']}]};app.selection={pid:'onion',vid:'default',mid:'cut'};showProduct('onion')");assert.ok(node('customerProductContent').innerHTML.includes(run('money(650)')));assert.match(node('customerProductContent').innerHTML,/value="large"[^>]*disabled/);run("app.selection.vid='large';showProduct('onion')");assert.equal(run('app.selection.mid'),'');assert.doesNotMatch(node('customerProductContent').innerHTML,/name="modifierChoice"/);});

test('preparation-only products ask for preparation rather than a different package',async()=>{const {node,run}=await fixture();run("app.catalog.products[0].options={variants:[],modifiers:[{id:'cut',name:'شرائح',enabled:true,extra_halalas:0}]};productUI()");assert.match(node('productsGrid').innerHTML,/اختر التجهيز/);assert.doesNotMatch(node('productsGrid').innerHTML,/اختر العبوة/);});

test('editing cart options preserves quantity, merges matching lines and uses current price',async()=>{const {run}=await fixture();run("app.catalog.products[0].options={stock:8,variants:[{id:'large',name:'كبيرة',weight:1000,price_halalas:1200,stock:8,enabled:true}],modifiers:[{id:'cut',name:'شرائح',extra_halalas:100,enabled:true,variant_ids:[]}]};updateQty('onion',1);updateQty('onion',1);updateQty('onion|large|cut',1);editCartChoice('onion');app.selection={pid:'onion',vid:'large',mid:'cut'};saveCartChoice()");assert.equal(run('count()'),3);assert.equal(run('cartItems().length'),1);assert.equal(run('subtotal()'),3900);});
test('cart edits that exceed shared inventory leave every original line intact',async()=>{const {run}=await fixture();run("app.catalog.products[0].options={stock:2,variants:[],modifiers:[{id:'cut',name:'شرائح',extra_halalas:100,enabled:true,variant_ids:[]}]};updateQty('onion',1);updateQty('onion',1);editCartChoice('onion');app.catalog.products[0].options.stock=1;app.selection.mid='cut';saveCartChoice()");assert.equal(run('storedQty("onion")'),2);assert.equal(run('storedQty("onion|default|cut")'),0);});

test('basket delivery total uses selected city and retains valid selection on catalog refresh',async()=>{const {node,run}=await fixture();run("app.catalog.cities=[{id:'abha',city:'أبها',fee_halalas:1000}];setupForm();updateQty('onion',1)");assert.equal(node('basketGrandTotal').textContent,'—');node('basketCity').value='abha';run('setupForm();calcUI()');assert.equal(node('basketCity').value,'abha');assert.equal(node('basketShipping').textContent,run('money(1000)'));assert.equal(node('basketGrandTotal').textContent,run('money(1550)'));run('app.catalog.cities=[];setupForm();calcUI()');assert.equal(node('basketCity').value,'');assert.equal(node('basketGrandTotal').textContent,'—');});
test('a single contact method is selected without a redundant choice heading',async()=>{const {node,run}=await fixture();run('app.catalog.whatsapp_active=true;setupForm()');assert.equal(node('paymentOptionsHeading').hidden,true);assert.match(node('paymentOptions').innerHTML,/checked hidden/);assert.doesNotMatch(node('paymentOptions').innerHTML,/class="paymentOpt"/);});

test('city is required before continuing and checkout has only a read-only summary',async()=>{const {node,run}=await fixture();run("updateQty('onion',1);continueToCheckout()");assert.equal(node('checkoutDetails').classList.contains('hidden'),true);node('basketCity').value='zone';run('continueToCheckout();calcUI()');assert.equal(node('checkoutDetails').classList.contains('hidden'),false);const html=fs.readFileSync(require('node:path').join(__dirname,'../app/static/index.html'),'utf8');assert.equal((html.match(/id="basketCity"/g)||[]).length,1);assert.match(html,/id="deliverySummary"/);assert.match(html,/id="changeCity"/);assert.doesNotMatch(html,/<select[^>]*id="zone"/);});
test('delivery picker explains missing selection and handles a configured zero fee',async()=>{
 const {node,run}=await fixture({}, {cities:[{id:'free',city:'مدينة اختبار',fee_halalas:0}]});
 run("updateQty('onion',1);continueToCheckout()");
 assert.equal(node('basketCity').getAttribute('aria-invalid'),'true');
 assert.equal(node('basketCityFeedback').textContent,'اختر مدينة التوصيل للمتابعة.');
 assert.equal(node('checkoutDetails').classList.contains('hidden'),true);
 node('basketCity').value='free';
 run('calcUI();continueToCheckout()');
 assert.equal(node('basketCity').getAttribute('aria-invalid'),null);
 assert.equal(node('basketCityFeedback').textContent,'رسوم التوصيل إلى مدينة اختبار: '+run('money(0)'));
 assert.equal(node('basketGrandTotal').textContent,run('money(550)'));
 assert.equal(node('checkoutDetails').classList.contains('hidden'),false);
});
test('no published delivery cities disables progression and clears stale city feedback',async()=>{
 const {node,run}=await fixture();
 run("updateQty('onion',1);continueToCheckout();app.catalog.cities=[];setupForm();calcUI();continueToCheckout()");
 assert.equal(node('basketCity').disabled,true);
 assert.equal(node('basketCity').getAttribute('aria-invalid'),null);
 assert.equal(node('continueCheckout').disabled,true);
 assert.equal(node('basketCityFeedback').textContent,'التوصيل غير متاح حاليًا.');
 assert.equal(node('checkoutDetails').classList.contains('hidden'),true);
});
test('changing the single city updates both basket total and checkout summary',async()=>{const {node,run}=await fixture();run("app.catalog.cities=[{id:'a',city:'أبها',fee_halalas:1000},{id:'b',city:'خميس مشيط',fee_halalas:1500}];setupForm();updateQty('onion',1)");node('basketCity').value='b';run('calcUI()');assert.equal(node('basketGrandTotal').textContent,run('money(2050)'));assert.ok(node('deliverySummary').textContent.includes('خميس مشيط'));assert.ok(node('deliverySummary').textContent.includes(run('money(1500)')));});


test('only owner preparations appear and first enabled compatible option determines price',async()=>{
 const {node,run}=await fixture();
 run("app.catalog.products[0].options={modifiers:[{id:'off',name:'مخفي',enabled:false,extra_halalas:0},{id:'large',name:'عائلية فقط',enabled:true,extra_halalas:0,variant_ids:['large']},{id:'cubes',name:'مربعات',enabled:true,extra_halalas:100},{id:'slices',name:'شرائح',enabled:true,extra_halalas:0}]};showProduct('onion')");
 const html=node('customerProductContent').innerHTML;
 assert.equal((html.match(/name="modifierChoice"/g)||[]).length,2);
 assert.doesNotMatch(html,/التجهيز الأساسي|اختياري|مخفي|عائلية فقط/);
 assert.match(html,/value="cubes" checked/);
 assert.equal(run('app.selection.mid'),'cubes');
 assert.ok(html.includes(run('money(650)')));
 run("updateQty(choiceKey(app.selection.pid,app.selection.vid,app.selection.mid),1)");
 assert.equal(run('cartItems()[0].p.modifier_ids[0]'),'cubes');
 assert.equal(run('subtotal()'),650);
});
test('changing package selects a compatible owner preparation and preserves a valid choice',async()=>{
 const {run}=await fixture();
 run("app.catalog.products[0].options={variants:[{id:'large',enabled:true,weight:500,price_halalas:1000}],modifiers:[{id:'a',name:'مربعات',enabled:true,extra_halalas:0,variant_ids:['default']},{id:'b',name:'شرائح',enabled:true,extra_halalas:200,variant_ids:['large']}]};showProduct('onion')");
 assert.equal(run('app.selection.mid'),'a');
 run("app.selection.vid='large';showProduct('onion')");
 assert.equal(run('app.selection.mid'),'b');
 run("showProduct('onion')");assert.equal(run('app.selection.mid'),'b');
});
test('products without compatible preparations show no preparation group',async()=>{
 const {node,run}=await fixture();run("showProduct('onion')");
 assert.doesNotMatch(node('customerProductContent').innerHTML,/name="modifierChoice"|التجهيز الأساسي/);
 assert.equal(run('app.selection.mid'),'');
});
test('explicit owner label is retained and existing basket choices are not silently rewritten',async()=>{
 const {node,run}=await fixture();
 run("app.catalog.products[0].options={modifiers:[{id:'owner',name:'التجهيز الأساسي',enabled:true,extra_halalas:0},{id:'cut',name:'شرائح',enabled:true,extra_halalas:50}]};updateQty('onion',1);app.selection={pid:'onion',vid:'default',mid:'cut'};showProduct('onion')");
 assert.equal(run('app.selection.mid'),'cut');
 assert.match(node('customerProductContent').innerHTML,/التجهيز الأساسي/);
 assert.equal(run('storedQty("onion")'),1);
 assert.equal(run('subtotal()'),550);
});


test('shared product link opens only an existing catalog product',async()=>{
  const location={origin:'https://leafreef.shop',href:'https://leafreef.shop/?product=onion'};
  const {node,run}=await fixture({location});
  assert.equal(node('customerProduct').open,true);
  assert.match(node('customerProductContent').innerHTML,/نسخ رابط المنتج/);
  assert.match(node('customerProductContent').innerHTML,/بصل/);
  run("app.catalog.products[0].id='<script>';showProduct('<script>')");
  assert.match(node('customerProductContent').innerHTML,/data-copy-product="&lt;script&gt;"/);
  assert.doesNotMatch(node('customerProductContent').innerHTML,/data-copy-product="<script>"/);
});
test('invalid shared product link is ignored without opening a dialog',async()=>{
  const {node}=await fixture({location:{origin:'https://leafreef.shop',href:'https://leafreef.shop/?product=missing'}});
  assert.equal(node('customerProduct').open,false);
});
test('copy product link encodes the identifier and does not expose customer data',async()=>{
  const copied=[];
  const location={origin:'https://leafreef.shop',href:'https://leafreef.shop/'};
  const {node,run}=await fixture({location,navigator:{clipboard:{writeText:async value=>copied.push(value)}}});
  await run("copyProductLink('onion')");
  assert.deepEqual(copied,['https://leafreef.shop/product/onion']);
  assert.match(node('toast').textContent,/تم نسخ رابط المنتج/);
  await run("copyProductLink('missing')");
  assert.equal(copied.length,1);
});
test('shared product and category links drop stale query and hash fragments',async()=>{
  const location={origin:'https://leafreef.shop',href:'https://leafreef.shop/category/basics?cart=1#top',search:'?cart=1',hash:'#top'};
  const {run}=await fixture({location});
  assert.equal(run("storefrontLink('product','onion')"),'https://leafreef.shop/product/onion');
  assert.equal(run("storefrontLink('category','basics')"),'https://leafreef.shop/category/basics');
});

test('catalog card displays lowest purchasable authored preparation price',async()=>{
  const {node,run}=await fixture();
  run("app.catalog.products[0].options={modifiers:[{id:'off',name:'مخفي',enabled:false,extra_halalas:0},{id:'dice',name:'مكعبات',enabled:true,extra_halalas:150},{id:'slice',name:'شرائح',enabled:true,extra_halalas:100}]};productUI()");
  const html=node('productsGrid').innerHTML;
  assert.match(html,/يبدأ من/);
  assert.ok(html.includes(run('money(650)')));
  assert.ok(!html.includes(run('money(550)')));
  assert.equal(run('catalogPriceInfo(app.catalog.products[0]).price'),650);
});
test('catalog excludes unavailable packages and incompatible preparations from starting price',async()=>{
  const {run}=await fixture();
  run("app.catalog.products[0].options={stock:0,variants:[{id:'large',weight:500,price_halalas:1100,stock:2,enabled:true},{id:'disabled',price_halalas:100,stock:3,enabled:false}],modifiers:[{id:'defaultOnly',enabled:true,extra_halalas:0,variant_ids:['default']},{id:'largeCut',enabled:true,extra_halalas:100,variant_ids:['large']}]};");
  assert.equal(run('catalogPriceInfo(app.catalog.products[0]).price'),1200);
  assert.equal(run('catalogPriceInfo(app.catalog.products[0]).variable'),false);
});
test('sold-out explicit packages use only their published prices on cards',async()=>{
  const {node,run}=await fixture();
  run("app.catalog.products[0].options={package_mode:'explicit',variants:[{id:'sold',enabled:true,stock:0,weight:300,price_halalas:900},{id:'hidden',enabled:false,stock:2,weight:600,price_halalas:100}]};productUI()");
  const html=node('productsGrid').innerHTML;
  assert.ok(html.includes('<bdi class="productPriceAmount">'+run('money(900)')+'</bdi>'));
  assert.ok(!html.includes(run('money(550)')));
  assert.ok(!html.includes(run('money(100)')));
  assert.doesNotMatch(html,/data-delta/);
  run("app.catalog.products[0].options.variants[0].enabled=false;productUI()");
  assert.match(node('productsGrid').innerHTML,/السعر غير محدد/);
  assert.doesNotMatch(node('productsGrid').innerHTML,/productPriceAmount|productAction/);
});
test('products without active options retain their original card price',async()=>{
  const {node,run}=await fixture();
  run('app.catalog.products[0].options={stock:null,modifiers:[{id:"off",enabled:false,extra_halalas:0}],variants:[]};productUI()');
  const html=node('productsGrid').innerHTML;
  assert.ok(html.includes(run('money(550)')));
  assert.doesNotMatch(html,/يبدأ من/);
});
test('product card prices are not affected by out-of-stock upsell or disabled variants',async()=>{
  const {run}=await fixture();
  run("app.catalog.products[0].options={stock:5,variants:[{id:'empty',price_halalas:100,stock:0,enabled:true},{id:'disabled',price_halalas:1,stock:3,enabled:false}],modifiers:[]};");
  assert.equal(run('catalogPriceInfo(app.catalog.products[0]).price'),550);
});


test('opening product chooses an in-stock enabled package when the base is sold out',async()=>{
 const {node,run}=await fixture();
 run("app.catalog.products[0].options={stock:0,variants:[{id:'closed',name:'مغلقة',enabled:false,stock:4,weight:500,price_halalas:900},{id:'large',name:'كبيرة',enabled:true,stock:2,weight:500,price_halalas:1200}],modifiers:[{id:'sliced',name:'شرائح',enabled:true,extra_halalas:100,variant_ids:['large']}]};showProduct('onion')");
 assert.equal(run('app.selection.vid'),'large');
 assert.equal(run('app.selection.mid'),'sliced');
 const html=node('customerProductContent').innerHTML;
 assert.match(html,/value="large" checked/);
 assert.ok(html.includes(run('money(1300)')));
 run("updateQty(choiceKey(app.selection.pid,app.selection.vid,app.selection.mid),1)");
 assert.equal(run('subtotal()'),1300);
 assert.equal(run('storedQty("onion|large|sliced")'),1);
});
test('all tracked packages sold out disables add button on catalog card',async()=>{
 const {node,run}=await fixture();
 run("app.catalog.products[0].options={stock:0,variants:[{id:'large',name:'كبيرة',enabled:true,weight:500,price_halalas:1200,stock:0}],modifiers:[]};productUI();showProduct('onion')");
 assert.match(node('productsGrid').innerHTML,/disabled>نفدت الكمية/);
 assert.doesNotMatch(node('productsGrid').innerHTML,/data-product="onion"[^>]*>اختر العبوة/);
 assert.equal(run('app.selection.vid'),'default');
 assert.doesNotMatch(node('customerProductContent').innerHTML,/data-delta="1"/);
});
test('cart editing preserves the original sold-out package for explicit customer action',async()=>{
 const {run}=await fixture();
 run("app.catalog.products[0].options={stock:2,variants:[{id:'large',name:'كبيرة',enabled:true,weight:500,price_halalas:1200,stock:2}],modifiers:[]};updateQty('onion',1)");
 run("app.catalog.products[0].options.stock=0;editCartChoice('onion')");
 assert.equal(run('app.selection.vid'),'default');
 assert.equal(run('storedQty("onion")'),1);
 assert.equal(run('storedQty("onion|large|")'),0);
});
test('an explicitly selected package remains selected if its stock changes during browsing',async()=>{
 const {node,run}=await fixture();
 run("app.catalog.products[0].options={stock:5,variants:[{id:'large',name:'كبيرة',enabled:true,weight:500,price_halalas:1200,stock:1}],modifiers:[]};app.selection={pid:'onion',vid:'large',mid:''};showProduct('onion')");
 assert.equal(run('app.selection.vid'),'large');
 run("app.catalog.products[0].options.variants[0].stock=0;showProduct('onion')");
 assert.equal(run('app.selection.vid'),'large');
 assert.match(node('customerProductContent').innerHTML,/value="large" checked disabled/);
 assert.doesNotMatch(node('customerProductContent').innerHTML,/data-delta="1"/);
});
test('untracked stock is not treated as sold out when options exist',async()=>{
 const {node,run}=await fixture();
 run("app.catalog.products[0].options={stock:null,variants:[{id:'large',name:'كبيرة',enabled:true,weight:500,price_halalas:1200,stock:0}],modifiers:[]};productUI();showProduct('onion')");
 assert.equal(run('app.selection.vid'),'default');
 assert.match(node('productsGrid').innerHTML,/اختر العبوة/);
});

test('checkout suppresses concurrent submission and reuses request key after lost response',async()=>{
 const location={origin:'https://store.example',href:''};
 const requests=[];
 const {node,run}=await fixture({location,crypto:require('node:crypto').webcrypto,TextEncoder,requests});
 run("document.querySelector=()=>({value:'whatsapp'});updateQty('onion',1)");
 for(const [id,value] of Object.entries({basketCity:'zone',customer:'عميل تجريبي',phone:'0500000000'}))node(id).value=value;
 run("deliverySelection={zone_id:'zone',date:'2027-01-03',window_start:'09:00',window_end:'12:00',label:'الأحد 3 يناير، 09:00–12:00'}");
 run("fetch=async(url,options)=>{requests.push(JSON.parse(options.body));throw Error('offline')}");
 const first=run('checkout()');
 await run('checkout()');
 await first;
 assert.equal(requests.length,1);
 assert.equal(run('count()'),1);
 assert.equal(node('submitOrder').disabled,false);
 run("fetch=async(url,options)=>{requests.push(JSON.parse(options.body));return {ok:true,json:async()=>({id:'ORDER-1',token:'tracking-token',payment_url:null})}}");
 await run('checkout()');
 assert.equal(requests.length,2);
 assert.match(requests[0].request_key,/^[a-f0-9]{32}$/);
 assert.equal(requests[1].request_key,requests[0].request_key);
 assert.equal(run('count()'),0);
 assert.equal(new URL(location.href).searchParams.get('ref'),'ORDER-1');
});

test('compact dialog: one weight label, quiet preparation, small share, clear total',async()=>{
 const {node,run}=await fixture();
 run("app.catalog.products[0].options={modifiers:[{id:'plain',name:'كما هو',enabled:true,extra_halalas:0}]};showProduct('onion')");
 const single=node('customerProductContent').innerHTML;
 assert.equal((single.match(/150 جم/g)||[]).length,1);
 assert.doesNotMatch(single,/بدون زيادة/);
 assert.match(single,/class="textButton shareProduct"/);
 assert.match(single,/data-copy-product="onion"/);
 run("app.selection.mid='plain';updateQty('onion|default|plain',2);showProduct('onion')");
 const total=node('customerProductContent').innerHTML;
 assert.match(total,/class="lineTotal"/);
 assert.ok(total.includes(run('money(1100)')));
});


test('catalog search matches reordered Arabic words, package sizes, and available preparation',async()=>{
 const {run,node}=await fixture();
 run(`const item=app.catalog.products[0]; item.name='بصل أحمر'; item.id='ITEM-50';
 item.options={package_mode:'explicit',variants:[
   {id:'regular',enabled:true,weight:150,price_halalas:550,name:'عبوة عائلية'},
   {id:'large',enabled:true,stock:0,weight:250,price_halalas:700,name:'عبوة كبيرة'}
 ],modifiers:[
   {enabled:true,name:'مكعبات',extra_halalas:0,variant_ids:['regular']},
   {enabled:true,name:'شرائح',extra_halalas:0,variant_ids:['large']},
   {enabled:false,name:'مفروم',variant_ids:[]}
 ]};
 app.query='١٥٠جم مكعبات أحمر';productUI();`);
 assert.match(node('productsGrid').innerHTML,/بصل أحمر/);
 for(const query of ['شرائح بصل','مفروم بصل','٥٠جم بصل']){
  run('app.query='+JSON.stringify(query)+';productUI()');
  assert.doesNotMatch(node('productsGrid').innerHTML,/class="product"/);
 }
 assert.equal(run("normalizeSearch('۱۵۰جم')"),'150 جم');
 run("app.query='ITEM-50';productUI()");
 assert.match(node('productsGrid').innerHTML,/بصل أحمر/);
 run("app.query='لا يطابق'");
 run("app.category='basics';productUI()");
 assert.match(node('productsGrid').innerHTML,/id="searchAllCategories"/);
});

test('catalog search ranks exact names ahead of description and category matches',async()=>{
 const {run,node}=await fixture();
 run(`const seed=app.catalog.products[0];
 app.catalog.products=[{...seed,id:'description',name:'خلطة',description:'بصل'},
   {...seed,id:'phrase',name:'بصل أحمر'},seed];
 app.query='بصل';productUI();`);
 const html=node('productsGrid').innerHTML;
 assert.ok(html.indexOf('data-product="onion"')<html.indexOf('data-product="phrase"'));
 assert.ok(html.indexOf('data-product="phrase"')<html.indexOf('data-product="description"'));
});


test('package cards show the minimum with available preparation and retain the final selection price',async()=>{
 const {node,run}=await fixture();
 run(`app.catalog.products[0].options={package_mode:'explicit',
 variants:[{id:'large',name:'عائلية',weight:500,price_halalas:1000,enabled:true},
           {id:'small',name:'صغيرة',weight:150,price_halalas:500,enabled:true}],
 modifiers:[{id:'cut',name:'شرائح',enabled:true,extra_halalas:200,variant_ids:['large']},
            {id:'dice',name:'مكعبات',enabled:true,extra_halalas:100,variant_ids:['large']},
            {id:'off',name:'مخفي',enabled:false,extra_halalas:0,variant_ids:['large']}]};
 showProduct('onion');`);
 const html=node('customerProductContent').innerHTML;
 const packageCards = html.match(/<label class="choiceCard[^>]*>[^]*?<\/label>/g).slice(0,2);
 assert.ok(packageCards[0].includes('<small>عائلية</small>'));
 assert.ok(packageCards[0].includes('<bdi class="choicePrice">يبدأ من '+run('money(1100)')+'</bdi>'));
 assert.ok(packageCards[1].includes('<small>صغيرة</small>'));
 assert.ok(packageCards[1].includes('<bdi class="choicePrice">'+run('money(500)')+'</bdi>'));
 assert.ok(html.includes('سعر العبوة بعد التجهيز'));
 assert.ok(html.includes('<strong class="price">'+run('money(1200)')+'</strong>'));
 run("app.selection.mid='dice';showProduct('onion')");
 assert.ok(node('customerProductContent').innerHTML.includes('<strong class="price">'+run('money(1100)')+'</strong>'));
 run("app.catalog.products[0].options.variants.pop();showProduct('onion')");
 assert.match(node('customerProductContent').innerHTML,/عائلية · 500 جم \/ عبوة/);
});


test('shared stock disables increase for all preparations and reopens after decreasing quantity',async()=>{
 const {run,node}=await fixture();
 run(`app.catalog.products[0].options={stock:2,modifiers:[
   {id:'cut',name:'شرائح',extra_halalas:0,enabled:true},
   {id:'dice',name:'مكعبات',extra_halalas:0,enabled:true}
 ]};
 updateQty('onion|default|cut',2);
 app.selection={pid:'onion',vid:'default',mid:'dice'};showProduct('onion');`);
 assert.match(node('customerProductContent').innerHTML,/disabled>وصلت للكمية المتاحة/);
 assert.match(node('cartLines').innerHTML,/data-delta="1" disabled/);
 assert.doesNotMatch(node('cartLines').innerHTML,/data-delta="-1" disabled/);
 run("updateQty('onion|default|dice',1)");
 assert.equal(run('count()'),2);
 run("updateQty('onion|default|cut',-1)");
 assert.doesNotMatch(node('customerProductContent').innerHTML,/وصلت للكمية المتاحة/);
 run("updateQty('onion|default|dice',1)");
 assert.equal(run('count()'),2);
});


test('cart compares previous and current line totals and only accepts available price updates',async()=>{
 const {node,run}=await fixture();
 run(`app.catalog.products.push({...app.catalog.products[0],id:'missing',name:'مخفي'});
 updateQty('onion',2);updateQty('missing',1);
 app.catalog.products=app.catalog.products.filter(product=>product.id!=='missing');
 app.catalog.products[0].price_halalas=650;cartUI();`);
 const html=node('cartLines').innerHTML;
 assert.ok(html.includes('<del>'+run('money(1100)')+'</del>'));
 assert.ok(html.includes('الحالي: '+run('money(1300)')));
 assert.match(html,/السعر غير متاح/);
 assert.match(html,/id="acceptCartPrices"/);
 run('acceptCartPrices()');
 assert.equal(run('app.cart.onion.unit_halalas'),650);
 assert.equal(run('app.cart.missing.unit_halalas'),550);
 assert.equal(run('cartBlocked()'),true);
 assert.doesNotMatch(node('cartLines').innerHTML,/id="acceptCartPrices"|السابق:/);
});


test('stock recovery reduces only the chosen preparation and preserves both saved prices',async()=>{
 const {node,run}=await fixture();
 node('cartLines').querySelectorAll=()=>[];
 run(`app.catalog.products[0].options={stock:4,modifiers:[
   {id:'cut',name:'شرائح',extra_halalas:0,enabled:true},
   {id:'dice',name:'مكعبات',extra_halalas:100,enabled:true}
 ]};
 updateQty('onion|default|cut',2);updateQty('onion|default|dice',2);
 app.catalog.products[0].options.stock=3;cartUI();`);
 assert.match(node('cartLines').innerHTML,/في السلة 4 عبوة من هذا الحجم، والمتاح 3/);
 assert.match(node('cartLines').innerHTML,/data-fit-stock="onion\|default\|dice">خفّض إلى 1/);
 run("fitCartStock('onion|default|dice')");
 assert.equal(run("storedQty('onion|default|cut')"),2);
 assert.equal(run("storedQty('onion|default|dice')"),1);
 assert.equal(run("app.cart['onion|default|dice'].unit_halalas"),650);
 assert.equal(run('cartBlocked()'),false);
 assert.doesNotMatch(node('cartLines').innerHTML,/data-fit-stock/);
});

 test('editing a basket choice previews the original quantity at the new unit price',async()=>{
 const {node,run}=await fixture();
 run("app.catalog.products[0].options={stock:5,variants:[{id:'large',name:'كبيرة',enabled:true,weight:500,price_halalas:1200,stock:5}],modifiers:[]};updateQty('onion',2);editCartChoice('onion');app.selection.vid='large';showProduct('onion')");
 assert.match(node('customerProductContent').innerHTML,/إجمالي العبوات المعدّلة \(2\)/);
 assert.ok(node('customerProductContent').innerHTML.includes(run('money(2400)')));
 assert.equal(run('storedQty("onion")'),2);
 assert.equal(run('storedQty("onion|large|")'),0);
 });

test('basket shows the configured product minimum independently of delivery fees',async()=>{
 const {node,run}=await fixture({}, {minimum_halalas:1000});
 assert.equal(node('basketMinimumTarget').hidden,false);
 assert.ok(node('basketMinimumTarget').textContent.includes(run('money(1000)')));
 run("updateQty('onion',1)");node('basketCity').value='zone';run('calcUI()');
 assert.ok(node('minimumNote').textContent.includes(run('money(450)')));
 assert.equal(node('continueCheckout').disabled,true);
 run("updateQty('onion',1)");assert.equal(node('continueCheckout').disabled,false);
 run('app.catalog.minimum_halalas=0;calcUI()');assert.equal(node('basketMinimumTarget').hidden,true);
});

test('a single authored package can be added directly from its card',async()=>{
  const {node,run}=await fixture();
  run(`const product=app.catalog.products[0];
    product.price_halalas=0;
    product.options={package_mode:'explicit',variants:[{id:'box',name:'صغيرة',enabled:true,weight:250,price_halalas:800,stock:1}]};
    productUI();`);
  assert.match(node('productsGrid').innerHTML,/data-id="onion\|box\|" data-delta="1"/);
  run("updateQty('onion|box|',1)");
  assert.equal(run("storedQty('onion|box|')"),1);
  assert.equal(run("subtotal()"),800);
  assert.match(node('productsGrid').innerHTML,/وصلت للكمية المتاحة/);
  run("app.catalog.shop_active=false;productUI()");
  assert.doesNotMatch(node('productsGrid').innerHTML,/data-delta=/);
});

test('product detail labels unit price and explains unavailable selected package',async()=>{
 const {node,run}=await fixture();
 run("showProduct('onion')");
 assert.match(node('customerProductContent').innerHTML,/سعر العبوة/);
 assert.doesNotMatch(node('customerProductContent').innerHTML,/class="productAvailability"/);
 run("app.catalog.products[0].options={stock:0};showProduct('onion')");
 assert.match(node('customerProductContent').innerHTML,/هذه العبوة غير متاحة حاليًا/);
 assert.doesNotMatch(node('customerProductContent').innerHTML,/data-delta="1"/);
});

test('catalog price sorting uses available authored package and preparation totals, stable ties and unavailable last',async()=>{
  const {run}=await fixture();
  const ids=run(`(()=>{
    const base={...app.catalog.products[0],price_halalas:500,options:{stock:null}};
    const products=[
      {...base,id:'expensive',price_halalas:900},
      {...base,id:'sold',price_halalas:100,options:{stock:0}},
      {...base,id:'cheap',price_halalas:300},
      {...base,id:'tie',price_halalas:300},
      {...base,id:'disabled',enabled:false,price_halalas:50},
      {...base,id:'authored',price_halalas:10,options:{package_mode:'explicit',variants:[
        {id:'small',enabled:true,price_halalas:100,stock:0},
        {id:'large',enabled:true,price_halalas:400,stock:null},
        {id:'hidden',enabled:false,price_halalas:10,stock:null}],
        modifiers:[{id:'cut',enabled:true,extra_halalas:200,variant_ids:['large']}]}}
    ];
    const get=(sort,only)=>refineCatalogProducts(products,sort,only).map(p=>p.id);
    return JSON.stringify({original:get('default',false),asc:get('price-asc',false),
      desc:get('price-desc',false),available:get('default',true),source:products.map(p=>p.id)});
  })()`);
  assert.deepEqual(JSON.parse(ids),{
    original:['expensive','sold','cheap','tie','disabled','authored'],
    asc:['cheap','tie','authored','expensive','sold','disabled'],
    desc:['expensive','authored','cheap','tie','sold','disabled'],
    available:['expensive','cheap','tie','authored'],
    source:['expensive','sold','cheap','tie','disabled','authored']
  });
});

test('catalog refinements compose with category and Arabic search, expose counts and recover empty results',async()=>{
  const {node,run}=await fixture();
  run(`app.catalog.categories.push({id:'other',name:'أخرى'});
    app.catalog.products.push({...app.catalog.products[0],id:'sold',name:'بصل أحمر',options:{stock:0}},
      {...app.catalog.products[0],id:'other',cat:'other',name:'بصل أبيض',price_halalas:50});
    app.category='basics';app.query='بصل';app.availableOnly=true;app.catalogOrder='price-asc';productUI()`);
  assert.equal(node('catalogRefinements').hidden,false);
  assert.equal(node('catalogAvailableOnly').checked,true);
  assert.equal(node('catalogSort').value,'price-asc');
  assert.equal(node('resetCatalogRefinements').hidden,false);
  assert.equal(node('resultCount').textContent,'نتائج البحث: 1');
  assert.match(node('productsGrid').innerHTML,/data-product="onion"/);
  assert.doesNotMatch(node('productsGrid').innerHTML,/data-product="(?:sold|other)"/);
  run("app.query='بصل أحمر';productUI()");
  assert.match(node('productsGrid').innerHTML,/ألغِ تصفية التوفر/);
  assert.equal(node('resultCount').textContent,'نتائج البحث: 0');
  run("app.availableOnly=false;app.catalogOrder='default';productUI()");
  assert.match(node('productsGrid').innerHTML,/data-product="sold"/);
  assert.equal(node('resetCatalogRefinements').hidden,true);
  assert.equal(run('app.category'),'basics');
  assert.equal(run('app.query'),'بصل أحمر');
  run('app.catalog.products=[];productUI()');
  assert.equal(node('catalogRefinements').hidden,true);
});

test('catalog refinement markup has explicit controls and keeps the preview closed',async()=>{
  const {node,run}=await fixture();
  run("app.catalog.shop_active=false;app.availableOnly=true;app.catalogOrder='price-desc';productUI()");
  assert.doesNotMatch(node('productsGrid').innerHTML,/data-delta/);
  assert.equal(run('count()'),0);
  const html=fs.readFileSync(require('node:path').join(__dirname,'../app/static/index.html'),'utf8');
  assert.match(html,/<div id="catalogRefinements"[^>]*hidden>/);
  assert.match(html,/<label for="catalogSort">ترتيب حسب<\/label>/);
  assert.match(html,/<p class="landingProof" id="storefrontProof" aria-label="مزايا المتجر" hidden><span id="storefrontProofFirst"><\/span><span id="storefrontProofSecond"><\/span><\/p>/);
  assert.match(html,/<label class="catalogAvailability"><input type="checkbox" id="catalogAvailableOnly">/);
  assert.match(html,/shop-catalog\.js\?v=asir-1/);
});
