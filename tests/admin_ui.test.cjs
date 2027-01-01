const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const s=fs.readFileSync(path.join(__dirname,'../app/static/shared-ui.js'),'utf8')+'\n'+fs.readFileSync(path.join(__dirname,'../app/static/admin-helpers.js'),'utf8')+'\n'+fs.readFileSync(path.join(__dirname,'../app/static/admin.js'),'utf8');
const ordersSource=fs.readFileSync(path.join(__dirname,'../app/static/admin-orders.js'),'utf8');
const productsSource=fs.readFileSync(path.join(__dirname,'../app/static/admin-products.js'),'utf8');
const categoriesSource=fs.readFileSync(path.join(__dirname,'../app/static/admin-categories.js'),'utf8');
const settingsSource=fs.readFileSync(path.join(__dirname,'../app/static/admin-settings.js'),'utf8');
const c=vm.createContext({document:{getElementById(){}}});
vm.runInContext(s.slice(0,s.indexOf('let data,editingId=null;')),c);
test('untracked stock and disabled options do not trigger low inventory',()=>{assert.equal(vm.runInContext("inventoryStatus({options:{stock:null,variants:[{name:'خيار',stock:0,enabled:false}]}}).length",c),0);});
test('tracked zero and low variants are reported independently',()=>{assert.equal(vm.runInContext("inventoryStatus({options:{stock:0,variants:[{name:'كبيرة',stock:5,enabled:true},{name:'عالية',stock:6,enabled:true}]}}).length",c),2);assert.equal(vm.runInContext("inventoryStatus({options:{stock:0}})[0].empty",c),true);});
test('unsaved product preview escapes user text and image attributes',()=>{const out=vm.runInContext(`productPreviewMarkup({name:'<script>x</script>',description:'<img onerror=x>',category:'قسم',weight:150,unit:'جم',price:'5.00',image:'x" onerror="alert(1)'})`,c);assert.match(out,/&lt;script&gt;/);assert.match(out,/&lt;img onerror=x&gt;/);assert.doesNotMatch(out,/<script|src="x" onerror=/);assert.match(out,/5.00 ر.س/);});
test('transfer list is compact text with edit control and escaped content',()=>{const start=s.indexOf('function transferAccountMarkup('),end=s.indexOf('function drawTransferAccounts()',start);vm.runInContext(s.slice(start,end),c);const out=vm.runInContext(`transferAccountMarkup({id:'a',name:'<img>',owner:'المستفيد',reference:'0500000000',enabled:false})`,c);assert.match(out,/editTransferAccount/);assert.match(out,/&lt;img&gt;/);assert.doesNotMatch(out,/<input|<form/);});
test('settings use one shared account editor without repeated inline forms',()=>{const html=fs.readFileSync(path.join(__dirname,'../app/static/admin.html'),'utf8');for(const id of ['accountName','accountOwner','accountReference','transferAccountEditor','transferAccountForm'])assert.equal((html.match(new RegExp('id="'+id+'"','g'))||[]).length,1);assert.doesNotMatch(html,/cfg-bank_name|cfg-bank_iban|accountKind/);});
test('preparation report groups matching snapshots and excludes closed orders',()=>{c.orders=[{fulfilment_status:'accepted',items_json:JSON.stringify([{id:'onion',name:'بصل',weight:150,unit:'جم',quantity:2}])},{fulfilment_status:'preparing',items_json:JSON.stringify([{id:'onion',name:'بصل',weight:150,unit:'جم',quantity:3},{id:'onion',name:'بصل',weight:500,unit:'جم',quantity:1,variant_id:'large',modifiers:[{id:'sliced',name:'شرائح'}]}])},{fulfilment_status:'canceled',items_json:JSON.stringify([{id:'onion',name:'بصل',weight:150,quantity:99}])}];const out=vm.runInContext('preparationSummary(orders)',c);assert.equal(out.orderCount,2);assert.equal(out.rows.length,2);assert.equal(out.rows[0].quantity,5);assert.equal(out.rows[1].modifiers,'شرائح');});
test('preparation report flags malformed records and keeps preparation choices separate',()=>{c.orders=[{fulfilment_status:'accepted',items_json:'broken'},{fulfilment_status:'preparing',items_json:JSON.stringify([{id:'x',name:'صنف',weight:150,unit:'جم',quantity:1},{id:'x',name:'صنف',weight:150,unit:'جم',quantity:2,modifiers:[{id:'cut',name:'مكعبات'}]},{name:'خطأ',quantity:0}])}];const out=vm.runInContext('preparationSummary(orders)',c);assert.equal(out.rows.length,2);assert.equal(out.invalid,2);});
test('review flags only open unpaid or unresolved orders at the due time',()=>{assert.equal(vm.runInContext("orderNeedsReview({fulfilment_status:'new',payment_status:'awaiting_transfer',review_due_at:'2026-11-01T10:00:00Z'},Date.parse('2026-11-01T10:00:00Z'))",c),true);for(const state of ['paid','test_paid']){c.state=state;assert.equal(vm.runInContext("orderNeedsReview({fulfilment_status:'new',payment_status:state,review_due_at:'2026-01-01'})",c),false);}assert.equal(vm.runInContext("orderNeedsReview({fulfilment_status:'delivered',payment_status:'payment_setup_failed'})",c),false);assert.equal(vm.runInContext("orderNeedsReview({fulfilment_status:'new',payment_status:'awaiting_payment',review_due_at:null})",c),false);assert.equal(vm.runInContext("orderNeedsReview({fulfilment_status:'accepted',payment_status:'expired'})",c),true);});
test('discard confirmation is only requested for dirty edits',()=>{assert.equal(vm.runInContext('canDiscardChanges(false,()=>{throw Error()})',c),true);assert.equal(vm.runInContext('canDiscardChanges(true,()=>false)',c),false);assert.equal(vm.runInContext('canDiscardChanges(true,()=>true)',c),true);});
test('editor retains dirty data on rejected discard and refuses close while saving',()=>{let closed=0;const nodes={save:{disabled:false},editor:{close(){closed++}}};const ctx=vm.createContext({$:id=>nodes[id],editState:{product:true},confirm:()=>false});const start=s.indexOf('function attemptCloseEditor('),end=s.indexOf("$('closeProductEditor').onclick",start);vm.runInContext('const canDiscardChanges='+vm.runInContext('canDiscardChanges.toString()',c)+';'+s.slice(start,end),ctx);vm.runInContext("attemptCloseEditor('editor','product','save')",ctx);assert.equal(closed,0);nodes.save.disabled=true;ctx.confirm=()=>true;vm.runInContext("attemptCloseEditor('editor','product','save')",ctx);assert.equal(closed,0);nodes.save.disabled=false;vm.runInContext("attemptCloseEditor('editor','product','save')",ctx);assert.equal(closed,1);});
test('successful save followed by failed refresh reports saved data clearly',async()=>{const messages=[];const ctx=vm.createContext({reload:async()=>{throw Error('offline')},message:(...args)=>messages.push(args)});const start=s.indexOf('async function refreshAfterSave('),end=s.indexOf('function attemptCloseEditor(',start);vm.runInContext(s.slice(start,end),ctx);await vm.runInContext("refreshAfterSave('حُفظ المنتج')",ctx);assert.match(messages[0][0],/حُفظ المنتج، لكن تعذر تحديث العرض/);});
test('product addition and editing use one editor with no legacy add form',()=>{const html=fs.readFileSync(path.join(__dirname,'../app/static/admin.html'),'utf8');assert.equal((html.match(/id="productEditor"/g)||[]).length,1);assert.doesNotMatch(html,/id="addProductName"|id="newProductSection"|id="addProductButton"/);});
test('failed image upload resumes existing draft and activates only after successful upload',async()=>{const calls=[],nodes=new Map();let fail=true;const $=id=>{if(!nodes.has(id))nodes.set(id,{textContent:'',hidden:false,files:[{type:'image/png',size:10}],classList:{},close(){}});return nodes.get(id);};const context=vm.createContext({$,crypto:require('node:crypto').webcrypto,Uint8Array,FormData:class{append(){}},detailsBody:()=>({name:'منتج',cat:'c',weight:150,price_halalas:500,enabled:true}),call:async(url,method,body)=>{calls.push({url,method,body});return {id:'NEW-1'};},adminFetch:async(url,method,body)=>{assert.equal(url,'/api/admin/products/NEW-1/image');assert.equal(method,'POST');assert.ok(body);if(fail)throw Error();return {ok:true,json:async()=>({})}},editState:{product:true},refreshAfterSave:async()=>{}});vm.runInContext('let editingId=null,productCreationKey=null,createdInEditor=false,optionsDirty=false,optionsRevision=0;'+productsSource.slice(productsSource.indexOf('async function saveProduct(){'),productsSource.indexOf('async function deleteProduct(')),context);await assert.rejects(vm.runInContext('saveProduct()',context),/حُفظت بيانات المنتج/);assert.equal(calls.filter(c=>c.method==='POST').length,1);assert.equal(calls.some(c=>c.body?.enabled===true),false);fail=false;await vm.runInContext('saveProduct()',context);assert.equal(calls.filter(c=>c.method==='POST').length,1);assert.equal(calls.at(-1).body.enabled,true);});
test('validation errors identify fields without exposing submitted data',()=>{c.errors=[{loc:['body','reference'],input:'private-value'},{loc:['body','options','variants',0,'stock'],input:999}];const message=vm.runInContext('validationMessage(errors)',c);assert.match(message,/الآيبان أو رقم جوال المحفظة/);assert.match(message,/الكمية/);assert.doesNotMatch(message,/private-value|999/);});
test('malformed historical modifiers flag a warning without breaking the report',()=>{c.orders=[{fulfilment_status:'accepted',items_json:JSON.stringify([{id:'x',name:'صنف',weight:150,quantity:1,modifiers:[null]}])}];assert.equal(vm.runInContext('preparationSummary(orders).invalid',c),1);});
test('categories display compact escaped summaries and exclude archived products from counts',()=>{vm.runInContext(categoriesSource.slice(categoriesSource.indexOf('const categoryActionsPending='),categoriesSource.indexOf('function drawCategories()')),c);const out=vm.runInContext(`categoryMarkup({id:'cat',name:'<img>',enabled:0,sort:3},[{cat:'cat'},{cat:'cat',archived:1},{cat:'other'}])`,c);assert.match(out,/&lt;img&gt;/);assert.match(out,/1 منتج/);assert.match(out,/مخفي/);assert.doesNotMatch(out,/<input|<form|<img>/);});
function categoryContext(){
 const nodes=new Map(),calls=[];let closed=0;
 const $=id=>{if(!nodes.has(id))nodes.set(id,{value:'',checked:false,disabled:false,textContent:'',focus(){},showModal(){},close(){closed++},scrollIntoView(){},reportValidity(){return true}});return nodes.get(id)};
 const ctx=vm.createContext({$,editState:{category:false},data:{categories:[{id:'c',name:'قسم',sort:40,enabled:1}]},confirm:()=>true,call:async(...args)=>calls.push(args),refreshAfterSave:async()=>{}});
 vm.runInContext(categoriesSource.slice(categoriesSource.indexOf('let editingCategoryId=')),ctx);
 return {ctx,$,calls,closed:()=>closed};
}
test('new category starts hidden after last sort; existing category opens in the same editor',()=>{const {ctx,$}=categoryContext();vm.runInContext('openCategoryEditor()',ctx);assert.equal($('categoryEnabled').checked,false);assert.equal($('categorySort').value,41);vm.runInContext("openCategoryEditor('c')",ctx);assert.equal($('categoryName').value,'قسم');assert.equal($('categoryEnabled').checked,true);assert.equal($('categorySort').value,40);});
test('declining category hide confirmation performs no mutation and retains dirty edits',async()=>{const {ctx,$,calls,closed}=categoryContext();vm.runInContext("openCategoryEditor('c');editState.category=true",ctx);$('categoryEnabled').checked=false;ctx.confirm=()=>false;await vm.runInContext('saveCategory()',ctx);assert.equal(calls.length,0);assert.equal(closed(),0);assert.equal(ctx.editState.category,true);});
test('category save preserves form on failure, rejects double submit and closes after success',async()=>{const {ctx,$,calls,closed}=categoryContext();vm.runInContext('openCategoryEditor();editState.category=true',ctx);$('categoryName').value=' قسم جديد ';ctx.call=async()=>{throw Error('غير متصل')};await vm.runInContext('saveCategory()',ctx);assert.equal($('categoryEditorError').textContent,'غير متصل');assert.equal(closed(),0);assert.equal(ctx.editState.category,true);assert.equal($('saveCategory').disabled,false);let release;ctx.call=async(...args)=>{calls.push(args);await new Promise(resolve=>release=resolve)};const saving=vm.runInContext('saveCategory()',ctx);await vm.runInContext('saveCategory()',ctx);assert.equal(calls.length,1);assert.equal(calls[0][1],'POST');assert.equal(calls[0][2].name,'قسم جديد');assert.equal(calls[0][2].enabled,false);release();await saving;assert.equal(closed(),1);assert.equal(ctx.editState.category,false);});


