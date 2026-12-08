// Sur cet iPhone : ce que l’appareil garde, la place que ça prend, le transfert en cours, et
// l’effacement. Le téléchargement du Mac (écran Téléchargements) n’apparaît jamais ici : ce sont deux
// choses différentes, à deux endroits.
import { html, useState, useEffect } from '../h.js';
import { Icon } from '../icons.js';
import { useStore, openSheet } from '../store.js';
import { connection } from '../api.js';
import { Cover, Empty, BusyLabel } from '../ui.js';
import { link } from '../router.js';
import { fmtBytes, plural } from '../fmt.js';
import {
  offlineStore, supported, device, initOffline, measure, keptBytes, progressOf, librarySize,
  keepAndSay, forget, forgetAll, pause, resume, restoreLost,
} from '../offline.js';

const KIND = { album: 'Album', playlist: 'Playlist', mix: 'Mix', 'custom-mix': 'Mix' };
const NAME = { library: 'Toute la bibliothèque', selection: 'Titres choisis' };
const hrefOf = (c) => ({ album: '/album/', playlist: '/playlist/', mix: '/mix/', 'custom-mix': '/mes-mix/' }[c.kind] || null);
const goFormat = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 });
const freeGo = (b) => `${goFormat.format(Math.max(0, Math.floor((b || 0) / 1e9)))} Go libres`;

function useReachable() {
  const [up, setUp] = useState(connection.reachable);
  useEffect(() => connection.subscribe(({ reachable }) => setUp(reachable)), []);
  return up;
}

function Transfer({ s, up }) {
  const d = device();
  const left = s.queue.length;
  if (!left && !s.active) return null;
  const total = s.batch + left;
  const a = s.active;
  const part = a && a.size ? Math.min(1, a.received / a.size) : 0;
  const done = total ? (s.batch + part) / total : 0;
  const title = s.paused ? `En pause · ${plural(left, 'titre restant', 'titres restants')}`
    : !up ? `En attente du Mac · ${plural(left, 'titre', 'titres')}`
    : `Transfert · ${s.batch + 1} sur ${total}`;
  return html`<div class="li col dev-transfer" role="status" aria-label=${`Transfert ${d.to}`}>
    <div class="set-line">
      <div class="li-main"><div class="t">${title}</div>${a && html`<div class="s ellipsis">${a.title}</div>`}</div>
      ${s.paused ? html`<button class="btn btn-sm btn-primary" onClick=${resume}><${Icon} name="play" />Reprendre</button>`
        : html`<button class="btn btn-sm btn-secondary" onClick=${pause}><${Icon} name="pause" />Pause</button>`}
    </div>
    <div class="meter dev-meter" aria-hidden="true"><i class="music" style=${{ width: `${Math.round(done * 1000) / 10}%` }}></i></div>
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

function LibraryRow({ lib, up, compact = false }) {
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
  if (compact) {
    return html`<button class="btn btn-primary" disabled=${busy || !up} onClick=${ask}><${Icon} name="phone" />
      <${BusyLabel} busy=${busy} idle=${`Toute la bibliothèque · ${fmtBytes(lib.bytes)}`} active="Préparation…" /></button>`;
  }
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
      <${Empty} title="Rien à garder ici" text="Ce Mac a déjà toute ta musique." /></div>`;
  }
  const count = Object.keys(s.tracks).length;
  const bytes = keptBytes(s);
  const free = s.quota ? s.quota - s.usage : 0;
  const hasLibrary = s.collections.some((c) => c.kind === 'library');
  const empty = !s.collections.length && !s.queue.length;
  const eraseAll = () => openSheet('confirm', {
    title: `Tout effacer ${d.from} ?`,
    text: `${plural(count, 'titre', 'titres')}, ${fmtBytes(bytes)}. Ils restent sur le Mac.`,
    confirmLabel: 'Tout effacer', onConfirm: forgetAll,
  });
  return html`<div class="set-col dev-col">
    <header class="topbar"><h1 class="page-title">${d.here}</h1></header>
    ${s.lost && html`<div class="notice"><${Icon} name="phone" />
      <div>${s.lost.count > 1 ? `${plural(s.lost.count, 'titre mis', 'titres mis')} ${d.to} n’y sont plus.` : `Un titre mis ${d.to} n’y est plus.`}</div>
      <button class="btn btn-sm btn-secondary" disabled=${!up} onClick=${restoreLost}>Les remettre</button></div>`}
    ${empty ? html`<${Empty} title=${`Rien ${d.to} pour l’instant`} text="Un album, une playlist ou un mix s’y mettent depuis leur menu ⋯, un titre depuis le sien.">
        ${lib && lib.count > 0 && html`<${LibraryRow} lib=${lib} up=${up} compact />`}</${Empty}>`
    : html`
      <section class="section flush set-group"><div class="list">
        <div class="li col">
          <div class="t">${plural(count, 'titre', 'titres')} · ${fmtBytes(bytes)}</div>
          ${s.quota > 0 && html`<div class="s">${freeGo(free)}</div>
            <div class="meter dev-meter" aria-hidden="true"><i class="music" style=${{ width: `${Math.max(0.5, (bytes / s.quota) * 100)}%` }}></i></div>`}
        </div>
        <${Transfer} s=${s} up=${up} />
      </div></section>
      <section class="section flush set-group"><div class="list">
        ${s.collections.map((c) => html`<${Row} key=${c.key} c=${c} s=${s} />`)}
        ${!hasLibrary && lib && lib.count > 0 && html`<${LibraryRow} lib=${lib} up=${up} />`}
      </div></section>`}
    <section class="section flush set-group">
      <h2 class="sec-title pad group-title">Sans réseau</h2>
      <div class="dev-notes pad">
        <p>Tout ce qui est ici se joue sans réseau et sans le Mac. Le reste de la bibliothèque, la recherche et les téléchargements l’attendent.</p>
        <p>Avant de partir, mets ici ce que tu veux écouter et garde Melos ouvert jusqu’à la fin du transfert. Mac fermé, il dort.</p>
        <p>Si les données de Melos sont effacées dans Safari, cette musique part avec elles ; Melos s’en apercevra au lancement et proposera de la remettre.</p>
      </div>
    </section>
    ${!empty && html`<div class="dev-foot pad"><button class="btn btn-sm btn-danger" onClick=${eraseAll}><${Icon} name="trash" />Tout effacer</button></div>`}
  </div>`;
}
