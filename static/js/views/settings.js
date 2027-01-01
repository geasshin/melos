// Réglages : une page d’entrée qui liste les sections, et une page par section (#/reglages?s=…).
import { html, useState, useEffect } from '../h.js';
import { Icon } from '../icons.js';
import { api } from '../api.js';
import { passkeySupported, registerPasskey, listPasskeys, deletePasskey, logout } from '../auth.js';
import { toast, useStore, ui, setMixArtStyle } from '../store.js';
import { offlineStore, supported as offlineSupported, device, keptBytes } from '../offline.js';
import { useApi, Loader, ErrorNotice, BusyLabel, MIX_ART_PACKS } from '../ui.js';
import { link } from '../router.js';
import { canNativeImport, openImport } from './library.js';
import { setNormalize } from '../player.js';
import { APPLE_TOUCH } from '../playerui.js';
import { fmtBytes, plural, relDays } from '../fmt.js';

const isMacApp = () => !!(window.melosNative && window.melosNative.platform === 'macos');

const SECTIONS = [
  { key: 'musique', title: 'Musique' },
  { key: 'lecture', title: 'Lecture' },
  { key: 'apparence', title: 'Apparence' },
  { key: 'securite', title: 'Sécurité' },
  { key: 'application', title: 'Application', macOnly: true },
];

// ------------------------------------------------------------------ briques locales
function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const run = async (fn) => {
    setBusy(true); setError('');
    try { return await fn(); }
    catch (err) { setError((err && err.message) || 'Une erreur est survenue.'); return undefined; }
    finally { setBusy(false); }
  };
  return { busy, error, run };
}

function Err({ text }) {
  return text ? html`<div class="set-err" role="alert">${text}</div>` : null;
}

function Group({ title, note, children }) {
  return html`<section class="section flush set-group">
    ${title && html`<h2 class="sec-title pad group-title">${title}</h2>`}
    <div class="list">${children}</div>
    ${note && html`<p class="hint pad set-note">${note}</p>`}
  </section>`;
}

function Row({ title, sub, error, stack = false, children }) {
  return html`<div class=${'li' + (stack ? ' set-stack' : '')}>
    <div class="li-main"><div class="t">${title}</div>${sub && html`<div class="s">${sub}</div>`}<${Err} text=${error} /></div>
    ${children}
  </div>`;
}

function SwitchRow({ title, sub, on, onToggle }) {
  const act = useAction();
  return html`<${Row} title=${title} sub=${sub} error=${act.error}>
    <button class="switch" role="switch" aria-checked=${on ? 'true' : 'false'} aria-label=${title} aria-busy=${act.busy ? 'true' : 'false'}
      onClick=${() => { if (!act.busy) act.run(onToggle); }}></button>
  </${Row}>`;
}

function LinkRow({ href, title, sub }) {
  return html`<a class="li li-link" href=${href}>
    <div class="li-main"><div class="t">${title}</div>${sub && html`<div class="s">${sub}</div>`}</div>
    <${Icon} name="chevron-right" />
  </a>`;
}

// ------------------------------------------------------------------ Musique
const goFormat = new Intl.NumberFormat('fr-FR', { maximumFractionDigits: 0 });
function freeGo(bytes) {
  const go = Math.max(0, Math.floor((bytes || 0) / 1e9));
  return `${goFormat.format(go)} Go libres`;
}

