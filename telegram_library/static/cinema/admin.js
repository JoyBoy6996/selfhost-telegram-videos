(() => {
const $=s=>document.querySelector(s);
let busy=false;
async function api(path,post=false){const r=await fetch(path,post?{method:'POST',headers:{'Content-Type':'application/json','X-Library-Request':'1'},body:'{}'}:{});if(r.status===401){location.replace('/login');throw Error('Sign in again')}if(!r.ok)throw Error('Request failed ('+r.status+')');return r.json()}
function tile(label,value){const el=document.createElement('article'),h=document.createElement('small'),v=document.createElement('strong');h.textContent=label;v.textContent=String(value);el.append(h,v);return el}
const mb=n=>n==null?'Unavailable':(n/1048576).toFixed(1)+' MiB';
const gb=n=>(n/1073741824).toFixed(2)+' GiB';
async function update(){if(busy||document.hidden)return;busy=true;try{const d=await api('/api/admin/status'),m=d.metrics,r=d.resources||{};$('#status').textContent=d.step+' · '+(d.indexing?'Indexing':'Idle')+' · Uptime '+Math.floor(d.uptime/60)+' min';$('#metrics').replaceChildren(...[['Process RAM',mb(r.rssBytes)],['Container RAM',mb(r.containerMemoryBytes)+(r.containerMemoryLimit==null?'':' / '+mb(r.containerMemoryLimit))],['Process CPU',r.cpuPercent==null?'Sampling…':r.cpuPercent+'%'],['Media sent since restart',gb(r.bytesSent??0)],['Media throughput',r.bytesPerSecond==null?'Sampling…':(r.bytesPerSecond*8/1000000).toFixed(2)+' Mbps'],['Movies',d.movies],['Series',d.series],['Files',d.files],['Active streams',m.active_streams??0],['Healthy bots',(m.workers??0)-(m.unhealthy_workers??0)],['Busy rejections',m.busy_rejections??0],['Interrupted streams',m.incomplete_responses??0],['Telegram cooldown',(m.cooldown_seconds??0)+' s'],['Disk free',gb(d.storageFree)+' / '+gb(d.storageTotal)],['External links',d.externalLinks],['Messages scanned',d.scanned]].map(x=>tile(...x)));$('#workers').replaceChildren(...d.workers.map(w=>tile('Worker '+w.worker,w.disabled?'Disabled':w.active?'Streaming':w.connected?'Connected':'Unavailable · retry '+w.retrySeconds+'s')))}catch(e){$('#status').textContent=e.message}finally{busy=false}}
async function action(path,message){try{await api(path,true);$('#message').textContent=message;update()}catch(e){$('#message').textContent=e.message}}
$('#refresh').onclick=()=>action('/api/setup/refresh','Catalogue refresh requested.');
$('#revoke').onclick=()=>action('/api/external/revoke','External links revoked.');
$('#sessions').onclick=async()=>{if(!confirm('Sign out every browser session, including this one?'))return;try{await api('/api/admin/revoke-sessions',true);location.replace('/login')}catch(e){$('#message').textContent=e.message}};
update();setInterval(update,15000);document.addEventListener('visibilitychange',update);
})();
