// Import Spotify : coller un lien (page publique ou API) ou déposer un CSV, cocher, télécharger par la même recherche.
import { html, useState, useEffect, useRef } from '../h.js';
import { Icon } from '../icons.js';
import { api } from '../api.js';
import { toast, toastError } from '../store.js';
import { Cover, Loader } from '../ui.js';
import { navigate } from '../router.js';
import { fmtTime, plural } from '../fmt.js';

const SOURCE = { embed: 'Lien public', api: 'API Spotify', csv: 'Fichier CSV' };

function Preview({ data, onReset }) {
  const [sel, setSel] = useState(() => new Set(data.items.filter((i) => !i.in_library).map((i) => i.index)));
  const [name, setName] = useState(data.name || 'Import Spotify');
  const [busy, setBusy] = useState(false);
  const all = data.items.filter((i) => !i.in_library);
  const toggle = (idx) => setSel((s) => { const n = new Set(s); if (n.has(idx)) n.delete(idx); else n.add(idx); return n; });
  const allOn = sel.size === all.length;
  const owned = data.items.length - all.length;
  const submit = async () => {
    setBusy(true);
    const chosen = data.items.filter((i) => sel.has(i.index) || i.in_library);
    try {
      const res = await api.post('/api/downloads/batch', {
        source: 'spotify', playlist_name: name.trim() || 'Import Spotify',
        items: chosen.map((i) => ({ title: i.title, artist: i.artist, album: i.album, duration: i.duration, isrc: i.isrc })),
      });
      window.dispatchEvent(new Event('melos:downloads'));
      toast(`${plural(res.queued, 'titre', 'titres')} en téléchargement${res.already_in_library ? `, ${res.already_in_library} déjà là` : ''}`);
      navigate('/playlist/' + res.playlist_id);
    } catch (err) { toastError(err); setBusy(false); }
  };
  return html`
    <div class="hero" style=${{ paddingBottom: '12px' }}>
      <${Cover} src=${data.cover} title=${data.name} eager />
      <div class="info">
        <div class="kind">${SOURCE[data.source] || 'Import'}${data.owner ? ' · ' + data.owner : ''}</div>
        <h1>${data.name || 'Playlist'}</h1>
        <div class="meta">${plural(data.items.length, 'titre lu', 'titres lus')}${data.total && data.total > data.items.length ? ` sur ${data.total}` : ''}${owned ? ` · ${owned} déjà dans ta bibliothèque` : ''}</div>
      </div>
    </div>
    ${(data.notes || []).map((n) => html`<div class="notice warn"><${Icon} name="info" /><div>${n}</div><span></span></div>`)}
    ${data.truncated && !(data.notes || []).length && html`<div class="notice warn"><${Icon} name="info" /><div>La page publique de Spotify s’arrête à 100 titres. Pour la suite, exporte la playlist en CSV (Exportify) ou ajoute des identifiants API dans les réglages.</div><span></span></div>`}
    <div class="section" style=${{ display: 'grid', gap: '8px', marginBottom: '12px' }}>
      <label class="field"><span class="label">Nom de la playlist dans Melos</span>
        <input class="input" value=${name} onInput=${(e) => setName(e.target.value)} maxlength="120" /></label>
      <div style=${{ display: 'flex', gap: '8px', alignItems: 'center' }}>
        <button class="btn btn-sm btn-ghost" onClick=${() => setSel(allOn ? new Set() : new Set(all.map((i) => i.index)))}>${allOn ? 'Tout décocher' : 'Tout cocher'}</button>
        <button class="btn btn-sm btn-secondary" onClick=${onReset}>Autre playlist</button>
      </div>
    </div>
    <div role="list">${data.items.map((it) => {
      const on = it.in_library || sel.has(it.index);
      return html`<div class=${'pick' + (it.in_library ? ' owned' : '')} role="listitem" onClick=${() => !it.in_library && toggle(it.index)}>
        <span class="check" role="checkbox" aria-checked=${on ? 'true' : 'false'} aria-disabled=${it.in_library ? 'true' : 'false'} tabindex="0"
          onKeyDown=${(e) => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); if (!it.in_library) toggle(it.index); } }}><${Icon} name="check" /></span>
        <${Cover} title=${it.album || it.title} seed=${it.album || it.artist} />
        <div style=${{ minWidth: 0 }}><div class="t">${it.title}</div><div class="s">${it.artist}${it.album ? ' · ' + it.album : ''}${it.in_library ? ' · déjà là' : ''}</div></div>
        <span class="muted num" style=${{ fontSize: '12.5px' }}>${it.duration ? fmtTime(it.duration) : ''}</span>
      </div>`;
    })}</div>
    <div class="stickybar"><span>${plural(sel.size, 'titre choisi', 'titres choisis')}</span>
      <button class="btn btn-sm btn-primary" disabled=${busy || (!sel.size && !owned)} onClick=${submit}><${Icon} name="download" />${busy ? 'Envoi…' : 'Importer'}</button></div>
  `;
}

