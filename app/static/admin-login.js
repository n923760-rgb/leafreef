'use strict';
document.getElementById('loginForm').addEventListener('submit',async e=>{
  e.preventDefault();
  const body={username:document.getElementById('username').value.trim(),
    password:document.getElementById('password').value,
    code:document.getElementById('code').value.trim()};
  const r=await fetch('/api/admin/login',{method:'POST',
    headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  if(r.ok){location.href='/admin';return;}
  let d={};try{d=await r.json()}catch{}
  if(d.totp_required)document.getElementById('totpRow').hidden=false;
  document.getElementById('loginError').textContent=
    d.totp_required&&!body.code?'أدخل رمز التحقق بخطوتين':(d.detail||'تعذر الدخول');
});
