const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../app/static/admin-reports.js'),'utf8');
const html=fs.readFileSync(path.join(__dirname,'../app/static/admin.html'),'utf8');
const context=vm.createContext({document:{getElementById:()=>null},money:n=>(Number(n)/100).toFixed(2)});
vm.runInContext(source.slice(0,source.indexOf('async function loadReport')),context);

test('report summaries state definitions and unknown values',()=>{
  const sales=vm.runInContext(`reportSummary('sales',{from:'2026-12-01',to:'2026-12-30',orders:2,revenue_halalas:2750,average_order_halalas:1375,discount_halalas:300,refunded_halalas:250})`,context);
  assert.match(sales,/طلبات مدفوعة مؤكدة: 2/);
  assert.match(sales,/27\.50 ر\.س/);
  const profit=vm.runInContext(`reportSummary('profitability',{from:'2026-12-01',to:'2026-12-30',known_margin_halalas:400,margin_halalas:null,unknown_lines:1})`,context);
  assert.match(profit,/هامش إجمالي: غير معروف/);
});

test('admin page exposes reports, users, logout and untracked filter',()=>{
  for(const id of ['panel-reports','reportKind','reportCsv','adminUserRows','adminLogout','totpStart'])
    assert.match(html,new RegExp(`id="${id}"`));
  assert.match(html,/value="untracked"/);
  assert.match(html,/admin-reports\.js/);
});
