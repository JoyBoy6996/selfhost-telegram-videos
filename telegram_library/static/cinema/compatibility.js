(() => {
const $=s=>document.querySelector(s), id=encodeURIComponent(location.pathname.split('/').pop()), v=$('video');
let prepared=null;
function switchSource(mid){const at=v.currentTime,playing=!v.paused;v.addEventListener('loadedmetadata',()=>{if(Number.isFinite(at)&&at<v.duration)v.currentTime=at;if(playing)v.play().catch(()=>{})},{once:true});v.src='/stream/'+encodeURIComponent(mid)}
$('#directPlay').onclick=()=>switchSource(id);
$('#compatiblePlay').onclick=()=>{if(prepared)switchSource(prepared)};
fetch('/api/compatibility/'+id).then(r=>{if(!r.ok)throw Error();return r.json()}).then(data=>{prepared=data.prepared;$('#compatiblePlay').hidden=!prepared;$('#compatStatus').textContent=prepared?'Prepared browser-compatible copy available.':'No prepared copy yet. Use VLC for unsupported codecs, or prepare an AAC copy locally.'}).catch(()=>{$('#compatStatus').textContent='Compatibility information unavailable.'});
async function post(path){const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json','X-Library-Request':'1'},body:'{}'});if(!r.ok)throw Error('Request failed. Try again.');return r.json()}
$('#externalLink').onclick=async()=>{try{const data=await post('/api/external/'+id);$('#externalUrl').value=new URL(data.path,location.origin).href;$('#externalPanel').hidden=false}catch(e){$('#compatStatus').textContent=e.message}};
$('#copyExternal').onclick=async()=>{try{await navigator.clipboard.writeText($('#externalUrl').value)}catch{$('#externalUrl').select()}};
$('#revokeLinks').onclick=async()=>{try{await post('/api/external/revoke');$('#externalUrl').value='';$('#externalPanel').hidden=true;$('#compatStatus').textContent='External links revoked.'}catch(e){$('#compatStatus').textContent=e.message}};
})();
