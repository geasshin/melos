// Historique d’écoute : ce qui a joué, du plus récent au plus ancien, groupé par jour.
// Une page de 50 écoutes, « Afficher plus » pour la suivante, et la playlist d’une période.
import { html, useState, useEffect, useCallback } from '../h.js';
import { Icon } from '../icons.js';
import { api, qs } from '../api.js';
import { openSheet, toast, toastError } from '../store.js';
import { TopBar, TrackRow, Loader, ErrorNotice, Empty, BusyLabel } from '../ui.js';
import { refreshPlaylists } from '../actions.js';
import { link, navigate } from '../router.js';
import { fmtTime, plural } from '../fmt.js';

const PAGE = 50;
const PERIODS = [
  [1, 'Les écoutes du jour'],
  [7, 'Les 7 derniers jours'],
  [30, 'Les 30 derniers jours'],
  [365, 'La dernière année'],
];

// Clé de jour dans le fuseau de l’appareil : une écoute à 0 h 30 appartient au jour qui commence.
function dayKey(date) {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`;
}

function dayLabel(key) {
  const today = new Date();
  const yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1);
  if (key === dayKey(today)) return 'Aujourd’hui';
  if (key === dayKey(yesterday)) return 'Hier';
  const [y, m, d] = key.split('-').map(Number);
  const date = new Date(y, m - 1, d, 12);
  const opts = { weekday: 'long', day: 'numeric', month: 'long' };
  if (y !== today.getFullYear()) opts.year = 'numeric';
  return date.toLocaleDateString('fr-FR', opts);
}

function groupByDay(items) {
  const groups = [];
  items.forEach((item, index) => {
    const at = new Date(item.played_at);
    const key = Number.isNaN(at.getTime()) ? 'inconnu' : dayKey(at);
    let group = groups[groups.length - 1];
    if (!group || group.key !== key) { group = { key, rows: [] }; groups.push(group); }
    group.rows.push({ item, index, at });
  });
  return groups;
}

function clock(at) {
  return Number.isNaN(at.getTime()) ? '' : at.toLocaleTimeString('fr-FR', { hour: '2-digit', minute: '2-digit' });
}

async function makePlaylist(days) {
  try {
    const r = await api.post('/api/history/playlist', { days });
    refreshPlaylists();
    toast(r.created ? `Playlist créée : ${plural(r.tracks, 'titre', 'titres')}` : 'Cette playlist existait déjà : la voici');
    navigate('/playlist/' + r.playlist_id);
  } catch (err) { toastError(err); }
}

function askPeriod() {
  openSheet('menu', {
    title: 'En faire une playlist',
    items: PERIODS.map(([days, label]) => ({ icon: 'list-plus', label, onClick: () => makePlaylist(days) })),
  });
}

export function HistoryView() {
  const [items, setItems] = useState([]);
  const [next, setNext] = useState(null);
  const [state, setState] = useState({ loading: true, more: false, error: null });

  const load = useCallback(async (before) => {
    setState((s) => ({ ...s, loading: !before, more: !!before, error: null }));
    try {
      const r = await api.get('/api/history' + qs({ limit: PAGE, before }));
      setItems((prev) => (before ? [...prev, ...r.items] : r.items));
      setNext(r.next_before || null);
      setState({ loading: false, more: false, error: null });
    } catch (error) {
      setState({ loading: false, more: false, error });
    }
  }, []);
  useEffect(() => { load(null); }, [load]);

  const head = html`<${TopBar} title="Historique" back />`;
  if (state.loading && !items.length) return html`${head}<${Loader} text="Le Mac relit tes écoutes…" />`;
  if (state.error && !items.length) return html`${head}<${ErrorNotice} error=${state.error} retry=${() => load(null)} />`;
  if (!items.length) {
    return html`${head}<${Empty} title="Rien d’écouté pour l’instant"
      text="Un titre s’inscrit ici dès qu’il a joué plus de 30 secondes, ou la moitié de sa durée.">
      <a class="btn btn-secondary" href=${link('/bibliotheque')}><${Icon} name="library" />Ouvrir la bibliothèque</a></${Empty}>`;
  }

  const tracks = items.map((i) => i.track);
  const context = { type: 'history', name: 'Historique' };
  return html`${head}
    <div class="view-actions">
      <button class="btn btn-sm btn-primary" onClick=${askPeriod}><${Icon} name="list-plus" />En faire une playlist</button>
      <span class="muted view-count">${plural(items.length, 'écoute affichée', 'écoutes affichées')}</span>
    </div>
    ${groupByDay(items).map((g) => html`<section class="day" key=${g.key} aria-label=${dayLabel(g.key)}>
      <div class="day-head"><h2 class="sec-title">${g.key === 'inconnu' ? 'Date inconnue' : dayLabel(g.key)}</h2>
        <span class="muted">${plural(g.rows.length, 'titre', 'titres')}</span></div>
      <div class="tracks">${g.rows.map(({ item, index, at }) => html`<${TrackRow} key=${item.id} track=${item.track} list=${tracks} index=${index}
        context=${context} trailing=${html`<span class="hist-at" title=${item.completed ? 'Écouté en entier' : `Arrêté à ${fmtTime(item.seconds)}`}>
          ${clock(at)}${!item.completed && html`<span class="hide-mobile"> · arrêté à ${fmtTime(item.seconds)}</span>`}</span>`} />`)}</div>
    </section>`)}
    ${state.error && html`<${ErrorNotice} error=${state.error} retry=${() => load(next)} />`}
    ${next && html`<div class="more-row"><button class="btn btn-secondary" disabled=${state.more} onClick=${() => load(next)}>
      <${BusyLabel} busy=${state.more} idle="Afficher plus" active="Chargement…" /></button></div>`}
  `;
}
