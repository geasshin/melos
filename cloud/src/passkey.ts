import {
  generateAuthenticationOptions,
  generateRegistrationOptions,
  verifyAuthenticationResponse,
  verifyRegistrationResponse,
} from '@simplewebauthn/server';
import type {
  AuthenticationResponseJSON,
  AuthenticatorTransportFuture,
  RegistrationResponseJSON,
} from '@simplewebauthn/server';
import { HttpError } from './env';
import { base64UrlDecode, base64UrlEncode, nowIso } from './util';

const CHALLENGE_TTL_SECONDS = 300; // 5 min
const OWNER_USER_ID = new TextEncoder().encode('melos-owner') as Uint8Array<ArrayBuffer>;
const OWNER_USER_NAME = 'owner';

interface PasskeyRow {
  id: string;
  public_key: string;
  counter: number;
  transports: string | null;
  device_name: string;
  created_at: string;
  last_used_at: string | null;
}

function parseTransports(raw: string | null): AuthenticatorTransportFuture[] | undefined {
  if (!raw) return undefined;
  try {
    const arr = JSON.parse(raw);
    return Array.isArray(arr) ? arr : undefined;
  } catch {
    return undefined;
  }
}

async function storeChallenge(db: D1Database, challenge: string, kind: 'login' | 'register'): Promise<void> {
  const now = Math.floor(Date.now() / 1000);
  await db.prepare('DELETE FROM auth_challenges WHERE expires_at < ?').bind(now).run();
  await db
    .prepare('INSERT INTO auth_challenges (challenge, kind, expires_at) VALUES (?, ?, ?)')
    .bind(challenge, kind, now + CHALLENGE_TTL_SECONDS)
    .run();
}

async function consumeChallenge(db: D1Database, challenge: string, kind: 'login' | 'register'): Promise<boolean> {
  const now = Math.floor(Date.now() / 1000);
  const row = await db
    .prepare('SELECT challenge FROM auth_challenges WHERE challenge = ? AND kind = ? AND expires_at >= ?')
    .bind(challenge, kind, now)
    .first<{ challenge: string }>();
  if (!row) return false;
  await db.prepare('DELETE FROM auth_challenges WHERE challenge = ?').bind(challenge).run();
  return true;
}

function extractChallenge(clientDataJSON: string): string | null {
  try {
    const decoded = JSON.parse(new TextDecoder().decode(base64UrlDecode(clientDataJSON)));
    return typeof decoded.challenge === 'string' ? decoded.challenge : null;
  } catch {
    return null;
  }
}

export async function listPasskeys(db: D1Database) {
  const { results } = await db
    .prepare(
      'SELECT id, device_name, created_at, last_used_at FROM auth_passkeys ORDER BY created_at DESC'
    )
    .all<Omit<PasskeyRow, 'public_key' | 'counter' | 'transports'>>();
  return results ?? [];
}

export async function deletePasskey(db: D1Database, id: string): Promise<boolean> {
  const res = await db.prepare('DELETE FROM auth_passkeys WHERE id = ?').bind(id).run();
  return (res.meta?.changes ?? 0) > 0;
}

export async function beginPasskeyRegistration(db: D1Database, url: URL, rpName = 'Melos') {
  const { results } = await db
    .prepare('SELECT id, transports FROM auth_passkeys')
    .all<{ id: string; transports: string | null }>();
  const excludeCredentials = (results ?? []).map((row) => ({
    id: row.id,
    transports: parseTransports(row.transports),
  }));
  const options = await generateRegistrationOptions({
    rpName,
    rpID: url.hostname,
    userID: OWNER_USER_ID,
    userName: OWNER_USER_NAME,
    userDisplayName: 'Melos',
    attestationType: 'none',
    excludeCredentials,
    authenticatorSelection: {
      residentKey: 'preferred',
      userVerification: 'required',
    },
  });
  await storeChallenge(db, options.challenge, 'register');
  return options;
}

