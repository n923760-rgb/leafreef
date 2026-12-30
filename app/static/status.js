'use strict';
const el=id=>document.getElementById(id);
const params=new URLSearchParams(location.search),ref=params.get('ref'),token=params.get('token');
const paymentStates={paid:'تم التحقق من الدفع',test_paid:'دفعة اختبار فقط — لم يُحصّل مبلغ حقيقي',refunded:'تم استرداد المبلغ',expired:'انتهت مهلة الفاتورة',canceled:'ألغيت الفاتورة',awaiting_payment:'بانتظار إتمام الدفع',awaiting_transfer:'بانتظار التحقق من التحويل',awaiting_confirmation:'بانتظار تأكيد المتجر',payment_setup_failed:'تعذر تجهيز الدفع؛ تواصل مع المتجر'};
const fulfilmentStates={new:'استلمنا طلبك — بانتظار قبول المتجر',accepted:'قُبل طلبك',preparing:'طلبك قيد التجهيز',delivering:'طلبك خرج للتوصيل',delivered:'تم تسليم طلبك',canceled:'أُلغي طلبك'};
const fulfilmentProgress=['new','accepted','preparing','delivering','delivered'];
const resumeRefreshDelayMs=30_000;
let lastStatusRequestAt=-Infinity;
function renderOrderProgress(state){
  const current=fulfilmentProgress.indexOf(state);
  el('orderProgress').hidden=current<0;
  for(const [index,step] of fulfilmentProgress.entries()){
    const item=el('orderStep-'+step);
    item.toggleAttribute('data-complete',index<current);
    if(index===current)item.setAttribute('aria-current','step');
    else item.removeAttribute('aria-current');
  }
}

function resetTrackingCopy(){
  el('copyTrackingLink').hidden=true;
  el('trackingCopyFeedback').hidden=true;
  el('trackingCopyFallback').hidden=true;
  el('trackingCopyUrl').value='';
}

