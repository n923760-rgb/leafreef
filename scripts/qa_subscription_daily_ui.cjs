const {chromium}=require('playwright');
const fs=require('node:fs'),assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({headless:true,args:['--no-sandbox'],
  ...(process.env.LEAFREEF_QA_CHROMIUM?{executablePath:process.env.LEAFREEF_QA_CHROMIUM}:{})});
 try{
 for(const width of [320,390]){
  const page=await browser.newPage({viewport:{width,height:800}});
  const html=fs.readFileSync('app/static/admin.html','utf8').replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,'');
  await page.route('https://leafreef.test/**',async r=>{
   const path=new URL(r.request().url()).pathname;
   if(path==='/')return r.fulfill({contentType:'text/html',body:html});
   if(['/static/styles.css','/static/refinements.css','/static/storefront.css'].includes(path))
    return r.fulfill({contentType:'text/css',body:fs.readFileSync('app'+path,'utf8')});
   return r.fulfill({status:404,body:''});
  });
  await page.goto('https://leafreef.test/');
  await page.evaluate(()=>{
   const root=document.getElementById('subscriptionContractsSettings');root.hidden=false;root.open=true;
   document.getElementById('panel-home').classList.add('hidden');
   document.getElementById('panel-settings').classList.remove('hidden');
   window.requests=[];window.incomplete=false;window.copied='';
   Object.defineProperty(navigator,'clipboard',{value:{writeText:async value=>window.copied=value}});
   window.call=async url=>{
    requests.push(url);
    const review=window.incomplete;
    return {date:'2027-01-06',counts:{scheduled:1,preparing:1,delivering:1},overdue:1,requires_review:review?1:0,
      preparation_complete:!review,deliveries:[
        {id:'ref-1',date:'2027-01-05',status:'scheduled',overdue:true,requires_review:review},
        {id:'ref-2',date:'2027-01-06',status:'preparing',overdue:false,requires_review:false},
        {id:'ref-3',date:'2027-01-06',status:'delivering',overdue:false,requires_review:false}],
      preparation:review?[]:[{name:'خضار جاهزة <img src=x>',variant_name:'عبوة',weight:150,unit:'جم',quantity:5,total_weight:750,modifiers:['مقطع']}]
    };
   };
  });
  await page.addScriptTag({path:'app/static/subscription-daily-admin.js'});
  assert.equal(await page.evaluate(()=>requests.length),0);
  await page.locator('#subscriptionDailySettings > summary').click();
  await page.locator('#subscriptionDailyPrepRows article').waitFor();
  assert.match(await page.locator('#subscriptionDailyPrepRows').innerText(),/750 جم/);
  assert.equal(await page.locator('#subscriptionDailyPrepRows img').count(),0);
  assert.equal(await page.evaluate(()=>requests.length),1);
  await page.locator('#subscriptionDailyCopy').click();
  assert.match(await page.evaluate(()=>copied),/5 عبوة/);
  assert.doesNotMatch(await page.evaluate(()=>copied),/ref-1/);
  await page.locator('#subscriptionDailyDeliveryDetails > summary').click();
  assert.match(await page.locator('#subscriptionDailyDeliveryRows').innerText(),/متأخرة/);
  assert.equal(await page.locator('#subscriptionDailyDeliveryRows code').count(),3);
  assert.ok(await page.locator('#subscriptionDailySettings').evaluate(e=>e.scrollWidth<=e.clientWidth+1));
  await page.evaluate(()=>window.incomplete=true);
  await page.locator('#subscriptionDailyRefresh').click();
  await page.waitForFunction(()=>document.getElementById('subscriptionDailyPreparation').hidden);
  await page.waitForFunction(()=>document.getElementById('subscriptionDailyStatus').textContent.includes('تحتاج مراجعة'));
  assert.ok(await page.locator('#subscriptionDailyCopy').isDisabled());
  await page.close();
 }
 console.log('CHROMIUM_DAILY_PREPARATION_MOBILE=PASS');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
