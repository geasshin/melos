// Playlists à règles : une règle enregistrée, des titres recalculés à chaque ouverture.
// Liste (dans Bibliothèque › Playlists et sur #/regles), fiche, création, modification, suppression.
import { html, useState } from '../h.js';
import { Icon } from '../icons.js';
import { api } from '../api.js';
import { openSheet, toast, toastError, useStore } from '../store.js';
import { useApi, TopBar, Cover, Tile, TrackList, Loader, ErrorNotice, PlayButton, Empty, Band } from '../ui.js';
import * as player from '../player.js';
import { playerStore } from '../player.js';
import { link, navigate, back } from '../router.js';
import { fmtTotal, plural } from '../fmt.js';

const DECADES = [1950, 1960, 1970, 1980, 1990, 2000, 2010, 2020];

// Résumé lisible des règles, dans l’ordre du formulaire.
export function describeRules(rules, artistNames) {
  const r = rules || {};
  const out = [];
  if (r.artists && r.artists.length) {
    const names = artistNames ? r.artists.map((id) => artistNames[id]).filter(Boolean) : [];
    out.push(names.length && names.length === r.artists.length && names.length <= 3 ? names.join(', ') : plural(r.artists.length, 'artiste', 'artistes'));
  }
  if (r.liked) out.push('Likés seulement');
  if (r.decade) out.push(`Années ${r.decade}`);
  if (r.year_min && r.year_max) out.push(`De ${r.year_min} à ${r.year_max}`);
  else if (r.year_min) out.push(`Depuis ${r.year_min}`);
  else if (r.year_max) out.push(`Jusqu’en ${r.year_max}`);
  if (r.min_plays) out.push(`Au moins ${plural(r.min_plays, 'écoute', 'écoutes')}`);
  if (r.not_played_days !== undefined) out.push(`Pas écoutés depuis ${plural(r.not_played_days, 'jour', 'jours')}`);
  if (r.max_duration) out.push(`${Math.round(r.max_duration / 60)} min au plus`);
  return out.length ? out : ['Toute la bibliothèque'];
}

function RuleTags({ rules, artistNames }) {
  return html`<div class="rule-tags">${describeRules(rules, artistNames).map((t) => html`<span class="tag">${t}</span>`)}</div>`;
}

// ------------------------------------------------------------------ liste
function SmartGrid({ items }) {
  return html`<div class="grid">${items.map((p) => html`<${Tile} key=${p.id} href=${link('/regles/' + p.id)} title=${p.name} seed=${p.name}
    subtitle=${plural(p.track_count, 'titre', 'titres') + ' · ' + describeRules(p.rules)[0]} />`)}</div>`;
}

// Bloc ajouté sous les playlists de la bibliothèque.
export function SmartShelf() {
  const { data, error, reload } = useApi('/api/smart-playlists');
  const items = (data && data.items) || [];
  return html`<section class="section smart-shelf">
    <div class="section-head"><h2 class="sec-title">Playlists à règles</h2>
      <a class="btn btn-sm btn-secondary" href=${link('/regles/nouvelle')}><${Icon} name="plus" />Nouvelle</a></div>
    ${error && !data ? html`<${ErrorNotice} error=${error} retry=${reload} />`
      : items.length ? html`<${SmartGrid} items=${items} />`
      : data && html`<p class="muted small-text">Une règle (des artistes, une décennie, les likés, ce que tu n’as pas écouté depuis un mois…) et la playlist se remplit seule, même avec les titres ajoutés plus tard.</p>`}
  </section>`;
}

