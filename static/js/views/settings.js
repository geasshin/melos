// Réglages : une page d’entrée qui liste cinq sections, et une page par section (#/reglages?s=…).
// Règles d’écriture : une ligne dit ce que le réglage change pour toi, jamais comment il marche ;
// un bloc qui ne se règle pas n’a pas sa place ; une erreur s’affiche sous le geste qui l’a causée.
import { html, useState, useEffect } from '../h.js';
import { Icon } from '../icons.js';
import { api } from '../api.js';
import { passkeySupported, registerPasskey, listPasskeys, deletePasskey, logout } from '../auth.js';
import { toast, openSheet, closeSheet, useStore, ui, setMixArtStyle } from '../store.js';
import { offlineStore, supported as offlineSupported, device, keptBytes } from '../offline.js';
import { useApi, Loader, ErrorNotice, BusyLabel, MIX_ART_PACKS } from '../ui.js';
import { link } from '../router.js';
import { openImport } from './library.js';
import { setNormalize } from '../player.js';
import { APPLE_TOUCH } from '../playerui.js';
import { fmtBytes, plural, relDays, pathParts } from '../fmt.js';

const SECTIONS = [
  { key: 'musique', title: 'Musique' },
  { key: 'lecture', title: 'Lecture' },
  { key: 'apparence', title: 'Apparence' },
  { key: 'securite', title: 'Sécurité', cloudOnly: true },
  { key: 'reseau', title: 'Réseau et appareils', localOnly: true },
  { key: 'application', title: 'Application', localOnly: true },
  { key: 'avance', title: 'Avancé', localOnly: true },
];

// ------------------------------------------------------------------ briques locales
// Un geste qui appelle le serveur : occupé pendant l’appel, message du serveur gardé pour la ligne.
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

function Path({ value }) {
  return html`<span class="path">${pathParts(value).map((part) => html`${part}<wbr />`)}</span>`;
}

function Group({ title, note, children }) {
  return html`<section class="section flush set-group">
    ${title && html`<h2 class="sec-title pad group-title">${title}</h2>`}
    <div class="list">${children}</div>
    ${note && html`<p class="hint pad set-note">${note}</p>`}
  </section>`;
}

// Une ligne de réglage : libellé, conséquence, erreur éventuelle, et la commande à droite.
// `stack` passe la commande sous le texte sur iPhone quand elle est trop large pour la colonne.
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

function QR({ text }) {
  const [svg, setSvg] = useState('');
  useEffect(() => {
    let alive = true;
    import('../vendor/qrcode.mjs').then(({ default: qrcode }) => {
      const q = qrcode(0, 'M'); q.addData(text); q.make();
      if (alive) setSvg(q.createSvgTag({ cellSize: 4, margin: 0, scalable: true }));
    }).catch(() => {});
    return () => { alive = false; };
  }, [text]);
  return html`<div class="qr" aria-label=${`Code QR de ${text}`} role="img" dangerouslySetInnerHTML=${{ __html: svg }}></div>`;
}

// ------------------------------------------------------------------ Musique
function MusicDirSheet({ current, onSaved }) {
  const [path, setPath] = useState(current || '');
  const act = useAction();
  const save = async (e) => {
    if (e) e.preventDefault();
    const s = await act.run(() => api.patch('/api/settings', { music_dir: path }));
    if (s) { toast('Dossier musique enregistré'); onSaved(s); closeSheet(); }
  };
  const native = window.melosNative && window.melosNative.pickFolder;
  return html`<h2>Dossier musique</h2>
    <form class="body" onSubmit=${save}>
      <p>Les prochains téléchargements arriveront ici. Les titres déjà là ne bougent pas.</p>
      ${native && html`<button type="button" class="btn btn-secondary" onClick=${async () => { const p = await window.melosNative.pickFolder(); if (p) setPath(p); }}><${Icon} name="folder" />Choisir sur le Mac…</button>`}
      <input class="input" value=${path} onInput=${(e) => setPath(e.target.value)} aria-label="Chemin du dossier musique" autocapitalize="none" autocorrect="off" spellcheck=${false} />
      <${Err} text=${act.error} />
      <div class="actions-row">
        <button type="button" class="btn btn-secondary" onClick=${closeSheet}>Annuler</button>
        <button type="submit" class="btn btn-primary" disabled=${!path || act.busy}>Enregistrer</button>
      </div>
    </form>`;
}

