// Réglages : dossier musique, espace utilisé, yt-dlp, radar, Spotify, adresses pour l’iPhone.
import { html, useState, useEffect } from '../h.js';
import { Icon } from '../icons.js';
import { api } from '../api.js';
import { toast, toastError, openSheet, closeSheet } from '../store.js';
import { useApi, Loader, ErrorNotice } from '../ui.js';
import { openImport } from './library.js';
import { fmtBytes, plural, relDays, pathParts } from '../fmt.js';

function Path({ value, style }) {
  return html`<span class="path" style=${style}>${pathParts(value).map((part) => html`${part}<wbr />`)}</span>`;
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

function Group({ title, children }) {
  return html`<section class="section" style=${{ padding: 0 }}><h2 class="sec-title" style=${{ padding: '0 var(--gutter)', marginBottom: '12px' }}>${title}</h2>
    <div class="list">${children}</div></section>`;
}

function MusicDirSheet({ current, onSaved }) {
  const [path, setPath] = useState(current || '');
  const [busy, setBusy] = useState(false);
  const save = async (e) => {
    e && e.preventDefault();
    setBusy(true);
    try { const s = await api.patch('/api/settings', { music_dir: path }); toast('Dossier musique enregistré'); onSaved(s); closeSheet(); }
    catch (err) { toastError(err); }
    setBusy(false);
  };
  const native = window.melosNative && window.melosNative.pickFolder;
  return html`<h2>Dossier musique</h2>
    <form class="body" onSubmit=${save}>
      <p>Les titres téléchargés arrivent ici, rangés par artiste et album. Les morceaux déjà présents restent où ils sont.</p>
      ${native && html`<button type="button" class="btn btn-secondary" onClick=${async () => { const p = await window.melosNative.pickFolder(); if (p) setPath(p); }}><${Icon} name="folder" />Choisir sur le Mac…</button>`}
      <input class="input" value=${path} onInput=${(e) => setPath(e.target.value)} aria-label="Chemin du dossier musique" autocapitalize="none" autocorrect="off" spellcheck=${false} />
      <div class="actions-row" style=${{ padding: 0 }}>
        <button type="button" class="btn btn-secondary" onClick=${closeSheet}>Annuler</button>
        <button type="submit" class="btn btn-primary" disabled=${!path || busy}>Enregistrer</button>
      </div>
    </form>`;
}

function Disk({ disk }) {
  if (!disk) return null;
  const total = disk.total_bytes || 1;
  const used = total - (disk.free_bytes || 0);
  const lib = disk.library_bytes || 0;
  return html`<div class="li col">
    <div class="t">${fmtBytes(lib)} de musique · ${plural(disk.track_count || 0, 'titre', 'titres')}</div>
    <div class="meter" style=${{ margin: '10px 0 6px' }} aria-hidden="true">
      <i style=${{ width: `${Math.max(0.5, (lib / total) * 100)}%`, background: 'var(--soleil)' }}></i>
      <i style=${{ width: `${Math.max(0, ((used - lib) / total) * 100)}%`, background: 'var(--line-2)' }}></i>
    </div>
    <div class="legend"><span><i style=${{ background: 'var(--soleil)' }}></i>Musique de Melos</span><span><i style=${{ background: 'var(--line-2)' }}></i>Autres fichiers</span><span><i style=${{ background: 'var(--raised-2)' }}></i>Libre : ${fmtBytes(disk.free_bytes)}</span></div>
    ${disk.managed_bytes ? html`<div class="s" style=${{ marginTop: '6px' }}>Dont ${fmtBytes(disk.managed_bytes)} téléchargés par Melos, le reste importé de tes dossiers.</div>` : ''}
  </div>`;
}

function YtDlp({ y, reload }) {
  const [busy, setBusy] = useState(false);
  const job = y.job;
  const running = job && job.status === 'running';
  useEffect(() => {
    if (!running) return undefined;
    const t = setInterval(reload, 1500);
    return () => clearInterval(t);
  }, [running]);
  const update = async () => { setBusy(true); try { await api.post('/api/settings/ytdlp/update'); reload(); } catch (err) { toastError(err); } setBusy(false); };
  const restart = async () => {
    try { await api.post('/api/settings/restart'); toast('Melos redémarre…'); setTimeout(() => location.reload(), 4000); }
    catch (err) { toastError(err); }
  };
  return html`<div class="li">
    <div><div class="t">yt-dlp ${y.version || ''}</div>
      <div class="s">${running ? 'Mise à jour en cours…'
        : job && job.message ? job.message
        : y.last_update_at ? `Dernière vérification ${relDays(y.last_update_at)}. Une vérification automatique a lieu chaque semaine.`
        : 'L’outil qui télécharge l’audio. YouTube change souvent : une mise à jour règle la plupart des échecs.'}</div></div>
    ${y.restart_required ? html`<button class="btn btn-sm btn-primary" onClick=${restart}><${Icon} name="refresh" />Relancer Melos</button>`
      : html`<button class="btn btn-sm btn-secondary" disabled=${busy || running} onClick=${update}>${running ? 'En cours…' : 'Mettre à jour'}</button>`}
  </div>`;
}

function SpotifyCreds({ s, onSaved }) {
  const [id, setId] = useState((s && s.client_id) || '');
  const [secret, setSecret] = useState('');
  const [busy, setBusy] = useState(false);
  const save = async (e) => {
    e.preventDefault(); setBusy(true);
    try { const res = await api.patch('/api/settings', { spotify_client_id: id, spotify_client_secret: secret }); setSecret(''); toast('Identifiants Spotify enregistrés'); onSaved(res); }
    catch (err) { toastError(err); }
    setBusy(false);
  };
  return html`<form class="li col" onSubmit=${save}>
    <div class="t">Identifiants de l’API Spotify (facultatif)</div>
    <div class="s">Sans eux, le lien d’une playlist publique donne ses 100 premiers titres, et un export CSV donne tout. Avec eux, le lien donne la playlist entière, ISRC compris.
      ${s && s.configured ? ' Identifiants enregistrés.' : ''}</div>
    <div style=${{ display: 'grid', gap: '8px', marginTop: '10px' }}>
      <input class="input" placeholder="Client ID" value=${id} onInput=${(e) => setId(e.target.value)} autocapitalize="none" autocorrect="off" spellcheck=${false} aria-label="Client ID Spotify" />
      <input class="input" type="password" placeholder=${s && s.configured ? 'Secret enregistré (laisser vide pour le garder)' : 'Client secret'} value=${secret}
        onInput=${(e) => setSecret(e.target.value)} autocomplete="off" aria-label="Client secret Spotify" />
      <div><button class="btn btn-sm btn-secondary" type="submit" disabled=${busy}>Enregistrer</button></div>
    </div>
  </form>`;
}

function Service() {
  const [st, setSt] = useState(null);
  const load = async () => { try { setSt(await api.get('/api/service')); } catch (err) { setSt(null); } };
  useEffect(() => { load(); }, []);
  if (!st || !st.available) return null;
  const toggle = async () => {
    try {
      const r = st.enabled ? await api.post('/api/service/uninstall') : await api.post('/api/service/install');
      setSt(r);
      toast(r.enabled ? 'Le serveur tournera même application fermée' : 'Serveur permanent désactivé');
    } catch (err) { toastError(err); }
  };
  const pending = st.enabled && !st.running;
  return html`<div class="li"><div><div class="t">Serveur permanent</div>
    <div class="s">Melos reste en marche même application fermée, et redémarre seul après un plantage ou un redémarrage du Mac. ${pending ? 'Il prendra la main dès que l’application se ferme.' : ''}</div></div>
    <button class="switch" role="switch" aria-checked=${st.enabled ? 'true' : 'false'} aria-label="Serveur permanent" onClick=${toggle}></button></div>`;
}

function LoginItem() {
  const native = window.melosNative && window.melosNative.loginItem;
  const [on, setOn] = useState(null);
  useEffect(() => { if (native) window.melosNative.loginItem().then(setOn).catch(() => {}); }, []);
  if (!native) return null;
  return html`<div class="li"><div><div class="t">Ouvrir à la connexion</div><div class="s">Melos démarre tout seul à l’ouverture de session : après un redémarrage du Mac, l’iPhone retrouve l’accès sans rien faire.</div></div>
    <button class="switch" role="switch" aria-checked=${on === true ? 'true' : 'false'} aria-label="Ouvrir à la connexion"
      onClick=${async () => { try { const v = await window.melosNative.setLoginItem(!on); setOn(v); toast(v ? 'Melos s’ouvrira à la connexion' : 'Ouverture à la connexion désactivée'); } catch (err) { toastError(err); } }}></button></div>`;
}

function Update({ version }) {
  const [state, setState] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = async () => { try { const s = await api.get('/api/update'); setState(s); return s; } catch (err) { return null; } };
  const check = async (silent) => {
    setBusy(true);
    try {
      const s = await api.post('/api/update/check');
      setState(s);
      if (!silent) toast(s.available ? `Melos ${s.latest} est disponible` : s.error || 'Melos est à jour');
    } catch (err) { if (!silent) toastError(err); }
    setBusy(false);
  };
  useEffect(() => {
    load().then((s) => {
      if (!s) return;
      const age = s.checked_at ? Date.now() - new Date(s.checked_at).getTime() : Infinity;
      if (s.bundled && age > 3600 * 1000) check(true);
    });
  }, []);
  const job = state && state.job;
  const running = job && ['downloading', 'verifying', 'unpacking', 'installing'].includes(job.status);
  useEffect(() => {
    if (!running) return undefined;
    const t = setInterval(load, 1200);
    return () => clearInterval(t);
  }, [running]);
  const install = async () => {
    try { const r = await api.post('/api/update/install'); setState((s) => ({ ...s, job: r.job })); }
    catch (err) { toastError(err); }
  };
  const available = state && state.available;
  const done = job && job.status === 'done';
  return html`<div class="li col">
    <div style=${{ display: 'flex', alignItems: 'center', gap: '12px', width: '100%' }}>
      <div style=${{ minWidth: 0, flex: 1 }}>
        <div class="t">Melos ${version}</div>
        <div class="s">${state && state.bundled ? 'Application macOS' : 'Ligne de commande ou navigateur'}</div>
      </div>
      <button class="btn btn-sm btn-secondary" title="Vérifier les mises à jour" aria-label="Vérifier les mises à jour"
        disabled=${busy || running} onClick=${() => check(false)}>
        ${busy && !running ? 'Vérification…' : 'Vérifier'}
      </button>
    </div>
    ${available && html`<div class="update-box">
      <div class="t">La version ${state.latest} est disponible</div>
      ${state.published_at && html`<div class="s">Publiée le ${new Date(state.published_at).toLocaleDateString('fr-FR')}
        · <a href=${state.url} target="_blank" rel="noreferrer">notes de version</a></div>`}
      ${state.bundled
        ? html`<button class="btn btn-primary" style=${{ marginTop: '10px' }} disabled=${running} onClick=${install}>Installer et relancer Melos</button>`
        : html`<p class="hint">La mise à jour automatique se fait depuis l’application macOS. Ici, récupère la version sur la page des releases.</p>`}
    </div>`}
    ${running && html`<div style=${{ marginTop: '10px', width: '100%' }}>
      <div class="meter" aria-hidden="true"><i style=${{ width: `${Math.round((job.progress || 0) * 100)}%`, background: 'var(--soleil)' }}></i></div>
      <div class="s" style=${{ marginTop: '6px' }}>${job.message}</div>
    </div>`}
    ${done && html`<div class="s" style=${{ marginTop: '8px', color: 'var(--menthe)' }}>${job.message}</div>`}
    ${job && job.status === 'error' && html`<div class="s" style=${{ marginTop: '8px', color: 'var(--danger)' }}>${job.message}</div>`}
    ${state && !available && !running && state.checked_at && !state.error && html`
      <div class="s" style=${{ marginTop: '8px' }}>À jour. Dernière vérification le ${new Date(state.checked_at).toLocaleString('fr-FR', { dateStyle: 'short', timeStyle: 'short' })}.</div>`}
    ${state && state.error && !available && html`<div class="s" style=${{ marginTop: '8px', color: 'var(--ink-3)' }}>${state.error}</div>`}
  </div>`;
}

export function SettingsView() {
  const { data, error, loading, reload } = useApi('/api/settings', { watchLibrary: false });
  const [days, setDays] = useState(null);
  if (loading && !data) return html`<${Loader} />`;
  if (error && !data) return html`<${ErrorNotice} error=${error} retry=${reload} />`;
  const s = data;
  const lan = (s.addresses || []).filter((a) => !/127\.0\.0\.1/.test(a.url));
  const phoneUrl = (lan.find((a) => /Tailscale/i.test(a.label)) || lan[0] || {}).url;
  const saveDays = async () => {
    const n = parseInt(days, 10);
    if (!n) return;
    try { await api.patch('/api/settings', { radar_days: n }); toast('Durée du radar enregistrée'); setDays(null); reload(); } catch (err) { toastError(err); }
  };
  return html`
    <header class="topbar">
      <button class="icon-btn back hide-desktop" aria-label="Retour" onClick=${() => history.back()}><${Icon} name="chevron-left" /></button>
      <h1 class="page-title" style=${{ flex: 1 }}>Réglages</h1>
    </header>
    <${Group} title="Musique">
      <div class="li"><div style=${{ minWidth: 0 }}><div class="t">Dossier musique</div><div class="s"><${Path} value=${s.music_dir} /></div></div>
        <button class="btn btn-sm btn-secondary" onClick=${() => openSheet('custom', { label: 'Dossier musique', render: () => html`<${MusicDirSheet} current=${s.music_dir} onSaved=${reload} />` })}>Changer</button></div>
      <${Disk} disk=${s.disk} />
      <div class="li"><div><div class="t">Importer un dossier</div><div class="s">Ajoute la musique déjà présente sur le Mac, sans la déplacer.</div></div>
        <button class="btn btn-sm btn-secondary" onClick=${openImport}>Importer</button></div>
    </${Group}>
    <${Group} title="Téléchargement">
      <${YtDlp} y=${s.ytdlp || {}} reload=${reload} />
      <div class="li"><div><div class="t">Conversion audio</div><div class="s">${s.tools && s.tools.ffmpeg ? 'ffmpeg trouvé : la remise au format iPhone est instantanée.' : s.tools && s.tools.avconvert ? 'avconvert de macOS remet les fichiers au format iPhone, sans réencodage.' : 'Aucun outil de conversion trouvé.'}</div></div><span></span></div>
    </${Group}>
    <${Group} title="Radar">
      <div class="li"><div><div class="t">Garder un titre sans like</div><div class="s">Au-delà, un titre du radar que tu n’as pas liké est supprimé, fichier compris.</div></div>
        <div style=${{ display: 'flex', gap: '6px', alignItems: 'center' }}>
          <input class="input num" style=${{ width: '74px', height: '36px', textAlign: 'right' }} type="number" min="7" max="365" inputmode="numeric"
            value=${days !== null ? days : s.radar_days} onInput=${(e) => setDays(e.target.value)} aria-label="Nombre de jours" />
          <span class="muted">jours</span>
          ${days !== null && html`<button class="btn btn-sm btn-primary" onClick=${saveDays}>OK</button>`}
        </div></div>
    </${Group}>
    <${Group} title="Spotify"><${SpotifyCreds} s=${s.spotify} onSaved=${reload} /></${Group}>
    <${Group} title="Sécurité">
      <div class="li"><div><div class="t">Accès depuis le Wi-Fi local</div><div class="s">Fermé, seuls le Mac et les appareils Tailscale peuvent ouvrir Melos. L’ouvrir permet de s’en servir sur le Wi-Fi de la maison sans Tailscale, mais n’importe qui sur ce réseau pourra alors y entrer.</div></div>
        <button class="switch" role="switch" aria-checked=${s.lan_access ? 'true' : 'false'} aria-label="Accès depuis le Wi-Fi local"
          onClick=${async () => { try { const r = await api.patch('/api/settings', { lan_access: !s.lan_access }); reload(); toast(r.lan_access ? 'Wi-Fi local autorisé' : 'Wi-Fi local fermé : Tailscale seulement'); } catch (err) { toastError(err); } }}></button></div>
      <div class="li"><div><div class="t">Chercher les mises à jour</div><div class="s">Une fois par jour, Melos regarde s’il existe une nouvelle version. Il ne l’installe jamais sans ton clic.</div></div>
        <button class="switch" role="switch" aria-checked=${s.auto_update_check ? 'true' : 'false'} aria-label="Chercher les mises à jour"
          onClick=${async () => { try { const r = await api.patch('/api/settings', { auto_update_check: !s.auto_update_check }); reload(); toast(r.auto_update_check ? 'Recherche quotidienne activée' : 'Recherche quotidienne coupée'); } catch (err) { toastError(err); } }}></button></div>
      <div class="li"><div><div class="t">Mot de passe</div><div class="s">Melos n’en a pas. L’accès repose sur Tailscale, qui n’ouvre rien sur Internet : seuls tes appareils connectés à ton compte peuvent entrer.</div></div><span></span></div>
    </${Group}>
    <${Group} title="Sur l’iPhone">
      <div class="li col">
        <div class="t">Ouvre cette adresse dans Safari, puis Partager › Sur l’écran d’accueil</div>
        <div style=${{ display: 'flex', gap: '16px', alignItems: 'center', flexWrap: 'wrap', marginTop: '10px' }}>
          ${phoneUrl && html`<${QR} text=${phoneUrl} />`}
          <div style=${{ display: 'grid', gap: '6px', minWidth: 0 }}>
            ${(s.addresses || []).map((a) => html`<div><div class="s">${a.label}</div><div style=${{ color: 'var(--ink)', fontSize: '15px', fontWeight: 600 }}>${a.url}</div></div>`)}
            <p class="hint" style=${{ maxWidth: '44ch' }}>Hors de chez toi, installe Tailscale sur le Mac et l’iPhone : l’adresse Tailscale apparaîtra ici.</p>
          </div>
        </div>
      </div>
    </${Group}>
    <${Group} title="Application">
      <${Update} version=${s.version} />
      <${LoginItem} />
      <${Service} />
      <div class="li"><div><div class="t">Garder le Mac éveillé</div>
        <div class="s">Tant que le serveur tourne, le Mac ne s’endort plus tout seul : l’iPhone garde l’accès. Sur batterie, cela vide la batterie plus vite. ${s.keep_awake && !s.keep_awake_active ? 'Le système a refusé la demande.' : ''}</div></div>
        <button class="switch" role="switch" aria-checked=${s.keep_awake ? 'true' : 'false'} aria-label="Garder le Mac éveillé"
          onClick=${async () => { try { const r = await api.patch('/api/settings', { keep_awake: !s.keep_awake }); reload(); toast(r.keep_awake ? 'Le Mac restera éveillé' : 'Le Mac peut s’endormir'); } catch (err) { toastError(err); } }}></button></div>
      <div class="li"><div><div class="t">Fermer la fenêtre garde Melos actif</div><div class="s">Le Mac continue de servir l’iPhone. Seul ⌘Q arrête le serveur, après une confirmation.</div></div><span></span></div>
      <div class="li"><div><div class="t">Données</div><div class="s"><${Path} value=${s.data_dir} /></div></div><span></span></div>
    </${Group}>
  `;
}
