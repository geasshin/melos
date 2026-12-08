// Parcours réel « hors ligne sur l’iPhone » (I1 à I7), en Chromium au format iPhone 17 (402 × 874).
// Le service worker doit être actif : on ouvre sans `?dev`, sur un serveur d’essai.
//
// Le parcours se joue en phases, parce que le serveur doit être arrêté et relancé entre deux : la
// page d’essai (son contexte, ses réserves) reste ouverte d’une phase à l’autre dans la session
// playwright-cli. Réglages en tête ; PHASE se change avant chaque lancement :
//
//   cut      I1 : un titre non gardé joue, le réseau coupe trente secondes, la lecture continue
//   fresh    un appareil neuf, sans le test de coupure (pour enchaîner keep plus vite)
//   keep     I2, I4 : un album (un fichier manque sur le Mac), un titre seul, puis l’album GUARD en pause
//            → avant « guard », ajouter un octet au premier fichier de l’album GUARD
//   guard    I5 : le fichier changé n’entre pas dans la réserve, les autres si
//            → avant « library », retirer l’octet ajouté
//   library  I5 : toute la bibliothèque, pause, reprise, rechargement pendant le transfert, cohérence
//            → avant « offline », arrêter le serveur
//   offline  I3 : sans réseau ni Mac, l’app se recharge, l’album s’ouvre, joue, cherche, enchaîne
//            → avant « back », relancer le serveur
//   back     I7 et I4 : données du site effacées puis remises, effacement par collection puis total
//
// Bibliothèque : scripts/qa_library.py, plus un titre long de 150 s (« Longue route ») pour I1.
// Le navigateur passe par scripts/qa_throttle.py (8831 → 8830, audio bridé à ~350 Ko/s) : sans lui,
// un transfert local finit avant qu’on ait pu le mettre en pause ou recharger l’app au milieu.
// Pour « offline », arrêter le serveur et le relais.
async (page) => {
  const PHASE = 'cut';
  const BASE = 'http://localhost:8831';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/offline/shots';
  const ALBUM = 1;          // l’album gardé (« Atlas ») ; son titre HIDDEN est absent du disque pendant keep
  const HIDDEN = 'Méridien';
  const GUARD = 2;          // l’album dont un fichier change pendant le transfert
  const LONG = 'Longue route';
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Mobile/15E148 Safari/604.1';

  const browser = page.context().browser();
  const log = [];
  const errors = [];
  const fail = [];
  const check = (name, ok, detail) => { log.push({ check: name, ok: !!ok, detail }); if (!ok) fail.push(name); };
  const findCtx = () => browser.contexts().find((c) => c !== page.context() && c.pages().some((pg) => pg.url().startsWith(BASE)));

  let ctx = findCtx();
  if (PHASE === 'cut' || PHASE === 'fresh') {
    for (const c of browser.contexts()) if (c !== page.context()) await c.close();
    ctx = await browser.newContext({ viewport: { width: 402, height: 874 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true, userAgent: UA });
    await ctx.newPage();
    // Un appareil neuf : le Mac ne doit rien croire de lui (témoin d’un essai précédent).
    await ctx.request.put(`${BASE}/api/offline/device`, { data: { name: 'iPhone', collections: [], track_count: 0, bytes: 0 } });
    await ctx.pages()[0].goto(`${BASE}/#/`);
  }
  if (!ctx) return JSON.stringify({ error: 'contexte d’essai introuvable : lancer la phase cut d’abord' });
  const p = ctx.pages().find((pg) => pg.url().startsWith(BASE)) || ctx.pages()[0];
  p.on('pageerror', (e) => errors.push(String(e)));
  const shot = (name) => p.screenshot({ path: `${OUT}/offline-${name}.png` });
  const ready = async () => {
    await p.waitForFunction(() => navigator.serviceWorker.controller, null, { timeout: 15000 });
    await p.evaluate(async () => { window.__off = await import('/js/offline.js'); window.__player = await import('/js/player.js'); });
  };
  const state = () => p.evaluate(() => {
    const s = window.__off.offlineStore.get();
    return { kept: Object.keys(s.tracks).map(Number), queue: s.queue.map((q) => q.id), paused: s.paused, batch: s.batch,
      colls: s.collections.map((c) => ({ key: c.key, n: c.trackIds.length })), failed: s.failed, lost: s.lost && s.lost.count, usage: s.usage };
  });
  const audioState = () => p.evaluate(() => {
    const a = document.getElementById('audio');
    return { t: Math.round(a.currentTime * 10) / 10, paused: a.paused, src: a.currentSrc.replace(location.origin, ''),
      title: navigator.mediaSession && navigator.mediaSession.metadata ? navigator.mediaSession.metadata.title : null };
  });
  // Chaque fichier de la réserve a sa fiche et la taille du Mac, à l’octet ; aucune copie orpheline.
  const consistency = async (sizes) => p.evaluate(async (sizes) => {
    const s = window.__off.offlineStore.get();
    const cache = await caches.open('melos-audio-v1');
    const keys = (await cache.keys()).map((k) => new URL(k.url).pathname);
    const bad = [];
    for (const k of keys) {
      const id = Number(k.split('/').pop());
      const blob = await (await cache.match(k)).blob();
      if (!s.tracks[id]) bad.push(`${id} sans fiche`);
      else if (sizes && sizes[id] && blob.size !== sizes[id]) bad.push(`${id} : ${blob.size} au lieu de ${sizes[id]}`);
    }
    for (const id of Object.keys(s.tracks)) if (!keys.includes('/api/stream/' + id)) bad.push(`${id} fiche sans fichier`);
    return { files: keys.length, bad };
  }, sizes);
  const serverSizes = async () => {
    const r = await ctx.request.get(`${BASE}/api/offline/library`);
    const d = await r.json();
    return Object.fromEntries(d.items.map((t) => [t.id, t.size]));
  };
  const openMenuItem = async (label) => { await p.click(`.sheet .menu >> text=${label}`); };
  const waitDrained = (timeout = 30000) => p.waitForFunction(() => { const s = window.__off.offlineStore.get(); return !s.queue.length && !s.active; }, null, { timeout });
  // Une collection est arrivée quand elle existe et qu’aucun de ses titres n’attend encore.
  const waitKept = (key, timeout = 30000) => p.waitForFunction((key) => {
    const s = window.__off.offlineStore.get();
    const c = s.collections.find((x) => x.key === key);
    return c && !s.active && !s.queue.some((q) => c.trackIds.includes(q.id));
  }, key, { timeout });

  if (PHASE === 'cut') {
    // ---------------------------------------------------------------- I1
    await p.goto(`${BASE}/#/bibliotheque`);
    await ready();
    await p.waitForSelector('.trow');
    const row = p.locator('.trow', { hasText: LONG }).first();
    await row.scrollIntoViewIfNeeded();
    await row.click();
    await p.waitForFunction(() => { const a = document.getElementById('audio'); return !a.paused && a.currentTime > 0.5; }, null, { timeout: 15000 });
    // La file est commune aux appareils : un essai précédent a pu laisser ce titre à sa fin.
    await p.evaluate(() => window.__player.seek(3));
    await p.waitForTimeout(800);
    const id = await p.evaluate(() => Number(document.getElementById('audio').currentSrc.split('/').pop()));
    const t0 = Date.now();
    let whole = false;
    for (let i = 0; i < 50 && !whole; i++) {
      whole = await p.evaluate(async (id) => !!(await (await caches.open('melos-now-v1')).match('/api/stream/' + id)), id);
      if (!whole) await p.waitForTimeout(200);
    }
    check('le morceau en cours est récupéré en entier', whole, { id, ms: Date.now() - t0 });
    const before = await audioState();
    await ctx.setOffline(true);
    await p.waitForTimeout(2500);
    const banner = await p.$eval('.notice', (n) => n.textContent.trim()).catch(() => null);
    await shot('cut-during');
    await p.waitForTimeout(27500);
    const after = await audioState();
    check('réseau coupé 30 s : la lecture continue', !after.paused && after.t - before.t >= 25, { before, after, banner });
    // Le flux est rechargé pendant la coupure : seul l’appareil peut le servir.
    const reload = await p.evaluate(() => new Promise((resolve) => {
      const a = document.getElementById('audio');
      const at = a.currentTime;
      const src = a.currentSrc;
      a.addEventListener('loadedmetadata', () => { a.currentTime = at; a.play().then(() => setTimeout(() => resolve({ ok: true, at, now: a.currentTime, paused: a.paused }), 1500)).catch((e) => resolve({ ok: false, e: String(e) })); }, { once: true });
      a.addEventListener('error', () => resolve({ ok: false, e: 'error ' + (a.error && a.error.code) }), { once: true });
      a.src = src;
      a.load();
    }));
    check('flux rechargé pendant la coupure, joué depuis l’appareil', reload.ok && !reload.paused && reload.now > reload.at, reload);
    const range = await p.evaluate(async (id) => {
      try {
        const r = await fetch('/api/stream/' + id, { headers: { Range: 'bytes=500000-500099' } });
        return { status: r.status, cr: r.headers.get('content-range'), len: (await r.arrayBuffer()).byteLength };
      } catch (e) { return { status: 0, error: String(e) }; }
    }, id);
    check('plage servie sans réseau en 206', range.status === 206 && range.len === 100, range);
    await ctx.setOffline(false);
    await p.waitForFunction(() => !document.querySelector('.notice.error'), null, { timeout: 15000 }).catch(() => {});
    await p.evaluate(() => window.__player.pause());
    log.push({ step: 'cut', id, before, after });
  }

  if (PHASE === 'keep') {
    // ---------------------------------------------------------------- I2 : un album, un titre seul
    await p.goto(`${BASE}/#/album/${ALBUM}`);
    await ready();
    await p.waitForSelector('.hero h1');
    await p.click('.hero-more');
    await shot('album-menu');
    const albumItems = await p.$$eval('.sheet .menu button, .sheet .menu a', (b) => b.map((x) => x.textContent.trim()));
    check('le menu de l’album propose le geste', albumItems.includes('Mettre sur l’iPhone'), albumItems);
    await openMenuItem('Mettre sur l’iPhone');
    await waitKept(`album:${ALBUM}`);
    const s1 = await state();
    const toastText = await p.$$eval('.toast', (t) => t.map((x) => x.textContent.trim()));
    check('trois titres sur quatre : le fichier absent du Mac ne part pas', s1.kept.length === 3 && s1.colls[0].n === 4, { s1, toastText });
    const mark = await p.$eval('.hero .kept-mark', (e) => e.getAttribute('aria-label')).catch(() => null);
    check('l’en-tête dit « 3 sur 4 »', mark === '3 sur 4 sur l’iPhone', mark);
    await shot('album-kept');
    // Un titre seul, depuis son menu : il rejoint « Titres choisis ».
    await p.goto(`${BASE}/#/bibliotheque`);
    await p.waitForSelector('.trow');
    const row = p.locator('.trow', { hasText: LONG }).first();
    await row.scrollIntoViewIfNeeded();
    await row.locator('.more').click();
    await shot('track-menu');
    await openMenuItem('Mettre sur l’iPhone');
    await waitKept('selection');
    const s2 = await state();
    check('le titre seul est gardé, dans la sélection', s2.colls.some((c) => c.key === 'selection' && c.n === 1), s2.colls);
    // L’album GUARD se prépare en pause : sa taille est notée maintenant, le fichier changera avant guard.
    await p.evaluate(() => window.__off.pause());
    await p.goto(`${BASE}/#/album/${GUARD}`);
    await p.waitForSelector('.hero h1');
    await p.click('.hero-more');
    await openMenuItem('Mettre sur l’iPhone');
    await p.waitForTimeout(800);
    const s3 = await state();
    check('album en pause : quatre titres en file, rien ne descend', s3.paused && s3.queue.length === 4, s3);
    await p.goto(`${BASE}/#/appareil`);
    await p.waitForSelector('.dev-row');
    await shot('device-paused');
    log.push({ step: 'keep', s3 });
  }

  if (PHASE === 'guard') {
    // ---------------------------------------------------------------- I5 : garde-fou du fichier entier
    await p.reload();
    await ready();
    await p.goto(`${BASE}/#/appareil`);
    await p.waitForSelector('.dev-transfer');
    await p.click('.dev-transfer >> text=Reprendre');
    await waitKept(`album:${GUARD}`);
    const s = await state();
    const firstOfGuard = s.colls.find((c) => c.key === `album:${GUARD}`);
    const sizes = await serverSizes();
    const c = await consistency(sizes);
    const refused = Object.keys(s.failed).map(Number);
    check('le fichier changé pendant le transfert n’entre pas', refused.length === 1 && !s.kept.includes(refused[0]), { failed: s.failed });
    check('les trois autres titres de l’album sont gardés', firstOfGuard && s.kept.length === 3 + 1 + 3, { kept: s.kept.length });
    check('réserve cohérente (aucun fichier partiel)', c.bad.length === 0, c);
  }

  if (PHASE === 'library') {
    // ---------------------------------------------------------------- I5 : pause, reprise, interruption
    await p.reload();
    await ready();
    await p.goto(`${BASE}/#/appareil`);
    await p.waitForSelector('.dev-col .li');
    await p.waitForSelector('text=Tout mettre');
    const libLine = await p.$eval('.dev-col .list:nth-of-type(1)', (n) => n.textContent).catch(() => null);
    await shot('device-before-library');
    await p.click('text=Tout mettre');
    const confirm = await p.$eval('.sheet', (n) => n.textContent.replace(/\s+/g, ' ').trim());
    await shot('library-confirm');
    await p.click('.sheet .actions-row .btn-primary');
    await p.waitForFunction(() => window.__off.offlineStore.get().batch >= 3, null, { timeout: 20000 });
    await p.click('.dev-transfer >> text=Pause');
    await p.waitForFunction(() => !window.__off.offlineStore.get().active, null, { timeout: 10000 });
    const paused = await state();
    await shot('library-paused');
    await p.waitForTimeout(1500);
    const still = await state();
    check('pause : rien ne descend, la file attend', paused.paused && paused.queue.length > 0 && still.kept.length === paused.kept.length, { paused: paused.queue.length, kept: paused.kept.length });
    const sizes = await serverSizes();
    const c1 = await consistency(sizes);
    check('après la pause, aucun fichier partiel', c1.bad.length === 0, c1);
    await p.click('.dev-transfer >> text=Reprendre');
    await p.waitForFunction((n) => Object.keys(window.__off.offlineStore.get().tracks).length >= n + 4, paused.kept.length, { timeout: 20000 });
    // L’app se ferme en plein transfert : au relancement, la file repart d’où elle était.
    await p.reload();
    await ready();
    const reopened = await state();
    const c2 = await consistency(sizes);
    check('rechargé en plein transfert : réserve cohérente, la file reste', c2.bad.length === 0 && reopened.queue.length > 0, { c2, queue: reopened.queue.length });
    await p.waitForFunction(() => !!window.__off.offlineStore.get().active, null, { timeout: 10000 });
    await p.goto(`${BASE}/#/appareil`);
    await p.waitForSelector('.dev-transfer');
    await p.waitForTimeout(400);
    await shot('library-transfer');
    const progress = await p.$eval('.dev-transfer', (n) => n.textContent.replace(/\s+/g, ' ').trim());
    check('la progression se lit et repart d’elle-même', /Transfert · \d+ sur \d+/.test(progress), progress);
    await waitDrained(60000);
    const done = await state();
    const c3 = await consistency(sizes);
    const expected = Object.values(sizes).filter(Boolean).length;
    check('toute la bibliothèque est sur l’appareil', done.kept.length === expected && c3.bad.length === 0, { kept: done.kept.length, expected, c3 });
    await p.goto(`${BASE}/#/appareil`);
    await p.waitForSelector('.dev-row');
    await shot('device-library');
    log.push({ step: 'library', libLine, confirm });
  }

  if (PHASE === 'offline') {
    // ---------------------------------------------------------------- I3 : sans réseau et sans Mac
    const up = await ctx.request.get(`${BASE}/api/health`).then(() => true).catch(() => false);
    check('le serveur est arrêté', !up);
    await ctx.setOffline(true);
    await p.goto(`${BASE}/#/`);
    await p.reload();
    await ready();
    await p.waitForSelector('.notice', { timeout: 15000 });
    const banner = await p.$eval('.notice', (n) => n.textContent.trim());
    check('le bandeau dit que la musique de l’iPhone se joue', /se joue quand même/.test(banner), banner);
    await p.waitForSelector('.section .tile', { timeout: 20000 });
    const tiles = await p.$$eval('.section .tile .t', (t) => t.map((x) => x.textContent));
    await shot('home-offline');
    check('l’accueil montre ce qui est sur l’iPhone', tiles.length >= 3, tiles);
    await p.goto(`${BASE}/#/album/${ALBUM}`);
    await p.waitForSelector('.trow');
    const rows = await p.$$eval('.trow', (r) => r.map((x) => ({ t: x.querySelector('.t').textContent, away: x.classList.contains('away') })));
    check('l’album s’ouvre sans réseau, le titre absent est grisé', rows.length === 4 && rows.filter((r) => r.away).map((r) => r.t).join() === HIDDEN, rows);
    await shot('album-offline');
    await p.locator('.trow:not(.away)').first().click();
    await p.waitForFunction(() => { const a = document.getElementById('audio'); return !a.paused && a.currentTime > 1; }, null, { timeout: 10000 });
    const a1 = await audioState();
    // Chercher dans le morceau.
    await p.evaluate(() => window.__player.seek(20));
    await p.waitForTimeout(1500);
    const a2 = await audioState();
    check('chercher dans un morceau gardé (seek)', !a2.paused && a2.t >= 20.5 && a2.t < 24, { a1, a2 });
    // Jusqu’au titre suivant : l’enchaînement saute le titre absent.
    await p.evaluate(() => { const a = document.getElementById('audio'); window.__player.seek(a.duration - 1.2); });
    await p.waitForFunction((t) => { const m = navigator.mediaSession.metadata; return m && m.title !== t; }, a1.title, { timeout: 10000 });
    await p.waitForTimeout(1200);
    const a3 = await audioState();
    check('le titre suivant joue sans réseau, sous sa même adresse', !a3.paused && a3.t > 0.3 && a3.title !== a1.title && a3.title !== HIDDEN && /^\/api\/stream\/\d+$/.test(a3.src), { from: a1.title, to: a3 });
    const range = await p.evaluate(async () => {
      const id = Object.keys(window.__off.offlineStore.get().tracks)[0];
      let r;
      try { r = await fetch('/api/stream/' + id, { headers: { Range: 'bytes=1000-1999' } }); } catch (e) { return { status: 0, error: String(e) }; }
      const full = await (await (await caches.open('melos-audio-v1')).match('/api/stream/' + id)).arrayBuffer();
      const part = new Uint8Array(await r.arrayBuffer());
      const ref = new Uint8Array(full.slice(1000, 2000));
      return { status: r.status, cr: r.headers.get('content-range'), same: part.length === 1000 && part.every((b, i) => b === ref[i]) };
    });
    check('copie gardée : une plage rend 206 et les bons octets', range.status === 206 && range.same, range);
    await p.click('.mini .tap').catch(() => {});
    await p.waitForTimeout(500);
    await shot('playing-offline');
    await p.goBack().catch(() => {});
    // Une file construite avec le Mac garde un titre absent : sans réseau, il est passé.
    const skip = await p.evaluate(async (hidden) => {
      const s = window.__off.offlineStore.get();
      const d = window.__off.localAlbum(1);
      const list = d.rows.map((r) => r.track).filter(Boolean);
      const at = list.findIndex((t) => t.title === hidden);
      if (at < 1) return { ok: false, reason: 'titre absent introuvable' };
      window.__player.playList(list, at - 1);
      await new Promise((r) => setTimeout(r, 900));
      const a = document.getElementById('audio');
      window.__player.seek(a.duration - 1.0);
      await new Promise((r) => setTimeout(r, 3000));
      const cur = window.__player.current();
      return { ok: true, now: cur && cur.title, kept: !!s.tracks[cur && cur.id], paused: a.paused, t: a.currentTime };
    }, HIDDEN);
    check('sans réseau, la lecture passe le titre absent', skip.ok && skip.now !== HIDDEN && skip.kept && !skip.paused, skip);
    await p.evaluate(() => window.__player.pause());
    await p.goto(`${BASE}/#/bibliotheque`);
    await p.waitForSelector('.trow');
    const libRows = await p.$$eval('.trow', (r) => r.length);
    const s = await state();
    check('la bibliothèque sans réseau liste ce qui est gardé', libRows === s.kept.length, { libRows, kept: s.kept.length });
    await shot('library-offline');
  }

  if (PHASE === 'back') {
    // ---------------------------------------------------------------- I7 puis I4
    await ctx.setOffline(false);
    await p.reload();
    await ready();
    const before = await state();
    // Safari efface les données du site : réserves et catalogue partent d’un bloc.
    await p.evaluate(async () => {
      await caches.delete('melos-audio-v1'); await caches.delete('melos-art-v1');
      await new Promise((r) => { const q = indexedDB.deleteDatabase('melos-offline'); q.onsuccess = q.onerror = q.onblocked = () => r(); });
    });
    await p.reload();
    await ready();
    await p.waitForSelector('.toast >> text=Les remettre', { timeout: 15000 });
    const lostToast = await p.$eval('.toast', (t) => t.textContent.trim());
    await shot('lost-toast');
    check('au lancement, Melos constate la disparition', /n’y sont plus/.test(lostToast), lostToast);
    await p.click('.toast >> text=Les remettre');
    await p.waitForFunction(() => window.__off.offlineStore.get().queue.length > 0, null, { timeout: 15000 });
    await waitDrained(60000);
    const restored = await state();
    check('« Les remettre » : tout revient', restored.kept.length === before.kept.length, { before: before.kept.length, after: restored.kept.length });
    // Effacer une collection : ce qu’elle seule gardait part, la place revient.
    await p.goto(`${BASE}/#/appareil`);
    await p.waitForSelector('.dev-row');
    await p.evaluate(() => window.__off.measure());
    await p.waitForTimeout(500);
    const u0 = (await state()).usage;
    await p.locator('.dev-row', { hasText: 'Toute la bibliothèque' }).locator('button').click();
    await p.click('.sheet .actions-row .btn-danger');
    await p.waitForTimeout(800);
    await p.evaluate(() => window.__off.measure());
    await p.waitForTimeout(500);
    const after1 = await state();
    check('effacer la bibliothèque rend la place', after1.usage < u0 && after1.kept.length < restored.kept.length, { u0, u1: after1.usage, kept: after1.kept.length });
    await shot('device-after-erase');
    await p.click('text=Tout effacer');
    await p.click('.sheet .actions-row .btn-danger');
    await p.waitForTimeout(800);
    await p.evaluate(() => window.__off.measure());
    await p.waitForTimeout(500);
    const after2 = await state();
    const files = await p.evaluate(async () => (await (await caches.open('melos-audio-v1')).keys()).length);
    check('tout effacer : plus rien sur l’appareil', after2.kept.length === 0 && files === 0 && after2.usage < after1.usage, { usage: after2.usage, files });
    await p.waitForTimeout(1600);
    const witness = await (await ctx.request.get(`${BASE}/api/offline/device?name=iPhone`)).json();
    check('le témoin du Mac est effacé aussi', witness.device === null, witness);
    await shot('device-empty');
    await ctx.close();
  }

  return JSON.stringify({ phase: PHASE, ok: fail.length === 0, fail, errors, log }, null, 1);
}
