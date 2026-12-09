// Parcours réel : le like d’un album. Le produit a une règle précise : aimer un album l’ajoute à la
// bibliothèque, sans aimer ses morceaux (test_library.py::test_an_album_is_liked_for_itself…). Le
// parcours met donc un titre de côté (dé-aimé) pour rendre cette indépendance visible, aime l’album,
// vérifie qu’il entre dans la bibliothèque et que la tracklist ne bouge pas, puis le retire.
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
  const albumHeart = () => p.evaluate(() => document.querySelector('.hero .heart').getAttribute('aria-pressed'));
  const waitAlbumHeart = (v) => p.waitForFunction((x) => document.querySelector('.hero .heart').getAttribute('aria-pressed') === x, v, { timeout: 10000 });
  const trackLikes = async (id) => (await api(`/api/albums/${id}/tracklist`)).rows.map((r) => !!(r.track && r.track.liked));
  const inAlbums = async (id) => (await api('/api/albums')).items.some((a) => a.id === id);
  const dismissSheet = async () => {
    await p.waitForFunction(() => !!document.querySelector('.sheet .actions-row button'), null, { timeout: 8000 });
    await p.click('.sheet .actions-row button >> nth=0');
    await p.waitForFunction(() => !document.querySelector('.sheet'), null, { timeout: 5000 });
  };

  await p.goto(`${BASE}/?dev#/`);
  await p.waitForTimeout(400);
  const albums = (await api('/api/albums')).items;
  const album = albums.find((a) => a.title === 'Atlas');
  assert(album, 'album « Atlas » absent de la bibliothèque');
  await p.goto(`${BASE}/?dev#/album/${album.id}`);
  await p.waitForFunction(() => document.querySelectorAll('.trow').length === 4, null, { timeout: 8000 });
  assert(await albumHeart() === 'true', 'l’album devrait être aimé au départ');

  // Alignement des lignes : le cœur et la durée tombent au même endroit que la ligne ait son bouton
  // « options », une case à sa place (titre absent) ou pas de cœur du tout. Un cœur décalé de 6 px sur
  // les lignes absentes, vu le 9 décembre 2026 : la case qui remplace le bouton mesurait 34 px pour 40.
  const align = await p.evaluate(async () => {
    const row = document.querySelector('.trow');
    const list = row.parentElement;
    const made = [];
    const make = (kind) => {
      const c = row.cloneNode(true);
      if (kind === 'absente') {
        c.classList.add('missing');
        c.querySelector('.more').replaceWith(Object.assign(document.createElement('span'), { className: 'more-slot' }));
      }
      if (kind === 'sans-coeur') {
        c.classList.add('missing', 'away');
        c.querySelector('.heart').replaceWith(Object.assign(document.createElement('span'), { className: 'heart-slot' }));
        c.querySelector('.more').replaceWith(Object.assign(document.createElement('span'), { className: 'more-slot' }));
      }
      list.appendChild(c); made.push(c);
      return c;
    };
    const absente = make('absente'); const sansCoeur = make('sans-coeur');
    await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
    const left = (el) => Math.round(el.getBoundingClientRect().left);
    const res = {
      present: [left(row.querySelector('.heart')), left(row.querySelector('.dur'))],
      absente: [left(absente.querySelector('.heart')), left(absente.querySelector('.dur'))],
      sansCoeur: [null, left(sansCoeur.querySelector('.dur'))],
    };
    for (const c of made) c.remove();
    return res;
  });
  assert(align.absente[0] === align.present[0], `cœur décalé sur une ligne absente : ${align.absente[0]} px contre ${align.present[0]}`);
  assert(align.absente[1] === align.present[1], `durée décalée sur une ligne absente : ${align.absente[1]} px contre ${align.present[1]}`);
  assert(align.sansCoeur[1] === align.present[1], `durée décalée sur une ligne sans cœur : ${align.sansCoeur[1]} px contre ${align.present[1]}`);
  log.push({ step: 'alignement', ...align });

  // Mise en place : un titre dé-aimé, pour voir si le like d’album le touche.
  if ((await trackLikes(album.id))[0]) {
    await p.click('.trow >> nth=0 >> .heart');
    await dismissSheet();
    await p.waitForFunction(() => document.querySelector('.trow .heart').getAttribute('aria-pressed') === 'false', null, { timeout: 8000 });
  }
  const before = await trackLikes(album.id);
  assert(JSON.stringify(before) === JSON.stringify([false, true, true, true]), `état de départ inattendu : ${JSON.stringify(before)}`);

  // 1. retirer l’album : il quitte la bibliothèque, ses titres ne bougent pas.
  await p.click('.hero .heart');
  await waitAlbumHeart('false');
  const unlikeToast = await toastText();
  assert(!(await inAlbums(album.id)), 'l’album est encore dans la bibliothèque après le retrait');
  assert(JSON.stringify(await trackLikes(album.id)) === JSON.stringify(before), 'les titres ont changé lors du retrait de l’album');
  log.push({ step: 'retrait', toast: unlikeToast, dansLaBibliotheque: false, titres: before });

  // 2. aimer l’album : il entre dans la bibliothèque, ses titres ne suivent pas (règle voulue).
  await p.click('.hero .heart');
  await waitAlbumHeart('true');
  const likeToast = await toastText();
  assert(await inAlbums(album.id), 'l’album n’est pas entré dans la bibliothèque');
  const afterLike = await trackLikes(album.id);
  assert(JSON.stringify(afterLike) === JSON.stringify(before), `les titres ont suivi le like d’album : ${JSON.stringify(afterLike)}`);
  await p.goto(`${BASE}/?dev#/bibliotheque/albums`);
  await p.waitForFunction(() => [...document.querySelectorAll('.tile .t')].some((e) => e.textContent === 'Atlas'), null, { timeout: 10000 });
  const tile = await p.evaluate(() => [...document.querySelectorAll('.tile')].find((e) => e.querySelector('.t') && e.querySelector('.t').textContent === 'Atlas').innerText.replace(/\s+/g, ' '));
  await p.screenshot({ path: `${OUT}/flow-album-like.png` });
  log.push({ step: 'like', toast: likeToast, tuile: tile, titresSuivent: false, titres: afterLike });

  // 3. retirer l’album et vérifier qu’il sort de la grille.
  await p.goto(`${BASE}/?dev#/album/${album.id}`);
  await p.waitForFunction(() => document.querySelectorAll('.trow').length === 4, null, { timeout: 8000 });
  await p.click('.hero .heart');
  await waitAlbumHeart('false');
  assert(!(await inAlbums(album.id)), 'l’album est encore dans la bibliothèque');
  await p.goto(`${BASE}/?dev#/bibliotheque/albums`);
  await p.waitForFunction(() => document.querySelectorAll('.tile').length > 0, null, { timeout: 10000 });
  await p.waitForTimeout(400);
  const tiles = await p.evaluate(() => [...document.querySelectorAll('.tile .t')].map((e) => e.textContent));
  assert(!tiles.includes('Atlas'), 'la grille des albums montre encore « Atlas »');
  log.push({ step: 'retrait-final', albums: tiles.length, atlas: false });

  // 4. remettre l’album et le titre dans leur état d’origine.
  await p.goto(`${BASE}/?dev#/album/${album.id}`);
  await p.waitForFunction(() => document.querySelectorAll('.trow').length === 4, null, { timeout: 8000 });
  await p.click('.hero .heart');
  await waitAlbumHeart('true');
  await p.click('.trow >> nth=0 >> .heart');
  await p.waitForFunction(() => document.querySelector('.trow .heart').getAttribute('aria-pressed') === 'true', null, { timeout: 8000 });
  log.push({ step: 'remise', album: await albumHeart(), titres: await trackLikes(album.id) });
  assert(errors.length === 0, `erreurs JavaScript : ${errors.join(' | ')}`);

  await ctx.close();
  return JSON.stringify({ ok: true, album: { id: album.id, title: album.title }, log, errors });
}