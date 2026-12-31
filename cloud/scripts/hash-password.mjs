#!/usr/bin/env node
// Génère AUTH_PASSWORD_HASH (PBKDF2-SHA256, 100 000 itérations) + SESSION_SECRET + SYNC_TOKEN.
// Usage : node scripts/hash-password.mjs "mon-mot-de-passe"
import { randomBytes, webcrypto } from 'node:crypto';

const password = process.argv[2];
if (!password || password.length < 8) {
  console.error('Usage : node scripts/hash-password.mjs "<mot-de-passe-au-moins-8-caracteres>"');
  process.exit(1);
}

const iterations = 100000;
const salt = randomBytes(16);
const key = await webcrypto.subtle.importKey(
  'raw',
  new TextEncoder().encode(password),
  'PBKDF2',
  false,
  ['deriveBits']
);
const bits = await webcrypto.subtle.deriveBits(
  { name: 'PBKDF2', salt, iterations, hash: 'SHA-256' },
  key,
  256
);
const hashB64 = Buffer.from(bits).toString('base64');
const saltB64 = salt.toString('base64');
const sessionSecret = randomBytes(32).toString('hex');
const syncToken = randomBytes(32).toString('hex');

console.log(`AUTH_PASSWORD_HASH=pbkdf2_sha256$${iterations}$${saltB64}$${hashB64}`);
console.log(`SESSION_SECRET=${sessionSecret}`);
console.log(`SYNC_TOKEN=${syncToken}`);
