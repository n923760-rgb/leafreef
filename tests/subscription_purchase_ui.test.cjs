const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const read = name => fs.readFileSync(path.join(__dirname, '../app/static', name), 'utf8');

test('boxes purchase flow quotes server price, shows terms, accepts explicitly', () => {
  const html = read('boxes.html');
  const js = read('boxes.js');
  for (const id of ['purchaseBox', 'purchaseName', 'purchasePhone', 'purchaseAddress',
                    'purchaseAnchor', 'purchaseWindow', 'purchaseMethod',
                    'purchaseDates', 'purchaseQuote', 'purchaseTerms',
                    'purchaseAccepted', 'purchaseAccept']) {
    assert.match(html, new RegExp(`id="${id}"`), id);
  }
  assert.match(js, /\/api\/subscription\/purchase\/quote/);
  assert.match(js, /\/api\/subscription\/purchase\/accept/);
  assert.match(js, /لا يوجد خصم متكرر تلقائي/);
  assert.match(js, /subscription_purchase\?\.enabled/);
  assert.match(js, /customer_url/);
});

test('customer link page manages skip pause resume cancel privately', () => {
  const html = read('subscription.html');
  const js = read('subscription.js');
  assert.match(html, /noindex,nofollow/);
  assert.match(html, /no-referrer/);
  for (const action of ['/skip', '/pause', '/resume', '/cancel']) {
    assert.match(js, new RegExp(action.replace('/', '\\/')));
  }
  assert.match(js, /referrerPolicy: 'no-referrer'/);
});

test('admin can edit policy and rotate or revoke customer link', () => {
  const html = read('admin.html');
  const js = read('subscription-complete-admin.js');
  for (const id of ['subscriptionTermsText', 'subscriptionSkipPolicy',
                    'subscriptionCreditLimit', 'subscriptionTokenRotate',
                    'subscriptionTokenRevoke']) {
    assert.match(html, new RegExp(`id="${id}"`), id);
  }
  assert.match(js, /subscription-complete\/policy/);
  assert.match(js, /token\/rotate/);
  assert.match(js, /token\/revoke/);
});
