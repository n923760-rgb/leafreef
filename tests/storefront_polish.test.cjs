const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const read=name=>fs.readFileSync(path.join(__dirname,'..','app','static',name),'utf8');
test('search input reserves start padding for the clear button and single results stretch',()=>{
  const css=read('design-system.css');
  assert.match(css,/body\.searchPage \.searchInputRow input \{ padding: 0 52px 0 12px; \}/);
  assert.match(css,/body\.categoryPage \.categoryGrid\.is-single,\s*body\.searchPage \.categoryGrid\.is-single \{ grid-template-columns: minmax\(0, 560px\) !important; justify-content: start; \}/);
  assert.doesNotMatch(css,/body\.searchPage \.categoryGrid\.is-single \{ grid-template-columns: repeat\(2/);
});
test('product page shows only owner-authored preparation choices',()=>{
  const js=read('product.js');
  assert.doesNotMatch(js,/بدون تقطيع إضافي/);
  assert.match(js,/التجهيز \(اختياري\)/);
});
test('subscription share accessible name contains the visible label',()=>{
  const js=read('landing.js');
  assert.match(js,/share\.textContent='نسخ رابط البوكس'/);
  assert.match(js,/share\.setAttribute\('aria-label','نسخ رابط البوكس — '\+plan\.name\)/);
});
test('product share accessible name contains the visible label',()=>{
  const js=read('shop.js');
  assert.match(js,/aria-label="نسخ رابط المنتج — \$\{esc\(p\.name\)\}"/);
});
test('boxes page no longer claims delivery is always calculated by city',()=>{
  const html=read('boxes.html');
  assert.match(html,/id="planNote"/);
  assert.doesNotMatch(html,/<span>يُحسب حسب مدينتك<\/span>/);
});
