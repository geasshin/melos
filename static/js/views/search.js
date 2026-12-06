// Recherche : la bibliothèque d’abord (instantané), puis le catalogue YouTube Music. Un appui télécharge et joue.
import { html, useState, useEffect, useRef } from '../h.js';
import { Icon } from '../icons.js';
import { api, qs } from '../api.js';
import { toast, toastError, bumpLibrary } from '../store.js';
import { Cover, TrackList, Tile, Ring, Loader, ErrorNotice } from '../ui.js';
import * as player from '../player.js';
import { playerStore } from '../player.js';
import { useStore } from '../store.js';
import { link, navigate } from '../router.js';
import { fmtTime } from '../fmt.js';

const VT = { ATV: ['Officiel', 'good'], OMV: ['Clip', ''], UGC: ['Vidéo', 'warn'], OFFICIAL_SOURCE_MUSIC: ['Officiel', 'good'] };
const FLAG = { live: 'Live', cover: 'Reprise', remix: 'Remix', karaoke: 'Karaoké', 'sped up': 'Accéléré', slowed: 'Ralenti', nightcore: 'Nightcore',
  '8d': '8D', instrumental: 'Instrumental', reaction: 'Réaction', mashup: 'Mashup', medley: 'Medley', extended: 'Version longue', acoustic: 'Acoustique', 'radio edit': 'Radio edit' };

function Tags({ c }) {
  const vt = VT[c.video_type];
  return html`<div class="tags">
    ${vt && html`<span class=${'tag ' + vt[1]}>${vt[0]}</span>`}
    ${(c.flags || []).map((f) => html`<span class="tag bad">${FLAG[f] || f}</span>`)}
    ${c.in_library && html`<span class="tag good">Dans ta bibliothèque</span>`}
  </div>`;
}

function useDebounced(value, ms) {
  const [v, setV] = useState(value);
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t); }, [value, ms]);
  return v;
}

// Toucher un titre l’écoute : le Mac le télécharge pour le jouer, sans l’ajouter à la bibliothèque
// (écoute de passage, effacée au bout du délai si elle n’est pas aimée). Le cœur, lui, le garde.
function Heart({ c, liked, onLike }) {
  return html`<button class=${'icon-btn' + (liked ? ' liked' : '')} aria-pressed=${liked ? 'true' : 'false'}
    aria-label=${liked ? `${c.title} est dans ta bibliothèque` : `Aimer ${c.title} et le garder`}
    onClick=${(e) => { e.stopPropagation(); if (!liked) onLike(c); }}><${Icon} name=${liked ? 'heart-fill' : 'heart'} /></button>`;
}

function CatalogRow({ c, state, liked, onPick, onLike }) {
  const now = useStore(playerStore, (s) => ({ id: (s.queue[s.index] || {}).id, playing: s.playing }));
  const busy = state && !['done', 'error', 'cancelled'].includes(state.status);
  const playing = c.in_library && now.id === c.in_library;
  return html`<div class=${'crow' + (busy ? ' busy' : '') + (playing ? ' current' : '')} role="button" tabindex="0"
      aria-label=${`Écouter ${c.title}`} onClick=${() => onPick(c)} onKeyDown=${(e) => { if (e.key === 'Enter') onPick(c); }}>
    <div class="crow-art">
      <${Cover} src=${c.thumbnail} title=${c.album || c.title} seed=${c.album || c.artist} />
      ${busy ? html`<span class="crow-play"><${Ring} value=${state.progress || 0} indeterminate=${!state.progress} size=${22} /></span>`
        : html`<span class="crow-play" aria-hidden="true"><${Icon} name=${playing && now.playing ? 'pause' : 'play'} /></span>`}
    </div>
    <div style=${{ minWidth: 0 }}>
      <div class="t">${c.title}</div>
      <div class="s">${(c.artists && c.artists.join(', ')) || c.artist}${c.album ? ' · ' + c.album : ''}</div>
      <${Tags} c=${c} />
    </div>
    <div class="state">
      <span class="num">${fmtTime(c.duration)}</span>
      <${Heart} c=${c} liked=${liked} onLike=${onLike} />
    </div>
  </div>`;
}

function ArtistRail({ artists, onOpen }) {
  if (!artists || !artists.length) return null;
  return html`<div class="artist-rail">${artists.map((a) => html`<button class="artist-pill" key=${a.deezer_id || a.name} onClick=${() => onOpen(a)}>
    <${Cover} src=${a.picture} title=${a.name} seed=${a.name} round />
    <span class="n ellipsis">${a.name}</span><span class="k">Artiste</span></button>`)}</div>`;
}

