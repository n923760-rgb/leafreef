const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const read=name=>fs.readFileSync(path.join(__dirname,'../app/static',name),'utf8');
test('shared HTML escaping preserves text and escapes all five special characters',()=>{
 const context=vm.createContext({});
 vm.runInContext(read('shared-ui.js'),context);
 const esc=vm.runInContext('esc',context);
 assert.equal(esc(null),'');
 assert.equal(esc(undefined),'');
 assert.equal(esc(0),'0');
 assert.equal(esc(false),'false');
 assert.equal(esc('خضار 🌿'),'خضار 🌿');
 assert.equal(esc("&<>\"'"),'&amp;&lt;&gt;&quot;&#39;');
 assert.equal(esc('<img src=x onerror=alert(1)>'),'&lt;img src=x onerror=alert(1)&gt;');
 assert.equal(esc('a" onfocus="x'),'a&quot; onfocus=&quot;x');
});
test('all customer and administration pages load the shared helpers before dependent scripts',()=>{
 for(const [page,entry] of [['index.html','shop.js'],['admin.html','admin.js'],['status.html','status.js']]){
  const html=read(page);
  assert.equal((html.match(/src="\/static\/shared-ui\.js\?v=3"/g)||[]).length,1);
  assert.ok(html.indexOf('/static/shared-ui.js')<html.indexOf('/static/'+entry));
  assert.match(html,/src="\/static\/shared-ui\.js\?v=3" defer/);
  assert.doesNotMatch(read(entry),/\bconst\s+esc\s*=/);
 }
});
test('public money formatter preserves existing Arabic display in halalas',()=>{
 const context=vm.createContext({Intl});
 vm.runInContext(read('shared-ui.js'),context);
 const money=vm.runInContext('formatCustomerMoney',context);
 const legacy=n=>new Intl.NumberFormat('ar-SA',{minimumFractionDigits:2,maximumFractionDigits:2}).format(n/100)+' ر.س';
 for(const n of [0,1,99,100,550,1495,100000,-50])assert.equal(money(n),legacy(n));
 assert.match(read('shop.js'),/const money = formatCustomerMoney;/);
 assert.doesNotMatch(read('status.js'),/const money\s*=/);
 assert.match(read('status.js'),/formatCustomerMoney\(o\.total\)/);
 assert.match(read('admin.js'),/\.toFixed\(2\)/);
});
