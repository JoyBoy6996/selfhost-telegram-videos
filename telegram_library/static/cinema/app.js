function cleanMovieTitle(value) {
  const original=String(value||'');
  let name=original.replace(/\.(mkv|mp4|avi|webm|mov|m4v)$/i,'').replace(/[_.]+/g,' ').replace(/^\s*(?:(?:@\s*)?(?:tg\b|telegram\b|movies4u\b|movierulz\b|ibomma\b|moviezwap\b|uhd\d+\b|www\b)[\s@\-\[\]]*)+/i,'');
  name=name.split(/\b(?:19\d{2}|20\d{2}|\d{3,4}p|[48]k|web[ -]?dl|webrip|bluray|x26[45]|s\d{1,3}\s*e\d{1,4})\b/i)[0].trim().replace(/[-[(\s]+$/g,'');
  return name||original;
}
const $ = selector => document.querySelector(selector);
const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
const rails = new Map();
let items = [], active = null, filter = 'All', onlySaved = false, searchTimer;
let saved = new Set();
try { saved = new Set(JSON.parse(localStorage.getItem('ts-list') || '[]').map(String)); } catch {}

function safe(value) {
  if (!value) return '';
  try {
    const url = new URL(value, location.href);
    return url.protocol === 'https:' || url.origin === location.origin ? url.href : '';
  } catch { return ''; }
}

function imageLayer(url) {
  return 'url(' + JSON.stringify(safe(url) || '/cinema/art/orbit.svg') + ')';
}

const posterObserver = new IntersectionObserver(entries => {
  for (const entry of entries) {
    if (!entry.isIntersecting) continue;
    posterObserver.unobserve(entry.target);
    posterQueue.push(entry.target);
  }
  drainPosters();
}, {rootMargin: '80px'});
const posterQueue = [];
let posterBusy = false;

async function drainPosters() {
  if (posterBusy) return;
  posterBusy = true;
  while (posterQueue.length) {
    const image = posterQueue.shift();
    if (!image.isConnected) continue;
    try {
      const row = await api('/api/movie/' + encodeURIComponent(image.dataset.movieId));
      if (safe(row.metadata?.poster)) image.src = safe(row.metadata.poster);
    } catch {}
  }
  posterBusy = false;
}

function createRail(label) {
  const section = document.createElement('section');
  section.className = 'rail';
  const heading = document.createElement('div');
  heading.className = 'rail-heading';
  const title = document.createElement('h3');
  title.textContent = label;
  const controls = document.createElement('div');
  controls.className = 'rail-controls';
  const track = document.createElement('div');
  track.className = 'rail-track';
  track.tabIndex = 0;
  track.setAttribute('role', 'group');
  track.setAttribute('aria-label', label);
  const scroll = direction => track.scrollBy({left: direction * track.clientWidth * .85,
    behavior: reduced ? 'instant' : 'smooth'});
  track.addEventListener('keydown', event => {
    if (event.target !== track || !['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
    event.preventDefault();
    scroll(event.key === 'ArrowLeft' ? -1 : 1);
  });
  const arrows = [-1, 1].map(direction => {
    const button = document.createElement('button');
    button.textContent = direction < 0 ? '‹' : '›';
    button.setAttribute('aria-label', (direction < 0 ? 'Previous ' : 'Next ') + label.toLowerCase());
    button.onclick = () => scroll(direction);
    controls.append(button);
    return button;
  });
  function update() {
    arrows[0].disabled = track.scrollLeft <= 1;
    arrows[1].disabled = track.scrollLeft + track.clientWidth >= track.scrollWidth - 1;
  }
  track.addEventListener('scroll', update, {passive: true});
  heading.append(title, controls);
  section.append(heading, track);
  $('#cards').append(section);
  rails.set(label, {track, update});
  return rails.get(label);
}

function card(movie) {
  const button = document.createElement('button');
  button.className = 'movie';
  button.setAttribute('aria-label', movie.title + ' details');
  const image = document.createElement('img');
  image.className = 'poster';
  image.src = movie.poster;
  image.alt = '';
  image.loading = 'lazy';
  image.dataset.movieId = movie.id;
  image.onerror = () => { image.onerror = null; image.src = movie.poster; };
  const info = document.createElement('div');
  info.className = 'movie-info';
  const title = document.createElement('strong');
  title.textContent = movie.title;
  const type = document.createElement('small');
  type.textContent = (movie.type === 'Movie' ? 'Film' : movie.type) + ' · ' + movie.files.length + ' files';
  info.append(title, type);
  button.append(image, info);
  button.onclick = () => detail(movie);
  if (!reduced && matchMedia('(pointer: fine)').matches) {
    button.onpointermove = event => {
      const box = button.getBoundingClientRect();
      const x = ((event.clientX - box.left) / box.width - .5) * 10;
      const y = (.5 - (event.clientY - box.top) / box.height) * 10;
      button.style.transform = `perspective(850px) rotateX(${y}deg) rotateY(${x}deg)`;
    };
    button.onpointerleave = () => { button.style.transform = ''; };
  }
  if (movie.streamUrl) posterObserver.observe(image);
  return button;
}

function render(list = items, append = false) {
  if (!append) {
    posterObserver.disconnect();
    $('#cards').replaceChildren();
    rails.clear();
  }
  const query = $('#search').value.trim();
  $('#libraryTitle').textContent = onlySaved ? 'My list' : query ? 'Search results' :
    filter === 'Movie' ? 'Films' : filter === 'Series' ? 'Series' : 'Explore the library';
  $('#count').textContent = items.length ? items.length + (items.length === 1 ? ' title' : ' titles') : '';
  $('#empty').hidden = items.length > 0;
  $('#empty').textContent = catalogueMessage || (query || filter !== 'All' || onlySaved ?
    'No matching titles.' : 'No files have been indexed yet.');
  for (const movie of list) {
    const label = query || onlySaved ? 'Titles' : {Movie: 'Films', Series: 'Series', File: 'Other files'}[movie.type];
    (rails.get(label) || createRail(label)).track.append(card(movie));
  }
  for (const rail of rails.values()) rail.update();
}

async function detail(movie) {
  active = movie;
  $('#detailTitle').textContent = movie.title;
  $('#detail').dataset.movieId = movie.id;
  $('#description').textContent = '';
  $('#detailMeta').textContent = '';
  $('#detailArt').style.backgroundImage = imageLayer(movie.poster);
  const imdb = $('#detailImdb');
  imdb.hidden = true;
  imdb.removeAttribute('href');
  $('#save').textContent = movie.files.some(f => saved.has(String(f.id))) ? 'Remove from my list' : 'Add to my list';
  $('#download').hidden = true;
  $('#play').hidden = true;
  renderFiles(movie);
  $('#detail').showModal();
  try {
    const {metadata = {}} = await api('/api/movie/' + encodeURIComponent(movie.id));
    if (active !== movie || !$('#detail').open) return;
    $('#detailTitle').textContent = metadata.title || movie.title;
    $('#description').textContent = metadata.description || 'No description available for this title.';
    $('#detailMeta').textContent = [metadata.year, metadata.genre, metadata.runtime,
      metadata.rating ? 'IMDb ' + metadata.rating : ''].filter(Boolean).join(' · ');
    if (safe(metadata.backdrop || metadata.poster)) $('#detailArt').style.backgroundImage = imageLayer(metadata.backdrop || metadata.poster);
    if (/^tt[0-9]{7,10}$/i.test(metadata.imdbId || '')) {
      imdb.href = 'https://www.imdb.com/title/' + metadata.imdbId + '/';
      imdb.hidden = false;
    }
  } catch {}
}

function play(movie) {
  if (movie) detail(movie);
}
function renderFiles(movie) {
  const list = $('#availableFiles');
  list.replaceChildren();
  let previous = null;
  for (const file of movie.files) {
    if (file.season != null && file.season !== previous) {
      const heading = document.createElement('h3');
      heading.textContent = 'Season ' + file.season;
      list.append(heading);
      previous = file.season;
    }
    const row = document.createElement('div');
    row.className = 'variant-row';
    const name = document.createElement('strong');
    name.textContent = (file.episode != null ? 'Episode ' + file.episode + ' · ' : file.part ? 'Part ' + file.part + ' · ' : '') + ([file.title.match(/(?:\d{3,4}p|4k)/i)?.[0],file.title.match(/(?:telugu|hindi|tamil|english|malayalam|kannada)/i)?.[0],file.title.match(/(?:web[ ._-]?dl|webrip|bluray)/i)?.[0]].filter(Boolean).join(' · ') || 'Original file');
    name.title = file.title;
    const size = document.createElement('small');
    size.textContent = (file.size / 1048576).toFixed(1) + ' MB';
    const actions = document.createElement('div');
    actions.className = 'actions';
    if (file.playback_id || file.mime.startsWith('video/')) {
      const watch = document.createElement('a');
      watch.className = 'action-link';
      watch.href = '/watch/' + encodeURIComponent(file.id);
      watch.textContent = '▶ Watch';
      actions.append(watch);
    }
    const download = document.createElement('a');
    download.className = 'action-link';
    download.href = '/stream/' + encodeURIComponent(file.id) + '?download=1';
    download.textContent = 'Download';
    actions.append(download);
    row.append(name, size, actions);
    list.append(row);
  }
}

function selectFilter(value, watchlist = false) {
  filter = value;
  onlySaved = watchlist;
  document.querySelectorAll('[data-filter]').forEach(button => {
    button.setAttribute('aria-pressed', button.dataset.filter === value && !watchlist);
  });
  $('#saved').setAttribute('aria-pressed', watchlist);
  reload();
}

document.querySelectorAll('.close').forEach(button => {
  button.onclick = () => button.closest('dialog').close();
});
document.querySelectorAll('[data-filter]').forEach(button => {
  button.onclick = () => selectFilter(button.dataset.filter);
});
window.addEventListener('resize', () => { for (const rail of rails.values()) rail.update(); });
$('#saved').onclick = () => selectFilter('All', !onlySaved);
$('#search').oninput = () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(reload, 180);
};
$('#play').onclick = () => play(active);
$('#save').onclick = () => {
  const id = String(active.id);
  if (active.files.some(f => saved.has(String(f.id)))) active.files.forEach(f => saved.delete(String(f.id)));
  else saved.add(id);
  try { localStorage.setItem('ts-list', JSON.stringify([...saved])); } catch {}
  $('#save').textContent = saved.has(id) ? 'Remove from my list' : 'Add to my list';
  if (onlySaved) reload();
};
$('#settings').onclick = () => $('#setup').showModal();

let catalogueMessage = 'Loading catalogue…';
const artwork = ['orbit', 'rift', 'echo', 'tide', 'ash', 'void'];

let featureIndex = 0;
let featureRequest = 0;

function updateFeaturePicker(titles) {
  const picker = $('#featurePicker');
  if (picker.childElementCount !== titles.length ||
      titles.some((item, index) => picker.children[index]?.dataset.id !== String(item.id))) {
    picker.replaceChildren(...titles.map((item, index) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.id = item.id;
      button.setAttribute('aria-label', 'Feature ' + item.title);
      button.onclick = () => {
        if (featureIndex === index) return;
        featureIndex = index;
        showFeature({transition: true});
      };
      return button;
    }));
  }
  for (const [index, button] of Array.from(picker.children).entries()) {
    button.setAttribute('aria-pressed', index === featureIndex);
  }
}

function featuredTitles() {
  return items.filter(item => item.streamUrl).slice(0, 6);
}

function featured() {
  return featuredTitles()[featureIndex];
}

async function showFeature({transition = false} = {}) {
  const request = ++featureRequest;
  const titles = featuredTitles();
  const movie = featured();
  const art = $('.hero-art');
  const description = $('#heroDescription');
  const facts = $('#heroMetadata');
  const cover = $('#featurePoster');
  cover.hidden = true;
  cover.style.backgroundImage = '';
  facts.hidden = true;
  $('#heroLabel').textContent = movie ? 'Featured' : 'Private cinema';
  $('#heroTitle').textContent = movie?.title || 'Telegram Streaming';
  description.hidden = true;
  art.classList.remove('has-poster', 'has-backdrop');
  art.style.backgroundImage = movie ? imageLayer(movie.poster) : '';
  $('#heroPlay').hidden = $('#heroInfo').hidden = !movie;
  $('#featureControls').hidden = titles.length < 2;
  updateFeaturePicker(titles);
  if (transition && !reduced) {
    art.animate?.([{opacity: .5}, {opacity: 1}], {duration: 460, easing: 'ease-out'});
    $('.hero-copy').animate?.([{opacity: .3, transform: 'translateY(7px)'}, {opacity: 1, transform: 'none'}],
      {duration: 260, easing: 'ease-out'});
  }
  if (!movie) return;
  try {
    const {metadata = {}} = await api('/api/movie/' + encodeURIComponent(movie.id));
    if (request !== featureRequest) return;
    $('#heroTitle').textContent = metadata.title || movie.title;
    description.textContent = metadata.description || '';
    description.hidden = !metadata.description;
    facts.textContent = [metadata.year, metadata.genre, metadata.runtime].filter(Boolean).join('  /  ');
    facts.hidden = !facts.textContent;
    if (safe(metadata.poster)) {
      const poster = new Image();
      poster.onload = () => {
        if (request !== featureRequest) return;
        art.classList.add('has-poster');
        art.style.backgroundImage = imageLayer(safe(metadata.backdrop) || poster.src);
        art.classList.toggle('has-backdrop', !!safe(metadata.backdrop));
        cover.style.backgroundImage = imageLayer(poster.src);
        cover.hidden = false;
        if (!reduced) cover.animate?.([{opacity: 0}, {opacity: 1}], {duration: 380, easing: 'ease-out'});
      };
      poster.src = metadata.poster;
    }
  } catch {}
}

function changeFeature(direction) {
  const count = featuredTitles().length;
  if (!count) return;
  featureIndex = (featureIndex + count + direction) % count;
  showFeature({transition: true});
}

function adapt(row) {
  const url = '/stream/' + encodeURIComponent(row.id);
  const video = row.mime.startsWith('video/');
  const series = /(?:^|[^a-z0-9])s[0-9]{1,3}[ ._-]*e[0-9]{1,4}(?![0-9])/i.test(row.title);
  return {
    id: row.id,
    title: row.group_title || cleanMovieTitle(row.title),
    files: row.files || [row],
    type: row.kind || (video ? (series ? 'Series' : 'Movie') : 'File'),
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
sentinel.onclick = () => loadCatalogue(false).catch(showCatalogueError);

function showCatalogueError(error) {
  catalogueMessage = error.message;
  $('#empty').hidden = false;
  $('#empty').textContent = catalogueMessage;
}

function reload() {
  loadCatalogue().catch(showCatalogueError);
}

async function loadCatalogue(reset = true) {
  if (!reset && (loading || !hasMore)) return;
  if (reset) {
    generation++;
    cursor = null;
    hasMore = false;
    featureIndex = 0;
  }
  const current = generation;
  loading = true;
  sentinel.disabled = true;
  const params = new URLSearchParams({view: 'cinema', grouped: '1', q: $('#search').value.trim()});
  params.set('offset', String(reset ? 0 : items.length));
  for (const key of ['sort','quality','language','year']) {
    const value = $('#'+key).value.trim();
    if (value && (key !== 'year' || /^\d{4}$/.test(value))) params.set(key,value);
  }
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
    if (reset || !featured()) showFeature();
    render(cards, !reset);
  } catch (error) {
    if (current === generation) throw error;
  } finally {
    if (current === generation) {
      loading = false;
      sentinel.disabled = false;
      sentinel.hidden = !hasMore;
    }
  }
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

$('#heroPlay').onclick = () => play(featured());
$('#heroInfo').onclick = () => { if (featured()) detail(featured()); };
$('#previousFeature').onclick = () => changeFeature(-1);
$('#nextFeature').onclick = () => changeFeature(1);
render();
reload();
if (!reduced && window.gsap) gsap.from('.hero-copy>*', {
  opacity: 0, y: 35, stagger: .13, duration: 1, clearProps: 'opacity,transform'
});

document.querySelector('#metadataCheck').addEventListener('click',async()=>{const out=document.querySelector('#metadataStatus');out.textContent='Checking providers…';try{const r=await fetch('/api/metadata/status');if(!r.ok)throw Error();const data=await r.json();out.textContent='TMDB: '+data.tmdb+' · OMDb: '+data.omdb}catch{out.textContent='Diagnostics unavailable.'}});
document.querySelector('#matchMovie').addEventListener('click',async()=>{const id=document.querySelector('#detail').dataset.movieId;const value=document.querySelector('#matchId').value.trim();const out=document.querySelector('#matchStatus');out.textContent='Matching…';try{const r=await fetch('/api/metadata/'+encodeURIComponent(id),{method:'POST',headers:{'Content-Type':'application/json','X-Library-Request':'1'},body:JSON.stringify({imdb:value})});const data=await r.json();if(!r.ok)throw Error(data.error||'Match failed');const m=data.metadata||{};if(!m.title)throw Error('No metadata returned. Check provider status.');document.querySelector('#detailTitle').textContent=m.title;document.querySelector('#description').textContent=m.description||'No description available.';if(safe(m.poster))document.querySelector('#detailArt').style.backgroundImage=imageLayer(m.poster);out.textContent='Matched for this server session.'}catch(e){out.textContent=e.message}});

fetch('/api/status').then(r=>r.ok?r.json():null).then(s=>{if(!s)return;if(s.environmentManaged){document.querySelector('#manageBots').hidden=true;const note=document.createElement('p');note.textContent='Telegram and bots are configured in the deployment environment.';document.querySelector('#config').append(note)}if(s.title){document.title=s.title;document.querySelectorAll('.wordmark').forEach(el=>{el.textContent=s.title})}}).catch(()=>{});

for(const key of ['sort','quality','language','year']) $('#'+key).addEventListener('change',reload);
$('#resetFilters').onclick=()=>{ $('#sort').value='newest';for(const key of ['quality','language','year','search'])$('#'+key).value='';reload() };
async function showHistory(){
 const list=$('#historyItems'),status=$('#historyStatus');
 list.replaceChildren();status.textContent='Loading history…';
 try{
  const rows=await api('/api/history');
  for(const row of rows){
   const a=document.createElement('a');a.className='resume-card';a.href='/watch/'+encodeURIComponent(row.id);
   const title=document.createElement('strong');title.textContent=cleanMovieTitle(row.title);
   const progress=document.createElement('progress');progress.max=row.duration;progress.value=row.position;
   const time=document.createElement('small');time.textContent=Math.floor(row.position/60)+' min watched';
   a.append(title,progress,time);list.append(a);
  }
  status.textContent=rows.length?'':'No watch history yet.';
 }catch(e){status.textContent=e.message}
}
$('#historyButton').onclick=()=>{$('#historyDialog').showModal();showHistory()};
$('#clearHistory').onclick=async()=>{if(!confirm('Clear all watch history?'))return;try{await api('/api/history/clear','POST');localStorage.removeItem('ts-resume-v1');$('#resumeCards').replaceChildren();$('#resumeRail').hidden=true;showHistory()}catch(e){$('#historyStatus').textContent=e.message}};
