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
test('both pages load the single shared escape declaration before dependent scripts',()=>{
 for(const [page,entry] of [['index.html','shop.js'],['admin.html','admin.js']]){
  const html=read(page);
  assert.equal((html.match(/src="\/static\/shared-ui\.js\?v=1"/g)||[]).length,1);
  assert.ok(html.indexOf('/static/shared-ui.js')<html.indexOf('/static/'+entry));
  assert.match(html,/src="\/static\/shared-ui\.js\?v=1" defer/);
  assert.doesNotMatch(read(entry),/\bconst\s+esc\s*=/);
 }
});
