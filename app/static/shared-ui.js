'use strict';
// Escape untrusted text and quoted HTML attributes; not a URL validator.
const esc = v=>String(v??'').replace(/[&<>"']/g,s=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[s]));
