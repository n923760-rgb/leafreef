'use strict';
// Escape untrusted text and quoted HTML attributes; not a URL validator.
const esc = v=>String(v??'').replace(/[&<>"']/g,s=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[s]));
// Public display only; administration uses editable decimal fields.
const formatCustomerMoney = n=>new Intl.NumberFormat('ar-SA',{minimumFractionDigits:2,maximumFractionDigits:2}).format(n/100)+' ر.س';

function storefrontLink(parameter,id){
  if (parameter==='product'||parameter==='category'){
    const url=new URL(location.href);
    url.search='';
    url.hash='';
    url.pathname='/' + parameter + '/' + encodeURIComponent(id);
    return url.toString();
  }
  const url=new URL('/',location.origin);
  url.searchParams.set(parameter,id);
  return url.toString();
}
