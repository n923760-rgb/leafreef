'use strict';
function applySectionLayout(order){
  const defaults=['preparationJourney','storeBanners','storePromo'];
  const ids=Array.isArray(order)&&order.length===3&&new Set(order).size===3&&order.every(id=>defaults.includes(id))?order:defaults;
  const anchor=document.getElementById('catalogStart');
  if(!anchor?.parentNode)return;
  for(const id of ids){
    if(id==='preparationJourney')continue;
    const section=document.getElementById(id);
    if(section&&section.parentNode===anchor.parentNode)anchor.parentNode.insertBefore(section,anchor);
  }
}

function applySectionVisibility(hidden){
  const allowed=['preparationJourney','storeBanners','storePromo','featuredSection'];
  for(const id of allowed){
    const node=document.getElementById(id);
    if(node){const isHidden=Array.isArray(hidden)&&hidden.includes(id);if(isHidden)node.hidden=true;else if(id!=='featuredSection')node.hidden=false;node.classList.toggle('appearanceHidden',isHidden);}
  }
}
