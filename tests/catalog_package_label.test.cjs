const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const ctx=vm.createContext({});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../app/static/shop-catalog.js'),'utf8'),ctx);
test('explicit packages do not advertise a legacy weight',()=>{
 const label=ctx.catalogPackageLabel({weight:100,options:{package_mode:'explicit',variants:[{enabled:true,weight:250,price_halalas:500},{enabled:true,weight:500,price_halalas:900}]}});
 assert.equal(label,'أحجام عبوات متعددة');
 assert.equal(ctx.catalogPackageLabel({weight:100,options:{package_mode:'explicit',variants:[{enabled:true,weight:250,price_halalas:500}]}}),'250 جم / عبوة');
});
