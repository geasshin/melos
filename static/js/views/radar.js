// Radar : nouveautés des artistes suivis, gardées trente jours sans like.
import { html, useState, useEffect } from '../h.js';
import { Icon } from '../icons.js';
import { api } from '../api.js';
import { toast, toastError, bumpLibrary } from '../store.js';
import { useApi, TrackRow, Tile, Section, Loader, ErrorNotice, PlayButton, Empty, Band, BusyLabel } from '../ui.js';
import * as player from '../player.js';
import { link } from '../router.js';
import { plural, relDays, fmtDay } from '../fmt.js';

function Days({ track }) {
  if (track.liked) return html`<span class="days kept">Gardé</span>`;
  if (track.days_left === null || track.days_left === undefined) return null;
  const d = Math.max(0, track.days_left);
  return html`<span class=${'days' + (d <= 5 ? ' soon' : '')} title="Jours avant suppression sans like">${d} j</span>`;
}

export function RadarView() {
  const { data, error, loading, reload } = useApi('/api/radar');
  const follows = useApi('/api/follows');
  const [checking, setChecking] = useState(false);
  useEffect(() => {
    if (!checking) return undefined;
    const t = setInterval(async () => {
      try {
        const r = await api.get('/api/radar');
        if (!r.job || r.job.status !== 'running') {
          setChecking(false); bumpLibrary();
          const n = r.job && r.job.result ? r.job.result.queued : null;
          toast(n ? `${plural(n, 'titre', 'titres')} en téléchargement` : 'Vérification terminée : rien de neuf');
          window.dispatchEvent(new Event('melos:downloads'));
        }
      } catch { /* retry */ }
    }, 1500);
    return () => clearInterval(t);
  }, [checking]);
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  const tracks = data.tracks || [];
  const releases = data.releases || [];
  const fl = (follows.data && follows.data.items) || [];
  const context = { type: 'radar', id: data.playlist_id, name: 'Radar' };
  const check = async () => {
    setChecking(true);
    try { await api.post('/api/radar/check'); } catch (err) { setChecking(false); toastError(err); }
  };
  return html`
    <div class="hero">
      <div class="cover" style=${{ background: 'var(--menthe)', width: 'min(62vw, 232px)', justifySelf: 'center', display: 'grid', placeItems: 'center', color: 'var(--ink-inv)' }}>
        <svg viewBox="0 0 24 24" width="40%" height="40%" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.5"/><path d="M12 12 18 6"/></svg>
      </div>
      <div class="info">
        <div class="kind">Playlist gérée par Melos</div>
        <h1>Radar</h1>
        <${Band} seed="Radar" />
        <div class="meta">Les sorties des artistes que tu suis arrivent ici, déjà téléchargées. Un titre sans like disparaît après ${data.retention_days || 30} jours.
          ${data.last_check_at ? html`<br />Dernière vérification : ${relDays(data.last_check_at)}.` : ''}</div>
        <div class="actions">
          <${PlayButton} label="Lire le radar" onClick=${() => player.playList(tracks, 0, context)} />
          <button class="btn btn-secondary" disabled=${checking || !fl.length} onClick=${check}><${Icon} name="refresh" /><${BusyLabel} busy=${checking} idle="Vérifier maintenant" active="Vérification…" /></button>
        </div>
      </div>
    </div>
    ${!fl.length && html`<${Empty} title="Aucun artiste suivi" text="Ouvre la page d’un artiste de ta bibliothèque et appuie sur « Suivre ». Melos regarde chaque nuit s’il a sorti quelque chose.">
      <a class="btn btn-secondary" href=${link('/bibliotheque/artistes')}>Voir les artistes</a></${Empty}>`}
    ${tracks.length > 0 && html`<div class="tracks">${tracks.map((t, i) => html`<${TrackRow} key=${t.id} track=${t} list=${tracks} index=${i} context=${context} trailing=${html`<${Days} track=${t} />`} />`)}</div>`}
    ${fl.length > 0 && !tracks.length && html`<p class="muted" style=${{ padding: '0 var(--gutter) 24px' }}>Rien de neuf pour l’instant.</p>`}
    ${releases.length > 0 && html`<div style=${{ height: '24px' }}></div><${Section} title="Sorties repérées">
      <div class="rail">${releases.map((r) => html`<${Tile} key=${r.deezer_album_id} href=${link('/radar')} cover=${r.cover} title=${r.title}
        subtitle=${r.artist + (r.release_date ? ' · ' + fmtDay(r.release_date) : '')} />`)}</div></${Section}>`}
    ${fl.length > 0 && html`<${Section} title="Artistes suivis">
      <div class="rail">${fl.map((f) => html`<${Tile} key=${f.id} artist round href=${f.artist_id ? link('/artiste/' + f.artist_id) : link('/radar')} cover=${f.picture} title=${f.name}
        subtitle=${f.last_release_date ? 'Dernière sortie ' + f.last_release_date.slice(0, 4) : 'Suivi'} />`)}</div></${Section}>`}
  `;
}
