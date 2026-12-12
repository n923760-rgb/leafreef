const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const read=name=>fs.readFileSync(path.join(__dirname,'../app/static',name),'utf8');
test('electronic payment review matches open exception states only',()=>{
  const ctx=vm.createContext({});
  vm.runInContext(read('admin-orders.js'),ctx);
  for(const fulfilment_status of ['new','accepted','preparing','delivering','delivered','canceled']){
    for(const payment_status of ['payment_setup_failed','expired','canceled','refunded','paid','test_paid','awaiting_payment','awaiting_transfer','awaiting_confirmation']){
      assert.equal(ctx.electronicPaymentNeedsReview({fulfilment_status,payment_status}),!['delivered','canceled'].includes(fulfilment_status)&&['payment_setup_failed','expired','canceled','refunded'].includes(payment_status));
    }
  }
});
test('review shortcut selects the dedicated order filter',()=>{
  const source=read('admin.js');
  const elements={orderSearch:{value:'old'},orderFilter:{value:'preparing',closest:()=>({open:false})},orderPaymentFilter:{value:'paid'}};
  let panel, draws=0;
  const ctx=vm.createContext({$:id=>elements[id],goPanel:id=>{panel=id;return true;},drawOrders:()=>draws++});
  vm.runInContext(source.slice(source.indexOf('function openOperationShortcut('),source.indexOf(" $('operationSummary')".trim()+".addEventListener")),ctx);
  ctx.openOperationShortcut('electronic-review');
  assert.equal(panel,'orders');
  assert.equal(elements.orderSearch.value,'');
  assert.equal(elements.orderFilter.value,'all');
  assert.equal(elements.orderPaymentFilter.value,'electronic-review');
  assert.equal(draws,1);
  assert.match(read('admin.html'),/option value="electronic-review"/);
});