test('category editor supports emoji and description without changing legacy category fields',async()=>{
 const {ctx,$,calls}=categoryContext();
 ctx.data.categories[0].emoji='🍎';
 ctx.data.categories[0].description='الأقسام الحالية';
 vm.runInContext("openCategoryEditor('c')",ctx);
 assert.equal($('categoryEmoji').value,'🍎');
 assert.equal($('categoryDescription').value,'الأقسام الحالية');
 $('categoryEmoji').value='  🥕  ';
 $('categoryDescription').value='  مقطعات طازجة  ';
 await vm.runInContext('saveCategory()',ctx);
 assert.equal(calls.length,1);
 assert.equal(calls[0][1],'PUT');
 assert.equal(calls[0][2].emoji,'🥕');
 assert.equal(calls[0][2].description,'مقطعات طازجة');
 assert.equal(calls[0][2].name,'قسم');
 assert.equal(calls[0][2].sort,40);
 assert.equal(calls[0][2].enabled,true);
});

test('new category fields default safely and category description is escaped in summary',()=>{
 const {ctx,$}=categoryContext();
 vm.runInContext('openCategoryEditor()',ctx);
 assert.equal($('categoryEmoji').value,'🌿');
 assert.equal($('categoryDescription').value,'');
 const html=vm.runInContext("categoryMarkup({id:'c',name:'قسم',emoji:'<img>',description:'<script>bad</script>',enabled:1,sort:1},[])",c);
 assert.match(html,/&lt;img&gt;/);
 assert.match(html,/&lt;script&gt;bad&lt;\/script&gt;/);
 assert.doesNotMatch(html,/<script|<img>/);
});

