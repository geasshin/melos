// Radar : nouveautés des artistes aimés, gardées trente jours sans like. Le Radar n’a pas de liste à
// lui : il surveille les artistes qu’on a aimés (cœur de la fiche artiste), et `data.artists` les donne.
import { html, useState, useEffect } from '../h.js';
import { Icon } from '../icons.js';
import { api } from '../api.js';
import { toast, toastError, openSheet, bumpLibrary } from '../store.js';
import { useApi, TrackRow, Tile, Cover, Loader, ErrorNotice, PlayButton, Empty, BusyLabel, RadarArtwork } from '../ui.js';
import * as actions from '../actions.js';
import * as player from '../player.js';
import { link } from '../router.js';
import { plural, relDays } from '../fmt.js';

function radarResult(job) {
  if (job.status === 'error') return { kind: 'error', text: job.error ? `La vérification a échoué : ${job.error}` : 'La vérification a échoué.' };
  const n = job.queued || 0;
  return { kind: 'info', text: n ? `${plural(n, 'titre', 'titres')} en téléchargement` : 'Vérification terminée : rien de neuf' };
}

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
      <${RadarArtwork} covers=${(data.releases || []).map((x) => x.cover).concat(tracks.map((t) => t.cover))} eager=${true} />
      <div class="info">
        <h1>Radar de sorties</h1>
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
    ${fl.length > 0 && html`<div class="section" id="artistes-aimes">
      <div class="section-head">
        <h2 class="sec-title">Artistes aimés</h2>
        <button class="more" onClick=${() => openLikedArtists(fl, reload)}>Voir la liste</button>
      </div>
      <div class="rail">${fl.map((a) => html`<${Tile} key=${a.id} artist round href=${link('/artiste/' + a.id)} cover=${a.image || a.cover} title=${a.name}
        subtitle=${a.last_release_date ? 'Dernière sortie ' + a.last_release_date.slice(0, 4) : ''} />`)}</div></div>`}
  `;
}

// La liste complète des artistes aimés, ouverte depuis la section : on y voit qui le Radar surveille,
// et on en retire un d’un geste (le même cœur que sur sa fiche, ici plein, qui se vide).
function LikedArtists({ artists, onChanged }) {
  const [items, setItems] = useState(artists);
  const [busy, setBusy] = useState(null);
  const unlike = async (artist) => {
    setBusy(artist.id);
    const res = await actions.likeArtist(artist.id, false);
    setBusy(null);
    if (!res) return;
    setItems((list) => list.filter((a) => a.id !== artist.id));
    onChanged();
  };
  return html`<h2>Artistes aimés</h2>
    <div class="body">
      <div class="list flush">${items.map((a) => html`<div class="li artist-row" key=${a.id}>
        <${Cover} src=${a.image || a.cover} title=${a.name} seed=${a.name} round />
        <div class="li-main"><div class="t ellipsis">${a.name}</div>
          ${a.last_release_date && html`<div class="s">Dernière sortie ${a.last_release_date.slice(0, 4)}</div>`}</div>
        <button class="icon-btn liked" aria-pressed="true" aria-label=${`Ne plus aimer ${a.name}`} disabled=${busy === a.id}
          onClick=${() => unlike(a)}><${Icon} name="heart-fill" /></button>
      </div>`)}</div>
      ${!items.length && html`<p class="hint">Aucun artiste aimé. Le cœur d’une fiche artiste l’ajoute ici.</p>`}
    </div>`;
}

function openLikedArtists(artists, onChanged) {
  openSheet('custom', { label: 'Artistes aimés', render: () => html`<${LikedArtists} artists=${artists} onChanged=${onChanged} />` });
}
