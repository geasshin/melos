// Feuilles : menus d’actions et petites fenêtres. Feuille du bas sur iPhone, fenêtre centrée sur Mac.
import { html, useState, useEffect, useRef } from './h.js';
import { Icon } from './icons.js';
import { ui, useStore, bumpLibrary, closeSheet, openSheet, toast, toastError } from './store.js';
import { api } from './api.js';
import { Cover, useApi, BusyLabel } from './ui.js';
import { playerStore } from './player.js';
import * as player from './player.js';
import * as actions from './actions.js';
import { navigate } from './router.js';
import { LyricsBody, showLyrics, panelStore, addToPanelPlaylist } from './panel.js';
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

function Head({ track }) {
  return html`<div class="sheet-head"><${Cover} src=${track.cover} title=${track.album || track.title} seed=${track.album || track.artist} />
    <div class="txt"><div class="t ellipsis">${track.title}</div><div class="s ellipsis">${track.artist_credit || track.artist}${track.album ? ' · ' + track.album : ''}</div></div></div>`;
}

function Item({ icon, label, onClick, danger = false, href, group }) {
  const run = (e) => { if (!href) e.preventDefault(); closeSheet(); if (onClick) onClick(); };
  const g = groupOf({ group, danger }) || null;
  return href
    ? html`<a href=${href} data-group=${g} onClick=${run}><${Icon} name=${icon} /><span>${label}</span></a>`
    : html`<button class=${danger ? 'danger' : ''} data-group=${g} onClick=${run}><${Icon} name=${icon} /><span>${label}</span></button>`;
}

// Le corps de tout menu ⋯ : les entrées rangées par la règle de menu-order.js, un trait entre familles.
function MenuItems({ items }) {
  return html`<div class="menu">${arrange(items).map((it) => (it === '-' ? html`<div class="sep"></div>` : html`<${Item} ...${it} />`))}</div>`;
}

function TrackMenu({ track, playlistId, playlistEditable, queueIndex }) {
  const keepItem = keepTrackItem(track);
  // La playlist ouverte dans le panneau du Mac : le repli au clavier du glisser-déposer.
  const target = useStore(panelStore, (st) => st.target);
  const toPanel = target && track.id && target.id !== playlistId ? target : null;
  const inQueue = queueIndex !== undefined;
  return html`<${Shell} label=${`Options pour ${track.title}`}>
    <${Head} track=${track} />
    <${MenuItems} items=${[
      !inQueue && { group: 'play', icon: 'play-next', label: 'Lire ensuite', onClick: () => player.addNext(track) },
      !inQueue && { group: 'play', icon: 'queue', label: 'Ajouter à la file d’attente', onClick: () => player.addToQueue(track) },
      inQueue && { group: 'play', icon: 'close', label: 'Retirer de la file d’attente', onClick: () => player.removeAt(queueIndex) },
      { group: 'play', icon: 'list-plus', label: 'Ajouter à une playlist…', onClick: () => setTimeout(() => openSheet('add-to-playlist', { tracks: [track] }), 0) },
      toPanel && { group: 'play', icon: 'plus', label: `Ajouter à « ${toPanel.name} »`, onClick: () => addToPanelPlaylist(track.id) },
      keepItem,
      track.artist_id && { group: 'go', icon: 'user', label: 'Aller à l’artiste', onClick: () => navigate('/artiste/' + track.artist_id) },
      track.album_id && { group: 'go', icon: 'disc', label: 'Aller à l’album', onClick: () => navigate('/album/' + track.album_id) },
      track.id && { group: 'go', icon: 'lyrics', label: 'Paroles', onClick: () => setTimeout(() => showLyrics(track), 0) },
      track.id && { group: 'edit', icon: 'edit', label: 'Corriger les informations', onClick: () => setTimeout(() => openSheet('edit-track', { track }), 0) },
      { group: 'edit', icon: track.liked ? 'heart-fill' : 'heart', label: track.liked ? 'Retirer de la bibliothèque' : 'Liker', onClick: () => actions.setLike(track, !track.liked) },
      playlistId && playlistEditable && { group: 'edit', icon: 'close', label: 'Retirer de cette playlist', onClick: () => actions.removeFromPlaylist(playlistId, track) },
      { group: 'danger', icon: 'trash', label: 'Supprimer de la bibliothèque…', danger: true, onClick: () => setTimeout(() => openSheet('delete-track', { track }), 0) },
    ]} />
  </${Shell}>`;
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
      await api.patch(`/api/tracks/${track.id}`, body);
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
        <${Cover} src=${p.image || (p.covers && p.covers[0])} title=${p.name} class="" />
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

function Menu({ title, items }) {
  return html`<${Shell} label=${title}>
    ${title && html`<h2>${title}</h2>`}
    <${MenuItems} items=${items} />
  </${Shell}>`;
}

export function SheetHost() {
  const sheet = useStore(ui, (s) => s.sheet);
  if (!sheet) return null;
  const p = sheet.props || {};
  switch (sheet.kind) {
    case 'track': return html`<${TrackMenu} ...${p} />`;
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
    case 'menu': return html`<${Menu} ...${p} />`;
    case 'custom': return html`<${Shell} label=${p.label || ''}>${p.render()}</${Shell}>`;
    default: return null;
  }
}
