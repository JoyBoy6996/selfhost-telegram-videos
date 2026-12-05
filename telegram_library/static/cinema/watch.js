function cleanMovieTitle(value) {
  const original=String(value||'');
  let name=original.replace(/\.(mkv|mp4|avi|webm|mov|m4v)$/i,'').replace(/[_.]+/g,' ').replace(/^\s*(?:(?:@\s*)?(?:tg\b|telegram\b|movies4u\b|movierulz\b|ibomma\b|moviezwap\b|uhd\d+\b|www\b)[\s@\-\[\]]*)+/i,'');
  name=name.split(/\b(?:19\d{2}|20\d{2}|\d{3,4}p|[48]k|web[ -]?dl|webrip|bluray|x26[45]|s\d{1,3}\s*e\d{1,4})\b/i)[0].trim().replace(/[-[(\s]+$/g,'');
  return name||original;
}
const $ = selector => document.querySelector(selector);
const video = $('video');
const id = encodeURIComponent(location.pathname.split('/').pop());
const endpoint = '/api/movie/' + id;
let stream = '', position = 0, attempt = 0, retries = 0, retryTimer, restorePosition = null, stableTimer, probe;
let recovering = false;
function setSource(path, at = 0, autoplay = false) {
  clearTimeout(retryTimer); clearTimeout(stableTimer); probe?.abort(); ++attempt;
  stream = path; position = at; restorePosition = at; retries = 0; recovering = true;
  video.src = path;
  if (autoplay) video.play().catch(() => {});
}
video.addEventListener('loadedmetadata', () => {
  if (restorePosition !== null) {
    if (restorePosition > 0 && restorePosition < video.duration) video.currentTime = restorePosition;
    restorePosition = null;
  }
  recovering = false;
});

async function titleData(suffix = '') {
  const response = await fetch(endpoint + suffix);
  if (response.status === 401) location.replace('/login');
  if (!response.ok) throw new Error('Title unavailable. Return to the library.');
  return response.json();
}

function showMetadata(row) {
  const metadata = row.metadata || {};
  $('#title').textContent = metadata.title || cleanMovieTitle(row.title);
  document.title = $('#title').textContent + ' | Telegram Streaming';
  $('#meta').textContent = [metadata.year, metadata.genre, metadata.runtime,
    metadata.rating ? 'IMDb ★ ' + metadata.rating : ''].filter(Boolean).join(' · ');
  $('#plot').textContent = metadata.description || 'No description available.';
  $('#cast').textContent = metadata.cast ? 'Cast: ' + metadata.cast : '';
  if (/^https:\/\//i.test(metadata.poster || '')) $('#poster').src = metadata.poster;
  if (/^tt[0-9]{7,10}$/i.test(metadata.imdbId || '')) {
    $('#imdb').href = 'https://www.imdb.com/title/' + metadata.imdbId + '/';
    $('#imdb').hidden = false;
  }
}

async function start() {
  try {
    const row = await titleData('?metadata=0');
    showMetadata(row);
    $('#download').href = '/stream/' + encodeURIComponent(row.id) + '?download=1';
    $('#download').hidden = false;
    if (row.playback_id || row.mime.startsWith('video/')) {
      stream = '/stream/' + encodeURIComponent(row.playback_id || row.id);
      setSource(stream);
    } else {
      $('#status').textContent = 'This file is available for download only.';
    }
    titleData().then(showMetadata).catch(() => {});
  } catch (error) {
    $('#status').textContent = error.message;
  }
}

$('#poster').onerror = () => {
  $('#poster').onerror = null;
  $('#poster').src = '/cinema/art/orbit.svg';
};
video.ontimeupdate = () => { if (!recovering && Number.isFinite(video.currentTime)) position = video.currentTime; };
video.onerror = async () => {
  if (!stream) return;
  clearTimeout(stableTimer); clearTimeout(retryTimer); probe?.abort();
  const request = ++attempt;
  recovering = true;
  probe = new AbortController();
  const controller = probe;
  const timeout = setTimeout(() => controller.abort(), 10000);
  let message = 'Playback failed. Retry or download the original.';
  let retryable = video.error?.code !== 4;
  let delay = 3;
  try {
    const response = await fetch(stream, {headers: {Range: 'bytes=0-0'}, signal: controller.signal, cache: 'no-store'});
    if (response.status === 401) { location.replace('/login'); return; }
    if (response.status === 503) {
      delay = Math.max(3, Number(response.headers.get('Retry-After')) || 5);
      message = (response.headers.get('X-Stream-State') === 'cooldown'
        ? 'Telegram is throttling streams.' : 'Stream unavailable or busy.')
        + ' Retry in ' + (response.headers.get('Retry-After') || '5') + ' seconds.';
    } else if (response.status === 502) {
      message = 'Telegram did not respond. Retry to continue playback.';
    } else if ([404, 409].includes(response.status)) {
      message = 'File changed or removed. Refresh the library.';
      retryable = false;
    }
    await response.body?.cancel();
  } catch {
    message = 'The connection was interrupted. Retry to continue playback.';
  } finally { clearTimeout(timeout); }
  if (request !== attempt) return;
  $('#status').textContent = message;
  $('#retry').hidden = !retryable;
  if (retryable && retries < 3 && delay <= 120) {
    clearTimeout(retryTimer);
    retryTimer = setTimeout(() => { if (request === attempt) { retries++; retryPlayback(); } }, delay * 1000);
  }
};
function retryPlayback() {
  clearTimeout(retryTimer); probe?.abort(); ++attempt;
  restorePosition = position; recovering = true;
  $('#status').textContent = 'Reconnecting…';
  $('#retry').hidden = true;
  video.load();
  video.play().catch(() => {});
}
$('#retry').onclick = () => { retries = 0; retryPlayback(); };
video.addEventListener('waiting', () => { if (!video.paused && !video.error) $('#status').textContent = 'Buffering…'; });
video.addEventListener('playing', () => {
  clearTimeout(retryTimer); clearTimeout(stableTimer);
  $('#status').textContent = ''; $('#retry').hidden = true;
  stableTimer = setTimeout(() => { if (!video.paused && !video.error && video.readyState >= 3) retries = 0; }, 30000);
});
window.addEventListener('pagehide', () => { clearTimeout(retryTimer); clearTimeout(stableTimer); probe?.abort(); });
start();