function quickEditContext(){
 const nodes=new Map(),messages=[];
 const document={getElementById(id){if(!nodes.has(id))nodes.set(id,{value:id==='productFilter'||id==='categoryFilter'?'all':'',hidden:false,disabled:false,textContent:'',innerHTML:''});return nodes.get(id)},querySelectorAll(){return []}};
 const ctx=vm.createContext({document,data:{products:[{id:'a',name:'أ',price_halalas:500,enabled:false},{id:'b',name:'ب',price_halalas:600,enabled:false}],categories:[]},message:(...v)=>messages.push(v),confirm:()=>true,refreshAfterSave:async()=>{},call:async()=>{}});
 vm.runInContext(s.slice(0,s.indexOf('let data,editingId=null;'))+productsSource.slice(productsSource.indexOf('function trackedProductStock('),productsSource.indexOf('function openProduct(')),ctx);
 // Other tests exercise actual row markup; these use no detached DOM nodes.
 ctx.updateQuickProductRow=()=>{};
 return {ctx,nodes,messages,run:code=>vm.runInContext(code,ctx)};
}
test('quick edits compare numeric prices and keep invalid input as unsaved',()=>{const {run}=quickEditContext();assert.equal(run("quickProductChanged(data.products[0],{price:'5.0',enabled:false})"),false);assert.equal(run("quickProductChanged(data.products[0],{price:'bad',enabled:false})"),true);assert.equal(run("quickProductChanged(data.products[0],{price:'5',enabled:true})"),true);});
test('filtering and refreshed product data preserve distinct unsaved price and availability values',()=>{const {run,nodes}=quickEditContext();run("quickProductDrafts.set('a',{price:'8.50',enabled:true});quickProductDrafts.set('b',{price:'9.00',enabled:false});drawProducts()");assert.match(nodes.get('productsRows').innerHTML,/value="8.50"/);nodes.get('productSearch').value='b';run('drawProducts()');assert.doesNotMatch(nodes.get('productsRows').innerHTML,/value="8.50"/);assert.match(nodes.get('productsRows').innerHTML,/value="9.00"/);assert.equal(nodes.get('quickEditsBanner').hidden,false);run('data.products[0].price_halalas=1000');nodes.get('productSearch').value='';run('drawProducts()');assert.match(nodes.get('productsRows').innerHTML,/value="8.50"/);assert.equal(run('quickProductDrafts.size'),2);});
test('failed quick save keeps the draft and unlocks retry; empty enabled price sends no request',async()=>{const {ctx,run,messages}=quickEditContext();run("quickProductDrafts.set('a',{price:'8.50',enabled:true})");ctx.row={dataset:{pid:'a'}};let calls=0;ctx.call=async()=>{calls++;throw Error('offline')};await run('saveQuickProduct(row)');assert.equal(run('quickProductDrafts.has("a")'),true);assert.equal(run('quickProductSaving.size'),0);assert.equal(messages.at(-1)[0],'offline');run("quickProductDrafts.set('a',{price:'',enabled:true})");await run('saveQuickProduct(row)');assert.equal(calls,1);assert.match(messages.at(-1)[0],/السعر مطلوب/);});
test('saving one product prevents double submit and retains other drafts through refresh',async()=>{const {ctx,run,nodes}=quickEditContext();const calls=[];let release;ctx.call=async(...args)=>{calls.push(args);await new Promise(resolve=>release=resolve)};ctx.refreshAfterSave=async()=>{run('drawProducts()')};ctx.row={dataset:{pid:'a'}};run("quickProductDrafts.set('a',{price:'8.50',enabled:true});quickProductDrafts.set('b',{price:'9.00',enabled:false})");const first=run('saveQuickProduct(row)');await run('saveQuickProduct(row)');assert.equal(calls.length,1);assert.equal(calls[0][2].price_halalas,850);assert.equal(nodes.get('discardQuickEdits').disabled,true);release();await first;assert.equal(run('quickProductDrafts.has("a")'),false);assert.equal(run('quickProductDrafts.has("b")'),true);assert.equal(run('data.products[0].price_halalas'),850);assert.match(nodes.get('productsRows').innerHTML,/value="9.00"/);assert.equal(run('quickProductSaving.size'),0);});
test('discarding a quick edit requires confirmation and never discards a pending save',()=>{const {ctx,run}=quickEditContext();run("quickProductDrafts.set('a',{price:'8.50',enabled:false})");ctx.confirm=()=>false;run("discardQuickProduct('a')");assert.equal(run('quickProductDrafts.size'),1);ctx.confirm=()=>{throw Error('must not ask during save')};run("quickProductSaving.add('a');discardQuickProduct('a')");assert.equal(run('quickProductDrafts.size'),1);run('quickProductSaving.clear()');ctx.confirm=()=>true;run("discardQuickProduct('a')");assert.equal(run('quickProductDrafts.size'),0);});
test('a late older admin refresh cannot replace a more recent result',async()=>{const pending=[],draws=[];const ctx=vm.createContext({call:()=>new Promise(resolve=>pending.push(resolve)),editState:{settings:false}});for(const name of ['loadCats','drawProducts','drawZones','drawOrders','drawPreparation','drawConfig','drawAudit','drawHome','drawCategories','drawTransferAccounts'])ctx[name]=()=>draws.push(name);vm.runInContext('let adminReloadSerial=0,data;'+s.slice(s.indexOf('async function reload(){'),s.indexOf('function drawZones(){')),ctx);const first=vm.runInContext('reload()',ctx),second=vm.runInContext('reload()',ctx);pending[1]({revision:2});await second;pending[0]({revision:1});await first;assert.equal(vm.runInContext('data.revision',ctx),2);assert.equal(draws.filter(x=>x==='drawProducts').length,1);});
test('returning quick fields to the saved values clears the pending state',()=>{const {ctx,run,nodes}=quickEditContext();const price={value:'6.00'},active={checked:false};ctx.row={dataset:{pid:'a'},querySelector:selector=>selector==='.prodPrice'?price:active};run('trackQuickProductEdit(row)');assert.equal(run('quickProductDrafts.size'),1);price.value='5.0';run('trackQuickProductEdit(row)');assert.equal(run('quickProductDrafts.size'),0);assert.equal(nodes.get('quickEditsBanner').hidden,true);active.checked=true;run('trackQuickProductEdit(row)');assert.equal(run('quickProductDrafts.get("a").enabled'),true);});

function orderContext(){
 const nodes=new Map(),messages=[],controls={'.bankVerified':{checked:false},'.manualVerified':{checked:false},'.orderNote':{value:'ملاحظة محفوظة في النموذج'},'.fulfilment':{value:'accepted'},'.orderSave':{disabled:false}};
 const ctx=vm.createContext({document:{querySelectorAll:()=>[]},data:{orders:[{id:'o',fulfilment_status:'new',total:1500}]},confirm:()=>true,call:async()=>{},refreshAfterSave:async()=>{},message:(...args)=>messages.push(args),$:id=>{if(!nodes.has(id))nodes.set(id,{textContent:'',hidden:false,disabled:false});return nodes.get(id)},esc:vm.runInContext('esc',c),money:vm.runInContext('money',c),formatWeight:vm.runInContext('formatWeight',c)});
 vm.runInContext(ordersSource.slice(0,ordersSource.indexOf('function drawOrders(){')),ctx);
 ctx.row={dataset:{oid:'o'},querySelector:s=>controls[s]||null,querySelectorAll:selector=>selector==='.orderNote,.fulfilment'?['.orderNote','.fulfilment'].map(key=>controls[key]).filter(Boolean):Object.values(controls)};
 return {ctx,controls,messages,run:code=>vm.runInContext(code,ctx)};
}
test('order items reject malformed snapshots without throwing and preserve readable valid lines',()=>{const {ctx,run}=orderContext();for(const raw of ['null','{}','broken','[null]','[{"name":"x","weight":150,"quantity":1,"modifiers":[null]}]']){ctx.raw=raw;assert.match(run('orderItemsMarkup(raw)'),/stockWarning/);}ctx.raw=JSON.stringify([{name:'<img>',weight:150,unit:'جم',quantity:2,modifiers:[{name:'<cut>'}]}]);const out=run('orderItemsMarkup(raw)');assert.match(out,/&lt;img&gt;/);assert.match(out,/&lt;cut&gt;/);assert.match(out,/× 2/);});
test('saved transfer account parsing warns on malformed values and escapes valid references',()=>{const {ctx,run}=orderContext();for(const raw of ['null','[]','broken','{"name":"جهة"}']){ctx.raw=raw;assert.match(run('orderTransferMarkup(raw)'),/تعذر قراءة/);}assert.equal(run("orderTransferMarkup('{}')"),'');ctx.raw=JSON.stringify({name:'<bank>',reference:'<reference>'});assert.match(run('orderTransferMarkup(raw)'),/&lt;bank&gt;/);});
test('order action prevents repeated submission and unlocks controls after completion',async()=>{const {ctx,run,controls}=orderContext();let calls=0,release;ctx.call=async()=>{calls++;await new Promise(resolve=>release=resolve)};const first=run('saveOrderRow(row)');await run('saveOrderRow(row)');assert.equal(calls,1);assert.equal(controls['.orderSave'].disabled,true);assert.equal(controls['.orderNote'].disabled,true);release();await first;assert.equal(controls['.orderSave'].disabled,false);assert.equal(run('orderActionsPending.size'),0);});
test('failed order update retains note and confirmation selections for review and retry',async()=>{const {ctx,run,controls,messages}=orderContext();controls['.bankVerified'].checked=true;ctx.call=async()=>{throw Error('offline')};await run('saveOrderRow(row)');assert.equal(controls['.orderNote'].value,'ملاحظة محفوظة في النموذج');assert.equal(controls['.bankVerified'].checked,true);assert.equal(controls['.orderSave'].disabled,false);assert.equal(messages[0][0],'offline');});
test('declining payment confirmation never submits an order update',async()=>{const {ctx,run,controls}=orderContext();let calls=0;controls['.bankVerified'].checked=true;ctx.confirm=()=>false;ctx.call=async()=>calls++;await run('saveOrderRow(row)');assert.equal(calls,0);});
test('closed order save stays disabled when a pending operation unlocks',()=>{const {ctx,run,controls}=orderContext();ctx.data.orders[0].fulfilment_status='delivered';run('setOrderBusy(row,true);setOrderBusy(row,false)');assert.equal(controls['.orderSave'].disabled,true);assert.equal(controls['.orderNote'].disabled,true);});
test('one malformed historical order does not prevent rendering the rest of the order list',()=>{const nodes=new Map(),$=id=>{if(!nodes.has(id))nodes.set(id,{value:id==='orderSearch'?'':'all',textContent:'',innerHTML:''});return nodes.get(id)};const base={customer:'عميل',phone:'0500000000',district:'حي',fulfilment_status:'new',payment_status:'awaiting_transfer',method:'bank',total:1500,shipping:1000};const ctx=vm.createContext({$,document:{querySelectorAll:()=>[]},data:{orders:[{...base,id:'bad',created:null,items_json:'null',transfer_account_json:'broken'},{...base,id:'good',created:'2026-11-01',items_json:JSON.stringify([{name:'صنف سليم',weight:150,unit:'جم',quantity:1}]),transfer_account_json:'{}'}]},esc:vm.runInContext('esc',c),money:vm.runInContext('money',c),orderNeedsReview:vm.runInContext('orderNeedsReview',c),formatWeight:vm.runInContext('formatWeight',c)});vm.runInContext(ordersSource.slice(0,ordersSource.indexOf('async function openOrderHistory(')),ctx);vm.runInContext('drawOrders()',ctx);assert.match(nodes.get('ordersRows').innerHTML,/صنف سليم/);assert.match(nodes.get('ordersRows').innerHTML,/أصناف الطلب غير مكتملة/);assert.match(nodes.get('ordersRows').innerHTML,/تعذر قراءة حساب التحويل/);assert.match(nodes.get('orderCount').textContent,/2 من 2/);const markup=nodes.get('ordersRows').innerHTML;assert.equal((markup.match(/<details class="orderCard">/g)||[]).length,2);const summary=markup.slice(markup.indexOf('<summary>'),markup.indexOf('</summary>'));assert.doesNotMatch(summary,/<input|<select|bankVerified|class="orderNote"/);assert.match(markup,/completeManualOrder/);assert.doesNotMatch(markup,/class="orderNote"|bankVerified|manualVerified|حفظ التحديث/);});

