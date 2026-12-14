'use strict';
/* Kitchen Lifestyle+ discovery layer. It only drives existing catalog/search functions. */
(() => {
  const $ = id => document.getElementById(id);
  const meals = $('kitchenMeals');
  const search = $('search');

  function revealMeals() {
    if (!meals) return;
    meals.hidden = false;
  }

  function focusSearch() {
    const target = search;
    $('catalogStart')?.scrollIntoView({block: 'start', behavior: 'smooth'});
    if (target && !target.disabled) {
      target.focus({preventScroll: true});
      target.select?.();
    }
  }

  $('kitchenHeaderSearch')?.addEventListener('click', focusSearch);

  document.addEventListener('click', event => {
    const button = event.target.closest('[data-kitchen-meal]');
    if (!button) return;
    const term = button.dataset.kitchenMeal;
    if (!search) return;
    search.value = term;
    // Reuse the storefront's own search/rendering path. Never set cart or price state here.
    search.dispatchEvent(new Event('input', {bubbles: true}));
    $('catalogStart')?.scrollIntoView({block: 'start', behavior: 'smooth'});
    if (!search.disabled) search.focus({preventScroll: true});
  });

  // The catalog is fetched asynchronously by shop.js; reveal the optional path only after it exists.
  const grid = $('productsGrid');
  if (grid) {
    const observer = new MutationObserver(() => {
      if (grid.getAttribute('aria-busy') === 'false') {
        revealMeals();
        observer.disconnect();
      }
    });
    observer.observe(grid, {attributes: true, attributeFilter: ['aria-busy']});
  }
  setTimeout(revealMeals, 1200);
})();
