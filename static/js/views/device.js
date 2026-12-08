// Sur cet iPhone : ce que l’appareil garde, la place que ça prend, le transfert en cours, et
// l’effacement. Le téléchargement du Mac (écran Téléchargements) n’apparaît jamais ici : ce sont deux
// choses différentes, à deux endroits. Aucun texte de consigne (décision D7) : un transfert qui
// s’arrête le dit au moment où ça arrive, avec ce qui reste et le geste pour reprendre.
import { html, useState, useEffect } from '../h.js';
import { Icon } from '../icons.js';
import { useStore, openSheet } from '../store.js';
import { connection } from '../api.js';
import { Cover, Empty, BusyLabel } from '../ui.js';
import { link } from '../router.js';
import { fmtBytes, plural } from '../fmt.js';
import {
  offlineStore, supported, device, initOffline, measure, keptBytes, progressOf, librarySize,
  keepAndSay, forget, forgetAll, pause, resume, transferOf, haltedLabel, resumeTransfer,
} from '../offline.js';

const KIND = { album: 'Album', playlist: 'Playlist', mix: 'Mix', 'custom-mix': 'Mix' };
const NAME = { library: 'Toute la bibliothèque', selection: 'Titres choisis' };
const hrefOf = (c) => ({ album: '/album/', playlist: '/playlist/', mix: '/mix/', 'custom-mix': '/mes-mix/' }[c.kind] || null);

function useReachable() {
  const [up, setUp] = useState(connection.reachable);
  useEffect(() => connection.subscribe(({ reachable }) => setUp(reachable)), []);
  return up;
}

// Une ligne d’état : en cours (« Transfert · 3 sur 18 », Pause), en pause (Reprendre), ou interrompu
// (« Transfert interrompu · 12 titres restants », Reprendre). Interrompu vaut pour les trois arrêts que
// l’utilisateur n’a pas demandés : le Mac ne répond plus, l’app a été suspendue, des titres ne sont pas
// venus. Quand le Mac revient, la file repart seule et la ligne redevient « Transfert ».
function Transfer({ s }) {
  const d = device();
  const t = transferOf(s);
  if (!t) return null;
  const a = t.state === 'running' ? s.active : null;
  const part = s.active && s.active.size ? Math.min(1, s.active.received / s.active.size) : 0;
  const done = t.total ? (t.batch + part) / t.total : 0;
  const title = t.state === 'paused' ? `En pause · ${plural(t.left, 'titre restant', 'titres restants')}`
    : t.state === 'halted' ? haltedLabel(t.left)
    : `Transfert · ${t.batch + 1} sur ${t.total}`;
  return html`<div class=${'li col dev-transfer ' + t.state} role="status" aria-label=${`Transfert ${d.to}`}>
    <div class="set-line">
      <div class="li-main"><div class="t">${title}</div>${a && html`<div class="s ellipsis">${a.title}</div>`}</div>
      ${t.state === 'paused' ? html`<button class="btn btn-sm btn-primary" onClick=${resume}><${Icon} name="play" />Reprendre</button>`
        : t.state === 'halted' ? html`<button class="btn btn-sm btn-primary" onClick=${resumeTransfer}><${Icon} name="play" />Reprendre</button>`
        : html`<button class="btn btn-sm btn-secondary" onClick=${pause}><${Icon} name="pause" />Pause</button>`}
    </div>
    ${s.queue.length > 0 && html`<div class="meter dev-meter" aria-hidden="true"><i class="music" style=${{ width: `${Math.round(done * 1000) / 10}%` }}></i></div>`}
  </div>`;
}

