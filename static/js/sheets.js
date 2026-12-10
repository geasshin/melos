// Feuilles : petites fenêtres (feuille du bas sur iPhone, fenêtre centrée sur Mac) et menus ⋯.
// Un menu ⋯ ne bloque rien (H7) : il s’ouvre collé à ce qui l’a appelé, sans voile, et la feuille ne
// sert plus de repli qu’à un menu ouvert sans geste (rien à quoi s’accrocher).
import { html, useState, useEffect, useLayoutEffect, useRef } from './h.js';
import { Icon } from './icons.js';
import { ui, useStore, bumpLibrary, closeSheet, openSheet, toast, toastError } from './store.js';
import { api } from './api.js';
import { Artwork, Cover, useApi, BusyLabel } from './ui.js';
import { playerStore } from './player.js';
import * as player from './player.js';
import * as actions from './actions.js';
import { navigate } from './router.js';
import { LyricsBody, showLyrics, panelStore, addToPanelPlaylist, isWide } from './panel.js';
import { keepTrackItem } from './offline.js';
import { arrange, groupOf } from './menu-order.js';

const FOCUSABLE = 'button:not([disabled]), a[href], input:not([disabled]), select, textarea, [tabindex]:not([tabindex="-1"])';

function Shell({ children, label }) {
  const ref = useRef(null);
  useEffect(() => {
    const prev = document.activeElement;
    const box = ref.current;
    // Le clavier reste dans la feuille : Tab boucle sur ses commandes, Échap la ferme.
    const onKey = (e) => {
      if (e.key === 'Escape') { closeSheet(); return; }
      if (e.key !== 'Tab' || !box) return;
      const items = [...box.querySelectorAll(FOCUSABLE)].filter((el) => el.offsetParent !== null);
      if (!items.length) { e.preventDefault(); box.focus(); return; }
      const first = items[0]; const last = items[items.length - 1];
      const inside = box.contains(document.activeElement);
      if (e.shiftKey && (document.activeElement === first || !inside || document.activeElement === box)) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && (document.activeElement === last || !inside)) { e.preventDefault(); first.focus(); }
    };
    window.addEventListener('keydown', onKey);
    // Un champ reçoit le focus pour qu’on écrive tout de suite ; sinon c’est la feuille elle-même,
    // pas son premier bouton, qui s’allumerait d’un anneau sans qu’on l’ait choisi.
    if (box && window.matchMedia('(pointer: fine)').matches) {
      const field = box.querySelector('input:not([disabled]), textarea');
      (field || box).focus({ preventScroll: true });
    }
    return () => { window.removeEventListener('keydown', onKey); if (prev && prev.focus) prev.focus(); };
  }, []);
  return html`<div class="scrim" onClick=${closeSheet}></div>
    <div class="sheet" role="dialog" aria-modal="true" aria-label=${label} tabindex="-1" ref=${ref}><div class="grab"></div>${children}</div>`;
}

// ------------------------------------------------------------------ menu ancré (H7)
// Collé à son bouton, centré sur lui, en dessous s’il y a la place et sinon au-dessus ; décalé pour
// rester dans la fenêtre. Un clic droit l’ouvre à partir du pointeur, comme un menu du Mac. Trop haut
// pour la place disponible, il défile dans sa propre boîte plutôt que de déborder.
const EDGE = 8;
const GAP = 6;

