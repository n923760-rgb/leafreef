const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const read=n=>fs.readFileSync(path.join(__dirname,'..','app','static',n),'utf8');
test('final design: official logo, logo colors, slot card under hero',()=>{
  const html=read('index.html'),css=read('storefront.css');
  assert.match(html,/leafreef-logo\.png/);assert.match(html,/leafreef-favicon\.png/);
  assert.ok(html.indexOf('landingHero')<html.indexOf('deliverySlotCard'));
  assert.ok(html.indexOf('deliverySlotCard')<html.indexOf('id="search"'));
  assert.match(css,/--green:#3d6d45/);assert.match(css,/--orange:#f1852b/);
  assert.match(css,/\.toast\{bottom:auto;top:/);
  assert.match(read('design-final.js'),/delivery-options/);
});
test('boxes: ready boxes first, one-time separated from subscription',()=>{
  const html=read('boxes.html');
  assert.ok(html.indexOf('البوكسات الجاهزة')<html.indexOf('ابنِ بوكسك'));
  assert.ok(html.indexOf('طلب مرة واحدة')<html.indexOf('اشتراك أسبوعي'));
  assert.match(read('boxes.js'),/planSummary/);
});
