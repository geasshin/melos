// Client HTTP : tout passe par le Mac, en JSON. Les erreurs gardent le message français du serveur.

export class ApiError extends Error {
  constructor(status, code, message, extra = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.extra = extra;
  }
}

const OFFLINE = 'Le Mac ne répond pas. Vérifie qu’il est allumé et sur le même réseau.';

async function request(method, path, body, opts = {}) {
  const init = { method, headers: {}, signal: opts.signal };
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
  let res;
  try {
    res = await fetch(path, init);
  } catch (err) {
    if (err && err.name === 'AbortError') throw err;
    throw new ApiError(0, 'offline', OFFLINE);
  }
  if (res.status === 204) return null;
  let data = null;
  try { data = await res.json(); } catch { data = null; }
  if (!res.ok) {
    const e = (data && data.error) || {};
    throw new ApiError(res.status, e.code || `http_${res.status}`, e.message || `Erreur ${res.status}.`, e);
  }
  return data;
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
