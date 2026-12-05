(() => {
const $ = s => document.querySelector(s), v = $('video'), p = $('#player'), c = $('#playerControls');
const id = location.pathname.split('/').pop(), url = '/api/progress/'+encodeURIComponent(id);
const fmt = n => Number.isFinite(n) ? Math.floor(n/60)+':'+String(Math.floor(n%60)).padStart(2,'0') : '0:00';
let native = false, last = 0, restored = false, seeking = false;
function toggle(){if(v.paused)v.play().catch(()=>{});else v.pause()}
function seek(delta){if(Number.isFinite(v.duration))v.currentTime=Math.max(0,Math.min(v.duration,v.currentTime+delta))}
function sync(){if(!seeking)$('#seek').value=Number.isFinite(v.duration)&&v.duration>0?v.currentTime/v.duration*1000:0;$('#clock').textContent=fmt(v.currentTime)+' / '+fmt(v.duration);$('#togglePlay').innerHTML=v.paused?"<svg viewBox=\"0 0 24 24\" width=\"24\" height=\"24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"1.8\" stroke-linecap=\"round\" stroke-linejoin=\"round\" aria-hidden=\"true\"><path d=\"m9 5 12 7-12 7z\" fill=\"currentColor\" stroke=\"none\"/></svg>":"<svg viewBox=\"0 0 24 24\" width=\"24\" height=\"24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"1.8\" stroke-linecap=\"round\" stroke-linejoin=\"round\" aria-hidden=\"true\"><path d=\"M9 5v14M16 5v14\" stroke-width=\"3\"/></svg>";$('#togglePlay').setAttribute('aria-label',v.paused?'Play':'Pause');$('#mute').textContent=v.muted?'Unmute':'Mute';$('#volume').value=v.volume}
$('#togglePlay').onclick=toggle;$('#back10').onclick=()=>seek(-10);$('#forward10').onclick=()=>seek(10);
$('#seek').oninput=()=>{seeking=true;if(Number.isFinite(v.duration))$('#clock').textContent=fmt(v.duration*$('#seek').value/1000)+' / '+fmt(v.duration)};
$('#seek').onchange=()=>{if(Number.isFinite(v.duration))v.currentTime=v.duration*$('#seek').value/1000;seeking=false;sync()};
$('#mute').onclick=()=>{v.muted=!v.muted};$('#volume').oninput=()=>{v.volume=Number($('#volume').value);v.muted=false};$('#speed').onchange=()=>{v.playbackRate=Number($('#speed').value)};
$('#fullscreen').onclick=async()=>{try{if(document.fullscreenElement)await document.exitFullscreen();else if(p.requestFullscreen)await p.requestFullscreen();else v.webkitEnterFullscreen?.()}catch{}};
$('#nativeControls').onclick=()=>{native=!native;v.controls=native;c.hidden=native;$('#playerOptions').open=false;$('#nativeControls').textContent=native?'Custom controls':'Native controls';$('#restoreCustom').hidden=!native;reveal()};
function tracks(){const text=Array.from(v.textTracks||[]), audio=Array.from(v.audioTracks||[]);const t=$('#subtitleTrack'),a=$('#audioTrack');t.replaceChildren(new Option('Off','-1'),...text.map((x,i)=>new Option(x.label||x.language||'Track '+(i+1),i)));a.replaceChildren(...audio.map((x,i)=>new Option(x.label||x.language||'Track '+(i+1),i)));$('#subtitleLabel').hidden=!text.length;$('#audioLabel').hidden=audio.length<2;t.value=String(text.findIndex(x=>x.mode==='showing'));a.value=String(audio.findIndex(x=>x.enabled));t.onchange=()=>text.forEach((x,i)=>x.mode=i===Number(t.value)?'showing':'disabled');a.onchange=()=>audio.forEach((x,i)=>x.enabled=i===Number(a.value))}
async function save(){if(recovering||!restored||!Number.isFinite(v.duration)||v.duration<=0)return;try{await fetch(url,{method:'POST',headers:{'Content-Type':'application/json','X-Library-Request':'1'},body:JSON.stringify({position:v.ended||v.currentTime>=v.duration-10?0:v.currentTime,duration:v.duration}),keepalive:true})}catch{}}
const resume=fetch(url).then(r=>r.ok?r.json():{}).catch(()=>({}));
v.addEventListener('loadedmetadata',async()=>{tracks();if(!restored){const old=await resume;if(!restored){restored=true;if(Number.isFinite(old.position)&&Math.abs((old.duration||0)-v.duration)<5&&v.currentTime<5)v.currentTime=old.position}}sync()});
v.textTracks?.addEventListener?.('addtrack',tracks);v.audioTracks?.addEventListener?.('addtrack',tracks);
['timeupdate','play','pause','volumechange','durationchange'].forEach(e=>v.addEventListener(e,sync));
v.addEventListener('timeupdate',()=>{if(Date.now()-last>15000){last=Date.now();save()}});['pause','ended'].forEach(e=>v.addEventListener(e,save));addEventListener('pagehide',save);
v.addEventListener('keydown',e=>{if(e.key===' '||e.key==='Enter'){e.preventDefault();toggle()}else if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();seek(e.key==='ArrowLeft'?-10:10)}});
document.addEventListener('keydown',e=>{if(e.target.matches('input,select,button,a,video,textarea,[contenteditable]')||e.ctrlKey||e.altKey||e.metaKey)return;if(e.key.toLowerCase()==='k')toggle();if(e.key.toLowerCase()==='f')$('#fullscreen').click();if(e.key.toLowerCase()==='m')$('#mute').click()});
fetch('/api/variants/'+encodeURIComponent(id)).then(r=>r.ok?r.json():[]).then(rows=>{if(rows.length<2)return;const s=$('#variants');s.replaceChildren(...rows.map(f=>new Option((f.title.match(/\b(?:\d{3,4}p|4k|2160p)\b/i)?.[0]||'Original')+' · '+(f.title.match(/(?:telugu|hindi|tamil|english|malayalam|kannada)/i)?.[0]||'Audio unspecified')+' · '+(f.size/1073741824).toFixed(2)+' GB',String(f.id))));s.value=id;s.onchange=()=>location.assign('/watch/'+encodeURIComponent(s.value));$('#variantLabel').hidden=false}).catch(()=>{});
let timer;
function reveal(){p.classList.remove('controls-away');clearTimeout(timer);if(!v.paused&&!$('#playerOptions').open&&!native)timer=setTimeout(()=>{if(!p.contains(document.activeElement)||document.activeElement===v||!document.activeElement.matches(':focus-visible'))p.classList.add('controls-away')},2800)}
p.addEventListener('pointermove',reveal);p.addEventListener('pointerdown',reveal);p.addEventListener('focusin',reveal);v.addEventListener('click',()=>{if(!native)reveal()});v.addEventListener('play',reveal);v.addEventListener('pause',reveal);$('#playerOptions').addEventListener('toggle',reveal);
$('#restoreCustom').onclick=()=>$('#nativeControls').click();
c.hidden=false;v.controls=false;sync();reveal();
})();
