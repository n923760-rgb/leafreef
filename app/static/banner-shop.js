'use strict';
// Shared with runtime acceptance tests. All owner copy is inserted as plain text.
function renderBanners(items,container,populatedCategories){
  container.replaceChildren();
  for(const item of (items||[]).slice(0,6)){
    if(!item.enabled||!/^\/media\/[a-f0-9]{32}\.webp$/.test(item.image||''))continue;
    const card=document.createElement('article');card.className='imageBanner';
    const img=document.createElement('img');img.alt=item.alt||item.title;
    img.width=1200;img.height=500;img.loading='lazy';img.decoding='async';
    img.setAttribute('fetchpriority','low');
    img.style.objectFit=item.fit==='contain'?'contain':'cover';
    img.style.objectPosition=['top','bottom'].includes(item.position)?item.position:'center';
    img.addEventListener('error',()=>{
      card.hidden=true;
      // A late error from a replaced render must not hide the current collection.
      if(card.parentElement===container){
        container.hidden=!Array.from(container.children).some(child=>!child.hidden);
      }
    });
    img.src=item.image;
    const title=document.createElement('h2');title.textContent=item.title;
    const body=document.createElement('div');body.className='imageBannerBody';
    body.append(title);card.append(img,body);
    if(item.text){const p=document.createElement('p');p.textContent=item.text;body.append(p);}
    const label=item.action_label?.trim();
    if(label){
      const action=document.createElement('a');action.className='button primary';
      const category=item.action_category_id;
      action.href=category&&populatedCategories.has(category)
        ? '/?'+new URLSearchParams({category})+'#catalogStart'
        : '#catalogStart';
      action.textContent=label;
      const actions=document.createElement('div');actions.className='imageBannerActions';actions.append(action);body.append(actions);
    }
    container.append(card);
  }
  container.hidden=!container.childElementCount;
}
