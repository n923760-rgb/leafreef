const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const script=fs.readFileSync(path.join(__dirname,'../app/static/shared-ui.js'),'utf8')+'\n'+fs.readFileSync(path.join(__dirname,'../app/static/shop-catalog.js'),'utf8')+'\n'+fs.readFileSync(path.join(__dirname,'../app/static/search.js'),'utf8');
const catalog={
  contact_url:'https://wa.me/966500000000',
  categories:[{id:'basics',name:'أساسيات',emoji:'🌱'}],
  products:[
    {id:'tomato',name:'طماطم',cat:'basics',price_halalas:650,enabled:true,image:'/static/assets/tomato.webp',unit:'كجم',weight:1},
    {id:'garlic',name:'ثوم',cat:'basics',price_halalas:900,enabled:true,image:'javascript:alert(1)',emoji:'🧄'},
    {id:'hidden',name:'طماطم مخفي',cat:'basics',price_halalas:100,enabled:false},
  ],
};
async function fixture(query=''){
  const nodes=new Map();
  const element=tag=>({tagName:tag,className:'',textContent:'',hidden:true,children:[],href:'',src:'',alt:'',
    setAttribute(name,value){this[name]=value;},
    addEventListener(event,listener){this['on_'+event]=listener;},
    replaceChildren(...children){this.children=children;},
    append(...children){this.children.push(...children);}
  });
  const node=id=>{if(!nodes.has(id))nodes.set(id,element('div'));return nodes.get(id);};
  const location={origin:'https://leafreef.shop',href:'https://leafreef.shop/search'+(query?'?q='+encodeURIComponent(query):''),pathname:'/search',search:query?'?q='+encodeURIComponent(query):''};
  const replaced=[];
  const context=vm.createContext({Intl,URL,location,
    history:{replaceState:(_s,_t,url)=>{replaced.push(url);const u=new URL(url,'https://leafreef.shop');location.pathname=u.pathname;location.search=u.search;location.href=u.href;}},
    document:{getElementById:node,createElement:element},
    fetch:async()=>({ok:true,json:async()=>catalog}),
  });
  vm.runInContext(script,context);
  await new Promise(r=>setImmediate(r));
  const type=value=>{node('searchInput').value=value;node('searchInput').on_input({target:{value}});};
  return {node,location,replaced,type};
}
const cardNames=e=>e.children.map(card=>card.children[1].children[0].textContent);
test('search page starts empty and renders ranked results with standalone product links',async()=>{
  const {node,type}=await fixture();
  assert.equal(node('searchEmpty').hidden,false);
  assert.equal(node('searchEmptyTitle').textContent,'ابدأ البحث');
  assert.equal(node('searchStatus').hidden,true);
  type('طماطم');
  assert.equal(node('searchEmpty').hidden,true);
  const cards=node('searchGrid').children;
  assert.equal(cards.length,1);
  assert.equal(cardNames(node('searchGrid'))[0],'طماطم');
  const link=cards[0].children[0];
  assert.equal(link.href,'/product/tomato');
  assert.match(node('searchStatus').textContent,/١/);
  assert.equal(node('searchStatus').hidden,false);
});
test('search page shows a no-results state for unmatched queries',async()=>{
  const {node,type}=await fixture();
  type('كيوي');
  assert.equal(node('searchGrid').children.length,0);
  assert.equal(node('searchEmpty').hidden,false);
  assert.equal(node('searchEmptyTitle').textContent,'لا توجد نتائج');
  assert.match(node('searchEmptyText').textContent,/كيوي/);
});
test('search input updates the query string and drops disabled products',async()=>{
  const {node,location,replaced,type}=await fixture();
  type('طماطم');
  assert.match(replaced.at(-1),/\/search\?q=/);
  assert.match(decodeURIComponent(location.search),/q=طماطم/);
  type('');
  assert.equal(replaced.at(-1),'/search');
  assert.equal(node('searchEmpty').hidden,false);
});
test('search page rejects unsafe contact and image values',async()=>{
  const {node,type}=await fixture();
  type('ثوم');
  const card=node('searchGrid').children[0];
  assert.equal(card.children[0].children[0].className,'categoryCardEmoji');
  assert.equal(node('footerContact').href,'https://wa.me/966500000000');
  assert.equal(node('footerContact').hidden,false);
});