export function SmartListView() {
  const { data, error, loading, reload } = useApi('/api/smart-playlists');
  const head = html`<${TopBar} title="Playlists à règles" back>
    <a class="btn btn-sm btn-primary" href=${link('/regles/nouvelle')}><${Icon} name="plus" />Nouvelle</a></${TopBar}>`;
  if (loading && !data) return html`${head}<${Loader} />`;
  if (error && !data) return html`${head}<${ErrorNotice} error=${error} retry=${reload} />`;
  if (!data.items.length) {
    return html`${head}<${Empty} title="Aucune playlist à règles" text="Choisis des critères : la playlist se recalcule à chaque ouverture, avec les titres ajoutés depuis.">
      <a class="btn btn-primary" href=${link('/regles/nouvelle')}><${Icon} name="plus" />Créer une playlist à règles</a></${Empty}>`;
  }
  return html`${head}<div class="section"><${SmartGrid} items=${data.items} /></div>`;
}

// ------------------------------------------------------------------ fiche
function useArtistNames() {
  const { data } = useApi('/api/artists');
  const names = {};
  ((data && data.items) || []).forEach((a) => { names[a.id] = a.name; });
  return { names, artists: (data && data.items) || [], ready: !!data };
}

function confirmDelete(playlist) {
  openSheet('confirm', {
    title: 'Supprimer la playlist à règles ?',
    text: `« ${playlist.name} » disparaît. Les morceaux restent dans ta bibliothèque.`,
    confirmLabel: 'Supprimer',
    onConfirm: async () => {
      try { await api.del(`/api/smart-playlists/${playlist.id}`); toast('Playlist à règles supprimée'); navigate('/bibliotheque/playlists', { replace: true }); }
      catch (err) { toastError(err); }
    },
  });
}

