'use strict';
// Modern 4.0 shell behaviour: compact search, single mobile navigation, cart count.
(() => {
  const $ = id => document.getElementById(id);
  const catalogSearch = $('search');
  const navCount = $('modernNavCount');
  const navTotal = $('modernNavTotal');

  $('modernSearchButton')?.addEventListener('click', () => {
    const target = catalogSearch;
    $('catalogStart')?.scrollIntoView({ block: 'start', behavior: 'smooth' });
    if (target) {
      target.focus({ preventScroll: true });
      target.select?.();
    }
  });

  $('modernCartButton')?.addEventListener('click', () => $('openCart')?.click());

  const cartButton = $('modernCartButton');
  const syncCartLabel = () => {
    if (!cartButton) return;
    const count = ($('cartCount')?.textContent || '0').trim();
    const total = ($('modernNavTotal')?.textContent || '').trim();
    cartButton.setAttribute('aria-label', count === '0' || count === '' ? 'السلة فارغة' : `السلة، ${count} عنصر${total ? ' — ' + total : ''}`);
  };
  const syncCount = () => {
    if (!navCount) return;
    const value = ($('cartCount')?.textContent || '0').trim();
    if (navCount.textContent !== value) navCount.textContent = value;
    navCount.dataset.empty = value === '0' || value === '' ? '1' : '0';
    syncCartLabel();
  };
  const countNode = $('cartCount');
  if (countNode) new MutationObserver(syncCount).observe(countNode, { childList: true, characterData: true, subtree: true });
  const syncTotal = () => {
    if (!navTotal) return;
    const value = ($('mobileTotal')?.textContent || '').trim();
    navTotal.textContent = value;
    navTotal.hidden = !value;
    syncCartLabel();
  };
  const totalNode = $('mobileTotal');
  if (totalNode) new MutationObserver(syncTotal).observe(totalNode, { childList: true, characterData: true, subtree: true });
  syncTotal();
  syncCount();
  syncCartLabel();

  document.body.classList.add('modern4');
})();
