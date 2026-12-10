// Mix d’artistes : les titres aimés des artistes choisis, remélangés chaque jour. La page porte sa
// mosaïque (photos des artistes ou image choisie), la lecture, et ce qui se règle : nom, image, suppression.
import { html, useRef } from '../h.js';
import { Icon } from '../icons.js';
import { openSheet, bumpLibrary, toast, toastError } from '../store.js';
import { api } from '../api.js';
import { useApi, Artwork, TrackList, Loader, ErrorNotice, PlayButton, Empty, KeptMark } from '../ui.js';
import { keepMenuItem, localCustomMix } from '../offline.js';
import * as player from '../player.js';
import { playerStore } from '../player.js';
import { useStore } from '../store.js';
import { link, navigate } from '../router.js';
import { fmtTotal, plural } from '../fmt.js';
import { panelMenuItem } from '../panel.js';

// Trois noms au plus : au-delà, la ligne passerait sur trois lignes dans l’en-tête de l’iPhone.
function ArtistLine({ artists }) {
  const shown = artists.slice(0, 3);
  const rest = artists.length - shown.length;
  return html`${shown.map((a, i) => html`${i ? ', ' : ''}<a href=${link('/artiste/' + a.id)}>${a.name}</a>`)}${rest > 0 ? ` et ${rest} autre${rest > 1 ? 's' : ''}` : ''}`;
}

export function CustomMixView({ params }) {
  const { data, error, loading, reload } = useApi(`/api/custom-mixes/${params.id}`, { offline: () => localCustomMix(params.id) });
  const ctx = useStore(playerStore, (s) => ({ c: s.context, playing: s.playing }));
  const imageInput = useRef(null);
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  const { mix } = data;
  const tracks = data.tracks.filter((t) => !t.away);
  const context = { type: 'custom-mix', id: mix.id, name: mix.name };
  const isThis = ctx.c && ctx.c.type === 'custom-mix' && ctx.c.id === mix.id;
  const empty = !data.tracks.length;

  const pickImage = async (e) => {
    const file = e.target.files && e.target.files[0];
    e.target.value = '';
    if (!file) return;
    try {
      await api.upload(`/api/custom-mixes/${mix.id}/image`, file);
      bumpLibrary();
      toast('Image changée');
    } catch (err) { toastError(err); }
  };
  const clearImage = async () => {
    try {
      await api.del(`/api/custom-mixes/${mix.id}/image`);
      bumpLibrary();
      toast('Image retirée');
    } catch (err) { toastError(err); }
  };

  const menu = () => openSheet('menu', { title: mix.name, items: [
    ...(empty ? [] : [{ group: 'play', icon: 'queue', label: 'Ajouter à la file d’attente', onClick: () => player.addToQueue(tracks) }]),
    keepMenuItem({ kind: 'custom-mix', id: mix.id, name: mix.name, cover: mix.image || (mix.covers || [])[0] || null, tracks, payload: data, offline: data.offline }),
    panelMenuItem('custom-mix', mix.id),
    { group: 'edit', icon: 'edit', label: 'Renommer…', onClick: () => setTimeout(() => openSheet('rename-mix', { id: mix.id, name: mix.name }), 0) },
    // Le sélecteur de fichier doit s’ouvrir dans le geste même : pas de setTimeout ici.
    { group: 'edit', icon: 'disc', label: 'Changer l’image…', onClick: () => imageInput.current && imageInput.current.click() },
    ...(mix.image ? [{ group: 'edit', icon: 'refresh', label: 'Revenir à la mosaïque', onClick: clearImage }] : []),
    { group: 'danger', icon: 'trash', label: 'Supprimer le mix…', danger: true, onClick: () => setTimeout(() => openSheet('confirm', {
      title: 'Supprimer le mix ?', text: `« ${mix.name} » disparaît. Les morceaux et les artistes restent dans ta bibliothèque.`, confirmLabel: 'Supprimer',
      onConfirm: async () => {
        try {
          await api.del(`/api/custom-mixes/${mix.id}`);
          bumpLibrary();
          toast('Mix supprimé');
          navigate('/');
        } catch (err) { toastError(err); }
      } }), 0) },
  ].filter(Boolean) });

  // Même en-tête que l’album et la playlist : sur iPhone un seul axe, l’aléatoire à gauche du play,
  // le ⋯ à droite (views-extra.css § en-têtes) ; sur Mac la rangée habituelle.
  return html`
    <div class=${'hero cmix-hero' + (empty ? ' is-empty' : '')}>
      <${Artwork} image=${mix.image} pictures=${mix.pictures} covers=${mix.covers} name=${mix.name} eager />
      <div class="info">
        <h1>${mix.name}</h1>
        <div class="meta"><${ArtistLine} artists=${mix.artists || []} />${empty ? '' : ' · ' + plural(data.tracks.length, 'titre', 'titres')}${mix.duration ? ' · ' + fmtTotal(mix.duration) : ''}<${KeptMark} kind="custom-mix" id=${mix.id} /></div>
        <div class="actions">
          ${!empty && html`<${PlayButton} playing=${isThis && ctx.playing} label=${isThis && ctx.playing ? 'Pause' : 'Lire le mix'}
            onClick=${() => (isThis ? player.toggle() : player.playList(tracks, 0, context))} />
          <button class="icon-btn hero-shuffle" aria-label="Lecture aléatoire" onClick=${() => player.playShuffled(tracks, context)}><${Icon} name="shuffle" /></button>`}
          <button aria-haspopup="menu" class="icon-btn hero-more" aria-label="Plus d’options" onClick=${menu}><${Icon} name="more" /></button>
          <input type="file" ref=${imageInput} accept="image/jpeg,image/png,image/webp" hidden onChange=${pickImage} />
        </div>
      </div>
    </div>
    ${empty ? html`<${Empty} title="Rien à écouter pour l’instant" text="Aime des titres de ces artistes : ils arriveront ici." />`
      : html`<${TrackList} tracks=${data.tracks} context=${context} />`}
  `;
}
