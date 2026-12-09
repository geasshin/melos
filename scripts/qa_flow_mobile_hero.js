// Parcours réel des en-têtes de collection sur iPhone (402 × 874, lot mobile-album, M-05 à M-08,
// M-11 à M-15). Bibliothèque fictive (`scripts/qa_library.py`) : l’album 5 et l’artiste 5 sont
// « Après minuit » et « Lune Basse », comme dans docs/qa-reference.md. Le parcours crée ses deux
// playlists (une vide, une remplie) et les supprime à la fin, et remet le cœur d’album comme il l’a trouvé.
//
//   playwright-cli -s=<s> run-code --filename=scripts/qa_flow_mobile_hero.js
//
// Chaque règle est un `assert` : une règle cassée arrête le parcours sur une erreur qui la nomme.
async (page) => {
  const BASE = 'http://127.0.0.1:8807';
  const ALBUM = 5;
  const ARTIST = 5;
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1';
  const log = [];
  const assert = (ok, message) => { if (!ok) throw new Error(message); };
  const browser = page.context().browser();
  const ctx = await browser.newContext({ viewport: { width: 402, height: 874 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true, userAgent: UA });
  const p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', (e) => errors.push(String(e)));
  const call = (method, path, body) => p.evaluate(async ([m, u, b]) => {
    const r = await fetch(u, { method: m, headers: { 'Content-Type': 'application/json' }, body: b ? JSON.stringify(b) : undefined });
    return r.json();
  }, [method, BASE + path, body || null]);
  let n = 0;
  const open = async (route) => {
    n += 1;
    await p.goto(`${BASE}/?dev&f=${n}#${route}`, { waitUntil: 'load' });
    await p.waitForFunction(() => document.querySelector('.hero h1') && !document.querySelector('.loader'), null, { timeout: 15000 });
    await p.waitForTimeout(500);
  };
  // Rectangles et visibilité, lus dans la page.
  const geo = () => p.evaluate(() => {
    const vis = (el) => !!el && el.getBoundingClientRect().width > 0;
    const mid = (el) => { const b = el.getBoundingClientRect(); return Math.round((b.left + b.right) / 2); };
    const q = (s) => document.querySelector(s);
    return {
      cover: vis(q('.hero .cover')) ? mid(q('.hero .cover')) : null,
      h1: mid(q('.hero h1')),
      play: vis(q('.hero .play-btn')) ? mid(q('.hero .play-btn')) : null,
      heartOnCover: vis(q('.hero .hero-art .hero-heart')),
      heartInRow: [...document.querySelectorAll('.hero .actions .heart')].some(vis),
      meta: vis(q('.hero .meta')) ? q('.hero .meta').innerText.trim() : null,
      foot: vis(q('.tracks-foot')) ? q('.tracks-foot').innerText.trim() : null,
      kind: vis(q('.hero .kind')),
      bands: [...document.querySelectorAll('.band, .band-chip, .band-run')].filter(vis).length,
      emptyBtns: [...document.querySelectorAll('.empty .btn')].filter(vis).map((b) => b.innerText.trim()),
      emptyMore: vis(q('.empty .icon-btn[aria-label="Plus d’options"]')),
      heroButtons: [...document.querySelectorAll('.hero button, .hero a.icon-btn')].filter(vis).length,
      sw: document.documentElement.scrollWidth, iw: innerWidth,
    };
  });
  const axis = (g, what) => {
    assert(Math.abs(g.cover - g.h1) <= 1, `${what} : le titre n’est pas sur l’axe de la pochette (${g.h1} contre ${g.cover})`);
    if (g.play !== null) assert(Math.abs(g.cover - g.play) <= 1, `${what} : le play n’est pas sur l’axe (${g.play} contre ${g.cover})`);
    assert(g.sw <= g.iw, `${what} : débordement horizontal (${g.sw} > ${g.iw})`);
  };

  // ---------------------------------------------------------------- page d’album (M-05 à M-08)
  await p.goto(`${BASE}/?dev`, { waitUntil: 'load' });
  const before = await call('GET', `/api/albums/${ALBUM}/tracklist`);
  await open('/album/' + ALBUM);
  let g = await geo();
  axis(g, 'album');
  assert(g.heartOnCover && !g.heartInRow, 'album : le cœur doit être sur la pochette, et seulement là');
  assert(g.meta === before.album.artist, `album : l’en-tête doit ne porter que l’artiste, lu « ${g.meta} »`);
  assert(g.foot && g.foot.includes(String(before.album.year)) && /titres?/.test(g.foot) && /min|\ds$/.test(g.foot),
    `album : le pied de tracklist doit dire année, titres et durée, lu « ${g.foot} »`);
  assert(!(await p.evaluate(() => document.querySelector('.hero').innerText)).includes('téléchargement'), 'album : un compteur de téléchargement reste dans l’en-tête');
  const liked0 = !!before.album.liked;
  await p.locator('.hero .hero-heart').tap();
  await p.waitForFunction((v) => document.querySelector('.hero .hero-heart').getAttribute('aria-pressed') === v, String(!liked0), { timeout: 10000 });
  const mid = await call('GET', `/api/albums/${ALBUM}/tracklist`);
  assert(!!mid.album.liked === !liked0, 'album : l’appui sur le cœur de la pochette n’a pas changé le like de l’album');
  await p.locator('.hero .hero-heart').tap();
  await p.waitForFunction((v) => document.querySelector('.hero .hero-heart').getAttribute('aria-pressed') === v, String(liked0), { timeout: 10000 });
  log.push({ ecran: 'album', axe: g.cover, pied: g.foot, coeur: 'pochette, aller-retour vérifié' });

  // ---------------------------------------------------------------- fiche artiste (M-11, M-12)
  await open('/artiste/' + ARTIST);
  g = await geo();
  axis(g, 'artiste');
  const liked = await call('GET', `/api/tracks?artist=${ARTIST}&limit=1`);
  // G8 : les titres likés sont un bloc de l’en-tête (cœur, nombre, libellé), sans fond ni cadre.
  const line = await p.evaluate(() => {
    const a = document.querySelector('.hero a.artist-likes');
    if (!a) return null;
    const b = a.getBoundingClientRect();
    return { text: `${a.querySelector('.likes-num').textContent.trim()} ${a.querySelector('.likes-label').textContent.trim()}`, heart: !!a.querySelector('.likes-heart svg'), href: a.getAttribute('href'), bg: getComputedStyle(a).backgroundColor, left: Math.round(b.left), width: Math.round(b.width) };
  });
  assert(line, 'artiste : le bloc des titres likés manque dans l’en-tête');
  const want = `${liked.total} titre${liked.total > 1 ? 's' : ''} liké${liked.total > 1 ? 's' : ''}`;
  assert(line.text === want, `artiste : le bloc dit « ${line.text} », attendu « ${want} »`);
  assert(line.heart, 'artiste : le bloc des titres likés n’a pas son cœur');
  assert(line.bg === 'rgba(0, 0, 0, 0)', `artiste : le bloc des titres likés est dans un encadré (${line.bg})`);
  await p.locator('.hero a.artist-likes').tap();
  await p.waitForFunction((id) => location.hash.startsWith('#/bibliotheque') && location.hash.includes('artiste=' + id), ARTIST, { timeout: 10000 })
    .catch(() => { throw new Error(`artiste : la ligne des titres likés ne mène pas à leur liste (${line.href})`); });
  await p.waitForFunction(() => document.querySelectorAll('.trow').length > 0, null, { timeout: 10000 });
  const rows = await p.evaluate(() => document.querySelectorAll('.trow').length);
  assert(rows === liked.total, `artiste : la liste ouverte montre ${rows} titres, la ligne en annonçait ${liked.total}`);
  log.push({ ecran: 'artiste', axe: g.cover, ligne: line.text, ouvre: rows + ' titres' });

  // ---------------------------------------------------------------- playlists (M-13 à M-15)
  const empty = (await call('POST', '/api/playlists', { name: 'QA vide' })).playlist;
  const full = (await call('POST', '/api/playlists', { name: 'QA remplie', track_ids: [1, 5, 9, 13] })).playlist;
  try {
    await open('/playlist/' + empty.id);
    g = await geo();
    axis(g, 'playlist vide');
    assert(!g.kind, 'playlist vide : l’étiquette « Playlist » est encore affichée');
    assert(g.bands === 0, `playlist vide : ${g.bands} bande(s) à l’écran, le motif a quitté l’interface (G7)`);
    assert(g.heroButtons === 0, `playlist vide : ${g.heroButtons} boutons restent dans l’en-tête`);
    assert(g.emptyBtns.length === 1 && g.emptyBtns[0] === 'Ajouter des titres', `playlist vide : actions ${JSON.stringify(g.emptyBtns)}, attendu une seule, « Ajouter des titres »`);
    assert(g.emptyMore, 'playlist vide : le ⋯ manque à côté de l’action');
    await p.locator('.empty .icon-btn[aria-label="Plus d’options"]').tap();
    await p.waitForFunction(() => document.querySelector(':is(.pop, .sheet) .menu'), null, { timeout: 5000 });
    const items = await p.evaluate(() => [...document.querySelectorAll(':is(.pop, .sheet) .menu button, :is(.pop, .sheet) .menu a')].map((b) => b.innerText.trim()));
    assert(items.includes('Renommer…') && items.includes('Supprimer la playlist…') && !items.some((t) => t.startsWith('Exporter')),
      `playlist vide : menu inattendu ${JSON.stringify(items)}`);
    await p.touchscreen.tap(20, 20);
    await p.waitForFunction(() => !document.querySelector('.pop, .scrim'), null, { timeout: 5000 });
    await p.locator('.empty .btn-primary').tap();
    await p.waitForFunction((id) => location.hash.includes('ajouter=' + id), empty.id, { timeout: 5000 });
    log.push({ ecran: 'playlist vide', bandes: g.bands, actions: g.emptyBtns, menu: items });

    await open('/playlist/' + full.id);
    g = await geo();
    axis(g, 'playlist remplie');
    assert(!g.kind, 'playlist remplie : l’étiquette « Playlist » est encore affichée');
    assert(g.bands === 0, `playlist remplie : ${g.bands} bande(s) à l’écran, le motif a quitté l’interface (G7)`);
    assert(g.heroButtons === 3, `playlist remplie : ${g.heroButtons} boutons dans l’en-tête, attendu trois (ajouter, lire, ⋯)`);
    log.push({ ecran: 'playlist remplie', bandes: g.bands, boutons: g.heroButtons });
  } finally {
    await call('DELETE', `/api/playlists/${empty.id}`);
    await call('DELETE', `/api/playlists/${full.id}`);
  }
  assert(!errors.length, 'erreurs JavaScript : ' + errors.join(' | '));
  await ctx.close();
  return JSON.stringify({ ok: true, log });
}
