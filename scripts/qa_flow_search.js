// Parcours réel : recherche dans la bibliothèque fictive. On écrit « néon bleu » en trois temps et la
// liste locale se réduit à chaque frappe ; puis « zone franche » ouvre la fiche de l’album depuis le
// résultat. Le catalogue distant n’est pas jugé ici : seules les réponses locales sont comptées.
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

  const local = () => p.evaluate(() => ({
    rows: document.querySelectorAll('.section .trow').length,
    tiles: document.querySelectorAll('.section .rail .tile').length,
    titles: [...document.querySelectorAll('.section .trow .t')].map((e) => e.textContent),
    albums: [...document.querySelectorAll('.section .rail .tile .t')].map((e) => e.textContent),
  }));

  await p.goto(`${BASE}/?dev#/recherche`);
  await p.waitForFunction(() => document.querySelector('input[type=search]'));

  const counts = {};
  for (const q of ['n', 'néon', 'néon bleu']) {
    await p.fill('input[type=search]', q);
    await p.waitForTimeout(900);
    counts[q] = await local();
  }
  await p.screenshot({ path: `${OUT}/flow-search.png` });
  assert(counts['n'].rows === 6, `« n » devrait montrer 6 lignes locales, vu ${counts['n'].rows}`);
  assert(counts['néon'].rows < counts['n'].rows, `« néon » ne réduit pas la liste (${counts['néon'].rows} lignes)`);
  assert(counts['néon bleu'].rows === 1 && counts['néon bleu'].titles[0] === 'Néon bleu',
    `« néon bleu » devrait laisser une seule ligne, vu ${counts['néon bleu'].rows} : ${counts['néon bleu'].titles.join(', ')}`);
  assert(counts['néon bleu'].tiles === 0, '« néon bleu » laisse des albums ou artistes locaux');
  log.push({ step: 'frappe', counts });

  await p.fill('input[type=search]', 'zone franche');
  await p.waitForFunction(() => [...document.querySelectorAll('.section .rail .tile')].some((e) => e.textContent.includes('Zone franche')), null, { timeout: 8000 });
  await p.click('.section .rail .tile:has-text("Zone franche")');
  await p.waitForFunction(() => location.hash.startsWith('#/album/'), null, { timeout: 8000 });
  await p.waitForFunction(() => document.querySelector('.hero h1'), null, { timeout: 8000 });
  const album = await p.evaluate(() => ({
    hash: location.hash,
    title: document.querySelector('.hero h1').textContent,
    artist: document.querySelector('.hero .meta').textContent,
    rows: document.querySelectorAll('.trow').length,
  }));
  await p.screenshot({ path: `${OUT}/flow-search-album.png` });
  assert(album.title === 'Zone franche', `l’album ouvert est « ${album.title} », pas « Zone franche »`);
  assert(album.rows === 4, `la fiche devrait montrer 4 titres, vu ${album.rows}`);
  log.push({ step: 'album', album });
  assert(errors.length === 0, `erreurs JavaScript : ${errors.join(' | ')}`);

  await ctx.close();
  return JSON.stringify({ ok: true, log, errors });
}