test('storefront content remains one collapsed editor and uses the shared save control',()=>{
 const html=fs.readFileSync(path.join(__dirname,'../app/static/admin.html'),'utf8');
 assert.match(html,/<details class="settingsCard" id="storefrontContentSettings">/);
 for(const key of ['storefront_headline','storefront_subtitle','storefront_footnote','storefront_promo_title','storefront_promo_text','storefront_promo_enabled']){
   assert.equal((html.match(new RegExp('id="cfg-'+key+'"','g'))||[]).length,1);
   assert.match(settingsSource,new RegExp("cfg-"+key));
 }
 assert.equal((html.match(/id="saveSettings"/g)||[]).length,1);
});

test('storefront preview never writes to the server and displays unsaved text without HTML',()=>{
 const nodes=new Map();
 const $=id=>{
   if(!nodes.has(id))nodes.set(id,{value:'',checked:false,textContent:'',innerHTML:'',hidden:true});
   return nodes.get(id);
 };
 const ctx=vm.createContext({$});
 vm.runInContext(settingsSource,ctx);
 $('cfg-storefront_headline').value='<img onerror=x>';
 $('cfg-storefront_subtitle').value='خضار';
 $('cfg-storefront_promo_title').value='عرض خاص';
 $('cfg-storefront_promo_enabled').checked=true;
 vm.runInContext('previewStorefrontCopy()',ctx);
 assert.match($('storefrontCopyPreview').textContent,/<img onerror=x>/);
 assert.equal($('storefrontCopyPreview').innerHTML,'');
 assert.equal($('storefrontCopyPreview').hidden,false);
});
test('daily layout puts search before collapsed secondary tools and keeps each editor unique',()=>{const html=fs.readFileSync(path.join(__dirname,'../app/static/admin.html'),'utf8');assert.ok(html.indexOf('id="productSearch"')<html.indexOf('id="catalogTools"'));for(const id of ['productFilters','catalogTools','orderFiltersDisclosure','transferSettings']){assert.match(html,new RegExp('<details[^>]*id="'+id+'"'));assert.doesNotMatch(html,new RegExp('<details[^>]*id="'+id+'"[^>]* open'));}for(const id of ['productsRows','productEditor','categoryEditor','transferAccountEditor','orderSearch','saveSettings'])assert.equal((html.match(new RegExp('id="'+id+'"','g'))||[]).length,1);assert.doesNotMatch(html,/<div class="announcement">/);});
test('home recent orders use newest five snapshots without changing input order and escape customer text',()=>{const ctx=vm.createContext({esc:vm.runInContext('esc',c),money:vm.runInContext('money',c),STATES:{new:'جديد'}});vm.runInContext(s.slice(s.indexOf('function recentOrdersMarkup('),s.indexOf('function drawHome(){')),ctx);ctx.orders=Array.from({length:7},(_,i)=>({id:'o'+i,created:`2026-11-0${i+1}T00:00:00Z`,customer:'<img>',total:500,fulfilment_status:'new'}));const html=vm.runInContext('recentOrdersMarkup(orders)',ctx);assert.equal((html.match(/data-home-order=/g)||[]).length,5);assert.ok(html.indexOf('o6')<html.indexOf('o5'));assert.doesNotMatch(html,/data-home-order="o0"|<img>/);assert.match(html,/&lt;img&gt;/);assert.equal(ctx.orders[0].id,'o0');assert.match(vm.runInContext('recentOrdersMarkup([])',ctx),/لا توجد طلبات بعد/);});
test('home contains only summary and latest orders while navigation keeps five named icon destinations',()=>{const html=fs.readFileSync(path.join(__dirname,'../app/static/admin.html'),'utf8');const home=html.slice(html.indexOf('<section id="panel-home"'),html.indexOf('</section>',html.indexOf('<section id="panel-home"')));assert.match(home,/id="recentOrders"/);assert.doesNotMatch(home,/id="productsRows"|id="saveSettings"|id="categoryRows"/);assert.equal((html.match(/class="navIcon"/g)||[]).length,5);assert.match(html,/data-panel="subscriptions"/);const subscriptions=html.slice(html.indexOf('<section id="panel-subscriptions"'),html.indexOf('<section id="panel-settings"'));assert.match(subscriptions,/id="subscriptionOffersSettings"/);assert.equal((html.match(/id="subscriptionOffersSettings"/g)||[]).length,1);});
function navigationContext(){const writes=[],listeners={},nodes=new Map(),panels=['home','orders','products','settings','shipping','audit'].map(name=>({id:'panel-'+name,hidden:name!=='home',classList:{toggle(key,value){this.hidden=value}}}));const ctx=vm.createContext({data:{},location:{hash:''},history:{pushState(...args){writes.push(['push',args[2]]);ctx.location.hash=args[2]},replaceState(...args){writes.push(['replace',args[2]]);ctx.location.hash=args[2]}},document:{querySelectorAll:selector=>selector==='.adminPanel'?panels:[],querySelector:selector=>selector==='dialog[open]'?ctx.modal:null},window:{addEventListener:(name,fn)=>listeners[name]=fn},editState:{settings:false},canDiscardChanges:(dirty,ask)=>!dirty||ask(),confirm:()=>false,drawConfig(){},$:id=>{if(!nodes.has(id))nodes.set(id,{textContent:''});return nodes.get(id)}});vm.runInContext('let activeAdminPanel="home";'+s.slice(s.indexOf('function panelFromHash('),s.indexOf("$('tabs').addEventListener")),ctx);return {ctx,writes,listeners,run:code=>vm.runInContext(code,ctx)};}
test('navigation accepts only known destinations and restores deep links',()=>{const {run,writes}=navigationContext();assert.equal(run("panelFromHash('#admin/products')"),'products');assert.equal(run("panelFromHash('#untrusted')"),'home');assert.equal(run("goPanel('unknown')"),false);assert.equal(writes.length,0);run("goPanel('products',false)");assert.equal(writes[0][0],'replace');run("goPanel('orders')");assert.equal(writes.at(-1)[0],'push');});
test('back navigation changes panel without adding another history entry',()=>{const {ctx,run,writes,listeners}=navigationContext();run("goPanel('products');goPanel('orders')");const count=writes.length;ctx.location.hash='#admin/products';listeners.popstate();assert.equal(run('activeAdminPanel'),'products');assert.equal(writes.length,count);});
test('rejected unsaved settings or an open editor keep the current route during browser back',()=>{const {ctx,run,listeners}=navigationContext();run("goPanel('settings')");ctx.editState.settings=true;ctx.location.hash='#admin/home';listeners.popstate();assert.equal(run('activeAdminPanel'),'settings');assert.equal(ctx.location.hash,'#admin/settings');ctx.editState.settings=false;ctx.modal={open:true};ctx.location.hash='#admin/home';listeners.hashchange();assert.equal(ctx.location.hash,'#admin/settings');});
test('order note drafts retain raw text per order and clear when the input is emptied',()=>{const {ctx,run,controls}=orderContext();controls['.orderNoteState']={textContent:''};controls['.orderNote'].value='  ملاحظة تجهيز  ';run('trackOrderNote(row)');assert.equal(run('orderNoteValue("o")'),'  ملاحظة تجهيز  ');assert.equal(run('orderNoteValue("other")'),'');controls['.orderNote'].value='  ';run('trackOrderNote(row)');assert.equal(run('orderNoteDrafts.size'),0);});
test('order note is retained after failed save and removed only after successful update',async()=>{const {ctx,run}=orderContext();run('orderNoteDrafts.set("o","ملاحظة")');ctx.call=async()=>{throw Error('offline')};await run('saveOrderRow(row)');assert.equal(run('orderNoteDrafts.size'),1);ctx.call=async()=>{};await run('saveOrderRow(row)');assert.equal(run('orderNoteDrafts.size'),0);});
test('discarding order notes requires consent and is blocked while an order action is pending',()=>{const {ctx,run}=orderContext();ctx.canDiscardChanges=(dirty,ask)=>!dirty||ask();ctx.drawOrders=()=>{};run('orderNoteDrafts.set("o","نص")');ctx.confirm=()=>false;run('discardOrderNotes()');assert.equal(run('orderNoteDrafts.size'),1);ctx.confirm=()=>true;run('orderActionsPending.add("o");discardOrderNotes()');assert.equal(run('orderNoteDrafts.size'),1);run('orderActionsPending.clear();discardOrderNotes()');assert.equal(run('orderNoteDrafts.size'),0);});

