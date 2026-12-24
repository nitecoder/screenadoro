'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const day = 24 * 60 * 60 * 1000;
  const modes = {gentle: 'Gentle', important: 'Important', shark: 'Grandpa Shark'};
  const outcomes = {ack: 'Acknowledged', closed: 'Closed without acknowledgment', unknown: 'No confirmation'};
  const channel = typeof BroadcastChannel === 'function' ? new BroadcastChannel('screenpeek') : null;
  let limit = 40, pinnedOnly = false, revision = 0, stopped = false;
  let latest, selected, previewUrl, polling, pending;
  const thumbnails = [];

  // Keep full-size JPEGs separate so listing events only loads tiny previews.
  const db = new Promise((resolve, reject) => {
    const open = indexedDB.open('screenpeek', 1);
    open.onupgradeneeded = () => {
      const events = open.result.createObjectStore('events', {keyPath: 'id', autoIncrement: true});
      events.createIndex('expires', 'expires');
      events.createIndex('pending', 'pending');
      events.createIndex('pins', 'pin');
      open.result.createObjectStore('images');
    };
    open.onerror = () => reject(open.error);
    open.onsuccess = () => resolve(open.result);
  });

  async function transaction(mode, work) {
    const database = await db;
    return new Promise((resolve, reject) => {
      const tx = database.transaction(['events', 'images'], mode);
      const events = tx.objectStore('events'), images = tx.objectStore('images');
      tx.onabort = () => reject(tx.error);
      tx.oncomplete = () => resolve();
      work(events, images);
    });
  }

  function storageError() {
    if (stopped) return;
    $('storage').hidden = false;
    $('storage').textContent = 'Could not access local history. Check browser storage or free space.';
  }

  function notifyChange() {
    if (stopped) return;
    channel?.postMessage('changed');
    render().catch(storageError);
  }

  async function save(event, blob) {
    event.expires = event.at + day;
    await transaction('readwrite', (events, images) => {
      const add = events.add(event);
      if (blob) add.onsuccess = () => images.add(blob, add.result);
    });
    notifyChange();
  }

  async function cleanup() {
    if (stopped) return;
    let changed = false;
    await transaction('readwrite', (events, images) => {
      // Pinned entries have no expires field and are absent from this index.
      const query = events.index('expires').openKeyCursor(IDBKeyRange.upperBound(Date.now()));
      query.onsuccess = () => {
        const cursor = query.result;
        if (!cursor) return;
        events.delete(cursor.primaryKey);
        images.delete(cursor.primaryKey);
        changed = true;
        cursor.continue();
      };
    });
    if (changed) notifyChange();
  }

  function closePreview() {
    $('preview').close();
    $('saved-image').removeAttribute('src');
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = selected = null;
  }

  async function edit(id, remove = false) {
    await transaction('readwrite', (events, images) => {
      const get = events.get(id);
      get.onsuccess = () => {
        const entry = get.result;
        if (!entry) return;
        if (remove || entry.at + day <= Date.now()) {
          events.delete(id);
          images.delete(id);
        } else if (entry.pin) {
          delete entry.pin;
          entry.expires = entry.at + day;
          events.put(entry);
        } else {
          entry.pin = 1;
          delete entry.expires;
          events.put(entry);
        }
      };
    });
    notifyChange();
  }

  function download({blob, at}) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'screenpeek-' + new Date(at).toISOString().replace(/[:.]/g, '-') + '.jpg';
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  }

  async function preview(entry) {
    let blob;
    await transaction('readonly', (_, images) => {
      const get = images.get(entry.id);
      get.onsuccess = () => { blob = get.result; };
    });
    if (!blob || stopped) return;
    closePreview();
    selected = {...entry, blob};
    previewUrl = URL.createObjectURL(blob);
    $('saved-image').src = previewUrl;
    $('preview-title').textContent = 'Saved · ' + new Date(entry.at).toLocaleString();
    $('saved-pin').textContent = entry.pin ? 'Unpin' : 'Pin';
    $('preview').showModal();
  }

  function pin(entry) {
    if (entry.pin && entry.at + day <= Date.now() &&
        !confirm('This screenshot is over 24 hours old. Unpin and delete it?')) return;
    edit(entry.id).catch(storageError);
  }

  function element(tag, cls, text) {
    const node = document.createElement(tag);
    node.className = cls;
    if (text) node.textContent = text;
    return node;
  }

  function row(entry) {
    const item = element('article', 'entry ' + entry.kind);
    const details = element('div', 'details');
    const date = new Date(entry.at);
    const time = element('time', '', date.toLocaleString(undefined, {
      month:'short', day:'numeric', hour:'numeric', minute:'2-digit', second:'2-digit'
    }));
    time.dateTime = date.toISOString();
    if (entry.kind === 'image') {
      const view = element('button', 'shot');
      const img = element('img', '');
      img.alt = '';
      img.src = URL.createObjectURL(entry.thumb);
      thumbnails.push(img.src);
      details.append(element('strong', '', 'Screenshot'), time);
      view.append(img, details);
      view.onclick = () => preview(entry).catch(storageError);
      const toggle = element('button', 'link', entry.pin ? 'Unpin' : 'Pin');
      toggle.onclick = () => pin(entry);
      item.append(view, toggle);
    } else {
      const title = entry.kind === 'message' ? modes[entry.mode] + ' sent' : outcomes[entry.kind];
      details.append(element('strong', '', title), element('p', '', entry.text), time);
      item.append(element('span', 'event-mark', entry.kind === 'ack' ? '✓' : '↗'), details);
    }
    return item;
  }

  function clearList() {
    $('entries').replaceChildren();
    for (const url of thumbnails.splice(0)) URL.revokeObjectURL(url);
  }

  async function render() {
    const version = ++revision, page = [];
    let more = false;
    await transaction('readonly', events => {
      const source = pinnedOnly ? events.index('pins') : events;
      const list = source.openCursor(null, 'prev');
      list.onsuccess = () => {
        const cursor = list.result;
        if (!cursor) return;
        if (page.length >= limit) { more = true; return; }
        page.push(cursor.value);
        cursor.continue();
      };
      if (selected) {
        const id = selected.id;
        const get = events.get(id);
        get.onsuccess = () => {
          if (selected?.id !== id || version !== revision) return;
          if (!get.result) closePreview();
          else {
            selected.pin = get.result.pin;
            $('saved-pin').textContent = selected.pin ? 'Unpin' : 'Pin';
          }
        };
      }
    });
    if (stopped || version !== revision) return;
    clearList();
    $('entries').append(...page.map(row));
    if (!page.length) $('entries').append(element('p', 'sub', pinnedOnly ? 'No pinned screenshots.' : 'No activity yet.'));
    $('older').hidden = !more;
  }

  function addScreenshot(blob, probe) {
    if (stopped) return;
    const at = Date.now();
    latest = {blob, at};
    $('download').disabled = false;
    try {
      makeThumbnail(blob, probe, at);
    } catch {
      storageError();
    }
  }

  function makeThumbnail(blob, probe, at) {
    const canvas = document.createElement('canvas');
    canvas.width = 152;
    canvas.height = 100;
    const scale = Math.min(152 / probe.naturalWidth, 100 / probe.naturalHeight);
    const w = probe.naturalWidth * scale, h = probe.naturalHeight * scale;
    canvas.getContext('2d').drawImage(probe, (152-w)/2, (100-h)/2, w, h);
    canvas.toBlob(thumb => {
      if (thumb) save({kind:'image', at, thumb}, blob).catch(storageError);
      else storageError();
    }, 'image/jpeg', 0.76);
  }

  async function post(path, data) {
    const options = {method:'POST', credentials:'same-origin', cache:'no-store', redirect:'error',
      headers:{'X-Screenpeek-Request':'1'}};
    if (data) {
      options.headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(data);
    }
    const response = await fetch(path, options);
    if (response.status === 401) signedOut();
    if (!response.ok) throw new Error(await response.text());
    return response;
  }

  // A receipt is consumed atomically, including when two tabs poll the same login.
  async function poll() {
    if (stopped || polling) return;
    polling = true;
    try {
      const waiting = [];
      await transaction('readonly', events => {
        const get = events.index('pending').getAll();
        get.onsuccess = () => waiting.push(...get.result);
      }).catch(storageError);
      if (pending && !waiting.some(e => e.pending === pending.pending)) waiting.push(pending);
      if (!waiting.length || stopped) return;
      const receipts = await (await post('/v1/receipts')).json();
      for (const event of waiting) {
        const receipt = receipts.find(r => r.id === event.pending);
        if (!receipt && Date.now() - event.at < 130000) continue;
        if (stopped) return;
        const kind = receipt?.state || 'unknown';
        const at = receipt?.at || Date.now();
        const result = {kind, at, expires: at+day, text:event.text, messageId:event.pending};
        if (pending?.pending === event.pending) pending = null;
        $('status').textContent = outcomes[kind] + ' · ' + new Date(at).toLocaleTimeString();
        await transaction('readwrite', events => {
          const get = events.index('pending').get(event.pending);
          get.onsuccess = () => {
            if (!get.result) return;
            const original = get.result;
            delete original.pending;
            events.put(original);
            events.add(result);
          };
        }).catch(storageError);
        notifyChange();
      }
    } catch {
      if (!stopped) $('status').textContent = 'Checking for acknowledgment again shortly.';
    } finally {
      polling = false;
    }
  }

  $('mode').onchange = () => {
    $('hint').textContent = $('mode').value === 'gentle'
      ? 'Notification only'
      : 'Acknowledgment · 90s';
  };
  document.querySelectorAll('[data-text]').forEach(button => {
    button.onclick = () => {
      $('message-text').value = button.dataset.text;
      $('message-text').focus();
    };
  });
  $('message-form').onsubmit = async e => {
    e.preventDefault();
    if (stopped || $('send').disabled) return;
    const text = $('message-text').value.trim(), mode = $('mode').value;
    if (!text) { $('status').textContent = 'Enter a message.'; return; }
    $('send').disabled = true;
    $('status').textContent = 'Sending message...';
    try {
      const id = await (await post('/v1/message', {mode, text})).text();
      if (stopped) return;
      const event = {kind:'message', at:Date.now(), text, mode, messageId:id};
      if (mode !== 'gentle') {
        event.pending = id;
        pending = event;
      }
      if ($('message-text').value.trim() === text) $('message-text').value = '';
      $('status').textContent = mode === 'gentle' ? 'Notification sent.' : 'Sent. Waiting for acknowledgment.';
      await save(event).catch(storageError);
      poll();
    } catch (err) {
      $('status').textContent = err.message;
    } finally {
      $('send').disabled = stopped;
    }
  };

  $('download').onclick = () => { if (latest) download(latest); };
  $('saved-download').onclick = () => { if (selected) download(selected); };
  $('close-preview').onclick = closePreview;
  $('preview').oncancel = closePreview;
  $('saved-pin').onclick = () => { if (selected) pin(selected); };
  $('remove').onclick = () => {
    if (selected && confirm('Delete this saved screenshot from this browser?')) {
      edit(selected.id, true).catch(storageError);
    }
  };
  $('filter').onclick = () => {
    pinnedOnly = !pinnedOnly;
    $('filter').setAttribute('aria-pressed', String(pinnedOnly));
    limit = 40;
    render().catch(storageError);
  };
  $('older').onclick = () => { limit += 40; render().catch(storageError); };

  const sweep = setInterval(() => cleanup().catch(storageError), 60000);
  const check = setInterval(poll, 3000);
  function stop() {
    if (stopped) return;
    stopped = true;
    clearInterval(sweep);
    clearInterval(check);
    channel?.close();
    clearList();
    closePreview();
    $('send').disabled = true;
    $('message-text').value = '';
    latest = pending = null;
    $('download').disabled = true;
  }
  window.timeline = {addScreenshot, stop};
  if (channel) channel.onmessage = () => render().catch(storageError);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && !stopped) cleanup().then(poll).catch(storageError);
  });
  cleanup().then(render).then(poll).catch(storageError);
})();
