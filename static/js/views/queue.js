// File d’attente : en cours, à suivre (réordonner, retirer, sauter).
import { html } from '../h.js';
import { Icon } from '../icons.js';
import { useStore, openSheet } from '../store.js';
import { playerStore } from '../player.js';
import * as player from '../player.js';
import { Cover, Empty } from '../ui.js';
import { QueueList } from '../playerui.js';
import { link } from '../router.js';
import { trackMenu } from '../actions.js';
import { fmtTime, plural } from '../fmt.js';

export function QueueView() {
  const s = useStore(playerStore, (st) => ({ queue: st.queue, index: st.index, playing: st.playing, context: st.context }));
  const cur = s.queue[s.index];
  const upcoming = s.queue.length - s.index - 1;
  const save = () => openSheet('add-to-playlist', { tracks: s.queue.slice(s.index) });
  return html`
    <header class="topbar">
      <h1 class="page-title grow">File d’attente</h1>
      ${upcoming > 1 && html`<button class="btn btn-sm btn-secondary hide-mobile" onClick=${save}>Enregistrer en playlist</button>
        <button class="icon-btn hide-desktop" aria-label="Enregistrer en playlist" onClick=${save}><${Icon} name="list-plus" /></button>`}
    </header>
    ${!cur ? html`<${Empty} title="Rien en lecture" text="Lance un album, une playlist, un mix ou un titre : la suite s’affichera ici.">
        <a class="btn btn-secondary" href=${link('/bibliotheque')}>Ouvrir la bibliothèque</a></${Empty}>` : html`
      <section class="section flush">
        <div class="section-head pad"><h2 class="sec-title">En cours</h2>${s.context && s.context.name && html`<span class="more">${s.context.name}</span>`}</div>
        <div class="trow playing has-album" role="button" tabindex="0" onClick=${player.toggle}
          onContextMenu=${(e) => { e.preventDefault(); trackMenu(cur); }}>
          <${Cover} src=${cur.cover} title=${cur.album || cur.title} seed=${cur.album || cur.artist} />
          <div class="txt"><div class="t">${cur.title}</div><div class="s"><span class="ellipsis">${cur.artist_credit || cur.artist}</span></div></div>
          <div class="album hide-mobile">${cur.album || ''}</div>
          <div class="end"><span class="dur">${fmtTime(cur.duration)}</span><span class="icon-btn" aria-hidden="true"><${Icon} name=${s.playing ? 'pause' : 'play'} /></span></div>
        </div>
      </section>
      <section class="section flush">
        <div class="section-head pad"><h2 class="sec-title">À suivre</h2><span class="more">${plural(Math.max(0, upcoming), 'titre', 'titres')}</span></div>
        <div class="pad"><${QueueList} /></div>
      </section>`}
  `;
}
