// Parcours réel : le panneau du Mac tient une page (H3) et reçoit les titres qu’on y glisse (H2).
// À la souris réelle de Playwright (mouse.move, down, plusieurs déplacements, up), en 1440 × 900, état
// lu pendant le geste avant de relâcher ; chaque ajout se vérifie côté serveur (GET /api/playlists/<id>).
// Crée sa playlist d’essai et la supprime à la fin. run-code n’a ni process ni require : BASE ici.
// playwright-cli -s=<session> open --browser=webkit, puis run-code --filename=scripts/qa_flow_panel.js
async (page) => {
  const BASE = 'http://127.0.0.1:8840';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/panneau/shots';
  const checks = [];
  const check = (name, ok, detail = '') => { checks.push({ name, ok: !!ok, detail: ok ? '' : String(detail) }); return !!ok; };
  const browser = page.context().browser();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const p = await ctx.newPage();
  const errors = [];
  // Une navigation (goto, rechargement) coupe dans WebKit les requêtes encore en vol : la sauvegarde de
  // la position sur `pagehide`, le contrôle de version, une liste qui chargeait. WebKit l’écrit « Fetch
  // API cannot load … due to access control checks ». Antérieur à ce parcours, sans effet, écarté ici.
  p.on('pageerror', (e) => { if (!/due to access control checks/.test(String(e))) errors.push(String(e)); });
  const call = (method, path, body) => p.evaluate(async ([m, u, b]) => {
    const r = await fetch(u, { method: m, headers: { 'Content-Type': 'application/json' }, body: b ? JSON.stringify(b) : undefined });
    return r.json();
  }, [method, BASE + path, body || null]);
  const serverIds = async (pid) => (await call('GET', `/api/playlists/${pid}`)).tracks.map((t) => t.id);
  const state = () => p.evaluate(() => {
    const panel = document.querySelector('.panel');
    return {
      kind: panel ? panel.dataset.kind : null,
      name: (document.querySelector('.panel .pp-name') || {}).textContent || null,
      rows: [...document.querySelectorAll('.panel .trow')].length,
      sub: (document.querySelector('.panel .panel-sub') || {}).textContent || null,
      route: location.hash,
      dropOn: !!document.querySelector('.pp-drop.on'),
      dropOver: !!document.querySelector('.panel.drop-over'),
      draggable: document.querySelectorAll('#main .trow[draggable="true"]').length,
      toasts: [...document.querySelectorAll('.toast')].map((t) => t.textContent.trim()),
    };
  });
  // Un glisser à la souris réelle : bouton enfoncé sur la ligne, plusieurs déplacements, état lu, lâcher.
  const drag = async (rowSel, to, shot = null) => {
    const row = p.locator(rowSel).first();
    const box = await row.boundingBox({ timeout: 5000 });
    const from = { x: box.x + box.width * 0.35, y: box.y + box.height / 2 };
    await p.mouse.move(from.x, from.y);
    await p.mouse.down();
    const steps = 10;
    for (let i = 1; i <= steps; i += 1) {
      await p.mouse.move(from.x + ((to.x - from.x) * i) / steps, from.y + ((to.y - from.y) * i) / steps);
      await p.waitForTimeout(25);
    }
    await p.waitForTimeout(120);
    const during = await state();
    if (shot) await p.screenshot({ path: `${OUT}/${shot}.png` });
    await p.mouse.up();
    await p.waitForTimeout(900);
    return during;
  };
  const idOf = (sel) => p.locator(sel).first().getAttribute('data-track').then(Number);

  await p.goto(`${BASE}/?dev#/`);
  await p.evaluate(() => localStorage.clear());
  const NAME = `Essai panneau ${Date.now() % 100000}`;
  const created = (await call('POST', '/api/playlists', { name: NAME, track_ids: [] })).playlist;
  const PID = created.id;
  const albums = (await call('GET', '/api/albums')).items;
  const album = albums[0];

  try {
    // ---- H3 : ouvrir une playlist dans le panneau depuis la barre latérale, la page centrale ne bouge pas.
    await p.goto(`${BASE}/?dev#/bibliotheque`);
    await p.reload();
    await p.waitForTimeout(1200);
    const routeBefore = (await state()).route;
    check('une ligne se glisse dès que la barre latérale a une playlist (H4)', (await state()).draggable > 0, (await state()).draggable);
    await p.locator('.sidebar .pl-item', { hasText: NAME }).click({ button: 'right' });
    await p.waitForTimeout(300);
    await p.locator(':is(.pop, .sheet) .menu button', { hasText: 'Ouvrir dans le panneau' }).click();
    await p.waitForTimeout(900);
    let s = await state();
    check('clic droit puis « Ouvrir dans le panneau » : la playlist est dans le panneau', s.kind === 'playlist' && s.name === NAME, JSON.stringify(s));
    check('la page centrale reste la Bibliothèque', s.route === routeBefore, s.route);
    check('playlist vide : les lignes de la page centrale se glissent', s.draggable > 0, s.draggable);
    await p.screenshot({ path: `${OUT}/flow-1-ouverte.png` });

    // ---- le panneau garde sa page quand la page centrale change (deux navigations, puis un rechargement).
    await p.locator('.sidebar a', { hasText: 'Accueil' }).click();
    await p.waitForTimeout(700);
    await p.locator('.sidebar a', { hasText: 'Radar' }).click();
    await p.waitForTimeout(700);
    s = await state();
    check('après deux navigations au centre, le panneau tient toujours la playlist', s.kind === 'playlist' && s.name === NAME && s.route === '#/radar', JSON.stringify(s));
    await p.reload();
    await p.waitForTimeout(1200);
    s = await state();
    check('après rechargement, le panneau la tient encore', s.kind === 'playlist' && s.name === NAME, JSON.stringify(s));

    // ---- au clavier : Échap ferme le panneau, ⌥-Entrée sur le lien de la barre latérale le rouvre.
    await p.locator('.panel').focus();
    await p.keyboard.press('Escape');
    await p.waitForTimeout(400);
    check('Échap ferme le panneau', !(await state()).kind);
    await p.locator('.sidebar .pl-item', { hasText: NAME }).focus();
    await p.keyboard.press('Alt+Enter');
    await p.waitForTimeout(900);
    s = await state();
    check('⌥-Entrée sur le lien : la playlist revient dans le panneau, la page centrale ne bouge pas', s.kind === 'playlist' && s.name === NAME && s.route === '#/radar', JSON.stringify(s));

    // ---- H2 : glisser deux titres de la Bibliothèque vers le panneau.
    await p.goto(`${BASE}/?dev#/bibliotheque`);
    await p.waitForTimeout(1200);
    const panelBox = await p.locator('.panel').boundingBox({ timeout: 5000 });
    const target = { x: panelBox.x + panelBox.width / 2, y: panelBox.y + panelBox.height / 2 };
    const firstId = await idOf('#main .trow[draggable="true"]');
    let during = await drag('#main .trow[draggable="true"]', target, 'flow-2a-pendant');
    check('pendant le glisser : la zone de dépôt s’affiche', during.dropOn, JSON.stringify(during));
    check('pendant le glisser au-dessus du panneau : le panneau s’allume', during.dropOver, JSON.stringify(during));
    await p.screenshot({ path: `${OUT}/flow-2-depose.png` });
    let ids = await serverIds(PID);
    s = await state();
    check('premier dépôt : le titre est dans la playlist côté serveur', ids.includes(firstId), JSON.stringify(ids));
    check('premier dépôt : la ligne apparaît dans le panneau', s.rows === 1, s.rows);
    check('premier dépôt : une confirmation courte', s.toasts.some((t) => t.includes(NAME)), JSON.stringify(s.toasts));
    check('après le geste : la zone de dépôt disparaît', !s.dropOn && !s.dropOver, JSON.stringify(s));

    const secondSel = '#main .trow[draggable="true"]:nth-child(3)';
    const secondId = await idOf(secondSel);
    during = await drag(secondSel, { x: target.x, y: panelBox.y + 120 });
    ids = await serverIds(PID);
    s = await state();
    check('second dépôt : les deux titres sont côté serveur, dans l’ordre', ids.length === 2 && ids[0] === firstId && ids[1] === secondId, JSON.stringify(ids));
    check('second dépôt : deux lignes dans le panneau', s.rows === 2, s.rows);

    // ---- un glisser lâché hors du panneau n’ajoute rien.
    const thirdSel = '#main .trow[draggable="true"]:nth-child(5)';
    const mainBox = await p.locator('#main').boundingBox({ timeout: 5000 });
    during = await drag(thirdSel, { x: mainBox.x + 200, y: mainBox.y + 300 }, 'flow-2b-hors-zone');
    check('hors du panneau : le panneau ne s’allume pas', during.dropOn && !during.dropOver, JSON.stringify(during));
    ids = await serverIds(PID);
    check('lâché hors du panneau : rien n’est ajouté côté serveur', ids.length === 2, JSON.stringify(ids));

    // ---- repli clavier : le menu ⋯ d’un titre propose la playlist du panneau.
    const fourthSel = '#main .trow[draggable="true"]:nth-child(7)';
    const fourthId = await idOf(fourthSel);
    await p.locator(fourthSel).locator('.icon-btn.more').click();
    await p.waitForTimeout(300);
    const entry = p.locator(':is(.pop, .sheet) .menu button', { hasText: `Ajouter à « ${NAME} »` });
    check('menu ⋯ : l’entrée « Ajouter à » la playlist du panneau existe', await entry.count() === 1);
    await entry.focus();
    await p.keyboard.press('Enter');
    await p.waitForTimeout(900);
    ids = await serverIds(PID);
    check('menu ⋯ au clavier : le titre est ajouté côté serveur', ids.includes(fourthId) && ids.length === 3, JSON.stringify(ids));

    // ---- clic droit sur le nom d’album d’une ligne : le menu du titre, pas celui de la page.
    const albumLink = p.locator('#main .trow .album a').first();
    await albumLink.click({ button: 'right' });
    await p.waitForTimeout(400);
    const sheetLabel = await p.locator(':is(.pop, .sheet)').getAttribute('aria-label').catch(() => null);
    check('clic droit sur le nom d’album d’une ligne : le menu du titre s’ouvre', /^Options pour /.test(sheetLabel || ''), sheetLabel);
    await p.keyboard.press('Escape');
    await p.waitForTimeout(300);
    const albumName = (await albumLink.textContent()).trim();
    await albumLink.click({ modifiers: ['Alt'] });
    await p.waitForTimeout(900);
    s = await state();
    check('⌥-clic sur le nom d’album d’une ligne : l’album passe dans le panneau, la page centrale ne bouge pas',
      s.kind === 'album' && s.name === albumName && s.route === '#/bibliotheque', JSON.stringify(s));

    // ---- un album dans le panneau (⌥-clic sur sa carte) : une ligne qu’on y dépose ouvre ses paroles
    // (H5), et n’ajoute à aucune playlist.
    await p.goto(`${BASE}/?dev#/bibliotheque/albums`);
    await p.waitForTimeout(1200);
    await p.locator(`#main a[href="#/album/${album.id}"]`).first().click({ modifiers: ['Alt'] });
    await p.waitForTimeout(900);
    s = await state();
    check('⌥-clic sur un album : l’album est dans le panneau, la page centrale ne bouge pas', s.kind === 'album' && s.route === '#/bibliotheque/albums', JSON.stringify(s));
    await p.screenshot({ path: `${OUT}/flow-3-album.png` });
    await p.goto(`${BASE}/?dev#/bibliotheque`);
    await p.waitForTimeout(1200);
    s = await state();
    check('album dans le panneau : les lignes se glissent toujours vers la barre latérale', s.draggable > 0, s.draggable);
    const before = (await call('GET', '/api/playlists')).items.map((x) => `${x.id}:${x.track_count}`).join(',');
    const droppedTitle = (await p.locator('#main .trow .t').first().textContent()).trim();
    const albumBox = await p.locator('.panel').boundingBox({ timeout: 5000 });
    during = await drag('#main .trow', { x: albumBox.x + albumBox.width / 2, y: albumBox.y + albumBox.height / 2 });
    check('album dans le panneau : ni zone de dépôt de playlist, mais le panneau s’allume pour la page', !during.dropOn && during.dropOver, JSON.stringify(during));
    const after = (await call('GET', '/api/playlists')).items.map((x) => `${x.id}:${x.track_count}`).join(',');
    check('album dans le panneau : aucune playlist n’a changé côté serveur', before === after, `${before} → ${after}`);
    s = await state();
    check('album dans le panneau : la ligne déposée ouvre ses paroles', s.kind === 'lyrics' && (s.sub || '').startsWith(droppedTitle), JSON.stringify({ kind: s.kind, sub: s.sub, droppedTitle }));
    // Le panneau revient sur l’album pour la suite (« Ouvrir la page »).
    await p.locator('#main .trow .album a').first().click({ modifiers: ['Alt'] });
    await p.waitForTimeout(900);
    s = await state();
    check('⌥-clic sur le nom d’album : l’album revient dans le panneau', s.kind === 'album', JSON.stringify(s));

    // ---- « Ouvrir la page » : la page passe au centre, le panneau se ferme.
    await p.locator('.panel .pp-actions button', { hasText: 'Ouvrir la page' }).click();
    await p.waitForTimeout(800);
    s = await state();
    check('« Ouvrir la page » : l’album s’ouvre au centre et le panneau se ferme', s.route === `#/album/${album.id}` && !s.kind, JSON.stringify(s));

    // ---- clic droit sur l’en-tête de la page centrale : la même page passe aussi dans le panneau.
    await p.goto(`${BASE}/?dev#/playlist/${PID}`);
    await p.waitForTimeout(1000);
    await p.locator('#main .hero h1').click({ button: 'right' });
    await p.waitForTimeout(300);
    await p.locator(':is(.pop, .sheet) .menu button', { hasText: 'Ouvrir dans le panneau' }).click();
    await p.waitForTimeout(900);
    s = await state();
    check('clic droit sur l’en-tête d’une playlist : elle s’ouvre dans le panneau', s.kind === 'playlist' && s.name === NAME && s.route === `#/playlist/${PID}`, JSON.stringify(s));
    check('même page au centre : « Ouvrir la page » ne s’affiche pas', await p.locator('.panel .pp-actions .btn').count() === 0);

    // ---- sous 1 100 px, pas de page dans le panneau : le clic droit garde son menu d’origine.
    await p.evaluate((pid) => { localStorage.setItem('melos-panel', 'playlist'); localStorage.setItem('melos-panel-id', String(pid)); }, PID);
    await p.setViewportSize({ width: 1000, height: 800 });
    await p.goto(`${BASE}/?dev#/bibliotheque`);
    await p.reload();
    await p.waitForTimeout(1000);
    s = await state();
    check('à 1 000 px, la playlist ne s’affiche pas dans le panneau', !s.kind, JSON.stringify(s));
    check('à 1 000 px, les lignes se glissent vers la barre latérale', s.draggable > 0, s.draggable);
    await p.locator('.sidebar .pl-item', { hasText: NAME }).click({ button: 'right' });
    await p.waitForTimeout(300);
    check('à 1 000 px, le clic droit n’ouvre pas le choix du panneau', await p.locator(':is(.pop, .sheet)').count() === 0);
    await p.setViewportSize({ width: 1440, height: 900 });
    await p.waitForTimeout(500);
    s = await state();
    check('revenu à 1 440 px, le panneau la montre de nouveau', s.kind === 'playlist' && s.name === NAME, JSON.stringify(s));
  } catch (err) {
    check('le parcours va au bout', false, String(err).split('\n')[0]);
  } finally {
    await call('DELETE', `/api/playlists/${PID}`);
    await p.evaluate(() => localStorage.clear());
    await ctx.close();
  }
  const failed = checks.filter((c) => !c.ok);
  return JSON.stringify({ ok: failed.length === 0 && errors.length === 0, passed: checks.length - failed.length, total: checks.length, failed, errors });
}