function Disk({ disk }) {
  if (!disk) return null;
  const total = disk.total_bytes || 1;
  const used = total - (disk.free_bytes || 0);
  const lib = disk.library_bytes || 0;
  return html`<div class="li col">
    <div class="t">${fmtBytes(lib)} de musique · ${plural(disk.track_count || 0, 'titre', 'titres')}</div>
    <div class="s">${freeGo(disk.free_bytes)}</div>
    ${disk.low_space && html`<div class="set-disk-warn" role="status">Peu d’espace libre : fais de la place.</div>`}
    <div class="meter set-meter" aria-hidden="true">
      <i class="music" style=${{ width: `${Math.max(0.5, (lib / total) * 100)}%` }}></i>
      <i class="rest" style=${{ width: `${Math.max(0, ((used - lib) / total) * 100)}%` }}></i>
    </div>
    <div class="legend"><span><i class="music"></i>Musique de Melos</span><span><i class="rest"></i>Autres fichiers</span><span><i class="free"></i>Libre</span></div>
    ${disk.managed_bytes ? html`<div class="s">Dont ${fmtBytes(disk.managed_bytes)} téléchargés par Melos.</div>` : ''}
  </div>`;
}

function MusicPage({ s }) {
  const d = s.disk || {};
  const seen = s.agent_last_seen_at ? `Dernier contact ${relDays(s.agent_last_seen_at)}` : 'Pas encore connecté';
  return html`
    <${Group} title="Stockage">
      <${Disk} disk=${d} />
      <${Row} title="Agent du Mac" sub=${seen} />
      ${canNativeImport() && html`<${Row} title="Importer de la musique" sub="Envoie des fichiers audio ou un dossier vers ta bibliothèque.">
        <button class="btn btn-sm btn-secondary" onClick=${openImport}>Importer</button>
      </${Row}>`}
    </${Group}>`;
}

// ------------------------------------------------------------------ Application (Mac uniquement)
function NativeAppUpdate() {
  const [state, setState] = useState(null);
  const chk = useAction();
  const inst = useAction();
  const native = window.melosNative;
  const hasUpdater = !!(native && native.checkAppUpdate);
  useEffect(() => {
    if (!hasUpdater) return;
    native.checkAppUpdate(false).then(setState).catch(() => {});
  }, [hasUpdater]);
  const check = () => chk.run(async () => {
    const res = await native.checkAppUpdate(true);
    if (res && res.ok === false) throw new Error(res.error || 'Vérification impossible.');
    setState(res);
  });
  const install = () => inst.run(async () => {
    const res = await native.installAppUpdate();
    if (!res || res.ok === false) throw new Error((res && res.error) || 'Installation impossible.');
    toast(res.message || 'Installation en cours…');
  });
  const version = (state && state.current) || (native && native.version) || '';
  const available = !!(state && state.available);
  const line = available ? ''
    : state && state.error ? state.error
    : state && state.checked_at ? `À jour, vérifié ${relDays(state.checked_at)}.`
    : '';
  return html`<div class="li col">
    <div class="set-line">
      <div class="li-main"><div class="t">Melos ${version}</div>${line && html`<div class="s">${line}</div>`}<${Err} text=${chk.error} /></div>
      ${hasUpdater && html`<button class="btn btn-sm btn-secondary" aria-label="Vérifier les mises à jour" disabled=${chk.busy || inst.busy} onClick=${check}>
        <${BusyLabel} busy=${chk.busy} idle="Vérifier" active="Vérification…" />
      </button>`}
    </div>
    ${available && html`<div class="update-box">
      <div class="t">La version ${state.latest} est disponible</div>
      ${state.published_at && html`<div class="s">Publiée le ${new Date(state.published_at).toLocaleDateString('fr-FR')}
        ${state.url && html` · <a href=${state.url} target="_blank" rel="noreferrer">notes de version</a>`}</div>`}
      ${state.bundled
        ? html`<button class="btn btn-primary set-install" disabled=${inst.busy} onClick=${install}>
            <${BusyLabel} busy=${inst.busy} idle="Installer et relancer Melos" active="Téléchargement…" /></button>`
        : html`<p class="hint">Elle s’installe depuis l’application Mac.</p>`}
      <${Err} text=${inst.error} />
    </div>`}
  </div>`;
}

