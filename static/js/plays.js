// Les écoutes. Chacune part au Mac avec l’heure où elle a été comptée et un identifiant posé ici ;
// celles qu’il n’a pas confirmées restent sur l’appareil et repartent quand il revient, même après un
// relancement de l’app. Le Mac ne compte jamais deux fois le même identifiant : renvoyer est sans
// danger, y compris quand la requête d’avant la coupure lui arrive à son réveil (lot A4).
import { api, connection } from './api.js';

const KEY = 'melos-plays';
const MAX = 500;                              // une file d’appareil reste petite
const MAX_AGE = 30 * 24 * 3600 * 1000;        // au-delà, le Mac la refuse (melos/routes/player.py)

function read() {
  try {
    const list = JSON.parse(localStorage.getItem(KEY) || '[]');
    return Array.isArray(list) ? list : [];
  } catch { return []; }
}
function write(list) {
  try { localStorage.setItem(KEY, JSON.stringify(list)); } catch { /* navigation privée : la mémoire seule */ }
}

// crypto.randomUUID n’existe qu’en contexte sécurisé ; l’iPhone sur le Wi-Fi en HTTP n’en a pas.
function newId() {
  const b = new Uint8Array(12);
  crypto.getRandomValues(b);
  return [...b].map((x) => x.toString(16).padStart(2, '0')).join('');
}

export function pendingPlays() { return read(); }

// `context` : l’album, la playlist ou le mix personnel dans lequel on écoutait ({type, id}), ou rien.
export function recordPlay({ track_id, seconds, completed, context = null }) {
  const play = { play_id: newId(), track_id, seconds: Math.round((seconds || 0) * 10) / 10, completed: !!completed,
    played_at: new Date().toISOString() };
  if (context) play.context = context;
  const list = read();
  list.push(play);
  write(list.slice(-MAX));
  flushPlays();
}

let flushing = null;
let again = false;
export function flushPlays() {
  if (flushing) { again = true; return flushing; }
  flushing = (async () => {
    do {
      again = false;
      const cutoff = Date.now() - MAX_AGE;
      for (const play of read()) {
        if (!connection.reachable) return;
        let keep = false;
        if (Date.parse(play.played_at) >= cutoff) {
          try {
            await api.post('/api/plays', play);
          } catch (err) {
            // Le Mac se tait, ou il n’a pas confirmé : l’écoute reste, elle repartira. Un refus du
            // Mac (titre supprimé depuis, heure hors fenêtre) est définitif : elle part.
            keep = !err || !err.status || err.status >= 500;
          }
        }
        if (keep) return;
        write(read().filter((p) => p.play_id !== play.play_id));
      }
    } while (again);
  })().finally(() => { flushing = null; });
  return flushing;
}

if (typeof window !== 'undefined') {
  connection.subscribe(({ reachable }) => { if (reachable) flushPlays(); });
}
