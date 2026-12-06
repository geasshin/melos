// Parcours bibliothèque : like puis retrait (proposition de suppression), playlist (création, ajout,
// réordonnancement, renommage, retrait), reprise après rechargement, import Spotify (CSV de titres
// Creative Commons de Kevin MacLeod, puis lien public de la playlist de test de Spotify, sans import).
async (page) => {
  const BASE = 'http://127.0.0.1:8766';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/melos-qa/shots';
  const CSV = '/Users/aurelientrouble/Documents/Hermes/melos/tests/fixtures/qa-spotify-cc.csv';
  const log = [];
  const browser = page.context().browser();
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
  const p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', (e) => errors.push(String(e)));
  const api = (path, opts) => p.evaluate(async ([path, opts]) => (await fetch(path, opts)).json(), [path, opts || {}]);
  const toastText = async () => p.evaluate(() => [...document.querySelectorAll('.toast')].map((t) => t.textContent).join(' | '));

  // 1. like puis retrait
  await p.goto(`${BASE}/?dev#/album/2`);
  await p.waitForSelector('.trow');
  await p.click('.trow .more');
  await p.click('.menu button:has-text("Liker")');
  await p.waitForTimeout(500);
  const liked = { toast: await toastText(), heart: await p.$$eval('.trow .heart', (h) => h.length) };
  await p.click('.trow .more');
  await p.click('.menu button:has-text("Retirer des titres likés")');
  await p.waitForSelector('.sheet .body p');
  const unlikeText = await p.$eval('.sheet .body p', (e) => e.textContent);
  await p.screenshot({ path: `${OUT}/flow-unlike.png` });
  await p.click('.sheet button:has-text("Garder le morceau")');
  log.push({ step: 'like', liked, unlikeText });

  // 2. playlist
  await p.click('.trow .more');
  await p.click('.menu button:has-text("Ajouter à une playlist")');
  await p.click('.menu button:has-text("Nouvelle playlist")');
  await p.fill('.sheet input', 'Route du soir');
  await p.click('.sheet button:has-text("Créer")');
  await p.waitForTimeout(600);
  const pls = (await api('/api/playlists')).items.filter((x) => x.kind === 'user');
  const pid = pls.find((x) => x.name === 'Route du soir').id;
  await p.goto(`${BASE}/?dev#/album/3`);
  await p.waitForSelector('.trow');
  for (const i of [0, 1]) {
    await p.click(`.trow >> nth=${i} >> .more`);
    await p.click('.menu button:has-text("Ajouter à une playlist")');
    await p.click('.menu button:has-text("Route du soir")');
    await p.waitForTimeout(400);
  }
  let pl = await api(`/api/playlists/${pid}`);
  const before = pl.tracks.map((t) => t.title);
  await p.goto(`${BASE}/?dev#/playlist/${pid}`);
  await p.waitForSelector('.hero');
  await p.click('.hero button[aria-label="Réordonner"]');
  await p.click('.trow >> nth=1 >> button[aria-label^="Monter"]');
  await p.click('.stickybar button:has-text("Enregistrer")');
  await p.waitForTimeout(600);
  pl = await api(`/api/playlists/${pid}`);
  const afterMove = pl.tracks.map((t) => t.title);
  await p.click('.hero button[aria-label="Plus d’options"]');
  await p.click('.menu button:has-text("Renommer")');
  await p.fill('.sheet input', 'Route de nuit');
  await p.click('.sheet button:has-text("Renommer")');
  await p.waitForTimeout(500);
  await p.click('.trow >> nth=0 >> .more');
  await p.click('.menu button:has-text("Retirer de cette playlist")');
  await p.waitForTimeout(600);
  pl = await api(`/api/playlists/${pid}`);
  await p.screenshot({ path: `${OUT}/flow-playlist.png` });
  log.push({ step: 'playlist', before, afterMove, renamed: pl.playlist.name, afterRemove: pl.tracks.map((t) => t.title) });

  // 3. reprise après rechargement
  await p.click('.hero .play-btn');
  await p.waitForTimeout(2500);
  const t1 = await p.evaluate(() => ({ t: document.getElementById('audio').currentTime, title: document.querySelector('.mini .t').textContent }));
  await p.evaluate(() => document.getElementById('audio').pause());
  await p.waitForTimeout(800);
  await p.reload();
  await p.waitForSelector('.mini .t', { timeout: 8000 });
  await p.waitForTimeout(1200);
  const t2 = await p.evaluate(() => ({ t: document.getElementById('audio').currentTime, title: document.querySelector('.mini .t').textContent, paused: document.getElementById('audio').paused }));
  log.push({ step: 'reprise', avant: t1, apres: t2 });

  // 4. import Spotify par CSV (titres CC) puis lien public (aperçu seulement)
  await p.goto(`${BASE}/?dev#/import-spotify`);
  await p.waitForSelector('input[type=file]', { state: 'attached' });
  await p.setInputFiles('input[type=file]', CSV);
  await p.waitForSelector('.pick', { timeout: 15000 });
  const preview = await p.evaluate(() => ({ items: document.querySelectorAll('.pick').length, kind: document.querySelector('.hero .kind').textContent, title: document.querySelector('.hero h1').textContent }));
  await p.screenshot({ path: `${OUT}/flow-spotify-csv.png` });
  await p.click('.stickybar button:has-text("Importer")');
  await p.waitForFunction(() => location.hash.startsWith('#/playlist/'), null, { timeout: 10000 });
  const importPid = Number(p.url().split('/').pop());
  const started = Date.now();
  let imported = null;
  for (let i = 0; i < 60; i++) {
    const d = await api('/api/downloads?scope=active');
    if (d.active === 0) { imported = await api(`/api/playlists/${p.url().split('/').pop()}`); break; }
    await p.waitForTimeout(2000);
  }
  const dls = (await api('/api/downloads?scope=recent')).items.filter((d) => d.source === 'spotify').map((d) => ({ t: d.title, s: d.status, e: d.error }));
  log.push({ step: 'spotify-csv', preview, seconds: Math.round((Date.now() - started) / 1000), playlist: imported && { name: imported.playlist.name, tracks: imported.tracks.map((t) => `${t.title} — ${t.artist}`) }, downloads: dls });
  await p.reload();
  await p.waitForTimeout(1200);
  await p.screenshot({ path: `${OUT}/flow-spotify-playlist.png` });
  await p.goto(`${BASE}/?dev#/import-spotify`);
  await p.fill('input[inputmode=url]', 'https://open.spotify.com/playlist/3cEYpjA9oz9GiPac4AsH4n?si=test');
  await p.click('button:has-text("Lire la playlist")');
  await p.waitForSelector('.pick', { timeout: 15000 });
  const embed = await p.evaluate(() => ({ items: document.querySelectorAll('.pick').length, kind: document.querySelector('.hero .kind').textContent,
    first: document.querySelector('.pick .t').textContent, name: document.querySelector('.hero h1').textContent }));
  await p.screenshot({ path: `${OUT}/flow-spotify-embed.png` });
  log.push({ step: 'spotify-lien', embed });
  await ctx.close();
  return JSON.stringify({ log, errors, importPid });
}
