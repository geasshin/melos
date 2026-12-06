// Mix du jour : la jaquette en grand, la liste, renouvelé chaque jour.
import { html } from '../h.js';
import { Icon } from '../icons.js';
import { useApi, TrackList, Loader, ErrorNotice, PlayButton } from '../ui.js';
import * as player from '../player.js';
import { playerStore } from '../player.js';
import { useStore } from '../store.js';
import { bandFor, fmtTotal, plural } from '../fmt.js';

export function MixView({ params }) {
  const { data, error, loading, reload } = useApi(`/api/mixes/${params.id}`);
  const ctx = useStore(playerStore, (s) => ({ c: s.context, playing: s.playing }));
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  const { mix, tracks } = data;
  const b = bandFor(mix.hue);
  const daily = /quotidien/i.test(mix.name);
  const context = { type: 'mix', id: mix.id, name: mix.name, hue: mix.hue };
  const isThis = ctx.c && ctx.c.type === 'mix' && ctx.c.id === mix.id;
  return html`
    <div class="hero mixhero" style=${{ '--lead': b.lead }}>
      <div class="hero-tint"></div>
      <div class=${'jcard' + (b.light ? ' light' : '')}>
        ${daily ? html`<div class="n">${String(mix.slot).padStart(2, '0')}</div><div class="k">Mix</div>` : html`<div class="k" style=${{ fontSize: '30px', lineHeight: 1, opacity: 1 }}>${mix.name}</div>`}
        <div class="band"><i style=${{ background: '#0f1012' }}></i><i style=${{ background: b.second }}></i><i style=${{ background: b.third }}></i></div>
      </div>
      <div class="info">
        <div class="kind">Mix du jour · renouvelé chaque matin</div>
        <h1>${mix.name}</h1>
        <div class="meta">${mix.subtitle ? mix.subtitle + ' · ' : ''}${plural(tracks.length, 'titre', 'titres')}${mix.duration ? ' · ' + fmtTotal(mix.duration) : ''}</div>
        <div class="actions">
          <${PlayButton} playing=${isThis && ctx.playing} label=${isThis && ctx.playing ? 'Pause' : 'Lire le mix'}
            onClick=${() => (isThis ? player.toggle() : player.playList(tracks, 0, context))} />
          <button class="icon-btn" aria-label="Lecture aléatoire" onClick=${() => player.playShuffled(tracks, context)}><${Icon} name="shuffle" /></button>
          <button class="icon-btn" aria-label="Ajouter à la file d’attente" onClick=${() => player.addToQueue(tracks)}><${Icon} name="queue" /></button>
        </div>
      </div>
    </div>
    <${TrackList} tracks=${tracks} context=${context} />
  `;
}