function NativeYtDlp() {
  const [st, setSt] = useState(null);
  const act = useAction();
  const native = window.melosNative;
  const hasTool = !!(native && native.ytdlpStatus && native.updateYtdlp);
  useEffect(() => {
    if (!hasTool) return;
    native.ytdlpStatus().then(setSt).catch(() => {});
  }, [hasTool]);
  if (!hasTool) return null;
  const update = () => act.run(async () => {
    const res = await native.updateYtdlp();
    if (!res || res.ok === false) throw new Error((res && res.error) || 'Mise à jour impossible.');
    if (res.status) setSt(res.status);
    toast(res.message || 'Moteur de téléchargement à jour.');
  });
  const checked = st && st.checked_at ? relDays(st.checked_at) : '';
  const updated = st && st.updated_at ? relDays(st.updated_at) : '';
  const when = (rel) => (/^\d/.test(rel) ? `le ${rel}` : rel);
  const sub = checked ? `À jour, vérifié ${when(checked)}.`
    : updated ? `Mis à jour ${when(updated)}.`
    : '';
  return html`<${Row} stack title="Moteur de téléchargement" sub=${sub} error=${act.error}>
    <button class="btn btn-sm btn-secondary" disabled=${act.busy} onClick=${update}>
      <${BusyLabel} busy=${act.busy} idle="Mettre à jour" active="En cours…" />
    </button>
  </${Row}>`;
}

function LoginItem() {
  const native = window.melosNative && window.melosNative.loginItem;
  const [on, setOn] = useState(null);
  useEffect(() => { if (native) window.melosNative.loginItem().then(setOn).catch(() => {}); }, []);
  if (!native) return null;
  return html`<${SwitchRow} title="Ouvrir à la connexion" sub="Melos se lance avec ta session sur le Mac." on=${on === true}
    onToggle=${async () => { setOn(await window.melosNative.setLoginItem(!on)); }} />`;
}

function ApplicationPage() {
  const native = window.melosNative || {};
  return html`
    <${Group} title="Mises à jour">
      <${NativeAppUpdate} />
      <${NativeYtDlp} />
    </${Group}>
    <${Group} title="Sur ce Mac">
      <${LoginItem} />
      ${native.restartAgent && html`<${Row} title="Agent de téléchargement" sub="Relance la synchronisation avec la file d’attente.">
        <button class="btn btn-sm btn-secondary" onClick=${() => { native.restartAgent(); toast('Agent relancé'); }}>Relancer</button>
      </${Row}>`}
      ${native.runBackup && html`<${Row} title="Sauvegarde locale" sub="Enregistre une copie JSON de tes playlists et favoris.">
        <button class="btn btn-sm btn-secondary" onClick=${() => native.runBackup()}>Sauvegarder</button>
      </${Row}>`}
      ${native.configureCloud && html`<${Row} title="Connexion Melos Cloud" sub="Modifie l’adresse du serveur ou le jeton.">
        <button class="btn btn-sm btn-secondary" onClick=${() => native.configureCloud()}>Configurer</button>
      </${Row}>`}
    </${Group}>`;
}

