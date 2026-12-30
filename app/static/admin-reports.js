'use strict';
// Reports, admin users, session logout and owner TOTP enrollment.
// Financial reports are owner-only on the server; this UI just renders
// what the API allows and surfaces its refusal otherwise.
const REPORT_LABELS={sales:'المبيعات',profitability:'الربحية',inventory:'المخزون',waste:'الهدر'};
function reportSummary(name,r){
  const sar=v=>v==null?'غير معروف':money(v)+' ر.س';
  if(name==='sales')return `الفترة ${r.from} إلى ${r.to} (رياض) · طلبات مدفوعة مؤكدة: ${r.orders} · الإيراد بعد الاسترداد: ${sar(r.revenue_halalas)} · متوسط الطلب: ${sar(r.average_order_halalas)} · خصومات: ${sar(r.discount_halalas)} · مسترد: ${sar(r.refunded_halalas)}`;
  if(name==='profitability')return `الفترة ${r.from} إلى ${r.to} · هامش معروف: ${sar(r.known_margin_halalas)} · هامش إجمالي: ${sar(r.margin_halalas)} · أسطر بتكلفة غير معروفة: ${r.unknown_lines}`;
  if(name==='inventory')return `عبوات حالية: ${r.current.length} · منخفضة: ${r.low_stock} · مفعّلة بلا تتبع: ${r.untracked_enabled} · حركات بالفترة: ${r.movements.length}`;
  return `الفترة ${r.from} إلى ${r.to} · كمية هدر: ${r.total_quantity} · قيمة معروفة: ${sar(r.known_value_halalas)} · صفوف بلا قيمة: ${r.unknown_value_rows}`;
}
async function loadReport(){
  const name=$('reportKind').value,from=$('reportFrom').value,to=$('reportTo').value;
  const query=new URLSearchParams();if(from)query.set('from',from);if(to)query.set('to',to);
  const status=$('reportStatus');status.textContent='جارٍ تحميل التقرير…';
  try{
    const r=await call('/api/admin/reports/'+name+(query.toString()?'?'+query:''));
    status.textContent=reportSummary(name,r);
    $('reportJson').textContent=JSON.stringify(r,null,1);
    $('reportCsv').href='/api/admin/reports/'+name+'?format=csv'+(query.toString()?'&'+query:'');
  }catch(ex){status.textContent=ex.message;$('reportJson').textContent='';}
}
$('reportLoad')?.addEventListener('click',loadReport);

async function loadAdminUsers(){
  const target=$('adminUserRows');if(!target)return;
  try{
    const r=await call('/api/admin/users');
    const roles={owner:'مالك',operator:'مشغّل',viewer:'مشاهد'};
    target.innerHTML=r.users.map(u=>`<tr data-uid="${esc(u.id)}"><td>${esc(u.username)}</td><td><select class="userRole" aria-label="دور ${esc(u.username)}">${Object.entries(roles).map(([v,l])=>`<option value="${v}" ${u.role===v?'selected':''}>${l}</option>`).join('')}</select></td><td><label class="inlineOption"><input type="checkbox" class="userEnabled" ${u.enabled?'checked':''}> مفعّل</label></td><td>${u.totp_enabled?'مفعّل':'—'}</td><td><button type="button" class="button secondary userSave">حفظ</button> <button type="button" class="button outline userReset">إعادة تعيين كلمة المرور</button></td></tr>`).join('')
      ||'<tr><td colspan="5">لا توجد حسابات فردية بعد. حساب الإقلاع الاحتياطي: '+esc(r.bootstrap_username)+'</td></tr>';
  }catch(ex){target.innerHTML='<tr><td colspan="5">'+esc(ex.message)+'</td></tr>';}
}
$('adminUserRows')?.addEventListener('click',async e=>{
  const tr=e.target.closest('tr[data-uid]');if(!tr)return;
  try{
    if(e.target.closest('.userSave')){
      await call('/api/admin/users/'+tr.dataset.uid,'PUT',{role:tr.querySelector('.userRole').value,enabled:tr.querySelector('.userEnabled').checked});
      message('حُفظ المستخدم');await loadAdminUsers();
    }else if(e.target.closest('.userReset')){
      const password=prompt('كلمة مرور جديدة (12 حرفًا على الأقل)');
      if(!password)return;
      await call('/api/admin/users/'+tr.dataset.uid,'PUT',{password});
      message('أُعيد تعيين كلمة المرور');
    }
  }catch(ex){message(ex.message,true);}
});
$('adminUserCreate')?.addEventListener('click',async()=>{
  try{
    await call('/api/admin/users','POST',{username:$('newAdminUsername').value.trim(),password:$('newAdminPassword').value,role:$('newAdminRole').value});
    $('newAdminPassword').value='';message('أُنشئ المستخدم');await loadAdminUsers();
  }catch(ex){message(ex.message,true);}
});
$('adminLogout')?.addEventListener('click',async()=>{
  try{await call('/api/admin/logout','POST');}catch{}
  location.href='/admin/login';
});
$('totpStart')?.addEventListener('click',async()=>{
  try{
    const r=await call('/api/admin/me/totp','POST',{action:'start',password:$('totpPassword').value});
    $('totpSecret').textContent='السر: '+r.secret+'\n'+r.otpauth_url;
    $('totpConfirmRow').hidden=false;
  }catch(ex){message(ex.message,true);}
});
$('totpConfirm')?.addEventListener('click',async()=>{
  try{
    const r=await call('/api/admin/me/totp','POST',{action:'confirm',code:$('totpCode').value.trim()});
    $('totpSecret').textContent='رموز الاسترداد (تظهر مرة واحدة):\n'+r.recovery_codes.join('\n');
    message('فُعّل التحقق بخطوتين');
  }catch(ex){message(ex.message,true);}
});
