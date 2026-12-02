const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const read=name=>fs.readFileSync(path.join(__dirname,'../app/static',name),'utf8');
test('settings controller loads without DOM or network side effects',()=>{
 const ctx=vm.createContext({});
 vm.runInContext(read('admin-settings.js'),ctx);
 for(const name of ['drawConfig','previewStorefrontCopy','saveSettings'])assert.equal(vm.runInContext('typeof '+name,ctx),'function');
});
test('settings controller loads once before admin startup and owns its functions',()=>{
 const html=read('admin.html'),src='/static/admin-settings.js';
 assert.equal(html.split(src).length-1,1);
 assert.ok(html.indexOf('/static/admin-helpers.js')<html.indexOf(src));
 assert.ok(html.indexOf(src)<html.indexOf('/static/admin.js'));
 assert.ok(html.includes('src="'+src+'?v=3" defer'));
 for(const name of ['drawConfig','previewStorefrontCopy','saveSettings']){
  const re=new RegExp('function '+name+'\\s*\\(');
  assert.match(read('admin-settings.js'),re);
  assert.doesNotMatch(read('admin.js'),re);
 }
});
test('settings save requires launch confirmation and suppresses overlapping submissions',async()=>{
 const nodes=new Map(),calls=[],messages=[];
 const $=id=>{if(!nodes.has(id))nodes.set(id,{value:'',checked:false,disabled:false,textContent:''});return nodes.get(id)};
 let release;
 const ctx=vm.createContext({$,document:{querySelectorAll:()=>[]},confirm:()=>false,toHalalas:()=>5000,editState:{settings:true},call:async(...args)=>{calls.push(args);await new Promise(resolve=>release=resolve)},message:(...args)=>messages.push(args),refreshAfterSave:async()=>{}});
 vm.runInContext(read('admin-settings.js'),ctx);
 $('cfg-shop_active').checked=true;
 await vm.runInContext('saveSettings()',ctx);
 assert.equal(calls.length,0);
 ctx.confirm=()=>true;
 $('cfg-storefront_hero_photo_mode').value='none';
 $('cfg-storefront_journey_title').value=' رحلة التجهيز ';
 $('cfg-storefront_journey_steps').value='اختيار\nتجهيز';
 $('cfg-storefront_journey_enabled').checked=true;
 const saving=vm.runInContext('saveSettings()',ctx);
 await vm.runInContext('saveSettings()',ctx);
 assert.equal(calls.length,1);
 assert.equal(calls[0][0],'/api/admin/config');
 assert.equal(calls[0][1],'PUT');
 assert.equal(calls[0][2].minimum_halalas,5000);
 assert.equal(calls[0][2].storefront_hero_photo_mode,'none');
 assert.equal(calls[0][2].shop_active,true);
 assert.equal(calls[0][2].storefront_journey_title,'رحلة التجهيز');
 assert.equal(calls[0][2].storefront_journey_steps,'اختيار\nتجهيز');
 assert.equal(calls[0][2].storefront_journey_enabled,true);
 release();await saving;
 assert.equal(ctx.editState.settings,false);
 assert.equal($('saveSettings').disabled,false);
 assert.equal(messages.length,0);
});
