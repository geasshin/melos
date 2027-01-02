// Authentification Melos Cloud (Passkey Face ID / Touch ID + mot de passe).
import { html, useState } from './h.js';
import { createStore, toast } from './store.js';
import { Logo, BusyLabel, clearApiCache } from './ui.js';
import { Icon } from './icons.js';
import { setAuthHandler } from './api.js';

const AUTH_KNOWN_KEY = 'melos-auth-known';
const AUTH_CHECK_TIMEOUT = 6000;
const AUTH_RETRY_MS = 3000;

function readKnownAuth() {
  try { return localStorage.getItem(AUTH_KNOWN_KEY) === '1'; } catch { return false; }
}

function writeKnownAuth(value) {
  try {
    if (value) localStorage.setItem(AUTH_KNOWN_KEY, '1');
    else localStorage.removeItem(AUTH_KNOWN_KEY);
  } catch { /* stockage indisponible */ }
}

export const authStore = createStore({
  checked: false,
  mode: 'cloud',
  authenticated: false,
  hasPasskeys: false,
  passkeysCount: 0,
  offline: false,
});

let retryTimer = null;
let checking = null;

function clearAuthRetry() {
  clearTimeout(retryTimer);
  retryTimer = null;
}

function scheduleAuthRetry() {
  clearAuthRetry();
  retryTimer = setTimeout(() => {
    retryTimer = null;
    if (authStore.get().offline) checkAuth();
  }, AUTH_RETRY_MS);
}

if (typeof window !== 'undefined') {
  window.addEventListener('online', () => {
    if (authStore.get().offline) checkAuth();
  });
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible' && authStore.get().offline) checkAuth();
  });
  window.addEventListener('melos:session-refreshed', () => {
    if (!authStore.get().authenticated || authStore.get().offline) checkAuth();
  });
}

