const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const code=fs.readFileSync(path.join(__dirname,'../app/static/shared-ui.js'),'utf8')+'\n'+fs.readFileSync(path.join(__dirname,'../app/static/status.js'),'utf8');
async function fixture(overrides={}){const nodes=new Map();const get=id=>{if(!nodes.has(id))nodes.set(id,{hidden:true,disabled:false,textContent:'',attrs:{},
  setAttribute(name,value){this.attrs[name]=value;},
  removeAttribute(name){delete this.attrs[name];},
  toggleAttribute(name,force){if(force)this.attrs[name]='';else delete this.attrs[name];}
 });return nodes.get(id);};
 const handlers=new Map();
 const addEventListener=(name,handler)=>handlers.set(name,handler);
 const document={getElementById:get,addEventListener,visibilityState:'visible'};
 let now=0;
 class Clock extends Date{static now(){return now;}}
 const responses=[{ok:true,json:async()=>({id:'ABC',status:'awaiting_transfer',fulfilment:'preparing',method:'bank',total:1500,transfer_account:{name:'محفظة',owner:'المستفيد',reference:'0500000000'}})}];
 const context=vm.createContext({document,window:{addEventListener},URL,URLSearchParams,location:{origin:'https://store.example',search:'?ref=ABC&token=test&extra=discard'},Intl,Date:Clock,sessionStorage:{getItem(){throw Error('blocked')}},fetch:async()=>{const r=responses.shift();if(!r)throw Error();return r;},...overrides});
 vm.runInContext(code,context);
 await new Promise(r=>setImmediate(r));
 return {get,responses,document,handlers,setNow:value=>{now=value;},run:s=>vm.runInContext(s,context)};
}
test('tracking shows fulfilment and survives blocked session storage',async()=>{const {get}=await fixture();assert.equal(get('fulfilment').textContent,'طلبك قيد التجهيز');assert.match(get('bankDetails').textContent,/0500000000/);assert.equal(get('statusError').hidden,true);});
test('paid refresh hides transfer instructions and failed refresh allows retry',async()=>{const {get,responses,run}=await fixture();responses.push({ok:true,json:async()=>({id:'ABC',status:'paid',fulfilment:'delivered',method:'bank',total:1500})});await run('refreshStatus()');assert.equal(get('fulfilment').textContent,'تم تسليم طلبك');assert.equal(get('bankDetails').hidden,true);await run('refreshStatus()');assert.equal(get('statusError').hidden,false);assert.equal(get('refreshStatus').disabled,false);});
test('failed tracking refresh hides stale status and restores verified details on recovery',async()=>{
 const {get,responses,run}=await fixture();
 assert.equal(get('trackingOverview').hidden,false);
 assert.equal(get('number').hidden,false);
 responses.push({ok:true,json:async()=>({id:'ABC',status:'paid',fulfilment:'delivered',method:'bank',total:-1})});
 await run('refreshStatus()');
 assert.equal(get('trackingOverview').hidden,true);
 assert.equal(get('number').hidden,true);
 assert.equal(get('updatedAt').textContent,'');
 assert.equal(get('priceSummary').hidden,true);
 assert.equal(get('statusError').hidden,false);
 assert.equal(get('refreshStatus').disabled,false);
 responses.push({ok:true,json:async()=>({id:'ABC',status:'paid',fulfilment:'delivered',method:'bank',total:1500})});
 await run('refreshStatus()');
 assert.equal(get('trackingOverview').hidden,false);
 assert.equal(get('number').hidden,false);
 assert.equal(get('priceSummary').hidden,false);
 assert.equal(get('statusError').hidden,true);
});
test('server contact survives blocked storage and invalid links stay hidden',async()=>{const {get,responses,run}=await fixture();const url='https://wa.me/966500000000?text='+encodeURIComponent('طلب ABC');responses.push({ok:true,json:async()=>({id:'ABC',status:'awaiting_confirmation',fulfilment:'new',method:'whatsapp',total:1500,whatsapp_url:url})});await run('refreshStatus()');assert.equal(get('waLink').hidden,false);assert.equal(get('contactHint').hidden,false);assert.equal(get('waLink').href,url);for(const bad of ['javascript:alert(1)','https://evil.example/?text=ABC']){responses.push({ok:true,json:async()=>({id:'ABC',status:'awaiting_confirmation',fulfilment:'new',method:'whatsapp',total:1500,whatsapp_url:bad})});await run('refreshStatus()');assert.equal(get('waLink').hidden,true);assert.equal(get('contactHint').hidden,true);}});

