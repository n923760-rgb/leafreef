'use strict';
// Heavy admin sections load on first panel open instead of all upfront.
// Scripts register their own toggle listeners; after loading we replay a
// toggle on already-open details so a fast first click still loads data.
(function (global) {
  const GROUPS = {
    subscriptions: [
      '/static/subscription-offers-admin.js?v=delivery-limit-1',
      '/static/subscription-contracts-admin.js?v=completed-state-1',
      '/static/subscription-daily-admin.js?v=result-count-1',
      '/static/subscription-delivery-admin.js?v=1',
      '/static/subscription-enrollment-admin.js?v=operations-terms-3',
      '/static/subscription-activation-admin.js?v=schedule-review-terms-4',
      '/static/subscription-collection-admin.js?v=collection-terms-2',
      '/static/subscription-complete-admin.js?v=1',
    ],
    settings: [
      '/static/banners.js?v=archive-1',
      '/static/notifications.js?v=1',
      '/static/coupons.js?v=per-phone-limit-1',
      '/static/appearance.js?v=storefront-copy-1',
    ],
  };
  const pending = {};
  function loadScript(src) {
    return new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = src;
      script.onload = resolve;
      script.onerror = () => reject(new Error(src));
      document.body.append(script);
    });
  }
  function loadGroup(panel) {
    const sources = GROUPS[panel];
    if (!sources) return Promise.resolve(false);
    if (!pending[panel]) {
      pending[panel] = (async () => {
        for (const src of sources) await loadScript(src);
        const root = document.getElementById('panel-' + panel);
        root?.querySelectorAll('details[open]').forEach(details => {
          details.dispatchEvent(new Event('toggle'));
        });
        return true;
      })().catch(error => {
        delete pending[panel];
        const box = document.getElementById('adminMessage');
        if (box) {
          box.textContent = 'تعذّر تحميل أدوات هذا القسم؛ حدّث الصفحة وحاول مجددًا.';
          box.classList.remove('hidden');
        }
        throw error;
      });
    }
    return pending[panel];
  }
  global.LeafreefAdminLazy = {GROUPS, loadGroup};
  if (typeof module !== 'undefined' && module.exports) module.exports = {GROUPS};
})(typeof window !== 'undefined' ? window : globalThis);