function place(box, anchor) {
  const vw = document.documentElement.clientWidth;
  const vh = window.innerHeight;
  const point = anchor.x !== undefined;
  const live = !point && anchor.el && anchor.el.isConnected ? anchor.el.getBoundingClientRect() : null;
  const r = point ? { left: anchor.x, right: anchor.x, top: anchor.y, bottom: anchor.y } : (live || anchor.rect);
  box.style.maxHeight = '';
  const w = box.offsetWidth;
  const h = box.offsetHeight;
  const below = vh - EDGE - (r.bottom + GAP);
  const above = r.top - GAP - EDGE;
  const down = h <= below || (h > above && below >= above);
  const room = Math.max(0, down ? below : above);
  if (h > room) box.style.maxHeight = `${room}px`;
  const height = Math.min(h, room);
  const want = point ? r.left : (r.left + r.right) / 2 - w / 2;
  const left = Math.max(EDGE, Math.min(vw - EDGE - w, want));
  box.style.left = `${Math.round(left)}px`;
  box.style.top = `${Math.round(down ? r.bottom + GAP : r.top - GAP - height)}px`;
  box.style.transformOrigin = `${Math.round((point ? r.left : (r.left + r.right) / 2) - left)}px ${down ? 'top' : 'bottom'}`;
  box.dataset.side = down ? 'below' : 'above';
}

// Le clic qui ferme un menu ne fait rien d’autre : toucher à côté ne lance pas la ligne touchée.
let swallowUntil = 0;
window.addEventListener('click', (e) => {
  if (Date.now() > swallowUntil) return;
  swallowUntil = 0;
  e.preventDefault();
  e.stopPropagation();
}, true);

const ITEMS = '.menu button:not([disabled]), .menu a[href]';

function Popover({ anchor, label, children }) {
  const ref = useRef(null);
  useLayoutEffect(() => {
    const box = ref.current;
    if (!box) return undefined;
    place(box, anchor);
    const opener = anchor.el && anchor.el.isConnected ? anchor.el : null;
    const row = opener && opener.closest('.trow');
    if (opener && opener.hasAttribute('aria-haspopup')) opener.setAttribute('aria-expanded', 'true');
    if (row) row.classList.add('menu-open');
    // Au clavier, le focus va sur la première entrée ; à la souris, sur le menu lui-même (sans anneau).
    let restore = anchor.keyboard;
    const items = () => [...box.querySelectorAll(ITEMS)];
    if (anchor.keyboard) { const first = items()[0]; if (first) first.focus({ preventScroll: true }); }
    else if (window.matchMedia('(pointer: fine)').matches) box.focus({ preventScroll: true });

    const close = () => closeSheet();
    const onKey = (e) => {
      const list = items();
      const i = list.indexOf(document.activeElement);
      const step = (to) => { e.preventDefault(); e.stopPropagation(); if (list.length) list[(to + list.length) % list.length].focus(); };
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); restore = true; close(); return; }
      if (e.key === 'ArrowDown') { step(i < 0 ? 0 : i + 1); return; }
      if (e.key === 'ArrowUp') { step(i < 0 ? -1 : i - 1); return; }
      if (e.key === 'Home') { step(0); return; }
      if (e.key === 'End') { step(-1); return; }
      if (e.key === 'Tab') { step(i < 0 ? (e.shiftKey ? -1 : 0) : i + (e.shiftKey ? -1 : 1)); return; }
      // Espace et Entrée activent l’entrée qui a le focus : ni la lecture ni un raccourci de la page.
      if (box.contains(document.activeElement)) e.stopPropagation();
    };
    const onDown = (e) => {
      if (e.target instanceof Node && box.contains(e.target)) return;
      close();
      if (e.button === 0) swallowUntil = Date.now() + 700;
    };
    // Le menu ne suit pas son bouton : un défilement ou une fenêtre redimensionnée le ferment.
    const onScroll = (e) => { if (!(e.target instanceof Node && box.contains(e.target))) close(); };
    window.addEventListener('keydown', onKey, true);
    window.addEventListener('pointerdown', onDown, true);
    window.addEventListener('scroll', onScroll, true);
    window.addEventListener('resize', close);
    return () => {
      window.removeEventListener('keydown', onKey, true);
      window.removeEventListener('pointerdown', onDown, true);
      window.removeEventListener('scroll', onScroll, true);
      window.removeEventListener('resize', close);
      if (opener && opener.hasAttribute('aria-haspopup')) opener.setAttribute('aria-expanded', 'false');
      if (row) row.classList.remove('menu-open');
      if (restore && opener && opener.isConnected) opener.focus({ preventScroll: true });
    };
  }, [anchor]);
  return html`<div class="pop" role="dialog" aria-label=${label} tabindex="-1" ref=${ref}>${children}</div>`;
}

