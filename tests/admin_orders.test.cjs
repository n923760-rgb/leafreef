const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const read=name=>fs.readFileSync(path.join(__dirname,'../app/static',name),'utf8');
test('order controller loads before admin startup without invoking DOM or network',()=>{
 const c=vm.createContext({});
 for(const name of ['shared-ui.js','admin-helpers.js','admin-orders.js'])vm.runInContext(read(name),c);
 const run=code=>vm.runInContext(code,c);
 assert.equal(run('orderActionsPending.size'),0);
 assert.equal(run('orderNoteDrafts.size'),0);
 assert.equal(run('preparationExcluded.size'),0);
 assert.equal(run("NEXT_PROGRESS.delivered.join(',')"),'delivered');
 assert.match(run("orderItemsMarkup('[{\"name\":\"<img>\",\"weight\":150,\"unit\":\"جم\",\"quantity\":2}]')"),/&lt;img&gt;/);
 assert.match(run("orderTransferMarkup('broken')"),/stockWarning/);
 for(const name of ['drawOrders','saveOrderRow','confirmManualCollection','finishManualOrder','openOrderHistory'])assert.equal(run('typeof '+name),'function');
});
test('admin loads order controller once before startup',()=>{
 const html=read('admin.html');
 const order='/static/admin-orders.js';
 assert.equal(html.split(order).length-1,1);
 assert.ok(html.indexOf('/static/admin-helpers.js')<html.indexOf(order));
 assert.ok(html.indexOf(order)<html.indexOf('/static/admin.js'));
 assert.match(html,/src="\/static\/admin-orders\.js\?v=payment-check-lifecycle-1" defer/);
 assert.match(html,/id="resetOrderFilters" disabled/);
 assert.doesNotMatch(read('admin.js'),/function (?:drawOrders|saveOrderRow|openOrderHistory)\s*\(/);
});

test('order action lifecycle keeps draft controls and replaced rows synchronized',()=>{
 const c=vm.createContext({});vm.runInContext(read('admin-orders.js'),c);
 vm.runInContext("const calls=[];const row={dataset:{oid:'x'}},replacement={dataset:{oid:'x'}},other={dataset:{oid:'y'}};const document={querySelectorAll:()=>[replacement,other]};setOrderBusy=(r,b)=>calls.push([r===row?'original':r===replacement?'replacement':'other',b]);updateOrderDraftBanner=()=>calls.push(['banner',orderActionsPending.size]);",c);
 vm.runInContext('beginOrderAction(row);endOrderAction(row)',c);
 assert.equal(vm.runInContext('orderActionsPending.size',c),0);
 assert.equal(vm.runInContext('JSON.stringify(calls)',c),JSON.stringify([['original',true],['banner',1],['banner',0],['original',false],['replacement',false]]));
});

test('electronic payment guidance is specific and only shown on open Moyasar orders',()=>{
 const c=vm.createContext({});vm.runInContext(read('admin-orders.js'),c);
 const guide=(payment_status,fulfilment_status='new',method='moyasar')=>c.electronicPaymentReviewGuidance({payment_status,fulfilment_status,method});
 const messages=['payment_setup_failed','expired','canceled','refunded'].map(state=>guide(state));
 assert.equal(new Set(messages).size,4);
 assert.ok(messages.every(Boolean));
 assert.match(guide('payment_setup_failed'),/لا تنشئ طلبًا بديلًا/);
 for(const state of ['paid','test_paid','awaiting_payment'])assert.equal(guide(state),'');
 assert.equal(guide('expired','delivered'),'');
 assert.equal(guide('refunded','canceled'),'');
 assert.equal(guide('expired','new','bank'),'');
 assert.match(read('admin-orders.js'),/esc\(electronicPaymentReviewGuidance\(o\)\)/);
});

test('payment check blocks duplicate requests and restores action state on failure',async()=>{
 const c=vm.createContext({});vm.runInContext(read('admin-orders.js'),c);
 vm.runInContext("const tr={dataset:{oid:'order-a'}};const calls=[];let rejectCheck;const document={querySelectorAll:()=>[]};setOrderBusy=(r,b)=>calls.push(b);updateOrderDraftBanner=()=>calls.push('banner');const call=()=>new Promise((resolve,reject)=>{calls.push('request');rejectCheck=reject;});",c);
 const pending=vm.runInContext('checkOrderPayment(tr)',c);
 await vm.runInContext('checkOrderPayment(tr)',c);
 assert.equal(vm.runInContext('orderActionsPending.size',c),1);
 vm.runInContext("rejectCheck(Error('unavailable'))",c);
 await assert.rejects(pending,/unavailable/);
 assert.equal(vm.runInContext('orderActionsPending.size',c),0);
 assert.deepEqual(JSON.parse(vm.runInContext('JSON.stringify(calls)',c)),[true,'banner','request','banner',false]);
});