// ------------------------------------------------------------------ Sécurité
function SecurityPage() {
  const [items, setItems] = useState(null);
  const [name, setName] = useState('');
  const act = useAction();
  const load = () => listPasskeys().then(setItems).catch(() => setItems([]));
  useEffect(() => { load(); }, []);
  const add = async (e) => {
    e.preventDefault();
    const label = name.trim() || (APPLE_TOUCH ? 'iPhone' : 'Mac');
    const created = await act.run(() => registerPasskey(label));
    if (created) {
      setName('');
      toast('Clé Face ID / Touch ID ajoutée');
      load();
    }
  };
  const remove = async (id) => {
    await act.run(() => deletePasskey(id));
    toast('Clé retirée');
    load();
  };
  return html`
    <${Group} title="Face ID et Touch ID">
      ${passkeySupported() ? html`<div class="li col">
        <form class="set-line" onSubmit=${add}>
          <input class="input grow" value=${name} onInput=${(e) => setName(e.target.value)} placeholder="Nom de l’appareil (ex. iPhone)" aria-label="Nom de l’appareil" />
          <button class="btn btn-sm btn-primary" type="submit" disabled=${act.busy}>Ajouter</button>
        </form>
        <${Err} text=${act.error} />
      </div>` : html`<div class="li"><div class="s">Face ID / Touch ID n’est pas disponible dans ce navigateur.</div></div>`}
      ${(items || []).map((pk) => html`<${Row} key=${pk.id} title=${pk.device_name} sub=${pk.last_used_at ? `Utilisée ${relDays(pk.last_used_at)}` : `Ajoutée ${relDays(pk.created_at)}`}>
        <button class="btn btn-sm btn-secondary" disabled=${act.busy} onClick=${() => remove(pk.id)}>Retirer</button>
      </${Row}>`)}
      ${items && items.length === 0 && html`<div class="li"><div class="s">Aucune clé enregistrée pour l’instant.</div></div>`}
    </${Group}>
    <${Group} title="Session">
      <${Row} title="Déconnexion" sub="Ferme la session sur cet appareil.">
        <button class="btn btn-sm btn-secondary" onClick=${logout}>Se déconnecter</button>
      </${Row}>
    </${Group}>`;
}

// ------------------------------------------------------------------ Lecture
function Retention({ days, onSaved }) {
  const [value, setValue] = useState(String(days));
  const act = useAction();
  const dirty = value !== String(days);
  const save = async (e) => {
    e.preventDefault();
    const r = await act.run(() => api.patch('/api/settings', { radar_days: Number(value) }));
    if (r) { toast('Durée enregistrée'); onSaved(); }
  };
  return html`<${Row} stack title="Écoutes de passage"
      sub="Sans like ni playlist, un titre écouté part à la Corbeille après ce délai sans nouvelle écoute. Ta musique importée reste."
      error=${act.error}>
    <form class="set-days" noValidate onSubmit=${save}>
      <input class="input num" type="number" min="7" max="365" inputmode="numeric" value=${value}
        onInput=${(e) => setValue(e.target.value)} aria-label="Nombre de jours" />
      <span class="muted">jours</span>
      ${dirty && html`<button class="btn btn-sm btn-primary" type="submit" disabled=${act.busy}>OK</button>`}
    </form>
  </${Row}>`;
}

function PlaybackPage({ s, reload }) {
  return html`<${Group} note="Ta file d’attente est la même sur tous tes appareils.">
    ${!APPLE_TOUCH && html`<${SwitchRow} title="Volume égal d’un titre à l’autre" on=${s.normalize_volume !== false}
      onToggle=${async () => { const on = s.normalize_volume === false; await api.patch('/api/settings', { normalize_volume: on }); setNormalize(on); reload(); }} />`}
    <${Retention} key=${s.radar_days} days=${s.radar_days} onSaved=${reload} />
    <${LinkRow} href=${link('/historique')} title="Historique d’écoute" />
  </${Group}>`;
}

