// Recherche : la bibliothèque d’abord (instantané), puis le catalogue. Un appui télécharge et joue.
import { html, useState, useEffect, useRef } from '../h.js';
import { Icon } from '../icons.js';
import { api, qs } from '../api.js';
import { toast, toastError, bumpLibrary } from '../store.js';
import { Cover, TrackList, TrackRow, Tile, Ring, Loader, ErrorNotice, BusyLabel, dropMouseFocus } from '../ui.js';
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

const candKey = (c) => c.video_id || (c.isrc ? `isrc:${c.isrc}` : null) || (c.deezer_id ? `dz:${c.deezer_id}` : `q:${c.title}|${c.artist}`);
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
      aria-label=${`Écouter ${c.title}`} onClick=${(e) => { dropMouseFocus(e); onPick(c); }} onKeyDown=${(e) => { if (e.key === 'Enter') onPick(c); }}>
    <div class="crow-art">
      <${Cover} src=${c.thumbnail} title=${c.album || c.title} seed=${c.album || c.artist} />
      ${busy ? html`<span class="crow-play"><${Ring} value=${state.progress || 0} indeterminate=${!state.progress} size=${22} /></span>`
        : html`<span class="crow-play" aria-hidden="true"><${Icon} name=${playing && now.playing ? 'pause' : 'play'} /></span>`}
    </div>
    <div class="txt">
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
    <span class="n">${a.name}</span><span class="k">Artiste</span></button>`)}</div>`;
}

// Avant toute saisie : les artistes récents en ronds, puis les dernières requêtes. Un appui sur un
// artiste ouvre sa fiche, sur une requête la relance ; la croix retire la requête, celle de l’en-tête
// efface tout l’historique.
function Recents({ data, onArtist, onQuery, onForget, onClear }) {
  const artists = (data && data.artists) || [];
  const queries = (data && data.queries) || [];
  if (!artists.length && !queries.length) return null;
  return html`<section class="section flush recents">
    <div class="section-head pad"><h2 class="sec-title">Récents</h2>
      <button type="button" class="icon-btn end" aria-label="Effacer tout l’historique" onClick=${onClear}><${Icon} name="close" /></button>
    </div>
    <${ArtistRail} artists=${artists.map((a) => ({ ...a, picture: a.image }))} onOpen=${onArtist} />
    ${queries.length > 0 && html`<ul class="recent-queries">${queries.map((r) => html`<li class="rq" key=${r.q}>
      <button type="button" class="rq-go" onClick=${() => onQuery(r.q)}><${Icon} name="clock" /><span class="ellipsis">${r.q}</span></button>
      <button type="button" class="icon-btn rq-x" aria-label=${`Retirer « ${r.q} »`} onClick=${() => onForget(r.q)}><${Icon} name="close" /></button>
    </li>`)}</ul>`}
  </section>`;
}

function BestCard({ c, state, liked, onPick, onLike, reference }) {
  const busy = state && !['done', 'error', 'cancelled'].includes(state.status);
  return html`<div class="best">
    <${Cover} src=${c.thumbnail} title=${c.album || c.title} seed=${c.album || c.artist} eager />
    <div class="txt">
      <div class="t">${c.title}</div>
      <div class="s">${(c.artists && c.artists.join(', ')) || c.artist}${c.album ? ' · ' + c.album : ''} · <span class="num">${fmtTime(c.duration)}</span></div>
      <${Tags} c=${c} />
      <div class="act">
        <button class="btn btn-primary" onClick=${() => onPick(c)} disabled=${busy}>
          ${busy ? html`<${Ring} value=${state.progress || 0} indeterminate=${!state.progress} size=${18} />` : html`<${Icon} name="play" />`}<${BusyLabel} busy=${busy} idle="Écouter" active="Préparation…" /></button>
        <${Heart} c=${c} liked=${liked} onLike=${onLike} />
      </div>
    </div>
  </div>`;
}

// Recherche par paroles : le serveur ne cherche qu’à partir de trois caractères, on ne l’interroge pas avant.
const LYRICS_MIN = 3;
const SHOWN = 6;
const NNBSP = '\u202f';

