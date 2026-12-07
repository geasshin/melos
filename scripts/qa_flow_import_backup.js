// Parcours réel : importer un dossier par l’interface, attendre la fin, vérifier le compte de titres,
// puis déclencher une sauvegarde depuis les réglages et voir l’archive nommée. Le dossier importé est
// « import4 » : les quatre pistes de « Album 09 » par « Artiste 02 », absentes de la bibliothèque
// fictive de 32 titres. Le premier passage ajoute 4 titres ; un second les reconnaît (inchangés).
async (page) => {
  const BASE = 'http://127.0.0.1:8784';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/melos-wt/parcours-data/shots';
  const IMPORT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/melos-wt/parcours-data/import4';
  const log = [];
  const assert = (ok, message) => { if (!ok) throw new Error(message); };
  const browser = page.context().browser();
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
  const p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', (e) => errors.push(String(e)));
  const api = (path) => p.evaluate(async (u) => (await fetch(u)).json(), BASE + path);
  const toastText = () => p.evaluate(() => [...document.querySelectorAll('.toast')].map((t) => t.textContent).join(' | '));

  await p.goto(`${BASE}/?dev#/`);
  await p.waitForTimeout(400);
  const before = await api('/api/home');
  const initial = before.track_count;

  // 1. importer le dossier par la feuille d’import de la bibliothèque.
  await p.goto(`${BASE}/?dev#/bibliotheque?import=1`);
  await p.waitForFunction(() => document.querySelector('.sheet h2') && document.querySelector('.sheet h2').textContent === 'Importer un dossier', null, { timeout: 10000 });
  // Le premier listage du dossier personnel arrive après l’ouverture : il écrase un chemin saisi
  // trop tôt. On attend qu’il soit là avant de remplacer le chemin.
  await p.waitForFunction(() => document.querySelectorAll('.sheet .folder-list button').length > 0, null, { timeout: 10000 });
  await p.fill('.sheet input.input', IMPORT);
  await p.click('.sheet button:has-text("Ouvrir")');
  await p.waitForFunction((path) => { const i = document.querySelector('.sheet input.input'); return i && i.value === path && [...document.querySelectorAll('.sheet .folder-list button')].some((b) => b.textContent.includes('Artiste 02')); }, IMPORT, { timeout: 10000 });
  await p.click('.sheet button:has-text("Importer ce dossier")');
  await p.waitForFunction(() => !!document.querySelector('.sheet .list'), null, { timeout: 10000 });

  let job = null;
  for (let i = 0; i < 120; i += 1) {
    const state = await api('/api/library/import');
    job = state.job;
    if (job && job.status !== 'running') break;
    await p.waitForTimeout(1000);
  }
  assert(job && job.status === 'done', `l’import n’est pas terminé (${job && job.status})`);
  assert(job.scanned === 4, `l’import a lu ${job.scanned} fichiers, attendu 4`);
  assert(job.imported + job.updated + job.unchanged === 4, `comptes incohérents : ${JSON.stringify({ imported: job.imported, updated: job.updated, unchanged: job.unchanged })}`);
  assert(job.errors.length === 0, `l’import signale ${job.errors.length} erreur(s)`);
  await p.waitForFunction(() => { const t = document.querySelector('.sheet .list .t'); return t && t.textContent.includes('Import terminé'); }, null, { timeout: 15000 });
  const sheet = await p.evaluate(() => ({ text: document.querySelector('.sheet').innerText.replace(/\s+/g, ' ').slice(0, 400),
    kv: [...document.querySelectorAll('.sheet .kv dd')].map((e) => e.textContent) }));
  await p.screenshot({ path: `${OUT}/flow-import.png` });

  await p.click('.sheet button:has-text("Voir la bibliothèque")');
  await p.waitForFunction(() => location.hash.startsWith('#/bibliotheque'), null, { timeout: 8000 });
  await p.waitForFunction(() => document.querySelectorAll('.trow').length > 0, null, { timeout: 10000 });
  const after = await api('/api/home');
  assert(after.track_count === initial + job.imported, `la bibliothèque compte ${after.track_count} titres, attendu ${initial + job.imported}`);
  const shown = await p.evaluate((n) => document.body.innerText.includes(`${n} titres`), after.track_count);
  const piste = await api('/api/search/local?q=' + encodeURIComponent('Piste 09'));
  assert(piste.tracks.length === 4, `les quatre pistes de l’album 09 ne sont pas toutes là : ${piste.tracks.length}`);
  log.push({ step: 'import', dossier: IMPORT, avant: initial, job: { status: job.status, scanned: job.scanned, imported: job.imported, updated: job.updated, unchanged: job.unchanged, errors: job.errors.length }, apres: after.track_count, feuille: sheet, compteAffiche: shown, pistes09: piste.tracks.map((t) => t.title) });

  // 2. sauvegarder depuis les réglages et voir l’archive nommée.
  await p.goto(`${BASE}/?dev#/sauvegarde`);
  await p.waitForFunction(() => [...document.querySelectorAll('.view-actions button')].some((b) => b.textContent.includes('Sauvegarder maintenant')), null, { timeout: 8000 });
  await p.click('.view-actions button:has-text("Sauvegarder maintenant")');
  await p.waitForFunction(() => [...document.querySelectorAll('.toast')].some((t) => t.textContent.includes('Sauvegarde écrite')), null, { timeout: 30000 });
  const toast = await toastText();
  let archives = [];
  for (let i = 0; i < 20; i += 1) {
    archives = (await api('/api/backup')).items;
    if (archives.length > 0) break;
    await p.waitForTimeout(500);
  }
  assert(archives.length > 0, 'aucune archive listée après la sauvegarde');
  const archive = archives[0];
  const name = String(archive.archive).split('/').pop();
  assert(/^melos-\d{8}-\d{6}(-\d{2})?\.zip$/.test(name), `nom d’archive inattendu : ${name}`);
  assert(archive.size > 0, 'l’archive est vide');
  await p.waitForFunction(() => [...document.querySelectorAll('.section .list .li .s')].some((e) => e.textContent.includes('.zip')), null, { timeout: 10000 });
  const listed = await p.evaluate(() => [...document.querySelectorAll('.section .list .li')].map((e) => e.innerText.replace(/\s+/g, ' ')).find((t) => t.includes('.zip')));
  assert(listed && listed.includes(name), `l’écran ne montre pas l’archive ${name}`);
  await p.screenshot({ path: `${OUT}/flow-backup.png` });
  log.push({ step: 'sauvegarde', toast, archive: { nom: name, taille: archive.size, creee: archive.created_at }, ecran: listed });
  assert(errors.length === 0, `erreurs JavaScript : ${errors.join(' | ')}`);

  await ctx.close();
  return JSON.stringify({ ok: true, log, errors });
}