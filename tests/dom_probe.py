"""Optional Node-based DOM stub. Evaluates production JS, no network or browser."""
import subprocess,json
from skydost.cdp import DOM_SNAPSHOT_JS
from skydost.pointer import PROBE
js="""
const assert=require('node:assert/strict');
const window=globalThis,location={href:'https://www.google.com/search?q=score'};
let listener;
Object.assign(window,{innerWidth:1200,innerHeight:800,devicePixelRatio:1.25,scrollY:100,addEventListener(k,v){listener=v},setTimeout(){}});
const attrs={};
const el={tagName:'A',href:'https://www.cricbuzz.com/',innerText:'Live Cricket Score | Cricbuzz',
getBoundingClientRect:()=>({left:50,right:300,top:20,bottom:80,width:250,height:60}),
getAttribute:k=>attrs[k],setAttribute:(k,v)=>attrs[k]=v,closest:()=>null,querySelector:()=>true,
scrollIntoView(){},contains:v=>v===el,matches:()=>true};
const getComputedStyle=()=>({display:'block',visibility:'visible'});
const document={title:'Google Search',visibilityState:'visible',querySelectorAll:sel=>sel.startsWith('[data-skydost') && !sel.includes(attrs['data-skydost-id'])?[]:[el],elementFromPoint:()=>el};
const snapshot=()=>JSON.parse(eval(SNAP));
const s=snapshot(),e=s.elements[0];
const probe=mode=>eval(PROBE.replace('ARGS',JSON.stringify([e.id,s.url,s.title,e.href,mode,e.label])));
assert.equal(snapshot().elements[0].id,e.id);
document.title='Changed title';
const [x,y]=probe('init');
listener({isTrusted:false,clientX:x,clientY:y});
assert.equal(probe('hit'),false);
listener({isTrusted:true,clientX:x,clientY:y});
snapshot();
assert.equal(probe('hit'),true);
listener({isTrusted:true,clientX:x+58,clientY:y-9});
assert.equal(probe('hit'),true);
listener({isTrusted:true,clientX:301,clientY:y});
assert.equal(probe('hit'),false);
el.href='https://example.org';
assert.equal(probe('hit'),null);
el.href=e.href;
document.visibilityState='hidden';
assert.equal(probe('init'),null);
document.visibilityState='visible';
location.hostname='web.whatsapp.com';
location.href='https://web.whatsapp.com/';
const contact={title:'Alex 🎀',innerText:'Alex'};
const chat={...el,tagName:'DIV',href:'',matches:()=>false,querySelector:()=>contact,contains:()=>false};
document.querySelectorAll=sel=>sel.startsWith('li[')?[chat]:[];
const result=snapshot().elements;
assert.equal(result.length,1);
assert.equal(result[0].label,'Alex 🎀');
assert.equal(result[0].kind,'chat');
location.hostname='chatgpt.com';
location.href='https://chatgpt.com/';
const field={...el,id:'prompt-textarea',isContentEditable:true,tagName:'DIV',innerText:'',textContent:'',href:'',querySelector:()=>null};
const send={...el,tagName:'BUTTON',innerText:'',href:'',getAttribute:k=>k==='data-testid'?'send-button':null,querySelector:()=>null};
document.querySelectorAll=()=>[field,send];
assert.deepEqual(snapshot().elements.map(e=>e.label),['Type a message','Send']);
console.log('PASS WhatsApp chat and ChatGPT composer and Send selectors on stub DOM');
console.log('PASS production snapshot + hover JS in simulated DOM');
"""
subprocess.run(['node','-e','const SNAP='+json.dumps(DOM_SNAPSHOT_JS)+',PROBE='+json.dumps(PROBE)+';'+js],check=True)
