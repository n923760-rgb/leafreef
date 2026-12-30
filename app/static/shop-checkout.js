'use strict';
// Checkout serialization, request identity and submission lifecycle.
function checkoutItems(lines=cartItems()){return lines.map(x=>({id:x.p.product_id,variant_id:x.p.variant_id,modifier_ids:x.p.modifier_ids,quantity:x.qty,expected_unit_halalas:x.p.price_halalas,...(x.p.box_choices?.length?{box_choices:x.p.box_choices}:{})}));}

// Delivery slot selection: server computes days/windows/cutoff/capacity
// (GET /api/delivery-options); the client only renders and submits the
// chosen date/window, which the server re-validates at quote and checkout.
let deliveryOptions=null,deliverySelection=null,deliverySelectedDate='',deliveryOptionsZone='';
const DELIVERY_STATUS_LABELS={full:'ممتلئ',cutoff_passed:'أُغلق الحجز',unavailable_day:'لا توصيل',disabled:'غير متاح'};
function selectedDeliverySlot(){return deliverySelection&&deliverySelection.zone_id===$('basketCity').value?deliverySelection:null;}
function deliverySlotSummaryText(){const slot=selectedDeliverySlot();return slot?slot.label:'';}
function firstAvailableDeliverySlot(options){
  for(const day of options?.days||[])for(const win of day.windows||[])
    if(win.status==='available')return{zone_id:options.zone_id,date:day.date,window_start:win.start,window_end:win.end,label:win.label};
  return null;
}
function deliverySlotStillAvailable(options,slot){
  if(!slot||slot.zone_id!==options?.zone_id)return false;
  const day=(options.days||[]).find(item=>item.date===slot.date);
  return Boolean(day?.windows?.some(win=>win.start===slot.window_start&&win.end===slot.window_end&&win.status==='available'));
}
async function loadDeliveryOptions(force=false){
  const zoneId=$('basketCity').value;
  const box=$('deliverySlotOptions'),message=$('deliverySlotMessage');
  if(!zoneId){deliveryOptions=null;deliverySelection=null;deliveryOptionsZone='';if(box)box.innerHTML='';if(message)message.textContent='اختر مدينة التوصيل لعرض المواعيد المتاحة.';return null;}
  if(!force&&deliveryOptions&&deliveryOptionsZone===zoneId){renderDeliveryOptions();return deliveryOptions;}
  if(message)message.textContent='جارٍ تحميل مواعيد التوصيل…';
  try{
    const response=await fetch('/api/delivery-options?zone_id='+encodeURIComponent(zoneId),{cache:'no-store'});
    const data=await response.json();
    if(!response.ok||!Array.isArray(data.days))throw Error('delivery options unavailable');
    if($('basketCity').value!==zoneId)return null;
    deliveryOptions=data;deliveryOptionsZone=zoneId;
    if(!deliverySlotStillAvailable(data,deliverySelection))deliverySelection=firstAvailableDeliverySlot(data);
    deliverySelectedDate=deliverySelection?.date||data.days.find(day=>day.status==='available')?.date||data.days[0]?.date||'';
    renderDeliveryOptions();calcUI();
    return data;
  }catch{
    if(message)message.textContent='تعذر تحميل مواعيد التوصيل؛ أعد المحاولة قبل إرسال الطلب.';
    return null;
  }
}
function renderDeliveryOptions(){
  const box=$('deliverySlotOptions'),message=$('deliverySlotMessage');
  if(!box||!deliveryOptions)return;
  const options=deliveryOptions;
  const dateChips=options.days.map(day=>{
    const [,month,date]=day.date.split('-');
    const reason=day.status==='available'?'':(DELIVERY_STATUS_LABELS[day.status]||'غير متاح');
    return `<button type="button" class="deliveryChip" data-delivery-date="${esc(day.date)}" aria-pressed="${day.date===deliverySelectedDate}" ${day.status==='available'?'':'disabled'}><strong>${esc(day.weekday_name)}</strong><span>${Number(date)}/${Number(month)}</span>${reason?`<small>${esc(reason)}</small>`:''}</button>`;
  }).join('');
  const selectedDay=options.days.find(day=>day.date===deliverySelectedDate);
  const windowChips=(selectedDay?.windows||[]).map(win=>{
    const chosen=deliverySelection?.date===selectedDay.date&&deliverySelection?.window_start===win.start&&deliverySelection?.window_end===win.end;
    const note=win.status==='available'?(win.remaining<=5?`تبقى ${win.remaining}`:'متاح'):(DELIVERY_STATUS_LABELS[win.status]||'غير متاح');
    return `<button type="button" class="deliveryChip deliveryWindowChip" data-delivery-window="${esc(win.start)}|${esc(win.end)}" aria-pressed="${chosen}" ${win.status==='available'?'':'disabled'}><strong dir="ltr">${esc(win.start)}–${esc(win.end)}</strong><small>${esc(note)}</small></button>`;
  }).join('');
  box.innerHTML=`<div class="deliveryChips" role="group" aria-label="تاريخ التوصيل">${dateChips}</div><div class="deliveryChips" role="group" aria-label="نافذة التوصيل">${windowChips}</div>`;
  box.onclick=event=>{
    const button=event.target.closest?.('button[data-delivery-date],button[data-delivery-window]');
    if(!button||button.disabled)return;
    if(button.dataset.deliveryDate)selectDeliveryDate(button.dataset.deliveryDate);
    else{const[start,end]=button.dataset.deliveryWindow.split('|');selectDeliveryWindow(start,end);}
  };
  if(message)message.textContent=!options.schedule_enabled?'التوصيل غير متاح حاليًا لهذه المدينة.':
    deliverySelection?`موعدك: ${deliverySelection.label} · ${options.cutoff.label}`:
    `لا توجد مواعيد متاحة خلال الأيام السبعة القادمة. ${options.cutoff.label}`;
}
function selectDeliveryDate(date){
  deliverySelectedDate=date;
  const day=deliveryOptions?.days.find(item=>item.date===date);
  const win=day?.windows.find(item=>item.status==='available');
  deliverySelection=win?{zone_id:deliveryOptions.zone_id,date,window_start:win.start,window_end:win.end,label:win.label}:null;
  renderDeliveryOptions();calcUI();
}
function selectDeliveryWindow(start,end){
  const day=deliveryOptions?.days.find(item=>item.date===deliverySelectedDate);
  const win=day?.windows.find(item=>item.start===start&&item.end===end&&item.status==='available');
  if(!win)return;
  deliverySelection={zone_id:deliveryOptions.zone_id,date:day.date,window_start:start,window_end:end,label:win.label};
  renderDeliveryOptions();calcUI();
}

