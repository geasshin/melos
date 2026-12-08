// L’ordre des menus ⋯ (décision D8 du 8 décembre 2026) : une seule règle pour tous les menus.
//
// Chaque entrée déclare son groupe ; le menu les range dans cet ordre, quel que soit l’ordre où la
// vue les a écrites :
//   play    écouter : lecture aléatoire, lire ensuite, file d’attente, ajouter à une playlist
//   keep    garder : mettre sur l’iPhone, retirer de l’iPhone
//   go      aller ailleurs : l’artiste, l’album, les paroles, le panneau
//   edit    modifier : corriger, pochette, renommer, réordonner, liker, fusionner
//   export  exporter
//   danger  l’action destructive, toujours la dernière
// Un trait sépare quatre familles : écouter et garder, aller ailleurs, modifier et exporter, puis la
// suppression. Un groupe vide disparaît, et son trait avec lui.
//
// Un menu de choix (« Créer », les périodes de l’historique) ne déclare aucun groupe : il garde
// l’ordre écrit. Ce module n’importe rien, pour qu’un test le charge sans navigateur.
export const GROUPS = ['play', 'keep', 'go', 'edit', 'export', 'danger'];
const FAMILY = { play: 0, keep: 0, go: 1, edit: 2, export: 2, danger: 3 };

export const groupOf = (it) => (it.danger ? 'danger' : it.group);

export function arrange(items) {
  const list = (items || []).filter((it) => it && typeof it === 'object');
  if (!list.some((it) => it.group || it.danger)) return (items || []).filter(Boolean);
  const rank = (it) => {
    const g = GROUPS.indexOf(groupOf(it));
    if (g >= 0) return g;
    if (typeof console !== 'undefined') console.warn(`Menu : groupe inconnu pour « ${it.label} »`);
    return GROUPS.indexOf('edit');
  };
  const sorted = list.map((it, i) => ({ it, i, r: rank(it) }))
    .sort((a, b) => a.r - b.r || a.i - b.i);
  const out = [];
  let family = null;
  for (const { it, r } of sorted) {
    const f = FAMILY[GROUPS[r]];
    if (family !== null && f !== family) out.push('-');
    family = f;
    out.push(it);
  }
  return out;
}
