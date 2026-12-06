const {chromium}=require('playwright');
const fs=require('node:fs'),assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({headless:true,args:['--no-sandbox'],
  ...(process.env.LEAFREEF_QA_CHROMIUM?{executablePath:process.env.LEAFREEF_QA_CHROMIUM}:{})});
 try{
  for(const width of [320,390]){
   const page=await browser.newPage({viewport:{width,height:800}});
   const html=fs.readFileSync('app/static/index.html','utf8').replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,'');
   await page.route('**/*',r=>{
    const url=new URL(r.request().url());
    if(url.origin!=='https://leafreef.test')return r.abort();
    if(url.pathname==='/')return r.fulfill({contentType:'text/html',body:html});
    if(['/static/styles.css','/static/refinements.css','/static/storefront.css'].includes(url.pathname))
     return r.fulfill({contentType:'text/css',body:fs.readFileSync('app'+url.pathname,'utf8')});
    return r.fulfill({status:404,body:''});
   });
   await page.goto('https://leafreef.test/');
   await page.addScriptTag({path:'app/static/shared-ui.js'});
   await page.addScriptTag({path:'app/static/landing.js'});
   await page.evaluate(()=>{
    const item={name:'<img src=x> خضار',variant_name:'عبوة',weight:150,unit:'جم',quantity:1,modifiers:[]};
    window.data={shop_active:true,contact_url:'https://wa.me/966500000000',cities:[
     {id:'a',city:'أبها',fee_halalas:1000},{id:'k',city:'خميس مشيط',fee_halalas:1500}],
     subscription_offers:{mode:'inquiry',headline:'اشتراكات',description:'باقات',plans:[
      {id:'p',name:'باقة أسبوعية',description:'خضار طازجة',cadence:'weekly',deliveries:2,price_halalas:10000,selection:{pick_count:1,choices:[item,{...item,name:'فواكه'}]}},
      {id:'m',name:'باقة شهرية',description:'شامل التوصيل',cadence:'monthly',deliveries:4,price_halalas:20000,delivery_included:true}]}};
    renderSubscriptionOffers(data);
   });
   const plans=page.locator('.subscriptionPlan'),first=plans.first(),second=plans.last();
   const city=first.locator('select');
   const anchor=first.locator('a.button'),estimate=first.locator('.subscriptionEstimate');
   assert.equal(await anchor.getAttribute('href'),null);
   await city.selectOption('a');
   assert.equal(await anchor.getAttribute('href'),null);
   assert.match(await estimate.innerText(),/الإجمالي التقديري للدورة/);
   const normalize=s=>s.replace(/[٠-٩]/g,c=>'٠١٢٣٤٥٦٧٨٩'.indexOf(c)).replace(/٫/g,'.');
   assert.match(normalize(await estimate.innerText()),/120\.00/);
   await first.locator('input').first().check();
   assert.equal(await first.locator('input').last().isDisabled(),true);
   let message=new URL(await anchor.getAttribute('href')).searchParams.get('text');
   assert.match(message,/<img src=x>/);assert.equal(await first.locator('img').count(),0);
   assert.match(normalize(message),/120\.00/);
   await city.selectOption('k');
   message=new URL(await anchor.getAttribute('href')).searchParams.get('text');
   assert.match(normalize(message),/130\.00/);
   assert.doesNotMatch(normalize(message),/120\.00/);
   await first.locator('input').first().uncheck();assert.equal(await anchor.getAttribute('href'),null);
   await second.locator('select').selectOption('a');
   assert.match(normalize(await second.locator('.subscriptionEstimate').innerText()),/200\.00/);
   assert.match(await first.locator('.subscriptionInquiryNote').innerText(),/لا ينشئ اشتراكًا ولا يتطلب الدفع/);
   assert.ok(await page.locator('#subscriptionOffers').evaluate(e=>e.scrollWidth<=e.clientWidth+1));
   for(const card of await plans.all())assert.ok(await card.evaluate(e=>e.scrollWidth<=e.clientWidth+1));
   await page.evaluate(()=>renderSubscriptionOffers({...data,shop_active:false}));
   assert.equal(await page.locator('#subscriptionOffers').isHidden(),true);
   assert.equal(await plans.count(),0);
   await page.close();
  }
  console.log('CHROMIUM_SUBSCRIPTION_INQUIRY_MOBILE=PASS');
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
