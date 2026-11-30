'use strict';
// Coupon state and server quotes; event binding remains in shop.js.
const couponState={code:'',quote:null,key:'',busy:false,sequence:0};
function couponCart(){return {items:checkoutItems(),zone_id:$('basketCity').value};}
function couponKey(){return JSON.stringify(couponCart());}
function clearCoupon(message=''){
  couponState.sequence++;couponState.code='';couponState.quote=null;couponState.key='';couponState.busy=false;
  if($('couponMessage'))$('couponMessage').textContent=message;
  if($('applyCoupon'))$('applyCoupon').disabled=false;
}
function currentCoupon(){
  if(couponState.quote&&couponState.key!==couponKey())clearCoupon('تغيرت السلة أو المدينة؛ أعد تطبيق الكود لمراجعة الخصم.');
  return couponState.quote;
}
async function applyCoupon(){
  if(couponState.busy)return;
  const code=$('couponInput').value.trim().toUpperCase();
  clearCoupon();
  if(!code){calcUI();return;}
  if(!count()||cartBlocked()||deliveryFee()===null){$('couponMessage').textContent='أضف المنتجات واختر مدينة التوصيل أولًا.';calcUI();return;}
  const key=couponKey(),sequence=++couponState.sequence;couponState.busy=true;$('applyCoupon').disabled=true;$('couponMessage').textContent='جارٍ التحقق من الكود…';
  try{
    const response=await fetch('/api/checkout/quote',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...couponCart(),coupon_code:code})});
    const data=await response.json();
    if(sequence!==couponState.sequence)return;
    if(key!==couponKey())throw Error('تغيرت السلة؛ أعد تطبيق الكود.');
    if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'تعذر تطبيق الكود؛ تحقق من كتابته وشروطه.');
    if(!data.coupon||!Number.isSafeInteger(data.total)||data.total<0)throw Error('تعذر التحقق من الخصم.');
    couponState.code=data.coupon.code;couponState.quote=data;couponState.key=key;
    $('couponMessage').textContent=data.coupon.kind==='free_shipping'?'تم تطبيق التوصيل المجاني.':'تم تطبيق خصم '+data.coupon.percent+'٪ على المنتجات.';
  }catch(error){if(sequence===couponState.sequence)$('couponMessage').textContent=error.message;}
  finally{if(sequence===couponState.sequence){couponState.busy=false;$('applyCoupon').disabled=false;calcUI();}}
}
