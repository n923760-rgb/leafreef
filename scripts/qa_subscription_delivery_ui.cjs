const {chromium}=require('playwright');
const fs=require('node:fs'),assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({headless:true,args:['--no-sandbox'],
  ...(process.env.LEAFREEF_QA_CHROMIUM?{executablePath:process.env.LEAFREEF_QA_CHROMIUM}:{})});
 try{
 for(const width of [320,390]){
  const page=await browser.newPage({viewport:{width,height:800}});
  const html=fs.readFileSync('app/static/admin.html','utf8').replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,'');
  await page.route('https://leafreef.test/**',r=>{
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
   window.requests=[];window.writes=[];window.copied='';window.state='scheduled';window.enabled=true;
   const next={scheduled:'preparing',preparing:'delivering',delivering:'delivered'};
   Object.defineProperty(navigator,'clipboard',{value:{writeText:async value=>window.copied=value}});
   window.call=async(url,method='GET',body)=>{
    requests.push(url);
    if(url.endsWith('/availability'))return {ready:enabled};
    if(url.includes('/daily-operations')){
      const open=state!=='delivered',needs=['scheduled','preparing'].includes(state);
      return {date:'2027-01-06',counts:{scheduled:Number(state==='scheduled'),preparing:Number(state==='preparing'),delivering:Number(state==='delivering')},overdue:0,requires_review:0,preparation_complete:true,
       deliveries:open?[{id:'d',cycle_id:'cy',contract_id:'c',date:'2027-01-06',status:state,overdue:false,requires_review:false}]:[],
       preparation:needs?[{name:'خضار',variant_name:'عبوة',weight:150,unit:'جم',quantity:2,total_weight:300,modifiers:[]}]:[]};
    }
    if(url==='/api/admin/subscription-deliveries/c/cy/d'){
      if(method==='POST'){if(body.expected!==state||body.target!==next[state]||body.confirmed!==true)throw Error();writes.push(body);state=body.target;return {id:'d',status:state};}
      return {id:'d',cycle_id:'cy',contract_id:'c',date:'2027-01-06',status:state,next_status:next[state]||null,
       customer_name:'Synthetic <img src=x>',customer_phone:'0500000000',city_id:'abha',address:'Synthetic private address'};
    }
    throw Error('unexpected request');
   };
  });
  await page.addScriptTag({path:'app/static/subscription-daily-admin.js'});
  await page.addScriptTag({path:'app/static/subscription-delivery-admin.js'});
  assert.equal(await page.evaluate(()=>requests.length),0);
  await page.locator('#subscriptionDailySettings > summary').click();
  await page.locator('#subscriptionDailyPrepRows article').waitFor();
  await page.locator('#subscriptionDailyCopy').click();
  assert.doesNotMatch(await page.evaluate(()=>copied),/Synthetic|0500000000/);
  await page.locator('#subscriptionDailyDeliveryDetails > summary').click();
  const details=page.getByRole('button',{name:'تفاصيل الشحنة',exact:true});
  const advance=page.locator('#subscriptionDeliveryAdvance');
  await details.click();await advance.waitFor();
  assert.match(await page.locator('#subscriptionDeliveryPrivate').innerText(),/Synthetic private address/);
  assert.equal(await page.locator('#subscriptionDeliveryPrivate img').count(),0);
  assert.ok(await page.locator('#subscriptionDeliveryDialog').evaluate(e=>e.scrollWidth<=e.clientWidth+1));
  page.once('dialog',d=>d.dismiss());await advance.click();
  assert.equal(await page.evaluate(()=>writes.length),0);
  for(const target of ['preparing','delivering','delivered']){
    if(target!=='preparing'){await details.click();await advance.waitFor();}
    page.once('dialog',d=>d.accept());await advance.click();
    await page.waitForFunction(t=>window.state===t,target);
    await page.waitForFunction(()=>!document.getElementById('subscriptionDeliveryDialog').open&&
      document.getElementById('subscriptionDailyStatus').textContent.includes('تم تحديث'));
    assert.equal(await page.locator('#subscriptionDeliveryPrivate').innerText(),'');
  }
  assert.equal(await page.evaluate(()=>writes.length),3);
  assert.equal(await page.locator('#subscriptionDailyDeliveryRows article').count(),0);
  assert.match(await page.locator('#subscriptionDailyPrepRows').innerText(),/لا توجد كميات/);
  await page.close();
 }
 console.log('CHROMIUM_SUBSCRIPTION_DELIVERY_MOBILE=PASS');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