let checkoutPending=false;
let lastCheckoutAttempt=null;
async function checkoutAttemptKey(payload){
  const digest=[...new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(JSON.stringify(payload))))].map(x=>x.toString(16).padStart(2,'0')).join('');
  let prior=lastCheckoutAttempt;if(prior?.digest!==digest){try{prior=JSON.parse(localStorage.getItem('leafreef_checkout_attempt')||'null')||prior;}catch{}}
  if(prior?.digest===digest&&/^[a-f0-9]{32}$/.test(prior.key)){lastCheckoutAttempt=prior;return prior.key;}
  const key=[...crypto.getRandomValues(new Uint8Array(16))].map(x=>x.toString(16).padStart(2,'0')).join('');
  lastCheckoutAttempt={digest,key};try{localStorage.setItem('leafreef_checkout_attempt',JSON.stringify(lastCheckoutAttempt));}catch{}
  return key;
}
// Gentle Arabic errors next to the field instead of a browser bubble alone.
const CHECKOUT_FIELD_MESSAGES={customer:'اكتب اسمك حتى نعرف لمن نجهّز الطلب.',phone:'اكتب رقم جوال سعودي صحيح مثل 05xxxxxxxx حتى نتواصل معك.'};
function validateCheckoutField(id){const input=$(id),error=$(id+'Error');if(!input)return true;const ok=input.checkValidity?input.checkValidity():true;if(error){error.textContent=ok?'':(CHECKOUT_FIELD_MESSAGES[id]||'راجع هذا الحقل.');error.hidden=ok;}if(input.setAttribute)input.setAttribute('aria-invalid',String(!ok));if(!ok&&input.focus)input.focus();return ok;}
async function checkout(){if(checkoutPending)return;refreshCoupon();if(couponState.busy)return readErrors('انتظر التحقق من كود الخصم');const quote=currentCoupon();if(!app.catalog.shop_active)return readErrors('المتجر غير مفعّل بعد');const lines=cartItems();const selectedMethod=document.querySelector('input[name=paymentMethod]:checked')?.value;const [method,accountId]=String(selectedMethod||'').split(':');if(!lines.length)return readErrors('أضف منتجات أولًا');if(cartBlocked())return readErrors('راجع الخيارات والكميات والأسعار في السلة أولًا');if(!method)return readErrors('اختر طريقة إتمام الطلب');if(deliveryFee()===null){setCheckoutStep(false);$('basketCity').focus();return toast('اختر مدينة التوصيل من السلة');}if(!selectedDeliverySlot()){loadDeliveryOptions(true);$('deliverySlotOptions')?.focus?.();return readErrors('اختر موعد التوصيل قبل إرسال الطلب');}for(const id of ['customer','phone']){if(!validateCheckoutField(id))return;}if(method==='moyasar'&&$('address').value.trim().length<5){$('optionalDelivery').open=true;return readErrors('أكمل عنوان التوصيل للدفع الإلكتروني');}if($('locationUrl').value.trim()){$('optionalDelivery').open=true;if(!$('locationUrl').reportValidity())return;}$('checkoutError').classList.add('hidden');const payload={items:checkoutItems(lines),customer:$('customer').value.trim(),phone:$('phone').value.trim(),zone_id:$('basketCity').value,address:$('address').value.trim(),notes:$('notes').value.trim(),...($('locationUrl').value.trim()?{location_url:$('locationUrl').value.trim()}:{}),delivery_date:deliverySelection.date,delivery_window_start:deliverySelection.window_start,delivery_window_end:deliverySelection.window_end,method,transfer_account_id:accountId||null};if(quote){payload.coupon_code=quote.coupon.code;payload.expected_total_halalas=quote.total;}const btn=$('submitOrder');checkoutPending=true;btn.disabled=true;btn.textContent='جاري إنشاء الطلب...';try{payload.request_key=await checkoutAttemptKey(payload);const res=await fetch('/api/checkout',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});const data=await res.json();if(!res.ok){let detail=data.detail;if(detail?.code==='quote_changed'){clearCoupon(detail.message);setCheckoutStep(false);detail=detail.message;}if(detail?.code==='delivery_unavailable'){deliverySelection=null;loadDeliveryOptions(true);detail=detail.message;}if(detail?.code==='availability_changed'||detail?.code==='price_changed'){await refreshCartCatalog();returnToCartForReview(detail.message);return;}if(Array.isArray(detail))detail='تحقق من الاسم والجوال والمدينة';throw Error(typeof detail==='string'?detail:'تعذر إتمام الطلب')};lastCheckoutAttempt=null;try{localStorage.removeItem('leafreef_checkout_attempt');}catch{}app.cart={};clearCoupon();saveCart();try{window.LeafreefOrdersHistory?.remember(data.id,data.token);}catch{}const u=new URL('/status',location.origin);u.searchParams.set('ref',data.id);u.searchParams.set('token',data.token);if(data.payment_url){location.href=data.payment_url;return;}location.href=u.toString();}catch(e){readErrors(e.message);}finally{checkoutPending=false;btn.disabled=false;btn.textContent='إرسال الطلب';calcUI();}}
