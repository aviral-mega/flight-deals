/* Aviral One: Finance tab. This file is public, so it holds no personal data. The figures live in an Excel file in the
   owner's Google Drive and in a copy on the phone; a small Google Apps Script in the owner's own account carries them. */
(function(){'use strict';
/* ---------- small helpers ---------- */
const LS={get(k,d){try{const v=JSON.parse(localStorage.getItem(k));return v==null?d:v}catch(e){return d}},set(k,v){try{localStorage.setItem(k,JSON.stringify(v));return true}catch(e){return false}},del(k){try{localStorage.removeItem(k)}catch(e){}}};
const esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const $=s=>document.querySelector(s);
const MON=['January','February','March','April','May','June','July','August','September','October','November','December'];
const b64=u=>{let s='';for(let i=0;i<u.length;i+=32768)s+=String.fromCharCode.apply(null,u.subarray(i,i+32768));return btoa(s)};
const ub64=s=>{const b=atob(s),u=new Uint8Array(b.length);for(let i=0;i<b.length;i++)u[i]=b.charCodeAt(i);return u};
/* dates are Excel day numbers (1 = 1 Jan 1900), so there is no time zone to get wrong */
const E0=Date.UTC(1899,11,30),ser=(y,m,d)=>Math.round((Date.UTC(y,m-1,d)-E0)/864e5),dobj=n=>new Date(E0+Math.floor(n)*864e5);
const iso=n=>dobj(n).toISOString().slice(0,10),fromIso=s=>{const m=/^(\d{4})-(\d\d)-(\d\d)$/.exec(s||'');return m?ser(+m[1],+m[2],+m[3]):null};
const today=()=>{const d=new Date();return ser(d.getFullYear(),d.getMonth()+1,d.getDate())};
const dtx=n=>{if(n==null)return'\u2013';const d=dobj(n);return d.getUTCDate()+' '+MON[d.getUTCMonth()].slice(0,3)+' '+d.getUTCFullYear()};
const dmy=n=>{const s=iso(n);return s.slice(8)+'/'+s.slice(5,7)+'/'+s.slice(0,4)};
const addY=(n,y)=>{const d=dobj(n);return ser(d.getUTCFullYear()+y,d.getUTCMonth()+1,d.getUTCDate())};
const toDate=v=>{if(typeof v==='number')return v>20000&&v<90000?Math.floor(v):null;const m=/^\s*(\d{1,2})\/(\d{1,2})\/(\d{2,4})\b/.exec(String(v||''));if(!m||+m[2]>12||+m[1]>31)return null;return ser(+m[3]<100?2000+ +m[3]:+m[3],+m[2],+m[1])};
const inWords=n=>{const d=n-today();return d===0?'today':d===1?'tomorrow':d===-1?'yesterday':d>0?(d<60?'in '+d+' days':'in '+Math.round(d/30.4)+' months'):(-d<60?-d+' days ago':Math.round(-d/30.4)+' months ago')};
let HIDE=LS.get('fin-hide',false);
const inr=v=>(v<0?'-':'')+'\u20B9'+Math.abs(Math.round(v)).toLocaleString('en-IN'),rs=v=>HIDE?'\u20B9 \u2022\u2022\u2022\u2022':inr(v);
const nice=s=>String(s||'').toLowerCase().replace(/(^|[\s(\/-])([a-z])/g,(m,a,b)=>a+b.toUpperCase()).trim();
const num=s=>{const t=String(s).replace(/[\u20B9,\s]/g,'');return t!==''&&/^-?\d*\.?\d+$/.test(t)?+t:null};
const say=(t,ms)=>{const e=$('#toast');e.textContent=t;e.classList.add('show');clearTimeout(e._t);e._t=setTimeout(()=>e.classList.remove('show'),ms||3500)};

/* ---------- zip ---------- */
const pipe=async(d,S)=>new Uint8Array(await new Response(new Blob([d]).stream().pipeThrough(new S('deflate-raw'))).arrayBuffer());
const CT=(()=>{const t=new Uint32Array(256);for(let i=0;i<256;i++){let c=i;for(let k=0;k<8;k++)c=c&1?0xEDB88320^(c>>>1):c>>>1;t[i]=c>>>0}return t})();
const crc=u=>{let c=0xFFFFFFFF;for(let i=0;i<u.length;i++)c=CT[(c^u[i])&255]^(c>>>8);return(c^0xFFFFFFFF)>>>0};
function unzip(u){const v=new DataView(u.buffer,u.byteOffset,u.length);let e=u.length-22;while(e>=0&&v.getUint32(e,true)!==0x06054b50)e--;if(e<0)throw new Error('This is not an Excel (.xlsx) file.');
 const n=v.getUint16(e+10,true);let p=v.getUint32(e+16,true);const out=new Map();
 for(let i=0;i<n;i++){const nl=v.getUint16(p+28,true),lo=v.getUint32(p+42,true),cs=v.getUint32(p+20,true),name=new TextDecoder().decode(u.subarray(p+46,p+46+nl)),st=lo+30+v.getUint16(lo+26,true)+v.getUint16(lo+28,true);
  out.set(name,{m:v.getUint16(p+10,true),crc:v.getUint32(p+16,true),size:v.getUint32(p+24,true),raw:u.subarray(st,st+cs)});p+=46+nl+v.getUint16(p+30,true)+v.getUint16(p+32,true)}
 return out}
const inflate=async z=>z.m===8?pipe(z.raw,DecompressionStream):z.raw;
async function rezip(Z){const parts=[],cd=[];let off=0;
 for(const[name,z]of Z){if(z.neu){z.crc=crc(z.neu);z.size=z.neu.length;z.raw=await pipe(z.neu,CompressionStream);z.m=8;delete z.neu}
  const nb=new TextEncoder().encode(name),h=(sig,x)=>{const b=new Uint8Array((x?46:30)+nb.length),v=new DataView(b.buffer);v.setUint32(0,sig,true);let o=4;if(x){v.setUint16(o,20,true);o+=2}v.setUint16(o,20,true);v.setUint16(o+2,0x800,true);v.setUint16(o+4,z.m,true);v.setUint16(o+6,0,true);v.setUint16(o+8,0x5821,true);v.setUint32(o+10,z.crc,true);v.setUint32(o+14,z.raw.length,true);v.setUint32(o+18,z.size,true);v.setUint16(o+22,nb.length,true);if(x)v.setUint32(42,off,true);b.set(nb,x?46:30);return b};
  cd.push(h(0x02014b50,true));const l=h(0x04034b50,false);parts.push(l,z.raw);off+=l.length+z.raw.length}
 const cl=cd.reduce((a,b)=>a+b.length,0),e=new Uint8Array(22),v=new DataView(e.buffer);v.setUint32(0,0x06054b50,true);v.setUint16(8,cd.length,true);v.setUint16(10,cd.length,true);v.setUint32(12,cl,true);v.setUint32(16,off,true);
 return new Uint8Array(await new Blob([...parts,...cd,e]).arrayBuffer())}

/* ---------- the workbook: read, change single cells, keep everything else exactly as it was ---------- */
const NS='http://schemas.openxmlformats.org/spreadsheetml/2006/main',RN='http://schemas.openxmlformats.org/officeDocument/2006/relationships';
const c2n=c=>{let n=0;for(const x of c)n=n*26+x.charCodeAt(0)-64;return n},n2c=n=>{let s='';while(n>0){s=String.fromCharCode(65+(n-1)%26)+s;n=Math.floor((n-1)/26)}return s};
const rc=ref=>{const m=/^\$?([A-Z]+)\$?(\d+)$/.exec(ref);return[+m[2],c2n(m[1])]},ref=(r,c)=>n2c(c)+r;
const HIST='HISTORY',HHEAD=['When','What','Change','Before','After'],ACC='ACCOUNTS',AHEAD=['ACCOUNT','TYPE','DATE','DETAILS','I PAID','THEY PAID','STATUS'];
class Book{
 static async open(u8){const b=new Book();b.Z=unzip(u8);const T=async n=>b.Z.has(n)?new TextDecoder().decode(await inflate(b.Z.get(n))):'',X=async n=>{const t=await T(n);if(!t)return null;const d=new DOMParser().parseFromString(t,'application/xml');if(d.querySelector('parsererror'))throw new Error('Could not read '+n);return d};
  b.wb=await X('xl/workbook.xml');b.rel=await X('xl/_rels/workbook.xml.rels');b.ct=await X('[Content_Types].xml');if(!b.wb||!b.rel||!b.ct)throw new Error('This is not an Excel (.xlsx) file.');
  const R={};for(const r of b.rel.documentElement.children)R[r.getAttribute('Id')]=r.getAttribute('Target');
  const ss=await X('xl/sharedStrings.xml');b.ss=ss?[...ss.documentElement.children].filter(e=>e.localName==='si').map(si=>[...si.getElementsByTagNameNS(NS,'t')].filter(t=>t.parentNode.localName!=='rPh').map(t=>t.textContent).join('')):[];
  const st=await X('xl/styles.xml');b.dates=new Set();if(st){const F={};for(const f of st.getElementsByTagNameNS(NS,'numFmt'))F[f.getAttribute('numFmtId')]=f.getAttribute('formatCode');const xs=st.getElementsByTagNameNS(NS,'cellXfs')[0];
   if(xs)[...xs.children].forEach((x,i)=>{const id=+x.getAttribute('numFmtId');if(id>=14&&id<=22||F[id]&&/[dy]/i.test(F[id].replace(/\[[^\]]*\]|"[^"]*"|\\./g,'')))b.dates.add(i)})}
  b.sheets=[];for(const s of b.wb.getElementsByTagNameNS(NS,'sheet')){const t=R[s.getAttributeNS(RN,'id')]||'',path=t[0]==='/'?t.slice(1):'xl/'+t;const doc=await X(path);if(!doc||doc.documentElement.localName!=='worksheet')continue;b.sheets.push(b.index({name:s.getAttribute('name'),path,doc}))}
  return b}
 index(s){s.data=s.doc.getElementsByTagNameNS(NS,'sheetData')[0];s.rows=new Map();s.cells=new Map();for(const r of s.data.children){s.rows.set(+r.getAttribute('r'),r);for(const c of r.children)s.cells.set(c.getAttribute('r'),c)}return s}
 sheet(n){return this.sheets.find(s=>s.name===n)}
 kid(c,n){for(const k of c.children)if(k.localName===n)return k;return null}
 formula(s,r){const c=s&&s.cells.get(r),f=c&&this.kid(c,'f');return f?f.textContent:null}
 val(s,r){const c=s&&s.cells.get(r);if(!c)return'';const t=c.getAttribute('t');if(t==='inlineStr'){const i=this.kid(c,'is');return i?i.textContent:''}const v=this.kid(c,'v');if(!v||v.textContent==='')return'';if(t==='s')return this.ss[+v.textContent]||'';if(t==='str'||t==='e')return v.textContent;if(t==='b')return v.textContent==='1';return +v.textContent}
 /* what a person typed: a formula, a number or a text */
 raw(s,r){const f=this.formula(s,r);return f?'='+f:this.val(s,r)}
 isDate(s,r){const c=s&&s.cells.get(r);return!!c&&this.dates.has(+c.getAttribute('s')||0)}
 cell(s,r){let c=s.cells.get(r);if(c)return c;const[rn,cn]=rc(r);let row=s.rows.get(rn);
  if(!row){row=s.doc.createElementNS(NS,'row');row.setAttribute('r',rn);let nx=null;for(const x of s.data.children)if(+x.getAttribute('r')>rn){nx=x;break}s.data.insertBefore(row,nx);s.rows.set(rn,row)}
  c=s.doc.createElementNS(NS,'c');c.setAttribute('r',r);let nx=null;for(const x of row.children)if(rc(x.getAttribute('r'))[1]>cn){nx=x;break}row.insertBefore(c,nx);s.cells.set(r,c);return c}
 set(s,r,v,like){const c=this.cell(s,r),had=this.formula(s,r);if(like&&s.cells.get(like)&&s.cells.get(like).getAttribute('s'))if(!c.getAttribute('s')||!this.dates.has(+c.getAttribute('s')))c.setAttribute('s',s.cells.get(like).getAttribute('s'));
  [...c.children].forEach(k=>k.remove());c.removeAttribute('t');const E=(n,t)=>{const e=s.doc.createElementNS(NS,n);e.textContent=t;c.appendChild(e);return e};
  if(typeof v==='number')E('v',String(v));else if(typeof v==='string'&&v[0]==='='&&v.length>1)E('f',v.slice(1));else if(v!==''&&v!=null){c.setAttribute('t','inlineStr');const i=s.doc.createElementNS(NS,'is'),t=s.doc.createElementNS(NS,'t');t.textContent=v;if(/^\s|\s$/.test(v))t.setAttributeNS('http://www.w3.org/XML/1998/namespace','xml:space','preserve');i.appendChild(t);c.appendChild(i)}
  s.dirty=true;if(had&&!(typeof v==='string'&&v[0]==='='))this.dropChain()}
 dropChain(){if(!this.Z.delete('xl/calcChain.xml'))return;for(const d of[this.rel,this.ct])for(const e of[...d.documentElement.children])if(/calcChain/.test((e.getAttribute('Target')||'')+(e.getAttribute('PartName')||'')))e.remove();this.meta=true}
 add(name){let i=1;while(this.Z.has('xl/worksheets/sheet'+i+'.xml'))i++;let k=1;const ids=[...this.rel.documentElement.children].map(e=>e.getAttribute('Id'));while(ids.indexOf('rIdA'+k)>=0)k++;
  const path='xl/worksheets/sheet'+i+'.xml',doc=new DOMParser().parseFromString('<worksheet xmlns="'+NS+'"><cols><col min="1" max="1" width="17" customWidth="1"/><col min="2" max="5" width="38" customWidth="1"/></cols><sheetData/></worksheet>','application/xml');
  const r=this.rel.createElementNS(this.rel.documentElement.namespaceURI,'Relationship');r.setAttribute('Id','rIdA'+k);r.setAttribute('Type',RN+'/worksheet');r.setAttribute('Target','worksheets/sheet'+i+'.xml');this.rel.documentElement.appendChild(r);
  const o=this.ct.createElementNS(this.ct.documentElement.namespaceURI,'Override');o.setAttribute('ContentType','application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml');o.setAttribute('PartName','/'+path);this.ct.documentElement.appendChild(o);
  const all=[...this.wb.getElementsByTagNameNS(NS,'sheet')],e=this.wb.createElementNS(NS,'sheet');e.setAttribute('name',name);e.setAttribute('sheetId',Math.max(0,...all.map(x=>+x.getAttribute('sheetId')||0))+1);e.setAttributeNS(RN,'r:id','rIdA'+k);all[0].parentNode.appendChild(e);
  this.Z.set(path,{});this.meta=true;const s=this.index({name,path,doc,dirty:true});this.sheets.push(s);return s}
 last(s){let m=0;for(const[r,c]of s.cells)if(c.children.length)m=Math.max(m,rc(r)[0]);return m}
 log(row,tab){const N=tab||HIST;let s=this.sheet(N);if(!s){s=this.add(N);(tab?AHEAD:HHEAD).forEach((h,i)=>this.set(s,ref(1,i+1),h))}const n=this.last(s);for(let r=2;r<=n;r++)if(row.every((x,i)=>String(this.val(s,ref(r,i+1)))===String(x)))return;row.forEach((x,i)=>{if(x!=='')this.set(s,ref(n+1,i+1),x)})}
 /* work the formulas out again, so the file is right in every viewer. An unknown function keeps its old value. */
 recalc(){const memo=new Map(),busy=new Set(),B=this;let odd=false;
  const get=(s,r)=>{const f=B.formula(s,r);if(!f)return B.val(s,r);const k=s.name+'!'+r;if(memo.has(k))return memo.get(k);if(busy.has(k))throw new Error('loop');busy.add(k);let v;try{v=calc(s,f)}finally{busy.delete(k)}memo.set(k,v);return v};
  const calc=(s0,f)=>{const T=f.match(/'(?:[^']|'')+'!|[A-Za-z_][\w.]*!|\$?[A-Za-z]{1,3}\$?\d+(?![\w(])|[A-Za-z][\w.]*|\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+|\S/g)||[];let i=0;const bad=()=>{throw new Error('odd')},N=v=>{if(Array.isArray(v))bad();if(v==='')return 0;if(typeof v!=='number')bad();return v};
   const sum=()=>{let a=N(term());while(T[i]==='+'||T[i]==='-')a=T[i++]==='+'?a+N(term()):a-N(term());return a};
   const term=()=>{let a=N(un());while(T[i]==='*'||T[i]==='/'){if(T[i++]==='*')a*=N(un());else{const d=N(un());if(!d)bad();a/=d}}return a};
   const un=()=>{if(T[i]==='-'){i++;return-N(un())}if(T[i]==='+'){i++;return un()}let a=prim();while(T[i]==='%'){i++;a=N(a)/100}return a};
   const prim=()=>{let t=T[i++];if(t==null)bad();if(t==='('){const a=sum();if(T[i++]!==')')bad();return a}if(/^[\d.]/.test(t))return+t;let s=s0;if(/!$/.test(t)){s=B.sheet(t.slice(0,-1).replace(/^'|'$/g,'').replace(/''/g,"'"));if(!s)bad();t=T[i++]}
    if(/^\$?[A-Za-z]{1,3}\$?\d+$/.test(t)){const a=t.toUpperCase().replace(/\$/g,'');if(T[i]!==':')return get(s,a);i++;const z=T[i++].toUpperCase().replace(/\$/g,''),[r1,c1]=rc(a),[r2,c2]=rc(z),o=[];for(let r=r1;r<=r2;r++)for(let c=c1;c<=c2;c++)o.push(get(s,ref(r,c)));return o}
    const fn=t.toUpperCase();if(T[i]!=='('||['SUM','MIN','MAX','AVERAGE','COUNT','ROUND','ABS'].indexOf(fn)<0)bad();i++;const A=[];while(T[i]!==')'){const j=i;let v=un();if(Array.isArray(v)){}else{i=j;v=sum()}A.push(v);if(T[i]===',')i++;else if(T[i]!==')')bad()}i++;
    if(fn==='ROUND')return Math.round(N(A[0])*10**(A[1]||0))/10**(A[1]||0);if(fn==='ABS')return Math.abs(N(A[0]));const L=A.flat().filter(x=>typeof x==='number'),S=L.reduce((a,b)=>a+b,0);return fn==='SUM'?S:fn==='COUNT'?L.length:!L.length?0:fn==='AVERAGE'?S/L.length:L.reduce((a,b)=>fn==='MIN'?Math.min(a,b):Math.max(a,b))};
   if(T.length&&/^=/.test(T[0]))i++;const v=prim0();if(i<T.length)bad();return v;function prim0(){const j=i,only=T.length-i===1||/!$/.test(T[i])&&T.length-i===2;if(only)return prim();i=j;return sum()}};
  for(const s of this.sheets)for(const[r,c]of s.cells){const f=this.kid(c,'f');if(!f||!f.textContent)continue;let v;try{v=get(s,r)}catch(e){odd=true;continue}
   const old=this.val(s,r);if(typeof v==='number'?typeof old==='number'&&Math.abs(old-v)<1e-6*Math.max(1,Math.abs(v)):old===v||(v===''&&old===0))continue;
   let e=this.kid(c,'v');if(!e){e=s.doc.createElementNS(NS,'v');c.appendChild(e)}if(v===''){v=0}if(typeof v==='string')c.setAttribute('t','str');else c.removeAttribute('t');e.textContent=String(v);s.dirty=true}
  if(odd&&this.sheets.some(s=>s.dirty)){let p=this.wb.getElementsByTagNameNS(NS,'calcPr')[0];if(p){p.setAttribute('fullCalcOnLoad','1');this.meta=true}}}
 async save(){const S=d=>{let t=new XMLSerializer().serializeToString(d);if(!/^<\?xml/.test(t))t='<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'+t;return new TextEncoder().encode(t)};
  for(const s of this.sheets)if(s.dirty){this.sizeRef(s);this.Z.get(s.path).neu=S(s.doc);s.dirty=false}
  if(this.meta){this.Z.get('xl/workbook.xml').neu=S(this.wb);this.Z.get('xl/_rels/workbook.xml.rels').neu=S(this.rel);this.Z.get('[Content_Types].xml').neu=S(this.ct);this.meta=false}
  return rezip(this.Z)}
 sizeRef(s){const d=s.doc.getElementsByTagNameNS(NS,'dimension')[0];if(d)d.remove()}
 /* where the headings stand. If this changes, rows were added or moved, and a waiting change may point at the wrong cell */
 shape(n){const s=this.sheet(n);if(!s)return'';let h=5381;for(const[r]of s.cells){const v=this.val(s,r);if(typeof v==='string'&&/^\s*(month|sr\.|install|total|e-tdr|investment d|policy no|amount|description|remaining)/i.test(v))for(const ch of r+v.trim())h=(h*33^ch.charCodeAt(0))>>>0}return h.toString(36)}
}

/* ---------- understand the sheet: by its headings, not by names or cell numbers ---------- */
function read(B){const M={fds:[],slots:[],oldFds:[],pol:[],com:[],buys:[],acc:[],hist:[],sum:{},checks:[]},t0=today();
 for(const s of B.sheets){const V=(r,c)=>c>0&&r>0?B.val(s,ref(r,c)):'',tx=(r,c)=>String(V(r,c)).trim();
  if(s.name===HIST){for(let r=2,n=B.last(s);r<=n;r++){const x=HHEAD.map((_,i)=>tx(r,i+1));if(x[1])M.hist.push(x)}M.hist.reverse();continue}
  if(tx(1,1).toUpperCase()==='ACCOUNT'&&tx(1,4).toUpperCase()==='DETAILS'){for(let r=2,n=B.last(s);r<=n;r++){const nm=tx(r,1);if(!nm)continue;let a=M.acc.find(x=>x.name===nm);if(!a)M.acc.push(a={sheet:s.name,name:nm,shared:/shared/i.test(tx(r,2)),rows:[]});const n0=c=>typeof V(r,c)==='number'?V(r,c):0,st=tx(r,7),dv=V(r,3);
    a.rows.push({s:s.name,d:toDate(dv),dt:typeof dv==='string'&&toDate(dv)==null?dv:'',t:tx(r,4),me:n0(5),they:n0(6),st,plan:/^(to pay|planned)/i.test(st),aRef:ref(r,5),stRef:ref(r,7)})}
   M.acc.filter(a=>a.sheet===s.name).forEach(a=>{const L=a.rows.filter(x=>!x.plan);a.me=L.reduce((t,x)=>t+x.me,0);a.they=L.reduce((t,x)=>t+x.they,0);a.bal=a.me-a.they;a.more=a.rows.reduce((t,x)=>t+(x.plan?x.me-(a.shared?0:x.they):0),0);a.due=a.rows.filter(x=>/^to pay/i.test(x.st)&&x.me)});continue}
  const pts=[...s.cells.keys()].map(rc);let od=0;for(const[r,c]of pts)if(tx(r,c).toUpperCase()==='OD'&&r<8)od=c;
  const blocks=[],heads=[];
  for(const[r,c]of pts){const v=tx(r,c);if(!v)continue;const U=v.toUpperCase();
   if(U==='MONTH'&&MON.some(m=>m.toUpperCase()===tx(r,c+1).toUpperCase())){const f={sheet:s.name,bank:s.name,month:MON.findIndex(m=>m.toUpperCase()===tx(r,c+1).toUpperCase()),ref:{}};
    for(let k=r+1;k<r+10;k++){const L=tx(k,c).toLowerCase(),K=/^e-?tdr|account/.test(L)?'acct':/^investment d/.test(L)?'inv':/^maturity d/.test(L)?'mat':/^investment a/.test(L)?'amt':/^maturity a/.test(L)?'pay':/^interest/.test(L)?'int':L==='month'?'end':'';if(K==='end')break;if(!K)continue;const x=V(k,c+1);f.ref[K]=ref(k,c+1);f[K]=K==='acct'?String(x||''):K==='inv'||K==='mat'?toDate(x):typeof x==='number'?x:null;
     if(K==='acct'&&od){f.ref.od=ref(k,od);f.od=typeof V(k,od)==='number'?V(k,od):null;f.ref.rem=ref(k,od+1);f.rem=tx(k,od+1)}}
    if(f.ref.amt&&f.ref.mat){f.int=f.pay&&f.amt?f.pay-f.amt:0;blocks.push(f)}}
   else if(/^SR\.?\s*\/?\s*YEAR/.test(U)){const T={c,rows:[],inc:/cash|income/i.test(tx(r,c+1))};for(let k=r+1,gap=0;k<r+70&&gap<3;k++){const d=toDate(V(k,c+1)),a=V(k,c+2);if(d==null){gap++;continue}gap=0;T.rows.push({s:s.name,n:tx(k,c),d,a:typeof a==='number'?a:null,st:tx(k,c+3),aRef:ref(k,c+2),stRef:ref(k,c+3),mat:/matur/i.test(tx(k,c))})}heads.push(T)}
   else if(/^INSTALL?E?MENT NO/.test(U)){const T={sheet:s.name,title:tx(r-1,c),titleRef:ref(r-1,c),rows:[]};for(let k=r+1;typeof V(k,c)==='number';k++){const a=V(k,c+2),st=V(k,c+3);T.rows.push({s:s.name,n:V(k,c),d:toDate(V(k,c+1)),a:typeof a==='number'?a:null,st:typeof st==='string'?st.trim():'',aRef:ref(k,c+2),stRef:ref(k,c+3)})}
    if(!T.rows.length)continue;const g=re=>{const m=re.exec(T.title);return m?+m[1].replace(/,/g,''):null};T.name=nice(T.title.split('(')[0])||'Cometi';T.pot=g(/\(\s*([\d,]+)\s*RUP/i);T.profit=g(/PROFIT:?\s*([\d,]+)/i);const amts=T.rows.filter(x=>x.a).map(x=>x.a);T.inst=amts[amts.length-1]||0;T.paid=T.rows.filter(x=>x.st).length;T.sumPaid=T.rows.reduce((a,x)=>a+(x.st&&x.a||0),0);T.left=(T.rows.length-T.paid)*T.inst;T.next=T.rows.find(x=>!x.st);T.done=!T.next;T.real=T.pot?T.pot-T.inst*T.rows.length:null;M.com.push(T)}
   else if(tx(r,c+2).toUpperCase()==='PAID'&&/^PAID ON/i.test(tx(r,c+3))){const L={sheet:s.name,name:nice(v),items:[],pays:[]};let k=r+1;for(;k<r+80&&!/^total/i.test(tx(k,c+1));k++)if(typeof V(k,c)==='number')L.items.push({a:V(k,c),t:tx(k,c+1),r:ref(k,c)});L.free=null;for(let j=r+1;j<=k;j++){if(B.formula(s,ref(j,c+2)))break;const a=V(j,c+2);if(typeof a==='number')L.pays.push({a,on:B.isDate(s,ref(j,c+3))?dtx(V(j,c+3)):tx(j,c+3)});else if(!L.free)L.free=[ref(j,c+2),ref(j,c+3)]}L.total=L.items.reduce((a,x)=>a+x.a,0);L.paid=L.pays.reduce((a,x)=>a+x.a,0);L.left=L.total-L.paid;M.buys.push(L)}
  }
  if(blocks.length){const live=blocks.filter(f=>f.amt);(live.length&&live.every(f=>f.mat&&f.mat<t0-365)?M.oldFds:M.fds).push(...live);if(!M.oldFds.some(f=>f.sheet===s.name))M.slots.push(...blocks.filter(f=>!f.amt))}
  if(heads.length&&[...Array(12)].some((_,i)=>/^policy no/i.test(tx(i+1,1)))){const p={sheet:s.name,full:tx(1,1),name:tx(1,1).replace(/\s*\(UIN.*$/i,''),facts:[]};let stop=0;for(let r=2;r<40&&!stop;r++){if(/schedule/i.test(tx(r,1))){stop=1;break}for(const c of[1,3]){const l=tx(r,c),v=V(r,c+1);if(l&&v!=='')p.facts.push([l.replace(/:$/,''),typeof v==='number'?(/amount/i.test(l)?v:String(v)):String(v),/amount/i.test(l)])}}
   heads.sort((a,b)=>a.c-b.c);p.prem=(heads.find(h=>!h.inc)||{rows:[]}).rows.filter(x=>x.a);p.inc=(heads.find(h=>h.inc)||{rows:[]}).rows.filter(x=>x.a);p.paid=p.prem.filter(x=>x.st);p.next=p.prem.find(x=>!x.st);p.nextIn=p.inc.find(x=>!x.st);
   const mf=p.facts.find(f=>/^maturity amount/i.test(f[0])&&typeof f[1]==='number');p.matAmt=mf?mf[1]:null;const mr=p.inc.find(x=>x.mat),dm=mf&&/(\d{1,2}\/\d{1,2}\/\d{4})/.exec(mf[0]);p.matD=mr?mr.d:dm?toDate(dm[1]):null;p.matLbl=dm?toDate(dm[1]):null;p.matRow=mr;
   const fl=p.prem.map(x=>[x.d,-x.a]).concat(p.inc.map(x=>[x.d,x.a]));if(!mr&&p.matAmt&&p.matD)fl.push([p.matD,p.matAmt]);p.out=-fl.reduce((a,x)=>a+Math.min(0,x[1]),0);p.back=fl.reduce((a,x)=>a+Math.max(0,x[1]),0);p.irr=irr(fl);M.pol.push(p)}
  /* the goal, e.g. =6000000-(...) beside a "short" label */
  for(const[r,c]of pts){const f=B.formula(s,ref(r,c)),m=f&&/^\s*(\d{6,})\s*-/.exec(f);if(m&&/short|goal|target/i.test(tx(r,c-1)))M.sum.goal=+m[1]}}
 M.fds.sort((a,b)=>(a.mat||9e9)-(b.mat||9e9));const S=k=>M.fds.reduce((a,f)=>a+(f[k]||0),0);Object.assign(M.sum,{inv:S('amt'),int:S('int'),od:S('od')});M.banks=[...new Set(M.fds.concat(M.slots).map(f=>f.bank))];
 checks(B,M);M.ev=events(M);return M}
function irr(fl){if(!fl.some(x=>x[1]<0)||!fl.some(x=>x[1]>0))return null;const t=Math.min(...fl.map(x=>x[0])),P=r=>fl.reduce((a,x)=>a+x[1]/Math.pow(1+r,(x[0]-t)/365.25),0);let a=-.5,b=1;if(P(a)*P(b)>0)return null;for(let i=0;i<70;i++){const m=(a+b)/2;if(P(m)*P(a)>0)a=m;else b=m}return a}
function checks(B,M){const t=today(),C=M.checks,add=(k,title,text,x)=>C.push(Object.assign({k,title,text},x||{}));
 M.fds.filter(f=>f.mat&&f.mat<t).forEach(f=>add('mat',f.bank+' '+MON[f.month]+' FD matured on '+dtx(f.mat),inr(f.pay||f.amt)+' was due. Tap Renewed or Withdrawn so the totals stay right.'+(f.od?' '+inr(f.od)+' of overdraft is marked against it.':''),{fd:f}));
 for(const s of B.sheets){let mo=-1;const fix=[];let mo2='';for(let r=1,n=Math.min(B.last(s),200);r<=n;r++){const a=String(B.val(s,ref(r,1))).trim().toUpperCase(),i=MON.findIndex(m=>m.toUpperCase()===a);if(i>=0)mo=i;const bank=String(B.val(s,ref(r,3))).trim(),f=mo>=0&&M.fds.concat(M.slots).find(x=>x.sheet===bank&&x.month===mo);if(!f)continue;
   [['D','int'],['E','mat'],['F','amt']].forEach(p=>{const m=/^'?([^'!]+)'?!\$?([A-Z]+)\$?(\d+)$/.exec((B.formula(s,p[0]+r)||'').trim());if(m&&m[1]===bank&&m[2]+m[3]!==f.ref[p[1]]&&f.ref[p[1]]){fix.push({s:s.name,r:p[0]+r,v:"='"+bank+"'!"+f.ref[p[1]]});mo2=bank+' '+MON[mo]}})}
  if(fix.length)add('sum',s.name+' tab: '+mo2+' reads the wrong cell','It shows another FD\u2019s figure, so the total interest there is wrong. The right total is '+inr(M.sum.int)+' (this app already uses it).',{fix})}
 M.banks.forEach(b=>{const L=M.fds.filter(f=>f.bank===b&&f.acct),n={};L.forEach(f=>n[f.acct.length]=(n[f.acct.length]||0)+1);const u=+Object.keys(n).sort((a,c)=>n[c]-n[a])[0];if(L.length>2)L.filter(f=>f.acct.length!==u).forEach(f=>add('acct',b+' '+MON[f.month]+' FD number has '+f.acct.length+' digits','The others have '+u+', so a digit may be missing.',{edit:f}))});
 M.com.forEach(c=>{if(c.real!=null&&c.profit!=null&&Math.abs(c.real-c.profit)>1)add('com',c.name+': profit should be '+inr(c.real),c.rows.length+' \u00D7 '+inr(c.inst)+' = '+inr(c.inst*c.rows.length)+' paid for '+inr(c.pot)+', but the title says '+inr(c.profit)+'.',{fix:[{s:c.sheet,r:c.titleRef,v:c.title.replace(/(PROFIT:?\s*)[\d,]+/i,(m,a)=>a+c.real.toLocaleString('en-IN'))}]})});
 M.pol.forEach(p=>{if(p.matRow&&p.matLbl&&p.matRow.d!==p.matLbl)add('pol',p.name+': two maturity dates','The heading says '+dtx(p.matLbl)+' and the schedule says '+dtx(p.matRow.d)+'. This app uses the schedule.',{tab:p.sheet});
  if(!p.inc.length&&p.irr>.13)add('ulip',p.name+': '+inr(p.matAmt)+' looks too high','It would need about '+Math.round(p.irr*100)+'% a year. At 10% a year the premiums grow to about '+inr(p.prem.reduce((a,x)=>a+x.a*Math.pow(1.1,(p.matD-x.d)/365.25),0))+', before charges.',{tab:p.sheet})});
 const done=new Set(M.hist.filter(h=>h[2]==='Checked off').map(h=>h[1]));C.forEach(c=>c.off=done.has(c.title))}
function events(M){const E=[],t=today();
 M.fds.forEach(f=>{if(f.mat)E.push({d:f.mat,a:f.pay||f.amt,k:'fd',t:f.bank+' FD matures'+(f.od?' ('+inr(f.od)+' OD)':''),o:f})});
 M.pol.forEach(p=>{p.prem.filter(x=>!x.st).forEach(x=>E.push({d:x.d,a:-x.a,k:'prem',t:p.name+' premium',o:x}));p.inc.filter(x=>!x.st).forEach(x=>E.push({d:x.d,a:x.a,k:'inc',t:p.name+(x.mat?' matures':' pays you'),o:x}));if(!p.matRow&&p.matAmt&&p.matD)E.push({d:p.matD,a:p.matAmt,k:'inc',t:p.name+' matures (estimate)',o:{}})});
 const RD=rset();M.com.forEach(c=>c.rows.filter(x=>!x.st&&x.d).forEach(x=>E.push({d:x.d+RD.com-1,a:-c.inst,k:'com',t:c.name+' '+x.n+' of '+c.rows.length,o:x,c})));
 M.acc.forEach(a=>a.rows.filter(x=>x.plan&&x.me&&x.d).forEach(x=>E.push({d:x.d,a:-x.me,k:'acc',t:a.name+': '+x.t,o:x,ac:a})));
 return E.sort((a,b)=>a.d-b.d)}
const rset=()=>Object.assign({fd:7,prem:15,com:10},LS.get('fin-rset',{}));
/* the emails the owner's script sends: bank and amount only, never an account or policy number */
function reminders(){const R=rset(),t=today(),o=[];M.ev.filter(e=>e.d>=t&&e.d<t+400).forEach(e=>{const L=e.k==='fd'?R.fd:e.k==='prem'?R.prem:0,x=n=>inr(n).replace('\u20B9','Rs '),T=(e.a<0?'Pay ':'Expect ')+x(Math.abs(e.a))+': '+e.t.replace(/\u20B9/g,'Rs ');if(L&&e.d-L>=t)o.push({d:iso(e.d-L),t:T+' on '+dtx(e.d)+' (in '+L+' days)'});o.push({d:iso(e.d),t:T+' (today)'})});return o.sort((a,b)=>a.d<b.d?-1:1)}

/* ---------- keep the phone and Google Drive the same ---------- */
let B=null,M=null,FILE=LS.get('fin-file',null),PEND=LS.get('fin-pend',[]),CONF=LS.get('fin-conf',[]),LINK=LS.get('fin-link',{}),BUSY=false,AGAIN=false,ERR='',tS=0;
const same=(a,b)=>typeof a==='number'&&typeof b==='number'?Math.abs(a-b)<1e-6:String(a)===String(b);
const linked=()=>!!(LINK.url&&LINK.key);
function store(){if(!LS.set('fin-pend',PEND)|!LS.set('fin-conf',CONF)|(FILE?!LS.set('fin-file',FILE):false))say('This phone has no room left to save. Sync now, before you close the app.',8000);
 if(M){const t=today();LS.set('fin-due',M.ev.filter(e=>e.k!=='inc'&&e.d<t+60).map(e=>iso(e.d)))}}
function put(bk,p){if(p.log){bk.log(p.log,p.tab);return}const s=bk.sheet(p.s);if(s)bk.set(s,p.r,p.v,p.like)}
async function build(){if(!FILE){B=M=null;return}B=await Book.open(ub64(FILE.data));PEND.forEach(p=>put(B,p));B.recalc();M=read(B)}
async function call(q){let r;try{r=await fetch(LINK.url,{method:'POST',body:JSON.stringify(Object.assign({key:LINK.key},q))})}catch(e){throw new Error(navigator.onLine===false?'You are offline. Changes wait on this phone.':'Google did not answer. Check the web app link in Sync.')}
 let j;try{j=JSON.parse(await r.text())}catch(e){throw new Error('Google asked for a sign-in. In the script\u2019s deployment, set \u201CWho has access\u201D to \u201CAnyone\u201D.')}
 const W={key:'The script has another key. Copy the script again from Sync and deploy a new version.',native:'The linked file is not an Excel (.xlsx) file.',drive:'In the script, add the service \u201CDrive API\u201D (step 3), then deploy a new version.'};if(j.error&&j.error!=='changed')throw new Error(W[j.error]||'Google: '+j.error);return j}
async function sync(loud){if(!linked()){if(loud)say('Link Google Drive first: open Sync.');return}if(BUSY){AGAIN=true;return}BUSY=true;ERR='';draw(true);
 try{let ok=false;for(let n=0;n<4&&!ok;n++){const g=await call({op:'get',rev:FILE&&FILE.rev||''});if(!g.same)FILE={data:g.data,rev:g.rev,name:g.name};
   const mine=PEND.slice();if(!mine.length){ok=true;break}
   const bk=await Book.open(ub64(FILE.data)),bad=[],shp={};let ch=false;
   for(const p of mine){if(p.log)continue;const s=bk.sheet(p.s),cur=s?bk.raw(s,p.r):'';if(!(p.s in shp))shp[p.s]=bk.shape(p.s);if(!s||shp[p.s]!==p.h)bad.push({p,cur,moved:true});else if(same(cur,p.v));else if(!same(cur,p.o))bad.push({p,cur});else ch=true}
   const skip=new Set(bad.map(b=>b.p));mine.forEach(p=>{if(!skip.has(p)&&!(p.log&&bad.some(b=>b.p.g===p.g)))put(bk,p)});bk.recalc();
   const out=b64(await bk.save()),r=await call({op:'put',rev:FILE.rev,data:out});if(r.error==='changed')continue;
   FILE={data:out,rev:r.rev,name:FILE.name};PEND=PEND.filter(p=>mine.indexOf(p)<0);bad.forEach(b=>CONF.push(Object.assign({},b.p,{cur:b.cur,moved:b.moved})));ok=true}
  if(!ok)throw new Error('The sheet keeps changing in Drive. Try again in a minute.');
  FILE.at=Date.now();await build();store();
  const rem=JSON.stringify(reminders()),m=LINK.mail!==false?rem:'[]',day=iso(today());if(LS.get('fin-rem','')!==m){await call({op:'rem',list:JSON.parse(m)});LS.set('fin-rem',m)}
  if(loud)say(CONF.length?'Synced. One change needs your decision.':'In step with Google Drive \u2713')}
 catch(e){ERR=e.message;try{await build();store()}catch(x){ERR=x.message}if(loud)say(ERR,7000)}
 BUSY=false;draw(true);if(AGAIN){AGAIN=false;sync()}}
/* one save by the owner: the cells to change, and one line for the History tab */
function commit(what,change,edits,before,after,entry){const g=Date.now()+'-'+Math.random().toString(36).slice(2,6),d=new Date(),p2=n=>String(n).padStart(2,'0');let n=0;
 for(const e of edits){const s=B.sheet(e.s),o='o'in e?e.o:B.raw(s,e.r);if(same(o,e.v))continue;n++;const old=PEND.find(p=>p.s===e.s&&p.r===e.r),p={s:e.s,r:e.r,v:e.v,o,like:e.like,h:B.shape(e.s),g,w:what};if(old){p.o=old.o;p.h=old.h;PEND.splice(PEND.indexOf(old),1)}PEND.push(p);put(B,p)}
 if(!n&&edits.length){say('Nothing changed');return false}
 if(entry){const E={g,tab:ACC,log:entry};PEND.push(E);put(B,E)}
 const L={g,log:[dmy(today())+' '+p2(d.getHours())+':'+p2(d.getMinutes())+':'+p2(d.getSeconds()),what,change,before||'',after||'']};PEND.push(L);put(B,L);B.recalc();M=read(B);store();shut();draw();say(linked()?'Saved \u2713 Sending to Google Drive\u2026':'Saved on this phone \u2713');clearTimeout(tS);tS=setTimeout(()=>sync(),1200);return true}

/* ---------- screens ---------- */
let V=LS.get('fin-view','home'),BANK='',TABN='',SHOW=null,ALLEV=false;
const VW=[['home','Overview'],['fd','FDs'],['pol','Policies'],['com','Cometi & mobiles'],['acc','Accounts'],['hist','History'],['tabs','All tabs'],['sync','Sync']];
const btn=(a,t,x,c)=>'<button class="btn sm '+(c||'')+'" data-fa="'+a+'"'+Object.keys(x||{}).map(k=>' data-'+k+'="'+esc(x[k])+'"').join('')+'>'+t+'</button>';
const bar=(p,l)=>'<div class="fbar" role="img" aria-label="'+esc(l)+'"><i style="width:'+Math.max(0,Math.min(100,p)).toFixed(1)+'%"></i></div>';
const row=(a,b,c,d,at)=>'<'+(at?'button data-fa="'+at[0]+'" data-i="'+at[1]+'"':'div')+' class="frow"><span><b>'+a+'</b><small>'+b+'</small></span><span class="fr"><b>'+c+'</b><small>'+d+'</small></span></'+(at?'button':'div')+'>';
function stat(){const n=new Set(PEND.map(p=>p.g)).size;if(BUSY)return'\u27F3 Syncing\u2026';if(!linked())return 'Not linked';if(ERR)return'\u26A0\uFE0F Not synced';if(n)return n+' waiting';return FILE&&FILE.at?'\u2713 Synced '+new Date(FILE.at).toLocaleTimeString('en-GB',{hour:'2-digit',minute:'2-digit'}):'Not synced yet'}
function head(){return'<header><div><h1>Finance Management</h1></div><div class="hbtn">'+(M?'<button class="btn" data-fa="hide" aria-label="'+(HIDE?'Show':'Hide')+' amounts" aria-pressed="'+HIDE+'">'+(HIDE?'\uD83D\uDE48':'\uD83D\uDC41\uFE0F')+'</button>':'')+'<button class="btn" data-fa="'+(linked()?'sync':'go')+'" data-v="sync">'+stat()+'</button></div></header>'}
function render(el){const y=el.dataset.v===V?scrollY:0;el.dataset.v=V;let h='';
 if(!M&&V!=='sync')h=FILE?'<div class="empty">Opening\u2026</div>':start();
 else h=(M?'<div class="chips" role="tablist">'+VW.map(v=>'<button class="chip sm'+(V===v[0]?' on':'')+'" role="tab" aria-selected="'+(V===v[0])+'" data-fa="go" data-v="'+v[0]+'">'+v[1]+'</button>').join('')+'</div>':'')+(ERR&&V!=='sync'?'<div class="note">\u26A0\uFE0F '+esc(ERR)+'</div>':'')+conf()+({home,fd,pol,com,acc,hist,tabs,sync:setup}[V]||home)();
 el.innerHTML=h;if(y)scrollTo(0,y);const on=el.querySelector('.chips .on');if(on){const c=on.parentNode;c.scrollLeft=on.offsetLeft-c.offsetWidth/2+on.offsetWidth/2}}
const start=()=>'<div class="panel fpad"><h2>Your finances, in one place</h2><p>FDs, policies, cometis, reminders and history, read from your Excel sheet in Google Drive. A change here is written to the sheet, and a change in the sheet shows here.</p><p class="muted">Nothing is stored on this website: the figures stay on this phone and in your own Google Drive.</p><div class="inl"><button class="btn pri" data-fa="go" data-v="sync">Link Google Drive</button>'+pick('Or open the file from this phone')+'</div></div>';
const pick=t=>'<label class="btn">'+t+'<input type="file" id="finfile" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" hidden></label>';
const conf=()=>CONF.map((c,i)=>'<div class="panel fwarn"><b>'+(c.moved?'Please enter this again':'Changed in both places')+'</b><p>'+esc(c.w)+': you entered <b>'+esc(show(c,c.v))+'</b>'+(c.moved?', but rows on the \u201C'+esc(c.s)+'\u201D tab have moved in Drive.':', the sheet now has <b>'+esc(show(c,c.cur))+'</b>.')+'</p><div class="inl">'+(c.moved?btn('cdrop','OK',{i}):btn('ckeep','Keep mine',{i},'pri')+btn('cdrop','Keep the sheet\u2019s',{i}))+'</div></div>').join('');
const show=(c,v)=>v===''?'(empty)':typeof v==='number'&&c.like?dtx(v):String(v);
function home(){const s=M.sum,t=today(),net=s.inv-s.od,open=M.checks.filter(c=>!c.off),late=M.ev.filter(e=>e.d<t&&e.k!=='fd'),soon=M.ev.filter(e=>e.d>=t),lim=ALLEV?365:60,L=soon.filter(e=>e.d<=t+lim),yr=soon.filter(e=>e.d<t+365),prem=M.pol.reduce((a,p)=>a+(p.next?p.next.a:0),0);
 let h='<div class="panel fpad"><div class="muted small">Fixed deposits</div><div class="fbig">'+rs(s.inv)+'</div><div class="fgrid"><div><small>Interest</small><b>'+rs(s.int)+'</b></div><div><small>FDs</small><b>'+M.fds.length+'</b></div><div><small>Overdraft</small><b>'+rs(s.od)+'</b></div></div>'
 +(s.goal?'<div class="small fgoal"><span>Goal '+rs(s.goal)+'</span><span><b>'+(net>=s.goal?'reached':rs(s.goal-net)+' to go')+'</b></span></div>'+bar(net/s.goal*100,Math.round(net/s.goal*100)+'% of the goal')+'<div class="muted small">After overdraft: '+rs(net)+' ('+Math.round(net/s.goal*100)+'%)</div>':'')+'</div>';
 if(open.length||late.length)h+='<h2 class="sec">Needs attention <span class="muted">'+(open.length+late.length)+'</span></h2>'+late.slice(0,SHOW==='att'?99:4).map(e=>'<div class="panel fwarn"><b>'+esc(hid(e.t))+'</b><p>'+rs(Math.abs(e.a))+' \u00B7 '+dtx(e.d)+' ('+inWords(e.d)+')</p><div class="inl">'+btn('pay',e.k==='inc'?'Received':'Mark paid',{i:evi(e)},'pri')+'</div></div>').join('')+open.slice(0,SHOW==='att'?99:Math.max(0,4-late.length)).map(chk).join('')+(open.length+late.length>4&&SHOW!=='att'?'<button class="btn sm morebtn" data-fa="more" data-v="att">Show all '+(open.length+late.length)+'</button>':'');
 h+='<h2 class="sec">Coming up <span class="muted">next '+(ALLEV?'12 months':'60 days')+'</span></h2><div class="panel">'+(L.map(e=>row(esc(hid(e.t)),dtx(e.d)+' \u00B7 '+inWords(e.d),'<span class="'+(e.a<0?'':'live')+'">'+(e.a<0?'\u2212':'+')+rs(Math.abs(e.a))+'</span>',e.k==='fd'?'to renew or take':e.a<0?'to pay':'to receive',[e.k==='fd'?'fdo':'pay',e.k==='fd'?M.fds.indexOf(e.o):evi(e)])).join('')||'<div class="empty">Nothing due.</div>')+'<button class="btn sm ghost morebtn" data-fa="allev">'+(ALLEV?'Show 60 days':'Show 12 months')+'</button></div>';
 h+='<h2 class="sec">Next 12 months</h2><div class="panel">'+row('FDs maturing','amount with interest',rs(yr.filter(e=>e.k==='fd').reduce((a,e)=>a+e.a,0)),yr.filter(e=>e.k==='fd').length+' FDs')+row('Premiums to pay',M.pol.length+' policies',rs(-yr.filter(e=>e.k==='prem').reduce((a,e)=>a+e.a,0)),'')+row('Cometi to pay',M.com.filter(c=>!c.done).length+' running',rs(-yr.filter(e=>e.k==='com').reduce((a,e)=>a+e.a,0)),'')+(M.acc.length?row('Shared accounts to pay','solar, limits and others',rs(-yr.filter(e=>e.k==='acc').reduce((a,e)=>a+e.a,0)),''):'')+(M.buys.some(b=>b.left>0)?row('Purchases to pay off','',rs(M.buys.reduce((a,b)=>a+b.left,0)),''):'')+row('Policy income','',rs(yr.filter(e=>e.k==='inc').reduce((a,e)=>a+e.a,0)),'')+'</div>';
 const ow=M.acc.filter(a=>!a.shared&&(a.bal>0||a.more>0));if(ow.length)h+='<h2 class="sec">Owed to you</h2><div class="panel">'+ow.map(a=>row(esc(a.name),'received '+rs(a.they)+' of '+rs(a.me)+(a.more>0?' \u00B7 about '+rs(a.more)+' more to come':''),rs(a.bal),a.bal>0?'now':'settled so far',['go2','acc'])).join('')+'</div>';
 h+='<h2 class="sec">By bank</h2><div class="panel">'+M.banks.map(b=>{const l=M.fds.filter(f=>f.bank===b),a=l.reduce((x,f)=>x+f.amt,0);return'<button class="frow" data-fa="bank" data-v="'+esc(b)+'"><span><b>'+esc(b)+'</b><small>'+l.length+' FDs \u00B7 interest '+rs(l.reduce((x,f)=>x+f.int,0))+'</small>'+bar(a/s.inv*100,Math.round(a/s.inv*100)+'% of all FDs')+'</span><span class="fr"><b>'+rs(a)+'</b><small>'+Math.round(a/s.inv*100)+'%</small></span></button>'}).join('')+'</div>';return h}
const evi=e=>M.ev.indexOf(e);
const chk=c=>{const i=M.checks.indexOf(c);return'<div class="panel fwarn"><b>'+esc(hid(c.title))+'</b><p>'+esc(hid(c.text))+'</p><div class="inl">'+(c.fd?btn('renew','Renewed',{i:M.fds.indexOf(c.fd)},'pri')+btn('close','Withdrawn',{i:M.fds.indexOf(c.fd)}):'')+(c.fix?btn('fix','Correct the sheet',{i},'pri'):'')+(c.edit?btn('fde','Edit',{i:M.fds.indexOf(c.edit)},'pri'):'')+(c.tab?btn('tab','Open in sheet',{v:c.tab}):'')+(c.off?'':btn('seen','Move to History',{i},'ghost'))+'</div></div>'};
function fd(){const L=M.fds.filter(f=>!BANK||f.bank===BANK),t=today(),S=k=>L.reduce((a,f)=>a+(f[k]||0),0),chips='<div class="chips">'+['',...M.banks].map(b=>'<button class="chip sm'+(BANK===b?' on':'')+'" data-fa="bank" data-v="'+esc(b)+'">'+(b?esc(b):'All banks')+'</button>').join('')+'</div>';let y='',h='';
 L.forEach(f=>{const m=f.mat?(f.mat<t?'Matured: renew or withdraw':MON[dobj(f.mat).getUTCMonth()]+' '+dobj(f.mat).getUTCFullYear()):'No maturity date';if(m!==y){h+=(y?'</div>':'')+'<div class="area">'+m+'</div><div class="panel">';y=m}
  h+=row(esc(f.bank)+(f.acct?' <span class="muted">\u2022\u2022'+esc(f.acct.slice(-4))+'</span>':'')+(f.od?' <span class="b t-check">OD '+rs(f.od)+'</span>':''),dtx(f.mat)+(f.mat?' \u00B7 '+inWords(f.mat):''),rs(f.amt),'+'+rs(f.int),['fdo',M.fds.indexOf(f)])});
 return chips+'<div class="panel fpad"><div class="fgrid"><div><small>Invested</small><b>'+rs(S('amt'))+'</b></div><div><small>Interest</small><b>'+rs(S('int'))+'</b></div><div><small>At maturity</small><b>'+rs(S('amt')+S('int'))+'</b></div></div></div>'+(h?h+'</div>':'<div class="empty">No FDs.</div>')+(M.slots.length?'<button class="btn pri fwide" data-fa="newfd">+ Add an FD</button>':'')}
const rate=f=>f.amt&&f.pay&&f.mat>f.inv?(Math.pow(f.pay/f.amt,365/(f.mat-f.inv))-1)*100:null;
function pol(){const n=M.pol.reduce((a,p)=>a+(p.next?p.next.a:0),0);return'<div class="panel fpad"><div class="fgrid"><div><small>Next premiums, all policies</small><b>'+rs(n)+'</b></div><div><small>Paid so far</small><b>'+rs(M.pol.reduce((a,p)=>a+p.paid.reduce((x,y)=>x+y.a,0),0))+'</b></div></div></div>'+M.pol.map((p,i)=>'<div class="panel fpad"><b>'+esc(p.name)+'</b><div class="small muted fgoal"><span>'+p.paid.length+' of '+p.prem.length+' premiums paid</span><span>'+rs(p.paid.reduce((a,x)=>a+x.a,0))+' of '+rs(p.out)+'</span></div>'+bar(p.paid.length/p.prem.length*100,p.paid.length+' of '+p.prem.length+' premiums paid')
 +'<div class="fkv">'+(p.next?'<div><span>Next premium</span><b>'+rs(p.next.a)+' \u00B7 '+dtx(p.next.d)+'</b></div>':'')+(p.nextIn&&!p.nextIn.mat?'<div><span>First income to come</span><b>'+rs(p.nextIn.a)+' \u00B7 '+dtx(p.nextIn.d)+'</b></div>':'')+(p.matAmt?'<div><span>Maturity'+(p.inc.length?'':' (estimate)')+'</span><b>'+rs(p.matAmt)+' \u00B7 '+dtx(p.matD)+'</b></div>':'')+'<div><span>You pay / you get in all</span><b>'+rs(p.out)+' / '+rs(p.back)+'</b></div>'+(p.irr!=null?'<div><span>Works out to about</span><b>'+(p.irr*100).toFixed(1)+'% a year</b></div>':'')+'</div>'
 +'<div class="inl">'+(p.next?btn('pay','Mark premium paid',{i:M.ev.findIndex(e=>e.o===p.next)},'pri'):'')+btn('tab','Open in sheet',{v:p.sheet})+'</div>'
 +'<details class="more"><summary>Policy details</summary><div class="fkv">'+p.facts.map(f=>'<div><span>'+esc(f[0])+'</span><b>'+(f[2]&&typeof f[1]==='number'?rs(f[1]):esc(f[1]))+'</b></div>').join('')+'</div></details>'
 +'<details class="more"><summary>Premium schedule</summary>'+sched(p.prem)+'</details>'+(p.inc.length?'<details class="more"><summary>Income schedule</summary>'+sched(p.inc)+'</details>':'')+'</div>').join('')}
const sched=L=>'<table><tr><th>No.</th><th>Date</th><th class="n">Amount</th><th>Status</th></tr>'+L.map(x=>'<tr><td>'+esc(x.mat?'Maturity':x.n)+'</td><td>'+dtx(x.d)+'</td><td class="n">'+rs(x.a||0)+'</td><td><button class="flink" data-fa="st" data-s="'+esc(x.s)+'" data-r="'+x.stRef+'">'+(x.st?esc(x.st):'\u2013 set')+'</button></td></tr>').join('')+'</table>';
const cmt=(c,i)=>'<div class="panel fpad"><div class="fgoal"><b>'+esc(c.name)+'</b><b>'+(c.pot?rs(c.pot):'')+'</b></div><div class="small muted fgoal"><span>'+c.paid+' of '+c.rows.length+' paid</span><span>'+rs(c.sumPaid)+(c.left?' \u00B7 '+rs(c.left)+' left':'')+'</span></div>'+bar(c.paid/c.rows.length*100,c.paid+' of '+c.rows.length+' paid')+'<div class="fkv"><div><span>Each month</span><b>'+rs(c.inst)+'</b></div>'+(c.real!=null?'<div><span>Profit</span><b>'+rs(c.real)+'</b></div>':'')+(c.next?'<div><span>Next</span><b>'+(c.next.d?MON[dobj(c.next.d).getUTCMonth()]+' '+dobj(c.next.d).getUTCFullYear():'No. '+c.next.n)+'</b></div>':'')+'</div>'+(c.next?'<div class="inl">'+btn('pay','Mark next paid',{i:M.ev.findIndex(e=>e.o===c.next)},'pri')+'</div>':'')
 +'<details class="more"><summary>All instalments</summary><table><tr><th>No.</th><th>Month</th><th class="n">Amount</th><th>Status</th></tr>'+c.rows.map(x=>'<tr><td>'+x.n+'</td><td>'+(x.d?MON[dobj(x.d).getUTCMonth()].slice(0,3)+' '+dobj(x.d).getUTCFullYear():'')+'</td><td class="n">'+(x.a?rs(x.a):'')+'</td><td>'+(x.st?'<button class="flink" data-fa="st" data-s="'+esc(x.s)+'" data-r="'+x.stRef+'">'+esc(x.st)+'</button>':'<span class="muted">to pay</span>')+'</td></tr>').join('')+'</table></details></div>';
function com(){const L=M.com.filter(c=>!c.done);return'<h2 class="sec">Running cometis</h2>'+(L.map(cmt).join('')||'<div class="empty">None running. Finished ones are in History.</div>')+M.buys.map((b,i)=>'<h2 class="sec">'+esc(b.name)+'</h2><div class="panel fpad"><div class="fgoal"><span>'+rs(b.paid)+' paid of '+rs(b.total)+'</span><b>'+(b.left>0?rs(b.left)+' left':'All paid')+'</b></div>'+bar(b.paid/b.total*100,Math.round(b.paid/b.total*100)+'% paid')+(b.left>0&&b.free?'<div class="inl">'+btn('buy','Add a payment',{i},'pri')+'</div>':'')+'<details class="more"><summary>Items and payments</summary><table><tr><th>Item</th><th class="n">Amount</th></tr>'+b.items.map(x=>'<tr><td>'+esc(nice(x.t))+'</td><td class="n">'+rs(x.a)+'</td></tr>').join('')+'<tr><th>Paid on</th><th class="n">Amount</th></tr>'+b.pays.map(x=>'<tr><td>'+esc(x.on)+'</td><td class="n">'+rs(x.a)+'</td></tr>').join('')+'</table></details></div>').join('')}
function acc(){const due=M.acc.reduce((l,a)=>l.concat(a.due.map(x=>({a,x}))),[]),E=x=>M.ev.findIndex(e=>e.o===x);
 return(due.length?'<h2 class="sec">To pay now <span class="muted">'+rs(due.reduce((t,z)=>t+z.x.me,0))+'</span></h2><div class="panel">'+due.map(z=>row(esc(z.a.name),esc(z.x.t),rs(z.x.me),'mark paid',['pay',E(z.x)])).join('')+'</div>':'')+'<button class="btn pri fwide" data-fa="entry" data-i="-1">+ Add an entry</button>'
 +(M.acc.map((a,i)=>'<div class="panel fpad"><div class="fgoal"><b>'+esc(a.name)+'</b><b>'+(a.shared?'':a.bal>0?rs(a.bal)+' to receive':a.bal<0?rs(-a.bal)+' to pay':'Settled')+'</b></div><div class="fgrid"><div><small>'+(a.shared?'I paid':'I gave')+'</small><b>'+rs(a.me)+'</b></div><div><small>'+(a.shared?'They paid':'Received')+'</small><b>'+rs(a.they)+'</b></div>'+(a.more>0?'<div><small>'+(a.shared?'My share to come':'More to come')+'</small><b>'+rs(a.more)+'</b></div>':'')+'</div><div class="inl">'+btn('entry','Add an entry',{i})+'</div>'
 +'<details class="more"'+(a.rows.length<5?' open':'')+'><summary>All entries</summary><table><tr><th>Date</th><th>Details</th><th class="n">I paid</th><th class="n">They paid</th></tr>'+a.rows.map(x=>'<tr'+(x.plan?' class="muted"':'')+'><td>'+(x.d?dtx(x.d):esc(x.dt||'\u2013'))+'</td><td>'+esc(x.t)+(x.st?'<br><button class="flink" data-fa="st" data-s="'+esc(x.s)+'" data-r="'+x.stRef+'">'+esc(nice(x.st))+'</button>':'')+'</td><td class="n">'+(x.me?rs(x.me):'')+'</td><td class="n">'+(x.they?rs(x.they):'')+'</td></tr>').join('')+'</table></details></div>').join('')||'<div class="empty">Money you lend, share or owe: add the first entry.</div>')}
function hist(){const D=M.com.filter(c=>c.done),used=new Set(M.fds.concat(M.slots,M.pol,M.com,M.buys,M.acc).map(x=>x.sheet)),oth=B.sheets.filter(s=>s.name!==HIST&&!used.has(s.name)),offs=M.checks.filter(c=>c.off),un=M.checks.filter(c=>!c.off);
 return'<h2 class="sec">Changes</h2><div class="panel">'+(M.hist.filter(h=>h[2]!=='Checked off').slice(0,SHOW==='log'?999:12).map(h=>'<div class="frow"><span><b>'+esc(hid(h[1]))+'</b><small>'+esc(h[2])+' \u00B7 '+esc(h[0].slice(0,16))+'</small>'+(h[3]||h[4]?'<small>'+esc(hid(h[3]||'(empty)'))+' \u2192 '+esc(hid(h[4]||'(empty)'))+'</small>':'')+'</span></div>').join('')||'<div class="empty">Every change you make in the app is kept here, and on a HISTORY tab in your sheet.</div>')+(M.hist.length>12&&SHOW!=='log'?'<button class="btn sm ghost morebtn" data-fa="more" data-v="log">Show all</button>':'')+'</div>'
 +'<h2 class="sec">Things found in the sheet</h2><div class="panel">'+(un.concat(offs).map(c=>'<div class="frow"><span><b>'+esc(hid(c.title))+'</b><small>'+esc(hid(c.text))+'</small></span><span class="fr"><small>'+(c.off?'moved here':'open')+'</small></span></div>').join('')||'<div class="empty">Nothing to report.</div>')+M.hist.filter(h=>h[2]==='Checked off'&&!offs.some(c=>c.title===h[1])).map(h=>'<div class="frow"><span><b>'+esc(hid(h[1]))+'</b><small>'+esc(hid(h[3]))+'</small></span><span class="fr"><small>solved</small></span></div>').join('')+'</div>'
 +(D.length?'<h2 class="sec">Finished cometis</h2>'+D.map(cmt).join(''):'')
 +(M.oldFds.length?'<h2 class="sec">Old FDs</h2><div class="panel">'+M.oldFds.map(f=>row(esc(f.bank)+' <span class="muted">'+MON[f.month]+'</span>',dtx(f.inv)+' \u2192 '+dtx(f.mat),rs(f.amt),'+'+rs(f.int))).join('')+'</div>':'')
 +(oth.length?'<h2 class="sec">Other records</h2><div class="panel">'+oth.map(s=>'<button class="frow" data-fa="tab" data-v="'+esc(s.name)+'"><span><b>'+esc(s.name)+'</b><small>open the tab</small></span><span class="fr">\u203A</span></button>').join('')+'</div>':'')}
const hid=s=>HIDE?String(s).replace(/\u20B9[\d,]+|\b\d{5,}\b/g,'\u20B9 \u2022\u2022\u2022\u2022'):s;
function tabs(){const s=B.sheet(TABN)||B.sheets[0];TABN=s.name;let mr=0,mc=0;for(const[r]of s.cells)if(B.raw(s,r)!==''){const[a,b]=rc(r);mr=Math.max(mr,a);mc=Math.max(mc,b)}mc=Math.min(mc+1,16);let h='',gap=0;
 for(let r=1;r<=mr+3;r++){let any=false;for(let c=1;c<=mc;c++)if(B.raw(s,ref(r,c))!=='')any=true;if(!any&&r<=mr){if(++gap>1)continue}else gap=0;h+='<tr><th>'+r+'</th>';for(let c=1;c<=mc;c++){const k=ref(r,c),v=B.val(s,k);h+='<td'+(typeof v==='number'&&!B.isDate(s,k)?' class="n"':'')+'><button data-fa="cell" data-r="'+k+'" aria-label="'+k+'">'+(v===''?'&nbsp;':esc(B.isDate(s,k)&&typeof v==='number'?(v?dtx(v):'\u2013'):typeof v==='number'?(HIDE&&v>999?'\u2022\u2022\u2022\u2022':v>1e9?String(v):(+v.toFixed(2)).toLocaleString('en-IN')):v))+'</button></td>'}h+='</tr>'}
 return'<div class="chips">'+B.sheets.map(x=>'<button class="chip sm'+(x===s?' on':'')+'" data-fa="tab" data-v="'+esc(x.name)+'">'+esc(x.name)+'</button>').join('')+'</div><div class="muted small fnote">Tap any cell to change it. Empty rows at the end are for new entries.</div><div class="ftab"><table>'+h+'</table></div>'}
function setup(){const R=rset(),k=!!LINK.id;if(!linked())return'<div class="panel fpad"><h2>Link Google Drive</h2><p>About 5 minutes, once. A computer is easier; then copy the link to your phone with a code.</p><ol class="fol"><li>Paste the Google Drive link of your Excel sheet.<input type="text" id="finid" placeholder="https://drive.google.com/file/d/\u2026" value="'+esc(LINK.idurl||'')+'" autocapitalize="off">'+btn('mk','Copy the script',{},'pri')+'</li><li>Open <a href="https://script.google.com/create" target="_blank" rel="noopener">script.google.com</a> with the same Google account. Delete what is there, paste the script and save.</li><li>On the left, next to <b>Services</b>, tap <b>+</b>, choose <b>Drive API</b>, then <b>Add</b>.</li><li><b>Deploy \u2192 New deployment \u2192 Web app</b>. Execute as: <b>Me</b>. Who has access: <b>Anyone</b>. Then <b>Deploy</b> and allow access. Google warns that the app is not verified, because it is your own script: tap <b>Advanced \u2192 Go to</b> the project.</li><li>Copy the web app link and paste it here.<input type="text" id="finurl" placeholder="https://script.google.com/macros/s/\u2026/exec" autocapitalize="off">'+btn('link','Connect',{},'pri')+'</li></ol><p class="muted small">\u201CAnyone\u201D only means that this app may knock without a Google sign-in. The script answers only to the secret key inside it, so don\u2019t share the script or its key.</p></div><details class="panel"><summary>Already linked on another device?</summary><div class="inl fin1"><input type="text" id="fincode" placeholder="Paste the code (A1FIN\u2026)" autocapitalize="off">'+btn('code','Use code',{},'pri')+'</div></details><div class="panel fpad"><b>Without Google Drive</b><p class="small muted">Open the file from this phone. Changes then stay here until you save a copy or link Drive.</p><div class="inl">'+pick('Open file')+(FILE?btn('copy','Save a copy',{}):'')+'</div></div>';
 return'<div class="panel fpad"><h2>Google Drive</h2><p>'+(ERR?'\u26A0\uFE0F '+esc(ERR):'Linked to <b>'+esc(FILE&&FILE.name||'your sheet')+'</b>. '+esc(stat()))+'</p><p class="small muted">It syncs when you open Finance, after each change, and every minute while Finance is open. If the sheet is also open in Google Sheets, reload it there after a change here.</p><div class="inl">'+btn('sync','Sync now',{},'pri')+btn('share','Copy code for another device',{})+(FILE?btn('copy','Save a copy',{}):'')+'</div></div><div class="panel fpad"><h2>Reminders</h2><p class="small">Your own Google account emails you at about 8 in the morning, only on days when something is due.</p><div class="grid"><div class="ctl"><label for="r1">FDs: days before</label><input id="r1" type="number" inputmode="numeric" min="0" max="60" data-rs="fd" value="'+R.fd+'"></div><div class="ctl"><label for="r2">Premiums: days before</label><input id="r2" type="number" inputmode="numeric" min="0" max="60" data-rs="prem" value="'+R.prem+'"></div><div class="ctl"><label for="r3">Cometi: day of the month</label><input id="r3" type="number" inputmode="numeric" min="1" max="28" data-rs="com" value="'+R.com+'"></div></div><div class="inl">'+btn('mail',LINK.mail===false?'Turn emails on':'Turn emails off',{})+'</div><p class="small muted">You also get one on the day itself. The list is refreshed each time the app syncs, so open Finance after you change the sheet in Drive.</p></div><details class="panel"><summary>Script and unlinking</summary><div class="inl">'+btn('mk','Copy the script again',{})+btn('unlink','Remove from this device',{},'danger')+'</div></details>'}

/* ---------- forms (in the app's bottom sheet) ---------- */
let FORM=null;
const shut=()=>{FORM=null;$('#sheet').className='';$('#sheet').innerHTML=''};
function form(title,F,save,o){o=o||{};FORM={F,save};$('#sheet').innerHTML='<div class="shb" role="dialog" aria-modal="true" aria-label="'+esc(title)+'"><div class="row"><b>'+esc(title)+'</b><button class="btn sm ghost" data-act="vclose" aria-label="Close">\u2715</button></div>'+(o.top||'')+'<div class="grid">'+F.map((f,i)=>'<div class="ctl'+(f.full?' full':'')+'"><label for="ff'+i+'">'+esc(f.l)+'</label>'+(f.opt?'<select id="ff'+i+'">'+f.opt.map(x=>'<option value="'+esc(x[0])+'">'+esc(x[1])+'</option>').join('')+'</select>':'<input id="ff'+i+'" type="'+(f.t==='d'?'date':'text')+'"'+(f.t==='n'?' inputmode="decimal"':'')+' value="'+esc(f.t==='d'?(f.v?iso(f.v):''):f.v==null?'':f.v)+'">')+'</div>').join('')+'</div>'+(o.end||'')+'<div class="inl">'+(save?'<button class="btn pri" data-fa="save">Save</button>':'')+(o.btns||'')+'</div></div>';$('#sheet').className='on'}
function vals(){const o={};for(let i=0;i<FORM.F.length;i++){const f=FORM.F[i],x=$('#ff'+i).value.trim();if(f.t==='d'){o[f.k]=x?fromIso(x):''}else if(f.t==='n'){const n=x===''?'':num(x);if(n===null){say(f.l+': please enter a number');return null}o[f.k]=n}else o[f.k]=x;if(f.need&&o[f.k]===''){say(f.l+' is missing');return null}}return o}
const fdF=(f,x)=>[{k:'acct',l:'FD account number',v:f.acct,full:1},{k:'inv',l:'Investment date',t:'d',v:f.inv,need:1},{k:'mat',l:'Maturity date',t:'d',v:f.mat,need:1},{k:'amt',l:'Amount invested',t:'n',v:f.amt,need:1},{k:'pay',l:'Maturity amount',t:'n',v:f.pay,need:1}].concat(f.ref.od&&f.ref.acct?[{k:'od',l:'Overdraft on it',t:'n',v:f.od},{k:'rem',l:'Remark',v:f.rem}]:[]);
const fdT=f=>f.amt?inr(f.amt)+' \u00B7 '+dtx(f.inv)+' to '+dtx(f.mat)+' \u00B7 matures '+inr(f.pay||0)+(f.acct?' \u00B7 no. ..'+f.acct.slice(-4):''):'';
function fdE(f,v){const like=k=>{const x=M.fds.find(y=>y.sheet===f.sheet&&B.isDate(B.sheet(y.sheet),y.ref[k]));return x&&x.ref[k]},E=Object.keys(v).filter(k=>f.ref[k]).map(k=>{let x=v[k];if(k==='acct')x=/^[1-9]\d{0,14}$/.test(x)?+x:x;const e={s:f.sheet,r:f.ref[k],v:x};if(k==='inv'||k==='mat')e.like=like(k);return e});if(f.ref.int&&v.pay!==''&&!B.formula(B.sheet(f.sheet),f.ref.int))E.push({s:f.sheet,r:f.ref.int,v:'='+f.ref.pay+'-'+f.ref.amt});return E}
const fdN=f=>f.bank+' '+MON[f.month]+' FD';
function okFd(v){if(v.mat<=v.inv){say('The maturity date must be after the investment date');return false}if(v.pay<v.amt){say('The maturity amount is less than the amount invested');return false}return true}
function fdSave(f,change){return()=>{const v=vals();if(!v||!okFd(v))return;commit(fdN(f),change,fdE(f,v),fdT(f),fdT(Object.assign({},f,v)))}}
function draw(bg){const h=$('#app header'),b=$('#body');if(!b||b.dataset.fin!=='1')return;if(h)h.outerHTML=head();const a=document.activeElement;if(bg&&a&&b.contains(a)&&/INPUT|SELECT/.test(a.tagName))return;render(b)}
const cp=async t=>{try{await navigator.clipboard.writeText(t);return true}catch(e){const a=document.createElement('textarea');a.value=t;document.body.appendChild(a);a.select();let ok=false;try{ok=document.execCommand('copy')}catch(x){}a.remove();return ok}};
const saveL=()=>LS.set('fin-link',LINK);
function take(u,name){return Book.open(u).then(async()=>{if(PEND.length&&!confirm('Changes on this phone that are not in Drive yet will be lost. Open the file anyway?'))return;PEND=[];CONF=[];FILE={data:b64(u),rev:'',name,at:0};await build();store();V='home';LS.set('fin-view',V);draw();say('Opened \u2713')}).catch(e=>say(e.message,6000))}
async function act(a,d,el){const i=+d.i;switch(a){
 case'go':V=d.v;LS.set('fin-view',V);render($('#body'));scrollTo(0,0);break;
 case'hide':HIDE=!HIDE;LS.set('fin-hide',HIDE);draw();break;
 case'sync':sync(true);break;case'allev':ALLEV=!ALLEV;draw();break;case'more':SHOW=d.v;draw();break;
 case'bank':BANK=d.v;V='fd';LS.set('fin-view',V);render($('#body'));scrollTo(0,0);break;
 case'tab':TABN=d.v;V='tabs';LS.set('fin-view',V);render($('#body'));scrollTo(0,0);break;
 case'go2':V=d.i;LS.set('fin-view',V);render($('#body'));scrollTo(0,0);break;
 case'fdo':{const f=M.fds[i],r=rate(f);form(fdN(f),[],null,{top:'<div class="fkv"><div><span>Invested</span><b>'+rs(f.amt)+' on '+dtx(f.inv)+'</b></div><div><span>Matures</span><b>'+dtx(f.mat)+' ('+(f.mat?inWords(f.mat):'')+')</b></div><div><span>You get</span><b>'+rs(f.pay||0)+'</b></div><div><span>Interest</span><b>'+rs(f.int)+(r?' \u00B7 '+r.toFixed(2)+'% a year':'')+'</b></div><div><span>FD number</span><b>'+esc(HIDE?'\u2022\u2022'+f.acct.slice(-4):f.acct||'\u2013')+'</b></div>'+(f.od?'<div><span>Overdraft</span><b>'+rs(f.od)+(f.rem?' \u00B7 '+esc(f.rem):'')+'</b></div>':'')+'</div>',btns:btn('renew','Renewed',{i},'pri')+btn('fde','Edit',{i})+btn('close','Withdrawn',{i},'danger')});break}
 case'fde':{const f=M.fds[i];form('Edit '+fdN(f),fdF(f),fdSave(f,'Edited'));break}
 case'renew':{const f=M.fds[i],n=Object.assign({},f,{inv:f.mat,mat:f.mat?addY(f.mat,1):null,pay:''});form('Renew '+fdN(f),fdF(n),fdSave(f,'Renewed'),{top:'<p class="small muted">Before: '+esc(hid(fdT(f)))+'. The old details are kept in History.</p>'});break}
 case'close':{const f=M.fds[i];form(fdN(f)+' withdrawn?',[],()=>commit(fdN(f),'Withdrawn',['acct','inv','mat','amt','pay','od','rem'].filter(k=>f.ref[k]).map(k=>({s:f.sheet,r:f.ref[k],v:''})),fdT(f),''),{top:'<p>'+esc(hid(fdT(f)))+'</p><p class="small muted">It leaves your totals, its place in the sheet is emptied, and its details are kept in History.</p>'});break}
 case'newfd':{form('Add an FD',[{k:'z',l:'Bank and month',full:1,opt:M.slots.map((s,j)=>[j,s.bank+' \u00B7 '+MON[s.month]])}],()=>{const f=M.slots[+$('#ff0').value];form('New '+fdN(f),fdF(f),fdSave(f,'Added'))},{end:'<p class="small muted">These are the empty places in your sheet.</p>'});break}
 case'pay':{const e=M.ev[i];if(!e||!e.o.stRef)break;const inc=e.k==='inc',x=e.o,w=(inc?'RECEIVED ':'PAID ');form(e.t,[{k:'a',l:'Amount',t:'n',v:Math.abs(e.a),need:1},{k:'d',l:inc?'Received on':'Paid on',t:'d',v:today(),need:1}],()=>{const v=vals();if(!v)return;const E=[{s:x.s,r:x.aRef,v:v.a},{s:x.s,r:x.stRef,v:w+dmy(v.d)}],bu=e.ac&&M.buys.find(b=>b.free&&b.name.split(' ')[0]===nice(e.ac.name).split(' ')[0]);if(bu)E.push({s:bu.sheet,r:bu.free[0],v:v.a},{s:bu.sheet,r:bu.free[1],v:dmy(v.d)});commit(e.t,inc?'Received':'Paid',E,'due '+dtx(e.d),inr(v.a)+' on '+dtx(v.d))},{top:'<p class="small muted">Due '+dtx(e.d)+'</p>'});break}
 case'buy':{const b=M.buys[i];form(b.name+': payment',[{k:'a',l:'Amount',t:'n',v:b.pays.length?b.pays[b.pays.length-1].a:'',need:1},{k:'d',l:'Paid on',t:'d',v:today(),need:1}],()=>{const v=vals();if(v)commit(b.name,'Payment',[{s:b.sheet,r:b.free[0],v:v.a},{s:b.sheet,r:b.free[1],v:dmy(v.d)}],inr(b.left)+' left',inr(b.left-v.a)+' left')});break}
 case'entry':{const a=M.acc[i],F=[{k:'n',l:'Account',v:a?a.name:'',need:1,full:1}].concat(a?[]:[{k:'y',l:'Kind',full:1,opt:[['OWES','Someone owes me, or I owe them'],['SHARED','Shared cost']]}],[{k:'t',l:'Details',v:'',need:1,full:1},{k:'d',l:'Date',t:'d',v:today(),need:1},{k:'z',l:'Status',opt:[['','Done'],['TO PAY','To pay now'],['PLANNED','Planned']]},{k:'m',l:'I paid / gave',t:'n',v:''},{k:'o',l:'They paid / I received',t:'n',v:''}]);
  form(a?a.name+': new entry':'New entry',F,()=>{const v=vals();if(!v)return;if(!v.m&&!v.o){say('Enter an amount');return}const x=M.acc.find(z=>z.name.toLowerCase()===v.n.toLowerCase());if(x&&x.rows.some(q=>q.d===v.d&&q.t===v.t&&q.me===(v.m||0)&&q.they===(v.o||0))){say('This entry is already there');return}
   commit(x?x.name:v.n,'New entry',[],'',v.t+(v.m?' \u00B7 I paid '+inr(v.m):'')+(v.o?' \u00B7 they paid '+inr(v.o):''),[x?x.name:v.n,x?(x.shared?'SHARED':'OWES'):v.y,dmy(v.d),v.t,v.m,v.o,v.z])});break}
 case'st':case'cell':{const n=d.s||TABN,s=B.sheet(n),r=d.r,o=B.raw(s,r),D=B.isDate(s,r)&&(o===''||typeof o==='number');form(n+' \u00B7 '+r,[{k:'v',l:D?'Date':String(o)[0]==='='?'Formula':'Value',t:D?'d':'',v:D?o||null:o,full:1}],()=>{const v=vals();if(!v)return;let x=v.v;if(!D&&typeof x==='string'&&x[0]!=='='){const m=num(x);if(m!==null&&!/^0\d/.test(x)&&!(typeof o==='string'&&o!==''&&o===x))x=m}commit(n+' '+r,'Edited',[{s:n,r,v:x,o,like:D?r:undefined}],D?(o?dtx(o):''):String(o),D?(x?dtx(x):''):String(x))});break}
 case'fix':{const c=M.checks[i];commit(c.title,'Corrected in the sheet',c.fix,c.fix.map(f=>B.raw(B.sheet(f.s),f.r)).join('; ').replace(/=/g,''),c.fix.map(f=>f.v).join('; ').replace(/=/g,''));break}
 case'seen':{const c=M.checks[i];commit(c.title,'Checked off',[],c.text,'');break}
 case'save':if(FORM&&FORM.save)FORM.save();break;
 case'ckeep':{const c=CONF.splice(i,1)[0];PEND.push({s:c.s,r:c.r,v:c.v,o:c.cur,like:c.like,h:B.shape(c.s),w:c.w,g:c.g});await build();store();draw();sync(true);break}
 case'cdrop':CONF.splice(i,1);store();draw();break;
 case'mk':{const f=$('#finid'),m=/[-\w]{25,}/.exec(f?f.value:LINK.id||'');if(!m){say('Paste the Google Drive link of the sheet first');break}LINK.id=m[0];if(f)LINK.idurl=f.value.trim();if(!LINK.key)LINK.key=b64(crypto.getRandomValues(new Uint8Array(32))).replace(/[^A-Za-z0-9]/g,'');saveL();const ok=await cp(script());say(ok?'Script copied \u2713 Now step 2.':'Could not copy. Allow the clipboard and try again.',5000);break}
 case'link':{const u=$('#finurl').value.trim();if(!LINK.key){say('First copy the script (step 1)');break}if(!/^https:\/\/script\.google\.com\/.+\/exec$/.test(u)){say('The link starts with https://script.google.com/ and ends with /exec',6000);break}LINK.url=u;await sync(true);if(ERR){delete LINK.url;const e=ERR;draw();ERR=e;break}saveL();V='home';LS.set('fin-view',V);draw();break}
 case'share':{const ok=await cp('A1FIN.'+b64(new TextEncoder().encode(JSON.stringify({url:LINK.url,key:LINK.key,id:LINK.id}))));say(ok?'Copied \u2713 On the other device: Finance \u2192 Sync \u2192 Already linked. It opens your finances, so send it only to yourself.':'Could not copy',8000);break}
 case'code':{let c=null;try{c=JSON.parse(new TextDecoder().decode(ub64($('#fincode').value.trim().replace(/^A1FIN\./,''))))}catch(e){}if(!c||!c.key||!/^https:\/\/script\.google\.com\//.test(c.url||'')){say('That code is not complete');break}LINK=c;saveL();await sync(true);if(!ERR){V='home';LS.set('fin-view',V)}draw();break}
 case'mail':LINK.mail=LINK.mail===false;saveL();draw();sync(true);break;
 case'copy':{const u=new Uint8Array(await(async()=>{const k=await Book.open(ub64(FILE.data));PEND.forEach(p=>put(k,p));k.recalc();return k.save()})()),f=new File([u],FILE.name||'finance.xlsx',{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'});if(navigator.canShare&&navigator.canShare({files:[f]})){try{await navigator.share({files:[f]})}catch(e){}}else{const x=document.createElement('a');x.href=URL.createObjectURL(f);x.download=f.name;x.click();setTimeout(()=>URL.revokeObjectURL(x.href),9e3)}break}
 case'unlink':if(confirm((PEND.length?'Some changes are not in Drive yet and will be lost. ':'')+'Remove the link and the finance data from this device? Your sheet in Google Drive stays.')){['fin-link','fin-file','fin-pend','fin-conf','fin-rem','fin-due','fin-view'].forEach(LS.del);LINK={};FILE=B=M=null;PEND=[];CONF=[];ERR='';V='home';draw()}break}}
/* The script the owner pastes into their own Google account. It only fetches the file, stores it, and sends reminders. */
const script=()=>`// Aviral One: Finance link. Keep this private: KEY opens your finance sheet.
const KEY = '${LINK.key}';
const FILE = '${LINK.id}';
const XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';

function doGet() { return ContentService.createTextOutput('Aviral One finance link is running.'); }

function doPost(e) {
  const lock = LockService.getScriptLock();
  try {
    const q = JSON.parse(e.postData.contents);
    if (q.key !== KEY) return out({ error: 'key' });
    lock.waitLock(25000);
    if (q.op === 'rem') return out(saveReminders(q.list));
    const f = DriveApp.getFileById(FILE);
    if (f.getMimeType() !== XLSX) return out({ error: 'native' });
    if (typeof Drive === 'undefined') return out({ error: 'drive' });
    const now = f.getBlob().getBytes(), rev = md5(now);
    if (q.op === 'get') return out(q.rev === rev ? { same: true, rev: rev } : { rev: rev, name: f.getName(), data: Utilities.base64Encode(now) });
    if (q.op === 'put') {
      if (q.rev !== rev) return out({ error: 'changed' });
      const neu = Utilities.base64Decode(q.data);
      Drive.Files.update({}, FILE, Utilities.newBlob(neu, XLSX, f.getName()));   // Drive keeps the old version too
      return out({ rev: md5(neu) });
    }
    return out({ error: 'unknown request' });
  } catch (x) { return out({ error: String(x.message || x) }); }
  finally { lock.releaseLock(); }
}
function out(o) { return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON); }
function md5(b) { return Utilities.base64Encode(Utilities.computeDigest(Utilities.DigestAlgorithm.MD5, b)); }
function day() { return Utilities.formatDate(new Date(), Session.getScriptTimeZone(), 'yyyy-MM-dd'); }

function saveReminders(list) {
  const p = PropertiesService.getScriptProperties(), t = JSON.stringify(list || []), n = Math.ceil(t.length / 4000);
  for (let i = 0; i < n; i++) p.setProperty('r' + i, t.substr(i * 4000, 4000));
  p.setProperty('n', String(n));
  if (!p.getProperty('last')) p.setProperty('last', day());
  if (!ScriptApp.getProjectTriggers().some(function (x) { return x.getHandlerFunction() === 'remind'; }))
    ScriptApp.newTrigger('remind').timeBased().everyDays(1).atHour(8).create();
  return { ok: true };
}
function remind() {
  const p = PropertiesService.getScriptProperties(), n = +p.getProperty('n') || 0, last = p.getProperty('last') || '', now = day();
  let t = '';
  for (let i = 0; i < n; i++) t += p.getProperty('r' + i) || '';
  const due = JSON.parse(t || '[]').filter(function (x) { return x.d > last && x.d <= now; });
  if (due.length) MailApp.sendEmail(Session.getEffectiveUser().getEmail(), 'Finance reminder: ' + (due.length === 1 ? due[0].t : due.length + ' things due'),
    due.map(function (x) { return '- ' + x.t; }).join('\\n') + '\\n\\nOpen Aviral One, then Finance, to mark it done.');
  p.setProperty('last', now);
}
`;
document.addEventListener('click',e=>{const b=e.target.closest('[data-fa]');if(b){e.preventDefault();Promise.resolve(act(b.dataset.fa,b.dataset,b)).catch(x=>say(x.message,6000))}});
document.addEventListener('change',e=>{const t=e.target;if(t.id==='finfile'&&t.files[0]){const f=t.files[0];f.arrayBuffer().then(a=>take(new Uint8Array(a),f.name))}if(t.dataset&&t.dataset.rs){const v=Math.round(+t.value),k=t.dataset.rs;if(v>=(k==='com'?1:0)&&v<=(k==='com'?28:60)){const R=rset();R[k]=v;LS.set('fin-rset',R);if(M)M.ev=events(M);store();sync()}}});
document.addEventListener('keydown',e=>{if(e.key==='Enter'&&FORM&&e.target.closest&&e.target.closest('#sheet')&&e.target.tagName==='INPUT'){e.preventDefault();if(FORM.save)FORM.save()}});
const live=()=>{const b=$('#body');return b&&b.dataset.fin==='1'&&!document.hidden};
setInterval(()=>{if(live()&&linked()&&!FORM&&FILE&&Date.now()-(FILE.at||0)>55e3)sync()},2e4);
document.addEventListener('visibilitychange',()=>{if(live()&&linked())sync()});
addEventListener('online',()=>{if(PEND.length)sync()});
let first=true;
window.FIN={sync,async open(){const b=$('#body');b.dataset.fin='1';draw();if(first){first=false;try{await build()}catch(e){ERR=e.message}draw()}if(linked())sync()},_t:{Book,read,get M(){return M},get B(){return B},script,reminders}};
})();
