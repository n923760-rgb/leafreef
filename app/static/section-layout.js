'use strict';
function applySectionLayout(order){
  const defaults=['preparationJourney','storeBanners','storePromo'];
  const ids=Array.isArray(order)&&order.length===3&&new Set(order).size===3&&order.every(id=>defaults.includes(id))?order:defaults;
  const anchor=document.getElementById('catalogStart');
  if(!anchor?.parentNode)return;
  for(const id of ids){
    const section=document.getElementById(id);
    if(section&&section.parentNode===anchor.parentNode)anchor.parentNode.insertBefore(section,anchor);
  }
}
