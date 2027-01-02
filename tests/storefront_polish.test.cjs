const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const read=name=>fs.readFileSync(path.join(__dirname,'..','app','static',name),'utf8');
test('search input reserves start padding for the clear button and single results stretch',()=>{
  const css=read('storefront.css');
  assert.match(css,/body\.searchPage \.searchInputRow input\{padding-inline-end:52px\}/);
  assert.match(css,/\.categoryGrid\.is-single\{grid-template-columns:minmax\(0,560px\);justify-content:start\}/);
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
  const css=read('storefront.css');
  assert.match(css,/\.productChoices\[hidden\]\{display:none\}/);
  assert.match(css,/\.productGallery:has\(\.productEmoji\)/);
  assert.match(css,/\.productGallery \.productPhoto\.productEmoji/);
  const js=read('product.js');
  assert.match(js,/fallback\.setAttribute\('aria-hidden', 'true'\)/);
});
test('mobile inner pages use the bottom navigation instead of header links',()=>{
  const css=read('storefront.css');
  assert.match(css,/\.cNav,\.headerArea,\.headerContact,\.kitchenHeaderSearch\{display:none\}/);
  assert.match(css,/\.modernBottomNav\{position:fixed/);
  for(const page of ['boxes.html','category.html','product.html','search.html','offers.html','page.html','status.html']){
    assert.match(read(page),/modernBottomNav/);
  }
});
test('boxes sticky bar waits for scroll and offers fallback uses box icon',()=>{
  const js=read('boxes.js');
  assert.match(js,/const syncSticky = \(\) => \{/);
  assert.match(js,/actions\.getBoundingClientRect\(\)\.bottom > 0/);
  assert.match(read('offers.js'),/offerLetter', Array\.from\(String\(plan\.name/);
  assert.doesNotMatch(read('offers.js'),/📦/);
  assert.doesNotMatch(read('product.js'),/product\.emoji/);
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
  const css=read('storefront.css');
  assert.match(css,/\.categoryStatus\{/);
  assert.match(css,/\.footerLinks\{/);
});
test('catalog skeletons live inside the loading panel and hide result heading while busy',()=>{
  const html=read('index.html'),css=read('storefront.css');
  const loadStart=html.indexOf('id="catalogLoad"');
  const loadEnd=html.indexOf('</div>', html.indexOf('id="retryCatalog"'));
  const loader=html.slice(loadStart, loadEnd+6);
  assert.match(loader,/productSkeleton/);
  const grid=html.slice(html.indexOf('id="productsGrid"'), html.indexOf('</div>', html.indexOf('id="productsGrid"')));
  assert.doesNotMatch(grid,/productSkeleton/);
  assert.match(css,/body:has\(#productsGrid\[aria-busy="true"\]\) \.simpleResults\{visibility:hidden\}/);
});
test('product quantity is labelled and static pages show a skeleton loader',()=>{
  const js=read('product.js');
  assert.match(js,/productQtyLabel', 'الكمية'/);
  assert.match(js,/qty\.textContent = arabicDigits\(quantity\)/);
  const html=read('page.html');
  assert.match(html,/pageSkeleton/);
  const css=read('storefront.css');
  assert.match(css,/@keyframes lrSkeleton\{0%,100%\{opacity:1\}50%\{opacity:\.55\}\}/);
  assert.match(css,/prefers-reduced-motion:reduce/);
});
test('bottom navigation has clear active state and accessible cart label',()=>{
  const html=read('index.html');
  assert.match(html,/modernBottomNav/);
  assert.match(html,/href="\/boxes"/);
  const js=read('modern4.js');
  assert.match(js,/syncCartLabel/);
  assert.match(js,/السلة فارغة/);
  const css=read('storefront.css');
  assert.match(css,/\.modernBottomNav a\.is-active\{color:var\(--green\)\}/);
});
test('bottom navigation omits duplicate contact tab and hero stays compact',()=>{
  const html=read('index.html');
  const nav=html.slice(html.indexOf('<nav class="modernBottomNav"'), html.indexOf('</nav>', html.indexOf('<nav class="modernBottomNav"')));
  assert.doesNotMatch(nav,/href="\/contact"/);
  assert.doesNotMatch(nav,/تواصل/);
  const css=read('storefront.css');
  assert.match(css,/mobile-first redesign/);
  assert.match(css,/grid-template-columns:repeat\(4,minmax\(0,1fr\)\)/);
  assert.match(css,/\.landingHero\{[^}]*linear-gradient\(135deg,var\(--green\),var\(--green-deep\)\)/);
});

test('mobile fold contract keeps product add action visible and home compact',()=>{
  const css=read('storefront.css');
  assert.match(css,/\.productInfo > \.productBuyRow\{order:5/);
  assert.match(css,/\.productInfo > #productPreparations\{order:7/);
  assert.match(css,/\.productGallery\{aspect-ratio:16\/10\}/);
  assert.match(css,/\.subscriptionBanner\{padding:5px 12px;margin:4px 0;min-height:44px/);
  assert.match(css,/\.catalogDelivery summary\{min-height:44px;padding:6px 0;font-size:13px/);
  const js=read('shop.js');
  assert.doesNotMatch(js,/guardFloatingContact|queueContactGuard|contact-collision|elementsFromPoint/);
  assert.match(css,/body\.cart-open \.floatingContact\{visibility:hidden;pointer-events:none\}/);
  assert.match(css,/\.floatingContact\{[^}]*bottom:calc\(var\(--nav-h\) \+ 16px \+ env\(safe-area-inset-bottom\)\)/);
  assert.match(css,/body\.has-basket-bar \.floatingContact\{bottom:calc\(var\(--nav-h\) \+ 96px/);
  assert.match(js,/classList\.toggle\('has-basket-bar'/);
  assert.match(css,/@media\(hover:hover\) and \(pointer:fine\)/);
  assert.match(js,/setAttribute\('fetchpriority','high'\)/);
  assert.match(read('category.js'),/firstImage\.setAttribute\('fetchpriority', 'high'\)/);
  assert.match(read('search.js'),/firstImage\.setAttribute\('fetchpriority', 'high'\)/);
  assert.match(read('product.js'),/className === 'productPhoto'[^\n]*fetchpriority/);
  assert.doesNotMatch(css,/contact-collision/);
  assert.match(css,/\.productSkeleton span\{order:0;aspect-ratio:16\/10/);
  assert.match(css,/#categoryMain,#boxMain,#productMain\{min-height:calc\(100vh - 40px\)\}/);
  assert.match(css,/body:not\(\.hasBuilder\) \.subsInfo\{display:none\}/);
  assert.match(js,/رسوم التوصيل: من/);
});
