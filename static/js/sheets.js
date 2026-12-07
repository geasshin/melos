// Feuilles : menus d’actions et petites fenêtres. Feuille du bas sur iPhone, fenêtre centrée sur Mac.
import { html, useState, useEffect, useRef } from './h.js';
import { Icon } from './icons.js';
import { ui, useStore, bumpLibrary, closeSheet, openSheet, toast, toastError } from './store.js';
import { api } from './api.js';
import { Cover, useApi, BusyLabel, ErrorNotice } from './ui.js';
import { playerStore } from './player.js';
import * as player from './player.js';
import * as actions from './actions.js';
import { navigate } from './router.js';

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
    <div style=${{ minWidth: 0 }}><div class="t ellipsis">${track.title}</div><div class="s ellipsis">${track.artist_credit || track.artist}${track.album ? ' · ' + track.album : ''}</div></div></div>`;
}

function Item({ icon, label, onClick, danger = false, href }) {
  const run = (e) => { if (!href) e.preventDefault(); closeSheet(); if (onClick) onClick(); };
  return href
    ? html`<a href=${href} onClick=${run}><${Icon} name=${icon} /><span>${label}</span></a>`
    : html`<button class=${danger ? 'danger' : ''} onClick=${run}><${Icon} name=${icon} /><span>${label}</span></button>`;
}

function TrackMenu({ track, playlistId, playlistEditable, queueIndex }) {
  return html`<${Shell} label=${`Options pour ${track.title}`}>
    <${Head} track=${track} />
    <div class="menu">
      ${queueIndex === undefined && html`<${Item} icon="play-next" label="Lire ensuite" onClick=${() => player.addNext(track)} />`}
      ${queueIndex === undefined && html`<${Item} icon="queue" label="Ajouter à la file d’attente" onClick=${() => player.addToQueue(track)} />`}
      ${queueIndex !== undefined && html`<${Item} icon="close" label="Retirer de la file d’attente" onClick=${() => player.removeAt(queueIndex)} />`}
      <${Item} icon="list-plus" label="Ajouter à une playlist…" onClick=${() => setTimeout(() => openSheet('add-to-playlist', { tracks: [track] }), 0)} />
      ${track.id && html`<${Item} icon="edit" label="Corriger les informations" onClick=${() => setTimeout(() => openSheet('edit-track', { track }), 0)} />`}
      ${track.id && html`<${Item} icon="note" label="Paroles" onClick=${() => setTimeout(() => openSheet('lyrics', { track }), 0)} />`}
      <${Item} icon=${track.liked ? 'heart-fill' : 'heart'} label=${track.liked ? 'Retirer de la bibliothèque' : 'Liker'} onClick=${() => actions.setLike(track, !track.liked)} />
      ${playlistId && playlistEditable && html`<${Item} icon="close" label="Retirer de cette playlist" onClick=${() => actions.removeFromPlaylist(playlistId, track)} />`}
      <div class="sep"></div>
      ${track.album_id && html`<${Item} icon="disc" label="Aller à l’album" onClick=${() => navigate('/album/' + track.album_id)} />`}
      ${track.artist_id && html`<${Item} icon="user" label="Aller à l’artiste" onClick=${() => navigate('/artiste/' + track.artist_id)} />`}
      <div class="sep"></div>
      <${Item} icon="trash" label="Supprimer de la bibliothèque…" danger onClick=${() => setTimeout(() => openSheet('delete-track', { track }), 0)} />
    </div>
  </${Shell}>`;
}

function Lyrics({ track }) {
  const { data, error, loading, reload } = useApi(`/api/tracks/${track.id}/lyrics`);
  const playing = useStore(playerStore, (s) => (s.queue[s.index] || {}).id === track.id);
  const position = useStore(playerStore, (s) => (playing ? s.position : 0));
  const list = useRef(null);
  const lines = (data && data.synced) || [];
  const current = lines.reduce((acc, line, i) => (playing && line.time <= position + 0.3 ? i : acc), -1);
  useEffect(() => {
    const box = list.current;
    if (!box || current < 0) return;
    const el = box.children[current];
    if (!el) return;
    box.scrollTo({ top: Math.max(0, el.offsetTop - box.clientHeight / 2 + el.clientHeight / 2), behavior: 'smooth' });
  }, [current]);
  return html`<${Shell} label=${`Paroles de ${track.title}`}>
    <${Head} track=${track} />
    <h2>Paroles</h2>
    <div class="body">
      ${loading && !data && html`<p>Recherche des paroles…</p>`}
      ${error && html`<${ErrorNotice} error=${error} retry=${error.status === 404 ? null : reload} />`}
      ${data && data.instrumental && html`<p>Morceau instrumental, pas de paroles à afficher.</p>`}
      ${data && lines.length > 0 && html`<div class="lyr" ref=${list} aria-live=${playing ? 'off' : 'polite'}>
        ${lines.map((line, i) => html`<p class=${'lyr-line' + (i === current ? ' on' : '')} key=${i}>${line.text || '·'}</p>`)}
      </div>`}
      ${data && !lines.length && data.plain && html`<div class="lyr"><p class="lyr-line on">${data.plain}</p></div>`}
      ${data && !lines.length && !data.plain && !data.instrumental && html`<p>Aucune parole pour ce morceau.</p>`}
    </div>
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
      await api.post('/api/custom-mixes', { name: name.trim(), artist_ids: picked });
      bumpLibrary();
      closeSheet();
      toast('Mix créé, il se refera chaque jour');
    } catch (err) { toastError(err); } finally { setBusy(false); }
  };
  return html`<${Shell} label="Nouveau mix">
    <h2>Nouveau mix</h2>
    <form class="body mix-form" onSubmit=${submit}>
      <p class="small">Choisis des artistes et donne-lui un nom. Chaque jour, le mix se refait avec les titres que tu aimes chez eux.</p>
      <input class="input" placeholder="Nom du mix, par exemple « Nuits de rap »" value=${name}
        onInput=${(e) => setName(e.target.value)} maxlength="60" aria-label="Nom du mix" />
      <input class="input" placeholder="Chercher un artiste" value=${q} onInput=${(e) => setQ(e.target.value)} aria-label="Chercher un artiste" />
      <div class="artist-picks" role="list">
        ${artists.map((a) => html`<button type="button" role="listitem" key=${a.id}
            class=${'pick-round' + (picked.includes(a.id) ? ' on' : '')}
            aria-pressed=${picked.includes(a.id) ? 'true' : 'false'} aria-label=${a.name}
            onClick=${() => toggle(a.id)}>
          <${Cover} src=${a.cover} title=${a.name} seed=${a.name} round />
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
        <${Cover} src=${p.covers && p.covers[0]} title=${p.name} class="" />
        <span class="ellipsis">${p.name}</span><span class="count">${p.track_count}</span></button>`)}
    </div>
  </${Shell}>`;
}

