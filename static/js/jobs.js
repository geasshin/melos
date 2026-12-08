// Les longs travaux (import d’un dossier, vérification du radar) qu’un redémarrage du Mac a coupés.
//
// Le serveur garde leur état et dépose une notice `job_interrupted:<nom>`. Ici, cette notice devient
// un toast qui reste jusqu’à un geste : « Relancer » repart du même dossier, la croix l’écarte. Le
// toast n’est acquitté qu’à ce geste, pour qu’un Mac qui redémarre sans personne devant ne le perde
// pas. La relance se suit ensuite dans un toast qui dit l’avancement, puis le résultat.
import { api } from './api.js';
import { toast, toastError, updateToast, hasToast, bumpLibrary } from './store.js';
import { plural } from './fmt.js';

const PREFIX = 'job_interrupted:';
const RESUMABLE = new Set(['interrupted', 'error']);
const POLL_MS = 1000;
const RESULT_MS = 6000;
const count = (n) => new Intl.NumberFormat('fr-FR').format(n);

function folderName(job) {
  const path = String((job && job.path) || '');
  return path.split('/').filter(Boolean).pop() || 'le dossier';
}

// Ce que dit le toast pendant le travail, puis à la fin. Le radar partage `radarResult` avec sa page.
export function radarResult(job) {
  if (job.status === 'error') return { kind: 'error', text: job.error ? `La vérification a échoué : ${job.error}` : 'La vérification a échoué.' };
  const n = job.queued || 0;
  return { kind: 'info', text: n ? `${plural(n, 'titre', 'titres')} en téléchargement` : 'Vérification terminée : rien de neuf' };
}

function importResult(job) {
  if (job.status === 'error') {
    const first = job.errors && job.errors[0];
    return { kind: 'error', text: first ? `L’import s’est arrêté : ${first.message}` : 'L’import s’est arrêté.' };
  }
  // Une relance relit tout le dossier : ce qui était entré avant la coupure revient « déjà là ».
  const parts = [plural(job.imported || 0, 'titre ajouté', 'titres ajoutés')];
  const kept = (job.unchanged || 0) + (job.updated || 0);
  if (kept) parts.push(`${count(kept)} déjà là`);
  if (job.errors && job.errors.length) parts.push(plural(job.errors.length, 'erreur', 'erreurs'));
  return { kind: 'info', text: `Import terminé : ${parts.join(', ')}` };
}

const KINDS = {
  import: {
    // `scanned` est le total trouvé dans le dossier ; l’avancement, ce qui est déjà passé.
    progress: (job) => {
      const seen = (job.imported || 0) + (job.updated || 0) + (job.unchanged || 0) + ((job.errors && job.errors.length) || 0);
      return `Import de ${folderName(job)} en cours` + (job.scanned ? ` · ${count(Math.min(seen, job.scanned))} sur ${count(job.scanned)}` : '…');
    },
    result: importResult,
  },
  radar: {
    progress: (job) => 'Vérification des nouveautés en cours' + (job.checked ? ` · ${plural(job.checked, 'artiste vu', 'artistes vus')}` : '…'),
    result: radarResult,
    after: () => window.dispatchEvent(new Event('melos:downloads')),
  },
};

export function isJobNotice(notice) { return typeof notice.id === 'string' && notice.id.startsWith(PREFIX); }

// Les notices affichées et pas encore acquittées : relire les notices (retour du Mac, app rouverte)
// ne doit pas poser un second toast sur le premier.
const open = new Set();

// `jobs` vient de GET /api/jobs, lu une fois pour toutes les notices du moment.
export function showJobNotice(notice, jobs) {
  if (open.has(notice.id)) return;
  const name = notice.id.slice(PREFIX.length);
  const job = jobs[name];
  open.add(notice.id);
  const ack = () => { open.delete(notice.id); return api.del('/api/notices/' + encodeURIComponent(notice.id)).catch(() => {}); };
  if (!KINDS[name] || !job) {
    // Un travail que l’écran ne sait pas relancer : la phrase seule, comme toute notice.
    toast(notice.message, { duration: notice.message.length > 80 ? 9000 : 5000 });
    ack();
    return;
  }
  // Déjà relancé (depuis l’autre appareil) ou terminé depuis : la notice ne dit plus rien de vrai.
  if (!RESUMABLE.has(job.status)) { ack(); return; }
  toast(notice.message, {
    sticky: true,
    action: { label: 'Relancer', run: () => { ack(); resumeJob(name); } },
    onClose: ack,
  });
}

export async function resumeJob(name) {
  const kind = KINDS[name];
  let job;
  try { job = (await api.post(`/api/jobs/${encodeURIComponent(name)}/resume`)).job; }
  catch (err) { toastError(err); return; }   // le refus du serveur, tel quel
  let id = toast(kind.progress(job || {}), { sticky: true, onClose: () => {} });
  while (job && job.status === 'running') {
    await new Promise((resolve) => setTimeout(resolve, POLL_MS));
    try { job = ((await api.get('/api/jobs')).jobs || {})[name] || job; }
    catch { continue; }   // le Mac se tait un instant : le bandeau le dit, on repasse
    if (job.status === 'running' && hasToast(id)) updateToast(id, { text: kind.progress(job) });
  }
  // Coupé de nouveau par un redémarrage : le serveur a déjà déposé la notice qui le propose encore.
  const result = job && job.status === 'interrupted'
    ? { kind: 'error', text: 'Interrompu de nouveau par un redémarrage du Mac.' }
    : kind.result(job || {});
  // Fermé pendant l’attente : le résultat revient quand même, dans un toast neuf.
  if (hasToast(id)) updateToast(id, { ...result, sticky: false, onClose: null }, RESULT_MS);
  else id = toast(result.text, { kind: result.kind, duration: RESULT_MS });
  bumpLibrary();
  if (kind.after) kind.after();
  return id;
}