test('incomplete tracking link explains where to find the correct link without fetching',async()=>{
 let calls=0;
 const {get,handlers,setNow}=await fixture({location:{search:'?ref=ABC'},fetch:async()=>{calls++}});
 setNow(30_000);
 handlers.get('visibilitychange')();
 assert.equal(calls,0);
 assert.match(get('statusError').textContent,/رسالة تأكيد الطلب/);
 assert.equal(get('statusError').hidden,false);
 assert.equal(get('trackingOverview').hidden,true);
 assert.equal(get('refreshStatus').hidden,true);
});

 test('confirmation displays server totals and never implies manual payment was received',async()=>{const {get,responses,run}=await fixture();responses.push({ok:true,json:async()=>({id:'ABC',status:'awaiting_confirmation',fulfilment:'new',method:'whatsapp',subtotal:5000,shipping:1000,total:6000,items:[{name:'<img onerror=x>',quantity:2}],whatsapp_url:'https://wa.me/966500000000?text='+encodeURIComponent('طلب ABC')})});await run('refreshStatus()');assert.equal(get('priceSummary').hidden,false);assert.equal(get('orderTitle').textContent,'استلمنا طلبك');assert.equal(get('orderDetails').textContent,new Intl.NumberFormat('ar-SA',{minimumFractionDigits:2,maximumFractionDigits:2}).format(60)+' ر.س');assert.match(get('status').textContent,/بانتظار/);assert.equal(get('orderItems').textContent,'<img onerror=x> × 2');assert.equal(get('waLink').hidden,false);});
 test('contact link for another order is never offered',async()=>{const {get,responses,run}=await fixture();responses.push({ok:true,json:async()=>({id:'ABC',status:'awaiting_confirmation',fulfilment:'new',method:'whatsapp',total:6000,whatsapp_url:'https://wa.me/966500000000?text=OTHER'})});await run('refreshStatus()');assert.equal(get('waLink').hidden,true);});


test('confirmation includes the saved package weight and preparation choice as plain text',async()=>{const {get,responses,run}=await fixture();responses.push({ok:true,json:async()=>({id:'ABC',status:'awaiting_confirmation',fulfilment:'new',method:'whatsapp',total:2300,items:[{name:'منتج',weight:1500,unit:'جم',variant_id:'large',variant_name:'عائلية',modifiers:[{name:'<شرائح>'}],quantity:1}]})});await run('refreshStatus()');assert.match(get('orderItems').textContent,/1.5 كجم/);assert.match(get('orderItems').textContent,/عائلية.*<شرائح>.*× 1/);});

test('manual confirmation prioritizes contact and totals without a pending-payment block',async()=>{const {get,responses,run}=await fixture();responses.push({ok:true,json:async()=>({id:'ABC',status:'awaiting_confirmation',fulfilment:'new',method:'whatsapp',total:1500})});await run('refreshStatus()');assert.equal(get('paymentHeading').hidden,true);assert.equal(get('status').hidden,true);assert.equal(get('waLink').className,'button primary');assert.equal(get('fulfilment').textContent,'سنتواصل معك لتنسيق طلبك');});


test('tracking copy omits unrelated query values and is hidden after a failed refresh',async()=>{
 const writes=[];
 const {get,run}=await fixture({navigator:{clipboard:{writeText:async value=>writes.push(value)}}});
 assert.equal(get('copyTrackingLink').hidden,false);
 await run('copyTrackingLink()');
 assert.deepEqual(writes,['https://store.example/status?ref=ABC&token=test']);
 assert.equal(get('trackingCopyFeedback').hidden,false);
 assert.equal(get('trackingCopyFallback').hidden,true);
 await run('refreshStatus()');
 assert.equal(get('copyTrackingLink').hidden,true);
 await run('copyTrackingLink()');
 assert.equal(writes.length,1);
});

test('tracking copy offers a selected read-only field when copying is denied',async()=>{
 const {get,run}=await fixture({navigator:{clipboard:{writeText:async()=>{throw Error('denied')}}}});
 const field=get('trackingCopyUrl');
 let selected=false;
 field.focus=()=>{};
 field.select=()=>{selected=true;};
 await run('copyTrackingLink()');
 assert.equal(get('trackingCopyFallback').hidden,false);
 assert.equal(field.value,'https://store.example/status?ref=ABC&token=test');
 assert.equal(selected,true);
 await run('refreshStatus()');
 assert.equal(field.value,'');
 assert.equal(get('trackingCopyFallback').hidden,true);
});


