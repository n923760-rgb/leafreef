'use strict';
// Modern 4.0 shell behaviour: compact search, single mobile navigation, cart count.
(() => {
  const $ = id => document.getElementById(id);
  const catalogSearch = $('search');
  const navCount = $('modernNavCount');

  $('modernSearchButton')?.addEventListener('click', () => {
    const target = catalogSearch;
    $('catalogStart')?.scrollIntoView({ block: 'start', behavior: 'smooth' });
    if (target) {
      target.focus({ preventScroll: true });
      target.select?.();
    }
  });

  $('modernCartButton')?.addEventListener('click', () => $('openCart')?.click());

  const syncCount = () => {
    if (!navCount) return;
    const value = ($('cartCount')?.textContent || '0').trim();
    if (navCount.textContent !== value) navCount.textContent = value;
    navCount.dataset.empty = value === '0' || value === '' ? '1' : '0';
  };
  const countNode = $('cartCount');
  if (countNode) new MutationObserver(syncCount).observe(countNode, { childList: true, characterData: true, subtree: true });
  syncCount();

  document.body.classList.add('modern4');
})();
