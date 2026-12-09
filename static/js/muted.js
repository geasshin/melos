// Un titre masqué (décision du 9 décembre 2026) ne part que s’il a été choisi lui-même : un clic sur
// sa ligne le joue, « Lire ensuite » sur ce titre seul le met en file, mais « Lire », « Aléatoire »,
// « Tout lire », « Lire ensuite » d’une collection et le passage au titre suivant le sautent.
// Module pur, sans DOM, chargé par tests/test_muted_queue.py.

// Un titre masqué choisi garde la marque `picked` dans la file : le passage automatique ne le
// sautera pas quand son tour viendra.
const pick = (t) => (t.muted ? { ...t, picked: true } : t);

// La file à jouer et l’index de départ. `chosen` : l’appelant a cliqué la ligne `start`.
// Une collection entièrement masquée se joue telle quelle : on a appuyé sur « Lire », rien de mieux.
export function pickQueue(tracks, start = 0, chosen = false) {
  const list = (tracks || []).filter(Boolean);
  if (!list.length) return { tracks: [], start: 0 };
  start = Math.max(0, Math.min(start, list.length - 1));
  const target = chosen ? list[start] : (list.slice(start).find((t) => !t.muted) || list.find((t) => !t.muted));
  if (!target) return { tracks: list, start };
  const kept = list.filter((t) => !t.muted || t === target);
  const at = kept.indexOf(target);
  kept[at] = pick(target);
  return { tracks: kept, start: at };
}

// Plusieurs titres ajoutés d’un geste (un album, une playlist) perdent leurs masqués ; un titre seul
// ajouté depuis son menu est un choix, il reste et garde sa marque.
export function withoutMuted(tracks) {
  const list = (tracks || []).filter(Boolean);
  if (list.length === 1) return [pick(list[0])];
  const kept = list.filter((t) => !t.muted);
  return kept.length ? kept : list;
}

// Le titre suivant peut-il être joué en passant ? Le titre en cours et un titre choisi, oui.
export function passable(track, isCurrent = false) {
  return !!track && (isCurrent || !track.muted || !!track.picked);
}
