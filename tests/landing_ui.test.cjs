const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const shop=fs.readFileSync(path.join(__dirname,'../app/static/shop.js'),'utf8');
const script=shop.slice(0,shop.indexOf('const app='))+fs.readFileSync(path.join(__dirname,'../app/static/landing.js'),'utf8');
function fixture(){const nodes=new Map(),node=id=>{if(!nodes.has(id))nodes.set(id,{textContent:'',innerHTML:'',hidden:false});return nodes.get(id);};const context=vm.createContext({Intl,document:{getElementById:node},weightLabel:()=> '150 جم'});vm.runInContext(script,context);return {node,render:data=>{context.catalog=data;vm.runInContext('renderLanding(catalog)',context);}};}
test('delivery copy uses configured cities and fees and hides blank owner policies',()=>{
 const {node,render}=fixture();render({cities:[{city:'أبها',fee_halalas:1200}],minimum_halalas:5000,shipping_note:'ملاحظة المالك',products:[],storefront:{}});
 assert.equal(node('landingMedia').hidden,true);
 assert.equal(node('heroDelivery').textContent,'التوصيل في أبها');assert.equal(node('heroDelivery').hidden,false);
 assert.match(node('deliveryCities').innerHTML,/أبها/);assert.match(node('landingMinimum').textContent,/٥٠/);assert.equal(node('landingDeliveryNote').textContent,'ملاحظة المالك');assert.equal(node('landingAbout').hidden,true);assert.equal(node('storePolicies').hidden,true);assert.equal(node('featuredSection').hidden,true);
});
test('owner introduction and policy text remain literal, featured names escape HTML',()=>{
 const {node,render}=fixture();render({cities:[],products:[{id:'onion',name:'<script>x</script>',image:'/static/test.webp',price_halalas:550}],storefront:{about:'<b>نبذة</b>',featured_ids:['onion'],returns_policy:'<img onerror=x>'}});
 assert.equal(node('landingMedia').hidden,false);
 assert.match(node('landingMedia').innerHTML,/src="\/static\/test.webp" alt="&lt;script&gt;/);
 assert.equal(node('heroDelivery').hidden,true);
 assert.equal(node('landingAbout').textContent,'<b>نبذة</b>');assert.equal(node('landingAbout').hidden,false);assert.equal(node('returnsPolicyText').textContent,'<img onerror=x>');assert.equal(node('storePolicies').hidden,false);assert.equal(node('deliveryPolicy').hidden,true);assert.match(node('featuredProducts').innerHTML,/&lt;script&gt;/);assert.doesNotMatch(node('featuredProducts').innerHTML,/<script>/);
});


test('featured card uses the same option-aware price as the main catalog',()=>{
  const {node,render}=fixture();
  render({cities:[],products:[{id:'onion',name:'بصل',weight:150,unit:'جم',image:null,price_halalas:550,options:{stock:2,variants:[],modifiers:[{id:'dice',enabled:true,extra_halalas:100},{id:'slice',enabled:true,extra_halalas:150}]}}],storefront:{featured_ids:['onion']}});
  const html=node('featuredProducts').innerHTML;
  assert.match(html,/يبدأ من/);
  assert.match(html,/6[.,]50|٦[٫,.]٥٠/);
  assert.doesNotMatch(html,/5[.,]50|٥[٫,.]٥٠/);
});