export function SpotifyView({ query }) {
  const [url, setUrl] = useState((query && query.get('url')) || '');
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const fileRef = useRef(null);
  const read = async (u) => {
    setBusy(true);
    try { setData(await api.post('/api/spotify/parse', { url: u })); } catch (err) { toastError(err); }
    setBusy(false);
  };
  useEffect(() => { if (query && query.get('url')) read(query.get('url')); }, []);
  const onFile = async (e) => {
    const f = e.target.files && e.target.files[0];
    if (!f) return;
    setBusy(true);
    try {
      const text = await f.text();
      setData(await api.post('/api/spotify/csv', { csv: text, name: f.name.replace(/\.csv$/i, '') }));
    } catch (err) { toastError(err); }
    setBusy(false);
    e.target.value = '';
  };
  return html`
    <header class="topbar">
      <button class="icon-btn back hide-desktop" aria-label="Retour" onClick=${() => history.back()}><${Icon} name="chevron-left" /></button>
      <h1 class="page-title" style=${{ flex: 1 }}>Importer de Spotify</h1>
    </header>
    ${busy && !data && html`<${Loader} text="Lecture de la playlist…" />`}
    ${data ? html`<${Preview} data=${data} onReset=${() => { setData(null); setUrl(''); }} />` : html`
      <div class="section" style=${{ display: 'grid', gap: '16px', maxWidth: '640px' }}>
        <p class="muted" style=${{ lineHeight: 1.5 }}>Chaque titre passe par la même recherche YouTube Music que le reste, puis arrive dans une playlist du même nom.</p>
        <form style=${{ display: 'grid', gap: '10px' }} onSubmit=${(e) => { e.preventDefault(); if (url.trim()) read(url.trim()); }}>
          <label class="field"><span class="label">Lien de la playlist</span>
            <input class="input" value=${url} onInput=${(e) => setUrl(e.target.value)} placeholder="https://open.spotify.com/playlist/…" inputmode="url"
              autocapitalize="none" autocorrect="off" spellcheck=${false} /></label>
          <div><button class="btn btn-primary" type="submit" disabled=${!url.trim() || busy}><${Icon} name="link" />Lire la playlist</button></div>
        </form>
        <div class="list" style=${{ margin: 0 }}><div class="li">
          <div><div class="t">Ou un fichier CSV</div><div class="s">Un export Exportify, TuneMyMusic ou Soundiiz : titre, artiste, album, ISRC. Marche sans aucun compte, pour une playlist de toute taille.</div></div>
          <div><input ref=${fileRef} type="file" accept=".csv,text/csv" style=${{ display: 'none' }} onChange=${onFile} />
            <button class="btn btn-sm btn-secondary" onClick=${() => fileRef.current && fileRef.current.click()}><${Icon} name="file" />Choisir</button></div>
        </div></div>
      </div>`}
  `;
}