function Row({ c, s }) {
  const d = device();
  const p = progressOf(c, s);
  const name = NAME[c.kind] || c.name;
  const href = hrefOf(c);
  const sub = [KIND[c.kind], p.done < p.total ? `${p.done} sur ${p.total}` : plural(p.total, 'titre', 'titres'), fmtBytes(p.bytes)].filter(Boolean).join(' · ');
  const erase = () => openSheet('confirm', {
    title: `Effacer « ${name} » ${d.from} ?`,
    text: `${plural(p.total, 'titre', 'titres')}, ${fmtBytes(p.bytes)}. Ils restent sur le Mac.`,
    confirmLabel: 'Effacer', onConfirm: () => forget(c.key),
  });
  const main = html`<${Cover} src=${c.cover} title=${name} seed=${name} />
    <div class="li-main"><div class="t ellipsis">${name}</div><div class="s">${sub}</div></div>`;
  return html`<div class="li dev-row">
    ${href ? html`<a class="dev-open" href=${link(href + c.id)}>${main}</a>` : html`<div class="dev-open">${main}</div>`}
    <button class="icon-btn" aria-label=${`Effacer ${name} ${d.from}`} onClick=${erase}><${Icon} name="trash" /></button>
  </div>`;
}

function LibraryRow({ lib, up }) {
  const d = device();
  const [busy, setBusy] = useState(false);
  const ask = () => openSheet('confirm', {
    title: `Toute la bibliothèque ${d.to} ?`,
    text: `${plural(lib.count, 'titre', 'titres')}, ${fmtBytes(lib.bytes)}.`,
    confirmLabel: 'Tout mettre', danger: false,
    onConfirm: async () => {
      setBusy(true);
      await keepAndSay({ kind: 'library', name: NAME.library, tracks: lib.items });
      setBusy(false);
    },
  });
  return html`<div class="li">
    <div class="li-main"><div class="t">Toute la bibliothèque</div>
      <div class="s">${lib.count ? `${plural(lib.count, 'titre', 'titres')} · ${fmtBytes(lib.bytes)}` : 'Vide pour l’instant'}</div></div>
    <button class="btn btn-sm btn-secondary" disabled=${busy || !up || !lib.count} onClick=${ask}>
      <${BusyLabel} busy=${busy} idle="Tout mettre" active="Préparation…" /></button>
  </div>`;
}

export function DeviceView() {
  const s = useStore(offlineStore, (x) => x);
  const up = useReachable();
  const [lib, setLib] = useState(null);
  const d = device();
  useEffect(() => { initOffline().then(measure); }, []);
  useEffect(() => { if (up && supported()) librarySize().then(setLib).catch(() => {}); }, [up, s.collections.length]);
  if (!supported()) {
    return html`<div class="set-col"><header class="topbar"><h1 class="page-title">${d.here}</h1></header>
      <${Empty} title="Rien à garder ici" /></div>`;
  }
  const count = Object.keys(s.tracks).length;
  const bytes = keptBytes(s);
  const hasLibrary = s.collections.some((c) => c.kind === 'library');
  const empty = !s.collections.length && !s.queue.length;
  const eraseAll = () => openSheet('confirm', {
    title: `Tout effacer ${d.from} ?`,
    text: `${plural(count, 'titre', 'titres')}, ${fmtBytes(bytes)}. Ils restent sur le Mac.`,
    confirmLabel: 'Tout effacer', onConfirm: forgetAll,
  });
  return html`<div class="set-col dev-col">
    <header class="topbar"><h1 class="page-title">${d.here}</h1></header>
    <section class="section flush set-group"><div class="list">
      <div class="li col dev-space">
        <div class="t">${count ? `${plural(count, 'titre', 'titres')} · ${fmtBytes(s.stored)}` : `Rien ${d.to} pour l’instant`}</div>
        ${s.quota > 0 && html`<div class="s">Place accordée : ${fmtBytes(s.quota)}</div>
          ${count > 0 && html`<div class="meter dev-meter" aria-hidden="true"><i class="music" style=${{ width: `${Math.max(0.5, (s.stored / s.quota) * 100)}%` }}></i></div>`}`}
      </div>
      <${Transfer} s=${s} />
    </div></section>
    ${(s.collections.length > 0 || (!hasLibrary && lib && lib.count > 0)) && html`<section class="section flush set-group"><div class="list">
      ${s.collections.map((c) => html`<${Row} key=${c.key} c=${c} s=${s} />`)}
      ${!hasLibrary && lib && lib.count > 0 && html`<${LibraryRow} lib=${lib} up=${up} />`}
    </div></section>`}
    ${!empty && html`<div class="dev-foot pad"><button class="btn btn-sm btn-danger" onClick=${eraseAll}><${Icon} name="trash" />Tout effacer</button></div>`}
  </div>`;
}
