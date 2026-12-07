// Parcours réel : suivre un artiste. La bibliothèque fictive n’a pas d’identité au catalogue, et le
// suivi passe par le catalogue (Deezer) : le parcours ouvre donc un artiste réel depuis l’étiquette
// d’artiste des résultats de recherche, le suit, vérifie le bouton après rechargement, puis le quitte.
// C’est le seul parcours du lot qui demande le réseau ; le reste de la bibliothèque reste fictif.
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
  const pressed = () => p.evaluate(() => document.querySelector('.follow-btn').getAttribute('aria-pressed'));
  const waitPressed = (v) => p.waitForFunction((x) => document.querySelector('.follow-btn').getAttribute('aria-pressed') === x, v, { timeout: 20000 });
  const toastText = () => p.evaluate(() => [...document.querySelectorAll('.toast')].map((t) => t.textContent).join(' | '));
  const follows = async () => (await api('/api/follows')).items;

  await p.goto(`${BASE}/?dev#/recherche`);
  await p.waitForFunction(() => document.querySelector('input[type=search]'));
  await p.fill('input[type=search]', 'Kevin MacLeod');
  await p.waitForFunction(() => [...document.querySelectorAll('.artist-pill')].some((e) => e.textContent.includes('Kevin MacLeod')), null, { timeout: 25000 });
  await p.click('.artist-pill:has-text("Kevin MacLeod")');
  await p.waitForFunction(() => location.hash.startsWith('#/artiste/'), null, { timeout: 15000 });
  await p.waitForFunction(() => document.querySelector('.follow-btn'), null, { timeout: 15000 });
  const artist = await p.evaluate(() => ({ id: Number(location.hash.split('/').pop()), name: document.querySelector('.hero h1').textContent, followed: document.querySelector('.follow-btn').getAttribute('aria-pressed') }));
  assert(artist.name === 'Kevin MacLeod', `la fiche ouverte est « ${artist.name} »`);
  if (artist.followed === 'true') {
    await p.click('.follow-btn');
    await waitPressed('false');
    log.push({ step: 'normalisation', suivis: (await follows()).length });
  }
  assert(await pressed() === 'false', 'l’artiste devrait être non suivi au départ');

  await p.click('.follow-btn');
  await waitPressed('true');
  const afterFollow = await follows();
  assert(afterFollow.some((f) => f.name === 'Kevin MacLeod'), '« Kevin MacLeod » n’est pas dans les suivis');
  const hint = await p.evaluate(() => (document.querySelector('.hero .hint') || {}).textContent || null);
  const toast = await toastText();
  await p.screenshot({ path: `${OUT}/flow-artist.png` });
  log.push({ step: 'suivre', artiste: artist.name, followed: afterFollow.length, hint, toast });

  await p.reload();
  await p.waitForFunction(() => document.querySelector('.follow-btn'), null, { timeout: 15000 });
  const afterReload = await p.evaluate(() => ({ pressed: document.querySelector('.follow-btn').getAttribute('aria-pressed'), label: document.querySelector('.follow-btn').textContent.trim() }));
  assert(afterReload.pressed === 'true' && afterReload.label === 'Suivi', `après rechargement le bouton dit « ${afterReload.label} » (${afterReload.pressed})`);
  log.push({ step: 'rechargement', bouton: afterReload });

  await p.click('.follow-btn');
  await waitPressed('false');
  const afterUnfollow = await follows();
  assert(!afterUnfollow.some((f) => f.name === 'Kevin MacLeod'), '« Kevin MacLeod » est encore suivi');
  await p.reload();
  await p.waitForFunction(() => document.querySelector('.follow-btn'), null, { timeout: 15000 });
  const finalState = await p.evaluate(() => ({ pressed: document.querySelector('.follow-btn').getAttribute('aria-pressed'), label: document.querySelector('.follow-btn').textContent.trim(), hint: !!document.querySelector('.hero .hint') }));
  assert(finalState.pressed === 'false' && finalState.label === 'Suivre', `après rechargement le bouton dit « ${finalState.label} » (${finalState.pressed})`);
  assert(!finalState.hint, 'l’encart du radar est encore affiché après le retrait du suivi');
  log.push({ step: 'ne-plus-suivre', suivis: afterUnfollow.length, bouton: finalState });
  assert(errors.length === 0, `erreurs JavaScript : ${errors.join(' | ')}`);

  await ctx.close();
  return JSON.stringify({ ok: true, artiste: artist.name, log, errors });
}