test('product deletion confirms, preserves failed drafts and prevents duplicate requests',async()=>{
 let allowed=false,fail=false,resolveSave,calls=0,closed=0,refreshed=0;
 const ctx=vm.createContext({confirm:()=>allowed,quickProductSaving:new Set(),quickProductDrafts:new Map([['p',{}]]),editingId:'p',editState:{product:true},$:()=>({close(){closed++}}),message(){},refreshAfterSave:async()=>{refreshed++},call:async()=>{calls++;if(fail)throw Error('failed');await new Promise(r=>{resolveSave=r})}});
 vm.runInContext(productsSource.slice(productsSource.indexOf('async function deleteProduct('),productsSource.indexOf('let optionsRevision=')),ctx);
 const button={disabled:false};ctx.button=button;
 await vm.runInContext("deleteProduct('p',button)",ctx);assert.equal(calls,0);
 allowed=true;fail=true;await vm.runInContext("deleteProduct('p',button)",ctx);assert.equal(button.disabled,false);assert.equal(ctx.quickProductDrafts.has('p'),true);assert.equal(closed,0);
 fail=false;const pending=vm.runInContext("deleteProduct('p',button)",ctx);await vm.runInContext("deleteProduct('p',{disabled:false})",ctx);assert.equal(calls,2);resolveSave();await pending;
 assert.equal(closed,1);assert.equal(refreshed,1);assert.equal(ctx.quickProductDrafts.has('p'),false);assert.equal(button.disabled,false);
});
test('stock tracking defaults to optional and preserves quantity when toggled',()=>{
  const nodes={trackBaseStock:{checked:false,setAttribute(k,v){this[k]=v}},baseStockField:{},baseStock:{value:'7'}};
  const ctx=vm.createContext({$:id=>nodes[id]});
  const start=productsSource.indexOf('function syncBaseStockTracking('),end=productsSource.indexOf('function readStock(',start);
  const readStart=productsSource.indexOf('function readStock('),readEnd=productsSource.indexOf('function collectOptions(',readStart);
  vm.runInContext(productsSource.slice(start,end)+productsSource.slice(readStart,readEnd),ctx);
  vm.runInContext('syncBaseStockTracking()',ctx);
  assert.equal(nodes.baseStock.disabled,true);assert.equal(nodes.baseStockField.hidden,true);
  assert.equal(vm.runInContext('baseStockValue()',ctx),null);
  nodes.trackBaseStock.checked=true;vm.runInContext('syncBaseStockTracking()',ctx);
  assert.equal(nodes.baseStock.required,true);assert.equal(nodes.baseStockField.hidden,false);
  assert.equal(vm.runInContext('baseStockValue()',ctx),7);
  nodes.baseStock.value='0';assert.equal(vm.runInContext('baseStockValue()',ctx),0);
  nodes.baseStock.value='';assert.throws(()=>vm.runInContext('baseStockValue()',ctx),/أدخل عدد/);
  nodes.baseStock.value='-1';assert.throws(()=>vm.runInContext('baseStockValue()',ctx),/غير صالحة/);
  nodes.trackBaseStock.checked=false;assert.equal(vm.runInContext('baseStockValue()',ctx),null);
});


test('manual orders escape content and WhatsApp carries order reference without payment prompts',()=>{const {ctx,run}=orderContext();ctx.money=vm.runInContext('money',c);ctx.o={id:'ORDER-1',customer:'<img>',phone:'0500000000',city:'أبها',address:'',notes:'<script>',total:1500,subtotal:500,shipping:1000,method:'whatsapp',fulfilment_status:'new',items_json:'[]'};const html=run('manualOrderMarkup(o)');assert.match(html,/wa\.me\/966500000000/);assert.ok(decodeURIComponent(html).includes('ORDER-1'));assert.match(html,/&lt;img&gt;|&lt;script&gt;/);assert.doesNotMatch(html,/<script>|bankVerified|manualVerified|orderSave|class="orderNote"/);ctx.o.fulfilment_status='delivered';assert.doesNotMatch(run('manualOrderMarkup(o)'),/completeManualOrder|cancelManualOrder/);});

test('manual finish suppresses duplicate clicks and never submits payment confirmation',async()=>{const {ctx,run}=orderContext();let release,calls=[];ctx.call=async(...args)=>{calls.push(args);await new Promise(resolve=>release=resolve)};const first=run('finishManualOrder(row)');await run('finishManualOrder(row)');assert.equal(calls.length,1);assert.equal(calls[0][0],'/api/admin/orders/o/complete-manual');assert.equal(calls[0][1],'POST');assert.equal(calls[0][2],undefined);release();await first;assert.equal(run('orderActionsPending.size'),0);});

