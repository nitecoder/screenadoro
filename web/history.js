'use strict';

// Keep only searchable metadata in the clear. Never store the key in IndexedDB.
function historyVault() {
  let key;
  const encoder = new TextEncoder();

  async function unlock() {
    const response = await fetch('/v1/history-key', {
      method: 'POST',
      headers,
      cache: 'no-store',
      redirect: 'error',
    });
    if (response.status === 401) signedOut();
    if (!response.ok) throw new Error('History unavailable');
    const raw = new Uint8Array(await response.arrayBuffer());
    try {
      const imported = await crypto.subtle.importKey('raw', raw, 'AES-GCM', false, [
        'encrypt',
        'decrypt',
      ]);
      if (!ended) key = imported;
    } finally {
      raw.fill(0);
    }
  }

  function params(iv, field, at) {
    return { name: 'AES-GCM', iv, additionalData: encoder.encode(field + ':' + at) };
  }

  async function seal(value, field, at) {
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const bytes = field === 'text' ? encoder.encode(value) : await value.arrayBuffer();
    const ciphertext = await crypto.subtle.encrypt(params(iv, field, at), key, bytes);
    return { iv, ciphertext };
  }

  async function read(value, field, at) {
    const bytes = await crypto.subtle.decrypt(params(value.iv, field, at), key, value.ciphertext);
    return field === 'text'
      ? new TextDecoder().decode(bytes)
      : new Blob([bytes], { type: 'image/jpeg' });
  }

  // Convert one legacy item at a time. Web Crypto awaits must run outside
  // IndexedDB transactions. Commit the thumbnail and full JPEG together.
  async function migrate(transaction) {
    const ids = [];
    await transaction('readonly', (events) => {
      const list = events.openCursor();
      list.onsuccess = () => {
        const cursor = list.result;
        if (!cursor) return;
        const entry = cursor.value;
        if (entry.thumb instanceof Blob || typeof entry.text === 'string') ids.push(entry.id);
        cursor.continue();
      };
    });
    for (const id of ids) {
      if (!key) return;
      let entry, image;
      await transaction('readonly', (events, images) => {
        const get = events.get(id);
        get.onsuccess = () => {
          entry = get.result;
          if (entry?.thumb instanceof Blob) {
            const full = images.get(id);
            full.onsuccess = () => {
              image = full.result;
            };
          }
        };
      });
      if (!entry) continue;
      const field = entry.kind === 'image' ? 'thumb' : 'text';
      if (entry[field]?.ciphertext) continue;
      const encrypted = await seal(entry[field], field, entry.at);
      const full = image && (await seal(image, 'image', entry.at));
      await transaction('readwrite', (events, images) => {
        const get = events.get(id);
        get.onsuccess = () => {
          const current = get.result;
          if (!current || current[field]?.ciphertext) return;
          current[field] = encrypted;
          events.put(current);
          if (full) images.put(full, id);
        };
      });
    }
  }

  return {
    unlock,
    seal,
    read,
    migrate,
    lock() {
      key = null;
    },
  };
}
