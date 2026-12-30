'use strict';
// Local-only order history: reference + tracking token, nothing else.
// No account, no name/phone/address is ever stored here.
(function (global) {
  const KEY = 'leafreef_my_orders_v1';
  const LIMIT = 10;
  const validRef = value => typeof value === 'string' && /^[A-Za-z0-9_-]{4,40}$/.test(value);
  const validToken = value => typeof value === 'string' && value.length >= 8 && value.length <= 200 && !/\s/.test(value);
  function read(storage) {
    try {
      const raw = JSON.parse((storage || global.localStorage).getItem(KEY) || '[]');
      if (!Array.isArray(raw)) return [];
      const seen = new Set(), out = [];
      for (const item of raw) {
        if (!item || !validRef(item.ref) || !validToken(item.token) || seen.has(item.ref)) continue;
        seen.add(item.ref);
        out.push({ref: item.ref, token: item.token,
                  saved_at: Number.isFinite(item.saved_at) ? item.saved_at : 0});
        if (out.length >= LIMIT) break;
      }
      return out;
    } catch { return []; }
  }
  function write(list, storage) {
    try { (storage || global.localStorage).setItem(KEY, JSON.stringify(list.slice(0, LIMIT))); return true; }
    catch { return false; }
  }
  function remember(ref, token, storage, now) {
    if (!validRef(ref) || !validToken(token)) return false;
    const list = read(storage).filter(item => item.ref !== ref);
    list.unshift({ref, token, saved_at: now || Date.now()});
    return write(list, storage);
  }
  function forget(ref, storage) {
    return write(read(storage).filter(item => item.ref !== ref), storage);
  }
  const api = {KEY, LIMIT, read, remember, forget};
  global.LeafreefOrdersHistory = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof window !== 'undefined' ? window : globalThis);