function categoryActionContext(){const nodes=new Map(),calls=[],messages=[];const $=id=>{if(!nodes.has(id))nodes.set(id,{value:'active',innerHTML:'',addEventListener(){},scrollIntoView(){}});return nodes.get(id)};const ctx=vm.createContext({$,data:{categories:[{id:'c',name:'قسم',enabled:1,archived:false}],products:[]},esc:vm.runInContext('esc',c),confirm:()=>true,call:async(...args)=>calls.push(args),refreshAfterSave:async()=>{},message:(...args)=>messages.push(args)});vm.runInContext(categoriesSource.slice(0,categoriesSource.indexOf('let editingCategoryId=')),ctx);return{ctx,$,calls,messages,run:code=>vm.runInContext(code,ctx)};}
test('category visibility quick action sends only visibility and suppresses repeat clicks',async()=>{const {ctx,run,$,calls}=categoryActionContext();let release;ctx.call=async(...args)=>{calls.push(args);await new Promise(resolve=>release=resolve)};const first=run("categoryAction('c','visibility')");await run("categoryAction('c','visibility')");assert.equal(calls.length,1);assert.equal(calls[0][0],'/api/admin/categories/c/visibility');assert.equal(JSON.stringify(calls[0][2]),'{"enabled":false}');assert.match($('categoryRows').innerHTML,/disabled/);release();await first;assert.doesNotMatch($('categoryRows').innerHTML,/disabled/);});
test('archive cancellation performs no write and failed visibility remains retryable',async()=>{const {ctx,run,calls,messages}=categoryActionContext();ctx.confirm=()=>false;await run("categoryAction('c','archive')");assert.equal(calls.length,0);ctx.call=async()=>{throw Error('غير متصل')};await run("categoryAction('c','visibility')");assert.equal(messages[0][0],'غير متصل');assert.equal(run('categoryActionsPending.size'),0);assert.equal(run('data.categories[0].enabled'),1);});
test('archived categories have a restore action and are kept separate from current categories',()=>{const {ctx,run,$}=categoryActionContext();ctx.data.categories.push({id:'old',name:'<محذوف>',enabled:0,archived:true});run('drawCategories()');assert.doesNotMatch($('categoryRows').innerHTML,/محذوف/);$('categoryView').value='archived';run('drawCategories()');assert.match($('categoryRows').innerHTML,/categoryRestoreButton/);assert.match($('categoryRows').innerHTML,/&lt;محذوف&gt;/);assert.doesNotMatch($('categoryRows').innerHTML,/categoryEditButton|categoryVisibilityButton|categoryArchiveButton/);});

test('category deletion and restoration audit descriptions refer to categories',()=>{const node={innerHTML:''};const ctx=vm.createContext({$:()=>node,esc:vm.runInContext('esc',c),money:vm.runInContext('money',c),data:{audit:[{created:'2026-11-08',action:'category_archived',target:'basics',before_json:'{}',after_json:'{"archived":true}'},{created:'2026-11-08',action:'category_restored',target:'basics',before_json:'{}',after_json:'{"archived":false}'}]}});vm.runInContext(s.slice(s.indexOf('function drawAudit(){'),s.indexOf('function panelFromHash(')),ctx);vm.runInContext('drawAudit()',ctx);assert.match(node.innerHTML,/إخفاء القسم ومنتجاته/);assert.match(node.innerHTML,/استعادة القسم مخفيًا/);assert.doesNotMatch(node.innerHTML,/إخفاء المنتج|إعادة المنتج/);});

test('kilogram entry converts exactly to stored integer grams and rejects fractional grams',()=>{for(const [txt,expected] of [['0.001',1],['0.5',500],['1.001',1001],['1.5',1500],['50',50000]]){c.txt=txt;assert.equal(vm.runInContext("weightValue(txt,'كجم')",c),expected);}for(const txt of ['0','50.001','0.0001','-1','abc']){c.txt=txt;assert.throws(()=>vm.runInContext("weightValue(txt,'كجم')",c));}assert.equal(vm.runInContext("weightValue('1500','جم')",c),1500);assert.throws(()=>vm.runInContext("weightValue('1.5','بوكس')",c));});
test('switching grams and kilograms preserves mass and editor limits',()=>{c.input={value:'1500',dataset:{unit:'جم'}};vm.runInContext("changeWeightUnit(input,'كجم')",c);assert.equal(Number(c.input.value),1.5);assert.equal(c.input.step,'0.001');vm.runInContext("changeWeightUnit(input,'جم')",c);assert.equal(Number(c.input.value),1500);assert.equal(c.input.step,'1');assert.equal(vm.runInContext("weightEditor(1500,'جم').unit",c),'كجم');});

test('preparation report includes new manual orders and excludes completed and canceled ones',()=>{c.orders=[{id:'a',fulfilment_status:'new',items_json:JSON.stringify([{name:'بصل',weight:150,unit:'جم',quantity:2}])},{id:'b',fulfilment_status:'delivered',items_json:'[]'},{id:'c',fulfilment_status:'canceled',items_json:'[]'}];const report=vm.runInContext('preparationSummary(orders)',c);assert.equal(report.orderCount,1);assert.equal(report.rows[0].quantity,2);});
function pollContext(){const nodes=new Map(),$=id=>{if(!nodes.has(id))nodes.set(id,{textContent:'',hidden:true});return nodes.get(id)};const ctx=vm.createContext({$,data:{orders:[{id:'old'}]},document:{hidden:false,querySelector:()=>null,querySelectorAll:()=>[]},reload:{pending:0},editState:{product:false},quickProductDrafts:new Map(),quickProductSaving:new Set(),orderNoteDrafts:new Map(),orderActionsPending:new Set(),categoryActionsPending:new Set(),adminReloadSerial:0,call:async()=>({orders:[{id:'new'},{id:'old'}]}),drawOrders(){},drawHome(){},drawPreparation(){}});vm.runInContext(s.slice(s.indexOf('function canPollOrders(){'),s.indexOf('window.setInterval(pollNewOrders')),ctx);return{ctx,$,run:code=>vm.runInContext(code,ctx)};}
test('new order polling announces arrivals once without fetching while editing or hidden',async()=>{const {ctx,$,run}=pollContext();let calls=0;ctx.call=async()=>{calls++;return{orders:[{id:'new'},{id:'old'}]}};ctx.editState.product=true;await run('pollNewOrders()');assert.equal(calls,0);ctx.editState.product=false;ctx.document.hidden=true;await run('pollNewOrders()');assert.equal(calls,0);ctx.document.hidden=false;await run('pollNewOrders()');assert.equal(calls,1);assert.equal($('newOrderNotice').hidden,false);assert.match($('newOrderText').textContent,/1 طلب جديد/);$('newOrderNotice').hidden=true;await run('pollNewOrders()');assert.equal($('newOrderNotice').hidden,true);});
test('late poll cannot overwrite edits started during the request and errors remain retryable',async()=>{const {ctx,$,run}=pollContext();let release;ctx.call=()=>new Promise(r=>release=r);const poll=run('pollNewOrders()');ctx.editState.product=true;release({orders:[{id:'new'}]});await poll;assert.equal(ctx.data.orders[0].id,'old');ctx.editState.product=false;ctx.call=async()=>{throw Error('offline')};await run('pollNewOrders()');assert.match($('orderConnection').textContent,/تعذر/);assert.equal(run('orderPollPending'),false);});

test('description draft uses only supplied identity and base mass',()=>{const text=vm.runInContext("productDescriptionDraft(' طماطم مقطعة ',1500,'جم')",c);assert.equal(text,'طماطم مقطعة. وزن العبوة الأساسية: 1.5 كجم.');assert.doesNotMatch(text,/طازج|غسل|صلاحية|حفظ/);});
test('content readiness evaluates currently visible products and enabled empty sections',()=>{c.cats=[{id:'a',enabled:1},{id:'b',enabled:1},{id:'hidden',enabled:0}];c.products=[{id:'1',cat:'a',enabled:1,price_approved:1,price_halalas:500,description:'',image:null},{cat:'hidden',enabled:1,price_approved:1,price_halalas:500},{cat:'a',enabled:0}];const report=vm.runInContext('catalogContentSummary(cats,products)',c);assert.equal(report.missingDescriptions,1);assert.equal(report.missingPhotos,1);assert.equal(report.emptyCategories,1);});

