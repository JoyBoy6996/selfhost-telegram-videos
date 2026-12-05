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
let stream = '', position = 0, attempt = 0, retries = 0, retryTimer;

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
      video.src = stream;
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
video.ontimeupdate = () => { if (video.currentTime > 0) position = video.currentTime; };
video.onerror = async () => {
  if (!stream) return;
  const request = ++attempt;
  let message = 'Playback failed. Retry or download the original.';
  let retryable = video.error?.code !== 4;
  let delay = 3;
  try {
    const response = await fetch(stream, {headers: {Range: 'bytes=0-0'}});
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
  }
  if (request !== attempt) return;
  $('#status').textContent = message;
  $('#retry').hidden = !retryable;
  if (retryable && retries < 3 && delay <= 120) {
    clearTimeout(retryTimer);
    retryTimer = setTimeout(() => { if (request === attempt) { retries++; $('#retry').click(); } }, delay * 1000);
  }
};
$('#retry').onclick = () => {
  clearTimeout(retryTimer);
  ++attempt;
  const resume = position;
  $('#status').textContent = '';
  $('#retry').hidden = true;
  video.addEventListener('loadedmetadata', () => {
    if (resume > 0 && resume < video.duration) video.currentTime = resume;
  }, {once: true});
  video.load();
  video.play().catch(() => {});
};
video.addEventListener('playing', () => { clearTimeout(retryTimer); $('#status').textContent = ''; $('#retry').hidden = true; });
start();
