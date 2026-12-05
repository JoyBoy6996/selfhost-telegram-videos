const $ = selector => document.querySelector(selector);
let items = [], active = null, filter = 'All', onlySaved = false;
let saved = new Set();
try { saved = new Set(JSON.parse(localStorage.getItem('ts-list') || '[]')); } catch {}
const reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;function safe(u){if(!u)return '';try{const a=new URL(u,location.href);return ['http:','https:','file:'].includes(a.protocol)?a.href:''}catch{return ''}}function render(list=items,append=false){if(!append)$('#cards').replaceChildren();$('#count').textContent=items.length+' TITLES';$('#empty').hidden=!!items.length;$('#empty').textContent=catalogueMessage||(items.length?'No matching titles.':'No files have been indexed yet.');for(const m of list){const b=document.createElement('button');b.className='movie';const img=document.createElement('img');img.className='poster';img.src=safe(m.poster)||'/cinema/art/orbit.svg';img.alt='';img.loading='lazy';img.onerror=()=>{img.onerror=null;img.src='/cinema/art/orbit.svg'};const tag=document.createElement('span');tag.className='tag';tag.textContent=m.type||'VIDEO';const info=document.createElement('div');info.className='movie-info';const title=document.createElement('strong');title.textContent=m.title;const sub=document.createElement('small');sub.textContent=[m.year,m.rating?'★ '+m.rating:''].filter(Boolean).join(' · ');info.append(title,sub);b.append(img,tag,info);b.onclick=()=>detail(m);if(!reduced&&matchMedia('(pointer:fine)').matches){b.onpointermove=e=>{const r=b.getBoundingClientRect();b.style.transform=`rotateX(${(0.5-(e.clientY-r.top)/r.height)*14}deg) rotateY(${((e.clientX-r.left)/r.width-.5)*14}deg) translateZ(18px)`};b.onpointerleave=()=>b.style.transform=''}$('#cards').append(b);posterObserver.observe(img);img.dataset.movieId=m.id}if(!append&&!reduced&&window.gsap)gsap.from('.movie',{opacity:0,y:25,stagger:.045,duration:.45,clearProps:'opacity,transform'})}async function detail(m){active=m;$('#detailTitle').textContent=m.title;$('#description').textContent=m.description||'No description available.';$('#detailArt').style.backgroundImage=`url(${JSON.stringify(safe(m.backdrop||m.poster)||'/cinema/art/orbit.svg')})`;$('#save').textContent=saved.has(String(m.id))?'✓ In my list':'＋ My list';$('#download').hidden=!m.downloadUrl;$('#download').href=safe(m.downloadUrl)||'#';$('#play').hidden=!m.streamUrl;$('#detailMeta').textContent='';$('#detailImdb').hidden=true;$('#detailImdb').removeAttribute('href');$('#detail').showModal();try{const row=await api('/api/movie/'+encodeURIComponent(m.id));if(active!==m||!$('#detail').open)return;const meta=row.metadata||{};$('#detailTitle').textContent=meta.title||m.title;if(/^tt[0-9]{7,10}$/i.test(meta.imdbId||'')){$('#detailImdb').href='https://www.imdb.com/title/'+meta.imdbId+'/';$('#detailImdb').hidden=false;}$('#description').textContent=meta.description||'No IMDb-linked description available.';$('#detailMeta').textContent=[meta.year,meta.genre,meta.runtime,meta.rating?'IMDb ★ '+meta.rating:''].filter(Boolean).join(' · ');if(safe(meta.poster))$('#detailArt').style.backgroundImage=`url(${JSON.stringify(safe(meta.poster))})`; }catch(e){if(active===m)$('#description').textContent='Metadata unavailable. You can still watch or download.';}}function play(movie) { if(movie?.streamUrl) location.assign('/watch/'+encodeURIComponent(movie.id)); }
document.querySelectorAll('.close').forEach(b=>b.onclick=()=>b.closest('dialog').close());document.querySelectorAll('[data-filter]').forEach(b=>b.onclick=()=>{filter=b.dataset.filter;onlySaved=false;reload()});$('#saved').onclick=()=>{onlySaved=!onlySaved;filter='All';reload()};let searchTimer;$('#search').oninput=()=>{clearTimeout(searchTimer);searchTimer=setTimeout(reload,180)};$('#heroPlay').onclick=()=>featured() && play(featured());$('#heroInfo').onclick=()=>featured() && detail(featured());$('#play').onclick=()=>play(active);$('#save').onclick=()=>{const id=String(active.id);saved.has(id)?saved.delete(id):saved.add(id);try{localStorage.setItem('ts-list',JSON.stringify([...saved]))}catch{}$('#save').textContent=saved.has(id)?'✓ In my list':'＋ My list';if(onlySaved)reload()};$('#settings').onclick=()=>$('#setup').showModal();
const posterObserver=new IntersectionObserver(entries=>{for(const entry of entries){if(!entry.isIntersecting)continue;posterObserver.unobserve(entry.target);posterQueue.push(entry.target);}drainPosters();},{rootMargin:'80px'});
const posterQueue=[];let posterBusy=false;
async function drainPosters(){if(posterBusy)return;posterBusy=true;while(posterQueue.length){const img=posterQueue.shift();if(!img.isConnected)continue;try{const row=await api('/api/movie/'+encodeURIComponent(img.dataset.movieId));const m=row.metadata||{};if(safe(m.poster))img.src=safe(m.poster);}catch{}}posterBusy=false;}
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
    streamUrl: row.playback_id ? '/stream/' + encodeURIComponent(row.playback_id) : (video ? url : null),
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

let generation = 0;
let loading = false;
let hasMore = false;
let cursor = null;
const sentinel = $('#catalogueEnd');
const observer = new IntersectionObserver(entries => {
  if (entries[0].isIntersecting && hasMore && !loading) {
    loadCatalogue(false).catch(showCatalogueError);
  }
}, {rootMargin: '300px'});

function showCatalogueError(error) {
  catalogueMessage = error.message;
  $('#empty').hidden = false;
  $('#empty').textContent = catalogueMessage;
}

function reload() {
  loadCatalogue().catch(showCatalogueError);
}

async function loadCatalogue(reset = true) {
  if (reset) {
    generation++;
    cursor = null;
    hasMore = false;
  }
  const current = generation;
  loading = true;
  observer.unobserve(sentinel);
  const params = new URLSearchParams({view: 'cinema', q: $('#search').value.trim()});
  if (cursor !== null) params.set('before', cursor);
  if (filter !== 'All') params.set('kind', filter);
  if (onlySaved) params.set('saved', [...saved].filter(id => /^[0-9]{1,18}$/.test(id)).join(','));
  try {
    const page = await api('/api/movies?' + params);
    if (current !== generation) return;
    const cards = page.map(adapt);
    items = reset ? cards : items.concat(cards);
    hasMore = page.length === 48;
    cursor = page.at(-1)?.id;
    catalogueMessage = '';
    $('#heroPlay').disabled = !featured()?.streamUrl;
    $('#heroInfo').disabled = !featured();
    render(cards, !reset);
  } catch (error) {
    if (current === generation) throw error;
  } finally {
    if (current === generation) loading = false;
  }
  if (current === generation && hasMore) observer.observe(sentinel);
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
reload();
if (!reduced && window.gsap) gsap.from('.hero-copy>*', {
  opacity: 0, y: 35, stagger: .13, duration: 1, clearProps: 'opacity,transform'
});