function collectionContext(){
 const fixture=orderContext();
 delete fixture.controls['.orderNote'];
 fixture.controls['.collectionNote']={value:'تم التحقق من وصول كامل المبلغ',focus(){}};
 fixture.controls['.orderNoteState']={textContent:''};
 fixture.controls['.confirmManualCollection']={disabled:false};
 return fixture;
}
test('manual collection requires a note and explicit confirmation before sending',async()=>{
 const {ctx,run,controls}=collectionContext();let calls=0;ctx.call=async()=>calls++;
 controls['.collectionNote'].value='   ';await run('confirmManualCollection(row)');assert.equal(calls,0);
 controls['.collectionNote'].value='استلام نقدي كامل';ctx.confirm=()=>false;
 await run('confirmManualCollection(row)');assert.equal(calls,0);
});
test('manual collection suppresses duplicate clicks and preserves financial drafts after failure',async()=>{
 const {ctx,run,controls,messages}=collectionContext();let release,calls=[];
 run('trackOrderNote(row)');assert.equal(run('orderNoteDrafts.size'),1);
 ctx.call=async(...args)=>{calls.push(args);await new Promise(resolve=>release=resolve);throw Error('offline')};
 const first=run('confirmManualCollection(row)');await run('confirmManualCollection(row)');
 assert.equal(calls.length,1);assert.equal(calls[0][0],'/api/admin/orders/o/confirm-collection');
 assert.equal(calls[0][1],'POST');assert.equal(calls[0][2].note,'تم التحقق من وصول كامل المبلغ');
 assert.equal(controls['.confirmManualCollection'].disabled,true);release();await first;
 assert.equal(run('orderNoteDrafts.size'),1);assert.equal(controls['.collectionNote'].value,'تم التحقق من وصول كامل المبلغ');
 assert.equal(controls['.confirmManualCollection'].disabled,false);assert.equal(messages[0][0],'offline');
 ctx.data.orders[0].fulfilment_status='delivered';ctx.call=async()=>{};
 await run('confirmManualCollection(row)');assert.equal(run('orderNoteDrafts.size'),0);
 assert.equal(controls['.collectionNote'].disabled,false);
});
test('manual order displays payment and history with collection available after delivery only when pending',()=>{
 const {ctx,run}=orderContext();ctx.o={id:'o',customer:'عميل',method:'bank',payment_status:'awaiting_transfer',fulfilment_status:'delivered',total:1500,items_json:'[]'};
 let html=run('manualOrderMarkup(o)');assert.match(html,/مسلّم بانتظار التحصيل/);assert.match(html,/confirmManualCollection/);assert.match(html,/orderHistory/);
 run('orderNoteDrafts.set("o",\'<script>نص</script>\')');html=run('manualOrderMarkup(o)');assert.match(html,/manualCollectionDetails" open/);assert.match(html,/&lt;script&gt;/);
 for(const state of ['paid','refunded','test_paid']){ctx.o.payment_status=state;html=run('manualOrderMarkup(o)');assert.doesNotMatch(html,/confirmManualCollection/);}
 ctx.o.payment_status='paid';assert.match(run('manualOrderMarkup(o)'),/مدفوع/);
 ctx.o.payment_status='awaiting_transfer';ctx.o.fulfilment_status='canceled';assert.doesNotMatch(run('manualOrderMarkup(o)'),/confirmManualCollection/);
});
test('canceling discards an unusable collection draft while completing delivery retains it',async()=>{
 const {run}=orderContext();run('orderNoteDrafts.set("o","استلام نقدي يحتاج مراجعة")');
 await run('finishManualOrder(row)');assert.equal(run('orderNoteDrafts.size'),1);
 await run('finishManualOrder(row,true)');assert.equal(run('orderNoteDrafts.size'),0);
});
test('delivery completion unlocks the refreshed collection form and keeps closed preparation disabled',async()=>{
 const {ctx,run}=collectionContext();
 const note={disabled:true},button={disabled:true},preparation={disabled:true};
 const fresh={dataset:{oid:'o'},querySelector:selector=>({'.collectionNote':note,'.confirmManualCollection':button,'.includePreparation':preparation}[selector]||null),querySelectorAll:selector=>selector==='.orderNote,.fulfilment'?[]:[note,button,preparation]};
 ctx.document.querySelectorAll=()=>[fresh];ctx.refreshAfterSave=async()=>{ctx.data.orders[0].fulfilment_status='delivered'};
 await run('finishManualOrder(row)');assert.equal(note.disabled,false);assert.equal(button.disabled,false);assert.equal(preparation.disabled,true);
});
test('polling cannot replace an open collection form even before a note is entered',async()=>{
 const {ctx,run}=pollContext();let calls=0;ctx.call=async()=>{calls++;return{orders:[]}};
 ctx.document.querySelector=selector=>selector.includes('.manualCollectionDetails[open]')?{}:null;
 await run('pollNewOrders()');assert.equal(calls,0);
});

test('coupon order history explains saved amounts instead of storage JSON',()=>{
 const note=JSON.stringify({code:'LEAF10',kind:'percent',discount_halalas:110,shipping_discount_halalas:0});
 c.note=note;const result=vm.runInContext('couponEventSummary(note)',c);
 assert.match(result,/LEAF10.*خصم المنتجات/);assert.doesNotMatch(result,/discount_halalas|\{/);
});
test('coupon audit changes are labelled separately from product edits',()=>{
 const nodes=new Map();const ctx=vm.createContext({document:{getElementById(id){if(!nodes.has(id))nodes.set(id,{innerHTML:''});return nodes.get(id)}},data:{audit:[{action:'coupon_created',created:'2026-11-18',target:'qa',after_json:JSON.stringify({code:'<LEAF10>',kind:'percent',percent:10,enabled:true})}]}});
 vm.runInContext(s.slice(0,s.indexOf('let data,editingId=null;'))+s.slice(s.indexOf('function drawAudit()'),s.indexOf('function panelFromHash(')),ctx);
 vm.runInContext('drawAudit()',ctx);const html=nodes.get('auditRows').innerHTML;
 assert.match(html,/إضافة كود خصم/);assert.match(html,/&lt;LEAF10&gt;/);assert.doesNotMatch(html,/تعديل بيانات المنتج|<LEAF10>/);
});


test('preparation copy includes grouped quantities and excludes all customer identifiers',()=>{
  c.orders=[
    {id:'SECRET-ORDER-1',customer:'PRIVATE CUSTOMER',phone:'0500000000',fulfilment_status:'accepted',items_json:JSON.stringify([{id:'onion',name:'بصل',weight:150,unit:'جم',quantity:2,modifiers:[{id:'dice',name:'مكعبات'}]}])},
    {id:'SECRET-ORDER-2',customer:'SECOND PRIVATE CUSTOMER',phone:'0509999999',fulfilment_status:'preparing',items_json:JSON.stringify([{id:'onion',name:'بصل',weight:150,unit:'جم',quantity:3,modifiers:[{id:'dice',name:'مكعبات'}]}])}
  ];
  const txt=vm.runInContext("preparationCopyText(preparationSummary(orders),'وقت الاختبار')",c);
  assert.match(txt,/كشف تجهيز داخلي/);
  assert.match(txt,/وقت النسخ: وقت الاختبار/);
  assert.match(txt,/بصل.*150 جم.*مكعبات.*5 عبوة/);
  assert.match(txt,/الطلبات المفتوحة المختارة: 2/);
  assert.doesNotMatch(txt,/SECRET-ORDER|PRIVATE CUSTOMER|0500000000|0509999999|SECOND PRIVATE/);
});
test('preparation copy refuses incomplete or empty open-order reports',()=>{
  c.orders=[{fulfilment_status:'accepted',items_json:'not-json'}];
  assert.equal(vm.runInContext('preparationCopyText(preparationSummary(orders))',c),'');
  c.orders=[];
  assert.equal(vm.runInContext('preparationCopyText(preparationSummary(orders))',c),'');
  c.orders=[{fulfilment_status:'delivered',items_json:JSON.stringify([{name:'تمور',weight:250,unit:'جم',quantity:1}])}];
  assert.equal(vm.runInContext('preparationCopyText(preparationSummary(orders))',c),'');
});
test('preparation copy flattens control characters and bidi markers in product labels',()=>{
  c.report={rows:[{name:'بصل\n999 عبوة\u202e',weight:150,unit:'جم',variant:'\u202aشرائح',modifiers:'ناعم\r\nمفروم',quantity:2}],orderCount:1,invalid:0};
  const txt=vm.runInContext('preparationCopyText(report)',c);
  assert.match(txt,/بصل 999 عبوة/);
  assert.doesNotMatch(txt,/\u202e|\u202a|\r/);
  assert.equal(txt.split('\n').filter(line=>/^\d+\./.test(line)).length,1);
});
test('preparation copy button is exposed only with a clear privacy explanation',()=>{
  const html=fs.readFileSync(path.join(__dirname,'../app/static/admin.html'),'utf8');
  assert.match(html,/id="copyPreparationReport"[^>]*disabled/);
  assert.match(html,/دون أرقام الطلبات أو بيانات العملاء/);
  assert.match(s,/\$\('copyPreparationReport'\)\.disabled=!report\.rows\.length\|\|!!report\.invalid/);
});
test('copy action reports browser permission failures without claiming success',async()=>{
  const start=s.indexOf('async function copyCurrentPreparationReport()'),end=s.indexOf("$('refreshOrders').onclick",start);
  assert.ok(start>0&&end>start);
  const status=[],button={disabled:false};
  const ctx=vm.createContext({
    $:()=>button,data:{orders:[{}]},preparationExcluded:new Set(),
    preparationSummary:()=>({rows:[{name:'بصل',weight:150,unit:'جم',quantity:2}],orderCount:1,invalid:0}),
    preparationCopyText:()=> 'safe text',navigator:{clipboard:{writeText:async()=>{throw Error('not allowed')}}},
    message:(...args)=>status.push(args),drawPreparation:()=>{}
  });
  vm.runInContext(s.slice(start,end),ctx);
  await vm.runInContext('copyCurrentPreparationReport()',ctx);
  assert.equal(status.length,1);
  assert.match(status[0][0],/تعذر نسخ الكشف/);
  assert.equal(status[0][1],true);
});


test('catalog duplicate review flags identical name, category and weight without deleting or blocking',()=>{
 const products=[
  {id:'a',cat:'cut',name:'بصل أحمر مقطع',weight:150,unit:'جم'},
  {id:'b',cat:'cut',name:'بصل  أَحمر   مقطع',weight:150,unit:'جم'},
  {id:'c',cat:'cut',name:'بصل أحمر مقطع',weight:500,unit:'جم'},
  {id:'d',cat:'mix',name:'بصل أحمر مقطع',weight:150,unit:'جم'},
  {id:'e',cat:'cut',name:'بصل أحمر مقطع',weight:150,unit:'جم',archived:1}
 ];
 c.sampleProducts=products;
 const ids=Array.from(vm.runInContext("catalogDuplicateMatches(sampleProducts,{id:'new',name:'بصل أحمر مقطع',cat:'cut',unit:'جم',weight:150})",c),x=>x.id);
 assert.deepEqual(ids,['a','b','e']);
 const own=Array.from(vm.runInContext("catalogDuplicateMatches(sampleProducts,{id:'a',name:'بصل أحمر مقطع',cat:'cut',unit:'جم',weight:150})",c),x=>x.id);
 assert.deepEqual(own,['b','e']);
 assert.equal(vm.runInContext("catalogDuplicateCount(sampleProducts)",c),1);
});
test('catalog duplicate review ignores different packages, different sections and archived rows in summary',()=>{
 c.sampleProducts=[{id:'a',cat:'cut',name:'ثوم مفروم',weight:50,unit:'جم'},
 {id:'b',cat:'cut',name:'ثوم مفروم',weight:100,unit:'جم'},
 {id:'c',cat:'basics',name:'ثوم مفروم',weight:50,unit:'جم'},
 {id:'d',cat:'cut',name:'ثوم مفروم',weight:50,unit:'جم',archived:true}];
 assert.equal(vm.runInContext('catalogDuplicateCount(sampleProducts)',c),0);
 assert.equal(vm.runInContext("catalogDuplicateMatches(sampleProducts,{name:'ثوم مفروم',cat:'cut',unit:'جم',weight:50,id:'a'}).length",c),1);
 assert.equal(vm.runInContext("catalogDuplicateMatches(sampleProducts,{name:'ثوم مفروم',cat:'cut',unit:'جم',weight:150,id:null}).length",c),0);
});
test('product duplicate warning is read-only and follows the edited weight/category',()=>{
 const nodes=new Map();
 const document={getElementById(id){if(!nodes.has(id))nodes.set(id,{value:'',hidden:true,textContent:''});return nodes.get(id)}};
 const ctx=vm.createContext({document});
 vm.runInContext(s.slice(0,s.indexOf('let data,editingId=null;')),ctx);
 vm.runInContext('let data=null,editingId=null;',ctx);
 const begin=productsSource.indexOf('function drawProductDuplicateWarning()'),end=productsSource.indexOf('function openProduct(',begin);
 assert.ok(begin>0&&end>begin);
 vm.runInContext(productsSource.slice(begin,end),ctx);
 ctx.products=[{id:'existing',name:'بصل مقطع',cat:'cut',weight:150,unit:'جم'}];
 vm.runInContext('data={products};',ctx);
 document.getElementById('editProductName').value='بَصل مقطع';
 document.getElementById('editProductCat').value='cut';
 document.getElementById('editProductWeight').value='150';
 document.getElementById('editProductUnit').value='جم';
 vm.runInContext('drawProductDuplicateWarning()',ctx);
 assert.equal(document.getElementById('productDuplicateWarning').hidden,false);
 assert.match(document.getElementById('productDuplicateWarning').textContent,/existing/);
 document.getElementById('editProductWeight').value='500';
 vm.runInContext('drawProductDuplicateWarning()',ctx);
 assert.equal(document.getElementById('productDuplicateWarning').hidden,true);
});
test('admin duplicate signal is a single plain text status and keeps the existing editor',()=>{
 const doc=fs.readFileSync(path.join(__dirname,'../app/static/admin.html'),'utf8');
 assert.equal((doc.match(/id="productDuplicateWarning"/g)||[]).length,1);
 assert.match(doc,/id="productDuplicateWarning"[^>]*role="status"[^>]*hidden/);
 assert.equal((doc.match(/id="productEditor"/g)||[]).length,1);
 assert.match(productsSource,/target\.textContent=matches\.length/);
 assert.doesNotMatch(productsSource,/target\.innerHTML=matches\.length/);
});


test('quick stock updates only the inventory document with its original revision',async()=>{
 const {ctx,run}=quickEditContext();
 const calls=[];
 ctx.call=async (...args)=>calls.push(args);
 ctx.row={dataset:{pid:'a'}};
 run(`data.products[0].options={revision:4,package_mode:'explicit',stock:9,variants:[
   {id:'a1',name:'صغير',stock:5,enabled:true},{id:'a2',name:'كبير',stock:7,enabled:false}
 ],modifiers:[{id:'cut',name:'تقطيع'}]};
 quickProductDrafts.set('a',{price:'5.00',enabled:false,stock:{a1:'0'},stockRevision:4});`);
 await run('saveQuickProduct(row)');
 assert.equal(calls.length,1);
 assert.deepEqual(Object.keys(calls[0][2]),['options']);
 assert.equal(calls[0][2].options.revision,4);
 assert.equal(calls[0][2].options.variants[0].stock,0);
 assert.equal(calls[0][2].options.variants[1].stock,7);
 assert.equal(calls[0][2].options.stock,9);
 assert.equal(calls[0][2].options.modifiers[0].id,'cut');
 assert.equal(run('data.products[0].options.revision'),5);
 run(`quickProductDrafts.set('a',{price:'5.00',enabled:false,stock:{a1:'4'},stockRevision:4})`);
 await run('saveQuickProduct(row)');
 assert.equal(calls.length,1);
 assert.equal(run('quickProductDrafts.has("a")'),true);
});

test('content readiness list links missing products and lists empty visible categories',()=>{
 const target={innerHTML:''};
 const ctx=vm.createContext({$:id=>id==='contentReadinessList'?target:null,esc:vm.runInContext('esc',c),data:{
  categories:[{id:'a',name:'قسم أ',enabled:1},{id:'b',name:'قسم ب',enabled:1},{id:'hidden',name:'مخفي',enabled:0},{id:'old',name:'قديم',enabled:1,archived:1}],
  products:[
   {id:'P1',name:'<بصل>',cat:'a',enabled:1,price_approved:1,price_halalas:500,description:'',image:null},
   {id:'P2',name:'طماطم',cat:'a',enabled:1,price_approved:1,price_halalas:500,description:'وصف',image:'/x.webp'},
   {id:'P3',name:'قديم',cat:'a',enabled:1,archived:1,price_approved:1,price_halalas:500,description:'',image:null}
  ]}});
 vm.runInContext(settingsSource.slice(settingsSource.indexOf('function drawContentReadinessList('),settingsSource.indexOf('function drawPaymentReadiness(')),ctx);
 vm.runInContext('drawContentReadinessList()',ctx);
 assert.match(target.innerHTML,/data-readiness-product="P1"/);
 assert.match(target.innerHTML,/يحتاج وصفاً وصورة/);
 assert.match(target.innerHTML,/قسم فارغ: قسم ب/);
 assert.doesNotMatch(target.innerHTML,/P2|P3|hidden|old/);
 assert.match(target.innerHTML,/&lt;بصل&gt;/);
});
