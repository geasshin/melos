// Parcours de l'avis de mise à jour et de la navigation rangée (lot `avis`, 10 décembre 2026).
//
//   playwright-cli -s=avis open "http://127.0.0.1:8873/?dev"
//   playwright-cli -s=avis run-code --filename=scripts/qa_flow_avis.js
//
// GET /api/update est simulé par une interception de route : le serveur de QA peut très bien
// répondre « à jour », c'est le parcours qui décide `available`. Deux tailles : bureau (avis de la
// barre latérale, navigation) et iPhone (icône d'avis dans la barre du haut, à gauche des
// Téléchargements). Rend { checks, failed } ; failed doit valoir 0.
async (page) => {
  const BASE = 'http://127.0.0.1:8873';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/wave2/avis/shots';
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1';
  const browser = page.context().browser();
  const checks = [];
  const ok = (name, pass, detail) => checks.push({ name, pass: !!pass, ...(detail !== undefined ? { detail } : {}) });

  // L'état simulé : le parcours le change entre deux visites, la route le lit à chaque appel.
  let stub = { current: '0.4.19', latest: 'v9.9.9', available: true, bundled: false, repo: 'geasshin/melos', job: null };
  const answer = (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(stub) });
  const watch = (p) => {
    const seen = { update: 0, errors: [] };
    p.on('request', (r) => { if (new URL(r.url()).pathname === '/api/update') seen.update += 1; });
    p.on('pageerror', (e) => seen.errors.push(String(e)));
    p.on('console', (m) => { if (m.type() === 'error') seen.errors.push(m.text()); });
    return seen;
  };

  // ------------------------------------------------------------------ bureau : la barre latérale
  const desk = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  // Le parcours regarde aussi l'intervalle de trente minutes : on le voit passer à l'enregistrement.
  await desk.addInitScript(() => {
    const raw = window.setInterval;
    window.__melosIntervals = [];
    window.setInterval = function (fn, ms, ...rest) {
      window.__melosIntervals.push(ms);
      return raw.call(window, fn, ms, ...rest);
    };
  });
  const p = await desk.newPage();
  const deskSeen = watch(p);
  await p.route('**/api/update', answer);
  await p.goto(`${BASE}/?dev`, { waitUntil: 'load' });
  await p.waitForSelector('.side-update', { timeout: 8000 });

  const side = await p.evaluate(() => {
    const el = document.querySelector('.side-update');
    const r = el.getBoundingClientRect();
    const later = el.querySelector('.side-update-later');
    const lr = later.getBoundingClientRect();
    return {
      rect: { x: r.x, y: r.y, width: r.width, height: r.height },
      version: el.querySelector('.side-update-version').textContent.trim(),
      what: el.querySelector('.side-update-what').textContent.trim(),
      later: later.textContent.trim(),
      laterRect: { width: lr.width, height: lr.height },
      installButtons: el.querySelectorAll('.side-update-go').length,
      visible: !!(r.width && r.height) && getComputedStyle(el).visibility !== 'hidden' && getComputedStyle(el).display !== 'none',
      intervals: window.__melosIntervals,
    };
  });
  ok('side-update visible', side.visible, side.rect);
  ok('side-update porte la version publiée', side.version === 'v9.9.9', side.version);
  ok('side-update dit que le Mac la propose', side.what === 't’attend sur le Mac', side.what);
  ok('side-update a son bouton Plus tard', side.later === 'Plus tard' && side.laterRect.height >= 28, side.laterRect);
  ok('hors app macOS, pas de bouton Installer', side.installButtons === 0);
  ok('l’avis redemande toutes les 30 minutes', side.intervals.includes(30 * 60 * 1000), side.intervals);
  await p.screenshot({ path: `${OUT}/desktop-side-update.png` });

  // La navigation : plus de Radar dans la barre latérale, le bloc s'appelle « Playlists et mix ».
  const nav = await p.evaluate(() => ({
    sideNav: [...document.querySelectorAll('.sidebar nav .nav-item')].map((a) => a.textContent.trim()),
    lists: document.querySelector('.sidebar .lists h3') ? document.querySelector('.sidebar .lists h3').textContent.trim() : null,
  }));
  ok('la barre latérale n’a plus Radar', !nav.sideNav.includes('Radar'), nav.sideNav);
  ok('le bloc s’appelle Playlists et mix', nav.lists === 'Playlists et mix', nav.lists);

  // « Plus tard » range l'avis, puis deux retours sur l'app redemandent l'état : le focus, puis
  // la visibilité. Chaque fois, une version plus récente réapparaît sans rechargement de page.
  await p.click('.side-update-later');
  await p.waitForTimeout(200);
  const afterLater = await p.evaluate(() => ({
    count: document.querySelectorAll('.side-update').length,
    seen: localStorage.getItem('updateSeen'),
  }));
  ok('« Plus tard » retire l’avis', afterLater.count === 0, afterLater);
  ok('« Plus tard » retient la version vue', afterLater.seen === 'v9.9.9', afterLater.seen);

  let hitsBefore = deskSeen.update;
  stub = { ...stub, latest: 'v9.9.10' };
  await p.evaluate(() => window.dispatchEvent(new Event('focus')));
  await p.waitForSelector('.side-update', { timeout: 5000 });
  const focused = await p.evaluate(() => document.querySelector('.side-update .side-update-version').textContent.trim());
  ok('le focus redemande /api/update', deskSeen.update > hitsBefore, { before: hitsBefore, after: deskSeen.update });
  ok('le focus fait réapparaître la nouvelle version', focused === 'v9.9.10', focused);

  await p.click('.side-update-later');
  await p.waitForTimeout(200);
  hitsBefore = deskSeen.update;
  stub = { ...stub, latest: 'v9.9.11' };
  await p.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
  await p.waitForSelector('.side-update', { timeout: 5000 });
  const returned = await p.evaluate(() => document.querySelector('.side-update .side-update-version').textContent.trim());
  ok('le retour sur l’app redemande /api/update', deskSeen.update > hitsBefore, { before: hitsBefore, after: deskSeen.update });
  ok('la nouvelle version réapparaît sans rechargement', returned === 'v9.9.11', returned);

  // Le titre de la page Radar, route inchangée.
  await p.goto(`${BASE}/?dev#/radar`, { waitUntil: 'load' });
  await p.waitForSelector('#main .view h1', { timeout: 8000 });
  const radar = await p.evaluate(() => ({ h1: document.querySelector('#main .view h1').textContent.trim(), hash: location.hash }));
  ok('la page Radar s’intitule Radar de sorties', radar.h1 === 'Radar de sorties', radar);
  ok('la route Radar ne change pas', radar.hash === '#/radar', radar.hash);
  ok('aucune erreur JavaScript (bureau)', deskSeen.errors.length === 0, deskSeen.errors.slice(0, 4));
  await desk.close();

  // ------------------------------------------------------------------ iPhone : l'icône du haut
  const mobile = await browser.newContext({ viewport: { width: 402, height: 874 }, hasTouch: true, isMobile: true, userAgent: UA });
  const m = await mobile.newPage();
  const mobSeen = watch(m);
  await m.route('**/api/update', answer);
  await m.goto(`${BASE}/?dev`, { waitUntil: 'load' });
  await m.waitForSelector('.topbar-acts', { timeout: 8000 });
  await m.waitForTimeout(400);

  const icon = await m.evaluate(() => {
    const el = document.querySelector('.topbar-acts .icon-update');
    const dl = document.querySelector('.topbar-acts a[href="#/telechargements"]');
    if (!el || !dl) return { icon: !!el, downloads: !!dl };
    const r = el.getBoundingClientRect();
    const dr = dl.getBoundingClientRect();
    return {
      icon: true, downloads: true,
      rect: { x: r.x, y: r.y, width: r.width, height: r.height },
      downloadsX: dr.x,
      beforeDownloads: r.x < dr.x,
      visible: !!(r.width && r.height) && getComputedStyle(el).visibility !== 'hidden' && getComputedStyle(el).display !== 'none',
      href: el.getAttribute('href'),
      label: el.getAttribute('aria-label'),
      color: getComputedStyle(el).color,
      text: el.textContent.trim(),
    };
  });
  ok('l’icône d’avis existe sur l’iPhone', icon.icon, icon);
  ok('l’icône d’avis est visible', icon.visible, icon.rect);
  ok('l’icône d’avis précède Téléchargements', icon.beforeDownloads, { iconX: icon.rect && icon.rect.x, downloadsX: icon.downloadsX });
  ok('l’icône d’avis mène aux Réglages', icon.href === '#/reglages', icon.href);
  ok('l’icône d’avis a un aria-label', icon.label === 'Mise à jour de Melos disponible', icon.label);
  ok('l’icône d’avis est en encre d’accent (soleil #ffc83d)', icon.color === 'rgb(255, 200, 61)', icon.color);
  ok('l’icône d’avis n’a pas de texte', icon.text === '', icon.text);
  await m.screenshot({ path: `${OUT}/mobile-update-icon.png` });

  // available: false : l'icône n'existe pas.
  stub = { ...stub, latest: null, available: false };
  await m.goto(`${BASE}/?dev`, { waitUntil: 'load' });
  await m.waitForSelector('.topbar-acts', { timeout: 8000 });
  await m.waitForTimeout(400);
  const hidden = await m.evaluate(() => document.querySelectorAll('.topbar-acts .icon-update').length);
  ok('sans version disponible, l’icône est absente', hidden === 0, hidden);
  ok('aucune erreur JavaScript (iPhone)', mobSeen.errors.length === 0, mobSeen.errors.slice(0, 4));
  await mobile.close();

  const failed = checks.filter((c) => !c.pass).length;
  return JSON.stringify({ checks, failed, updateRequests: deskSeen.update + mobSeen.update });
}
