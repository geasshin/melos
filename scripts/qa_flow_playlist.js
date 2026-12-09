// Parcours réel : playlist. Création depuis la bibliothèque, ajout de deux titres par la fiche d’un
// titre (menu ⋯ puis l’entrée à plus), réordonnancement par les flèches de la page, lecture, puis
// lecture de la file d’attente. La playlist est supprimée à la fin pour laisser les données propres.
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
  const toastText = () => p.evaluate(() => [...document.querySelectorAll('.toast')].map((t) => t.textContent).join(' | '));
  const NAME = 'Parcours du soir';

  await p.goto(`${BASE}/?dev#/`);
  await p.waitForTimeout(400);
  const albums = (await api('/api/albums')).items;
  const album = albums.find((a) => a.title === 'Pacifique');
  assert(album, 'album « Pacifique » absent de la bibliothèque');
  const tl = await api(`/api/albums/${album.id}/tracklist`);
  const two = tl.rows.slice(0, 2).map((r) => r.track);
  assert(two.length === 2 && two.every(Boolean), 'la fiche « Pacifique » ne montre pas deux titres');

  // 1. créer la playlist par l’interface.
  await p.goto(`${BASE}/?dev#/bibliotheque/playlists`);
  await p.waitForFunction(() => [...document.querySelectorAll('button')].some((b) => b.textContent.includes('Nouvelle playlist')), null, { timeout: 8000 });
  await p.click('button:has-text("Nouvelle playlist")');
  await p.waitForFunction(() => document.querySelector('.sheet h2') && document.querySelector('.sheet h2').textContent === 'Nouvelle playlist', null, { timeout: 5000 });
  await p.fill('.sheet input', NAME);
  await p.click('.sheet button:has-text("Créer")');
  await p.waitForFunction(() => location.hash.startsWith('#/playlist/'), null, { timeout: 8000 });
  const pid = Number(p.url().split('/').pop());
  await p.waitForFunction(() => document.querySelector('.hero h1'), null, { timeout: 8000 });
  const created = await p.evaluate(() => ({ title: document.querySelector('.hero h1').textContent, rows: document.querySelectorAll('.trow').length, surtitle: !!document.querySelector('.hero .kind') }));
  assert(!created.surtitle, 'la playlist neuve porte encore un surtitre (G5)');
  assert(created.title === NAME, `la playlist ouverte s’appelle « ${created.title} »`);
  assert(created.rows === 0, `la playlist neuve montre déjà ${created.rows} titre(s)`);
  log.push({ step: 'creation', id: pid, ...created });

  // 2. ajouter deux titres par le menu de leur fiche.
  await p.goto(`${BASE}/?dev#/album/${album.id}`);
  await p.waitForFunction(() => document.querySelectorAll('.trow').length === 4, null, { timeout: 8000 });
  for (let i = 0; i < 2; i += 1) {
    await p.click(`.trow >> nth=${i} >> .more`);
    await p.waitForFunction(() => [...document.querySelectorAll('.menu button')].some((b) => b.textContent.includes('Ajouter à une playlist')), null, { timeout: 5000 });
    await p.click('.menu button:has-text("Ajouter à une playlist")');
    await p.waitForFunction(() => document.querySelector('.sheet h2') && document.querySelector('.sheet h2').textContent === 'Ajouter à une playlist', null, { timeout: 5000 });
    await p.click(`.sheet .menu button:has-text("${NAME}")`);
    await p.waitForFunction((n) => [...document.querySelectorAll('.toast')].some((t) => t.textContent.includes(n)), NAME, { timeout: 8000 });
    await p.waitForFunction(() => !document.querySelector('.sheet'), null, { timeout: 5000 });
  }
  let pl = await api(`/api/playlists/${pid}`);
  const added = pl.tracks.map((t) => t.title);
  assert(JSON.stringify(added) === JSON.stringify(two.map((t) => t.title)), `ordre après ajout inattendu : ${added.join(', ')}`);
  log.push({ step: 'ajout', titres: added });

  // 3. réordonner : le second monte, on enregistre.
  await p.goto(`${BASE}/?dev#/playlist/${pid}`);
  await p.waitForFunction(() => document.querySelectorAll('.trow').length === 2, null, { timeout: 8000 });
  await p.click('.hero button[aria-label="Réordonner"]');
  await p.waitForFunction(() => [...document.querySelectorAll('.trow button')].some((b) => (b.getAttribute('aria-label') || '').startsWith('Monter')), null, { timeout: 5000 });
  await p.click('.trow >> nth=1 >> button[aria-label^="Monter"]');
  await p.click('.stickybar button:has-text("Enregistrer")');
  await p.waitForFunction(() => !document.querySelector('.stickybar'), null, { timeout: 8000 });
  pl = await api(`/api/playlists/${pid}`);
  const reordered = pl.tracks.map((t) => t.title);
  assert(JSON.stringify(reordered) === JSON.stringify([two[1].title, two[0].title]), `ordre après réordonnancement inattendu : ${reordered.join(', ')}`);
  await p.screenshot({ path: `${OUT}/flow-playlist.png` });
  log.push({ step: 'reordonnancement', titres: reordered });

  // 4. jouer la playlist et lire la file.
  await p.click('.hero .play-btn');
  await p.waitForFunction(() => { const a = document.getElementById('audio'); return a.currentSrc.includes('/api/stream/') && !a.paused; }, null, { timeout: 20000 });
  await p.goto(`${BASE}/?dev#/file`);
  await p.waitForFunction(() => document.querySelectorAll('.trow').length >= 2, null, { timeout: 8000 });
  const queue = await p.evaluate(() => ({
    titles: [...document.querySelectorAll('.trow .t')].map((e) => e.textContent),
    context: (document.querySelector('.section-head .more') || {}).textContent,
    current: (document.querySelector('.trow.playing .t') || {}).textContent,
  }));
  assert(queue.titles[0] === two[1].title && queue.titles[1] === two[0].title,
    `la file ne porte pas les deux titres dans l’ordre : ${queue.titles.join(', ')}`);
  log.push({ step: 'lecture', file: queue });
  await p.evaluate(() => document.getElementById('audio').pause());

  // 5. supprimer la playlist (le parcours ne laisse rien).
  await p.goto(`${BASE}/?dev#/playlist/${pid}`);
  await p.waitForFunction(() => document.querySelector('.hero h1'), null, { timeout: 8000 });
  await p.click('.hero button[aria-label="Plus d’options"]');
  await p.click('.menu button:has-text("Supprimer la playlist")');
  await p.waitForFunction(() => document.querySelector('.sheet h2') && document.querySelector('.sheet h2').textContent === 'Supprimer la playlist ?', null, { timeout: 5000 });
  await p.click('.sheet button:has-text("Supprimer")');
  await p.waitForFunction(() => location.hash.startsWith('#/bibliotheque'), null, { timeout: 8000 });
  const left = (await api('/api/playlists')).items.some((x) => x.id === pid);
  assert(!left, 'la playlist est encore là après suppression');
  log.push({ step: 'suppression', id: pid, restant: false });
  assert(errors.length === 0, `erreurs JavaScript : ${errors.join(' | ')}`);

  await ctx.close();
  return JSON.stringify({ ok: true, playlist: NAME, log, errors });
}