// Un menu ⋯ : ancré s’il sait d’où il vient, en feuille sinon.
function Frame({ anchor, label, children }) {
  return anchor
    ? html`<${Popover} anchor=${anchor} label=${label}>${children}</${Popover}>`
    : html`<${Shell} label=${label}>${children}</${Shell}>`;
}

// Le clic droit ouvre le menu de ce qu’on vise (H7), jamais celui du système : une ligne de titre a le
// sien (ui.js, album.js), un lien d’album ou de playlist le choix du panneau (panel.js). Sinon, une
// zone qui porte un seul ⋯ (en-tête d’album, de playlist, d’artiste ; barre de lecture ; mini-lecteur)
// ouvre ce ⋯-là, à partir du pointeur. Seuls les champs de saisie gardent le menu du système (coller).
const MENU_TRIGGER = '[aria-haspopup="menu"]';
const MENU_ZONES = '.trow, .hero, .mini, .bar, .np';
document.addEventListener('contextmenu', (e) => {
  if (e.defaultPrevented || !(e.target instanceof Element)) return;
  const t = e.target;
  if (t.closest('input, textarea, select, [contenteditable]')) return;
  e.preventDefault();
  const zone = !t.closest('.pop') && t.closest(MENU_ZONES);
  if (!zone) return;
  const found = [...zone.querySelectorAll(MENU_TRIGGER)].filter((b) => b.offsetParent !== null && !b.disabled);
  if (found.length === 1) found[0].click();
});

function Head({ track }) {
  return html`<div class="sheet-head"><${Cover} src=${track.cover} title=${track.album || track.title} seed=${track.album || track.artist} />
    <div class="txt"><div class="t ellipsis">${track.title}</div><div class="s ellipsis">${track.artist_credit || track.artist}${track.album ? ' · ' + track.album : ''}</div></div></div>`;
}

function Item({ icon, label, onClick, danger = false, href, group, role }) {
  const run = (e) => { if (!href) e.preventDefault(); closeSheet(); if (onClick) onClick(); };
  const g = groupOf({ group, danger }) || null;
  return href
    ? html`<a href=${href} role=${role} data-group=${g} onClick=${run}><${Icon} name=${icon} /><span>${label}</span></a>`
    : html`<button class=${danger ? 'danger' : ''} role=${role} data-group=${g} onClick=${run}><${Icon} name=${icon} /><span>${label}</span></button>`;
}

// Le corps de tout menu ⋯ : les entrées rangées par la règle de menu-order.js, un trait entre familles.
function MenuItems({ items }) {
  return html`<div class="menu" role="menu">${arrange(items).map((it) => (it === '-'
    ? html`<div class="sep" role="separator"></div>` : html`<${Item} ...${it} role="menuitem" />`))}</div>`;
}

