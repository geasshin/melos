// Parcours H6 : aucune page de statistiques d’écoute (décision du 9 décembre 2026).
// Sur iPhone (402 × 874) et sur Mac (1440 × 900) : les anciennes adresses #/bilan, #/mois et
// #/mois/AAAA-MM retombent sur l’accueil, l’accueil, la Bibliothèque et les Réglages n’ont aucun lien
// vers elles, aucun appel à /api/stats ne part, et l’Historique d’écoute s’ouvre depuis Réglages ›
// Lecture. Sortie : une ligne JSON {ok, failures, steps}. ok vaut false au premier écart.
//
//   playwright-cli -s=h6 open about:blank
//   playwright-cli -s=h6 run-code --filename=scripts/qa_flow_no_stats.js
//
// run-code n’a ni process ni require : BASE se règle ici (un serveur de QA, jamais le port 8642).
async (page) => {
  const BASE = 'http://127.0.0.1:8826';
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1';
  const SIZES = [{ w: 402, h: 874, mobile: true }, { w: 1440, h: 900, mobile: false }];
  const OLD = ['/bilan', '/mois', '/mois/2026-11'];
  const WORDS = /ton mois|ton année|bilan/i;
  const failures = [];
  const steps = [];
  const fail = (size, what) => failures.push(`${size} · ${what}`);
  const browser = page.context().browser();

  for (const s of SIZES) {
    const size = `${s.w}x${s.h}`;
    const ctx = await browser.newContext({
      viewport: { width: s.w, height: s.h }, deviceScaleFactor: 2, hasTouch: s.mobile, isMobile: s.mobile,
      ...(s.mobile ? { userAgent: UA } : {}),
    });
    const p = await ctx.newPage();
    const errors = [];
    const statsCalls = [];
    p.on('pageerror', (e) => errors.push(String(e)));
    p.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
    p.on('request', (r) => { if (r.url().includes('/api/stats')) statsCalls.push(r.url()); });
    const settle = () => p.waitForFunction(() => !document.querySelector('.loader'), null, { timeout: 10000 }).catch(() => {});
    // Ce que la page affiche : la route que le routeur a reconnue, l’onglet courant, les liens morts.
    const look = () => p.evaluate(async () => {
      const router = await import('/js/router.js');
      const links = [...document.querySelectorAll('a[href]')].map((a) => a.getAttribute('href'))
        .filter((h) => /^#\/(bilan|mois)/.test(h));
      const current = [...document.querySelectorAll('[aria-current="page"]')].map((a) => a.getAttribute('href'));
      return { route: router.parse(location.hash).name, hash: location.hash, links, current,
        recap: !!document.querySelector('.recap, .rec-card'), text: document.body.innerText };
    });

    // 1. Les anciennes adresses ne mènent plus à une page de statistiques : elles ouvrent l’accueil.
    let n = 0;
    for (const old of OLD) {
      n += 1;
      await p.goto(`${BASE}/?dev&r=${n}#${old}`, { waitUntil: 'load' });
      await settle();
      const v = await look();
      steps.push({ size, step: old, route: v.route, current: v.current });
      if (v.route !== 'home') fail(size, `${old} reconnue comme « ${v.route} »`);
      if (!v.current.includes('#/')) fail(size, `${old} : l’onglet Accueil n’est pas l’onglet courant (${v.current.join(', ') || 'aucun'})`);
      if (v.recap) fail(size, `${old} affiche une carte de bilan`);
      if (WORDS.test(v.text)) fail(size, `${old} : « ${v.text.match(WORDS)[0]} » à l’écran`);
    }

    // 2. Accueil, Bibliothèque (playlists : l’ancien bouton de décembre) et Réglages : aucun lien.
    for (const route of ['/', '/bibliotheque/playlists', '/reglages', '/reglages?s=lecture']) {
      n += 1;
      await p.goto(`${BASE}/?dev&r=${n}#${route}`, { waitUntil: 'load' });
      await settle();
      const v = await look();
      steps.push({ size, step: route, route: v.route, links: v.links });
      if (v.links.length) fail(size, `${route} : liens ${v.links.join(', ')}`);
      if (WORDS.test(v.text)) fail(size, `${route} : « ${v.text.match(WORDS)[0]} » à l’écran`);
    }

    // 3. L’Historique d’écoute reste joignable au doigt depuis les Réglages : Réglages › Lecture › Historique.
    n += 1;
    await p.goto(`${BASE}/?dev&r=${n}#/reglages`, { waitUntil: 'load' });
    await settle();
    await p.click('a.li-link[href="#/reglages?s=lecture"]');
    await settle();
    const row = p.locator('a.li-link[href="#/historique"]');
    if (await row.count() !== 1) fail(size, 'Réglages › Lecture : pas de ligne « Historique d’écoute »');
    else {
      await row.click();
      await settle();
      const v = await look();
      steps.push({ size, step: 'reglages > lecture > historique', route: v.route, hash: v.hash });
      if (v.route !== 'history' || v.hash !== '#/historique') fail(size, `Historique : arrivé sur ${v.hash} (${v.route})`);
    }

    if (statsCalls.length) fail(size, `appels à /api/stats : ${statsCalls.join(', ')}`);
    if (errors.length) fail(size, `erreurs JavaScript : ${errors.join(' | ')}`);
    await ctx.close();
  }
  return JSON.stringify({ ok: failures.length === 0, failures, steps });
}