// Créer une playlist : un nom, puis le genre. Une playlist se remplit à la main ; une playlist à
// règles se remplit seule et ouvre la page de ses règles. Depuis « Ajouter à une playlist… », seule
// la première a un sens : le choix n’apparaît pas.
function NewPlaylist({ tracks = [], open = true }) {
  const [name, setName] = useState('');
  const [kind, setKind] = useState('manual');
  const [busy, setBusy] = useState(false);
  const withTracks = tracks.length > 0;
  const submit = async (e) => {
    e.preventDefault();
    const clean = name.trim();
    if (!clean || busy) return;
    if (kind === 'rules' && !withTracks) {
      closeSheet();
      navigate('/regles/nouvelle?nom=' + encodeURIComponent(clean));
      return;
    }
    setBusy(true);
    const pl = await actions.createPlaylist(clean, tracks);
    setBusy(false);
    if (!pl) return;
    closeSheet();
    if (open && !withTracks) navigate('/playlist/' + pl.id);
  };
  const Kind = ({ value, title, text }) => html`<button type="button" class="kind" role="radio" aria-checked=${kind === value ? 'true' : 'false'}
    onClick=${() => setKind(value)}><span class="t">${title}</span><span class="s">${text}</span></button>`;
  return html`<${Shell} label="Nouvelle playlist">
    <h2>Nouvelle playlist</h2>
    <form class="body" onSubmit=${submit}>
      <input class="input" value=${name} onInput=${(e) => setName(e.target.value)} placeholder="Nom de la playlist" maxlength="120"
        enterkeyhint="done" autocomplete="off" aria-label="Nom de la playlist" />
      ${!withTracks && html`<div class="kinds" role="radiogroup" aria-label="Genre de playlist">
        <${Kind} value="manual" title="Playlist" text="Tu choisis les titres un par un." />
        <${Kind} value="rules" title="Playlist à règles" text="Elle se remplit seule : artistes, années, écoutes." />
      </div>`}
      <div class="actions-row">
        <button type="button" class="btn btn-secondary" onClick=${closeSheet}>Annuler</button>
        <button type="submit" class="btn btn-primary" disabled=${!name.trim() || busy}>${kind === 'rules' && !withTracks ? 'Choisir les règles' : 'Créer'}</button>
      </div>
    </form>
  </${Shell}>`;
}

function NameForm({ title, initial = '', submitLabel, onSubmit }) {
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
      <input class="input" value=${name} onInput=${(e) => setName(e.target.value)} placeholder="Nom de la playlist" maxlength="120" enterkeyhint="done" autocomplete="off" aria-label=${title} />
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
        ? 'Retiré de ta bibliothèque. Le fichier reste sur le Mac quelques semaines, au cas où tu changerais d’avis, puis s’efface tout seul.'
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
      ? 'Le morceau quitte la bibliothèque, ses playlists et la file d’attente. Son fichier part dans la corbeille du Mac, d’où le Finder peut le restaurer.'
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
    <div class="menu">${items.map((it) => (it === '-' ? html`<div class="sep"></div>` : html`<${Item} ...${it} />`))}</div>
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
    case 'sleep': return html`<${Sleep} ...${p} />`;
    case 'add-to-playlist': return html`<${AddToPlaylist} ...${p} />`;
    case 'new-playlist': return html`<${NewPlaylist} ...${p} />`;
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