function TrackMenu({ track, playlistId, playlistEditable, queueIndex, anchor, context }) {
  const keepItem = keepTrackItem(track);
  // La playlist ouverte dans le panneau du Mac : le repli au clavier du glisser-déposer.
  const target = useStore(panelStore, (st) => st.target);
  const toPanel = target && track.id && target.id !== playlistId ? target : null;
  const inQueue = queueIndex !== undefined;
  // Ouvert depuis la page de l'album du titre : « Aller à l'album » n'emmènerait nulle part.
  const onItsAlbum = !!(context && context.type === 'album' && context.id && context.id === track.album_id);
  // Ancré, le menu n’a pas d’en-tête : la ligne ou le lecteur qui l’a ouvert reste visible à côté.
  return html`<${Frame} anchor=${anchor} label=${`Options pour ${track.title}`}>
    ${!anchor && html`<${Head} track=${track} />`}
    <${MenuItems} items=${[
      !inQueue && { group: 'play', icon: 'play-next', label: 'Lire ensuite', onClick: () => player.addNext(track) },
      !inQueue && { group: 'play', icon: 'queue', label: 'Ajouter à la file d’attente', onClick: () => player.addToQueue(track) },
      inQueue && { group: 'play', icon: 'close', label: 'Retirer de la file d’attente', onClick: () => player.removeAt(queueIndex) },
      { group: 'play', icon: 'list-plus', label: 'Ajouter à une playlist…', onClick: () => setTimeout(() => openSheet('add-to-playlist', { tracks: [track] }), 0) },
      toPanel && { group: 'play', icon: 'plus', label: `Ajouter à « ${toPanel.name} »`, onClick: () => addToPanelPlaylist(track.id) },
      keepItem,
      track.artist_id && { group: 'go', icon: 'user', label: 'Aller à l’artiste', onClick: () => navigate('/artiste/' + track.artist_id) },
      track.album_id && !onItsAlbum && { group: 'go', icon: 'disc', label: 'Aller à l’album', onClick: () => navigate('/album/' + track.album_id) },
      // Sur Mac, les paroles s’ouvrent dans le panneau : l’entrée porte le nom du geste commun aux
      // cartes (accueil du 10 décembre 2026) ; sur iPhone, elles s’ouvrent en feuille.
      track.id && { group: 'go', icon: 'lyrics', label: isWide() ? 'Ouvrir dans le panneau' : 'Paroles', onClick: () => setTimeout(() => showLyrics(track), 0) },
      track.id && { group: 'edit', icon: 'edit', label: 'Corriger les informations', onClick: () => setTimeout(() => openSheet('edit-track', { track }), 0) },
      track.id && { group: 'edit', icon: track.muted ? 'eye' : 'eye-off', label: track.muted ? 'Ne plus masquer ce titre' : 'Masquer ce titre', onClick: () => actions.setMuted(track, !track.muted) },
      { group: 'edit', icon: track.liked ? 'heart-fill' : 'heart', label: track.liked ? 'Retirer de la bibliothèque' : 'Liker', onClick: () => actions.setLike(track, !track.liked) },
      playlistId && playlistEditable && { group: 'edit', icon: 'close', label: 'Retirer de cette playlist', onClick: () => actions.removeFromPlaylist(playlistId, track) },
      { group: 'danger', icon: 'trash', label: 'Supprimer de la bibliothèque…', danger: true, onClick: () => setTimeout(() => openSheet('delete-track', { track }), 0) },
    ]} />
  </${Frame}>`;
}

// Feuille des paroles (iPhone) : le même corps que le panneau du Mac.
function Lyrics({ track }) {
  return html`<${Shell} label=${`Paroles de ${track.title}`}>
    <${Head} track=${track} />
    <h2>Paroles</h2>
    <div class="body"><${LyricsBody} track=${track} /></div>
  </${Shell}>`;
}