// Avant la phrase trouvée, on garde au plus ce contexte : la ligne tient sur deux lignes, et une phrase
// placée en fin de vers long tomberait sinon sous la coupe.
const LEAD = 28;

function trimLead(parts) {
  const first = parts.findIndex((p) => p.match);
  if (first < 0) return parts;
  const before = parts.slice(0, first).map((p) => p.text).join('');
  if (before.length <= LEAD) return parts;
  let tail = before.slice(-LEAD);
  const space = tail.indexOf(' ');
  if (space >= 0 && space < tail.length - 1) tail = tail.slice(space + 1);
  return [{ text: '…' + tail, match: false }, ...parts.slice(first)];
}

// La ligne de paroles, la phrase cherchée en valeur. `parts` vient du serveur (mêmes règles que l’index :
// accents et casse ignorés) ; joints, les morceaux redonnent la ligne.
function LyricLine({ item }) {
  const parts = trimLead(item.parts && item.parts.length ? item.parts : [{ text: item.line, match: false }]);
  return html`«${NNBSP}${parts.map((p) => (p.match ? html`<mark>${p.text}</mark>` : p.text))}${NNBSP}»`;
}

function isSpotifyLink(q) { return /open\.spotify\.com\/(intl-[a-z]+\/)?(playlist|album)\/|spotify:(playlist|album):/i.test(q); }

