'use strict';
// Coupon state and server quotes; event binding remains in shop.js.
const couponState={code:'',quote:null,key:'',busy:false,sequence:0,timer:null};
function couponCart(){const cart={items:checkoutItems(),zone_id:$('basketCity').value};const slot=typeof selectedDeliverySlot==='function'?selectedDeliverySlot():null;if(slot){cart.delivery_date=slot.date;cart.delivery_window_start=slot.window_start;cart.delivery_window_end=slot.window_end;}return cart;}
function couponKey(){return JSON.stringify(couponCart());}

function resetCouponQuote(message=''){
  clearTimeout(couponState.timer);
  couponState.timer=null;
  couponState.sequence++;
  couponState.quote=null;
  couponState.busy=false;
  $('couponMessage').textContent=message;
  $('applyCoupon').disabled=false;
}

function clearCoupon(message=''){
  resetCouponQuote(message);
  couponState.code='';
  couponState.key='';
}

function currentCoupon(){
  return couponState.quote&&couponState.key===couponKey()?couponState.quote:null;
}

function prepareCouponQuote(cart){
  resetCouponQuote();
  couponState.key=JSON.stringify(cart);
  let message='';
  if(!app.catalog.shop_active){
    message='المتجر غير مفعّل حالياً.';
  }else if(!count()){
    message='أضف منتجات إلى السلة أولاً.';
  }else if(cartBlocked()){
    message='راجع المنتجات غير المتاحة في السلة أولاً.';
  }else if(deliveryFee()===null){
    message='اختر مدينة التوصيل أولاً لتطبيق الكود.';
  }else if(subtotal()<(app.catalog.minimum_halalas||0)){
    message='سيُراجع الكود تلقائيًا عند بلوغ الحد الأدنى للطلب.';
  }
  if(message){
    $('couponMessage').textContent=message;
    return false;
  }
  couponState.busy=true;
  $('applyCoupon').disabled=true;
  $('couponMessage').textContent='جارٍ التحقق من الكود…';
  return true;
}

async function requestCouponQuote(cart,code,sequence){
  try{
    const response=await fetch('/api/checkout/quote',{
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({...cart,coupon_code:code}),
      signal:globalThis.AbortSignal?.timeout?.(10000),
    });
    const data=await response.json();
    if(sequence!==couponState.sequence||couponState.key!==couponKey())return;
    if(!response.ok){
      if(['availability_changed','price_changed'].includes(data.detail?.code)){
        const refreshed=await refreshCartCatalog(()=>sequence===couponState.sequence&&couponState.key===couponKey());
        if(refreshed&&!$('cartOverlay').hidden)returnToCartForReview(data.detail.message);
      }else{
        $('couponMessage').textContent=typeof data.detail==='string'?data.detail:(data.detail?.message||'تعذر تطبيق الكود؛ تحقق من شروطه.');if(data.detail?.code==='delivery_unavailable')loadDeliveryOptions(true);
      }
      return;
    }
    if(!data.coupon||!Number.isSafeInteger(data.total)||data.total<0)throw Error('Invalid coupon quote');
    couponState.quote=data;
    $('couponMessage').textContent=data.coupon.kind==='free_shipping'
      ?'تم تطبيق التوصيل المجاني.'
      :'تم تطبيق خصم '+data.coupon.percent+'٪ على المنتجات.';
  }catch{
    if(sequence===couponState.sequence)$('couponMessage').textContent='تعذر التحقق من الكود. يمكنك إعادة المحاولة.';
  }finally{
    if(sequence===couponState.sequence){
      couponState.busy=false;
      $('applyCoupon').disabled=false;
      calcUI();
    }
  }
}

function refreshCoupon(){
  const code=couponState.code;
  if(!code)return;
  const cart=couponCart();
  if(JSON.stringify(cart)===couponState.key||!prepareCouponQuote(cart))return;
  const sequence=couponState.sequence;
  couponState.timer=setTimeout(()=>{
    couponState.timer=null;
    void requestCouponQuote(cart,code,sequence);
  },300);
}

async function applyCoupon(){
  if(couponState.busy)return;
  const code=$('couponInput').value.trim().toUpperCase();
  clearCoupon();
  couponState.code=code;
  if(!code){calcUI();return;}
  const cart=couponCart();
  const eligible=prepareCouponQuote(cart);
  calcUI();
  if(eligible)await requestCouponQuote(cart,code,couponState.sequence);
}