// ------------------------------------------------------------------ Apparence
function AppearancePage({ reload }) {
  const active = useStore(ui, (st) => st.mixArtStyle);
  const act = useAction();
  const choose = async (id) => {
    if (id === active) return;
    setMixArtStyle(id);
    const r = await act.run(() => api.patch('/api/settings', { mix_art_style: id }));
    if (r) { reload(); toast('Pochettes mises à jour'); }
  };
  return html`<${Group} title="Pochettes des mix" note="Le choix s’applique sur ton iPhone et ton Mac.">
    <div class="art-packs" role="radiogroup" aria-label="Pochettes des mix">
      ${MIX_ART_PACKS.map((p) => {
        const on = active === p.id;
        return html`<button key=${p.id} type="button" role="radio" aria-checked=${on ? 'true' : 'false'}
          class=${'art-pack' + (on ? ' active' : '')} onClick=${() => choose(p.id)}>
          <div class=${'art-pack-thumb' + (p.preview ? '' : ' classic')}>
            ${p.preview
              ? html`<img src=${p.preview} alt="" loading="eager" decoding="async" />`
              : html`<svg viewBox="0 0 100 116" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
                  <rect width="100" height="116" fill="#ff5b3a" />
                  <circle cx="74" cy="100" r="32" fill="#3e63ff" />
                  <circle cx="52" cy="76" r="10" fill="none" stroke="#ff4dae" stroke-width="5" />
                  <circle cx="80" cy="18" r="5" fill="#ffc83d" />
                </svg>`}
            ${on && html`<span class="art-pack-check" aria-hidden="true"><${Icon} name="check" /></span>`}
          </div>
          <span class="art-pack-name">${p.name}</span>
          <span class="art-pack-desc">${p.desc}</span>
        </button>`;
      })}
    </div>
    <${Err} text=${act.error} />
  </${Group}>`;
}

// ------------------------------------------------------------------ page d’entrée
function Index({ s }) {
  const mac = isMacApp();
  const artStyle = useStore(ui, (st) => st.mixArtStyle);
  const packName = (MIX_ART_PACKS.find((p) => p.id === artStyle) || MIX_ART_PACKS[0]).name;
  const [upd, setUpd] = useState(null);
  useEffect(() => {
    if (mac && window.melosNative.checkAppUpdate) {
      window.melosNative.checkAppUpdate(false).then(setUpd).catch(() => {});
    }
  }, [mac]);
  const disk = s.disk || {};
  const macVer = (window.melosNative && window.melosNative.version) || s.version;
  const summary = {
    musique: `${fmtBytes(disk.library_bytes || 0)} · ${plural(disk.track_count || 0, 'titre', 'titres')}`,
    lecture: `Écoutes de passage gardées ${s.radar_days} jours`,
    apparence: `Pochettes : ${packName}`,
    securite: 'Face ID, Touch ID et session',
    application: html`Melos ${macVer}${upd && upd.available ? html` · <span class="set-new">${upd.latest} disponible</span>` : ''}`,
  };
  const shown = SECTIONS.filter((sec) => !sec.macOnly || mac);
  return html`<${Group}>
    ${shown.map((sec) => html`<${LinkRow} key=${sec.key} href=${link('/reglages?s=' + sec.key)} title=${sec.title} sub=${summary[sec.key]} />`)}
    ${offlineSupported() && html`<${DeviceLink} />`}
  </${Group}>`;
}

function DeviceLink() {
  const kept = useStore(offlineStore, (st) => ({ n: Object.keys(st.tracks).length, bytes: keptBytes(st) }));
  return html`<${LinkRow} href=${link('/appareil')} title=${device().here}
    sub=${kept.n ? `${plural(kept.n, 'titre', 'titres')} · ${fmtBytes(kept.bytes)}` : 'Rien pour l’instant'} />`;
}

const PAGES = { musique: MusicPage, lecture: PlaybackPage, apparence: AppearancePage, securite: SecurityPage, application: ApplicationPage };

export function SettingsView({ query }) {
  const { data, error, loading, reload } = useApi('/api/settings', { watchLibrary: false });
  const key = query && query.get('s');
  const section = key && PAGES[key] && (key !== 'application' || isMacApp()) ? SECTIONS.find((sec) => sec.key === key) : null;
  const Page = section ? PAGES[section.key] : null;
  return html`
    <header class="topbar"><h1 class="page-title grow">${section ? section.title : 'Réglages'}</h1></header>
    ${loading && !data ? html`<${Loader} />` : error && !data ? html`<${ErrorNotice} error=${error} retry=${reload} />`
      : Page ? html`<${Page} s=${data} reload=${reload} />` : html`<${Index} s=${data} />`}
  `;
}
