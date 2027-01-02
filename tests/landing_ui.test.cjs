const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const script=fs.readFileSync(path.join(__dirname,'../app/static/shared-ui.js'),'utf8')+'\n'+fs.readFileSync(path.join(__dirname,'../app/static/shop-catalog.js'),'utf8')+fs.readFileSync(path.join(__dirname,'../app/static/landing.js'),'utf8');
function fixture(){
 const nodes=new Map();
 const element=tag=>({tagName:tag,textContent:'',innerHTML:'',hidden:false,children:[],
   removeAttribute(name){delete this[name];},
   setAttribute(name,value){this[name]=value;},
   addEventListener(event,listener){this[event]=listener;},
   add(option){this.append(option);},
   replaceChildren(...children){this.children=children;this.innerHTML='';},
   append(...children){this.children.push(...children);}
 });
 const node=id=>{if(!nodes.has(id))nodes.set(id,element('div'));return nodes.get(id);};
 const context=vm.createContext({Intl,Option:function(textContent,value){Object.assign(this,{textContent,value});},document:{getElementById:node,createElement:element}});
 vm.runInContext(script,context);
 return {node,render:data=>{context.catalog=data;vm.runInContext('renderLanding(catalog)',context);}};
}
test('floating contact follows the configured WhatsApp link and hides blank owner policies',()=>{
 const {node,render}=fixture();render({contact_url:'https://wa.me/966500000000',products:[],storefront:{}});
 assert.equal(node('landingMedia').hidden,false);
 assert.match(node('landingMedia').innerHTML,/src="\/static\/assets\/pepper-400\.webp"/);
 assert.equal(node('storeContact').hidden,false);
 assert.equal(node('storeContact').href,'https://wa.me/966500000000');
 render({products:[],storefront:{}});
 assert.equal(node('storeContact').hidden,true);
 assert.equal(node('storeContact').href,undefined);
 assert.match(node('landingAbout').textContent,/ليف ريف متجر للخضار المقطّعة/);assert.equal(node('storePolicies').hidden,true);assert.equal(node('featuredSection').hidden,true);
});
test('owner introduction and policy text remain literal, featured names escape HTML',()=>{
 const {node,render}=fixture();render({cities:[],products:[{id:'onion',name:'<script>x</script>',image:'/static/test.webp',price_halalas:550}],storefront:{about:'<b>نبذة</b>',featured_ids:['onion'],returns_policy:'<img onerror=x>'}});
 assert.equal(node('landingMedia').hidden,false);
 assert.match(node('landingMedia').innerHTML,/src="\/static\/test.webp"[^>]* alt="&lt;script&gt;/);
 assert.equal(node('landingAbout').textContent,'<b>نبذة</b>');assert.equal(node('returnsPolicyText').textContent,'<img onerror=x>');assert.equal(node('storePolicies').hidden,false);assert.equal(node('deliveryPolicy').hidden,true);assert.match(node('featuredProducts').innerHTML,/&lt;script&gt;/);assert.doesNotMatch(node('featuredProducts').innerHTML,/<script>/);
});


test('featured card uses the same option-aware price as the main catalog',()=>{
  const {node,render}=fixture();
  render({cities:[],products:[{id:'onion',name:'بصل',weight:150,unit:'جم',image:null,price_halalas:550,options:{stock:2,variants:[],modifiers:[{id:'dice',enabled:true,extra_halalas:100},{id:'slice',enabled:true,extra_halalas:150}]}}],storefront:{featured_ids:['onion']}});
  const html=node('featuredProducts').innerHTML;
  assert.match(html,/يبدأ من/);
  assert.match(html,/6[.,]50|٦[٫,.]٥٠/);
  assert.doesNotMatch(html,/5[.,]50|٥[٫,.]٥٠/);
});


test('footer restores defaults and removes an account link after clearing',()=>{
  const {node,render}=fixture();
  render({products:[],storefront:{about_title:'نبذة',order_title:'خطوات طلبك',
    order_steps:['<b>اختر العبوة</b>'],social:{tiktok:'https://www.tiktok.com/@leafreef-test'}}});
  assert.equal(node('storeAboutHeading').textContent,'نبذة');
  assert.equal(node('storeOrderHeading').textContent,'خطوات طلبك');
  assert.equal(node('defaultOrderSteps').hidden,true);
  assert.equal(node('customOrderSteps').innerHTML,'<li>&lt;b&gt;اختر العبوة&lt;/b&gt;</li>');
  assert.equal(node('storeSocial').hidden,false);
  assert.equal(node('storeSocial-tiktok').href,'https://www.tiktok.com/@leafreef-test');
  assert.equal(node('storeSocial-instagram').hidden,true);
  render({products:[],storefront:{}});
  assert.equal(node('storeOrderHeading').textContent,'كيف أطلب؟');
  assert.equal(node('defaultOrderSteps').hidden,false);
  assert.equal(node('customOrderSteps').hidden,true);
  assert.equal(node('storeSocial').hidden,true);
  assert.equal(node('storeSocial-tiktok').href,undefined);
});


test('landing leads with a colourful prepared photo and falls back safely',()=>{
  const {node,render}=fixture();
  const products=[
    {id:'first',name:'بصل',image:'/static/first.webp',price_halalas:550},
    {id:'plain',name:'ثوم',image:null,price_halalas:550},
    {id:'featured',name:'طماطم',image:'/static/featured.webp',price_halalas:550}
  ];
  render({products,storefront:{featured_ids:['missing','plain','featured']}});
  assert.match(node('landingMedia').innerHTML,/src="\/static\/featured\.webp"/);
  render({products,storefront:{featured_ids:['missing','plain']}});
  // v3: colourful tomato leads over the plainer first catalog photo.
  assert.match(node('landingMedia').innerHTML,/src="\/static\/featured\.webp"/);
  render({products:[products[1]],storefront:{featured_ids:['plain']}});
  assert.equal(node('landingMedia').hidden,false);
  assert.match(node('landingMedia').innerHTML,/src="\/static\/assets\/pepper-400\.webp"/);
});


test('owner hero variants are rendered once without inserting the catalog fallback photo',()=>{
 const {node,render}=fixture();
 const media=node('landingMedia'),writes=[];
 Object.defineProperty(media,'innerHTML',{get:()=>writes.at(-1),set:value=>writes.push(value)});
 const products=[{id:'a',name:'بصل',image:'/static/a.webp'}];
 const desktop='/media/'+'a'.repeat(32)+'.webp',mobile='/media/'+'b'.repeat(32)+'.webp';
 render({products,storefront:{hero_images:{desktop,mobile}}});
 assert.equal(writes.length,1);
 assert.ok(writes[0].includes('src="'+desktop+'"'));
 assert.ok(writes[0].includes('srcset="'+mobile+'"'));
 assert.ok(writes[0].includes('fetchpriority="high"'));
 assert.doesNotMatch(writes[0],/static\/a\.webp/);
 writes.length=0;
 render({products,storefront:{hero_images:{desktop:'/invalid'}}});
 assert.equal(writes.length,1);
 assert.match(writes[0],/static\/a\.webp/);
});


test('text-only hero never renders a product photo',()=>{
 const {node,render}=fixture();
 const products=[{id:'a',name:'بصل',image:'/static/a.webp'}];
 render({products,storefront:{hero_photo_mode:'none'}});
 assert.equal(node('landingMedia').hidden,true);
 assert.equal(node('landingMedia').innerHTML,'');
 render({products,storefront:{hero_photo_mode:'legacy'}});
 assert.equal(node('landingMedia').hidden,false);
});


test('optional hero CTA exists only when published and enabled, with escaped text',()=>{
 const {node,render}=fixture();
 render({products:[],storefront:{}});
 assert.equal(node('heroActions').innerHTML,'');
 assert.equal(node('heroActions').hidden,true);
 render({products:[],storefront:{hero_button:{enabled:true,label:'<b>تسوق</b>'}}});
 assert.equal(node('heroActions').hidden,false);
 assert.match(node('heroActions').innerHTML,/href="#catalogStart"/);
 assert.match(node('heroActions').innerHTML,/&lt;b&gt;تسوق&lt;\/b&gt;/);
 render({products:[],storefront:{hero_button:{enabled:false,label:'تسوق'}}});
 assert.equal(node('heroActions').innerHTML,'');
 assert.equal(node('heroActions').hidden,true);
});


test('subscription offers are opt-in, use literal text and only a validated WhatsApp contact',()=>{
 const {node,render}=fixture();
 const plan={id:'weekly',name:'<b>باقة</b>',description:'<img onerror=x>',cadence:'weekly',deliveries:2,price_halalas:10050,delivery_included:false};
 const offers={mode:'inquiry',headline:'اشتراكات',description:'باقات',plans:[plan]};
 const active={products:[],shop_active:true,contact_url:'https://wa.me/966500000000',cities:[{id:'abha',city:'أبها'}],subscription_offers:offers};
 render(active);
 const cards=node('subscriptionPlanCards');
 const banner=node('subscriptionBanner');
 assert.equal(banner.hidden,true);
 assert.equal(node('subscriptionOffers').hidden,false);
 assert.equal(cards.children.length,1);
 const card=cards.children[0];
 const [title,description,summary,cityLabel,estimate,note,link]=card.children;
 const [price,deliveries,terms]=summary.children;
 const [estimateNote,breakdown]=estimate.children;
 assert.equal(title.textContent,plan.name);
 assert.equal(description.textContent,plan.description);
 assert.match(price.textContent,/أسبوع/);
 assert.match(deliveries.textContent,/٢/);
 assert.equal(terms.textContent,'التوصيل يُحسب حسب المدينة');
 assert.equal(link.href,undefined);
 const city=cityLabel.children[1];
 assert.deepEqual(city.children.map(entry=>entry.value),['','abha']);
 city.value='abha';
 card.change();
 assert.match(link.href,/^https:\/\/wa\.me\/966500000000\?text=/);
 assert.match(decodeURIComponent(link.href),/<b>باقة<\/b>/);
 assert.match(decodeURIComponent(link.href),/مدينة التوصيل: أبها/);
 assert.equal(link.rel,'noopener noreferrer');
 assert.match(estimateNote.textContent,/يحتاجان إلى تأكيد/);
 assert.equal(breakdown.hidden,true);
 assert.match(note.textContent,/لا ينشئ التزامًا ولا يتطلب الدفع/);
 assert.doesNotMatch(decodeURIComponent(link.href),/الإجمالي التقديري للفترة:/);
 for(const [plans,label] of [
   [[plan],'بوكسات أسبوعية'],
   [[{...plan,cadence:'monthly'}],'بوكسات شهرية'],
   [[plan,{...plan,id:'monthly',cadence:'monthly'}],'بوكسات أسبوعية أو شهرية'],
   [[plan,{...plan,id:'monthly',cadence:'monthly',city_ids:['khamis']}],'بوكسات أسبوعية'],
 ]){
   render({...active,subscription_offers:{...offers,banner_enabled:true,plans}});
   assert.equal(banner.hidden,false);
   assert.equal(node('subscriptionBannerLabel').textContent,label);
 }
 for(const next of [{...active,cities:[]},{...active,shop_active:false},{...active,contact_url:'javascript:alert(1)'},{...active,subscription_offers:{...offers,plans:[]}},{products:[]}]){
   render(next);assert.equal(node('subscriptionOffers').hidden,true);assert.equal(cards.children.length,0);
   assert.equal(banner.hidden,true);
 }
});

test('subscription estimates recalculate per city, include delivery only once and never guess missing fees',()=>{
 const {node,render}=fixture();
 const plan={id:'weekly',name:'باقة',description:'خضار',cadence:'weekly',deliveries:2,price_halalas:10050,delivery_included:false};
 const cities=[{id:'a',city:'أبها',fee_halalas:1000},{id:'k',city:'خميس مشيط',fee_halalas:1500},{id:'free',city:'مجاني',fee_halalas:0},{id:'bad',city:'غير معروف',fee_halalas:-1}];
 const data={products:[],shop_active:true,contact_url:'https://wa.me/966500000000',cities,subscription_offers:{mode:'inquiry',plans:[plan]}};
 function verify(included){
  render({...data,subscription_offers:{mode:'inquiry',plans:[{...plan,delivery_included:included}]}});
  const card=node('subscriptionPlanCards').children[0];
  const city=card.children.find(n=>n.className==='subscriptionCity').children[1];
  const estimate=card.children.find(n=>n.className==='subscriptionEstimate');
  const link=card.children.find(n=>n.tagName==='a');
  const [estimateNote,breakdown]=estimate.children;
  assert.match(estimateNote.textContent,/اختر المدينة/);
  assert.equal(breakdown.hidden,true);
  assert.equal(link.href,undefined);
  const money=amount=>new Intl.NumberFormat('ar-SA',{minimumFractionDigits:2,maximumFractionDigits:2}).format(amount/100)+' ر.س';
  for(const [id,total] of [['a',included?10050:12050],['k',included?10050:13050],['free',10050],['bad',included?10050:null]]){
   city.value=id;card.change();
   const message=new URL(link.href).searchParams.get('text');
   if(total===null){
    assert.match(estimateNote.textContent,/تأكيد/);
    assert.equal(estimateNote.hidden,false);
    assert.equal(breakdown.hidden,true);
    assert.doesNotMatch(message,/الإجمالي التقديري للفترة:/);
   }else{
    assert.equal(estimateNote.hidden,true);
    assert.equal(breakdown.hidden,false);
    const fee=included?0:cities.find(city=>city.id===id).fee_halalas;
    const expected=[
     ['رسوم التوصيل لكل مرة',money(fee)],
     ['مجموع التوصيل',money(fee*plan.deliveries)],
     ['الإجمالي التقديري للفترة',money(total)]
    ];
    assert.deepEqual(breakdown.children.map(row=>row.children.map(cell=>cell.textContent)),expected);
    for(const [label,value] of expected)assert.ok(message.includes(label+': '+value));
   }
  }
  city.value='';card.change();
  assert.equal(breakdown.hidden,true);
  assert.match(estimateNote.textContent,/اختر المدينة/);
  assert.equal(link.href,undefined);
 }
 verify(false);verify(true);
});

test('subscription inquiry requires exactly the requested choices and clears stale link on deselection',()=>{
 const {node,render}=fixture();
 const item={name:'خضار',variant_name:'عبوة',weight:150,unit:'جم',quantity:1,modifiers:[]};
 render({products:[],shop_active:true,contact_url:'https://wa.me/966500000000',cities:[{id:'a',city:'أبها',fee_halalas:1000}],subscription_offers:{mode:'inquiry',plans:[{id:'pick',name:'باقة',cadence:'monthly',deliveries:4,price_halalas:10000,selection:{pick_count:1,choices:[item,{...item,name:'فواكه'}]}}]}});
 const card=node('subscriptionPlanCards').children[0],group=card.children.find(n=>n.tagName==='fieldset');
 const checks=group.children.filter(n=>n.tagName==='label').map(n=>n.children[0]);
 const city=card.children.find(n=>n.className==='subscriptionCity').children[1],link=card.children.find(n=>n.tagName==='a');
 city.value='a';card.change();assert.equal(link.href,undefined);
 checks[0].checked=true;group.change();card.change();assert.equal(checks[1].disabled,true);
 assert.match(decodeURIComponent(link.href),/اختيارات كل توصيل:\nخضار/);
 checks[0].checked=false;group.change();card.change();assert.equal(checks[1].disabled,false);assert.equal(link.href,undefined);
});