function BestCard({ c, state, liked, onPick, onLike, reference }) {
  const busy = state && !['done', 'error', 'cancelled'].includes(state.status);
  return html`<div class="best">
    <${Cover} src=${c.thumbnail} title=${c.album || c.title} seed=${c.album || c.artist} eager />
    <div style=${{ minWidth: 0 }}>
      <div class="t">${c.title}</div>
      <div class="s">${(c.artists && c.artists.join(', ')) || c.artist}${c.album ? ' · ' + c.album : ''} · <span class="num">${fmtTime(c.duration)}</span></div>
      <${Tags} c=${c} />
      <div class="act">
        <button class="btn btn-primary" onClick=${() => onPick(c)} disabled=${busy}>
          ${busy ? html`<${Ring} value=${state.progress || 0} indeterminate=${!state.progress} size=${18} />Préparation…` : html`<${Icon} name="play" />Écouter`}</button>
        <${Heart} c=${c} liked=${liked} onLike=${onLike} />
      </div>
      ${(c.reasons && c.reasons.length > 0) && html`<p class="why" style=${{ marginTop: '10px' }}>Choisi pour : ${c.reasons.slice(0, 3).join(', ')}${reference && reference.duration ? ` (référence Deezer ${fmtTime(reference.duration)})` : ''}.</p>`}
    </div>
  </div>`;
}

function isSpotifyLink(q) { return /open\.spotify\.com\/(intl-[a-z]+\/)?(playlist|album)\/|spotify:(playlist|album):/i.test(q); }