async function copyTrackingLink(){
  const button=el('copyTrackingLink');
  if(button.hidden||button.disabled)return;
  const url=new URL('/status',location.origin);
  url.searchParams.set('ref',ref);
  url.searchParams.set('token',token);
  const feedback=el('trackingCopyFeedback');
  button.disabled=true;
  try{
    await navigator.clipboard.writeText(url.toString());
    if(button.hidden)return;
    el('trackingCopyFallback').hidden=true;
    el('trackingCopyUrl').value='';
    feedback.textContent='تم نسخ رابط المتابعة.';
  }catch{
    if(button.hidden)return;
    const field=el('trackingCopyUrl');
    el('trackingCopyFallback').hidden=false;
    field.value=url.toString();
    feedback.textContent='انسخ الرابط من الحقل.';
    field.focus();field.select();
  }finally{
    button.disabled=false;
    if(!button.hidden)feedback.hidden=false;
  }
}
async function refreshStatus(){
 const button=el('refreshStatus');if(button.disabled)return;button.disabled=true;el('statusError').hidden=true;resetTrackingCopy();
 try{
  if(!ref||!token){
    el('trackingOverview').hidden=true;
    el('statusError').textContent='رابط الطلب غير مكتمل. افتح رابط المتابعة من رسالة تأكيد الطلب.';
    el('statusError').hidden=false;
    el('refreshStatus').hidden=true;
    return;
  }

  lastStatusRequestAt=Date.now();
  const response=await fetch('/api/orders/'+encodeURIComponent(ref)+'?token='+encodeURIComponent(token),{cache:'no-store'});
  if(!response.ok)throw Error();const o=await response.json();
  if(!Number.isSafeInteger(o.total)||o.total<0)throw Error();
  try{window.LeafreefOrdersHistory?.remember(ref,token);}catch{}
  el('number').textContent='#'+o.id;
  el('number').hidden=false;
  el('status').textContent=paymentStates[o.status]||'الحالة قيد المراجعة';
  const deadline=o.reservation_expires_at?new Date(o.reservation_expires_at):null;
  const deadlineValid=deadline&&Number.isFinite(deadline.getTime())&&o.fulfilment==='new';
  el('reservationDeadline').hidden=!deadlineValid;
  if(deadlineValid)el('reservationDeadline').textContent=deadline.getTime()<=Date.now()
    ?'انتهت مهلة حجز الطلب؛ جارٍ التحقق قبل الإلغاء وتحرير الحجز.'
    :'ينتهي حجز الطلب في '+deadline.toLocaleString('ar-SA',{timeZone:'Asia/Riyadh'})+' بتوقيت الرياض إن لم يكتمل الدفع أو التأكيد.';
  const delivery=o.delivery&&typeof o.delivery.label==='string'?o.delivery:null;
  el('deliverySlot').hidden=!delivery;
  if(delivery)el('deliverySlot').textContent='موعد التوصيل: '+delivery.label+(delivery.city?' · '+delivery.city:'');
  el('fulfilment').textContent=fulfilmentStates[o.fulfilment]||'حالة التجهيز غير متاحة';
  el('trackingOverview').hidden=false;
  el('orderTitle').textContent=o.fulfilment==='new'?'استلمنا طلبك':'متابعة طلبك';
  el('orderDetails').textContent=formatCustomerMoney(o.total);
  if(['whatsapp','bank'].includes(o.method)&&o.fulfilment==='delivered'&&!['paid','refunded'].includes(o.status))el('status').textContent='تم إنهاء الطلب بالتنسيق مع المتجر';
  el('orderSubtotal').textContent=Number.isSafeInteger(o.subtotal)?formatCustomerMoney(o.subtotal):'غير متاح';
  el('orderShipping').textContent=Number.isSafeInteger(o.shipping)?formatCustomerMoney(o.shipping):'غير متاح';
  const discount=o.discount;el('orderDiscountRow').hidden=!discount;
  if(discount){el('orderDiscountLabel').textContent=discount.kind==='free_shipping'?'توصيل مجاني · '+discount.code:'خصم الكود '+discount.code;el('orderDiscount').textContent='− '+formatCustomerMoney(discount.discount_halalas+discount.shipping_discount_halalas);el('orderShipping').textContent=formatCustomerMoney(discount.original_shipping);}
  const manual=['whatsapp','bank'].includes(o.method);
  el('fulfilmentHeading').hidden=manual;el('paymentHeading').hidden=manual;
  if(manual&&o.fulfilment==='new')el('fulfilment').textContent='سنتواصل معك لتنسيق طلبك';
  el('status').hidden=manual&&!['paid','refunded','canceled'].includes(o.status);
  el('waLink').className=manual?'button primary':'button secondary';
  el('priceSummary').hidden=false;
  const items=Array.isArray(o.items)?o.items:[];
  el('orderItems').textContent=items.map(i=>{const weight=Number.isSafeInteger(i.weight)&&i.weight>0?(i.unit==='جم'&&i.weight>=1000?(i.weight/1000)+' كجم':i.weight+' '+String(i.unit||'جم')):'';const details=[weight,i.variant_id&&i.variant_id!=='default'?String(i.variant_name||''):'',...(Array.isArray(i.modifiers)?i.modifiers.filter(Boolean).map(m=>String(m.name||'')):[])].filter(Boolean);const chosen=Array.isArray(i.box_choices)&&i.box_choices.length?'\n  مكونات مختارة: '+i.box_choices.map(c=>String(c.name||'')).filter(Boolean).join('، '):'';return String(i.name||'منتج')+(details.length?' · '+details.join(' · '):'')+' × '+String(i.quantity||0)+chosen;}).join('\n');
  el('orderedItems').hidden=!items.length;
  el('repeatOrder').hidden=!(items.length&&o.fulfilment!=='canceled');
  el('payLink').hidden=true;el('bankDetails').hidden=true;el('waLink').hidden=true;el('contactHint').hidden=true;
  if(o.payment_url&&/^https:\/\//.test(o.payment_url)){el('payLink').href=o.payment_url;el('payLink').hidden=false;}
  if(o.method==='bank'&&o.status==='awaiting_transfer'&&o.fulfilment!=='canceled'){
   const a=o.transfer_account;el('bankDetails').hidden=false;el('bankDetails').textContent=a?.reference?'بيانات التحويل لهذا الطلب:\n'+a.name+'\n'+a.owner+'\n'+a.reference:'تواصل مع المتجر لتأكيد حساب التحويل.';
  }
  if(typeof o.whatsapp_url==='string'&&/^https:\/\/wa\.me\/9665[0-9]{8}\?text=/.test(o.whatsapp_url)&&new URL(o.whatsapp_url).searchParams.get('text')?.includes(o.id)){el('waLink').href=o.whatsapp_url;el('waLink').hidden=false;el('contactHint').hidden=false;}
  el('updatedAt').textContent='آخر تحديث: '+new Date().toLocaleTimeString('ar-SA');
  el('copyTrackingLink').hidden=o.id!==ref;
  renderOrderProgress(o.id===ref?o.fulfilment:null);
 }catch{
  renderOrderProgress(null);
  el('trackingOverview').hidden=true;el('number').hidden=true;
  el('updatedAt').textContent='';el('orderTitle').textContent='متابعة الطلب';
  el('priceSummary').hidden=true;el('orderedItems').hidden=true;
  el('statusError').hidden=false;el('statusError').textContent='تعذر تحديث الحالة. حاول مرة أخرى.';el('deliverySlot').hidden=true;
  el('payLink').hidden=true;el('bankDetails').hidden=true;el('waLink').hidden=true;el('contactHint').hidden=true;el('reservationDeadline').hidden=true;
 }finally{button.disabled=false;}
}
function refreshOnReturn(){
  if(!ref||!token||document.visibilityState!=='visible')return;
  if(Date.now()-lastStatusRequestAt>=resumeRefreshDelayMs)refreshStatus();
}

el('copyTrackingLink').onclick=copyTrackingLink;
el('repeatOrder').onclick=()=>{
  if(!ref||!token)return;
  const url=new URL('/',location.origin);
  url.searchParams.set('repeat',ref);url.searchParams.set('token',token);
  location.assign(url.toString());
};
el('refreshStatus').onclick=refreshStatus;
document.addEventListener('visibilitychange',refreshOnReturn);
window.addEventListener('pageshow',event=>{
  if(event.persisted)refreshOnReturn();
});
refreshStatus();

