// Parcours réel H5 : une ligne de titre se glisse vers le panneau, qui ouvre ses paroles, depuis
// n’importe quelle liste — et le même geste continue de se déposer dans une playlist.
//
// À la vraie souris de Playwright (mouse.move, down, déplacements, état lu avant de relâcher, up), en
// 1 440 × 900. Trois listes sont éprouvées : la Bibliothèque, une playlist, un mix du jour. Pour
// chacune : le `dragstart` de la ligne porte les deux types (application/x-melos-track et
// application/x-melos-page, relevés dans l’événement), puis le `drop` sur le panneau ouvre la feuille
// des paroles du bon titre (titre lu dans `.panel-sub`, comparé à celui de la ligne).
// Le dépôt dans une playlist est prouvé deux fois : sur une playlist de la barre latérale, et sur la
// playlist que le panneau tient (où le dépôt doit ajouter, pas ouvrir les paroles). Chaque ajout est
// vérifié côté serveur (GET /api/playlists/<id>). Enfin, la barre latérale vide de toute playlist, le
// panneau seul arme encore le geste ; à 860 px, aucune ligne ne s’arme.
//
// Crée sa playlist d’essai et la supprime à la fin. run-code n’a ni process ni require : BASE ici.
//   <python> -m melos --port 8871 --data-dir <scratch>/data --music-dir <scratch>/music
//   playwright-cli -s=glisser open "http://127.0.0.1:8871/?dev"
//   playwright-cli -s=glisser run-code --filename=scripts/qa_flow_drag_panel.js
async (page) => {
  const BASE = 'http://127.0.0.1:8871';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/wave2/glisser/shots';
  const TRACK_TYPE = 'application/x-melos-track';
  const PAGE_TYPE = 'application/x-melos-page';
  const checks = [];
  const check = (name, ok, detail = '') => { checks.push({ name, ok: !!ok, detail: ok ? '' : String(detail) }); return !!ok; };
  const browser = page.context().browser();
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 });
  const p = await ctx.newPage();
  const errors = [];
  // Une navigation coupe dans WebKit les requêtes encore en vol (le lecteur, une liste) : « Fetch API
  // cannot load … due to access control checks » est antérieur à ce parcours et sans effet.
  p.on('pageerror', (e) => { if (!/due to access control checks/.test(String(e))) errors.push(String(e)); });
  // Le relevé des types au `dragstart`, posé dans chaque page par le contexte. Le gestionnaire écoute
  // en bulle sur le document : il passe après celui de la ligne, qui a rempli le `DataTransfer`.
  await ctx.addInitScript(() => {
    window.__drag = null;
    document.addEventListener('dragstart', (e) => {
      const row = e.target instanceof Element ? e.target.closest('[data-track]') : null;
      window.__drag = {
        types: e.dataTransfer ? Array.from(e.dataTransfer.types) : [],
        track: row ? Number(row.dataset.track) : null,
        title: row ? (row.querySelector('.t') || {}).textContent || null : null,
      };
    });
  });
  const call = (method, path, body) => p.evaluate(async ([m, u, b]) => {
    const r = await fetch(u, { method: m, headers: { 'Content-Type': 'application/json' }, body: b ? JSON.stringify(b) : undefined });
    return r.json();
  }, [method, BASE + path, body || null]);
  const serverIds = async (pid) => (await call('GET', `/api/playlists/${pid}`)).tracks.map((t) => t.id);
  const state = () => p.evaluate(() => {
    const panel = document.querySelector('.panel');
    const sub = document.querySelector('.panel .panel-sub');
    const drop = document.querySelector('.pp-drop');
    return {
      route: location.hash,
      kind: panel ? panel.dataset.kind : null,
      sub: sub ? sub.textContent.trim() : null,
      name: (document.querySelector('.panel .pp-name') || {}).textContent || null,
      dropOn: !!(drop && drop.classList.contains('on')),
      dropOver: !!(panel && panel.classList.contains('drop-over')),
      pageReady: !!(panel && panel.classList.contains('page-drop-ready')),
      overItem: (() => { const it = document.querySelector('.sidebar .pl-item.drop-over'); return it ? it.textContent.trim() : null; })(),
      draggable: document.querySelectorAll('#main .trow[draggable="true"]').length,
      drag: window.__drag,
    };
  });
  // Un vrai glisser à la souris : bouton enfoncé, une quinzaine de déplacements, état lu avant de
  // relâcher, puis le lâcher sur la cible.
  const drag = async (sel, to, opts = {}) => {
    await p.evaluate(() => { window.__drag = null; });
    const box = await p.locator(sel).nth(opts.index || 0).boundingBox({ timeout: 5000 });
    const from = { x: box.x + box.width * 0.3, y: box.y + box.height / 2 };
    await p.mouse.move(from.x, from.y);
    await p.mouse.down();
    const steps = 16;
    for (let i = 1; i <= steps; i += 1) {
      await p.mouse.move(from.x + ((to.x - from.x) * i) / steps, from.y + ((to.y - from.y) * i) / steps);
      await p.waitForTimeout(20);
    }
    await p.waitForTimeout(180);
    const during = await state();
    if (opts.shot) await p.screenshot({ path: `${OUT}/${opts.shot}.png` });
    await p.mouse.up();
    await p.waitForTimeout(opts.wait || 900);
    return during;
  };
  const both = (t) => !!t && t.includes(TRACK_TYPE) && t.includes(PAGE_TYPE);
  const panelCentre = async () => {
    const b = await p.locator('.panel').boundingBox({ timeout: 5000 });
    return { x: b.x + b.width / 2, y: b.y + b.height / 2 };
  };
  let nav = 0;
  const openLyricsPanel = async (hash) => {
    await p.evaluate(() => { localStorage.setItem('melos-panel', 'lyrics'); localStorage.removeItem('melos-panel-id'); });
    // `?dev&r=<n>` force un vrai chargement : changer le seul fragment ne relit pas le module, donc
    // pas la mémoire du panneau.
    nav += 1;
    await p.goto(`${BASE}/?dev&r=${nav}${hash}`);
    await p.waitForSelector('#main .trow', { timeout: 8000 });
    await p.waitForSelector('.panel[data-kind="lyrics"]', { timeout: 5000 });
  };

  await p.goto(`${BASE}/?dev#/`);
  await p.evaluate(() => localStorage.clear());
  const NAME = `H5 glisser ${Date.now() % 100000}`;
  const albums = (await call('GET', '/api/albums')).items;
  check('la bibliothèque de QA a des albums', albums.length > 0, albums.length);
  const tracklist = await call('GET', `/api/albums/${albums[0].id}/tracklist`);
  const three = tracklist.rows.filter((r) => r.track).slice(0, 3).map((r) => r.track);
  check('trois titres disponibles pour le parcours', three.length === 3, three.length);
  const P = (await call('POST', '/api/playlists', { name: NAME, track_ids: three.map((t) => t.id) })).playlist;
  const mixes = (await call('GET', '/api/mixes')).items;
  check('un mix du jour est là', mixes.length > 0, JSON.stringify(mixes.map((m) => m.slot)));

  try {
    // ---------------------------------------------------------------- 1. une ligne de la Bibliothèque
    await openLyricsPanel('#/bibliotheque');
    let s = await state();
    check('Bibliothèque : les lignes portent le glisser', s.draggable > 0, JSON.stringify(s));
    const libSel = '#main .trow[data-track]';
    const libTitle = (await p.locator(`${libSel} .t`).first().textContent()).trim();
    const libId = Number(await p.locator(libSel).first().getAttribute('data-track'));
    let during = await drag(libSel, await panelCentre(), { shot: 'h5-1-biblio-pendant' });
    check('Bibliothèque : le dragstart porte les deux types',
      both(during.drag && during.drag.types), JSON.stringify(during.drag));
    check('Bibliothèque : la ligne glissée est la bonne', during.drag && during.drag.track === libId, JSON.stringify(during.drag));
    check('Bibliothèque : le panneau montre qu’il accepte', during.pageReady, JSON.stringify(during));
    s = await state();
    check('Bibliothèque : le dépôt ouvre les paroles du titre', s.kind === 'lyrics' && (s.sub || '').startsWith(libTitle), JSON.stringify({ kind: s.kind, sub: s.sub, attendu: libTitle }));
    check('Bibliothèque : la page centrale n’a pas bougé', s.route === '#/bibliotheque', s.route);
    check('Bibliothèque : le geste laisse le panneau prêt à recevoir de nouveau', !s.pageReady, JSON.stringify(s));
    await p.screenshot({ path: `${OUT}/h5-1-biblio-paroles.png` });

    // ---------------------------------------------------------------- 2. une ligne de playlist
    await openLyricsPanel(`#/playlist/${P.id}`);
    s = await state();
    check('Playlist : les lignes portent le glisser', s.draggable > 0, JSON.stringify(s));
    const plSel = '#main .trow[data-track]';
    const plTitle = (await p.locator(`${plSel} .t`).first().textContent()).trim();
    during = await drag(plSel, await panelCentre(), { shot: 'h5-2-playlist-pendant' });
    check('Playlist : le dragstart porte les deux types', both(during.drag && during.drag.types), JSON.stringify(during.drag));
    s = await state();
    check('Playlist : le dépôt ouvre les paroles du titre', s.kind === 'lyrics' && (s.sub || '').startsWith(plTitle), JSON.stringify({ kind: s.kind, sub: s.sub, attendu: plTitle }));
    check('Playlist : la page centrale reste la playlist', s.route === `#/playlist/${P.id}`, s.route);

    // ---------------------------------------------------------------- 3. une ligne de mix
    await openLyricsPanel(`#/mix/${mixes[0].id}`);
    s = await state();
    check('Mix : les lignes portent le glisser', s.draggable > 0, JSON.stringify(s));
    const mixSel = '#main .trow[data-track]';
    const mixTitle = (await p.locator(`${mixSel} .t`).first().textContent()).trim();
    during = await drag(mixSel, await panelCentre(), { shot: 'h5-3-mix-pendant' });
    check('Mix : le dragstart porte les deux types', both(during.drag && during.drag.types), JSON.stringify(during.drag));
    s = await state();
    check('Mix : le dépôt ouvre les paroles du titre', s.kind === 'lyrics' && (s.sub || '').startsWith(mixTitle), JSON.stringify({ kind: s.kind, sub: s.sub, attendu: mixTitle }));
    await p.screenshot({ path: `${OUT}/h5-3-mix-paroles.png` });

    // ------------------------------------------- 4. le dépôt dans une playlist n’est pas cassé (barre)
    await p.goto(`${BASE}/?dev#/bibliotheque`);
    await p.waitForSelector('#main .trow', { timeout: 8000 });
    await p.waitForTimeout(700);
    // Après le rechargement, le panneau est sur les paroles sans titre épinglé (rien ne joue) : si le
    // dépôt ouvrait les paroles du titre glissé, `.panel-sub` porterait son nom.
    const sideId = Number(await p.locator(libSel).first().getAttribute('data-track'));
    const itemBox = await p.locator('.sidebar .pl-item', { hasText: NAME }).first().boundingBox();
    during = await drag(libSel, { x: itemBox.x + itemBox.width / 2, y: itemBox.y + itemBox.height / 2 }, { shot: 'h5-4-barre-pendant' });
    check('Barre latérale : le dragstart porte les deux types', both(during.drag && during.drag.types), JSON.stringify(during.drag));
    check('Barre latérale : la playlist survolée s’allume', !!during.overItem && during.overItem.includes(NAME), JSON.stringify(during.overItem));
    let ids = await serverIds(P.id);
    check('Barre latérale : le lâcher ajoute le titre côté serveur', ids.includes(sideId), JSON.stringify({ ids, sideId }));
    s = await state();
    check('Barre latérale : aucune parole ne s’est ouverte dans le panneau', s.kind === 'lyrics' && s.sub === null, JSON.stringify({ kind: s.kind, sub: s.sub }));
    check('Barre latérale : plus aucune playlist allumée après le geste', !s.overItem, s.overItem);

    // --------------------------------- 5. la playlist du panneau reçoit encore, le panneau ne s’ouvre pas
    await p.locator('.sidebar .pl-item', { hasText: NAME }).first().click({ button: 'right' });
    await p.waitForTimeout(300);
    await p.locator(':is(.pop, .sheet) .menu button', { hasText: 'Ouvrir dans le panneau' }).click();
    await p.waitForTimeout(900);
    s = await state();
    check('Panneau : il tient la playlist d’essai', s.kind === 'playlist' && s.name === NAME, JSON.stringify(s));
    const before = await serverIds(P.id);
    const panelRowId = Number(await p.locator(libSel).nth(3).getAttribute('data-track'));
    during = await drag(libSel, await panelCentre(), { index: 3, shot: 'h5-5-panneau-playlist' });
    check('Panneau playlist : le dragstart porte les deux types', both(during.drag && during.drag.types), JSON.stringify(during.drag));
    check('Panneau playlist : le glissé est bien la quatrième ligne', during.drag && during.drag.track === panelRowId, JSON.stringify(during.drag));
    check('Panneau playlist : seule la zone de dépôt s’allume, pas la place de page', during.dropOn && during.dropOver && !during.pageReady, JSON.stringify(during));
    ids = await serverIds(P.id);
    s = await state();
    check('Panneau playlist : le lâcher ajoute côté serveur, sans ouvrir les paroles',
      ids.length === before.length + 1 && ids.includes(panelRowId) && s.kind === 'playlist' && !s.sub,
      JSON.stringify({ avant: before.length, apres: ids, panelRowId, kind: s.kind, sub: s.sub }));

    // -------------------------- 6. le panneau seul arme le geste : plus aucune playlist dans la barre
    await call('DELETE', `/api/playlists/${P.id}`);
    // La base d'essai peut en porter d'autres (qa_seed_plays.py en crée une) : le cas veut une barre
    // vide, donc on vide vraiment, sinon la garde mesure un décor au lieu de la règle.
    const restantes = (await call('GET', '/api/playlists')).items || [];
    for (const other of restantes.filter((x) => x.kind !== 'mix')) {
      await call('DELETE', `/api/playlists/${other.id}`);
    }
    await openLyricsPanel('#/bibliotheque');
    await p.waitForTimeout(700);
    const sideCount = await p.locator('.sidebar .pl-item').count();
    check('sans aucune playlist, les lignes s’arment quand même (le panneau suffit)',
      sideCount === 0 && (await p.locator('#main .trow[draggable="true"]').count()) > 0, `${sideCount} playlist(s) dans la barre`);
    const soloTitle = (await p.locator(`${libSel} .t`).first().textContent()).trim();
    during = await drag(libSel, await panelCentre(), { shot: 'h5-6-sans-playlist' });
    check('sans playlist : le dragstart porte les deux types', both(during.drag && during.drag.types), JSON.stringify(during.drag));
    s = await state();
    check('sans playlist : le dépôt ouvre les paroles', s.kind === 'lyrics' && (s.sub || '').startsWith(soloTitle), JSON.stringify({ kind: s.kind, sub: s.sub, soloTitle }));

    // ------------------------------------------------ 7. sous 900 px, le geste ne s’arme pas du tout
    await p.setViewportSize({ width: 860, height: 800 });
    await p.goto(`${BASE}/?dev#/bibliotheque`);
    await p.waitForTimeout(900);
    const armed = await p.locator('#main .trow[draggable="true"]').count();
    check('à 860 px, aucune ligne ne s’arme au glisser', armed === 0, `${armed} lignes armées`);
    await p.setViewportSize({ width: 1440, height: 900 });
    await p.waitForTimeout(400);
  } catch (err) {
    check('le parcours va au bout', false, String(err).split('\n')[0]);
  } finally {
    await call('DELETE', `/api/playlists/${P.id}`).catch(() => {});
    await p.evaluate(() => localStorage.clear()).catch(() => {});
    await ctx.close();
  }
  const failed = checks.filter((c) => !c.ok);
  return JSON.stringify({ ok: failed.length === 0 && errors.length === 0, passed: checks.length - failed.length, total: checks.length, failed, errors });
}