// L’espace libre se lit en Go entiers : « 42 Go libres », jamais de décimale inutile.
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

function MusicPage({ s, reload }) {
  if (s.mode === 'cloud') {
    const d = s.disk || {};
    const seen = s.agent_last_seen_at ? `Dernier contact ${relDays(s.agent_last_seen_at)}` : 'Pas encore connecté';
    return html`
      <${Group} title="Stockage">
        <${Disk} disk=${d} />
        <${Row} title="Agent du Mac" sub=${seen} />
      </${Group}>`;
  }
  return html`
    <${Group}>
      <${Row} title="Dossier musique" sub=${html`<${Path} value=${s.music_dir} />`}>
        <button class="btn btn-sm btn-secondary" onClick=${() => openSheet('custom', { label: 'Dossier musique', render: () => html`<${MusicDirSheet} current=${s.music_dir} onSaved=${reload} />` })}>Changer</button>
      </${Row}>
      <${Disk} disk=${s.disk} />
      <${Row} title="Importer de la musique" sub="Un dossier ou des fichiers déjà sur le Mac, sans les déplacer.">
        <button class="btn btn-sm btn-secondary" onClick=${openImport}>Importer</button>
      </${Row}>
    </${Group}>
    <${Group} title="Entretien">
      <${LinkRow} href=${link('/sauvegarde')} title="Sauvegarde" />
      <${LinkRow} href=${link('/fichiers')} title="État des fichiers" sub="Titres introuvables, fichiers sans fiche." />
    </${Group}>`;
}

// ------------------------------------------------------------------ Lecture
// La règle réelle (melos/follows.py, apply_retention) : un titre ni liké (ni son album), ni importé,
// ni rangé dans une de tes playlists, que rien n’a touché (like, ajout, écoute) depuis ce délai, part
// à la corbeille du Mac. Elle vaut pour toute écoute, pas seulement pour le Radar.
// La ligne se remonte quand la durée enregistrée change (key) : pas d’effet qui réécrirait la saisie.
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
      sub="Sans like ni playlist, un titre écouté part à la corbeille du Mac après ce délai sans nouvelle écoute. Ta musique importée reste."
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
  // Safari sur iPhone et iPad ignore le volume d’un média : l’interrupteur n’y aurait aucun effet,
  // il ne s’affiche que là où il agit.
  return html`<${Group} note="Ta file d’attente est la même sur tous tes appareils.">
    ${!APPLE_TOUCH && html`<${SwitchRow} title="Volume égal d’un titre à l’autre" on=${s.normalize_volume !== false}
      onToggle=${async () => { const on = s.normalize_volume === false; await api.patch('/api/settings', { normalize_volume: on }); setNormalize(on); reload(); }} />`}
    <${Retention} key=${s.radar_days} days=${s.radar_days} onSaved=${reload} />
    <${LinkRow} href=${link('/historique')} title="Historique d’écoute" />
  </${Group}>`;
}

// ------------------------------------------------------------------ Réseau et appareils
function NetworkPage({ s, reload }) {
  const all = s.addresses || [];
  const remote = all.filter((a) => !/127\.0\.0\.1|localhost/.test(a.url));
  const secure = all.find((a) => a.secure);
  const phoneUrl = (secure || remote[0] || {}).url;
  return html`
    <${Group}>
      <${SwitchRow} title="Accès depuis le Wi-Fi local" on=${s.lan_access}
        sub=${s.lan_access ? 'Tout appareil connecté à ce Wi-Fi peut ouvrir Melos.' : 'Seuls ce Mac et tes appareils Tailscale ouvrent Melos.'}
        onToggle=${async () => { await api.patch('/api/settings', { lan_access: !s.lan_access }); reload(); }} />
    </${Group}>
    <${Group} title="Sur l’iPhone">
      <div class="li col">
        ${secure
          ? html`<div class="s set-lead">Ouvre l’adresse en HTTPS dans Safari, puis Partager › Sur l’écran d’accueil. C’est la seule qui garde la musique sur le téléphone.</div>`
          : html`<div class="s set-lead">Tailscale est coupé sur ce Mac, donc il n’y a pas d’adresse HTTPS en ce moment : le téléphone peut ouvrir Melos, mais pas garder de musique.</div>`}
        <div class="set-phone">
          ${phoneUrl && html`<${QR} text=${phoneUrl} />`}
          <div class="set-addr">
            ${remote.map((a) => html`<div class="set-one">
              <div class="s">${a.label}</div>
              <div class="set-url">${a.url}</div>
              ${a.note && html`<div class="s">${a.note}</div>`}
            </div>`)}
            ${!remote.length && html`<p class="hint">Aucune adresse réseau pour l’instant : ce Mac n’est ni sur un Wi-Fi ni sur Tailscale.</p>`}
          </div>
        </div>
      </div>
    </${Group}>`;
}

