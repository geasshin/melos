// Sauvegarde : archives de la base et des pochettes, écrites par le Mac dans le dossier de données.
import { html, useState } from '../h.js';
import { Icon } from '../icons.js';
import { api } from '../api.js';
import { toast, toastError, openSheet } from '../store.js';
import { useApi, TopBar, Loader, ErrorNotice, BusyLabel } from '../ui.js';
import { link } from '../router.js';
import { fmtBytes, plural, pathParts } from '../fmt.js';

function Path({ value }) {
  return html`<span class="path">${pathParts(value).map((part) => html`${part}<wbr />`)}</span>`;
}

function fileName(path) { return String(path || '').split('/').pop(); }
function folderOf(path) { const p = String(path || ''); return p.slice(0, p.lastIndexOf('/')); }

function when(iso) {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso || '';
  return d.toLocaleString('fr-FR', { day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}

function Archive({ item }) {
  const [busy, setBusy] = useState(false);
  const name = fileName(item.archive);
  const check = async () => {
    setBusy(true);
    try {
      const m = await api.post('/api/backup/inspect', { path: item.archive });
      toast(`Archive lisible : ${plural(m.tracks, 'titre', 'titres')}, ${plural(m.covers || 0, 'pochette', 'pochettes')}, Melos ${m.app_version}`);
    } catch (err) { toastError(err); }
    setBusy(false);
  };
  const askRestore = () => openSheet('confirm', {
    title: 'Restaurer cette sauvegarde ?',
    text: `La bibliothèque revient à l’état du ${when(item.created_at)} ; une sauvegarde de l’état actuel est faite avant.`,
    confirmLabel: 'Restaurer',
    onConfirm: async () => {
      try {
        await api.post('/api/backup/restore', { name });
        location.reload();
      } catch (err) { toastError(err); }
    },
  });
  return html`<div class="li">
    <div class="li-main"><div class="t">${when(item.created_at)}</div>
      <div class="s"><span class="num">${fmtBytes(item.size)}</span> · ${name}</div></div>
    <div style=${{ display: 'flex', gap: 'var(--s-4)' }}>
      <button class="btn btn-sm btn-ghost" disabled=${busy} onClick=${check}><${BusyLabel} busy=${busy} idle="Vérifier" active="Lecture…" /></button>
      <button class="btn btn-sm btn-secondary" onClick=${askRestore}>Restaurer</button>
    </div>
  </div>`;
}

export function BackupView() {
  const list = useApi('/api/backup', { watchLibrary: false });
  const settings = useApi('/api/settings', { watchLibrary: false });
  const [busy, setBusy] = useState(false);
  const items = (list.data && list.data.items) || [];
  const folder = items.length ? folderOf(items[0].archive) : settings.data && settings.data.data_dir ? settings.data.data_dir + '/backups' : '';
  const auto = !!(settings.data && settings.data.auto_backup);
  const save = async () => {
    setBusy(true);
    try {
      const r = await api.post('/api/backup');
      toast(`Sauvegarde écrite (${fmtBytes(r.size)})`);
      list.reload();
    } catch (err) { toastError(err); }
    setBusy(false);
  };
  const toggleAuto = async () => {
    try {
      const r = await api.patch('/api/settings', { auto_backup: !auto });
      settings.reload();
      toast(r.auto_backup ? 'Sauvegarde automatique activée' : 'Sauvegarde automatique coupée');
    } catch (err) { toastError(err); }
  };
  return html`<${TopBar} title="Sauvegarde" back />
    <div class="view-lead">
      <p>Une sauvegarde copie la base (bibliothèque, playlists, likes, écoutes, réglages) et les pochettes dans une archive zip. Les fichiers audio n’y entrent pas : ils restent dans le dossier musique. Melos garde les cinq dernières archives.</p>
    </div>
    <div class="view-actions">
      <button class="btn btn-primary" disabled=${busy} onClick=${save}><${Icon} name="download" /><${BusyLabel} busy=${busy} idle="Sauvegarder maintenant" active="Sauvegarde…" /></button>
    </div>
    <section class="section flush">
      <div class="section-head pad"><h2 class="sec-title">Archives</h2>
        ${items.length > 0 && html`<span class="muted">${plural(items.length, 'archive', 'archives')}</span>`}</div>
      ${list.loading && !list.data ? html`<${Loader} />`
        : list.error && !list.data ? html`<${ErrorNotice} error=${list.error} retry=${list.reload} />`
        : html`<div class="list">
          ${items.map((it) => html`<${Archive} key=${it.archive} item=${it} />`)}
          ${!items.length && html`<div class="li"><div><div class="t">Aucune sauvegarde pour l’instant</div>
            <div class="s">La première prend quelques secondes.</div></div><span></span></div>`}
          ${folder && html`<div class="li col"><div><div class="t">Dossier des archives</div>
            <div class="s"><${Path} value=${folder} /></div></div></div>`}
        </div>`}
    </section>
    <section class="section flush">
      <div class="section-head pad"><h2 class="sec-title">Automatique</h2></div>
      <div class="list"><div class="li">
        <div><div class="t">Sauvegarde automatique chaque semaine</div></div>
        <button class="switch" role="switch" aria-checked=${auto ? 'true' : 'false'}
          aria-label="Sauvegarde automatique chaque semaine" onClick=${toggleAuto}></button>
      </div></div>
    </section>`;
}

// Groupe ajouté en bas des Réglages par la coque (app.js), sans toucher views/settings.js.
export function MaintenanceGroup() {
  return html`<section class="section flush">
    <h2 class="sec-title pad group-title">Entretien</h2>
    <div class="list">
      <a class="li li-link" href=${link('/sauvegarde')}><div><div class="t">Sauvegarde</div><div class="s">Archiver la base et les pochettes, voir les archives.</div></div><${Icon} name="chevron-right" /></a>
      <a class="li li-link" href=${link('/fichiers')}><div><div class="t">État des fichiers</div><div class="s">Morceaux introuvables et fichiers sans fiche dans le dossier musique.</div></div><${Icon} name="chevron-right" /></a>
      <a class="li li-link" href=${link('/historique')}><div><div class="t">Historique d’écoute</div><div class="s">Ce qui a joué, jour par jour.</div></div><${Icon} name="chevron-right" /></a>
    </div>
  </section>`;
}
