// Parcours réel : le mix du jour depuis l’accueil. Le premier mix s’ouvre, se lance, sa file porte
// bien ses titres, puis « Suivant » passe au deuxième titre de la file.
async (page) => {
  const BASE = 'http://127.0.0.1:8784';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/melos-wt/parcours-data/shots';
  const log = [];
  const assert = (ok, message) => { if (!ok) throw new Error(message); };
  const browser = page.context().browser();
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
  const p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', (e) => errors.push(String(e)));
  const api = (path) => p.evaluate(async (u) => (await fetch(u)).json(), BASE + path);
  const audio = () => p.evaluate(() => { const a = document.getElementById('audio'); return { src: a.currentSrc.replace(location.origin, ''), paused: a.paused, t: Math.round(a.currentTime * 10) / 10 }; });

  await p.goto(`${BASE}/?dev#/`);
  await p.waitForFunction(() => document.querySelectorAll('.mixcard').length > 0, null, { timeout: 10000 });
  const cards = await p.evaluate(() => [...document.querySelectorAll('.mixcard')].map((a) => ({ href: a.getAttribute('href'), name: a.querySelector('.t').textContent })));
  assert(cards.length >= 3, `l’accueil montre ${cards.length} mix, attendu au moins 3`);
  const mixId = Number(cards[0].href.split('/').pop());
  const detail = await api(`/api/mixes/${mixId}`);
  const expected = detail.tracks.map((t) => t.title);
  assert(expected.length >= 3, `le mix « ${cards[0].name} » ne porte que ${expected.length} titre(s)`);

  await p.click('.mixcard >> nth=0');
  await p.waitForFunction(() => location.hash.startsWith('#/mix/'), null, { timeout: 8000 });
  await p.waitForFunction(() => document.querySelectorAll('.trow').length > 0, null, { timeout: 8000 });
  const view = await p.evaluate(() => ({ title: document.querySelector('.hero h1').textContent, rows: document.querySelectorAll('.trow').length, surtitle: !!document.querySelector('.hero .kind') }));
  assert(!view.surtitle, 'la page du mix porte encore un surtitre (G5)');
  assert(view.title === cards[0].name, `la page ouverte est « ${view.title} », pas « ${cards[0].name} »`);
  assert(view.rows === expected.length, `la page montre ${view.rows} titres, le mix en compte ${expected.length}`);

  await p.click('.hero .play-btn');
  await p.waitForFunction(() => { const a = document.getElementById('audio'); return a.currentSrc.includes('/api/stream/') && !a.paused; }, null, { timeout: 20000 });
  const playing = await audio();
  await p.screenshot({ path: `${OUT}/flow-mix.png` });

  await p.goto(`${BASE}/?dev#/file`);
  await p.waitForFunction((n) => document.querySelectorAll('.trow').length === n, expected.length, { timeout: 8000 });
  const queue = await p.evaluate(() => ({ titles: [...document.querySelectorAll('.trow .t')].map((e) => e.textContent), from: document.querySelector('.section-head .more').textContent, current: (document.querySelector('.trow.playing .t') || {}).textContent }));
  assert(JSON.stringify(queue.titles) === JSON.stringify(expected), `la file ne porte pas les titres du mix : ${queue.titles.join(' | ')}`);
  assert(queue.current === expected[0], `le titre en cours est « ${queue.current} », attendu « ${expected[0]} »`);
  log.push({ step: 'mix', name: cards[0].name, titre: view.title, rows: view.rows, playing, file: queue.titles.length, current: queue.current });

  // Suivant depuis la lecture en cours.
  await p.click('.mini .tap');
  await p.waitForFunction(() => !!document.querySelector('.np-controls'), null, { timeout: 5000 });
  await p.click('.np-controls button[aria-label="Suivant"]');
  await p.waitForFunction((title) => { const e = document.querySelector('.np-main .t'); return e && e.textContent === title; }, expected[1], { timeout: 8000 });
  const after = await p.evaluate(() => ({ title: document.querySelector('.np-main .t').textContent, context: document.querySelector('.np-top .ctx b').textContent.trim() }));
  await p.screenshot({ path: `${OUT}/flow-mix-next.png` });
  await p.click('.np-top button[aria-label="Fermer la lecture en cours"]');
  await p.waitForFunction(() => !document.querySelector('.np'), null, { timeout: 5000 });
  assert(after.title === expected[1], `« Suivant » a ouvert « ${after.title} », attendu « ${expected[1]} »`);
  log.push({ step: 'suivant', apres: after, attendu: expected[1] });
  await p.evaluate(() => document.getElementById('audio').pause());
  assert(errors.length === 0, `erreurs JavaScript : ${errors.join(' | ')}`);

  await ctx.close();
  return JSON.stringify({ ok: true, log, errors });
}