function Sleep() {
  const sleep = useStore(playerStore, (s) => s.sleep);
  const minutes = sleep.mode === 'timer' ? Math.max(0, Math.ceil((sleep.endsAt - Date.now()) / 60000)) : 0;
  const pick = (m) => { player.setSleep(m); closeSheet(); };
  return html`<${Shell} label="Minuteur de sommeil">
    <h2>Minuteur de sommeil</h2>
    <div class="body">
      <p class="small">${sleep.mode === 'off' ? 'Choisis quand la lecture doit s’arrêter.'
        : sleep.mode === 'track' ? 'La lecture s’arrêtera à la fin de ce morceau.'
        : `La lecture s’arrêtera dans ${minutes} minute${minutes > 1 ? 's' : ''}.`}</p>
      <div class="sleep-grid">
        ${[15, 30, 45, 60].map((m) => {
          const on = sleep.mode === 'timer' && sleep.minutes === m;
          return html`<button class=${'btn ' + (on ? 'btn-primary' : 'btn-secondary')} aria-pressed=${on ? 'true' : 'false'} key=${m} onClick=${() => pick(m)}>${m} min</button>`;
        })}
        <button class=${'btn ' + (sleep.mode === 'track' ? 'btn-primary' : 'btn-secondary')} aria-pressed=${sleep.mode === 'track' ? 'true' : 'false'}
          onClick=${() => { player.setSleepTrack(); closeSheet(); }}>Fin du morceau</button>
        <button class="btn btn-secondary" onClick=${() => { player.cancelSleep(); closeSheet(); }} disabled=${sleep.mode === 'off'}>Désactiver</button>
      </div>
    </div>
  </${Shell}>`;
}

function EditTrack({ track }) {
  const [form, setForm] = useState({
    title: track.title || '', artist: track.artist || '', album: track.album || '',
    year: track.year == null ? '' : String(track.year),
    track_no: track.track_no == null ? '' : String(track.track_no),
    disc_no: track.disc_no == null ? '' : String(track.disc_no),
  });
  const [busy, setBusy] = useState(false);
  const field = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const submit = async (e) => {
    e.preventDefault();
    if (busy || !form.title.trim()) return;
    const body = { title: form.title.trim() };
    if (form.artist.trim()) body.artist = form.artist.trim();
    if (form.album.trim()) body.album = form.album.trim();
    for (const k of ['year', 'track_no', 'disc_no']) {
      if (form[k].trim() !== '' && /^\d+$/.test(form[k].trim())) body[k] = Number(form[k].trim());
    }
    setBusy(true);
    try {
      const res = await api.patch(`/api/tracks/${track.id}`, body);
      if (res && res.track) player.patchTrack(track.id, res.track);
      bumpLibrary();
      closeSheet();
      toast('Informations corrigées (le fichier n’a pas bougé)');
    } catch (err) { toastError(err); } finally { setBusy(false); }
  };
  const row = (label, key, opts = {}) => html`<label class="field">
    <span>${label}</span>
    <input class="input" value=${form[key]} onInput=${field(key)} inputmode=${opts.num ? 'numeric' : 'text'} />
  </label>`;
  return html`<${Shell} label="Corriger les informations">
    <h2>Corriger les informations</h2>
    <form onSubmit=${submit} class="body edit-form">
      <p class="small">Le fichier audio, son nom et son dossier ne changent jamais.</p>
      ${row('Titre', 'title')}
      ${row('Artiste', 'artist')}
      ${row('Album', 'album')}
      <div class="edit-row">${row('Année', 'year', { num: true })}${row('Piste', 'track_no', { num: true })}${row('Disque', 'disc_no', { num: true })}</div>
      <button class="btn btn-primary" type="submit" disabled=${busy || !form.title.trim()}><${BusyLabel} busy=${busy} idle="Enregistrer" active="Enregistrement…" /></button>
    </form>
  </${Shell}>`;
}

// Une erreur de formulaire reste dans la feuille, sous les champs : le message du serveur, tel quel.
export function FormError({ error }) {
  if (!error) return null;
  return html`<div class="notice error" role="alert"><${Icon} name="warning" /><div>${error.message || 'Une erreur est survenue.'}</div><span></span></div>`;
}

