const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../app/static/section-layout.js'),'utf8');
test('section layout moves only optional sections and restores default order',()=>{
 const ids=['hero','storeBanners','storePromo','catalogStart','productsGrid','preparationJourney','footer'];
 const parent={insertBefore(node,anchor){ids.splice(ids.indexOf(node.id),1);ids.splice(ids.indexOf(anchor.id),0,node.id);}};
 const nodes=Object.fromEntries(ids.map(id=>[id,{id,parentNode:parent}]));
 const context=vm.createContext({document:{getElementById:id=>nodes[id]}});
 vm.runInContext(source,context);
 vm.runInContext("applySectionLayout(['storePromo','storeBanners','preparationJourney'])",context);
 assert.deepEqual(ids,['hero','storePromo','storeBanners','catalogStart','productsGrid','preparationJourney','footer']);
 vm.runInContext("applySectionLayout(['productsGrid','storePromo','storeBanners'])",context);
 assert.deepEqual(ids,['hero','storeBanners','storePromo','catalogStart','productsGrid','preparationJourney','footer']);
});
