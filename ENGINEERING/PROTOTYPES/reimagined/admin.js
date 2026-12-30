'use strict';
document.addEventListener('click', event => {
  const target = event.target.closest('[data-panel]');
  if (!target) return;
  const id = target.dataset.panel;
  document.querySelectorAll('.opsPanel').forEach(panel => panel.hidden = panel.id !== 'panel-' + id);
  document.querySelectorAll('[data-panel]').forEach(button => {
    if (button.classList.contains('opsNav') || button.parentElement?.classList.contains('opsNav') || button.parentElement?.classList.contains('opsMobile')) return;
  });
  document.querySelectorAll('.opsNav [data-panel], .opsMobile [data-panel]').forEach(button => button.classList.toggle('isActive', button.dataset.panel === id));
  window.scrollTo({top: 0, behavior: 'smooth'});
});
