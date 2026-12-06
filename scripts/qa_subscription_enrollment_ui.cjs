const {chromium}=require('playwright');
const fs=require('node:fs'), assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({...(process.env.LEAFREEF_CHROMIUM?{executablePath:process.env.LEAFREEF_CHROMIUM}:{}),headless:true,args:['--no-sandbox']});
 try{
 const page=await browser.newPage({viewport:{width:360,height:800}});
 const html=fs.readFileSync('app/static/admin.html','utf8').replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi,'').replace(/<link\b[^>]*>/gi,'');
 await page.route('https://leafreef.test/',r=>r.fulfill({contentType:'text/html',body:html}));
 await page.goto('https://leafreef.test/');
 await page.evaluate(()=>{
  const items=[{product_id:'abc',variant_id:'v1',modifier_id:'cut',label:'خيار'}];
  window.calls=[];window.writes=[];window.money=n=>(n/100).toFixed(2);
  window.call=async(url,method,body)=>{
   calls.push(url);
   if(url.endsWith('/availability'))return {ready:true};
   if(url.endsWith('/choices'))return items;
   if(url.endsWith('/cities'))return [{id:'abha',city:'أبها',enabled:1}];
   if(url.endsWith('/quote'))return {terms:{plan_id:'p1',plan_name:'باقة',cadence:'monthly',deliveries:1,price_halalas:10000,delivery_fee_halalas:1000,delivery_included:false},total_halalas:11000,anchor:body.anchor,city_id:body.city_id,delivery_menus:[[{name:'<منتج>',variant_name:'عبوة',weight:150,unit:'غ',quantity:2,modifiers:['تقطيع']}]],quote_token:'b'.repeat(64)};
   return {revision:'a'.repeat(64),offers:{enabled:true,plans:[{id:'p1',name:'باقة',cadence:'monthly',enabled:true,city_ids:['abha'],selection:{pick_count:1,choices:items}}]}};
  };
  window.adminFetch=async(url,method,body)=>{writes.push(JSON.stringify(body));if(writes.length===1)throw Error();return {ok:true,json:async()=>({contract_id:'test-contract'})};};
  document.getElementById('panel-settings').classList.remove('hidden');
  const root=document.getElementById('subscriptionContractsSettings');root.hidden=false;root.open=true;
 });
 await page.addScriptTag({path:'app/static/subscription-enrollment-admin.js'});
 const root=page.locator('#subscriptionEnrollmentSettings');
 await root.locator('summary').first().click();
 await page.locator('#enrollmentPlan option[value=p1]').waitFor({state:'attached'});
 await page.locator('#enrollmentName').fill('عميل تجريبي');
 await page.locator('#enrollmentPhone').fill('0501234567');
 await page.locator('#enrollmentPlan').selectOption('p1');
 await page.locator('#enrollmentCity').selectOption('abha');
 await page.locator('#enrollmentAnchor').fill('2099-01-01');
 await page.locator('#enrollmentChoices input').check();
 await page.locator('#enrollmentQuote').click();
 await page.locator('#enrollmentPreview').waitFor({state:'visible'});
 assert.equal(await page.locator('#enrollmentAccept').isDisabled(),true);
 await page.locator('#enrollmentTerms details summary').click();
 assert.match(await page.locator('#enrollmentTerms').innerText(),/تقطيع/);
 assert.match(await page.locator('#enrollmentTerms').innerText(),/<منتج>/);
 await page.locator('#enrollmentConfirmed').check();
 await page.locator('#enrollmentAccept').click();
 await page.waitForFunction(()=>document.getElementById('enrollmentFields').disabled===true);
 assert.equal(await page.locator('#enrollmentName').isDisabled(),true);
 await page.locator('#enrollmentAccept').click();
 await page.locator('#enrollmentPreview').waitFor({state:'hidden'});
 const writes=await page.evaluate(()=>window.writes);
 assert.equal(writes.length,2);assert.equal(writes[0],writes[1]);
 assert.equal(await page.locator('#enrollmentName').inputValue(),'');
 assert.match(await page.locator('#enrollmentStatus').innerText(),/test-contract/);
 console.log('CHROMIUM_ENROLLMENT_MOBILE=PASS');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
