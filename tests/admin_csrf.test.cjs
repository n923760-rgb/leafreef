'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const adminSource = fs.readFileSync(path.join(__dirname, '../app/static/admin.js'), 'utf8');
const authSource = adminSource.slice(adminSource.indexOf('let csrfToken='), adminSource.indexOf('async function reload()'));
const token = 'a'.repeat(64);
const rejected = {status:403, headers:{get:name=>name==='X-Leafreef-CSRF-Error'?'token-required':null}};
const forbidden = {status:403, headers:{get:()=>null}};

function clientWith(fetch) {
  let now = 1000;
  const context = vm.createContext({fetch, Date:{now:()=>now}});
  vm.runInContext(authSource, context);
  return {context, run:source=>vm.runInContext(source, context), advance:ms=>{now+=ms;}};
}
function credential(value=token) {
  return {ok:true, json:async()=>({token:value, expires_in:300})};
}

test('refreshes proactively after the token lifetime passes', async () => {
  let issued = 0;
  const client = clientWith(async () => credential(++issued===1 ? token : 'b'.repeat(64)));
  assert.equal(await client.run('ensureCsrfToken()'), token);
  client.advance(10000);
  assert.equal(await client.run('ensureCsrfToken()'), token);
  client.advance(310000);
  assert.equal(await client.run('ensureCsrfToken()'), 'b'.repeat(64));
  assert.equal(issued, 2);
});

test('retries a pre-handler token rejection at most once', async () => {
  let fetches = 0, sends = 0;
  const client = clientWith(async () => {fetches++; return credential();});
  client.context.send = async () => {sends++; return rejected;};
  assert.equal(await client.run('csrfRetry(send)'), rejected);
  assert.equal(fetches, 1);
  assert.equal(sends, 2);
});

test('a general forbidden response and failed refresh never replay a mutation', async () => {
  let fetches = 0, sends = 0;
  const client = clientWith(async () => {fetches++; return {ok:false};});
  client.context.send = async () => {sends++; return forbidden;};
  assert.equal(await client.run('csrfRetry(send)'), forbidden);
  assert.equal(fetches, 0);
  assert.equal(sends, 1);
  client.context.send = async () => {sends++; return rejected;};
  assert.equal(await client.run('csrfRetry(send)'), rejected);
  assert.equal(fetches, 1);
  assert.equal(sends, 2);
});


test('shared admin transport sends JSON and multipart with scoped CSRF and no manual multipart boundary',async()=>{
  const sent=[];
  const client=clientWith(async (url,options)=>{if(url==='/api/admin/csrf')return credential();sent.push({url,options});return {ok:true};});
  client.context.FormData=class FormData{};
  await client.run("adminFetch('/api/admin/example','PUT',{enabled:true})");
  assert.equal(sent[0].options.headers['Content-Type'],'application/json');
  assert.equal(sent[0].options.headers['X-CSRF-Token'],token);
  assert.equal(sent[0].options.body,'{\"enabled\":true}');
  await client.run("globalThis.form=new FormData();adminFetch('/api/admin/example/image','POST',form)");
  assert.equal(sent[1].options.body,client.context.form);
  assert.equal(sent[1].options.headers['Content-Type'],undefined);
  assert.equal(sent[1].options.headers['X-CSRF-Token'],token);
  await client.run("adminFetch('/api/admin/example')");
  assert.equal(sent[2].options.headers['X-CSRF-Token'],undefined);
  assert.equal(sent[2].options.cache,'no-store');
});