export function SearchView({ query }) {
  const [q, setQ] = useState((query && query.get('q')) || '');
  const local = useDebounced(q.trim(), 180);
  const remote = useDebounced(q.trim(), 450);
  const [loc, setLoc] = useState(null);
  const [lyr, setLyr] = useState(null);
  const [cat, setCat] = useState({ data: null, error: null, loading: false });
  const [states, setStates] = useState({});
  const [recents, setRecents] = useState(null);
  const inputRef = useRef(null);
  const idle = q.trim() === '';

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

  // Une phrase chantée se cherche toute seule : pas de bouton, la saisie suffit.
  useEffect(() => {
    if (local.length < LYRICS_MIN || isSpotifyLink(local)) { setLyr(null); return undefined; }
    const ctrl = new AbortController();
    api.get('/api/search/lyrics' + qs({ q: local }), { signal: ctrl.signal }).then(setLyr).catch(() => {});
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

  // L’historique se relit chaque fois que le champ redevient vide : c’est là qu’il s’affiche.
  useEffect(() => {
    if (!idle) return undefined;
    const ctrl = new AbortController();
    api.get('/api/search/history', { signal: ctrl.signal }).then(setRecents).catch(() => {});
    return () => ctrl.abort();
  }, [idle]);

  // Une requête entre dans l’historique quand on la valide, qu’on touche un de ses résultats, ou
  // qu’on quitte la page après que le catalogue a répondu : la frappe seule n’écrit rien.
  const committed = useRef('');
  const remember = (text) => {
    const t = (text || '').trim();
    if (t.length < 2 || isSpotifyLink(t) || committed.current === t) return;
    committed.current = t;
    api.post('/api/search/history', { q: t }).then(setRecents).catch(() => {});
  };
  const rememberArtist = (id) => { api.post('/api/search/history', { artist_id: id }).catch(() => {}); };
  const latest = useRef({ q: '', answered: false });
  latest.current = { q: q.trim(), answered: !!cat.data && remote === q.trim() };
  useEffect(() => () => { if (latest.current.answered) remember(latest.current.q); }, []);
  const onResultClick = (e) => {
    if (idle || e.target.closest('.searchbox')) return;
    remember(q);
    const a = e.target.closest('a[href^="#/artiste/"]');
    const id = a && parseInt(a.getAttribute('href').slice('#/artiste/'.length), 10);
    if (id) rememberArtist(id);
  };
  const relaunch = (text) => { committed.current = ''; setQ(text); remember(text); };
  const forget = (text) => {
    setRecents((r) => r && { ...r, queries: r.queries.filter((x) => x.q !== text) });
    if (committed.current === text) committed.current = '';
    api.del('/api/search/history' + qs({ q: text })).then(setRecents).catch(toastError);
  };
  const clearHistory = () => {
    setRecents({ artists: [], queries: [] });
    committed.current = '';
    api.del('/api/search/history').then(setRecents).catch(toastError);
  };
  const openRecent = (a) => { rememberArtist(a.id); navigate('/artiste/' + a.id); };

  const update = (key) => (d) => setStates((s) => ({ ...s, [key]: { status: d.status, progress: d.progress } }));

  const pick = async (c) => {
    if (c.in_library) {
      try {
        const { track } = await api.get(`/api/tracks/${c.in_library}`);
        player.playTrack(track, { type: 'search', name: 'Recherche' });
      } catch (err) { toastError(err); }
      return;
    }
    const key = candKey(c);
    if (states[key] && !['done', 'error'].includes(states[key].status)) return;
    setStates((s) => ({ ...s, [key]: { status: 'queued', progress: 0 } }));
    try {
      const d = await player.downloadAndPlay(c, { onUpdate: update(key) });
      if (d && d.track_id) {
        setCat((s) => s.data ? { ...s, data: { ...s.data, candidates: s.data.candidates.map((x) => candKey(x) === key ? { ...x, in_library: d.track_id } : x),
          best: s.data.best && candKey(s.data.best) === key ? { ...s.data.best, in_library: d.track_id } : s.data.best } } : s);
      }
    } catch { setStates((s) => ({ ...s, [key]: { status: 'error' } })); }
  };

  const [likedIds, setLikedIds] = useState(() => new Set());
  const like = async (c) => {
    const key = candKey(c);
    setLikedIds((prev) => new Set(prev).add(key));
    try {
      if (c.in_library) {
        await api.post(`/api/tracks/${c.in_library}/like`, { liked: true });
        bumpLibrary();
      } else {
        const body = c.video_id
          ? { video_id: c.video_id, title: c.title, artist: c.artist, album: c.album, duration: c.duration, thumbnail: c.thumbnail_raw || null, like: true }
          : { query: `${c.title} ${c.artist}`, title: c.title, artist: c.artist, album: c.album, duration: c.duration, isrc: c.isrc || null, thumbnail: c.thumbnail_raw || null, like: true };
        const { download } = await api.post('/api/downloads', body);
        setStates((s) => ({ ...s, [key]: { status: download.status, progress: download.progress } }));
        window.dispatchEvent(new Event('melos:downloads'));
      }
      toast(`« ${c.title} » rejoint ta bibliothèque`);
    } catch (err) {
      setLikedIds((prev) => { const next = new Set(prev); next.delete(key); return next; });
      toastError(err);
    }
  };

  const openArtist = async (a) => {
    try {
      const id = a.library_artist_id || (await api.post('/api/artists/open', { deezer_id: a.deezer_id, name: a.name, picture: a.picture_raw || a.picture })).artist_id;
      rememberArtist(id);
      navigate('/artiste/' + id);
    } catch (err) { toastError(err); }
  };

  const lt = loc && loc.tracks || [];
  // Un titre déjà montré dans la bibliothèque ne revient pas sous « Dans les paroles » : la section ne
  // parle que si une phrase mène à un titre que la recherche de titres n’a pas trouvé.
  const shown = new Set(lt.slice(0, SHOWN).map((t) => t.id));
  const lyricHits = q.trim().length >= LYRICS_MIN ? (lyr && lyr.items || []).filter((it) => !shown.has(it.track.id)).slice(0, SHOWN) : [];
  const lyricTracks = lyricHits.map((it) => it.track);
  const data = cat.data;
  // Une réponse ne vaut que pour la requête qui l’a demandée : pendant la frappe, les lignes de la
  // requête précédente restent affichées, mais ni l’avertissement ni l’état vide ne parlent pour elle.
  const settled = !!data && data.query === remote;
  const best = data && data.best && !data.needs_choice ? data.best : null;
  const others = data ? data.candidates.filter((c) => !best || candKey(c) !== candKey(best)) : [];

  return html`<div class="search-col" onClickCapture=${onResultClick}>
    <header class="topbar"><h1 class="page-title">Recherche</h1></header>
    <div class="section search-row">
      <form class="searchbox" role="search" onSubmit=${(e) => { e.preventDefault(); remember(q); inputRef.current && inputRef.current.blur(); }}>
        <${Icon} name="search" />
        <input ref=${inputRef} class="input" type="search" placeholder="Titre, artiste, album…" value=${q} onInput=${(e) => setQ(e.target.value)}
          enterkeyhint="search" autocomplete="off" autocorrect="off" autocapitalize="none" spellcheck=${false} aria-label="Rechercher" />
        ${q && html`<button type="button" class="icon-btn clear" aria-label="Effacer" onClick=${() => { setQ(''); inputRef.current && inputRef.current.focus(); }}><${Icon} name="close" /></button>`}
      </form>
    </div>

    ${idle && html`<${Recents} data=${recents} onArtist=${openRecent} onQuery=${relaunch} onForget=${forget} onClear=${clearHistory} />`}

    ${isSpotifyLink(q) && html`<div class="notice ok"><${Icon} name="spotify" /><div>Lien Spotify reconnu.</div>
      <button class="btn btn-sm btn-primary" onClick=${() => navigate('/import-spotify?url=' + encodeURIComponent(q.trim()))}>Importer</button></div>`}

    ${lt.length > 0 && html`<section class="section flush">
      <div class="section-head pad"><h2 class="sec-title">Dans ta bibliothèque</h2></div>
      <${TrackList} tracks=${lt.slice(0, SHOWN)} context=${{ type: 'search', name: 'Recherche' }} />
    </section>`}
    ${loc && loc.albums && loc.albums.length > 0 && html`<section class="section"><div class="rail">${loc.albums.map((a) => html`<${Tile} key=${'al' + a.id} href=${link('/album/' + a.id)} cover=${a.cover} title=${a.title} subtitle=${'Album · ' + a.artist} />`)}
      ${(loc.artists || []).map((a) => html`<${Tile} key=${'ar' + a.id} artist href=${link('/artiste/' + a.id)} cover=${a.image} round title=${a.name} subtitle="Artiste" />`)}</div></section>`}

    ${lyricHits.length > 0 && html`<section class="section flush lyric-hits">
      <div class="section-head pad"><h2 class="sec-title">Dans les paroles</h2></div>
      <div class="tracks">${lyricHits.map((it, i) => html`<${TrackRow} key=${'ly' + it.track.id} track=${it.track} list=${lyricTracks} index=${i}
        context=${{ type: 'search', name: 'Recherche' }} note=${html`<${LyricLine} item=${it} />`} />`)}</div>
    </section>`}

    ${q.trim().length >= 2 && !isSpotifyLink(q) && html`<section class="section flush">
      <div class="section-head pad"><h2 class="sec-title">Catalogue</h2>
        ${cat.loading && html`<span class="more">recherche…</span>`}</div>
      ${cat.error && html`<${ErrorNotice} error=${cat.error} />`}
      ${!data && cat.loading && html`<${Loader} text="Le Mac interroge le catalogue…" />`}
      ${settled && data.needs_choice && data.candidates.length > 1 && html`<div class="notice warn"><${Icon} name="info" /><div>Plusieurs versions se ressemblent. Choisis la bonne : un appui la joue.</div><span></span></div>`}
      ${data && html`<${ArtistRail} artists=${data.artists} onOpen=${openArtist} />`}
      ${best && html`<div class="best-row"><${BestCard} c=${best} state=${states[candKey(best)]} liked=${likedIds.has(candKey(best))} onPick=${pick} onLike=${like} reference=${data.reference} /></div>`}
      ${others.map((c) => html`<${CatalogRow} key=${candKey(c)} c=${c} state=${states[candKey(c)]} liked=${likedIds.has(candKey(c))} onPick=${pick} onLike=${like} />`)}
      ${settled && !data.candidates.length && html`<p class="muted pad">Aucun résultat dans le catalogue pour « ${remote} ».</p>`}
    </section>`}
  </div>`;
}
