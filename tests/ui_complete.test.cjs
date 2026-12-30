const {test} = require('node:test'), assert = require('node:assert/strict'),
  fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const read = name => fs.readFileSync(path.join(__dirname, '../app/static', name), 'utf8');

test('orders history stores only ref+token, caps, dedupes, forgets', () => {
  const history = require('../app/static/orders-history.js');
  const store = new Map();
  const storage = {getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, v)};
  assert.equal(history.remember('ABCD1234', 'token-12345678', storage, 1000), true);
  assert.equal(history.remember('ABCD1234', 'token-87654321', storage, 2000), true);
  assert.equal(history.remember('bad ref!', 'token-12345678', storage), false);
  let list = history.read(storage);
  assert.equal(list.length, 1);
  assert.deepEqual(Object.keys(list[0]).sort(), ['ref', 'saved_at', 'token']);
  for (let i = 0; i < 15; i++) history.remember('REF' + String(i).padStart(4, '0'), 'token-12345678', storage, i);
  list = history.read(storage);
  assert.equal(list.length, history.LIMIT);
  history.forget(list[0].ref, storage);
  assert.equal(history.read(storage).length, history.LIMIT - 1);
  store.set(history.KEY, 'not json');
  assert.deepEqual(history.read(storage), []);
});

test('customized box cart key round-trips and validates choices', () => {
  const context = vm.createContext({console});
  vm.runInContext('const app={catalog:{products:[],subscription_offers:{plans:[{id:"custom",name:"بوكس",price_halalas:4900,cart_enabled:true,selection:{pick_count:2,choices:[{product_id:"P1",variant_id:"default",modifier_id:"",name:"طماطم"},{product_id:"P2",variant_id:"default",modifier_id:"",name:"ثوم"},{product_id:"P3",variant_id:"default",modifier_id:"",name:"فلفل"}]}}]}},cart:{}};', context);
  vm.runInContext(read('shop-cart-model.js'), context);
  const key = vm.runInContext("boxChoiceKey('custom',[{product_id:'P2'},{product_id:'P1'}])", context);
  assert.equal(key, 'box-custom#P1~default~,P2~default~');
  const resolved = vm.runInContext(`resolveChoice(${JSON.stringify(key)})`, context);
  assert.equal(resolved.product_id, 'box-custom');
  assert.equal(resolved.price_halalas, 4900);
  assert.match(resolved.choice_label, /طماطم/);
  assert.equal(resolved.box_choices.length, 2);
  // Incomplete / duplicate / unavailable selections do not resolve.
  assert.equal(vm.runInContext("resolveChoice('box-custom#P1~default~')", context), null);
  assert.equal(vm.runInContext("resolveChoice('box-custom#P1~default~,P1~default~')", context), null);
  assert.equal(vm.runInContext("resolveChoice('box-custom#P1~default~,PX~default~')", context), null);
  // Repeat order rebuilds the customized key.
  const allocation = vm.runInContext(
    "repeatOrderAllocation([{id:'box-custom',is_box:true,quantity:1,name:'بوكس',box_choices:[{product_id:'P1',variant_id:'default',modifier_id:''},{product_id:'P3',variant_id:'default',modifier_id:''}]}],resolveChoice)",
    context);
  assert.equal(allocation.lines[0].key, 'box-custom#P1~default~,P3~default~');
});

test('admin heavy scripts are lazy, core stays upfront', () => {
  const html = read('admin.html');
  assert.match(html, /<noscript>/);
  for (const heavy of ['subscription-offers-admin', 'subscription-contracts-admin', 'appearance', 'banners', 'coupons', 'notifications']) {
    assert.doesNotMatch(html, new RegExp('/static/' + heavy + '\\.js'), heavy);
  }
  const upfront = [...html.matchAll(/\/static\/([\w-]+)\.js/g)].map(m => m[1]);
  // admin-reports stays upfront: it also wires logout, admin users and
  // TOTP enrollment, which must work before the reports panel opens.
  assert.deepEqual(upfront, ['shared-ui', 'admin-helpers', 'admin-orders', 'admin-products',
    'admin-categories', 'admin-settings', 'admin-lazy', 'admin', 'admin-reports']);
  const {GROUPS} = require('../app/static/admin-lazy.js');
  assert.equal(GROUPS.subscriptions.length, 8);
  assert.equal(GROUPS.settings.length, 4);
});

test('share image is lazy/desktop-only and fees summary line exists', () => {
  assert.doesNotMatch(read('pages.js'), /loading = 'eager'/);
  assert.match(read('pages.js'), /min-width: 761px/);
  assert.doesNotMatch(read('offers.html'), /loading="eager"/);
  assert.match(read('index.html'), /catalogDeliverySummary/);
  assert.match(read('shop.js'), /رسوم التوصيل: /);
  assert.doesNotMatch(read('shop.js'), /كاش/);
});
