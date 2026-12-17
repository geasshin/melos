// Parcours réel « la bibliothèque sur l’iPhone suit les cœurs » (décision du 17 décembre 2026), en
// Chromium au format iPhone 17 (402 × 874), service worker actif (pas de `?dev`).
//
// Préparer : un serveur d’essai sur BASE, la bibliothèque fictive importée (scripts/qa_library.py,
// 32 titres). Le parcours retire lui-même le cœur des titres 30, 31 et 32 (les « nouveaux cœurs ») et
// remet celui des autres, donc il se rejoue autant de fois qu’on veut.
//
// Ce que le parcours prouve, dans l’ordre :
//   1. « Tout mettre » fait venir les 29 titres aimés ;
//   2. un cœur posé dans l’app part sur l’appareil, sans autre geste ;
//   3. un cœur posé sur le Mac part au retour de l’app au premier plan ;
//   4. un cœur retiré fait quitter l’appareil ;
//   5. un cœur retiré sur un titre d’un album gardé le laisse sur l’appareil ;
//   6. une liste vide renvoyée par le Mac ne vide pas l’appareil ;
//   7. un cœur posé pendant que l’app est fermée arrive à la réouverture.
async (page) => {
  const BASE = 'http://localhost:8766';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/follow/shots';
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Mobile/15E148 Safari/604.1';
  const ALBUM = 1;                 // « Atlas », titres 1 à 4, gardé pour lui-même
  const IN_ALBUM = 2;              // un titre de l’album, dont on retirera le cœur
  const UNLIKED = 21;              // un titre seul, dont on retirera le cœur
  const LIKE_HERE = 31;            // cœur posé dans l’app
  const LIKE_ON_MAC = 30;          // cœur posé sur le Mac
  const LIKE_CLOSED = 32;          // cœur posé pendant que l’app est fermée

  const browser = page.context().browser();
  const log = [];
  const errors = [];
  const fail = [];
  const check = (name, ok, detail) => { log.push({ check: name, ok: !!ok, detail }); if (!ok) fail.push(name); };
  const like = (id, liked) => page.request.post(`${BASE}/api/tracks/${id}/like`, { data: { liked }, headers: { Origin: BASE } });

  // Le parcours remet lui-même son décor : 29 titres aimés, les trois derniers sans cœur.
  for (let id = 1; id <= 32; id += 1) await like(id, id < LIKE_ON_MAC);
  for (const c of browser.contexts()) if (c !== page.context()) await c.close();
  const ctx = await browser.newContext({ viewport: { width: 402, height: 874 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true, userAgent: UA });
  const p = await ctx.newPage();
  p.on('pageerror', (e) => errors.push(String(e)));
  await ctx.request.put(`${BASE}/api/offline/device`, { data: { name: 'iPhone navigateur', collections: [], track_count: 0, bytes: 0 }, headers: { Origin: BASE } });

  const ready = async () => {
    await p.waitForFunction(() => navigator.serviceWorker.controller, null, { timeout: 15000 });
    await p.evaluate(async () => {
      window.__off = await import('/js/offline.js');
      window.__actions = await import('/js/actions.js');
      await window.__off.initOffline();
    });
  };
  const state = () => p.evaluate(() => {
    const s = window.__off.offlineStore.get();
    const lib = s.collections.find((c) => c.key === 'library');
    return { kept: Object.keys(s.tracks).map(Number).sort((a, b) => a - b), queue: s.queue.map((q) => q.id), lib: lib ? lib.trackIds.slice().sort((a, b) => a - b) : null };
  });
  const waitFor = async (pred, ms = 15000) => {
    const end = Date.now() + ms;
    let s = await state();
    while (!pred(s) && Date.now() < end) { await p.waitForTimeout(250); s = await state(); }
    return s;
  };

  await p.goto(`${BASE}/#/appareil`);
  await p.reload();   // le service worker prend la main au second chargement
  await ready();

  // Un album gardé pour lui-même, avant toute la bibliothèque.
  const tl = await (await page.request.get(`${BASE}/api/albums/${ALBUM}/tracklist`)).json();
  await p.evaluate(async ({ id, tl }) => {
    await window.__off.keep({ kind: 'album', id, name: tl.album.title, cover: tl.album.cover, tracks: tl.rows.filter((r) => r.track).map((r) => r.track), payload: tl });
  }, { id: ALBUM, tl });

  // 1. Tout mettre
  await p.waitForSelector('text=Tout mettre');
  await p.click('.li >> text=Tout mettre');
  await p.waitForSelector('.sheet >> text=Tout mettre');
  await p.click('.sheet button:has-text("Tout mettre")');
  let s = await waitFor((x) => x.lib && x.lib.length === 29 && !x.queue.length && x.kept.length === 29, 30000);
  check('tout mettre : les 29 titres aimés sont sur l’appareil', s.kept.length === 29 && s.lib.length === 29, s);
  check('les titres sans cœur ne sont pas venus', ![LIKE_HERE, LIKE_ON_MAC, LIKE_CLOSED].some((id) => s.kept.includes(id)), s.kept);
  await p.screenshot({ path: `${OUT}/follow-1-tout.png` });

  // 2. Un cœur posé dans l’app
  await p.evaluate((id) => window.__actions.setLike({ id }, true), LIKE_HERE);
  s = await waitFor((x) => x.kept.includes(LIKE_HERE));
  check('un cœur posé dans l’app part sur l’appareil', s.kept.includes(LIKE_HERE) && s.lib.includes(LIKE_HERE), s);

  // 3. Un cœur posé sur le Mac, puis retour au premier plan
  await like(LIKE_ON_MAC, true);
  await p.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  s = await waitFor((x) => x.kept.includes(LIKE_ON_MAC));
  check('un cœur posé sur le Mac arrive au retour de l’app', s.kept.includes(LIKE_ON_MAC), s);

  // 4. Un cœur retiré
  await p.evaluate((id) => window.__actions.setLike({ id }, false), UNLIKED);
  s = await waitFor((x) => !x.kept.includes(UNLIKED));
  check('un cœur retiré fait quitter l’appareil', !s.kept.includes(UNLIKED) && !s.lib.includes(UNLIKED), s);
  const cached = await p.evaluate(async (id) => !!(await (await caches.open('melos-audio-v1')).match(`/api/stream/${id}`)), UNLIKED);
  check('son fichier a quitté la réserve', !cached, cached);
  await p.keyboard.press('Escape');

  // 5. Un cœur retiré sur un titre d’un album gardé
  await p.evaluate((id) => window.__actions.setLike({ id }, false), IN_ALBUM);
  s = await waitFor((x) => x.lib && !x.lib.includes(IN_ALBUM));
  await p.waitForTimeout(500);
  s = await state();
  check('un titre d’un album gardé reste sur l’appareil', !s.lib.includes(IN_ALBUM) && s.kept.includes(IN_ALBUM), s);
  await p.keyboard.press('Escape');

  // 6. Une liste vide ne vide pas l’appareil
  const keptBefore = (await state()).kept.length;
  await p.route('**/api/offline/library', (r) => r.fulfill({ status: 200, contentType: 'application/json', body: '{"items":[],"bytes":0}' }));
  await p.evaluate(() => window.__off.syncLibrary());
  await p.waitForTimeout(800);
  s = await state();
  check('une liste vide renvoyée par le Mac ne vide pas l’appareil', s.kept.length === keptBefore && s.lib.length > 0, { before: keptBefore, after: s.kept.length });
  await p.unroute('**/api/offline/library');

  // 7. Un cœur posé app fermée, puis réouverture
  await p.goto('about:blank');
  await like(LIKE_CLOSED, true);
  await p.goto(`${BASE}/#/appareil`);
  await ready();
  s = await waitFor((x) => x.kept.includes(LIKE_CLOSED));
  check('un cœur posé app fermée arrive à la réouverture', s.kept.includes(LIKE_CLOSED), s);
  await p.waitForTimeout(500);
  await p.screenshot({ path: `${OUT}/follow-7-reouverture.png` });
  const text = await p.evaluate(() => document.body.innerText);
  check('l’écran ne porte aucun texte nouveau sur le suivi', !/suit|automatique|nouveaux cœurs/i.test(text), text.slice(0, 300));

  check('aucune erreur JavaScript', errors.length === 0, errors);
  return JSON.stringify({ ok: fail.length === 0, fail, log }, null, 1);
}