test('order progress marks the current and completed states and hides on cancellation or failure',async()=>{
 const {get,responses,run}=await fixture();
 const push=fulfilment=>responses.push({ok:true,json:async()=>({id:'ABC',status:'awaiting_confirmation',fulfilment,method:'whatsapp',total:1500})});
 assert.equal(get('orderProgress').hidden,false);
 assert.equal(get('orderStep-preparing').attrs['aria-current'],'step');
 assert.ok(Object.hasOwn(get('orderStep-accepted').attrs,'data-complete'));
 assert.equal(get('orderStep-delivering').attrs['aria-current'],undefined);
 push('delivered');await run('refreshStatus()');
 assert.equal(get('orderStep-delivered').attrs['aria-current'],'step');
 assert.ok(Object.hasOwn(get('orderStep-delivering').attrs,'data-complete'));
 push('canceled');await run('refreshStatus()');
 assert.equal(get('orderProgress').hidden,true);
 assert.equal(get('orderStep-delivered').attrs['aria-current'],undefined);
 assert.equal(get('fulfilment').textContent,'أُلغي طلبك');
 push('new');await run('refreshStatus()');
 assert.equal(get('orderStep-new').attrs['aria-current'],'step');
 await run('refreshStatus()');
 assert.equal(get('orderProgress').hidden,true);
});

test('a stale tracking page refreshes once when it becomes visible',async()=>{
 const {get,responses,document,handlers,setNow}=await fixture();
 responses.push({ok:true,json:async()=>({id:'ABC',status:'paid',fulfilment:'delivering',method:'bank',total:1500})});
 const visibilityChanged=handlers.get('visibilitychange');
 setNow(29_999);
 visibilityChanged();
 assert.equal(responses.length,1);
 setNow(30_000);
 document.visibilityState='hidden';
 visibilityChanged();
 assert.equal(responses.length,1);
 document.visibilityState='visible';
 visibilityChanged();
 handlers.get('pageshow')({persisted:true});
 await new Promise(r=>setImmediate(r));
 assert.equal(get('orderStep-delivering').attrs['aria-current'],'step');
 assert.equal(get('statusError').hidden,true);
});

test('restoring a cached tracking page respects a recent manual refresh',async()=>{
 const {get,responses,handlers,setNow,run}=await fixture();
 const order={id:'ABC',status:'paid',fulfilment:'delivered',method:'bank',total:1500};
 responses.push({ok:true,json:async()=>order});
 setNow(10_000);
 await run('refreshStatus()');
 assert.equal(get('orderStep-delivered').attrs['aria-current'],'step');
 setNow(39_999);
 handlers.get('pageshow')({persisted:true});
 assert.equal(get('refreshStatus').disabled,false);
 setNow(40_000);
 handlers.get('pageshow')({persisted:false});
 assert.equal(get('refreshStatus').disabled,false);
 handlers.get('pageshow')({persisted:true});
 await new Promise(r=>setImmediate(r));
 assert.equal(get('statusError').hidden,false);
 responses.push({ok:true,json:async()=>order});
 await run('refreshStatus()');
 assert.equal(get('statusError').hidden,true);
 assert.equal(get('orderStep-delivered').attrs['aria-current'],'step');
});

test('reservation deadline is shown in Riyadh time and hidden once paid',async()=>{
 const {get,responses,run}=await fixture();
 const deadline=new Date(Date.now()+3600000).toISOString();
 responses.push({ok:true,json:async()=>({id:'ABC',status:'awaiting_transfer',fulfilment:'new',method:'bank',total:1500,reservation_expires_at:deadline})});
 await run('refreshStatus()');
 assert.equal(get('reservationDeadline').hidden,false);
 assert.match(get('reservationDeadline').textContent,/ينتهي حجز الطلب/);
 assert.match(get('reservationDeadline').textContent,/بتوقيت الرياض/);
 responses.push({ok:true,json:async()=>({id:'ABC',status:'paid',fulfilment:'accepted',method:'bank',total:1500,reservation_expires_at:null})});
 await run('refreshStatus()');
 assert.equal(get('reservationDeadline').hidden,true);
});