function b64uToBytes(str) {
  const padded = String(str).replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((String(str).length + 3) % 4);
  const bin = atob(padded);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function bytesToB64u(buf) {
  const bytes = buf instanceof Uint8Array ? buf : new Uint8Array(buf);
  let bin = '';
  for (let i = 0; i < bytes.length; i++) bin += String.fromCharCode(bytes[i]);
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

export function passkeySupported() {
  return typeof window !== 'undefined' && typeof window.PublicKeyCredential !== 'undefined' && !!navigator.credentials;
}

export async function checkAuth() {
  if (checking) return checking;
  checking = (async () => {
    const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const timer = ctrl ? setTimeout(() => ctrl.abort(), AUTH_CHECK_TIMEOUT) : null;
    try {
      const res = await fetch('/api/auth/status', {
        cache: 'no-store',
        signal: ctrl ? ctrl.signal : undefined,
      });
      if (!res.ok) {
        // Hors ligne ou erreur transitoire au démarrage : ne pas déconnecter une session connue
        const keep = authStore.get().authenticated || readKnownAuth();
        authStore.set({ checked: true, authenticated: keep, offline: true });
        scheduleAuthRetry();
        return authStore.get();
      }
      const data = await res.json();
      const authenticated = Boolean(data && data.authenticated);
      writeKnownAuth(authenticated);
      clearAuthRetry();
      const next = {
        checked: true,
        mode: 'cloud',
        authenticated,
        hasPasskeys: Boolean(data && data.has_passkeys),
        passkeysCount: Number((data && data.passkeys_count) || 0),
        offline: false,
      };
      authStore.set(next);
      return next;
    } catch {
      // Réseau indisponible (ex. réveil/redémarrage du Mac avant reconnexion Wi-Fi) :
      // on conserve la session locale et on revérifie automatiquement dès le retour du réseau.
      const keep = authStore.get().authenticated || readKnownAuth();
      authStore.set({ checked: true, authenticated: keep, offline: true });
      scheduleAuthRetry();
      return authStore.get();
    } finally {
      if (timer) clearTimeout(timer);
      checking = null;
    }
  })();
  return checking;
}

setAuthHandler(() => {
  clearAuthRetry();
  writeKnownAuth(false);
  authStore.set({ authenticated: false, offline: false });
});

async function authFetch(path, method = 'GET', body = undefined) {
  const init = { method, headers: {}, cache: 'no-store' };
  if (body !== undefined) {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(body);
  }
  const res = await fetch(path, init);
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const msg = (data && data.error && data.error.message) || `Erreur ${res.status}.`;
    const err = new Error(msg);
    err.status = res.status;
    throw err;
  }
  return data;
}

export async function loginWithPassword(password) {
  const data = await authFetch('/api/auth/login', 'POST', { password });
  clearAuthRetry();
  writeKnownAuth(true);
  authStore.set({
    checked: true,
    mode: 'cloud',
    authenticated: true,
    hasPasskeys: Boolean(data && data.has_passkeys),
    passkeysCount: Number((data && data.passkeys_count) || 0),
    offline: false,
  });
  return data;
}

export async function loginWithPasskey() {
  if (!passkeySupported()) {
    throw new Error('Face ID / Touch ID n’est pas disponible sur cet appareil.');
  }
  const opts = await authFetch('/api/auth/passkey/login/options', 'POST', {});
  const publicKey = {
    ...opts,
    challenge: b64uToBytes(opts.challenge),
    allowCredentials: (opts.allowCredentials || []).map((c) => ({
      ...c,
      id: b64uToBytes(c.id),
    })),
  };
  const cred = await navigator.credentials.get({ publicKey });
  if (!cred) throw new Error('Connexion annulée.');
  const response = {
    id: cred.id,
    rawId: bytesToB64u(cred.rawId),
    type: cred.type,
    response: {
      authenticatorData: bytesToB64u(cred.response.authenticatorData),
      clientDataJSON: bytesToB64u(cred.response.clientDataJSON),
      signature: bytesToB64u(cred.response.signature),
      userHandle: cred.response.userHandle ? bytesToB64u(cred.response.userHandle) : null,
    },
    clientExtensionResults: cred.getClientExtensionResults ? cred.getClientExtensionResults() : {},
  };
  const data = await authFetch('/api/auth/passkey/login/verify', 'POST', { response });
  clearAuthRetry();
  writeKnownAuth(true);
  authStore.set({
    checked: true,
    mode: 'cloud',
    authenticated: true,
    hasPasskeys: Boolean(data && data.has_passkeys),
    passkeysCount: Number((data && data.passkeys_count) || 0),
    offline: false,
  });
  return data;
}

export async function registerPasskey(deviceName) {
  if (!passkeySupported()) {
    throw new Error('Face ID / Touch ID n’est pas disponible sur cet appareil.');
  }
  const opts = await authFetch('/api/auth/passkey/register/options', 'POST', {});
  const publicKey = {
    ...opts,
    challenge: b64uToBytes(opts.challenge),
    user: {
      ...opts.user,
      id: b64uToBytes(opts.user.id),
    },
    excludeCredentials: (opts.excludeCredentials || []).map((c) => ({
      ...c,
      id: b64uToBytes(c.id),
    })),
  };
  const cred = await navigator.credentials.create({ publicKey });
  if (!cred) throw new Error('Enregistrement annulé.');
  const transports = cred.response.getTransports ? cred.response.getTransports() : undefined;
  const response = {
    id: cred.id,
    rawId: bytesToB64u(cred.rawId),
    type: cred.type,
    response: {
      attestationObject: bytesToB64u(cred.response.attestationObject),
      clientDataJSON: bytesToB64u(cred.response.clientDataJSON),
      transports,
    },
    clientExtensionResults: cred.getClientExtensionResults ? cred.getClientExtensionResults() : {},
  };
  const data = await authFetch('/api/auth/passkey/register/verify', 'POST', {
    response,
    device_name: deviceName,
  });
  authStore.set((s) => ({ hasPasskeys: true, passkeysCount: s.passkeysCount + 1 }));
  return data.passkey;
}

export async function listPasskeys() {
  const data = await authFetch('/api/auth/passkeys', 'GET');
  return data.items || [];
}

export async function deletePasskey(id) {
  await authFetch('/api/auth/passkeys/' + encodeURIComponent(id), 'DELETE');
  authStore.set((s) => {
    const count = Math.max(0, s.passkeysCount - 1);
    return { passkeysCount: count, hasPasskeys: count > 0 };
  });
}

export async function logout() {
  await authFetch('/api/auth/logout', 'POST', {}).catch(() => {});
  clearAuthRetry();
  writeKnownAuth(false);
  clearApiCache();
  authStore.set({ authenticated: false, offline: false });
  toast('Déconnecté');
}

export function LoginScreen({ hasPasskeys, onAuthenticated }) {
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [pkBusy, setPkBusy] = useState(false);
  const [error, setError] = useState('');

  const submit = async (e) => {
    e.preventDefault();
    if (!password) return;
    setBusy(true);
    setError('');
    try {
      await loginWithPassword(password);
      setPassword('');
      onAuthenticated && onAuthenticated();
    } catch (err) {
      setError((err && err.message) || 'Connexion impossible.');
    } finally {
      setBusy(false);
    }
  };

  const tryPasskey = async () => {
    setPkBusy(true);
    setError('');
    try {
      await loginWithPasskey();
      onAuthenticated && onAuthenticated();
    } catch (err) {
      setError((err && err.message) || 'Connexion annulée.');
    } finally {
      setPkBusy(false);
    }
  };

  return html`<div class="auth-gate">
    <div class="auth-card">
      <div class="auth-brand"><${Logo} /><span>Melos</span></div>
      <h1 class="auth-title">Connexion</h1>
      ${hasPasskeys && passkeySupported() && html`<button type="button" class="btn btn-primary auth-pk" disabled=${pkBusy || busy} onClick=${tryPasskey}>
        <${Icon} name="lock" />
        <${BusyLabel} busy=${pkBusy} idle="Face ID / Touch ID" active="Vérification…" />
      </button>`}
      <form class="auth-form" onSubmit=${submit}>
        <input class="input" type="password" value=${password} onInput=${(e) => setPassword(e.target.value)}
          placeholder="Saisis ton code d’accès" aria-label="Code d’accès" autocomplete="current-password" required />
        <button type="submit" class=${'btn auth-submit ' + (hasPasskeys && passkeySupported() ? 'btn-secondary' : 'btn-primary')} disabled=${busy || pkBusy || !password}>
          <${BusyLabel} busy=${busy} idle="Se connecter" active="Connexion…" />
        </button>
      </form>
      ${error && html`<div class="set-err auth-err" role="alert">${error}</div>`}
    </div>
  </div>`;
}
