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
 assert.equal(node('landingMedia').hidden,true);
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
 assert.match(node('landingMedia').innerHTML,/src="\/static\/test.webp" alt="&lt;script&gt;/);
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


test('landing prefers an owner-selected featured photo and falls back safely',()=>{
  const {node,render}=fixture();
  const products=[
    {id:'first',name:'بصل',image:'/static/first.webp',price_halalas:550},
    {id:'plain',name:'ثوم',image:null,price_halalas:550},
    {id:'featured',name:'طماطم',image:'/static/featured.webp',price_halalas:550}
  ];
  render({products,storefront:{featured_ids:['missing','plain','featured']}});
  assert.match(node('landingMedia').innerHTML,/src="\/static\/featured\.webp"/);
  render({products,storefront:{featured_ids:['missing','plain']}});
  assert.match(node('landingMedia').innerHTML,/src="\/static\/first\.webp"/);
  render({products:[products[1]],storefront:{featured_ids:['plain']}});
  assert.equal(node('landingMedia').hidden,true);
  assert.equal(node('landingMedia').innerHTML,'');
});


test('preparation journey is opt-in, escapes owner steps and clears when hidden',()=>{
  const {node,render}=fixture();
  render({products:[],storefront:{}});
  assert.equal(node('preparationJourney').hidden,true);
  render({products:[],storefront:{journey_enabled:true,journey_title:'<b>رحلتنا</b>',journey_steps:['اختيار','<img onerror=x>']}});
  assert.equal(node('preparationJourney').hidden,false);
  assert.equal(node('journeyTitle').textContent,'<b>رحلتنا</b>');
  assert.equal(node('journeySteps').innerHTML,'<li>اختيار</li><li>&lt;img onerror=x&gt;</li>');
  render({products:[],storefront:{journey_enabled:false,journey_steps:['اختيار']}});
  assert.equal(node('preparationJourney').hidden,true);
  assert.equal(node('journeySteps').innerHTML,'');
  render({products:[],storefront:{journey_enabled:true,journey_steps:[' ']}});
  assert.equal(node('preparationJourney').hidden,true);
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


test('journey renders only validated published image paths',()=>{
 const {node,render}=fixture();
 render({products:[],storefront:{journey_enabled:true,journey_steps:['اختيار','تجهيز'],journey_images:{'journey-1':'/media/'+ 'a'.repeat(32)+'.webp','journey-2':'https://invalid.example/image'}}});
 assert.match(node('journeySteps').innerHTML,/class="journeyPhoto"/);
 assert.doesNotMatch(node('journeySteps').innerHTML,/invalid.example/);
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
 const [title,description,price,deliveries,cityLabel,link]=card.children;
 assert.equal(title.textContent,plan.name);
 assert.equal(description.textContent,plan.description);
 assert.match(price.textContent,/أسبوع/);
 assert.match(deliveries.textContent,/2/);
 assert.equal(link.href,undefined);
 const city=cityLabel.children[1];
 assert.deepEqual(city.children.map(entry=>entry.value),['','abha']);
 city.value='abha';
 card.change();
 assert.match(link.href,/^https:\/\/wa\.me\/966500000000\?text=/);
 assert.match(decodeURIComponent(link.href),/<b>باقة<\/b>/);
 assert.match(decodeURIComponent(link.href),/مدينة التوصيل: أبها/);
 assert.equal(link.rel,'noopener noreferrer');
 for(const [plans,label] of [
   [[plan],'اشتراكات أسبوعية'],
   [[{...plan,cadence:'monthly'}],'اشتراكات شهرية'],
   [[plan,{...plan,id:'monthly',cadence:'monthly'}],'اشتراكات أسبوعية أو شهرية'],
   [[plan,{...plan,id:'monthly',cadence:'monthly',city_ids:['khamis']}],'اشتراكات أسبوعية'],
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
