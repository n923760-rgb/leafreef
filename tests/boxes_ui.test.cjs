const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const script=fs.readFileSync(path.join(__dirname,'../app/static/shared-ui.js'),'utf8')+'\n'+fs.readFileSync(path.join(__dirname,'../app/static/boxes.js'),'utf8');
function fixture(plans,cities){
  const nodes=new Map();
  const element=tag=>({tagName:String(tag).toUpperCase(),className:'',textContent:'',innerHTML:'',hidden:false,value:'',checked:false,disabled:false,type:'',dataset:{},children:[],options:[],
    classList:{add(){},remove(){},toggle(){},contains(){return false;}},
    setAttribute(name,value){this[name]=value;},removeAttribute(name){delete this[name];},getAttribute(name){return this[name]??null;},
    addEventListener(event,listener){this['on_'+event]=listener;},
    add(...children){this.append(...children);},
    append(...children){for(const child of children){this.children.push(child);if(child&&child._option)this.options.push(child);}},
    replaceChildren(...children){this.children=children;this.options=children.filter(c=>c&&c._option);},
    closest(){return null;},querySelector(){return null;},querySelectorAll(){return [];},
    getBoundingClientRect(){return {top:0,bottom:0};}
  });
  const Option=function(text,value){this.text=text;this.textContent=text;this.value=value??'';this.disabled=false;this.selected=false;this.dataset={};this._option=true;};
  const node=id=>{if(!nodes.has(id))nodes.set(id,element('div'));return nodes.get(id);};
  const document={getElementById:node,createElement:element,querySelectorAll:()=>[],body:element('body'),title:''};
  const location={pathname:'/boxes',href:'https://leafreef.shop/boxes'};
  const data={shop_active:true,contact_url:'https://wa.me/966596211280',products:[],cities,subscription_offers:{mode:'inquiry',headline:'اشتراكات',description:'باقات',plans}};
  const context=vm.createContext({Intl,Option,document,location,localStorage:{getItem:()=>null,setItem(){}},navigator:{},window:{},
    fetch:async()=>({ok:true,json:async()=>data})});
  vm.runInContext(script,context);
  return {node,data};
}
const tick=()=>new Promise(r=>setImmediate(r));
const plan=(extra={})=>({id:'p1',name:'بوكس تجريبي',description:'بصل\nطماط\nبطاطس',cadence:'weekly',deliveries:1,price_halalas:4500,delivery_included:true,enabled:true,...extra});
const cities=[{id:'c1',city:'أبها',fee_halalas:1000},{id:'c2',city:'خميس مشيط',fee_halalas:1500}];

test('included-delivery box copy does not contradict the price and shows included delivery',async()=>{
  const {node}=fixture([plan({delivery_included:true})],cities);
  await tick();
  assert.match(node('planNote').textContent,/شامل التوصيل/);
  assert.equal(node('estShip').textContent,'مشمول');
  assert.match(node('readyNote').textContent,/للتأكد من التغطية/);
  assert.match(node('stickyTotal').textContent,/شامل التوصيل/);
  assert.doesNotMatch(node('stickyTotal').textContent,/\+ التوصيل/);
});

test('included-delivery box recalculates to zero shipping after city selection',async()=>{
  const {node}=fixture([plan({delivery_included:true})],cities);
  await tick();
  node('citySelect').value='c1';
  node('citySelect').on_change();
  assert.equal(node('estShip').textContent,'٠٫٠٠ ر.س');
  assert.match(node('estTotal').textContent,/٤٥٫٠٠/);
  assert.match(node('stickyTotal').textContent,/٤٥٫٠٠/);
  assert.match(node('inquiryLink').href,/^https:\/\/wa\.me\/966596211280\?text=/);
  assert.match(decodeURIComponent(node('inquiryLink').href),/شامل التوصيل/);
});

test('non-included plan keeps calculated delivery wording and adds city fee',async()=>{
  const {node}=fixture([plan({delivery_included:false})],cities);
  await tick();
  assert.match(node('planNote').textContent,/يُحسب حسب المدينة/);
  assert.equal(node('estShip').textContent,'يُحدد بالمدينة');
  assert.match(node('stickyTotal').textContent,/\+ التوصيل/);
  node('citySelect').value='c2';
  node('citySelect').on_change();
  assert.equal(node('estShip').textContent,'١٥٫٠٠ ر.س');
  assert.match(node('estTotal').textContent,/٦٠٫٠٠/);
});

test('single weekly box without choices does not promise ingredient selection',async()=>{
  const {node}=fixture([plan({delivery_included:true})],cities);
  await tick();
  assert.equal(node('choicesTitle').textContent,'٢ · حدد مدينة التوصيل');
  assert.doesNotMatch(node('builderNote').textContent,/اختياراتك/);
  assert.equal(node('pickStatus').hidden,true);
  assert.equal(node('infoCadenceText').textContent,'باقات أسبوعية');
  assert.equal(node('subsCadenceBadge').textContent,'أسبوعي');
  assert.equal(node('infoChoicesText').textContent,'مكونات كل بوكس موضحة في بطاقته');
  assert.equal(node('infoDeliveryText').textContent,'شامل التوصيل ضمن المدن المتاحة');
  assert.deepEqual(node('contentsList').children.map(row=>row.children[0]?.textContent||row.textContent),['بصل','طماط','بطاطس']);
});

test('box with customer choices keeps selection wording and shows pick status',async()=>{
  const selection={pick_count:1,choices:[{product_id:'p1',name:'طماطم',weight:100,unit:'جم',quantity:1}]};
  const {node}=fixture([plan({selection})],cities);
  await tick();
  assert.equal(node('choicesTitle').textContent,'٢ · اختر مكوناتك');
  assert.match(node('builderNote').textContent,/اختياراتك/);
  assert.equal(node('pickStatus').hidden,false);
  assert.match(node('infoChoicesText').textContent,/تختار المكونات/);
});

test('box summary separates cadence, delivery count and one-time purchase wording',async()=>{
  const {node}=fixture([plan({purchase_type:'one_time',delivery_included:true})],cities);
  await tick();
  const card=node('planList').children[0];
  const small=card.children.find(child=>child.tagName==='SMALL');
  assert.ok(small,'expected plan summary line');
  assert.equal(small.textContent,'باقة أسبوعية · توصيلة واحدة · طلب لمرة واحدة · شامل التوصيل');
  assert.doesNotMatch(small.textContent,/أسبوعياً/);
});