// ------------------------------------------------------------------ Application
function Update({ version }) {
  const [state, setState] = useState(null);
  const chk = useAction();
  const inst = useAction();
  const load = async () => { try { const s = await api.get('/api/update'); setState(s); return s; } catch { return null; } };
  useEffect(() => {
    load().then((s) => {
      if (!s) return;
      const age = s.checked_at ? Date.now() - new Date(s.checked_at).getTime() : Infinity;
      if (s.bundled && age > 3600 * 1000) api.post('/api/update/check').then(setState).catch(() => {});
    });
  }, []);
  const job = state && state.job;
  const running = job && ['downloading', 'verifying', 'unpacking', 'installing'].includes(job.status);
  useEffect(() => {
    if (!running) return undefined;
    const t = setInterval(load, 1200);
    return () => clearInterval(t);
  }, [running]);
  const check = () => chk.run(async () => setState(await api.post('/api/update/check')));
  const install = () => inst.run(async () => { const r = await api.post('/api/update/install'); setState((s) => ({ ...s, job: r.job })); });
  const available = state && state.available;
  const line = running ? ''
    : available ? ''
    : state && state.error ? state.error
    : state && state.checked_at ? `À jour, vérifié le ${new Date(state.checked_at).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' })}.`
    : '';
  return html`<div class="li col">
    <div class="set-line">
      <div class="li-main"><div class="t">Melos ${version}</div>${line && html`<div class="s">${line}</div>`}<${Err} text=${chk.error} /></div>
      <button class="btn btn-sm btn-secondary" aria-label="Vérifier les mises à jour" disabled=${chk.busy || running} onClick=${check}>
        <${BusyLabel} busy=${chk.busy} idle="Vérifier" active="Vérification…" />
      </button>
    </div>
    ${available && html`<div class="update-box">
      <div class="t">La version ${state.latest} est disponible</div>
      ${state.published_at && html`<div class="s">Publiée le ${new Date(state.published_at).toLocaleDateString('fr-FR')}
        · <a href=${state.url} target="_blank" rel="noreferrer">notes de version</a></div>`}
      ${state.bundled
        ? html`<button class="btn btn-primary set-install" disabled=${running || inst.busy} onClick=${install}>Installer et relancer Melos</button>`
        : html`<p class="hint">Elle s’installe depuis l’application Mac.</p>`}
      <${Err} text=${inst.error} />
    </div>`}
    ${running && html`<div class="set-progress">
      <div class="meter" aria-hidden="true"><i class="music" style=${{ width: `${Math.round((job.progress || 0) * 100)}%` }}></i></div>
      <div class="s">${job.message}</div>
    </div>`}
    ${job && job.status === 'done' && html`<div class="s set-ok">${job.message}</div>`}
    ${job && job.status === 'error' && html`<${Err} text=${job.message} />`}
  </div>`;
}

function LoginItem() {
  const native = window.melosNative && window.melosNative.loginItem;
  const [on, setOn] = useState(null);
  useEffect(() => { if (native) window.melosNative.loginItem().then(setOn).catch(() => {}); }, []);
  if (!native) return null;
  return html`<${SwitchRow} title="Ouvrir à la connexion" sub="Melos se lance avec ta session sur le Mac." on=${on === true}
    onToggle=${async () => { setOn(await window.melosNative.setLoginItem(!on)); }} />`;
}

