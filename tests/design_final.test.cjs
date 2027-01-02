const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const read=n=>fs.readFileSync(path.join(__dirname,'..','app','static',n),'utf8');
test('final design v2: official logo, prototype tokens/fonts, slot card under hero',()=>{
  const html=read('index.html'),css=read('storefront.css');
  assert.match(html,/leafreef-logo\.png/);assert.match(html,/leafreef-favicon\.png/);
  assert.ok(html.indexOf('landingHero')<html.indexOf('deliverySlotCard'));
  assert.ok(html.indexOf('deliverySlotCard')<html.indexOf('id="search"'));
  assert.match(css,/--green:#2e6b45/);assert.match(css,/--green-deep:#1d4a30/);assert.match(css,/--orange:#f07d1a/);
  assert.match(css,/--bg-soft:#f6f9f4/);assert.match(css,/--ink:#12291b/);
  assert.match(css,/ElMessiri-600-arabic\.woff2/);assert.match(css,/IBMPlexSansArabic-400-arabic\.woff2/);
  assert.doesNotMatch(css,/fonts\.googleapis|fonts\.gstatic/);
  assert.match(css,/\.cHeader,\.simpleHeader\{position:sticky;top:10px/);
  assert.match(html,/brandLatin[^>]*>LEAF REEF</);assert.match(html,/heroGlassChip/);
  assert.match(css,/\.toast\{position:fixed;top:calc\(98px/);
  assert.match(read('design-final.js'),/delivery-options/);
});
test('v3 polish: colourful hero crop, slot countdown clear of WhatsApp, compact boxes intro',()=>{
  const css=read('storefront.css'),landing=read('landing.js'),slot=read('design-final.js');
  assert.match(css,/--hero-img-scale:1\.5/);
  assert.match(css,/\.landingMedia img\.heroSlide\{transform:scale\(var\(--hero-img-scale\)\)\}/);
  assert.match(landing,/heroRank/);assert.match(landing,/tomato/);
  assert.match(css,/--slot-wa-clear:62px/);
  assert.match(css,/\.slotCountdown\{[^}]*width:calc\(100% - var\(--slot-wa-clear\)\)/);
  assert.doesNotMatch(slot,/الموعد القادم: '\)/);
  assert.match(css,/\.subsIntroBadges\{flex-wrap:nowrap;overflow-x:auto/);
});
test('boxes: ready boxes first, one-time separated from subscription',()=>{
  const html=read('boxes.html');
  assert.ok(html.indexOf('البوكسات الجاهزة')<html.indexOf('ابنِ بوكسك'));
  assert.ok(html.indexOf('طلب مرة واحدة')<html.indexOf('اشتراك أسبوعي'));
  assert.match(read('boxes.js'),/planSummary/);
});
test('CI fixes: slot card reuses catalog, faint token passes contrast, labels include visible text',()=>{
  const slot=read('design-final.js'),css=read('storefront.css'),html=read('index.html');
  assert.doesNotMatch(slot,/fetch\('\/api\/catalog'/);
  assert.match(css,/--faint:#5f7263/);
  assert.match(html,/aria-label="ليف ريف LEAF REEF الرئيسية"/);
  assert.doesNotMatch(html,/id="openCart"[^>]*aria-label/);
});
