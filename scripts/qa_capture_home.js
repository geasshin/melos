// Captures de l’accueil réorganisé (structure arrêtée le 10 décembre 2026), pour docs/captures/accueil/.
// Deux tailles : le Mac à 1 280 × 800 et l’iPhone 402 × 718, en deviceScaleFactor 2. Chaque nom dit son
// cas : la tête de l’accueil, le bas (Écoutés récemment et Mes mix et mes playlists), et le Radar vide.
//
//   .venv/bin/python scripts/qa_library.py <scratch>/import
//   .venv/bin/python -m melos --port 8874 --data-dir <scratch>/data --music-dir <scratch>/music
//   POST /api/library/import {"path": "<scratch>/import"}
//   .venv/bin/python scripts/qa_seed_plays.py 8874 <scratch>/data
//   playwright-cli -s=<session> open "http://127.0.0.1:8874/?dev" --browser=webkit
//   playwright-cli -s=<session> run-code --filename=scripts/qa_capture_home.js
//
// Aucune capture ne montre d’adresse locale : la barre du navigateur n’est jamais dans l’image, et
// l’interface n’affiche ni chemin ni port. Le dépôt est public.
async (page) => {
  const BASE = 'http://127.0.0.1:8874';
  const OUT = '/Users/aurelientrouble/Documents/Hermes/melos/docs/captures/accueil';
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1';
  const browser = page.context().browser();
  const errors = [];
  const write = async (p, size, name, scroll = 0) => {
    if (scroll) { await p.evaluate((y) => window.scrollTo(0, y), scroll); await p.waitForTimeout(500); }
    await p.screenshot({ path: `${OUT}/${name}-${size}.png` });
  };
  const open = async (w, h) => {
    const mobile = w < 900;
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 2, hasTouch: mobile, isMobile: mobile,
      ...(mobile ? { userAgent: UA } : {}) });
    const p = await ctx.newPage();
    p.on('pageerror', (e) => errors.push(String(e)));
    p.on('console', (m) => { if (m.type() === 'error' && !/due to access control checks|Context is stopped/.test(m.text())) errors.push(m.text()); });
    return { ctx, p };
  };
  const home = async (p) => {
    await p.goto(`${BASE}/?dev#/`);
    await p.waitForSelector('#mix-du-jour .mixcard', { timeout: 8000 });
    await p.waitForTimeout(1200);
  };

  // 1. Le Mac : le haut (Mix du jour et Reprendre), puis le bas (Écoutés récemment, Mes mix et mes playlists)
  {
    const { ctx, p } = await open(1280, 800);
    await home(p);
    await write(p, 'mac', 'accueil-haut');
    await write(p, 'mac', 'accueil-bas', 700);
    await ctx.close();
  }
  // 2. L’iPhone : le haut, la rangée de Mix du jour poussée jusqu’au Radar, puis le bas
  {
    const { ctx, p } = await open(402, 718);
    await home(p);
    await write(p, 'iphone', 'accueil-haut');
    // La rangée défile : au bout, la cinquième tuile, « Radar de sorties ».
    await p.locator('#mix-du-jour .mixes').evaluate((el) => { el.scrollLeft = el.scrollWidth; });
    await p.waitForTimeout(500);
    await write(p, 'iphone', 'accueil-mix-radar');
    await write(p, 'iphone', 'accueil-bas', 640);
    await ctx.close();
  }
  // 3. Le Radar vide : /api/home et /api/radar ne portent aucune sortie, la tuile reste.
  {
    const { ctx, p } = await open(1280, 800);
    await p.route('**/api/radar', (route) => route.fulfill({ status: 200, contentType: 'application/json',
      body: JSON.stringify({ playlist_id: 1, retention_days: 30, last_check_at: null, job: null, tracks: [], releases: [], artists: [] }) }));
    await p.route('**/api/home', async (route) => {
      const body = await (await route.fetch()).json();
      body.radar = { playlist_id: body.radar.playlist_id, count: 0, tracks: [] };
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
    });
    await home(p);
    await write(p, 'mac', 'accueil-radar-vide');
    await ctx.close();
  }
  return JSON.stringify({ errors: errors.slice(0, 4) });
}
