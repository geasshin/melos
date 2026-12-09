// Parcours suivi et réglages : aimer un artiste réel (Deezer), discographie, vérification du radar,
// rétention simulée sur la base de QA, réglages, navigateur de dossiers, téléchargements, vue bureau.
async (page) => {
  const BASE = 'http://127.0.0.1:8766';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/melos-qa/shots';
  const log = [];
  const browser = page.context().browser();
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
  const p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', (e) => errors.push(String(e)));
  const api = (path, opts) => p.evaluate(async ([path, opts]) => { const r = await fetch(path, opts); return { status: r.status, body: await r.json().catch(() => null) }; }, [path, opts || {}]);
  await p.goto(`${BASE}/?dev#/`);
  await p.waitForTimeout(600);

  // 1. Aimer Kevin MacLeod (artiste réel, titres CC déjà téléchargés) : bibliothèque et Radar
  const artists = (await api('/api/artists?sort=name')).body.items;
  const kevin = artists.find((a) => a.name === 'Kevin MacLeod');
  await p.goto(`${BASE}/?dev#/artiste/${kevin.id}`);
  await p.waitForSelector('.artist-heart');
  await p.click('.artist-heart');
  await p.waitForFunction(() => document.querySelector('.artist-heart').getAttribute('aria-pressed') === 'true', null, { timeout: 15000 });
  await p.waitForSelector('.disco .tile', { timeout: 20000 });
  const disco = await p.evaluate(() => ({ count: document.querySelectorAll('.disco .tile').length,
    owned: document.querySelectorAll('.disco .badge-own').length, first: document.querySelector('.disco .tile .t').textContent,
    hint: (document.querySelector('.hero .hint') || {}).textContent }));
  await p.screenshot({ path: `${OUT}/flow-artist.png` });
  const follows = (await api('/api/radar')).body.artists;
  log.push({ step: 'aime', follows: follows.map((f) => ({ name: f.name, deezer_id: f.deezer_id, last: f.last_release_date })), disco });

  // 2. Fictif : un artiste inconnu du catalogue s’aime quand même (le cœur ne dépend pas du réseau),
  // le Radar posera son repère s’il le trouve un jour. On le retire aussitôt.
  const fake = artists.find((a) => a.name === 'Néons Sauvages');
  const like = (liked) => api(`/api/artists/${fake.id}/like`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ liked }) });
  const r = await like(true);
  await like(false);
  log.push({ step: 'aime-inconnu', status: r.status, liked: r.body && r.body.artist && r.body.artist.liked, deezer_id: r.body && r.body.artist && r.body.artist.deezer_id });

  // 3. Radar : vérification réelle (rien de neuf attendu), vue
  await p.goto(`${BASE}/?dev#/radar`);
  await p.waitForSelector('.hero');
  await p.click('button:has-text("Vérifier maintenant")');
  await p.waitForTimeout(6000);
  const radar = (await api('/api/radar')).body;
  await p.screenshot({ path: `${OUT}/flow-radar.png` });
  log.push({ step: 'radar', last_check_at: radar.last_check_at, job: radar.job, tracks: radar.tracks.length, retention: radar.retention_days });

  // 4. Réglages
  await p.goto(`${BASE}/?dev#/reglages`);
  await p.waitForSelector('.list');
  const settings = (await api('/api/settings')).body;
  await p.waitForTimeout(800);
  await p.screenshot({ path: `${OUT}/flow-settings.png`, fullPage: false });
  const qr = await p.evaluate(() => !!document.querySelector('.qr svg'));
  log.push({ step: 'reglages', version: settings.version, ytdlp: settings.ytdlp, tools: settings.tools, disk: settings.disk, addresses: settings.addresses, qr });

  // 5. Navigateur de dossiers (import)
  await p.goto(`${BASE}/?dev#/bibliotheque`);
  await p.waitForSelector('button[aria-label="Importer de la musique"]');
  await p.click('button[aria-label="Importer de la musique"]');
  await p.waitForSelector('.folder-list button', { timeout: 8000 });
  const fsv = await p.evaluate(() => ({ path: document.querySelector('.sheet input').value, entries: document.querySelectorAll('.folder-list button').length }));
  await p.screenshot({ path: `${OUT}/flow-import.png` });
  await p.keyboard.press('Escape');
  log.push({ step: 'import-dossier', fsv });

  // 6. Téléchargements
  await p.goto(`${BASE}/?dev#/telechargements`);
  await p.waitForTimeout(1000);
  const dl = await p.evaluate(() => ({ rows: document.querySelectorAll('.dl').length }));
  await p.screenshot({ path: `${OUT}/flow-downloads.png` });
  log.push({ step: 'telechargements', dl });
  await ctx.close();

  // 7. Bureau : lecture et barre
  const dctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const d = await dctx.newPage();
  d.on('pageerror', (e) => errors.push(String(e)));
  await d.goto(`${BASE}/?dev#/album/4`);
  await d.waitForSelector('.hero .play-btn');
  await d.click('.hero .play-btn');
  await d.waitForTimeout(1500);
  await d.screenshot({ path: `${OUT}/d-album-playing.png` });
  await d.click('.bar button[aria-label="Lecture en cours"]');
  await d.waitForTimeout(600);
  await d.screenshot({ path: `${OUT}/d-nowplaying.png` });
  await d.keyboard.press('Escape');
  await d.goto(`${BASE}/?dev#/`);
  await d.waitForTimeout(1200);
  await d.screenshot({ path: `${OUT}/d-home-playing.png` });
  const bar = await d.evaluate(() => ({ title: (document.querySelector('.bar .now .t') || {}).textContent, vol: !!document.querySelector('.bar .volume input') }));
  log.push({ step: 'bureau', bar });
  await dctx.close();
  return JSON.stringify({ log, errors });
}
