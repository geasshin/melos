// Parcours réel H4 : les trois gestes retenus, au vrai glisser de Playwright (mouse.move, down,
// plusieurs déplacements, état lu pendant le geste, up), en 1 440 × 900. Chaque résultat se vérifie
// côté serveur (GET /api/playlists/<id>) : un geste qui ne fait rien fait échouer le parcours.
//
// 1. Réordonner une playlist par la poignée, puis au clavier (flèches haut/bas, focus qui suit).
// 2. Déposer un titre sur une playlist de la barre latérale (elle s’allume, le serveur reçoit, le
//    panneau qui tient la playlist se met à jour) ; lâché ailleurs, rien ne change.
// 3. Glisser une carte d’album ou de playlist vers le panneau pour l’y ouvrir ; sous 1 100 px le geste
//    ne s’arme pas et la carte garde son clic.
//
// Crée ses playlists d’essai et les supprime à la fin. run-code n’a ni process ni require : BASE ici.
// Serveur de QA sur 8882 avec la bibliothèque de scripts/qa_library.py (voir docs/qa-reference.md).
// playwright-cli -s=h4 open about:blank --browser=webkit, puis run-code --filename=scripts/qa_flow_h4.js
// Chromium : --browser=chrome (le binaire chrome-for-testing épinglé par playwright-cli n’est pas
// installé sur cette machine) ; le moteur et le parcours sont les mêmes.
async (page) => {
  const BASE = 'http://127.0.0.1:8882';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/h4/shots';
  const checks = [];
  const check = (name, ok, detail = '') => { checks.push({ name, ok: !!ok, detail: ok ? '' : String(detail) }); return !!ok; };
  const browser = page.context().browser();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const p = await ctx.newPage();
  const errors = [];
  // Une navigation coupe dans WebKit les requêtes encore en vol (le lecteur, une liste) : « Fetch API
  // cannot load … due to access control checks » est antérieur à ce parcours et sans effet.
  p.on('pageerror', (e) => { if (!/due to access control checks/.test(String(e))) errors.push(String(e)); });
  const call = (method, path, body) => p.evaluate(async ([m, u, b]) => {
    const r = await fetch(u, { method: m, headers: { 'Content-Type': 'application/json' }, body: b ? JSON.stringify(b) : undefined });
    return r.json();
  }, [method, BASE + path, body || null]);
  const serverIds = async (pid) => (await call('GET', `/api/playlists/${pid}`)).tracks.map((t) => t.id);
  const state = () => p.evaluate(() => {
    const panel = document.querySelector('.panel');
    const item = document.querySelector('.sidebar .pl-item.drop-over');
    const grip = document.activeElement && document.activeElement.classList.contains('grip') ? document.activeElement : null;
    return {
      route: location.hash,
      panelKind: panel ? panel.dataset.kind : null,
      panelName: (document.querySelector('.panel .pp-name') || {}).textContent || null,
      panelRows: document.querySelectorAll('.panel .trow').length,
      pageReady: !!(panel && panel.classList.contains('page-drop-ready')),
      pageOver: !!(panel && panel.classList.contains('drop-over')),
      toast: [...document.querySelectorAll('.toast')].map((t) => t.textContent.trim()).join(' | '),
      sheet: !!document.querySelector('.sheet'),
      dragging: !!document.querySelector('.pl-tracks.dragging'),
      lifted: [...document.querySelectorAll('.pl-tracks .trow.lifted')].map((e) => Number(e.dataset.track)),
      shifted: [...document.querySelectorAll('.pl-tracks .trow')].filter((e) => e.style.transform).length,
      grips: document.querySelectorAll('.pl-tracks .grip').length,
      order: [...document.querySelectorAll('.pl-tracks .trow')].map((e) => Number(e.dataset.track)),
      overItem: item ? item.textContent.trim() : null,
      focusGrip: grip ? Number(grip.getAttribute('data-grip')) : null,
      draggableCards: document.querySelectorAll('#main a.tile[draggable="true"]').length,
    };
  });
  // Un vrai glisser à la souris : bouton enfoncé, une douzaine de déplacements, état lu avant de
  // relâcher, puis le lâcher. `hold` permet de lire le serveur pendant que le bouton est encore tenu.
  const drag = async (sel, to, opts = {}) => {
    const box = await p.locator(sel).first().boundingBox({ timeout: 5000 });
    const from = opts.from || { x: box.x + box.width * 0.35, y: box.y + box.height / 2 };
    await p.mouse.move(from.x, from.y);
    await p.mouse.down();
    const steps = 14;
    for (let i = 1; i <= steps; i += 1) {
      await p.mouse.move(from.x + ((to.x - from.x) * i) / steps, from.y + ((to.y - from.y) * i) / steps);
      await p.waitForTimeout(22);
    }
    await p.waitForTimeout(160);
    const during = await state();
    if (opts.hold) await opts.hold();
    if (opts.shot) await p.screenshot({ path: `${OUT}/${opts.shot}.png` });
    await p.mouse.up();
    await p.waitForTimeout(opts.wait || 800);
    return during;
  };
  await p.goto(`${BASE}/?dev#/`);
  await p.evaluate(() => localStorage.clear());
  const NAME1 = `H4 réordonner ${Date.now() % 100000}`;
  const NAME2 = `H4 dépôt ${Date.now() % 100000}`;
  const radar = ((await call('GET', '/api/playlists')).items || []).find((x) => x.kind === 'radar');
  const albums = (await call('GET', '/api/albums')).items;
  check('la bibliothèque de QA a des albums', albums.length > 0, albums.length);
  const album = albums[0];
  const tracklist = await call('GET', `/api/albums/${album.id}/tracklist`);
  const three = tracklist.rows.filter((r) => r.track).slice(0, 3).map((r) => r.track);
  check('trois titres disponibles pour le parcours', three.length === 3, three.length);
  const A = three[0].id; const B = three[1].id; const C = three[2].id;
  const P1 = (await call('POST', '/api/playlists', { name: NAME1, track_ids: [A, B, C] })).playlist;
  const P2 = (await call('POST', '/api/playlists', { name: NAME2, track_ids: [] })).playlist;

  try {
    // ---------------------------------------------------------------- 1. réordonner une playlist
    await p.goto(`${BASE}/?dev#/playlist/${P1.id}`);
    await p.waitForSelector('.pl-tracks .grip', { timeout: 8000 });
    let s = await state();
    check('la playlist modifiable porte une poignée par ligne', s.grips === 3, JSON.stringify(s));
    check('l’ordre de départ est celui du serveur', JSON.stringify(s.order) === JSON.stringify([A, B, C]), JSON.stringify(s.order));

    // La première ligne descend de deux crans : la ligne tenue suit, les autres s’écartent, et l’état
    // se lit avant le lâcher.
    const rowH = (await p.locator('.pl-tracks .trow').first().boundingBox()).height;
    const gripBox = await p.locator('.pl-tracks .grip').first().boundingBox();
    const target = { x: gripBox.x + gripBox.width / 2, y: gripBox.y + gripBox.height / 2 + rowH * 2 };
    const during = await drag('.pl-tracks .grip', target, { shot: 'h4-1-pendant' });
    check('pendant le geste, la liste se déclare en glisser', during.dragging, JSON.stringify(during));
    check('pendant le geste, la ligne tenue est levée', during.lifted.length === 1 && during.lifted[0] === A, JSON.stringify(during.lifted));
    check('pendant le geste, les lignes intermédiaires s’écartent', during.shifted >= 2, JSON.stringify(during));
    check('le lâcher sur la troisième place n’a encore rien écrit (l’état lu est celui du geste)', JSON.stringify(during.order) === JSON.stringify([A, B, C]), JSON.stringify(during.order));
    await p.waitForFunction(async ([base, pid, want]) => {
      const r = await fetch(`${base}/api/playlists/${pid}`); const d = await r.json();
      return d.tracks.map((t) => t.id).join(',') === want;
    }, [BASE, P1.id, [B, C, A].join(',')], { timeout: 8000 }).catch(() => {});
    let ids = await serverIds(P1.id);
    check('après le lâcher, le serveur porte l’ordre décidé', JSON.stringify(ids) === JSON.stringify([B, C, A]), JSON.stringify(ids));
    s = await state();
    check('après le lâcher, la page montre le nouvel ordre', JSON.stringify(s.order) === JSON.stringify([B, C, A]), JSON.stringify(s.order));
    check('après le lâcher, le focus suit la ligne déplacée', s.focusGrip === A, JSON.stringify(s.focusGrip));

    // Au clavier : la poignée de la ligne déplacée remonte d’un cran, le serveur suit, le focus reste.
    await p.locator(`.pl-tracks .grip[data-grip="${A}"]`).focus();
    await p.keyboard.press('ArrowUp');
    await p.waitForFunction(() => !document.querySelector('.pl-tracks.dragging'), null, { timeout: 5000 });
    await p.waitForTimeout(700);
    ids = await serverIds(P1.id);
    check('au clavier, flèche haut déplace la ligne d’un cran côté serveur', JSON.stringify(ids) === JSON.stringify([B, A, C]), JSON.stringify(ids));
    s = await state();
    check('au clavier, le focus reste sur la poignée de la ligne déplacée', s.focusGrip === A, JSON.stringify(s.focusGrip));
    await p.keyboard.press('ArrowDown');
    await p.waitForTimeout(800);
    ids = await serverIds(P1.id);
    check('au clavier, flèche bas la ramène', JSON.stringify(ids) === JSON.stringify([B, C, A]), JSON.stringify(ids));

    // Une playlist que Melos gère n’offre pas la poignée (Radar).
    await p.goto(`${BASE}/?dev#/playlist/${radar.id}`);
    await p.waitForTimeout(900);
    s = await state();
    check('la playlist Radar n’offre ni liste réordonnable ni poignée', !(await p.locator('.pl-tracks').count()) && !(await p.locator('.trow .grip').count()), JSON.stringify(s));

    // ---------------------------------------------------------------- 2. déposer sur la barre latérale
    // Le panneau tient la playlist d’accueil : sa liste doit se mettre à jour sans qu’on l’ouvre.
    await p.goto(`${BASE}/?dev#/bibliotheque`);
    await p.waitForTimeout(1000);
    await p.locator('.sidebar .pl-item', { hasText: NAME2 }).first().click({ button: 'right' });
    await p.waitForTimeout(300);
    await p.locator(':is(.pop, .sheet) .menu button', { hasText: 'Ouvrir dans le panneau' }).click();
    await p.waitForTimeout(900);
    s = await state();
    check('le panneau tient la playlist d’accueil, vide', s.panelKind === 'playlist' && s.panelName === NAME2 && s.panelRows === 0, JSON.stringify(s));

    await p.goto(`${BASE}/?dev#/bibliotheque`);
    await p.waitForTimeout(1000);
    const firstRow = p.locator('#main .trow[draggable="true"]').first();
    const firstId = Number(await firstRow.getAttribute('data-track'));
    const itemBox = await p.locator('.sidebar .pl-item', { hasText: NAME2 }).first().boundingBox();
    const into = { x: itemBox.x + itemBox.width / 2, y: itemBox.y + itemBox.height / 2 };
    const during2 = await drag('#main .trow[draggable="true"]', into, { shot: 'h4-2-pendant' });
    check('pendant le geste, la playlist survolée s’allume', during2.overItem && during2.overItem.includes(NAME2), JSON.stringify(during2.overItem));
    check('pendant le geste, aucune feuille ne s’ouvre', !during2.sheet, JSON.stringify(during2));
    ids = await serverIds(P2.id);
    check('le lâcher ajoute le titre côté serveur', ids.length === 1 && ids[0] === firstId, JSON.stringify(ids));
    s = await state();
    check('le toast dit où le titre est allé', s.toast.includes(NAME2), s.toast);
    await p.waitForFunction(() => document.querySelectorAll('.panel .trow').length === 1, null, { timeout: 6000 }).catch(() => {});
    s = await state();
    check('la liste de la playlist ouverte dans le panneau se met à jour', s.panelRows === 1, JSON.stringify(s));
    check('plus aucune playlist ne reste allumée après le geste', !s.overItem, s.overItem);

    // Lâché ailleurs : rien ne se passe.
    const before = await serverIds(P2.id);
    const secondSel = '#main .trow[draggable="true"]:nth-child(3)';
    const mainBox = await p.locator('#main').boundingBox();
    await drag(secondSel, { x: mainBox.x + 220, y: mainBox.y + 320 }, { shot: 'h4-2b-hors' });
    const after = await serverIds(P2.id);
    check('lâché hors de la barre latérale : rien n’est ajouté', JSON.stringify(after) === JSON.stringify(before), `${before} → ${after}`);

    // ---------------------------------------------------------------- 3. carte vers le panneau
    await p.goto(`${BASE}/?dev#/bibliotheque/albums`);
    await p.waitForTimeout(1000);
    const albumSel = `#main a.tile[href="#/album/${album.id}"]`;
    s = await state();
    check('une carte d’album s’arme au glisser à 1 440 px', s.draggableCards > 0 && (await p.locator(albumSel).getAttribute('draggable')) === 'true', JSON.stringify(s));
    const panelBox = await p.locator('.panel').boundingBox();
    const panelCentre = { x: panelBox.x + panelBox.width / 2, y: panelBox.y + panelBox.height / 2 };
    const during3 = await drag(albumSel, panelCentre, { shot: 'h4-3-pendant' });
    check('pendant le geste, le panneau montre qu’il accepte', during3.pageReady, JSON.stringify(during3));
    check('au-dessus du panneau, il s’allume', during3.pageOver, JSON.stringify(during3));
    s = await state();
    check('au lâcher, le panneau s’ouvre sur l’album', s.panelKind === 'album' && s.panelName === album.title, JSON.stringify(s));
    check('la page centrale n’a pas bougé', s.route === '#/bibliotheque/albums', s.route);
    check('le geste laisse le panneau prêt à recevoir de nouveau', !s.pageReady && !s.pageOver, JSON.stringify(s));

    await p.goto(`${BASE}/?dev#/bibliotheque/playlists`);
    await p.waitForTimeout(1000);
    const plSel = `#main a.tile[href="#/playlist/${P1.id}"]`;
    const panelBox2 = await p.locator('.panel').boundingBox();
    const during4 = await drag(plSel, { x: panelBox2.x + panelBox2.width / 2, y: panelBox2.y + panelBox2.height / 2 }, { shot: 'h4-3b-playlist' });
    check('pendant le geste d’une carte de playlist, le panneau montre qu’il accepte', during4.pageReady && during4.pageOver, JSON.stringify(during4));
    s = await state();
    check('au lâcher, le panneau s’ouvre sur la playlist', s.panelKind === 'playlist' && s.panelName === NAME1, JSON.stringify(s));

    // Sous 1 100 px : pas de panneau, pas de geste armé, la carte garde son clic.
    await p.setViewportSize({ width: 1000, height: 800 });
    await p.goto(`${BASE}/?dev#/bibliotheque/albums`);
    await p.waitForTimeout(900);
    s = await state();
    const armed = await p.locator('#main a.tile[draggable="true"]').count();
    check('à 1 000 px, aucune carte ne s’arme au glisser', armed === 0, `${armed} cartes armées`);
    await p.locator(albumSel).click();
    await p.waitForTimeout(700);
    check('à 1 000 px, la carte garde son clic et ouvre la page', (await state()).route === `#/album/${album.id}`, (await state()).route);
    await p.setViewportSize({ width: 1440, height: 900 });
    await p.waitForTimeout(400);
  } catch (err) {
    check('le parcours va au bout', false, String(err).split('\n')[0]);
  } finally {
    await call('DELETE', `/api/playlists/${P1.id}`).catch(() => {});
    await call('DELETE', `/api/playlists/${P2.id}`).catch(() => {});
    await p.evaluate(() => localStorage.clear()).catch(() => {});
    await ctx.close();
  }
  const failed = checks.filter((c) => !c.ok);
  return JSON.stringify({ ok: failed.length === 0 && errors.length === 0, passed: checks.length - failed.length, total: checks.length, failed, errors });
}