export function SearchView({ query }) {
  const [q, setQ] = useState((query && query.get('q')) || '');
  const local = useDebounced(q.trim(), 180);
  const remote = useDebounced(q.trim(), 450);
  const [loc, setLoc] = useState(null);
  const [cat, setCat] = useState({ data: null, error: null, loading: false });
  const [states, setStates] = useState({});
  const inputRef = useRef(null);

  useEffect(() => {
    if (window.matchMedia('(pointer: fine)').matches && inputRef.current) inputRef.current.focus();
  }, []);
  useEffect(() => {
    // On garde l’état d’historique : le remplacer à zéro casserait les flèches précédent et suivant.
    history.replaceState(history.state, '', '#/recherche' + (q.trim() ? '?q=' + encodeURIComponent(q.trim()) : ''));
  }, [q]);

  useEffect(() => {
    if (local.length < 1) { setLoc(null); return undefined; }
    const ctrl = new AbortController();
    api.get('/api/search/local' + qs({ q: local }), { signal: ctrl.signal }).then(setLoc).catch(() => {});
    return () => ctrl.abort();
  }, [local]);

  useEffect(() => {
    if (remote.length < 2 || isSpotifyLink(remote)) { setCat({ data: null, error: null, loading: false }); return undefined; }
    const ctrl = new AbortController();
    setCat((s) => ({ ...s, loading: true, error: null }));
    api.get('/api/search/catalog' + qs({ q: remote, limit: 10 }), { signal: ctrl.signal })
      .then((data) => setCat({ data, error: null, loading: false }))
      .catch((error) => { if (error.name !== 'AbortError') setCat({ data: null, error, loading: false }); });
    return () => ctrl.abort();
  }, [remote]);

  const update = (key) => (d) => setStates((s) => ({ ...s, [key]: { status: d.status, progress: d.progress } }));

  const pick = async (c) => {
    if (c.in_library) {
      try {
        const { track } = await api.get(`/api/tracks/${c.in_library}`);
        player.playTrack(track, { type: 'search', name: 'Recherche' });
      } catch (err) { toastError(err); }
      return;
    }
    if (states[c.video_id] && !['done', 'error'].includes(states[c.video_id].status)) return;
    setStates((s) => ({ ...s, [c.video_id]: { status: 'queued', progress: 0 } }));
    try {
      const d = await player.downloadAndPlay(c, { onUpdate: update(c.video_id) });
      setCat((s) => s.data ? { ...s, data: { ...s.data, candidates: s.data.candidates.map((x) => x.video_id === c.video_id ? { ...x, in_library: d.track_id } : x),
        best: s.data.best && s.data.best.video_id === c.video_id ? { ...s.data.best, in_library: d.track_id } : s.data.best } } : s);
    } catch { setStates((s) => ({ ...s, [c.video_id]: { status: 'error' } })); }
  };

  const [likedIds, setLikedIds] = useState(() => new Set());
  const like = async (c) => {
    setLikedIds((prev) => new Set(prev).add(c.video_id));
    try {
      if (c.in_library) {
        await api.post(`/api/tracks/${c.in_library}/like`, { liked: true });
        bumpLibrary();
      } else {
        const { download } = await api.post('/api/downloads', { video_id: c.video_id, title: c.title, artist: c.artist, album: c.album,
          duration: c.duration, thumbnail: c.thumbnail_raw || null, like: true });
        setStates((s) => ({ ...s, [c.video_id]: { status: download.status, progress: download.progress } }));
        window.dispatchEvent(new Event('melos:downloads'));
      }
      toast(`« ${c.title} » rejoint ta bibliothèque`);
    } catch (err) {
      setLikedIds((prev) => { const next = new Set(prev); next.delete(c.video_id); return next; });
      toastError(err);
    }
  };

  const openArtist = async (a) => {
    try {
      const id = a.library_artist_id || (await api.post('/api/artists/open', { deezer_id: a.deezer_id, name: a.name, picture: a.picture_raw || a.picture })).artist_id;
      navigate('/artiste/' + id);
    } catch (err) { toastError(err); }
  };

  const lt = loc && loc.tracks || [];
  const data = cat.data;
  const best = data && data.best && !data.needs_choice ? data.best : null;
  const others = data ? data.candidates.filter((c) => !best || c.video_id !== best.video_id) : [];

  return html`
    <header class="topbar"><h1 class="page-title">Recherche</h1></header>
    <div class="section" style=${{ marginBottom: '20px' }}>
      <form class="searchbox" role="search" onSubmit=${(e) => { e.preventDefault(); inputRef.current && inputRef.current.blur(); }}>
        <${Icon} name="search" />
        <input ref=${inputRef} class="input" type="search" placeholder="Titre, artiste, album…" value=${q} onInput=${(e) => setQ(e.target.value)}
          enterkeyhint="search" autocomplete="off" autocorrect="off" autocapitalize="none" spellcheck=${false} aria-label="Rechercher" />
        ${q && html`<button type="button" class="icon-btn clear" aria-label="Effacer" onClick=${() => { setQ(''); inputRef.current && inputRef.current.focus(); }}><${Icon} name="close" /></button>`}
      </form>
    </div>

    ${!q.trim() && html`<div class="section"><p class="muted" style=${{ lineHeight: 1.5, maxWidth: '56ch' }}>
      Ta bibliothèque s’affiche dès la première lettre, le catalogue suit. Touche un titre pour l’écouter ; le cœur le garde dans ta bibliothèque, sinon il s’efface après quelques semaines.
      Un lien de playlist Spotify collé ici ouvre l’import.</p></div>`}

    ${isSpotifyLink(q) && html`<div class="notice ok"><${Icon} name="spotify" /><div>Lien Spotify reconnu.</div>
      <button class="btn btn-sm btn-primary" onClick=${() => navigate('/import-spotify?url=' + encodeURIComponent(q.trim()))}>Importer</button></div>`}

    ${lt.length > 0 && html`<section class="section" style=${{ paddingLeft: 0, paddingRight: 0 }}>
      <div class="section-head" style=${{ padding: '0 var(--gutter)' }}><h2 class="sec-title">Dans ta bibliothèque</h2></div>
      <${TrackList} tracks=${lt.slice(0, 6)} context=${{ type: 'search', name: 'Recherche' }} />
    </section>`}
    ${loc && loc.albums && loc.albums.length > 0 && html`<section class="section"><div class="rail">${loc.albums.map((a) => html`<${Tile} key=${'al' + a.id} href=${link('/album/' + a.id)} cover=${a.cover} title=${a.title} subtitle=${'Album · ' + a.artist} />`)}
      ${(loc.artists || []).map((a) => html`<${Tile} key=${'ar' + a.id} artist href=${link('/artiste/' + a.id)} cover=${a.image} round title=${a.name} subtitle="Artiste" />`)}</div></section>`}

    ${q.trim().length >= 2 && !isSpotifyLink(q) && html`<section class="section" style=${{ paddingLeft: 0, paddingRight: 0 }}>
      <div class="section-head" style=${{ padding: '0 var(--gutter)' }}><h2 class="sec-title">YouTube Music</h2>
        ${cat.loading && html`<span class="more">recherche…</span>`}</div>
      ${cat.error && html`<${ErrorNotice} error=${cat.error} />`}
      ${!data && cat.loading && html`<${Loader} text="Le Mac interroge le catalogue…" />`}
      ${data && data.needs_choice && html`<div class="notice warn"><${Icon} name="info" /><div>Plusieurs versions se ressemblent. Choisis la bonne : un appui la joue.</div><span></span></div>`}
      ${data && html`<${ArtistRail} artists=${data.artists} onOpen=${openArtist} />`}
      ${best && html`<div style=${{ padding: '0 var(--gutter) 12px' }}><${BestCard} c=${best} state=${states[best.video_id]} liked=${likedIds.has(best.video_id)} onPick=${pick} onLike=${like} reference=${data.reference} /></div>`}
      ${others.map((c) => html`<${CatalogRow} key=${c.video_id} c=${c} state=${states[c.video_id]} liked=${likedIds.has(c.video_id)} onPick=${pick} onLike=${like} />`)}
      ${data && !data.candidates.length && html`<p class="muted" style=${{ padding: '0 var(--gutter)' }}>Aucun résultat dans le catalogue pour « ${remote} ».</p>`}
    </section>`}
  `;
}
