// Parcours réel : le like d’un titre. La bibliothèque fictive arrive entièrement aimée : le parcours
// retire d’abord le like du premier titre de « Zone franche » (mise en place), le remet, vérifie sa
// présence dans la bibliothèque, le retire et revérifie, puis le remet pour laisser les données comme
// il les a trouvées.
//
// Constat joint : la vue « Titres likés » n’a aucune route. `#/likes` est déclaré vers `library`
// (router.js), alors que `LikedView` est monté sous le nom `liked` (app.js). Le parcours ouvre donc
// `#/likes`, note ce que l’écran montre, et vérifie le titre dans la bibliothèque, qui est la liste
// des titres aimés.
async (page) => {
  const BASE = 'http://127.0.0.1:8784';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/melos-wt/parcours-data/shots';
  const log = [];
  const findings = [];
  const assert = (ok, message) => { if (!ok) throw new Error(message); };
  const browser = page.context().browser();
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
  const p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', (e) => errors.push(String(e)));
  const api = (path) => p.evaluate(async (u) => (await fetch(u)).json(), BASE + path);
  const likedApi = async () => (await api('/api/liked')).items;
  const tracksTotal = async () => (await api('/api/tracks?limit=1')).total;
  const heart = () => p.evaluate(() => document.querySelector('.trow .heart').getAttribute('aria-pressed'));
  const waitHeart = (value) => p.waitForFunction((v) => document.querySelector('.trow .heart').getAttribute('aria-pressed') === v, value, { timeout: 8000 });
  const toastText = () => p.evaluate(() => [...document.querySelectorAll('.toast')].map((t) => t.textContent).join(' | '));
  const dismissSheet = async () => {
    await p.waitForFunction(() => !!document.querySelector('.sheet .actions-row button'), null, { timeout: 8000 });
    const text = await p.evaluate(() => document.querySelector('.sheet').innerText.replace(/\s+/g, ' ').slice(0, 300));
    await p.click('.sheet .actions-row button >> nth=0');
    await p.waitForFunction(() => !document.querySelector('.sheet'), null, { timeout: 5000 });
    return text;
  };

  await p.goto(`${BASE}/?dev#/`);
  await p.waitForTimeout(400);
  const albums = (await api('/api/albums')).items;
  const album = albums.find((a) => a.title === 'Zone franche');
  assert(album, 'album « Zone franche » absent de la bibliothèque');
  const tl = await api(`/api/albums/${album.id}/tracklist`);
  const track = tl.rows[0].track;
  assert(track && track.title, 'la fiche de « Zone franche » ne montre aucun titre');

  await p.goto(`${BASE}/?dev#/album/${album.id}`);
  await p.waitForFunction(() => document.querySelectorAll('.trow').length === 4, null, { timeout: 8000 });
  // Une exécution interrompue peut laisser ce titre dé-aimé : on repart d’un état aimé.
  if (await heart() === 'false') {
    await p.click('.trow >> nth=0 >> .heart');
    await waitHeart('true');
    log.push({ step: 'normalisation', liked: (await likedApi()).length });
  }
  assert(await heart() === 'true', 'le premier titre devrait être aimé au départ');
  const likedBefore = (await likedApi()).length;
  const totalBefore = await tracksTotal();

  // 1. mise en place : retirer le like pour avoir un titre à aimer par l’interface.
  await p.click('.trow >> nth=0 >> .heart');
  const setupSheet = await dismissSheet();
  await waitHeart('false');
  const afterSetup = await likedApi();
  assert(!afterSetup.some((t) => t.id === track.id), 'le titre est encore dans « Titres likés » après le retrait');
  assert(afterSetup.length === likedBefore - 1, `« Titres likés » devrait passer à ${likedBefore - 1}, vu ${afterSetup.length}`);
  assert(await tracksTotal() === totalBefore - 1, 'la bibliothèque n’a pas perdu le titre');
  log.push({ step: 'mise-en-place', sheet: setupSheet, liked: afterSetup.length });

  // 2. aimer par le cœur de la ligne, puis vérifier les vues.
  await p.click('.trow >> nth=0 >> .heart');
  await waitHeart('true');
  const likedAfter = await likedApi();
  assert(likedAfter.some((t) => t.id === track.id), 'le titre n’est pas revenu dans « Titres likés »');
  assert(likedAfter.length === likedBefore, `« Titres likés » devrait revenir à ${likedBefore}, vu ${likedAfter.length}`);
  assert(await tracksTotal() === totalBefore, 'la bibliothèque n’a pas retrouvé le titre');
  const toast = await toastText();

  await p.goto(`${BASE}/?dev#/likes`);
  await p.waitForFunction(() => document.querySelector('.hero h1, .page-title'), null, { timeout: 8000 });
  await p.waitForTimeout(600);
  const likesView = await p.evaluate(() => ({
    title: (document.querySelector('.hero h1') || document.querySelector('.page-title')).textContent,
    rows: document.querySelectorAll('.trow').length,
    titles: [...document.querySelectorAll('.trow .t')].map((e) => e.textContent),
  }));
  if (likesView.title !== 'Titres likés') {
    findings.push(`La vue « Titres likés » ne s’ouvre pas : #/likes affiche « ${likesView.title} » (route déclarée vers library dans router.js, LikedView monté sous « liked » dans app.js).`);
  } else {
    assert(likesView.titles.includes(track.title), `« ${track.title} » absent de la vue « Titres likés »`);
  }
  await p.goto(`${BASE}/?dev#/bibliotheque`);
  await p.waitForFunction((n) => document.querySelectorAll('.trow').length === n, likedAfter.length, { timeout: 10000 });
  const libTitles = await p.evaluate(() => [...document.querySelectorAll('.trow .t')].map((e) => e.textContent));
  assert(libTitles.includes(track.title), `« ${track.title} » absent de la bibliothèque`);
  await p.screenshot({ path: `${OUT}/flow-like.png` });
  log.push({ step: 'like', toast, liked: likedAfter.length, aimes: { title: likesView.title, rows: likesView.rows }, libraryRows: libTitles.length });

  // 3. retirer le like et revérifier les deux vues.
  await p.goto(`${BASE}/?dev#/album/${album.id}`);
  await p.waitForFunction(() => document.querySelectorAll('.trow').length === 4, null, { timeout: 8000 });
  await p.click('.trow >> nth=0 >> .heart');
  const unlikeSheet = await dismissSheet();
  await waitHeart('false');
  const afterUnlike = await likedApi();
  assert(!afterUnlike.some((t) => t.id === track.id), 'le titre est encore aimé après le retrait');
  await p.goto(`${BASE}/?dev#/bibliotheque`);
  await p.waitForFunction((n) => document.querySelectorAll('.trow').length === n, afterUnlike.length, { timeout: 10000 });
  const gone = await p.evaluate((title) => [...document.querySelectorAll('.trow .t')].some((e) => e.textContent === title), track.title);
  assert(!gone, `« ${track.title} » est encore visible dans la bibliothèque`);
  log.push({ step: 'retrait', sheet: unlikeSheet, liked: afterUnlike.length, absentDeLaBibliotheque: !gone });

  // 4. remettre le like : le parcours laisse la bibliothèque comme il l’a trouvée.
  await p.goto(`${BASE}/?dev#/album/${album.id}`);
  await p.waitForFunction(() => document.querySelectorAll('.trow').length === 4, null, { timeout: 8000 });
  await p.click('.trow >> nth=0 >> .heart');
  await waitHeart('true');
  assert((await likedApi()).some((t) => t.id === track.id), 'le titre n’a pas été remis dans les aimés');
  log.push({ step: 'remise', liked: (await likedApi()).length, total: await tracksTotal() });
  assert(errors.length === 0, `erreurs JavaScript : ${errors.join(' | ')}`);

  await ctx.close();
  return JSON.stringify({ ok: true, track: { id: track.id, title: track.title, album: album.title }, log, findings, errors });
}