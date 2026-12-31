// Client HTTP : tout passe par le Mac, en JSON. Les erreurs gardent le message français du serveur.
// Le lien avec le Mac se suit ici, au même endroit que les appels : une requête qui échoue le dit
// muet, une sonde légère le rétablit. La coque (app.js) n’a qu’à suivre `connection`.

export class ApiError extends Error {
  constructor(status, code, message, extra = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.extra = extra;
  }
}

// Une seule phrase, pour le bandeau comme pour les vues : ce qui se passe, et quoi faire.
export const OFFLINE_MESSAGE = 'Le Mac ne répond pas. Vérifie qu’il est allumé et sur le même réseau.';
// Une écriture qui n’est pas partie ne s’annonce jamais réussie : elle le dit.
const LOST_MESSAGE = 'Le Mac ne répond pas : rien n’a été enregistré.';
// Ni réussie ni perdue : la demande est partie, la réponse n’est pas venue.
const UNCONFIRMED_MESSAGE = 'Le Mac n’a pas répondu à temps : ton changement n’est pas confirmé.';

// Le Mac répond : on s’assure de loin en loin qu’il est encore là. Il se tait : on réessaie toutes
// les 5 s, c’est ce qui fait revenir le bandeau et la lecture sans rien toucher.
const PING_WHEN_UP = 10000;
const PING_WHEN_DOWN = 5000;
const PING_TIMEOUT = 6000;
const REQUEST_TIMEOUT = 15000;
// Recherche du catalogue, sauvegarde, mise à jour : là, le Mac travaille, la réponse peut être longue.
const SLOW_REQUEST_TIMEOUT = 60000;
const SLOW_PATHS = /^\/api\/(search|backup|update|spotify)/;

const listeners = new Set();
let reachable = true;
let downSince = 0;
let pingTimer = null;
let probing = false;
let lastPing = 0;
let serverMode = 'local'; // 'local' | 'cloud'
let authHandler = null;

export function setServerMode(mode) {
  serverMode = mode === 'cloud' ? 'cloud' : 'local';
  if (serverMode === 'cloud' && pingTimer) {
    clearTimeout(pingTimer);
    pingTimer = null;
  }
}
export function getServerMode() { return serverMode; }
export function setAuthHandler(fn) { authHandler = fn; }

const snapshot = () => ({ reachable, downFor: reachable ? 0 : Date.now() - downSince });

function notify() {
  const state = snapshot();
  for (const fn of [...listeners]) {
    try { fn(state); } catch { /* un abonné fautif ne bloque pas les autres */ }
  }
}

function schedulePing(ms) {
  clearTimeout(pingTimer);
  // En mode cloud, pas de ping périodique toutes les 10 s (économie de quota Workers).
  if (serverMode === 'cloud' && reachable) { pingTimer = null; return; }
  pingTimer = setTimeout(ping, ms);
}

function markUp() {
  if (!reachable) { reachable = true; downSince = 0; notify(); }
  schedulePing(PING_WHEN_UP);
}

function markDown() {
  if (reachable) { reachable = false; downSince = Date.now(); notify(); }
  schedulePing(PING_WHEN_DOWN);
}

// La sonde ne lit qu’un état : rien à télécharger, rien à afficher.
async function ping() {
  clearTimeout(pingTimer);
  pingTimer = null;
  if (probing) return;
  if (Date.now() - lastPing < 1500) { schedulePing(reachable ? PING_WHEN_UP : PING_WHEN_DOWN); return; }
  probing = true;
  lastPing = Date.now();
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), PING_TIMEOUT);
  try {
    // Un refus (403 d’une autre adresse, par exemple) prouve que le Mac répond : on reste joignable.
    await fetch('/api/health', { cache: 'no-store', signal: ctrl.signal });
    markUp();
  } catch {
    markDown();
  } finally {
    clearTimeout(timer);
    probing = false;
  }
}

