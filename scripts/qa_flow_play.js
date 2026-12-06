// Parcours réel : recherche YouTube Music → appui → téléchargement → lecture → suivant/précédent/aléatoire/répétition.
// Le titre visé est sous licence Creative Commons BY (Kevin MacLeod, « Monkeys Spinning Monkeys »).
async (page) => {
  const BASE = 'http://127.0.0.1:8766';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/melos-qa/shots';
  const log = [];
  const browser = page.context().browser();
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
  const p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', (e) => errors.push(String(e)));
  const state = () => p.evaluate(() => {
    const a = document.getElementById('audio');
    return { src: a.currentSrc.replace(location.origin, ''), paused: a.paused, t: Math.round(a.currentTime * 10) / 10,
      title: navigator.mediaSession && navigator.mediaSession.metadata ? navigator.mediaSession.metadata.title : null,
      mini: (document.querySelector('.mini .t') || {}).textContent || null };
  });
  await p.goto(`${BASE}/?dev#/recherche`);
  await p.waitForTimeout(800);
  await p.fill('input[type=search]', 'Kevin MacLeod Monkeys Spinning Monkeys');
  await p.waitForSelector('.best', { timeout: 20000 });
  const best = await p.evaluate(() => ({ text: document.querySelector('.best').innerText.replace(/\s+/g, ' ').slice(0, 220),
    rows: [...document.querySelectorAll('.crow')].length }));
  log.push({ step: 'catalogue', best });
  await p.screenshot({ path: `${OUT}/flow-search.png` });
  await p.click('.best .btn-primary');
  const t0 = Date.now();
  await p.waitForFunction(() => { const a = document.getElementById('audio'); return a.currentSrc.includes('/api/stream/') && !a.paused && a.currentTime > 0.5; }, null, { timeout: 60000 });
  log.push({ step: 'tap→lecture', ms: Date.now() - t0, state: await state() });
  await p.screenshot({ path: `${OUT}/flow-playing.png` });
  // Album entier de la bibliothèque, puis commandes.
  await p.goto(`${BASE}/?dev#/album/1`);
  await p.waitForSelector('.hero .play-btn');
  await p.click('.hero .play-btn');
  await p.waitForTimeout(1200);
  log.push({ step: 'album', state: await state(), rows: await p.$$eval('.trow', (r) => r.length) });
  await p.click('.mini .tap');
  await p.waitForTimeout(500);
  await p.screenshot({ path: `${OUT}/flow-nowplaying.png` });
  await p.click('.np-controls button[aria-label="Suivant"]');
  await p.waitForTimeout(900);
  const afterNext = await state();
  await p.click('.np-controls button[aria-label="Précédent"]');
  await p.waitForTimeout(900);
  const afterPrev = await state();
  await p.click('.np-controls button[aria-label="Lecture aléatoire"]');
  await p.click('.np-controls button[aria-label="Répétition désactivée"]');
  await p.waitForTimeout(300);
  const modes = await p.evaluate(() => [...document.querySelectorAll('.np-controls .icon-btn.on')].map((b) => b.getAttribute('aria-label')));
  // Avancer jusqu’à 2 s de la fin : le passage automatique doit enchaîner.
  const before = await state();
  await p.evaluate(() => { const a = document.getElementById('audio'); a.currentTime = Math.max(0, a.duration - 1.5); });
  await p.waitForTimeout(3500);
  const auto = await state();
  log.push({ step: 'commandes', afterNext, afterPrev, modes, autoAdvance: { from: before.title, to: auto.title, playing: !auto.paused } });
  await p.click('.np-top button[aria-label="Fermer la lecture en cours"]');
  await ctx.close();
  return JSON.stringify({ log, errors });
}