// Corriger un album : titre, artiste, année. Les titres suivent, le fichier audio ne bouge pas.
function EditAlbum({ album, onSaved }) {
  const [form, setForm] = useState({
    title: album.title || '', artist: album.artist || '', year: album.year == null ? '' : String(album.year),
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const field = (k) => (e) => { setForm({ ...form, [k]: e.target.value }); setError(null); };
  const submit = async (e) => {
    e.preventDefault();
    if (busy || !form.title.trim() || !form.artist.trim()) return;
    const body = {};
    if (form.title.trim() !== album.title) body.title = form.title.trim();
    if (form.artist.trim() !== album.artist) body.artist = form.artist.trim();
    if (form.year.trim() !== (album.year == null ? '' : String(album.year))) body.year = form.year.trim();
    if (!Object.keys(body).length) { closeSheet(); return; }
    setBusy(true);
    try {
      const res = await api.patch(`/api/albums/${album.id}`, body);
      bumpLibrary();
      closeSheet();
      toast('Album corrigé');
      if (onSaved) onSaved(res.album);
    } catch (err) { setError(err); } finally { setBusy(false); }
  };
  return html`<${Shell} label="Corriger l’album">
    <h2>Corriger l’album</h2>
    <form onSubmit=${submit} class="body edit-form">
      <label class="field"><span>Titre</span><input class="input" value=${form.title} onInput=${field('title')} /></label>
      <label class="field"><span>Artiste</span><input class="input" value=${form.artist} onInput=${field('artist')} /></label>
      <label class="field"><span>Année</span><input class="input" value=${form.year} onInput=${field('year')} inputmode="numeric" /></label>
      <${FormError} error=${error} />
      <button class="btn btn-primary" type="submit" disabled=${busy || !form.title.trim() || !form.artist.trim()}><${BusyLabel} busy=${busy} idle="Enregistrer" active="Enregistrement…" /></button>
    </form>
  </${Shell}>`;
}

function NewCustomMix() {
  const { data } = useApi('/api/artists?limit=500');
  const [name, setName] = useState('');
  const [q, setQ] = useState('');
  const [picked, setPicked] = useState([]);
  const [busy, setBusy] = useState(false);
  const key = q.trim().toLowerCase();
  const artists = ((data && data.items) || []).filter((a) => !key || a.name.toLowerCase().includes(key));
  const toggle = (id) => setPicked((list) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]));
  const submit = async (e) => {
    e.preventDefault();
    if (busy || !name.trim() || !picked.length) return;
    setBusy(true);
    try {
      const { mix } = await api.post('/api/custom-mixes', { name: name.trim(), artist_ids: picked });
      bumpLibrary();
      closeSheet();
      toast('Mix créé');
      if (mix && mix.id) navigate('/mes-mix/' + mix.id);
    } catch (err) { toastError(err); } finally { setBusy(false); }
  };
  return html`<${Shell} label="Nouveau mix">
    <h2>Nouveau mix</h2>
    <form class="body mix-form" onSubmit=${submit}>
      <input class="input" placeholder="Nom du mix, par exemple « Nuits de rap »" value=${name}
        onInput=${(e) => setName(e.target.value)} maxlength="60" aria-label="Nom du mix" />
      <input class="input" placeholder="Chercher un artiste" value=${q} onInput=${(e) => setQ(e.target.value)} aria-label="Chercher un artiste" />
      <div class="artist-picks" role="list">
        ${artists.map((a) => html`<button type="button" role="listitem" key=${a.id}
            class=${'pick-round' + (picked.includes(a.id) ? ' on' : '')}
            aria-pressed=${picked.includes(a.id) ? 'true' : 'false'} aria-label=${a.name}
            onClick=${() => toggle(a.id)}>
          <${Cover} src=${a.image || a.cover} title=${a.name} seed=${a.name} round />
          <span class="ellipsis">${a.name}</span>
        </button>`)}
        ${!artists.length && html`<p class="muted small">Aucun artiste ne correspond.</p>`}
      </div>
      <div class="mix-foot">
        <span class="muted small">${picked.length ? `${picked.length} artiste${picked.length > 1 ? 's' : ''} choisi${picked.length > 1 ? 's' : ''}` : 'Aucun artiste choisi'}</span>
        <button class="btn btn-primary" type="submit" disabled=${busy || !name.trim() || !picked.length}>
          <${BusyLabel} busy=${busy} idle="Créer le mix" active="Création…" /></button>
      </div>
    </form>
  </${Shell}>`;
}

