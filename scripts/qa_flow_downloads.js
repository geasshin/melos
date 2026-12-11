// Parcours de la page Téléchargements et de la croix de l’historique de recherche.
// Écrit pour le lot « téléchargements et recherche » du 11 décembre 2026.
//
// 1. Téléchargements en 1440 × 900 : les trois sections dans l’ordre (À choisir, N’ont pas abouti,
//    Réussis), les trois échecs visibles avec leur message, le bloc de choix avec ses candidats,
//    aucun débordement horizontal.
// 2. « Effacer » les réussis : ils partent, les échecs restent (relu côté serveur).
// 3. Recherche : « Récents » et sa croix, le clic efface tout, les requêtes ne reviennent pas.
// 4. 402 × 874 : mêmes sections, aucun débordement.
//
// Serveur de QA sur 8766, bibliothèque de scripts/qa_library.py importée, puis
// `.venv/bin/python scripts/qa_seed_downloads.py <scratch>/data` avant chaque rejeu (le parcours
// efface les réussis, le semis les remet).
// run-code n’a ni process ni require : BASE et OUT se règlent ici.
// playwright-cli -s=dl open about:blank --browser=webkit, puis run-code --filename=scripts/qa_flow_downloads.js
async (page) => {
  const BASE = 'http://127.0.0.1:8766';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/melos-qa-dl/shots';
  const checks = [];
  const check = (name, ok, detail = '') => { checks.push({ name, ok: !!ok, detail: ok ? '' : String(detail) }); return !!ok; };
  const errors = [];
  // WebKit rejette le premier fetch de la page avant que son origine soit établie : le dépôt
  // l’écarte dans ses autres parcours, ce n’est pas une erreur de l’application.
  page.on('pageerror', (e) => { if (!/due to access control checks/.test(String(e))) errors.push(String(e)); });
  page.on('console', (m) => { if (m.type() === 'error' && !/due to access control checks/.test(m.text())) errors.push(m.text()); });

  const sections = () => page.evaluate(() => Array.from(document.querySelectorAll('.section')).map((s) => ({
    title: (s.querySelector('.sec-title') || {}).textContent || '',
    rows: s.querySelectorAll('.dl').length,
    more: Array.from(s.querySelectorAll('.more')).map((m) => m.textContent.trim()),
  })));
  const overflow = () => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);

  // Un premier chargement donne un contexte à la page : les fetch de semis partent d’une origine.
  await page.goto(`${BASE}/?dev#/`);
  await page.waitForTimeout(500);

  // Sème l’historique de recherche par l’API, puis ouvre la page.
  await page.evaluate(async (b) => fetch(`${b}/api/search/history`, { method: 'DELETE' }), BASE);
  const artists = await page.evaluate(async (b) => (await (await fetch(`${b}/api/search/local?q=Pierres`)).json()).artists || [], BASE);
  for (const q of ['pnl', 'medine', 'lino']) {
    await page.evaluate(async ([b, q]) => fetch(`${b}/api/search/history`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ q }) }), [BASE, q]);
  }
  if (artists[0]) {
    await page.evaluate(async ([b, id]) => fetch(`${b}/api/search/history`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ artist_id: id }) }), [BASE, artists[0].id]);
  }

  // ---- 1. Téléchargements, Mac
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`${BASE}/?dev#/telechargements`);
  await page.waitForSelector('.section .sec-title', { timeout: 8000 });
  await page.waitForTimeout(300);
  const mac = await sections();
  check('Mac : trois sections dans l’ordre', JSON.stringify(mac.map((s) => s.title)) === JSON.stringify(['À choisir', 'N’ont pas abouti', 'Réussis']), JSON.stringify(mac));
  check('Mac : trois échecs listés', mac[1] && mac[1].rows === 3, JSON.stringify(mac[1]));
  check('Mac : deux réussis listés', mac[2] && mac[2].rows === 2, JSON.stringify(mac[2]));
  check('Mac : le compte des échecs et « Tout effacer »', mac[1] && mac[1].more.join('|') === '3|Tout effacer', JSON.stringify(mac[1]));
  const choice = await page.evaluate(() => ({
    candidates: document.querySelectorAll('.choices .choice').length,
    hint: (document.querySelector('.choices .hint') || {}).textContent || '',
  }));
  check('Mac : le choix montre ses deux versions', choice.candidates === 2, JSON.stringify(choice));
  check('Mac : aucun débordement', (await overflow()) <= 0, await overflow());
  await page.screenshot({ path: `${OUT}/telechargements-1440.png`, fullPage: true });

  const failedText = await page.evaluate(() => Array.from(document.querySelectorAll('.dl .s.err')).map((e) => e.textContent));
  check('Mac : deux messages d’échec lisibles', failedText.length === 2, JSON.stringify(failedText));

  // ---- 2. Effacer les réussis ne touche pas aux échecs
  await page.evaluate(() => {
    const s = Array.from(document.querySelectorAll('.section'))
      .find((x) => ((x.querySelector('.sec-title') || {}).textContent || '').trim() === 'Réussis');
    s.querySelector('button.more').click();
  });
  await page.waitForTimeout(600);
  const after = await page.evaluate(async (b) => (await (await fetch(`${b}/api/downloads?scope=recent`)).json()), BASE);
  check('Après « Effacer » : plus aucun réussi', after.items.filter((d) => d.status === 'done').length === 0, JSON.stringify(after.items.map((d) => d.status)));
  check('Après « Effacer » : les trois échecs restent', after.failed.length === 3, String(after.failed.length));

  // ---- 3. Recherche : la croix efface tout
  await page.goto(`${BASE}/?dev#/recherche`);
  await page.waitForSelector('.recents', { timeout: 8000 });
  const before = await page.evaluate(() => ({
    queries: document.querySelectorAll('.recent-queries .rq').length,
    artists: document.querySelectorAll('.artist-rail .artist-pill').length,
    cross: !!document.querySelector('.section-head .icon-btn.end'),
  }));
  check('Recherche : requêtes et ronds présents', before.queries === 3 && before.artists >= 1, JSON.stringify(before));
  check('Recherche : la croix de l’en-tête est là', before.cross === true, JSON.stringify(before));
  await page.screenshot({ path: `${OUT}/recherche-1440.png`, fullPage: true });
  await page.click('.section-head .icon-btn.end');
  await page.waitForTimeout(700);
  const cleared = await page.evaluate(async (b) => ({
    dom: !!document.querySelector('.recents'),
    api: await (await fetch(`${b}/api/search/history`)).json(),
  }), BASE);
  check('Recherche : « Récents » disparaît', cleared.dom === false, JSON.stringify(cleared));
  check('Recherche : l’API rend l’historique vide', cleared.api.queries.length === 0 && cleared.api.artists.length === 0, JSON.stringify(cleared.api));
  await page.reload();
  await page.waitForTimeout(600);
  check('Recherche : rien ne revient après rechargement', !(await page.$('.recents')), 'bloc Récents revenu');

  // ---- 4. iPhone
  await page.setViewportSize({ width: 402, height: 874 });
  await page.goto(`${BASE}/?dev#/telechargements`);
  await page.waitForSelector('.section .sec-title', { timeout: 8000 });
  await page.waitForTimeout(300);
  const phone = await sections();
  check('iPhone : mêmes sections', JSON.stringify(phone.map((s) => s.title)) === JSON.stringify(['À choisir', 'N’ont pas abouti']), JSON.stringify(phone));
  check('iPhone : aucun débordement', (await overflow()) <= 0, await overflow());
  await page.screenshot({ path: `${OUT}/telechargements-402.png`, fullPage: true });

  check('Aucune erreur JavaScript', errors.length === 0, errors.join(' | '));
  return { checks, errors };
}