// Serveur permanent (melos/service.py) : l’interrupteur l’installe ou le retire ; « Réparer le
// serveur » (POST /api/service/repair, A9) n’apparaît que s’il est installé sans tourner, le seul
// cas où il y a quelque chose à réparer. Un refus du serveur (409 hors de l’application) s’affiche
// sous le bouton, avec son message.
function Service() {
  const [st, setSt] = useState(null);
  const toggle = useAction();
  const repair = useAction();
  useEffect(() => { api.get('/api/service').then(setSt).catch(() => setSt(null)); }, []);
  if (!st || !st.available) return null;
  const flip = () => toggle.run(async () => {
    setSt(st.enabled ? await api.post('/api/service/uninstall') : await api.post('/api/service/install'));
  });
  const fix = async () => {
    const r = await repair.run(() => api.post('/api/service/repair'));
    if (r) { setSt(r); toast(r.running ? 'Le serveur est reparti' : 'Serveur réinstallé'); }
  };
  const stopped = st.enabled && !st.running;
  return html`<div class="li set-service">
    <div class="li-main">
      <div class="t">Serveur permanent</div>
      <div class="s">L’iPhone garde l’accès quand l’application est fermée, et après un redémarrage du Mac.</div>
      <${Err} text=${toggle.error} />
      ${stopped && html`<div class="set-repair">
        <span class="s set-warn">Pas en marche pour l’instant.</span>
        <button class="btn btn-sm btn-secondary" disabled=${repair.busy} onClick=${fix}>
          <${BusyLabel} busy=${repair.busy} idle="Réparer le serveur" active="Réparation…" /></button>
      </div>`}
      <${Err} text=${repair.error} />
    </div>
    <button class="switch" role="switch" aria-checked=${st.enabled ? 'true' : 'false'} aria-label="Serveur permanent"
      aria-busy=${toggle.busy ? 'true' : 'false'} onClick=${() => { if (!toggle.busy) flip(); }}></button>
  </div>`;
}

function ApplicationPage({ s, reload }) {
  return html`<${Group}>
    <${Update} version=${s.version} />
    <${SwitchRow} title="Vérifier chaque jour" sub="Rien ne s’installe sans ton clic." on=${s.auto_update_check}
      onToggle=${async () => { await api.patch('/api/settings', { auto_update_check: !s.auto_update_check }); reload(); }} />
    <${LoginItem} />
    <${Service} />
  </${Group}>`;
}

// ------------------------------------------------------------------ Avancé
// La ligne yt-dlp : le titre dit ce que l’outil fait pour toi, le sous-titre dit l’état, et aucun
// numéro de version ne s’écrit à l’écran (décision d’Aurélien, 10 décembre 2026 : la même version
// s’affichait « 2026.12.06 » au titre et « 2026.12.6 » dans le message du travail terminé). La
// relance ne se lit que dans `restart_required` : le message d’un travail terminé est un souvenir,
// pas un ordre. Testé par tests/test_settings_ytdlp_line.py ; les marqueurs délimitent la fonction
// que le test charge dans Node.
// >8> ytdlp-line
export function ytdlpLine(y = {}, verified = '', updated = '') {
  const job = y.job || null;
  const running = !!(job && job.status === 'running');
  const title = 'Moteur de téléchargement';
  const when = (rel) => (/^\d/.test(rel) ? `le ${rel}` : rel);
  if (running) {
    return { title, sub: 'Mise à jour en cours…', action: 'En cours…', restart: false, running: true };
  }
  if (y.restart_required) {
    return { title, sub: 'Mise à jour installée, relance Melos pour l’utiliser.', action: 'Relancer Melos',
      restart: true, running: false };
  }
  if (job && job.status === 'error' && job.message) {
    return { title, sub: job.message, action: 'Mettre à jour', restart: false, running: false };
  }
  if (job && job.status === 'interrupted') {
    return { title, sub: 'Mise à jour interrompue.', action: 'Mettre à jour', restart: false, running: false };
  }
  if (verified) {
    return { title, sub: `À jour, vérifié ${when(verified)}.`, action: 'Mettre à jour', restart: false,
      running: false };
  }
  if (updated) {
    return { title, sub: `Mis à jour ${when(updated)}.`, action: 'Mettre à jour', restart: false, running: false };
  }
  return { title, sub: '', action: 'Mettre à jour', restart: false, running: false };
}
// <8< ytdlp-line

function YtDlp({ y, reload }) {
  const act = useAction();
  const job = y.job;
  const line = ytdlpLine(y, job && job.finished_at ? relDays(job.finished_at) : '',
    y.last_update_at ? relDays(y.last_update_at) : '');
  const running = line.running;
  useEffect(() => {
    if (!running) return undefined;
    const t = setInterval(reload, 1500);
    return () => clearInterval(t);
  }, [running]);
  const update = () => act.run(async () => { await api.post('/api/settings/ytdlp/update'); reload(); });
  const restart = () => act.run(async () => { await api.post('/api/settings/restart'); toast('Melos redémarre…'); setTimeout(() => location.reload(), 4000); });
  return html`<${Row} stack title=${line.title} sub=${line.sub} error=${act.error}>
    ${line.restart
      ? html`<button class="btn btn-sm btn-primary" disabled=${act.busy} onClick=${restart}><${Icon} name="refresh" />${line.action}</button>`
      : html`<button class="btn btn-sm btn-secondary" disabled=${act.busy || running} onClick=${update}><${BusyLabel} busy=${act.busy || running} idle=${line.action} active="En cours…" /></button>`}
  </${Row}>`;
}

