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
test('boxes page copy adapts to the configured box instead of promising missing features',()=>{
  const html=read('boxes.html');
  assert.doesNotMatch(html,/بوكس يومي أو أسبوعي أو شهري/);
  assert.doesNotMatch(html,/تختار المكونات المطلوبة لكل بوكس/);
  assert.doesNotMatch(html,/بمكونات تختارها/);
  assert.match(html,/id="choicesTitle"/);
  assert.match(html,/id="builderNote"/);
  assert.match(html,/id="subsCadenceBadge"/);
  assert.match(html,/id="infoCadenceText"/);
  assert.match(html,/id="infoChoicesText"/);
  assert.match(html,/id="infoDeliveryText"/);
  assert.doesNotMatch(html,/مثال توضيحي/);
  assert.match(html,/id="crateMiniSlots"/);
  const js=read('boxes.js');
  assert.doesNotMatch(js,/\$\('builderTitle'\)\.textContent\s*=\s*offers\.headline/);
  assert.doesNotMatch(js,/\$\('subsIntro'\)\.textContent\s*=\s*offers\.description/);
  assert.match(js,/٢ · حدد مدينة التوصيل/);
});
test('home subscription prompt reflects included delivery',()=>{
  const js=read('landing.js');
  assert.match(js,/plan\.delivery_included\?'اختر المدينة للتأكد من التغطية\.':'اختر المدينة لمعرفة تكلفة البوكس مع التوصيل\.'/);
});
test('product page hides empty preparation section and centers photo fallback',()=>{
  const css=read('design-system.css');
  assert.match(css,/body\.productPage \.productChoices\[hidden\] \{ display: none !important; \}/);
  assert.match(css,/body\.productPage \.productGallery:has\(\.productEmoji\)/);
  assert.match(css,/body\.productPage \.productGallery \.productPhoto\.productEmoji/);
  const js=read('product.js');
  assert.match(js,/fallback\.setAttribute\('aria-hidden', 'true'\)/);
});
test('mobile inner pages expose header navigation and hide city chip',()=>{
  const css=read('design-system.css');
  assert.match(css,/body:not\(\.storePage\) \.cHeader \.cNav \{/);
  assert.match(css,/body:not\(\.storePage\) \.cHeader \.headerArea \{ display: none; \}/);
});
test('boxes sticky bar waits for scroll and offers fallback uses box icon',()=>{
  const js=read('boxes.js');
  assert.match(js,/const syncSticky = \(\) => \{/);
  assert.match(js,/actions\.getBoundingClientRect\(\)\.bottom > 0/);
  assert.match(read('offers.js'),/el\('span', 'offerLetter', '📦'\)/);
});
test('optional preparation can be deselected and related cards show pack weight',()=>{
  const js=read('product.js');
  assert.match(js,/selectedPreparation === prep\.id \? '' : prep\.id/);
  assert.match(js,/card\.append\(el\('span', 'weightLabel', weights\.join\(' \/ '\)\)\)/);
});
test('customer numbers use Arabic digits and decimal separator consistently',()=>{
  assert.match(read('boxes.js'),/\.replace\('\.', '٫'\)/);
  assert.match(read('landing.js'),/const arDigits = value =>/);
  assert.match(read('landing.js'),/عدد التوصيلات: '\+arDigits\(plan\.deliveries\)/);
  const css=read('design-system.css');
  assert.match(css,/body\.searchPage \.categoryStatus \{/);
  assert.match(css,/body\.subsPage \.siteFooter \.footerLinks,/);
});
test('product quantity is labelled and static pages show a skeleton loader',()=>{
  const js=read('product.js');
  assert.match(js,/productQtyLabel', 'الكمية'/);
  assert.match(js,/qty\.textContent = arabicDigits\(quantity\)/);
  const html=read('page.html');
  assert.match(html,/pageSkeleton/);
  const css=read('design-system.css');
  assert.match(css,/@keyframes lrSkeleton/);
  assert.match(css,/prefers-reduced-motion: reduce/);
});
test('bottom navigation has clear active state and accessible cart label',()=>{
  const html=read('index.html');
  assert.match(html,/modernBottomNav/);
  assert.match(html,/M20\.5 13\.5 13 21/);
  const js=read('modern4.js');
  assert.match(js,/syncCartLabel/);
  assert.match(js,/السلة فارغة/);
  const css=read('design-system.css');
  assert.match(css,/Bottom bar polish 2026-12-30/);
});
test('bottom navigation omits duplicate contact tab and hero uses editorial redesign',()=>{
  const html=read('index.html');
  const nav=html.slice(html.indexOf('<nav class="modernBottomNav"'), html.indexOf('</nav>', html.indexOf('<nav class="modernBottomNav"')));
  assert.doesNotMatch(nav,/href="\/contact"/);
  assert.doesNotMatch(nav,/تواصل/);
  const css=read('design-system.css');
  assert.match(css,/Hero banner redesign \+ 4-tab bottom nav 2026-12-30/);
  assert.match(css,/grid-template-columns: repeat\(4, minmax\(0, 1fr\)\) !important/);
  assert.match(css,/landingHero\.cHero \{[\s\S]*linear-gradient\(135deg, #123B2A/);
});
