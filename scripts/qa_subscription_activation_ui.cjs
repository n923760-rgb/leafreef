const {chromium}=require('playwright');
const fs=require('node:fs'),assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({...(process.env.LEAFREEF_CHROMIUM?{executablePath:process.env.LEAFREEF_CHROMIUM}:{}),headless:true,args:['--no-sandbox']});
 try{
 const page=await browser.newPage({viewport:{width:360,height:800}});
 const html=fs.readFileSync('app/static/admin.html','utf8').replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,'').replace(/<link\b[^>]*>/gi,'');
 await page.route('https://leafreef.test/',r=>r.fulfill({contentType:'text/html',body:html}));
 await page.goto('https://leafreef.test/');
 await page.evaluate(()=>{
  window.writes=[];window.money=n=>(n/100).toFixed(2);
  window.call=async url=>url.endsWith('/availability')?{ready:true}:{contract_id:'c1',city_id:'abha',start_date:'2099-01-01',end_date:'2099-01-08',delivery_count:2,due_halalas:7000};
  window.adminFetch=async(url,method,body)=>{writes.push(JSON.stringify(body));if(writes.length===1)throw Error('lost response');return {ok:true,json:async()=>({cycle_id:'cycle1'})};};
  document.getElementById('panel-settings').classList.remove('hidden');
  const root=document.getElementById('subscriptionContractsSettings');root.hidden=false;root.open=true;
 });
 await page.addScriptTag({path:'app/static/subscription-activation-admin.js'});
 await page.waitForFunction(()=>window.leafreefActivation.available());
 await page.evaluate(()=>window.leafreefActivation.open('c1'));
 const dates=page.locator('#activationDates input');
 await dates.nth(1).waitFor({state:'visible'});
 assert.equal(await dates.nth(0).inputValue(),'2099-01-01');
 assert.equal(await dates.nth(1).inputValue(),'2099-01-04');
 await page.locator('#activationAddress').fill('Synthetic destination');
 await dates.nth(1).fill('2099-01-01');
 await page.locator('#activationConfirmed').check();
 await page.locator('#activationSave').click();
 assert.equal(await page.evaluate(()=>writes.length),0);
 assert.equal(await page.locator('#activationConfirmed').isChecked(),false);
 assert.equal(await dates.nth(1).evaluate(n=>n===document.activeElement),true);
 await dates.nth(1).fill('2099-01-04');
 await page.locator('#activationConfirmed').check();
 assert.equal(await page.locator('#activationSave').isEnabled(),true);
 await dates.nth(1).fill('2099-01-05');
 assert.equal(await page.locator('#activationSave').isDisabled(),true);
 await page.locator('#activationConfirmed').check();
 await page.locator('#activationSave').click();
 await page.waitForFunction(()=>document.getElementById('activationSave').textContent.includes('إعادة محاولة')&&!document.getElementById('activationSave').disabled);
 await page.waitForFunction(()=>document.getElementById('activationFields').disabled===true);
 assert.equal(await page.locator('#activationAddress').isDisabled(),true);
 await page.locator('#activationSave').click();
 await page.waitForFunction(()=>document.getElementById('activationStatus').textContent.includes('تم التفعيل'));
 const writes=await page.evaluate(()=>window.writes);
 assert.equal(writes.length,2);assert.equal(writes[0],writes[1]);
 assert.equal(await page.locator('#activationAddress').inputValue(),'');
 console.log('CHROMIUM_ACTIVATION_MOBILE=PASS');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
