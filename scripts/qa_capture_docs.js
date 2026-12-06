// Captures de livraison : cinq écrans iPhone et un écran Mac, en deviceScaleFactor 2,
// écrits dans docs/captures/. Les données sont une bibliothèque de démonstration fictive.
//   .venv/bin/python scripts/qa_library.py <scratch>/import
//   .venv/bin/python -m melos --port 8766 --data-dir <scratch>/data --music-dir <scratch>/music
//   POST /api/library/import {"path": "<scratch>/import"}
//   playwright-cli -s=<session> open --browser=webkit http://127.0.0.1:8766/?dev#/
//   playwright-cli -s=<session> run-code --filename=scripts/qa_capture_docs.js
async (page) => {
  const BASE = 'http://127.0.0.1:8766';
  const OUT = '/Users/aurelientrouble/Documents/Hermes/melos/docs/captures';
  const PHONE = [['/', 'iphone-accueil'], ['/album/1', 'iphone-album'], ['/recherche?q=Monkeys', 'iphone-recherche'],
    ['/mix/1', 'iphone-mix'], ['/reglages', 'iphone-reglages']];
  const browser = page.context().browser();
  const errors = [];
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
  const p = await ctx.newPage();
  p.on('pageerror', (e) => errors.push(String(e)));
  for (const [route, name] of PHONE) {
    await p.goto(`${BASE}/?dev#${route}`);
    await p.waitForTimeout(1800);
    await p.screenshot({ path: `${OUT}/${name}.png` });
  }
  // Lecture en cours : ouvrir le mini-lecteur après avoir lancé un album.
  await p.goto(`${BASE}/?dev#/album/4`);
  await p.waitForSelector('.hero .play-btn');
  await p.click('.hero .play-btn');
  await p.waitForTimeout(1500);
  await p.screenshot({ path: `${OUT}/iphone-accueil-lecture.png` });
  await p.click('.mini .tap');
  await p.waitForTimeout(700);
  await p.screenshot({ path: `${OUT}/iphone-lecture.png` });
  await ctx.close();
  const dctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const d = await dctx.newPage();
  d.on('pageerror', (e) => errors.push(String(e)));
  await d.goto(`${BASE}/?dev#/bibliotheque`);
  await d.waitForSelector('.trow');
  await d.click('.trow');
  await d.waitForTimeout(1500);
  await d.screenshot({ path: `${OUT}/mac-bibliotheque.png` });
  await d.goto(`${BASE}/?dev#/`);
  await d.waitForTimeout(1500);
  await d.screenshot({ path: `${OUT}/mac-accueil.png` });
  await dctx.close();
  return JSON.stringify({ files: PHONE.length + 4, errors });
}