function AdvancedPage({ s, reload }) {
  const tools = s.tools || {};
  return html`<${Group}>
    <${YtDlp} y=${s.ytdlp || {}} reload=${reload} />
    ${!tools.ffmpeg && !tools.avconvert && html`<${Row} title="Conversion audio introuvable" sub="Les téléchargements peuvent échouer." />`}
  </${Group}>`;
}

function AppearancePage({ s, reload }) {
  const active = useStore(ui, (st) => st.mixArtStyle);
  const isCloud = s.mode === 'cloud';
  const act = useAction();
  const choose = async (id) => {
    if (id === active) return;
    setMixArtStyle(id);
    if (isCloud) {
      const r = await act.run(() => api.patch('/api/settings', { mix_art_style: id }));
      if (r) { reload(); toast('Pochettes mises à jour'); }
    } else {
      toast('Pochettes mises à jour');
    }
  };
  return html`<${Group} title="Pochettes des mix" note=${isCloud ? 'Le choix s’applique sur ton iPhone et ton Mac.' : undefined}>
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
  const isCloud = s.mode === 'cloud';
  const artStyle = useStore(ui, (st) => st.mixArtStyle);
  const packName = (MIX_ART_PACKS.find((p) => p.id === artStyle) || MIX_ART_PACKS[0]).name;
  const [upd, setUpd] = useState(null);
  useEffect(() => { if (!isCloud) api.get('/api/update').then(setUpd).catch(() => {}); }, [isCloud]);
  const disk = s.disk || {};
  const y = s.ytdlp || {};
  const summary = {
    musique: `${fmtBytes(disk.library_bytes || 0)} · ${plural(disk.track_count || 0, 'titre', 'titres')}`,
    lecture: `Écoutes de passage gardées ${s.radar_days} jours`,
    apparence: `Pochettes : ${packName}`,
    securite: 'Face ID, Touch ID et session',
    reseau: s.lan_access ? 'Wi-Fi local ouvert' : 'Wi-Fi local fermé',
    application: html`Melos ${s.version}${upd && upd.available ? html` · <span class="set-new">${upd.latest} disponible</span>` : ''}`,
    avance: y.restart_required ? 'Mise à jour installée, relance nécessaire' : 'Moteur de téléchargement',
  };
  const shown = SECTIONS.filter((sec) => (isCloud ? !sec.localOnly : !sec.cloudOnly));
  return html`<${Group}>
    ${shown.map((sec) => html`<${LinkRow} key=${sec.key} href=${link('/reglages?s=' + sec.key)} title=${sec.title} sub=${summary[sec.key]} />`)}
    ${offlineSupported() && html`<${DeviceLink} />`}
  </${Group}>`;
}

// La musique gardée sur cet appareil : son écran a son entrée ici comme dans la Bibliothèque.
function DeviceLink() {
  const kept = useStore(offlineStore, (s) => ({ n: Object.keys(s.tracks).length, bytes: keptBytes(s) }));
  return html`<${LinkRow} href=${link('/appareil')} title=${device().here}
    sub=${kept.n ? `${plural(kept.n, 'titre', 'titres')} · ${fmtBytes(kept.bytes)}` : 'Rien pour l’instant'} />`;
}

const PAGES = { musique: MusicPage, lecture: PlaybackPage, apparence: AppearancePage, securite: SecurityPage, reseau: NetworkPage, application: ApplicationPage, avance: AdvancedPage };

export function SettingsView({ query }) {
  const { data, error, loading, reload } = useApi('/api/settings', { watchLibrary: false });
  const key = query && query.get ? query.get('s') : null;
  const section = SECTIONS.find((sec) => sec.key === key);
  const Page = section ? PAGES[section.key] : null;
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  return html`<div class="set-col" key=${section ? section.key : 'index'}>
    <header class="topbar"><h1 class="page-title">${section ? section.title : 'Réglages'}</h1></header>
    ${Page ? html`<${Page} s=${data} reload=${reload} />` : html`<${Index} s=${data} />`}
  </div>`;
}
