// Parcours « transfert interrompu » (décision D7 du 8 décembre 2026), en Chromium au format iPhone 17
// (402 × 874). Un transfert vers l’iPhone qui s’arrête sans qu’on l’ait demandé le dit, au moment où
// ça arrive : « Transfert interrompu · N titres restants » et « Reprendre », sur l’écran « Sur cet
// iPhone » et dans la marque de la collection (en-tête de l’album).
//
// Le navigateur passe par scripts/qa_throttle.py (relais bridé, qui sait aussi déchirer ou faire taire
// un flux). Les phases se jouent dans l’ordre, la page restant ouverte dans la session playwright-cli ;
// PHASE se change avant chaque lancement :
//
//   mac        un album part sur l’iPhone ; la phase rend la main pendant le transfert
//              → arrêter le relais (le Mac ne répond plus), puis :
//   mac-read   l’écran dit « Transfert interrompu », la marque de l’album aussi
//              → relancer le relais, puis :
//   mac-back   le transfert repart seul, l’état disparaît, l’album arrive entier
//   stall      un flux se tait sans se fermer : au bout de dix secondes sans un octet, l’écran le dit
//   suspend    l’app passe en arrière-plan pendant un flux muet, revient : l’état apparaît après la
//              seconde et demie de grâce, « Reprendre » relance le titre
//   failed     un titre n’arrive jamais entier (trois flux déchirés) : à la fin de la file, l’écran et un
//              toast disent « Transfert interrompu · 1 titre restant » ; « Reprendre » le fait venir
//
// Bibliothèque : copie de la bibliothèque fictive (scripts/qa_library.py) ; l’album 5 (« Après minuit »,
// quatre titres, 1,6 Mo) passe en seize secondes à 100 Ko/s.
//
// Navigateur : Chromium pour la phase « failed ». WebKit de Playwright vide les réserves (Cache Storage)
// à chaque rechargement de la page alors qu’IndexedDB reste : le relancement y perd les titres gardés,
// et c’est vrai aussi sur le code d’avant D7 (mesuré le 8 décembre sur 9b235b8). Les autres phases
// passent dans les deux moteurs.
async (page) => {
  const PHASE = 'mac';
  const BASE = 'http://localhost:8853';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/menus/shots';
  const ALBUM = 5;
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1';

  const browser = page.context().browser();
  const log = [];
  const fail = [];
  const errors = [];
  const check = (name, ok, detail) => { log.push({ check: name, ok: !!ok, detail }); if (!ok) fail.push(name); };
  const relay = async (cmd) => (await page.request.get(`${BASE}/__qa/${cmd}`)).json();
  const findCtx = () => browser.contexts().find((c) => c !== page.context() && c.pages().some((pg) => pg.url().startsWith(BASE)));

  let ctx = findCtx();
  if (PHASE === 'mac' || !ctx) {
    for (const c of browser.contexts()) if (c !== page.context()) await c.close();
    ctx = await browser.newContext({ viewport: { width: 402, height: 874 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true, userAgent: UA });
    await ctx.newPage();
    await ctx.pages()[0].goto(`${BASE}/?dev#/appareil`);
    await ctx.pages()[0].waitForTimeout(1500);
  }
  const p = ctx.pages().find((pg) => pg.url().startsWith(BASE)) || ctx.pages()[0];
  p.on('pageerror', (e) => errors.push(String(e)));
  // Une phase autonome part du code servi à l’instant (les modules déjà chargés ne comptent pas) ;
  // mac-read et mac-back gardent la page du transfert coupé.
  if (!['mac', 'mac-read', 'mac-back'].includes(PHASE)) { await p.reload(); await p.waitForTimeout(1500); }
  const shot = (name) => p.screenshot({ path: `${OUT}/halt-${name}.png` });
  await p.evaluate(async () => { window.__off = await import('/js/offline.js'); await window.__off.initOffline(); });
  const state = () => p.evaluate(() => {
    const s = window.__off.offlineStore.get();
    return { kept: Object.keys(s.tracks).length, queue: s.queue.length, failed: Object.keys(s.failed).length, halt: s.halt,
      paused: s.paused, active: s.active && { id: s.active.id, received: s.active.received } };
  });
  const line = () => p.evaluate(() => {
    const el = document.querySelector('.dev-transfer');
    if (!el) return null;
    return { cls: el.className, title: el.querySelector('.t').textContent.trim(), button: (el.querySelector('button') || {}).textContent };
  });
  const go = async (hash) => { await p.evaluate((h) => { location.hash = h; }, hash); await p.waitForTimeout(700); };
  const waitFor = async (fn, ms = 20000) => {
    const end = Date.now() + ms;
    for (;;) { const v = await fn(); if (v) return v; if (Date.now() > end) return null; await p.waitForTimeout(250); }
  };
  // Mettre l’album sur l’iPhone par son menu ⋯, comme au doigt.
  const keepAlbum = async () => {
    await go(`#/album/${ALBUM}`);
    await p.tap('.hero .hero-more');
    await p.waitForSelector(':is(.pop, .sheet) .menu');
    await p.tap(':is(.pop, .sheet) .menu >> text=Mettre sur l’iPhone');
    await p.waitForTimeout(500);
  };
  const fresh = async () => { await relay('reset'); await p.evaluate(() => window.__off.forgetAll()); await p.waitForTimeout(300); };

  if (PHASE === 'mac') {
    await fresh();
    await keepAlbum();
    await go('#/appareil');
    const running = await waitFor(async () => { const l = await line(); return l && /running/.test(l.cls) && (await state()).active ? l : null; });
    check('le transfert tourne', running, running);
    await shot('mac-1-running');
  }

  if (PHASE === 'mac-read') {
    const t0 = Date.now();
    const halted = await waitFor(async () => { const l = await line(); return l && /halted/.test(l.cls) ? l : null; }, 30000);
    check('Mac arrêté : « Transfert interrompu · N titres restants »', halted && /^Transfert interrompu · \d+ titres? restants?$/.test(halted.title), { ...halted, after_ms: Date.now() - t0 });
    check('Mac arrêté : le geste est « Reprendre »', halted && /Reprendre/.test(halted.button), halted);
    const s = await state();
    check('Mac arrêté : rien n’a été retiré de la file', s.queue > 0 && s.failed === 0, s);
    await shot('mac-2-halted');
    await go(`#/album/${ALBUM}`);
    const mark = await p.evaluate(() => { const a = document.querySelector('.kept-mark'); return a && { cls: a.className, label: a.getAttribute('aria-label'), text: a.textContent.trim() }; });
    check('Mac arrêté : la marque de l’album le dit', mark && /halted/.test(mark.cls) && /^Transfert interrompu · /.test(mark.label), mark);
    await shot('mac-3-album-mark');
    // « Reprendre » pendant que le Mac se tait : rien ne casse, l’état reste.
    await go('#/appareil');
    await p.tap('.dev-transfer button');
    await p.waitForTimeout(1500);
    const still = await line();
    check('Reprendre sans le Mac : l’état reste affiché', still && /halted/.test(still.cls), still);
  }

  if (PHASE === 'mac-back') {
    const back = await waitFor(async () => { const l = await line(); return l && !/halted/.test(l.cls) ? l : null; }, 30000);
    check('le Mac revient : la ligne redevient « Transfert »', back && /^Transfert · \d+ sur \d+$/.test(back.title), back);
    await shot('mac-4-back');
    const done = await waitFor(async () => { const s = await state(); return s.queue === 0 && !s.active ? s : null; }, 40000);
    check('l’album arrive entier, l’état a disparu', done && done.kept === 4 && !(await line()), done);
  }

  if (PHASE === 'stall') {
    await fresh();
    await relay('stall?n=1');
    await keepAlbum();
    await go('#/appareil');
    const t0 = Date.now();
    const halted = await waitFor(async () => { const l = await line(); return l && /halted/.test(l.cls) ? l : null; }, 25000);
    check('flux muet : l’état apparaît sans geste', halted && /^Transfert interrompu · 4 titres restants$/.test(halted.title), { halted, after_ms: Date.now() - t0 });
    await shot('stall-halted');
    await relay('reset');
    const done = await waitFor(async () => { const s = await state(); return s.queue === 0 && !s.active ? s : null; }, 40000);
    check('flux libéré : le transfert repart seul et finit', done && done.kept === 4 && !(await line()), done);
  }

  if (PHASE === 'suspend') {
    await fresh();
    await relay('stall?n=1');
    await keepAlbum();
    await go('#/appareil');
    // Le premier flux descend à moitié puis se tait.
    await waitFor(async () => { const s = await state(); return s.active && s.active.received > 0 ? s : null; });
    await p.waitForTimeout(3000);
    const setVis = (v) => p.evaluate((vis) => {
      Object.defineProperty(document, 'visibilityState', { get: () => vis, configurable: true });
      Object.defineProperty(document, 'hidden', { get: () => vis === 'hidden', configurable: true });
      document.dispatchEvent(new Event('visibilitychange'));
    }, v);
    await setVis('hidden');
    await p.waitForTimeout(2000);
    await setVis('visible');
    await p.waitForTimeout(500);
    const early = await line();
    check('retour au premier plan : pas d’alerte dans la seconde de grâce', early && !/halted/.test(early.cls), early);
    const halted = await waitFor(async () => { const l = await line(); return l && /halted/.test(l.cls) ? l : null; }, 4000);
    check('retour au premier plan, flux muet : « Transfert interrompu · 4 titres restants »', halted && /^Transfert interrompu · 4 titres restants$/.test(halted.title), halted);
    await shot('suspend-halted');
    await p.tap('.dev-transfer button');
    const again = await waitFor(async () => { const l = await line(); return l && /running/.test(l.cls) ? l : null; }, 5000);
    check('« Reprendre » relance le titre muet', again, again);
    await shot('suspend-resumed');
    const done = await waitFor(async () => { const s = await state(); return s.queue === 0 && !s.active ? s : null; }, 40000);
    check('le transfert finit', done && done.kept === 4 && !(await line()), done);
    await relay('reset');
    await setVis('visible');
  }

  if (PHASE === 'failed') {
    await fresh();
    await relay('tear?n=3');
    await keepAlbum();
    await go('#/appareil');
    const halted = await waitFor(async () => { const l = await line(); const s = await state(); return l && /halted/.test(l.cls) && s.queue === 0 ? l : null; }, 40000);
    check('un titre en échec : « Transfert interrompu · 1 titre restant »', halted && halted.title === 'Transfert interrompu · 1 titre restant', halted);
    const toasts = await p.$$eval('.toast', (t) => t.map((x) => x.textContent.trim()));
    check('un titre en échec : le toast le dit, avec « Reprendre »', toasts.some((t) => /^Transfert interrompu · 1 titre restantReprendre/.test(t)), toasts);
    check('un titre en échec : plus de « Transfert terminé »', !toasts.some((t) => /terminé/.test(t)), toasts);
    await shot('failed-halted');
    await go(`#/album/${ALBUM}`);
    const mark = await p.evaluate(() => { const a = document.querySelector('.kept-mark'); return a && { cls: a.className, label: a.getAttribute('aria-label'), text: a.textContent.trim() }; });
    check('un titre en échec : la marque de l’album dit 3/4 et l’arrêt', mark && /halted/.test(mark.cls) && mark.text === '3/4' && mark.label === 'Transfert interrompu · 1 titre restant', mark);
    await shot('failed-album-mark');
    // Après un relancement de l’app, l’échec est toujours dit.
    await p.reload();
    await p.waitForTimeout(1500);
    await p.evaluate(async () => { window.__off = await import('/js/offline.js'); await window.__off.initOffline(); });
    await go('#/appareil');
    const after = await line();
    check('après un relancement, l’état reste', after && /halted/.test(after.cls) && after.title === 'Transfert interrompu · 1 titre restant', after);
    await p.tap('.dev-transfer button');
    const done = await waitFor(async () => { const s = await state(); return s.queue === 0 && !s.active && s.kept === 4 ? s : null; }, 20000);
    check('« Reprendre » fait venir le titre, l’état disparaît', done && !(await line()) && done.failed === 0, done);
    await shot('failed-resumed');
  }

  // Une requête coupée par un rechargement ou un relais arrêté : « Failed to fetch » dans Chromium,
  // « … due to access control checks » dans WebKit. Le reste compte.
  const errs = errors.filter((e) => !/Failed to fetch|NetworkError|AbortError|aborted|due to access control checks/.test(e));
  check('aucune erreur JavaScript', !errs.length, errs);
  return JSON.stringify({ phase: PHASE, ok: !fail.length, fail, log, state: await state() }, null, 1);
}
