'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const day = 24 * 60 * 60 * 1000;
  const modes = {gentle: 'Gentle', important: 'Important', shark: 'Grandpa Shark'};
  const outcomes = {ack: 'Acknowledged', closed: 'Closed without acknowledgment', unknown: 'No confirmation'};
  const channel = typeof BroadcastChannel === 'function' ? new BroadcastChannel('screenadoro') : null;
  let limit = 40, pinnedOnly = false, revision = 0, stopped = false;
  let latest, selected, previewUrl, polling, pending;
  const thumbnails = [];
  const checked = new Map();
  let exporting = false;

  // Keep full-size JPEGs separate so listing events only loads tiny previews.
  const vault = historyVault();
  // Keep existing profiles on their original database so pins and encrypted
  // JPEGs survive the rename without copying or deleting the user's data.
  async function databaseName() {
    if (indexedDB.databases) {
      const names = (await indexedDB.databases()).map(db => db.name);
      if (names.includes('screenpeek') && !names.includes('screenadoro')) return 'screenpeek';
      return 'screenadoro';
    }
    // Older browsers lack database enumeration. Abort creation on a fresh profile.
    return new Promise((resolve, reject) => {
      const probe = indexedDB.open('screenpeek');
      probe.onupgradeneeded = () => {
        probe.transaction.abort();
        resolve('screenadoro');
      };
      probe.onerror = () => reject(probe.error);
      probe.onsuccess = () => {
        probe.result.close();
        resolve('screenpeek');
      };
    });
  }

  const db = databaseName().then(name => new Promise((resolve, reject) => {
    const open = indexedDB.open(name, 2);
    open.onblocked = () => {
      $('storage').hidden = false;
      $('storage').textContent = 'Close older ScreenaDoro tabs to upgrade local history.';
    };
    open.onupgradeneeded = event => {
      if (event.oldVersion === 1) return;
      const events = open.result.createObjectStore('events', {keyPath: 'id', autoIncrement: true});
      events.createIndex('expires', 'expires');
      events.createIndex('pending', 'pending');
      events.createIndex('pins', 'pin');
      open.result.createObjectStore('images');
    };
    open.onerror = () => reject(open.error);
    open.onsuccess = () => {
      open.result.onversionchange = () => open.result.close();
      resolve(open.result);
    };
  }));

  const ready = Promise.all([db, vault.unlock()]).then(() => vault.migrate(rawTransaction));

  async function transaction(mode, work) {
    await ready;
    if (stopped) throw new Error('Session ended');
    return rawTransaction(mode, work);
  }

  async function rawTransaction(mode, work) {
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
    $('storage').textContent = 'Could not open encrypted history. Check browser storage and the laptop’s timeline key.';
  }

  function notifyChange() {
    if (stopped) return;
    channel?.postMessage('changed');
    render().catch(storageError);
  }

  async function save(event, blob) {
    await ready;
    event = {...event, expires:event.at + day};
    if (blob) {
      event.thumb = await vault.seal(event.thumb, 'thumb', event.at);
      blob = await vault.seal(blob, 'image', event.at);
    } else {
      event.text = await vault.seal(event.text, 'text', event.at);
    }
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

  // JPEGs are already compressed. Store them as-is in a standard ZIP, reading
  // one image at a time for its checksum and reusing the Blob for the payload.
  const crcTable = Uint32Array.from({length: 256}, (_, value) => {
    for (let bit = 0; bit < 8; bit++) {
      value = (value >>> 1) ^ ((value & 1) ? 0xedb88320 : 0);
    }
    return value;
  });

  async function makeZip(shots) {
    const files = [], directory = [];
    let offset = 0, directorySize = 0;
    for (const {id, at, blob} of shots) {
      if (stopped) return;
      const name = new TextEncoder().encode(filename(at, '-' + id));
      const date = new Date(at);
      let crc = 0xffffffff;
      for (const byte of new Uint8Array(await blob.arrayBuffer())) {
        crc = (crc >>> 8) ^ crcTable[(crc ^ byte) & 255];
      }

      // The local header and central directory share the same 26-byte fields.
      const header = new DataView(new ArrayBuffer(30));
      header.setUint32(0, 0x04034b50, true);
      header.setUint16(4, 20, true);
      header.setUint16(10, (date.getHours()<<11) | (date.getMinutes()<<5) | (date.getSeconds()>>1), true);
      header.setUint16(12, ((date.getFullYear()-1980)<<9) | ((date.getMonth()+1)<<5) | date.getDate(), true);
      header.setUint32(14, ~crc, true);
      header.setUint32(18, blob.size, true);
      header.setUint32(22, blob.size, true);
      header.setUint16(26, name.length, true);
      files.push(header, name, blob);

      const record = new DataView(new ArrayBuffer(46));
      record.setUint32(0, 0x02014b50, true);
      record.setUint16(4, 20, true);
      new Uint8Array(record.buffer, 6, 26).set(new Uint8Array(header.buffer, 4));
      record.setUint32(42, offset, true);
      directory.push(record, name);
      offset += header.byteLength + name.length + blob.size;
      directorySize += record.byteLength + name.length;
      if (offset + directorySize + 22 >= 2 ** 32 || shots.length >= 65535) {
        throw new Error('Selection too large for a ZIP. Download in smaller groups.');
      }
    }
    const end = new DataView(new ArrayBuffer(22));
    end.setUint32(0, 0x06054b50, true);
    end.setUint16(8, shots.length, true);
    end.setUint16(10, shots.length, true);
    end.setUint32(12, directorySize, true);
    end.setUint32(16, offset, true);
    return new Blob([...files, ...directory, end], {type:'application/zip'});
  }

  function filename(at, suffix = '') {
    return 'screenadoro-' + new Date(at).toISOString().replace(/[:.]/g, '-') + suffix + '.jpg';
  }

  function download({blob, at}, name = filename(at)) {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 30000);
  }

  function updateSelection() {
    $('selection').hidden = checked.size === 0;
    $('download-selected').textContent = checked.size > 1
      ? 'Download ZIP (' + checked.size + ')' : 'Download JPEG';
  }

  async function exportShots(entries) {
    if (exporting || stopped || !entries.length) return;
    exporting = true;
    $('download-selected').disabled = true;
    $('status').textContent = 'Preparing download...';
    try {
      const shots = [];
      await transaction('readonly', (_, images) => {
        for (const [id, at] of entries) {
          const get = images.get(id);
          get.onsuccess = () => { if (get.result) shots.push({id, at, blob:get.result}); };
        }
      });
      if (stopped) return;
      if (shots.length !== entries.length) throw new Error('A screenshot is no longer available.');
      for (const shot of shots) {
        shot.blob = await vault.read(shot.blob, 'image', shot.at);
        if (stopped) return;
      }
      if (shots.length === 1) download(shots[0]);
      else {
        const zip = await makeZip(shots);
        if (stopped) return;
        download({blob:zip}, 'screenadoro-' + Date.now() + '.zip');
      }
      $('status').textContent = 'Download started.';
    } catch (err) {
      if (!stopped) $('status').textContent = err.message || 'Download failed.';
    } finally {
      exporting = false;
      $('download-selected').disabled = false;
    }
  }

  async function preview(entry) {
    let blob;
    await transaction('readonly', (_, images) => {
      const get = images.get(entry.id);
      get.onsuccess = () => { blob = get.result; };
    });
    if (!blob || stopped) return;
    blob = await vault.read(blob, 'image', entry.at);
    if (stopped) return;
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
      const check = element('input', 'pick');
      check.type = 'checkbox';
      check.setAttribute('aria-label', 'Select screenshot ' + date.toLocaleString());
      check.checked = checked.has(entry.id);
      check.onchange = () => {
        if (check.checked) checked.set(entry.id, entry.at);
        else checked.delete(entry.id);
        updateSelection();
      };
      const saveImage = element('button', 'link direct-download', 'Download');
      saveImage.onclick = () => exportShots([[entry.id, entry.at]]);
      const actions = element('div', 'shot-actions');
      actions.append(saveImage, toggle);
      item.append(check, view, actions);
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
    await Promise.all(page.map(async entry => {
      const field = entry.kind === 'image' ? 'thumb' : 'text';
      entry[field] = await vault.read(entry[field], field, entry.at);
    }));
    if (stopped || version !== revision) return;
    const visible = new Set(page.map(entry => entry.id));
    for (const id of checked.keys()) if (!visible.has(id)) checked.delete(id);
    updateSelection();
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
      headers:{'X-ScreenaDoro-Request':'1'}};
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
        const text = typeof event.text === 'string' ? event.text : await vault.read(event.text, 'text', event.at);
        const result = {kind, at, expires: at+day, text:await vault.seal(text, 'text', at), messageId:event.pending};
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

  $('download-selected').onclick = () => exportShots([...checked]);
  $('clear-selection').onclick = () => {
    checked.clear();
    document.querySelectorAll('.pick').forEach(box => { box.checked = false; });
    updateSelection();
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
    vault.lock();
    db.then(database => database.close()).catch(() => {});
    clearInterval(sweep);
    clearInterval(check);
    channel?.close();
    checked.clear();
    updateSelection();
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
