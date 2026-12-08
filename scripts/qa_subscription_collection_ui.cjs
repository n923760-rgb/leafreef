const {chromium}=require('playwright');
const fs=require('node:fs'),assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({headless:true,args:['--no-sandbox']});
 try{
 const page=await browser.newPage({viewport:{width:360,height:800}});
 const html=fs.readFileSync('app/static/admin.html','utf8').replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,'').replace(/<link\b[^>]*>/gi,'');
 await page.route('https://leafreef.test/',r=>r.fulfill({contentType:'text/html',body:html}));
 await page.goto('https://leafreef.test/');
 await page.evaluate(()=>{
  window.writes=[];window.money=n=>(n/100).toFixed(2);
  window.call=async()=>({ready:true});
  window.adminFetch=async(url,method,body)=>{writes.push({url,method,body:JSON.stringify(body)});if(writes.length===1)throw Error('lost response');return {ok:true,json:async()=>({payment_id:'synthetic-payment'})};};
  document.getElementById('panel-settings').classList.remove('hidden');
  const root=document.getElementById('subscriptionContractsSettings');root.hidden=false;root.open=true;
 });
 await page.addScriptTag({path:'app/static/subscription-collection-admin.js'});
 await page.waitForFunction(()=>window.leafreefCollection.available());
 await page.evaluate(()=>window.leafreefCollection.open('c1',{id:'cycle1',index:0,remaining_halalas:4000}));
 const amount=page.locator('#collectionAmount'),save=page.locator('#collectionSave'),confirm=page.locator('#collectionConfirmed');
 assert.equal(await amount.inputValue(),'40.00');
 assert.equal(await save.isDisabled(),true);
 await amount.fill('40.01');await confirm.check();
 assert.match(await page.locator('#collectionAmountHint').innerText(),/40.00/);
 assert.equal(await save.isDisabled(),true);
 await amount.fill('12.35');
 assert.match(await page.locator('#collectionAmountHint').innerText(),/27.65/);
 assert.equal(await confirm.isChecked(),false);
 await confirm.check();await save.click();
 await page.waitForFunction(()=>document.getElementById('collectionSave').textContent.includes('إعادة محاولة')&&!document.getElementById('collectionSave').disabled);
 assert.equal(await amount.isDisabled(),true);
 await save.click();
 await page.waitForFunction(()=>document.getElementById('collectionStatus').textContent.includes('تم تسجيل التحصيل'));
 const writes=await page.evaluate(()=>window.writes);
 assert.equal(writes.length,2);assert.deepEqual(writes[0],writes[1]);
 assert.equal(writes[0].url,'/api/admin/subscription-collection/c1/cycle1');
 assert.equal(writes[0].method,'POST');
 const body=JSON.parse(writes[0].body);assert.equal(body.amount_halalas,1235);assert.equal(body.receipt_verified,true);assert.ok(body.request_id);
 assert.equal(await amount.inputValue(),'');
 console.log('CHROMIUM_COLLECTION_MOBILE=PASS');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
