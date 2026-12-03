const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../app/static/appearance.js'),'utf8');
test('appearance draft saves serialize requests, retain unsaved controls and release on error',async()=>{
  const elements=new Map(),calls=[];let revision=0,fail=false,release;
  const node=id=>{
    if(!elements.has(id))elements.set(id,{value:'',checked:false,hidden:true,files:[],dataset:{},classList:{toggle(){}},addEventListener(){},removeAttribute(){},getAttribute(){return null;},replaceChildren(){},append(){}});
    return elements.get(id);
  };
  node('appearancePreviewDevice').value='mobile';
  let state={revision:'r0',hero:{}};
  const call=async(url,method,payload)=>{
    calls.push({url,method,payload});
    if(!method)return state;
    if(fail)throw Error('conflict');
    if(release)await new Promise(resolve=>{release.resolve=resolve;});
    state={revision:'r'+(++revision),hero:{...state.hero,...payload}};return state;
  };
  vm.runInNewContext(source,{document:{getElementById:node,createElement:()=>({})},window:{addEventListener(){}},call,confirm:()=>true});
  await node('appearanceRefresh').onclick();
  node('appearancePalette').value='olive';node('appearanceReading').value='large';
  release={};const pending=node('appearancePaletteSave').onclick();
  assert.equal(node('appearanceFields').disabled,true);
  await node('appearanceReadingSave').onclick();assert.equal(calls.length,2);
  release.resolve();await pending;release=null;
  assert.equal(node('appearanceReading').value,'large');
  assert.equal(node('appearanceFields').disabled,false);
  await node('appearanceReadingSave').onclick();assert.match(calls.at(-1).url,/reading\?revision=r1$/);
  fail=true;await node('appearancePaletteSave').onclick();
  assert.equal(node('appearanceStatus').textContent,'conflict');assert.equal(node('appearanceFields').disabled,false);
});

test('draft preview falls back to the other hero image when preferred device has no image',async()=>{
  const elements=new Map();
  const node=id=>{
    if(!elements.has(id))elements.set(id,{value:'',checked:false,hidden:true,files:[],dataset:{},classList:{toggle(){}},addEventListener(){},removeAttribute(name){delete this[name];},getAttribute(name){return this[name]??null;},replaceChildren(){},append(){}});
    return elements.get(id);
  };
  node('appearancePreviewDevice').value='mobile';
  const desktop='/media/'+'a'.repeat(32)+'.webp';
  vm.runInNewContext(source,{document:{getElementById:node,createElement:()=>({})},window:{addEventListener(){}},call:async()=>({revision:'r0',hero:{desktop}}),confirm:()=>true});
  await node('appearanceRefresh').onclick();
  assert.equal(node('appearanceDraftImage').hidden,false);
  assert.equal(node('appearanceDraftImage').src,desktop);
});
