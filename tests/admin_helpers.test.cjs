const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const read=name=>fs.readFileSync(path.join(__dirname,'../app/static',name),'utf8');
test('admin helpers can load without DOM or network and retain input and report behavior',()=>{
 const c=vm.createContext({});
 vm.runInContext(read('shared-ui.js'),c);
 vm.runInContext(read('admin-helpers.js'),c);
 const run=code=>vm.runInContext(code,c);
 assert.equal(run("toHalalas('12.05',true)"),1205);
 assert.equal(run("weightValue('1.125','كجم')"),1125);
 assert.throws(()=>run("weightValue('0','جم')"));
 assert.equal(run("formatWeight(1500,'جم')"),'1.5 كجم');
 assert.equal(run("preparationSummary([]).orderCount"),0);
 assert.equal(run("preparationCopyText({rows:[],invalid:0})"),'');
 assert.match(run("productPreviewMarkup({name:'<img>',category:'x',weight:150,unit:'جم',price:'5'})"),/&lt;img&gt;/);
});
test('inventory status follows package mode and ignores disabled variants',()=>{
 const c=vm.createContext({});
 vm.runInContext(read('shared-ui.js'),c);
 vm.runInContext(read('admin-helpers.js'),c);
 const run=code=>vm.runInContext(code,c);
 assert.deepEqual(JSON.parse(JSON.stringify(run("inventoryStatus({options:{package_mode:'explicit',stock:0,variants:[{name:'عبوة صغيرة',enabled:true,stock:8},{name:'عبوة معطلة',enabled:false,stock:1}]}})"))),[]);
 assert.deepEqual(JSON.parse(JSON.stringify(run("inventoryStatus({options:{package_mode:'explicit',stock:0,variants:[{name:'عبوة صغيرة',enabled:true,stock:3}]}})"))),[{name:'عبوة صغيرة',stock:3,empty:false}]);
 assert.deepEqual(JSON.parse(JSON.stringify(run("inventoryStatus({options:{package_mode:'standard',stock:2,variants:[]}})"))),[{name:'العبوة الأساسية',stock:2,empty:false}]);
});
test('admin loads helpers exactly once before startup and keeps one declaration',()=>{
 const html=read('admin.html');
 const helper='/static/admin-helpers.js';
 assert.equal(html.split(helper).length-1,1);
 assert.ok(html.indexOf('/static/shared-ui.js')<html.indexOf(helper));
 assert.ok(html.indexOf(helper)<html.indexOf('/static/admin.js'));
 assert.match(html,/src="\/static\/admin-helpers\.js\?v=1" defer/);
 for(const name of ['toHalalas','weightValue','formatWeight','preparationSummary','validationMessage']){
  const re=new RegExp('function '+name+'\\s*\\(');
  assert.match(read('admin-helpers.js'),re);
  assert.doesNotMatch(read('admin.js'),re);
 }
});