export const connection = {
  get reachable() { return reachable; },
  get downFor() { return reachable ? 0 : Date.now() - downSince; },
  subscribe(fn) { listeners.add(fn); fn(snapshot()); return () => listeners.delete(fn); },
  // Vérifie tout de suite, sans attendre la prochaine échéance (un flux qui cale, par exemple).
  check() { if (!probing) ping(); },
};

if (typeof window !== 'undefined') {
  // Le système sait que le réseau est tombé avant nous : autant le croire tout de suite.
  window.addEventListener('online', () => connection.check());
  window.addEventListener('offline', () => markDown());
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') connection.check();
  });
  schedulePing(PING_WHEN_UP);
}

async function request(method, path, body, opts = {}) {
  const write = method !== 'GET';
  // Le Mac est muet : une écriture ne part pas dans le vide. L’écran dit qu’elle n’a pas eu lieu,
  // et rien ne sera annoncé réussi qui ne le soit pas.
  if (write && !reachable) {
    connection.check();
    throw new ApiError(0, 'offline', LOST_MESSAGE);
  }
  const init = { method, headers: {} };
  if (body !== undefined && body !== null) {
    if (typeof Blob !== 'undefined' && body instanceof Blob) {
      // Un fichier choisi part tel quel (une image, par exemple), avec son propre type.
      init.headers['Content-Type'] = body.type || 'application/octet-stream';
      init.body = body;
    } else if (typeof body === 'string') {
      init.headers['Content-Type'] = opts.contentType || 'text/plain; charset=utf-8';
      init.body = body;
    } else {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(body);
    }
  }
  const ctrl = new AbortController();
  const cancel = () => ctrl.abort();
  let timedOut = false;
  if (opts.signal) {
    if (opts.signal.aborted) ctrl.abort();
    else opts.signal.addEventListener('abort', cancel, { once: true });
  }
  const timer = setTimeout(() => { timedOut = true; ctrl.abort(); },
    opts.timeout || (SLOW_PATHS.test(path) ? SLOW_REQUEST_TIMEOUT : REQUEST_TIMEOUT));
  init.signal = ctrl.signal;
  try {
    let res;
    try {
      res = await fetch(path, init);
    } catch (err) {
      if (err && err.name === 'AbortError') {
        // L’appelant a annulé (changement de page) : ce n’est pas une panne.
        if (!timedOut) throw err;
        // Pas de réponse à temps : le Mac est peut-être seulement lent, on lui redemande avant de le dire muet.
        connection.check();
        throw new ApiError(0, 'offline', write ? UNCONFIRMED_MESSAGE : OFFLINE_MESSAGE);
      }
      markDown();
      throw new ApiError(0, 'offline', write ? LOST_MESSAGE : OFFLINE_MESSAGE);
    }
    markUp();
    if (res.status === 204) return null;
    let data = null;
    try { data = await res.json(); } catch { data = null; }
    if (!res.ok) {
      const e = (data && data.error) || {};
      if (res.status === 401 && e.code === 'auth_required' && authHandler) {
        authHandler();
      }
      throw new ApiError(res.status, e.code || `http_${res.status}`, e.message || `Erreur ${res.status}.`, e);
    }
    return data;
  } finally {
    clearTimeout(timer);
    if (opts.signal) opts.signal.removeEventListener('abort', cancel);
  }
}

export const api = {
  get: (path, opts) => request('GET', path, null, opts),
  post: (path, body = {}, opts) => request('POST', path, body, opts),
  put: (path, body = {}, opts) => request('PUT', path, body, opts),
  patch: (path, body = {}, opts) => request('PATCH', path, body, opts),
  del: (path, opts) => request('DELETE', path, null, opts),
  upload: (path, file, opts) => request('POST', path, file, opts),
};

export function qs(params) {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== '') p.set(k, v);
  const s = p.toString();
  return s ? `?${s}` : '';
}