function AddToPlaylist({ tracks }) {
  const playlists = useStore(ui, (s) => s.playlists);
  useEffect(() => { actions.refreshPlaylists(); }, []);
  const editable = playlists.filter((p) => p.kind === 'user');
  return html`<${Shell} label="Ajouter à une playlist">
    <h2>Ajouter à une playlist</h2>
    <div class="menu">
      <${Item} icon="plus" label="Nouvelle playlist…" onClick=${() => setTimeout(() => openSheet('new-playlist', { tracks }), 0)} />
      ${editable.length > 0 && html`<div class="sep"></div>`}
      ${editable.map((p) => html`<button onClick=${() => { closeSheet(); actions.addToPlaylist(p.id, tracks, p.name); }}>
        <${Artwork} image=${p.image} covers=${p.covers} name=${p.name} />
        <span class="ellipsis">${p.name}</span><span class="count">${p.track_count}</span></button>`)}
    </div>
  </${Shell}>`;
}

// Créer une playlist : un nom, et elle se remplit à la main.
function NewPlaylist({ tracks = [], open = true }) {
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const withTracks = tracks.length > 0;
  const submit = async (e) => {
    e.preventDefault();
    const clean = name.trim();
    if (!clean || busy) return;
    setBusy(true);
    const pl = await actions.createPlaylist(clean, tracks);
    setBusy(false);
    if (!pl) return;
    closeSheet();
    if (open && !withTracks) navigate('/playlist/' + pl.id);
  };
  return html`<${Shell} label="Nouvelle playlist">
    <h2>Nouvelle playlist</h2>
    <form class="body" onSubmit=${submit}>
      <input class="input" value=${name} onInput=${(e) => setName(e.target.value)} placeholder="Nom de la playlist" maxlength="120"
        enterkeyhint="done" autocomplete="off" aria-label="Nom de la playlist" />
      <div class="actions-row">
        <button type="button" class="btn btn-secondary" onClick=${closeSheet}>Annuler</button>
        <button type="submit" class="btn btn-primary" disabled=${!name.trim() || busy}>Créer</button>
      </div>
    </form>
  </${Shell}>`;
}

function NameForm({ title, initial = '', submitLabel, onSubmit, placeholder = 'Nom de la playlist', maxLength = 120 }) {
  const [name, setName] = useState(initial);
  const [busy, setBusy] = useState(false);
  const submit = async (e) => {
    e.preventDefault();
    if (!name.trim() || busy) return;
    setBusy(true);
    const ok = await onSubmit(name.trim());
    setBusy(false);
    if (ok !== false) closeSheet();
  };
  return html`<${Shell} label=${title}>
    <h2>${title}</h2>
    <form class="body" onSubmit=${submit}>
      <input class="input" value=${name} onInput=${(e) => setName(e.target.value)} placeholder=${placeholder} maxlength=${maxLength} enterkeyhint="done" autocomplete="off" aria-label=${title} />
      <div class="actions-row">
        <button type="button" class="btn btn-secondary" onClick=${closeSheet}>Annuler</button>
        <button type="submit" class="btn btn-primary" disabled=${!name.trim() || busy}>${submitLabel}</button>
      </div>
    </form>
  </${Shell}>`;
}

function Unliked({ track, canDelete }) {
  return html`<${Shell} label="Retiré de ta bibliothèque">
    <${Head} track=${track} />
    <div class="body">
      <p>${canDelete
        ? 'Retiré de ta bibliothèque. Le fichier reste sur le Mac quelques semaines, au cas où tu changerais d’avis, puis part dans la corbeille.'
        : 'Retiré de ta bibliothèque. Ce fichier vient d’un dossier importé : Melos ne le supprime jamais.'}</p>
    </div>
    <div class="actions-row">
      <button class="btn btn-secondary" onClick=${closeSheet}>${canDelete ? 'Laisser faire' : 'Compris'}</button>
      ${canDelete && html`<button class="btn btn-danger" onClick=${() => { closeSheet(); actions.deleteTrack(track, true); }}>Supprimer maintenant</button>`}
    </div>
  </${Shell}>`;
}

