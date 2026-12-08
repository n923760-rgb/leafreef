const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const ctx=vm.createContext({});
vm.runInContext(fs.readFileSync(path.join(__dirname,'../app/static/shop-catalog.js'),'utf8'),ctx);
test('explicit packages do not advertise a legacy weight',()=>{
 const label=ctx.catalogPackageLabel({weight:100,options:{package_mode:'explicit',variants:[{enabled:true,weight:250,price_halalas:500},{enabled:true,weight:500,price_halalas:900}]}});
 assert.equal(label,'250 جم أو 500 جم');
 assert.equal(ctx.catalogPackageLabel({weight:100,options:{package_mode:'explicit',variants:[{enabled:true,weight:250,price_halalas:500}]}}),'250 جم / عبوة');
});

test('range uses the smallest and largest available sizes', () => {
  const variants = [750, 100, 500, 250].map(weight => ({
    enabled: true, weight, price_halalas: 500, stock: weight === 100 ? 0 : null
  }));
  const product = {options: {package_mode: 'explicit', variants}};
  assert.equal(ctx.catalogPackageLabel(product), 'من 250 جم إلى 750 جم');
  for (const variant of variants) variant.stock = 0;
  assert.equal(ctx.catalogPackageLabel(product), '');
});
