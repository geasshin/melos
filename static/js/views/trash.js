// La Corbeille : les titres dont le like a été retiré, et qui restent récupérables trente jours.
// Récupérer repose le like : le titre revient dans la bibliothèque avec ses écoutes et ses playlists.
import { html, useState } from '../h.js';
import { Icon } from '../icons.js';
import { api } from '../api.js';
import { openSheet, toast, toastError, bumpLibrary } from '../store.js';
import { useApi, TopBar, Loader, ErrorNotice } from '../ui.js';
import { refreshPlaylists } from '../actions.js';
import { plural } from '../fmt.js';
import { forgetFromQueue } from '../player.js';

function daysLeft(n) {
  if (n <= 0) return 'dernier jour';
  return n === 1 ? '1 jour' : `${n} jours`;
}

function Row({ track, onRecover, busy }) {
  return html`<div class="trow trash-row">
    <div class="idx"><${Icon} name="trash" /></div>
    <div class="art">${track.cover
      ? html`<img src=${track.cover} alt="" loading="lazy" />`
      : html`<span class="art-ph"><${Icon} name="note" /></span>`}</div>
    <div class="txt">
      <div class="t">${track.title}</div>
      <div class="s">${track.artist}${track.album ? ' · ' + track.album : ''}</div>
    </div>
    <div class="trash-left muted">${daysLeft(track.days_left)}</div>
    <button class="btn btn-sm btn-secondary trash-recover" disabled=${busy}
      aria-label=${`Récupérer ${track.title}`} onClick=${() => onRecover(track)}>
      <${Icon} name="heart" />Récupérer</button>
  </div>`;
}

export function TrashView() {
  const { data, error, loading, reload } = useApi('/api/trash');
  const [busy, setBusy] = useState(false);
  const items = (data && data.items) || [];

  const recover = async (track) => {
    setBusy(true);
    try {
      await api.post(`/api/tracks/${track.id}/like`, { liked: true });
      toast(`${track.title} est revenu dans ta bibliothèque`);
      // Un titre retiré n'a rien à faire dans la file : on l'en sort, sauf s'il est en cours.
      forgetFromQueue(track.id);
      bumpLibrary();
      refreshPlaylists();
      reload();
    } catch (err) { toastError(err); }
    setBusy(false);
  };

  const empty = async () => {
    setBusy(true);
    try {
      const r = await api.post('/api/trash/purge', { days: 0 });
      const n = (r && r.deleted) || 0;
      toast(n ? `${plural(n, 'titre parti', 'titres partis')} pour de bon` : 'La corbeille était déjà vide');
      bumpLibrary();
      refreshPlaylists();
      reload();
    } catch (err) { toastError(err); }
    setBusy(false);
  };

  const askEmpty = () => openSheet('confirm', {
    title: 'Vider la corbeille ?',
    text: 'Ces titres partent pour de bon, avec leurs écoutes. Ceux que Melos a téléchargés vont dans la corbeille du Mac, les fichiers importés ne bougent pas.',
    confirmLabel: 'Vider',
    onConfirm: empty,
  });

  if (loading && !data) return html`<${Loader} />`;
  if (error) return html`<${TopBar} title="Corbeille" /><${ErrorNotice} error=${error} retry=${reload} />`;

  return html`<${TopBar} title="Corbeille" />
    <section class="section flush">
      <div class="section-head pad">
        <h2 class="sec-title">Titres retirés</h2>
        <span class="muted">${plural(items.length, 'titre', 'titres')}</span>
      </div>
      ${items.length ? html`
        <p class="hint pad">Ils restent trente jours, puis partent pour de bon.</p>
        <div class="tracks">${items.map((track) => html`<${Row} key=${track.id} track=${track}
          busy=${busy} onRecover=${recover} />`)}</div>
        <div class="pad trash-foot">
          <button class="btn btn-sm btn-danger" disabled=${busy} onClick=${askEmpty}>Vider la corbeille</button>
        </div>`
      : html`<div class="notice ok"><${Icon} name="check-circle" /><div>La corbeille est vide.</div><span></span></div>`}
    </section>`;
}
