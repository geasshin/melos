// Authentification cloud (Passkey Face ID / Touch ID + mot de passe).
// Sur le serveur Python local, /api/auth/status renvoie 404 : on passe alors en mode « local »
// sans aucun écran de connexion et sans rien casser de l’existant.
import { html, useState } from './h.js';
import { createStore, toast } from './store.js';
import { Logo, BusyLabel, clearApiCache } from './ui.js';
import { Icon } from './icons.js';
import { setServerMode, setAuthHandler } from './api.js';

export const authStore = createStore({
  checked: false,
  mode: 'local',          // 'local' | 'cloud'
  authenticated: true,
  hasPasskeys: false,
  passkeysCount: 0,
});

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
  try {
    const res = await fetch('/api/auth/status', { cache: 'no-store' });
    if (res.status === 404) {
      setServerMode('local');
      authStore.set({ checked: true, mode: 'local', authenticated: true, hasPasskeys: false, passkeysCount: 0 });
      return authStore.get();
    }
    if (!res.ok) {
      // Hors ligne au démarrage : on laisse la coque ouvrir le hors-ligne si dispo
      authStore.set({ checked: true });
      return authStore.get();
    }
    const data = await res.json();
    const mode = data && data.mode === 'cloud' ? 'cloud' : 'local';
    setServerMode(mode);
    const next = {
      checked: true,
      mode,
      authenticated: Boolean(data && data.authenticated),
      hasPasskeys: Boolean(data && data.has_passkeys),
      passkeysCount: Number((data && data.passkeys_count) || 0),
    };
    authStore.set(next);
    return next;
  } catch {
    authStore.set({ checked: true });
    return authStore.get();
  }
}

setAuthHandler(() => {
  if (authStore.get().mode === 'cloud') {
    authStore.set({ authenticated: false });
  }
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
  authStore.set({
    checked: true,
    mode: 'cloud',
    authenticated: true,
    hasPasskeys: Boolean(data && data.has_passkeys),
    passkeysCount: Number((data && data.passkeys_count) || 0),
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
  authStore.set({
    checked: true,
    mode: 'cloud',
    authenticated: true,
    hasPasskeys: Boolean(data && data.has_passkeys),
    passkeysCount: Number((data && data.passkeys_count) || 0),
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
  clearApiCache();
  authStore.set({ authenticated: false });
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