export async function finishPasskeyRegistration(
  db: D1Database,
  url: URL,
  response: RegistrationResponseJSON,
  deviceName?: string
) {
  if (!response || !response.response?.clientDataJSON) {
    throw new HttpError(422, 'Réponse de clé d’accès invalide.', 'passkey_invalid');
  }
  const challenge = extractChallenge(response.response.clientDataJSON);
  if (!challenge || !(await consumeChallenge(db, challenge, 'register'))) {
    throw new HttpError(400, 'Défi expiré ou invalide. Réessaie.', 'challenge_invalid');
  }
  const verification = await verifyRegistrationResponse({
    response,
    expectedChallenge: challenge,
    expectedOrigin: url.origin,
    expectedRPID: url.hostname,
    requireUserVerification: true,
  });
  if (!verification.verified || !verification.registrationInfo) {
    throw new HttpError(400, 'La vérification de la clé d’accès a échoué.', 'passkey_failed');
  }
  const { credential } = verification.registrationInfo;
  const label = (deviceName || 'Appareil').trim().slice(0, 80) || 'Appareil';
  const ts = nowIso();
  const transports = response.response.transports ? JSON.stringify(response.response.transports) : null;
  await db
    .prepare(
      'INSERT INTO auth_passkeys (id, public_key, counter, transports, device_name, created_at) VALUES (?, ?, ?, ?, ?, ?)'
    )
    .bind(
      credential.id,
      base64UrlEncode(credential.publicKey),
      credential.counter,
      transports,
      label,
      ts
    )
    .run();
  return { id: credential.id, device_name: label, created_at: ts, last_used_at: null };
}

export async function beginPasskeyLogin(db: D1Database, url: URL) {
  const { results } = await db
    .prepare('SELECT id, transports FROM auth_passkeys')
    .all<{ id: string; transports: string | null }>();
  if (!results || results.length === 0) {
    throw new HttpError(404, 'Aucune clé Face ID / Touch ID enregistrée.', 'no_passkeys');
  }
  const options = await generateAuthenticationOptions({
    rpID: url.hostname,
    allowCredentials: results.map((row) => ({
      id: row.id,
      transports: parseTransports(row.transports),
    })),
    userVerification: 'required',
  });
  await storeChallenge(db, options.challenge, 'login');
  return options;
}

export async function finishPasskeyLogin(
  db: D1Database,
  url: URL,
  response: AuthenticationResponseJSON
): Promise<string> {
  if (!response || !response.id || !response.response?.clientDataJSON) {
    throw new HttpError(422, 'Réponse de clé d’accès invalide.', 'passkey_invalid');
  }
  const challenge = extractChallenge(response.response.clientDataJSON);
  if (!challenge || !(await consumeChallenge(db, challenge, 'login'))) {
    throw new HttpError(400, 'Défi expiré ou invalide. Réessaie.', 'challenge_invalid');
  }
  const row = await db
    .prepare('SELECT * FROM auth_passkeys WHERE id = ?')
    .bind(response.id)
    .first<PasskeyRow>();
  if (!row) {
    throw new HttpError(401, 'Clé d’accès inconnue.', 'passkey_unknown');
  }
  const verification = await verifyAuthenticationResponse({
    response,
    expectedChallenge: challenge,
    expectedOrigin: url.origin,
    expectedRPID: url.hostname,
    credential: {
      id: row.id,
      publicKey: base64UrlDecode(row.public_key) as Uint8Array<ArrayBuffer>,
      counter: row.counter,
      transports: parseTransports(row.transports),
    },
    requireUserVerification: true,
  });
  if (!verification.verified) {
    throw new HttpError(401, 'La vérification Face ID / Touch ID a échoué.', 'passkey_failed');
  }
  const newCounter = verification.authenticationInfo.newCounter;
  await db
    .prepare('UPDATE auth_passkeys SET counter = ?, last_used_at = ? WHERE id = ?')
    .bind(newCounter, nowIso(), row.id)
    .run();
  return row.id;
}
