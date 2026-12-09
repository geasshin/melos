// Radar : nouveautés des artistes aimés, gardées trente jours sans like. Le Radar n’a pas de liste à
// lui : il surveille les artistes qu’on a aimés (cœur de la fiche artiste), et `data.artists` les donne.
import { html, useState, useEffect } from '../h.js';
import { Icon } from '../icons.js';
import { api } from '../api.js';
import { toast, toastError, bumpLibrary } from '../store.js';
import { useApi, TrackRow, Tile, Section, Loader, ErrorNotice, PlayButton, Empty, Band, BusyLabel } from '../ui.js';
import * as player from '../player.js';
import { link } from '../router.js';
import { relDays, fmtDay } from '../fmt.js';
import { radarResult } from '../jobs.js';

function Days({ track }) {
  if (track.liked) return html`<span class="days kept">Gardé</span>`;
  if (track.days_left === null || track.days_left === undefined) return null;
  const d = Math.max(0, track.days_left);
  return html`<span class=${'days' + (d <= 5 ? ' soon' : '')} title="Jours avant suppression sans like">${d} j</span>`;
}

export function RadarView() {
  const { data, error, loading, reload } = useApi('/api/radar');
  const [checking, setChecking] = useState(false);
  useEffect(() => {
    if (!checking) return undefined;
    const t = setInterval(async () => {
      try {
        const r = await api.get('/api/radar');
        if (!r.job || r.job.status !== 'running') {
          setChecking(false); bumpLibrary();
          // Le compte est à la racine de l’état (`queued`) : lu sous `result`, il valait toujours zéro.
          const done = radarResult(r.job || {});
          toast(done.text, { kind: done.kind, duration: 5000 });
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
  const fl = data.artists || [];
  const context = { type: 'radar', id: data.playlist_id, name: 'Radar' };
  const check = async () => {
    setChecking(true);
    try { await api.post('/api/radar/check'); } catch (err) { setChecking(false); toastError(err); }
  };
  return html`
    <div class="hero radar-hero">
      <div class="cover emblem radar">
        <svg viewBox="0 0 24 24" width="40%" height="40%" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.5"/><path d="M12 12 18 6"/></svg>
      </div>
      <div class="info">
        <h1>Radar</h1>
        <${Band} seed="Radar" />
        ${data.last_check_at && html`<div class="meta">Dernière vérification : ${relDays(data.last_check_at)}</div>`}
        <div class="actions">
          <${PlayButton} label="Lire le radar" onClick=${() => player.playList(tracks, 0, context)} />
          <button class="btn btn-secondary" disabled=${checking || !fl.length} onClick=${check}><${Icon} name="refresh" /><${BusyLabel} busy=${checking} idle="Vérifier maintenant" active="Vérification…" /></button>
        </div>
      </div>
    </div>
    ${!fl.length && html`<${Empty} title="Aucun artiste aimé" text="Aime un artiste depuis sa page.">
      <a class="btn btn-secondary" href=${link('/bibliotheque/artistes')}>Voir les artistes</a></${Empty}>`}
    ${tracks.length > 0 && html`<div class="tracks">${tracks.map((t, i) => html`<${TrackRow} key=${t.id} track=${t} list=${tracks} index=${i} context=${context} trailing=${html`<${Days} track=${t} />`} />`)}</div>`}
    ${fl.length > 0 && !tracks.length && html`<p class="muted pad radar-note">Rien de neuf pour l’instant.</p>`}
    ${releases.length > 0 && html`<div class="spacer"></div><${Section} title="Sorties repérées">
      <div class="rail">${releases.map((r) => html`<${Tile} key=${r.deezer_album_id} href=${link('/radar')} cover=${r.cover} title=${r.title}
        subtitle=${r.artist + (r.release_date ? ' · ' + fmtDay(r.release_date) : '')} />`)}</div></${Section}>`}
    ${fl.length > 0 && html`<${Section} title="Artistes aimés">
      <div class="rail">${fl.map((a) => html`<${Tile} key=${a.id} artist round href=${link('/artiste/' + a.id)} cover=${a.image || a.cover} title=${a.name}
        subtitle=${a.last_release_date ? 'Dernière sortie ' + a.last_release_date.slice(0, 4) : ''} />`)}</div></${Section}>`}
  `;
}