function DeleteTrack({ track }) {
  const canDelete = !!track.deletable;
  return html`<${Shell} label="Supprimer le morceau">
    <${Head} track=${track} />
    <div class="body"><p>${canDelete
      ? 'Le morceau quitte la bibliothèque, ses playlists et la file d’attente. Son fichier part dans la corbeille du Mac.'
      : 'Le morceau quitte la bibliothèque. Son fichier a été importé depuis un autre dossier : il reste sur le disque.'}</p></div>
    <div class="actions-row">
      <button class="btn btn-secondary" onClick=${closeSheet}>Annuler</button>
      <button class="btn btn-danger" onClick=${() => { closeSheet(); actions.deleteTrack(track, canDelete); }}>${canDelete ? 'Supprimer' : 'Retirer'}</button>
    </div>
  </${Shell}>`;
}

function Confirm({ title, text, confirmLabel = 'Confirmer', danger = true, onConfirm }) {
  return html`<${Shell} label=${title}>
    <h2>${title}</h2>
    <div class="body"><p>${text}</p></div>
    <div class="actions-row">
      <button class="btn btn-secondary" onClick=${closeSheet}>Annuler</button>
      <button class=${'btn ' + (danger ? 'btn-danger' : 'btn-primary')} onClick=${() => { closeSheet(); onConfirm(); }}>${confirmLabel}</button>
    </div>
  </${Shell}>`;
}

function Menu({ title, items, anchor }) {
  return html`<${Frame} anchor=${anchor} label=${title}>
    ${title && !anchor && html`<h2>${title}</h2>`}
    <${MenuItems} items=${items} />
  </${Frame}>`;
}

export function SheetHost() {
  const sheet = useStore(ui, (s) => s.sheet);
  if (!sheet) return null;
  const p = sheet.props || {};
  switch (sheet.kind) {
    case 'track': return html`<${TrackMenu} key=${sheet.id} ...${p} anchor=${sheet.anchor} />`;
    case 'lyrics': return html`<${Lyrics} ...${p} />`;
    case 'new-custom-mix': return html`<${NewCustomMix} ...${p} />`;
    case 'edit-track': return html`<${EditTrack} ...${p} />`;
    case 'edit-album': return html`<${EditAlbum} ...${p} />`;
    case 'sleep': return html`<${Sleep} ...${p} />`;
    case 'add-to-playlist': return html`<${AddToPlaylist} ...${p} />`;
    case 'new-playlist': return html`<${NewPlaylist} ...${p} />`;
    case 'rename-mix': return html`<${NameForm} title="Renommer le mix" initial=${p.name} submitLabel="Renommer" placeholder="Nom du mix" maxLength=${60}
      onSubmit=${async (name) => {
        try { await api.patch(`/api/custom-mixes/${p.id}`, { name }); bumpLibrary(); return true; } catch (err) { toastError(err); return false; }
      }} />`;
    case 'rename-playlist': return html`<${NameForm} title="Renommer la playlist" initial=${p.name} submitLabel="Renommer"
      onSubmit=${async (name) => !!(await actions.renamePlaylist(p.id, name))} />`;
    case 'unliked': return html`<${Unliked} ...${p} />`;
    case 'delete-track': return html`<${DeleteTrack} ...${p} />`;
    case 'confirm': return html`<${Confirm} ...${p} />`;
    case 'menu': return html`<${Menu} key=${sheet.id} ...${p} anchor=${sheet.anchor} />`;
    case 'custom': return html`<${Shell} label=${p.label || ''}>${p.render()}</${Shell}>`;
    default: return null;
  }
}
