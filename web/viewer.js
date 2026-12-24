'use strict';
const refresh = document.getElementById('refresh'),
  logout = document.getElementById('logout'),
  image = document.getElementById('image'),
  empty = document.getElementById('empty'),
  status = document.getElementById('status'),
  info = document.getElementById('capture-info');
const stale = document.getElementById('stale');
let busy = false,
  imageUrl = null,
  ended = false;
const headers = { 'X-ScreenaDoro-Request': '1' };
const sessionChannel =
  typeof BroadcastChannel === 'function' ? new BroadcastChannel('screenadoro-session') : null;
if (sessionChannel) sessionChannel.onmessage = () => signedOut();
let expiryTimer;

async function checkSession() {
  if (ended) return;
  try {
    const response = await fetch('/v1/session', {
      method: 'POST',
      headers,
      cache: 'no-store',
      redirect: 'error',
      signal: AbortSignal.timeout(8000),
    });
    if (response.status === 401) return signedOut();
    if (!response.ok) throw new Error();
    const ttl = Number(await response.text());
    if (!Number.isFinite(ttl) || ttl <= 0) throw new Error();
    clearTimeout(expiryTimer);
    if (!ended) expiryTimer = setTimeout(checkSession, ttl * 1000);
  } catch {
    if (ended) return;
    ended = true;
    clearImage();
    status.textContent = 'Session check failed. Reload to reconnect.';
  }
}
document.addEventListener('DOMContentLoaded', checkSession, { once: true });
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) checkSession();
});

function clearImage() {
  clearTimeout(expiryTimer);
  window.timeline?.stop();
  stale.hidden = true;
  info.textContent = 'No screenshot yet';
  if (imageUrl) {
    URL.revokeObjectURL(imageUrl);
    imageUrl = null;
  }
  image.removeAttribute('src');
  image.hidden = true;
  empty.hidden = false;
}
function signedOut() {
  ended = true;
  clearImage();
  location.replace('/');
}
async function capture() {
  if (ended || busy || document.hidden) return;
  busy = true;
  refresh.disabled = true;
  status.textContent = 'Requesting screenshot...';
  try {
    const r = await fetch('/v1/screenshot', {
      method: 'POST',
      headers,
      credentials: 'same-origin',
      cache: 'no-store',
      redirect: 'error',
    });
    if (ended) return;
    if (r.status === 401) {
      signedOut();
      return;
    }
    if (!r.ok) {
      throw new Error(await r.text());
    }
    if (r.headers.get('Content-Type') !== 'image/jpeg') throw new Error('Invalid response.');
    const blob = await r.blob();
    if (ended) return;
    if (blob.size > 20 * 1024 * 1024) throw new Error('Image too large.');
    const candidate = URL.createObjectURL(blob);
    try {
      const probe = new Image();
      probe.src = candidate;
      await probe.decode();
      if (ended) {
        URL.revokeObjectURL(candidate);
        return;
      }
      if (imageUrl) URL.revokeObjectURL(imageUrl);
      imageUrl = candidate;
      image.src = imageUrl;
      image.hidden = false;
      stale.hidden = true;
      empty.hidden = true;
      info.textContent =
        probe.naturalWidth +
        ' x ' +
        probe.naturalHeight +
        ' | Received ' +
        new Date().toLocaleString();
      status.textContent = 'Screenshot received.';
      window.timeline?.addScreenshot(blob, probe);
    } catch (e) {
      URL.revokeObjectURL(candidate);
      throw e;
    }
  } catch (e) {
    if (!ended) {
      stale.hidden = !imageUrl;
      status.textContent =
        (e.message || 'Capture failed.') +
        (imageUrl ? ' Last successful screenshot retained.' : '');
    }
  } finally {
    busy = false;
    refresh.disabled = false;
  }
}
refresh.addEventListener('click', capture);
logout.addEventListener('click', async () => {
  ended = true;
  clearImage();
  logout.disabled = true;
  try {
    const r = await fetch('/v1/logout', {
      method: 'POST',
      headers,
      credentials: 'same-origin',
      cache: 'no-store',
      redirect: 'error',
    });
    if (!r.ok) throw new Error('Sign out failed.');
    sessionChannel?.postMessage('logout');
    signedOut();
  } catch (e) {
    status.textContent = 'Sign out failed. Retry or close this tab.';
    logout.disabled = false;
  }
});
window.addEventListener('pagehide', () => {
  sessionChannel?.close();
  ended = true;
  clearImage();
});
window.addEventListener('pageshow', (e) => {
  if (e.persisted) location.replace('/');
});
if (location.pathname === '/view') {
  history.replaceState(null, '', '/');
  document.addEventListener('DOMContentLoaded', capture, { once: true });
}
