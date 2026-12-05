const $ = selector => document.querySelector(selector);
let items = [], active = null, filter = 'All', onlySaved = false;
let saved = new Set();
try { saved = new Set(JSON.parse(localStorage.getItem('ts-list') || '[]')); } catch {}
const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;function safe(u){try{const a=new URL(u,location.href);return ['http:','https:','file:'].includes(a.protocol)?a.href:''}catch{return ''}}function render(){const q=$('#search').value.toLowerCase(),list=items.filter(m=>(filter==='All'||m.type===filter)&&(!onlySaved||saved.has(String(m.id)))&&m.title.toLowerCase().includes(q));$('#cards').replaceChildren();$('#count').textContent=list.length+' TITLES';$('#empty').hidden=!!list.length;$('#empty').textContent=catalogueMessage||(items.length?'No matching titles.':'No files have been indexed yet.');for(const m of list){const b=document.createElement('button');b.className='movie';const img=document.createElement('img');img.className='poster';img.src=safe(m.poster)||'/cinema/art/orbit.svg';img.alt='';img.loading='lazy';img.onerror=()=>{img.onerror=null;img.src='/cinema/art/orbit.svg'};const tag=document.createElement('span');tag.className='tag';tag.textContent=m.type||'VIDEO';const info=document.createElement('div');info.className='movie-info';const title=document.createElement('strong');title.textContent=m.title;const sub=document.createElement('small');sub.textContent=[m.year,m.rating?'★ '+m.rating:''].filter(Boolean).join(' · ');info.append(title,sub);b.append(img,tag,info);b.onclick=()=>detail(m);if(!reduced&&matchMedia('(pointer:fine)').matches){b.onpointermove=e=>{const r=b.getBoundingClientRect();b.style.transform=`rotateX(${(0.5-(e.clientY-r.top)/r.height)*14}deg) rotateY(${((e.clientX-r.left)/r.width-.5)*14}deg) translateZ(18px)`};b.onpointerleave=()=>b.style.transform=''}$('#cards').append(b)}if(!reduced&&window.gsap)gsap.from('.movie',{opacity:0,y:25,stagger:.045,duration:.45,clearProps:'opacity,transform'})}function detail(m){active=m;$('#detailTitle').textContent=m.title;$('#description').textContent=m.description||'No description available.';$('#detailArt').style.backgroundImage=`url(${JSON.stringify(safe(m.backdrop||m.poster)||'/cinema/art/orbit.svg')})`;$('#save').textContent=saved.has(String(m.id))?'✓ In my list':'＋ My list';$('#download').hidden=!m.downloadUrl;$('#download').href=safe(m.downloadUrl)||'#';$('#play').hidden=!m.streamUrl;$('#detail').showModal()}function play(m){if($('#detail').open)$('#detail').close();$('#playing').textContent=m.title;const v=$('video');v.removeAttribute('src');$('#playerStatus').textContent=m.streamUrl?'':'No stream URL is configured for this title.';if(m.streamUrl)v.src=safe(m.streamUrl);$('#player').showModal();if(m.streamUrl)v.play().catch(()=>{})}$('#player').addEventListener('close',()=>{$('video').pause();$('video').removeAttribute('src');$('video').load()});$('video').onerror=()=>$('#playerStatus').textContent='This video could not play. Close the player and use Download to open it in another player.';document.querySelectorAll('.close').forEach(b=>b.onclick=()=>b.closest('dialog').close());document.querySelectorAll('[data-filter]').forEach(b=>b.onclick=()=>{filter=b.dataset.filter;onlySaved=false;render()});$('#saved').onclick=()=>{onlySaved=!onlySaved;filter='All';render()};$('#search').oninput=render;$('#heroPlay').onclick=()=>featured() && play(featured());$('#heroInfo').onclick=()=>featured() && detail(featured());$('#play').onclick=()=>play(active);$('#save').onclick=()=>{const id=String(active.id);saved.has(id)?saved.delete(id):saved.add(id);try{localStorage.setItem('ts-list',JSON.stringify([...saved]))}catch{}$('#save').textContent=saved.has(id)?'✓ In my list':'＋ My list';render()};$('#settings').onclick=()=>$('#setup').showModal();
let catalogueMessage = 'Loading catalogue…';
const artwork = ['orbit', 'rift', 'echo', 'tide', 'ash', 'void'];

function featured() {
  return items.find(item => item.streamUrl) || items[0];
}

function adapt(row) {
  const url = '/stream/' + encodeURIComponent(row.id);
  const video = row.mime.startsWith('video/');
  const series = /(?:^|[^a-z0-9])s[0-9]{1,3}[ ._-]*e[0-9]{1,4}(?![0-9])/i.test(row.title);
  return {
    id: row.id,
    title: row.title,
    type: video ? (series ? 'Series' : 'Movie') : 'File',
    poster: '/cinema/art/' + artwork[row.id % artwork.length] + '.svg',
    streamUrl: video ? url : null,
    downloadUrl: url + '?download=1'
  };
}

async function api(path, method = 'GET') {
  const options = method === 'POST'
    ? {method, headers: {'Content-Type': 'application/json', 'X-Library-Request': '1'}, body: '{}'}
    : {};
  const response = await fetch(path, options);
  if (response.status === 401) {
    location.replace('/login');
    throw new Error('Sign in again.');
  }
  if (!response.ok) {
    const info = await response.json().catch(() => ({}));
    throw new Error(info.error || 'Request failed. Try again.');
  }
  return response.json();
}

async function loadCatalogue() {
  const next = [];
  let cursor = '';
  while (true) {
    const page = await api('/api/movies' + cursor);
    next.push(...page.map(adapt));
    if (page.length < 200) break;
    cursor = '?before=' + encodeURIComponent(page.at(-1).id);
  }
  items = next;
  catalogueMessage = '';
  $('#heroPlay').disabled = !featured()?.streamUrl;
  $('#heroInfo').disabled = !featured();
  render();
}

const status = $('#status');
async function refresh() {
  status.textContent = 'Refreshing catalogue…';
  await api('/api/setup/refresh', 'POST');
  while (true) {
    const job = await api('/api/status');
    if (job.step !== 'ready') {
      location.replace('/setup');
      return;
    }
    if (job.error) throw new Error(job.error);
    if (!job.running) break;
    status.textContent = job.scanned + ' messages scanned · ' + job.indexed + ' files indexed';
    await new Promise(resolve => setTimeout(resolve, 1000));
  }
  await loadCatalogue();
  status.textContent = 'Catalogue refreshed.';
}

$('#config').onsubmit = async event => {
  event.preventDefault();
  const button = event.currentTarget.querySelector('button');
  button.disabled = true;
  try { await refresh(); } catch (error) { status.textContent = error.message; }
  finally { button.disabled = false; }
};
$('#manageBots').onclick = () => api('/api/setup/manage_bots', 'POST')
  .then(() => location.replace('/setup')).catch(error => { status.textContent = error.message; });
$('#logout').onclick = () => api('/logout', 'POST')
  .then(() => location.replace('/login')).catch(error => { status.textContent = error.message; });

$('#heroPlay').disabled = true;
$('#heroInfo').disabled = true;
render();
loadCatalogue().catch(error => { catalogueMessage = error.message; render(); });
if (!reduced && window.gsap) gsap.from('.hero-copy>*', {
  opacity: 0, y: 35, stagger: .13, duration: 1, clearProps: 'opacity,transform'
});
