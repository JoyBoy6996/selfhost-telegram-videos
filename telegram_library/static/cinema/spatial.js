
(() => {
'use strict';
const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
const key='ts-resume-v1';
function read(){try{const v=JSON.parse(localStorage.getItem(key)||'{}');return v&&typeof v==='object'&&!Array.isArray(v)?v:{}}catch{return {}}}
function write(value){try{localStorage.setItem(key,JSON.stringify(value))}catch{}}
let paletteGeneration=0;
function palette(url){
 const generation=++paletteGeneration;
 let hash=0;for(const c of url||'')hash=(hash*31+c.charCodeAt(0))|0;
 function apply(h){if(generation!==paletteGeneration)return;document.documentElement.style.setProperty('--accent','hsl('+h+' 78% 82%)');document.documentElement.style.setProperty('--glow','hsl('+h+' 65% 40%)')}
 apply(url?Math.abs(hash)%360:215);
 if(!url)return;
 const img=new Image();img.crossOrigin='anonymous';
 img.onload=()=>{try{const canvas=document.createElement('canvas');canvas.width=canvas.height=12;const ctx=canvas.getContext('2d');ctx.drawImage(img,0,0,12,12);const data=ctx.getImageData(0,0,12,12).data;let best=0,hue=0;for(let i=0;i<data.length;i+=4){const r=data[i]/255,g=data[i+1]/255,b=data[i+2]/255,max=Math.max(r,g,b),min=Math.min(r,g,b),d=max-min;if(d<.15||max<.2)continue;const score=d*(1-Math.abs(max-.65));if(score>best){best=score;hue=60*(max===r?((g-b)/d)%6:max===g?(b-r)/d+2:(r-g)/d+4)}}if(best)apply((hue+360)%360)}catch{}};
 img.src=url;
}
const art=document.querySelector('#featurePoster');
if(art){let previous='';const update=()=>{const match=art.style.backgroundImage.match(/^url\(["']?(.*?)["']?\)$/);const url=match?match[1]:'';if(url!==previous){previous=url;palette(url)}};new MutationObserver(update).observe(art,{attributes:true,attributeFilter:['style']});update()}
const poster=document.querySelector('#poster');if(poster){poster.addEventListener('load',()=>palette(poster.src));if(poster.complete)palette(poster.src)}
const video=document.querySelector('video');
if(video){
 const id=location.pathname.split('/').pop();let last=0,restored=false;
 function save(){if(!/^\d+$/.test(id)||!Number.isFinite(video.duration)||video.duration<=0||!Number.isFinite(video.currentTime))return;const data=read();if(video.ended||video.currentTime>=video.duration-10){delete data[id]}else if(video.currentTime>=5){data[id]={time:video.currentTime,duration:video.duration,title:document.querySelector('#title').textContent,updated:Date.now()}}else{return}const sorted=Object.entries(data).filter(([,v])=>v&&Number.isFinite(v.updated)).sort((a,b)=>b[1].updated-a[1].updated).slice(0,40);write(Object.fromEntries(sorted))}
 video.addEventListener('loadedmetadata',()=>{if(restored)return;restored=true;const old=read()[id];if(old&&old.time>5&&old.time<video.duration-10)video.currentTime=old.time});
 video.addEventListener('timeupdate',()=>{if(Date.now()-last>5000){last=Date.now();save()}});
 ['pause','ended'].forEach(e=>video.addEventListener(e,save));addEventListener('pagehide',save);
}
const rail=document.querySelector('#resumeRail');
if(rail){const list=document.querySelector('#resumeCards');for(const [id,item] of Object.entries(read()).filter(([,v])=>v&&Number.isFinite(v.updated)).sort((a,b)=>b[1].updated-a[1].updated)){if(!/^\d+$/.test(id)||!Number.isFinite(item.time)||!Number.isFinite(item.duration)||item.duration<=0)continue;const a=document.createElement('a');a.className='resume-card';a.href='/watch/'+encodeURIComponent(id);const title=document.createElement('strong');title.textContent=item.title||'Resume video';const progress=document.createElement('progress');progress.max=item.duration;progress.value=item.time;progress.setAttribute('aria-label','Playback progress');const time=document.createElement('small');time.textContent=Math.floor(item.time/60)+' min watched';const art=document.createElement('img');art.alt='';art.loading='lazy';art.src='/cinema/art/orbit.svg';a.append(art,title,progress,time);list.append(a);fetch('/api/movie/'+encodeURIComponent(id)).then(r=>r.ok?r.json():null).then(row=>{if(/^https:\/\//i.test(row?.metadata?.poster||''))art.src=row.metadata.poster}).catch(()=>{})}rail.hidden=!list.children.length}
if(rail&&!reduced){try{if(!sessionStorage.getItem('ts-intro-v1')){sessionStorage.setItem('ts-intro-v1','1');const intro=document.createElement('dialog');intro.className='spatial-intro';intro.setAttribute('aria-label','Telegram Streaming introduction');intro.innerHTML='<div class="orb" aria-hidden="true">▶</div><strong>Telegram Streaming</strong><button type="button">Skip intro</button>';document.body.append(intro);const close=()=>{if(intro.open)intro.close();intro.remove()};intro.querySelector('button').onclick=close;intro.addEventListener('cancel',close);intro.showModal();setTimeout(close,1900)}}catch{}}
document.addEventListener('keydown',e=>{
 if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)||e.altKey||e.ctrlKey||e.metaKey)return;
 const active=document.activeElement;if(active.matches('input,textarea,select,video,[contenteditable]'))return;
 const scope=document.querySelector('dialog[open]')||document;
 const candidates=[...scope.querySelectorAll('button:not(:disabled),a[href],input:not(:disabled),[tabindex="0"],video[controls]')].filter(el=>el!==active&&el.getClientRects().length&&getComputedStyle(el).visibility!=='hidden');
 if(!candidates.length)return;
 if(active===document.body){e.preventDefault();candidates[0].focus();return}
 const a=active.getBoundingClientRect(),x=a.left+a.width/2,y=a.top+a.height/2;let best=null,score=Infinity;
 for(const el of candidates){const b=el.getBoundingClientRect(),dx=b.left+b.width/2-x,dy=b.top+b.height/2-y;const horizontal=e.key==='ArrowLeft'||e.key==='ArrowRight';const forward=(horizontal?dx:dy)*(e.key==='ArrowLeft'||e.key==='ArrowUp'?-1:1);if(forward<3)continue;const side=Math.abs(horizontal?dy:dx),s=forward+side*3;if(s<score){score=s;best=el}}
 if(best){e.preventDefault();e.stopPropagation();best.focus({preventScroll:true});best.scrollIntoView({block:'nearest',inline:'nearest',behavior:'auto'})}
},true);
})();
