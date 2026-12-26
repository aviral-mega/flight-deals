// Family Flight Deals: offline copy + Web Push. Travel system tracker
const C='fft-v1';
self.addEventListener('install',()=>self.skipWaiting());
self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));
self.addEventListener('fetch',e=>{const r=e.request;if(r.method!=='GET'||new URL(r.url).origin!==location.origin)return;
 e.respondWith(fetch(r,{cache:'no-store'}).then(res=>{if(res.ok){const c=res.clone();caches.open(C).then(x=>x.put(r,c))}return res}).catch(()=>caches.match(r,{ignoreSearch:true})))});
self.addEventListener('push',e=>{let d={};try{d=e.data.json()}catch(_){d={title:'Flight deal',body:e.data?e.data.text():''}}
 e.waitUntil(self.registration.showNotification(d.title||'Flight deal',{body:d.body||'',icon:'icon-192.png',badge:'icon-192.png',tag:d.tag||undefined,silent:!!d.silent,data:{url:d.url||'./'}}))});
self.addEventListener('notificationclick',e=>{e.notification.close();const u=new URL((e.notification.data||{}).url||'./',self.registration.scope).href;
 e.waitUntil(clients.matchAll({type:'window',includeUncontrolled:true}).then(ws=>{for(const w of ws){if(w.url.indexOf(self.registration.scope)===0&&'focus'in w){if(u.indexOf(self.registration.scope)===0&&w.navigate)w.navigate(u);return w.focus()}}return clients.openWindow(u)}))});
