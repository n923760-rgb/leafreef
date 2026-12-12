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
 assert.match(html,/src="\/static\/admin-orders\.js\?v=filter-reset-1" defer/);
 assert.match(html,/id="resetOrderFilters" disabled/);
 assert.doesNotMatch(read('admin.js'),/function (?:drawOrders|saveOrderRow|openOrderHistory)\s*\(/);
});
