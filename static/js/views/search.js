// Recherche : la bibliothèque d’abord (instantané), puis le catalogue YouTube Music. Un appui télécharge et joue.
import { html, useState, useEffect, useRef } from '../h.js';
import { Icon } from '../icons.js';
import { api, qs } from '../api.js';
import { toast, toastError } from '../store.js';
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

function CatalogRow({ c, state, onPick, onQueueOnly }) {
  const nowId = useStore(playerStore, (s) => (s.queue[s.index] || {}).id);
  const busy = state && !['done', 'error', 'cancelled'].includes(state.status);
  const playing = c.in_library && nowId === c.in_library;
  return html`<div class=${'crow' + (busy ? ' busy' : '')} role="button" tabindex="0" onClick=${() => onPick(c)} onKeyDown=${(e) => { if (e.key === 'Enter') onPick(c); }}>
    <${Cover} src=${c.thumbnail} title=${c.album || c.title} seed=${c.album || c.artist} />
    <div style=${{ minWidth: 0 }}>
      <div class="t" style=${playing ? { color: 'var(--active)' } : null}>${c.title}</div>
      <div class="s">${(c.artists && c.artists.join(', ')) || c.artist}${c.album ? ' · ' + c.album : ''}</div>
      <${Tags} c=${c} />
    </div>
    <div class="state">
      <span class="num">${fmtTime(c.duration)}</span>
      ${busy ? html`<${Ring} value=${state.progress || 0} indeterminate=${!state.progress} />`
        : c.in_library ? html`<span class="icon-btn" aria-hidden="true" style=${{ color: 'var(--menthe)' }}><${Icon} name="check-circle" /></span>`
        : html`<button class="icon-btn" aria-label=${`Télécharger ${c.title} sans le lire`} onClick=${(e) => { e.stopPropagation(); onQueueOnly(c); }}><${Icon} name="download" /></button>`}
    </div>
  </div>`;
}

function BestCard({ c, state, onPick, reference }) {
  const busy = state && !['done', 'error', 'cancelled'].includes(state.status);
  return html`<div class="best">
    <${Cover} src=${c.thumbnail} title=${c.album || c.title} seed=${c.album || c.artist} eager />
    <div style=${{ minWidth: 0 }}>
      <div class="t">${c.title}</div>
      <div class="s">${(c.artists && c.artists.join(', ')) || c.artist}${c.album ? ' · ' + c.album : ''} · <span class="num">${fmtTime(c.duration)}</span></div>
      <${Tags} c=${c} />
      <div class="act">
        <button class="btn btn-primary" onClick=${() => onPick(c)} disabled=${busy}>
          ${busy ? html`<${Ring} value=${state.progress || 0} indeterminate=${!state.progress} size=${18} />Téléchargement…` : html`<${Icon} name="play" />${c.in_library ? 'Écouter' : 'Télécharger et écouter'}`}</button>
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

  const queueOnly = async (c) => {
    try {
      const { download } = await api.post('/api/downloads', { video_id: c.video_id, title: c.title, artist: c.artist, album: c.album, duration: c.duration, thumbnail: c.thumbnail_raw || null });
      setStates((s) => ({ ...s, [c.video_id]: { status: download.status, progress: download.progress } }));
      window.dispatchEvent(new Event('melos:downloads'));
      toast(`« ${c.title} » part en téléchargement`);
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
      Ta bibliothèque s’affiche dès la première lettre. Le catalogue YouTube Music suit : un appui télécharge le morceau en AAC sur le Mac et le joue aussitôt.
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
      ${data && data.needs_choice && html`<div class="notice warn"><${Icon} name="info" /><div>Plusieurs versions se ressemblent. Choisis la bonne : un appui la télécharge et la joue.</div><span></span></div>`}
      ${best && html`<div style=${{ padding: '0 var(--gutter) 12px' }}><${BestCard} c=${best} state=${states[best.video_id]} onPick=${pick} reference=${data.reference} /></div>`}
      ${others.map((c) => html`<${CatalogRow} key=${c.video_id} c=${c} state=${states[c.video_id]} onPick=${pick} onQueueOnly=${queueOnly} />`)}
      ${data && !data.candidates.length && html`<p class="muted" style=${{ padding: '0 var(--gutter)' }}>Aucun résultat dans le catalogue pour « ${remote} ».</p>`}
    </section>`}
  `;
}
