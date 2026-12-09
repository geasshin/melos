// Formats français et encres des bandes.

export const INKS = ['#ff5b3a', '#ffc83d', '#3e63ff', '#2fd69a', '#ff4dae', '#7fd3ff'];
// Encres sur lesquelles le texte clair est plus lisible que le texte sombre.
const LIGHT_TEXT = new Set(['#3e63ff']);
// Le fond de la jaquette d’un mix, par encre : le texte y est toujours blanc (décision du 9 décembre
// 2026), donc chaque encre fonce juste assez pour que la craie tienne le grand texte (3:1), en gardant sa
// teinte ; le soleil, qui deviendrait ocre, glisse vers l’orange vif. Mesuré dans tests/test_contrast.py.
export const JACKET = { '#ff5b3a': '#fb4721', '#ffc83d': '#dc6900', '#3e63ff': '#3e63ff', '#2fd69a': '#009e62', '#ff4dae': '#f932a5', '#7fd3ff': '#3193bf' };

export function hashString(str) {
  let h = 2166136261;
  const s = String(str || '');
  for (let i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
  return h >>> 0;
}

// Une bande = trois encres. hue (0-359, fourni par le serveur pour les mix) ou une graine texte.
export function bandFor(seed) {
  const n = typeof seed === 'number' ? Math.floor(((seed % 360) + 360) % 360 / 60) : hashString(seed) % INKS.length;
  const lead = INKS[n];
  return { lead, second: INKS[(n + 2) % INKS.length], third: INKS[(n + 4) % INKS.length], light: LIGHT_TEXT.has(lead), jacket: JACKET[lead] || lead };
}

export function fmtTime(sec) {
  if (!Number.isFinite(sec) || sec < 0) sec = 0;
  const s = Math.floor(sec % 60);
  const m = Math.floor(sec / 60) % 60;
  const h = Math.floor(sec / 3600);
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}` : `${m}:${String(s).padStart(2, '0')}`;
}

export function fmtTotal(sec) {
  if (!sec || sec < 60) return sec ? `${Math.round(sec)} s` : '';
  const h = Math.floor(sec / 3600);
  const m = Math.round((sec % 3600) / 60);
  return h ? `${h} h ${String(m).padStart(2, '0')}` : `${m} min`;
}

const nf1 = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 1 });
export function fmtBytes(b) {
  if (!b) return '0 Mo';
  const units = ['o', 'Ko', 'Mo', 'Go', 'To'];
  let i = 0; let v = b;
  while (v >= 1000 && i < units.length - 1) { v /= 1000; i++; }
  return `${nf1.format(v)} ${units[i]}`;
}

export function plural(n, one, many) { return `${new Intl.NumberFormat('fr-FR').format(n)} ${n > 1 ? many : one}`; }

// Pied de tracklist d’un album sur iPhone : « 2023 · 7 titres · 17 min ».
export function albumFacts(year, count, duration) {
  return [year ? String(year) : '', count ? plural(count, 'titre', 'titres') : '', duration ? fmtTotal(duration) : '']
    .filter(Boolean).join(' · ');
}

export function fmtDay(iso) {
  if (!iso) return '';
  const d = new Date(iso.length === 10 ? iso + 'T12:00:00' : iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString('fr-FR', { day: 'numeric', month: 'short', year: 'numeric' });
}

export function relDays(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  const days = Math.round((Date.now() - d.getTime()) / 86400000);
  if (days <= 0) return 'aujourd’hui';
  if (days === 1) return 'hier';
  if (days < 30) return `il y a ${days} jours`;
  return fmtDay(iso);
}

// /Users/nom/Music/Melos → ~/Music/Melos, coupable seulement après une barre oblique.
export function pathParts(p) {
  const short = String(p || '').replace(/^\/Users\/[^/]+/, '~');
  return short.split('/').map((part, i, all) => (i < all.length - 1 ? part + '/' : part));
}

export function absoluteUrl(path) {
  if (!path) return null;
  try { return new URL(path, location.origin).href; } catch { return path; }
}
