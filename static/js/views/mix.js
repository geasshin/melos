// Mix du jour : la jaquette en grand, la liste, renouvelé chaque jour.
import { html } from '../h.js';
import { Icon } from '../icons.js';
import { useApi, TrackList, Loader, ErrorNotice, PlayButton, bandStyle, KeptMark } from '../ui.js';
import { openSheet } from '../store.js';
import { keepMenuItem, localMix, supported as offlineSupported } from '../offline.js';
import * as player from '../player.js';
import { playerStore } from '../player.js';
import { useStore } from '../store.js';
import { bandFor, fmtTotal, plural } from '../fmt.js';

export function MixView({ params }) {
  const { data, error, loading, reload } = useApi(`/api/mixes/${params.id}`, { offline: () => localMix(params.id) });
  const ctx = useStore(playerStore, (s) => ({ c: s.context, playing: s.playing }));
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  const { mix } = data;
  const tracks = data.tracks.filter((t) => !t.away);
  // Le ⋯ n’apparaît que là où il porte quelque chose de plus que la file d’attente.
  const hasMenu = offlineSupported();
  const menu = () => openSheet('menu', { title: mix.name, items: [
    { group: 'play', icon: 'queue', label: 'Ajouter à la file d’attente', onClick: () => player.addToQueue(tracks) },
    keepMenuItem({ kind: 'mix', id: mix.id, name: mix.name, cover: (mix.covers || [])[0] || null, tracks, payload: data, offline: data.offline }),
  ].filter(Boolean) });
  const b = bandFor(mix.hue);
  const daily = /quotidien/i.test(mix.name);
  const context = { type: 'mix', id: mix.id, name: mix.name, hue: mix.hue };
  const isThis = ctx.c && ctx.c.type === 'mix' && ctx.c.id === mix.id;
  return html`
    <div class="hero mixhero" style=${bandStyle(b)}>
      <div class="hero-tint"></div>
      <div class=${'jcard' + (b.light ? ' light' : '')}>
        ${daily ? html`<div class="n">${String(mix.slot).padStart(2, '0')}</div><div class="k">Mix</div>` : html`<div class="k big">${mix.name}</div>`}
        <div class="band"><i></i><i></i><i></i></div>
      </div>
      <div class="info">
        <div class="kind">Mix du jour</div>
        <h1>${mix.name}</h1>
        <div class="meta">${mix.subtitle ? mix.subtitle + ' · ' : ''}${plural(data.tracks.length, 'titre', 'titres')}${mix.duration ? ' · ' + fmtTotal(mix.duration) : ''}<${KeptMark} kind="mix" id=${mix.id} /></div>
        <div class="actions">
          <${PlayButton} playing=${isThis && ctx.playing} label=${isThis && ctx.playing ? 'Pause' : 'Lire le mix'}
            onClick=${() => (isThis ? player.toggle() : player.playList(tracks, 0, context))} />
          <button class="icon-btn hero-shuffle" aria-label="Lecture aléatoire" onClick=${() => player.playShuffled(tracks, context)}><${Icon} name="shuffle" /></button>
          ${hasMenu ? html`<button aria-haspopup="menu" class="icon-btn hero-queue" aria-label="Plus d’options" onClick=${menu}><${Icon} name="more" /></button>`
            : html`<button class="icon-btn hero-queue" aria-label="Ajouter à la file d’attente" onClick=${() => player.addToQueue(tracks)}><${Icon} name="queue" /></button>`}
        </div>
      </div>
    </div>
    <${TrackList} tracks=${data.tracks} context=${context} />
  `;
}
