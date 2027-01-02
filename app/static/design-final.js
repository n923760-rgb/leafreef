'use strict';
/* Final approved storefront design v2 (2027-01-02), prototype-faithful.
   Presentation only: header shrink, gentle reveal, delivery-slot card fed by
   the existing /api/catalog + /api/delivery-options data, and floating-button
   rules so bars never stack. No business logic lives here. */
(() => {
  const header = document.querySelector('.cHeader,.simpleHeader');
  if (header) {
    const onScroll = () => header.classList.toggle('is-shrunk', window.scrollY > 28);
    addEventListener('scroll', onScroll, { passive: true });
    onScroll();
  }
  // Pages with their own fixed add bar: hide floating cart/WhatsApp there.
  if (document.querySelector('.productStickyBar,.subsSticky')) {
    document.body.classList.add('has-fixed-bar');
  }
  // Gentle reveal; content is visible by default if this never runs.
  const reveal = document.querySelectorAll(
    '.boxesCard,.homeTrust,.cSteps,.infoSection,.featuredSection,.subscriptionOffers,.builder,.subsInfo');
  if ('IntersectionObserver' in window &&
      !matchMedia('(prefers-reduced-motion: reduce)').matches) {
    const io = new IntersectionObserver(entries => {
      for (const e of entries) if (e.isIntersecting) {
        e.target.classList.add('is-revealed'); io.unobserve(e.target);
      }
    }, { threshold: 0.08 });
    reveal.forEach(el => { el.classList.add('reveal'); io.observe(el); });
  }

  const card = document.getElementById('deliverySlotCard');
  if (!card) return;
  const set = (id, text) => { const el = document.getElementById(id); if (el) el.textContent = text; };
  let countdownTimer = null;

  function cutoffDate(dateIso, time) {
    // Cutoff is previous day, Asia/Riyadh (UTC+3, no DST).
    const [y, m, d] = dateIso.split('-').map(Number);
    const [hh, mm] = String(time || '20:00').split(':').map(Number);
    return new Date(Date.UTC(y, m - 1, d - 1, hh - 3, mm));
  }
  function tick(target) {
    const ms = target - Date.now();
    if (ms <= 0) { set('slotCountdown', 'أُغلق استقبال طلبات هذا الموعد'); return; }
    const mins = Math.floor(ms / 60000);
    const days = Math.floor(mins / 1440), hours = Math.floor(mins % 1440 / 60), m = mins % 60;
    const ar = n => String(n).replace(/\d/g, d => '٠١٢٣٤٥٦٧٨٩'[d]);
    // Two units are enough and keep the pill on one mobile line.
    set('slotCountdown', 'إغلاق الطلب بعد ' + (days
      ? ar(days) + ' يوم و' + ar(hours) + ' ساعة'
      : hours ? ar(hours) + ' ساعة و' + ar(m) + ' دقيقة' : ar(m) + ' دقيقة'));
  }
  async function load() {
    try {
      // Reuse the catalog shop.js already fetched; a second /api/catalog
      // request would consume the catalog retry flow's attempts.
      let catalog = null;
      for (let i = 0; i < 300 && !catalog; i++) {
        if (typeof app !== 'undefined' && app.catalog) catalog = app.catalog;
        else await new Promise(r => setTimeout(r, 100));
      }
      if (!catalog) return;
      const cities = catalog.cities ?? (catalog.zones ?? []).filter(z => !z.district);
      if (!cities.length) return;
      const city = cities[0];
      const res = await fetch('/api/delivery-options?zone_id=' + encodeURIComponent(city.id),
        { cache: 'no-store' });
      if (!res.ok) return;
      const options = await res.json();
      let next = null, fullBefore = null;
      for (const day of options.days || []) {
        for (const win of day.windows || []) {
          if (win.status === 'full' && !next && !fullBefore) fullBefore = day;
          if (win.status === 'available' && !next) next = { day, win };
        }
      }
      if (!next) {
        set('slotTitle', 'لا توجد مواعيد توصيل متاحة حاليًا');
        set('slotMeta', 'تواصل معنا عبر واتساب لمعرفة الموعد القادم.');
        card.hidden = false;
        return;
      }
      const title = document.getElementById('categoryTitle');
      if (title && title.textContent.trim() === 'جميع المنتجات') {
        title.textContent = 'جاهز لموعد ' + next.day.weekday_name;
      }
      // Kicker already says «موعد التوصيل القادم»; title is the slot itself.
      set('slotTitle', (fullBefore && fullBefore.date < next.day.date
        ? 'اكتمل موعد ' + fullBefore.weekday_name + ' — القادم: ' : '')
        + next.win.label);
      set('slotMeta', (options.city || city.city) +
        ' · إغلاق الطلب ' + options.cutoff.time + ' اليوم السابق');
      const remaining = next.win.remaining, capacity = next.win.capacity;
      if (Number.isFinite(remaining) && capacity > 0) {
        // Prototype shows the booked share; text stays honest about what remains.
        const booked = Math.max(0, Math.min(100, Math.round((capacity - remaining) / capacity * 100)));
        const arNum = n => String(n).replace(/\d/g, d => '٠١٢٣٤٥٦٧٨٩'[d]);
        set('slotCapacityText', remaining > 0
          ? 'حُجز ' + arNum(booked) + '٪ · بقي ' + arNum(remaining) + ' موعدًا'
          : 'اكتملت مواعيد هذه النافذة');
        card.classList.toggle('is-full', remaining <= 0);
        const bar = document.getElementById('slotCapacityBar');
        if (bar) {
          bar.style.width = booked + '%';
          bar.parentElement.setAttribute('aria-valuenow', String(booked));
          bar.parentElement.setAttribute('aria-valuemax', '100');
        }
      }
      const target = cutoffDate(next.day.date, options.cutoff.time);
      tick(target);
      clearInterval(countdownTimer);
      countdownTimer = setInterval(() => tick(target), 60000);
      card.hidden = false;
    } catch { /* card stays hidden; checkout still shows real slots */ }
  }
  load();
})();
