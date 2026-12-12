const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const read=name=>fs.readFileSync(path.join(__dirname,'../app/static',name),'utf8');
test('catalog controllers load without DOM or network side effects',()=>{
 const c=vm.createContext({});
 for(const name of ['shared-ui.js','admin-helpers.js','admin-products.js','admin-categories.js'])vm.runInContext(read(name),c);
 const run=code=>vm.runInContext(code,c);
 assert.equal(run('optionsDirty'),false);
 assert.equal(run('categoryActionsPending.size'),0);
 assert.equal(run("readStock({value:'0'})"),0);
 assert.equal(run("readStock({value:''})"),null);
 assert.throws(()=>run("readStock({value:'-1'})"));
 for(const name of ['loadCats','drawProducts','openProduct','saveProduct','deleteProduct','collectOptions','drawProductPreview','drawCategories','categoryAction','openCategoryEditor','saveCategory'])assert.equal(run('typeof '+name),'function');
});
test('catalog scripts load once before administration startup',()=>{
 const html=read('admin.html');
 for(const [file,version,names] of [['admin-products.js','filter-feedback-1',['drawProducts','saveProduct','collectOptions']],['admin-categories.js','1',['drawCategories','saveCategory']]]){
  const src='/static/'+file;
  assert.equal(html.split(src).length-1,1);
  assert.ok(html.indexOf('/static/admin-helpers.js')<html.indexOf(src));
  assert.ok(html.indexOf(src)<html.indexOf('/static/admin.js'));
  assert.ok(html.includes('src="'+src+'?v='+version+'" defer'));
  for(const name of names){
   const re=new RegExp('function '+name+'\\s*\\(');
   assert.match(read(file),re);
   assert.doesNotMatch(read('admin.js'),re);
  }
 }
});