export function SmartView({ params }) {
  const { data, error, loading, reload } = useApi(`/api/smart-playlists/${params.id}`);
  const { names } = useArtistNames();
  const ctx = useStore(playerStore, (s) => ({ c: s.context, playing: s.playing }));
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${TopBar} back /><${ErrorNotice} error=${error} retry=${reload} />`;
  const { playlist, tracks } = data;
  const context = { type: 'smart', id: playlist.id, name: playlist.name };
  const isThis = ctx.c && ctx.c.type === 'smart' && ctx.c.id === playlist.id;
  const duration = tracks.reduce((s, t) => s + (t.duration || 0), 0);
  const edit = () => navigate(`/regles/${playlist.id}/modifier`);
  const menu = () => openSheet('menu', { title: playlist.name, items: [
    { icon: 'queue', label: 'Ajouter à la file d’attente', onClick: () => player.addToQueue(tracks) },
    { icon: 'edit', label: 'Modifier les règles', onClick: edit },
    '-',
    { icon: 'trash', label: 'Supprimer la playlist…', danger: true, onClick: () => setTimeout(() => confirmDelete(playlist), 0) },
  ] });
  return html`
    <div class="hero">
      <${Cover} title=${playlist.name} seed=${playlist.name} eager />
      <div class="info">
        <div class="kind">Playlist à règles</div>
        <h1>${playlist.name}</h1>
        <${Band} seed=${playlist.name} />
        <div class="meta">${plural(tracks.length, 'titre', 'titres')}${duration ? ' · ' + fmtTotal(duration) : ''} · recalculée à chaque ouverture</div>
        <${RuleTags} rules=${playlist.rules} artistNames=${names} />
        <div class="actions">
          <${PlayButton} playing=${isThis && ctx.playing} label=${isThis && ctx.playing ? 'Pause' : 'Lire la playlist'}
            onClick=${() => (isThis ? player.toggle() : tracks.length && player.playList(tracks, 0, context))} />
          <button class="icon-btn" aria-label="Lecture aléatoire" onClick=${() => player.playShuffled(tracks, context)} disabled=${!tracks.length}><${Icon} name="shuffle" /></button>
          <button class="icon-btn" aria-label="Modifier les règles" onClick=${edit}><${Icon} name="edit" /></button>
          <button class="icon-btn" aria-label="Plus d’options" onClick=${menu}><${Icon} name="more" /></button>
        </div>
      </div>
    </div>
    ${tracks.length ? html`<${TrackList} tracks=${tracks} context=${context} />`
      : html`<${Empty} title="Aucun titre ne répond" text="Ces règles ne trouvent rien dans la bibliothèque pour l’instant. Assouplis-les, ou attends de nouveaux titres.">
        <button class="btn btn-secondary" onClick=${edit}><${Icon} name="edit" />Modifier les règles</button></${Empty}>`}
  `;
}

// ------------------------------------------------------------------ formulaire
const EMPTY = { name: '', artists: [], decade: '', year_min: '', year_max: '', liked: false, min_plays: '', not_played_days: '', max_duration: '' };

function fromRules(name, rules) {
  const r = rules || {};
  const str = (v) => (v === undefined || v === null ? '' : String(v));
  return {
    name: name || '',
    artists: r.artists || [],
    decade: str(r.decade),
    year_min: str(r.year_min),
    year_max: str(r.year_max),
    liked: !!r.liked,
    min_plays: str(r.min_plays),
    not_played_days: str(r.not_played_days),
    max_duration: r.max_duration ? String(Math.round(r.max_duration / 60)) : '',
  };
}

// Champs vides ignorés ; le serveur valide le reste et répond en français.
function toRules(f) {
  const rules = {};
  const int = (v) => { const n = parseInt(String(v).trim(), 10); return Number.isFinite(n) ? n : null; };
  if (f.artists.length) rules.artists = f.artists;
  if (int(f.decade) !== null) rules.decade = int(f.decade);
  if (int(f.year_min) !== null) rules.year_min = int(f.year_min);
  if (int(f.year_max) !== null) rules.year_max = int(f.year_max);
  if (f.liked) rules.liked = true;
  if (int(f.min_plays) !== null && int(f.min_plays) > 0) rules.min_plays = int(f.min_plays);
  if (int(f.not_played_days) !== null && int(f.not_played_days) > 0) rules.not_played_days = int(f.not_played_days);
  if (int(f.max_duration) !== null && int(f.max_duration) > 0) rules.max_duration = int(f.max_duration) * 60;
  return rules;
}

function NumField({ label, value, onInput, placeholder, min = 0, max }) {
  return html`<label class="field"><span>${label}</span>
    <input class="input num" type="number" inputmode="numeric" min=${min} max=${max} placeholder=${placeholder}
      value=${value} onInput=${(e) => onInput(e.target.value)} /></label>`;
}

function SmartForm({ initial, playlistId }) {
  const [f, setF] = useState(initial);
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const { artists, ready } = useArtistNames();
  const set = (k) => (v) => setF((s) => ({ ...s, [k]: v }));
  const toggle = (id) => setF((s) => ({ ...s, artists: s.artists.includes(id) ? s.artists.filter((x) => x !== id) : [...s.artists, id] }));
  const needle = q.trim().toLowerCase();
  const shown = artists.filter((a) => !needle || a.name.toLowerCase().includes(needle));
  const submit = async (e) => {
    e.preventDefault();
    if (busy || !f.name.trim()) return;
    setBusy(true); setError(null);
    const body = { name: f.name.trim(), rules: toRules(f) };
    try {
      const r = playlistId ? await api.patch(`/api/smart-playlists/${playlistId}`, body) : await api.post('/api/smart-playlists', body);
      toast(playlistId ? 'Règles enregistrées' : `Playlist créée : ${plural(r.playlist.track_count, 'titre', 'titres')}`);
      navigate('/regles/' + r.playlist.id, { replace: true });
    } catch (err) { setError(err); setBusy(false); }
  };
  return html`<form class="rule-form" onSubmit=${submit}>
    <label class="field"><span>Nom</span>
      <input class="input" value=${f.name} onInput=${(e) => set('name')(e.target.value)} maxlength="120" placeholder="Par exemple : Années 2000 oubliées" required /></label>

    <div class="rule-group">
      <h2 class="sec-title">Artistes</h2>
      <p class="hint">Aucun coché : tous les artistes. Le chiffre est leur nombre de titres.${f.artists.length ? ` ${plural(f.artists.length, 'artiste choisi', 'artistes choisis')}.` : ''}</p>
      <input class="input" type="search" placeholder="Filtrer les artistes" value=${q} onInput=${(e) => setQ(e.target.value)} aria-label="Filtrer les artistes" />
      <div class="pick-list">
        ${!ready && html`<p class="hint pick-empty">Chargement des artistes…</p>`}
        ${shown.map((a) => html`<label class=${'pick' + (f.artists.includes(a.id) ? ' on' : '')} key=${a.id}>
          <input type="checkbox" checked=${f.artists.includes(a.id)} onChange=${() => toggle(a.id)} />
          <span class="ellipsis">${a.name}</span><span class="pick-count">${a.track_count}</span></label>`)}
        ${ready && !shown.length && html`<p class="hint pick-empty">Aucun artiste ne correspond.</p>`}
      </div>
    </div>

    <div class="rule-group">
      <h2 class="sec-title">Époque</h2>
      <div class="rule-grid">
        <label class="field"><span>Décennie</span>
          <div class="select-wrap"><select class="input" value=${f.decade} onChange=${(e) => set('decade')(e.target.value)}>
            <option value="">Toutes</option>
            ${DECADES.map((d) => html`<option value=${String(d)}>Années ${d}</option>`)}
          </select><${Icon} name="chevron-down" /></div></label>
        <${NumField} label="Depuis l’année" value=${f.year_min} onInput=${set('year_min')} placeholder="Sans limite" max="9999" />
        <${NumField} label="Jusqu’à l’année" value=${f.year_max} onInput=${set('year_max')} placeholder="Sans limite" max="9999" />
      </div>
    </div>

    <div class="rule-group">
      <h2 class="sec-title">Écoute</h2>
      <div class="rule-switch">
        <div><div class="t">Likés seulement</div><div class="s">Garde uniquement les titres marqués d’un cœur.</div></div>
        <button type="button" class="switch" role="switch" aria-checked=${f.liked ? 'true' : 'false'} aria-label="Likés seulement"
          onClick=${() => set('liked')(!f.liked)}></button>
      </div>
      <div class="rule-grid">
        <${NumField} label="Écoutes, au moins" value=${f.min_plays} onInput=${set('min_plays')} placeholder="Sans limite" />
        <${NumField} label="Pas écoutés depuis (jours)" value=${f.not_played_days} onInput=${set('not_played_days')} placeholder="Sans limite" />
        <${NumField} label="Durée max. (minutes)" value=${f.max_duration} onInput=${set('max_duration')} placeholder="Sans limite" min="1" />
      </div>
    </div>

    <div class="rule-preview"><span class="label">Règles</span><${RuleTags} rules=${toRules(f)} /></div>
    ${error && html`<div class="notice error" role="alert"><${Icon} name="warning" /><div>${error.message}</div><span></span></div>`}
    <div class="form-actions">
      <button type="button" class="btn btn-secondary" onClick=${() => back(playlistId ? '/regles/' + playlistId : '/bibliotheque/playlists')}>Annuler</button>
      <button type="submit" class="btn btn-primary" disabled=${busy || !f.name.trim()}>${busy ? 'Enregistrement…' : playlistId ? 'Enregistrer' : 'Créer la playlist'}</button>
    </div>
  </form>`;
}

export function SmartEditView({ params }) {
  const id = params.id;
  const { data, error, loading, reload } = useApi(id ? `/api/smart-playlists/${id}` : null, { watchLibrary: false });
  const title = id ? 'Modifier les règles' : 'Nouvelle playlist à règles';
  const head = html`<${TopBar} title=${title} back />`;
  if (!id) return html`${head}<${SmartForm} initial=${EMPTY} />`;
  if (loading && !data) return html`${head}<${Loader} />`;
  if (error && !data) return html`${head}<${ErrorNotice} error=${error} retry=${reload} />`;
  return html`${head}<${SmartForm} key=${data.playlist.id} playlistId=${data.playlist.id} initial=${fromRules(data.playlist.name, data.playlist.rules)} />`;
}

