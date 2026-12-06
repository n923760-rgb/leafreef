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
  const row={id:'c1',customer_name:'Synthetic customer',plan_name:'خضار',cadence:'weekly',status:'active',agreed_cycle_halalas:5000,scheduled_due_halalas:5000,collected_halalas:1000,remaining_halalas:4000};
  window.call=async(url,method='GET',body)=>{
   if(url.endsWith('/availability'))return {ready:true};
   if(url.endsWith('/summary'))return {as_of:'2027-01-01',active:row.status==='active'?1:0,pending:0,paused:row.status==='paused'?1:0,renewal_due:0,renewal_overdue:0,open_deliveries_today:0,contracts_with_balance:1,due_halalas:5000,collected_halalas:1000,remaining_halalas:4000};
   if(url==='/api/admin/subscription-status/c1'&&method==='POST'){writes.push(body);row.status=body.target;return {status:row.status};}
   if(url.startsWith('/api/admin/subscription-contracts?'))return {items:[row],next_after:null};
   throw Error('unexpected request');
  };
  document.getElementById('panel-settings').classList.remove('hidden');
 });
 await page.addScriptTag({path:'app/static/subscription-contracts-admin.js'});
 await page.waitForFunction(()=>!document.getElementById('subscriptionContractsSettings').hidden);
 await page.evaluate(()=>document.getElementById('subscriptionContractsSettings').open=true);
 const pause=page.getByRole('button',{name:'إيقاف مؤقت',exact:true});
 await pause.waitFor();
 await page.waitForFunction(()=>document.querySelectorAll('#subscriptionSummaryMetrics dd').length===10);
 assert.ok((await page.locator('#subscriptionSummaryMetrics').innerText()).includes('40.00'));
 page.once('dialog',d=>d.dismiss());await pause.click();
 assert.equal(await page.evaluate(()=>writes.length),0);
 page.once('dialog',d=>d.accept());await pause.click();
 await page.getByRole('button',{name:'استئناف الاشتراك',exact:true}).waitFor();
 assert.deepEqual(await page.evaluate(()=>writes),[{expected:'active',target:'paused',confirmed:true}]);
 console.log('CHROMIUM_MANAGEMENT_MOBILE=PASS');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
