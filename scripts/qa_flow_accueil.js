// Parcours réel de l’accueil par type (décision du 10 décembre 2026), à la vraie souris de Playwright.
// Depuis la structure arrêtée le 10 décembre au soir, l’accueil a quatre sections : Mix du jour,
// Reprendre (albums, playlists, mix personnels), Écoutés récemment (les titres seuls) et
// « Mes mix et mes playlists ». Ce parcours garde les gestes qu’il prouvait ; le glisser d’une ligne de
// titre vers le panneau n’y est plus : la carte de titre de Reprendre a disparu, et c’est le lot du
// glisser (K3) qui étend ce geste aux lignes. Le clic droit d’une ligne ouvre toujours le panneau.
//
// 1. 1 280 × 800 puis 402 × 874 : les quatre sections dans l’ordre, chaque carte de Reprendre porte son
//    type et mène au bon endroit, les albums suivent l’ordre du serveur, les titres sont dans leur section.
// 2. Glisser réel, panneau fermé : une carte d’album prise, déplacée vers la droite et lâchée dans la
//    place du panneau ; le panneau s’ouvre sur cet album. Même geste pour une carte de mix et de mix du jour.
// 3. Clic droit réel sur une carte d’album, de playlist, de mix (du jour et personnel) et de titre : « Ouvrir
//    dans le panneau » est là, et le panneau s’ouvre sur le bon contenu (paroles pour un titre).
// 4. À 402 px : aucune carte ne s’arme au glisser, le menu d’une carte ne propose pas le panneau.
//
// Serveur de QA sur 8882, bibliothèque de scripts/qa_library.py importée, puis
// `.venv/bin/python scripts/qa_seed_plays.py 8882 <scratch>/data` (écoutes des quatre types, Radar).
// run-code n’a ni process ni require : BASE et OUT se règlent ici.
// playwright-cli -s=acc open about:blank --browser=webkit, puis run-code --filename=scripts/qa_flow_accueil.js
async (page) => {
  const BASE = 'http://127.0.0.1:8882';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/accueil/shots';
  const SECTIONS = ['Mix du jour', 'Reprendre', 'Écoutés récemment', 'Mes mix et mes playlists'];
  const KINDS = { album: 'Album', playlist: 'Playlist', mix: 'Mix' };
  const checks = [];
  const check = (name, ok, detail = '') => { checks.push({ name, ok: !!ok, detail: ok ? '' : String(detail) }); return !!ok; };
  const browser = page.context().browser();
  const errors = [];
  const watch = (p) => {
    p.on('pageerror', (e) => { if (!/due to access control checks/.test(String(e))) errors.push(String(e)); });
    // Un titre sans paroles répond 404 : c’est la réponse attendue (« Aucune parole pour ce morceau »).
    p.on('console', (m) => {
      if (m.type() !== 'error' || /due to access control checks/.test(m.text())) return;
      const url = (m.location() || {}).url || '';
      if (/\/api\/tracks\/\d+\/lyrics/.test(url)) return;
      errors.push(`${m.text()} ${url}`);
    });
  };
  const home = async (p) => {
    await p.goto(`${BASE}/?dev#/`);
    await p.waitForSelector('#reprendre .tile', { timeout: 8000 });
    await p.waitForTimeout(400);
  };
  const panel = (p) => p.evaluate(() => {
    const el = document.querySelector('.panel');
    return el ? {
      kind: el.dataset.kind || null, zone: el.classList.contains('panel-drop-zone'),
      over: el.classList.contains('drop-over'),
      name: (el.querySelector('.pp-name') || {}).textContent || null,
      sub: (el.querySelector('.panel-sub') || {}).textContent || null,
    } : null;
  });
  await page.goto(`${BASE}/?dev#/`);
  // Le lecteur part vide : un état laissé par un autre parcours fausserait le toucher d’une carte.
  await page.evaluate(async (b) => fetch(`${b}/api/player`, { method: 'PUT', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ queue: [], index: 0, position: 0, playing: false }) }), BASE);
  const api = await page.evaluate(async (u) => (await fetch(u)).json(), `${BASE}/api/home`);
  // Reprendre ne garde que les albums, les playlists et les mix personnels ; les titres ont leur section.
  const resumed = api.recent.filter((e) => e.kind !== 'track');
  const listened = api.recent.filter((e) => e.kind === 'track');
  const albumIndex = resumed.findIndex((e) => e.kind === 'album');
  const plIndex = resumed.findIndex((e) => e.kind === 'playlist');
  const mixIndex = resumed.findIndex((e) => e.kind === 'mix');

  for (const size of [{ w: 1280, h: 800 }, { w: 402, h: 874 }]) {
    const mobile = size.w < 900;
    const ctx = await browser.newContext({ viewport: { width: size.w, height: size.h }, deviceScaleFactor: 2,
      hasTouch: mobile, isMobile: mobile,
      ...(mobile ? { userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1' } : {}) });
    const p = await ctx.newPage();
    watch(p);
    await p.goto(`${BASE}/?dev#/`);
    await p.evaluate(() => localStorage.clear());
    await home(p);
    const tag = `${size.w}px`;

    // ------------------------------------------------------------ 1. l’ordre et les cartes
    const layout = await p.evaluate(() => ({
      titles: [...document.querySelectorAll('#main .sec-title')].map((e) => e.textContent.trim()),
      added: document.body.innerText.includes('Ajouts récents'),
      cards: [...document.querySelectorAll('#reprendre .tile')].map((e) => ({
        name: (e.querySelector('.t') || {}).textContent, kind: (e.querySelector('.tile-type') || {}).textContent,
        href: e.getAttribute('href') })),
      rows: [...document.querySelectorAll('#ecoutes .trow')].map((e) => (e.querySelector('.t') || {}).textContent),
      overflow: document.documentElement.scrollWidth - innerWidth,
    }));
    check(`${tag} : quatre sections dans l’ordre`, JSON.stringify(layout.titles) === JSON.stringify(SECTIONS), JSON.stringify(layout.titles));
    check(`${tag} : « Ajouts récents » absente`, !layout.added && !(await p.locator('text=Ajouts récents').count()));
    check(`${tag} : Reprendre suit le serveur, du plus récent au plus ancien`,
      JSON.stringify(layout.cards.map((c) => c.name)) === JSON.stringify(resumed.map((e) => e.name)), JSON.stringify(layout.cards));
    check(`${tag} : chaque carte de Reprendre porte son type`,
      layout.cards.every((c, i) => c.kind === KINDS[resumed[i].kind]), JSON.stringify(layout.cards));
    check(`${tag} : les trois types de Reprendre sont là`, new Set(resumed.map((e) => e.kind)).size === 3, JSON.stringify(resumed.map((e) => e.kind)));
    check(`${tag} : Reprendre ne porte aucun titre`, !layout.cards.some((c) => c.kind === 'Titre'), JSON.stringify(layout.cards.map((c) => c.kind)));
    check(`${tag} : les cartes d’album, de playlist et de mix mènent à leur page`,
      layout.cards.every((c, i) => c.href === '#' + resumed[i].href), JSON.stringify(layout.cards));
    check(`${tag} : Écoutés récemment ne porte que les titres du serveur, dans l’ordre`,
      JSON.stringify(layout.rows) === JSON.stringify(listened.map((e) => e.name)), JSON.stringify(layout.rows));
    check(`${tag} : aucune carte de titre dans Écoutés récemment`, (await p.locator('#ecoutes .tile').count()) === 0);
    check(`${tag} : aucun débordement horizontal`, layout.overflow <= 0, layout.overflow);
    await p.screenshot({ path: `${OUT}/home-${size.w}.png` });

    // Un toucher sur chaque type de carte mène au bon endroit.
    for (const [kind, i] of [['album', albumIndex], ['playlist', plIndex], ['mix', mixIndex]]) {
      await home(p);
      await p.locator('#reprendre .tile').nth(i).click();
      await p.waitForTimeout(600);
      const route = await p.evaluate(() => location.hash);
      check(`${tag} : la carte « ${KINDS[kind]} » ouvre ${resumed[i].href}`, route === '#' + resumed[i].href, route);
    }
    await home(p);
    await p.locator('#ecoutes .trow').first().click();
    await p.waitForTimeout(900);
    const playing = await p.evaluate(async () => (await import('/js/player.js')).playerStore.get());
    const trackIds = listened.map((e) => e.id);
    check(`${tag} : un titre d’Écoutés récemment lance la file des réécoutés`,
      playing.queue[playing.index] && playing.queue[playing.index].id === listened[0].id
      && playing.context && playing.context.type === 'recent'
      && JSON.stringify(playing.queue.map((t) => t.id).sort()) === JSON.stringify(trackIds.slice().sort()),
      JSON.stringify({ q: playing.queue.map((t) => t.id), i: playing.index, c: playing.context }));
    await p.evaluate(async () => (await import('/js/player.js')).pause());
    await home(p);
    await p.locator('#reprendre .tile').nth(albumIndex).click();
    await p.waitForTimeout(600);
    check(`${tag} : une carte d’album de Reprendre ouvre l’album`, (await p.evaluate(() => location.hash)) === `#/album/${resumed[albumIndex].id}`);

    if (mobile) {
      // ------------------------------------------------------------ 4. iPhone : rien de nouveau
      await home(p);
      const armed = await p.evaluate(() => document.querySelectorAll('#main [draggable="true"]').length);
      check(`${tag} : aucune carte ne s’arme au glisser`, armed === 0, armed);
      check(`${tag} : aucun panneau`, (await panel(p)) === null, JSON.stringify(await panel(p)));
      await ctx.close();
      continue;
    }

    // ------------------------------------------------------------ 2. glisser réel, panneau fermé
    const realDrag = async (sel, shot) => {
      await home(p);
      await p.locator(sel).first().scrollIntoViewIfNeeded();
      const box = await p.locator(sel).first().boundingBox({ timeout: 5000 });
      const from = { x: box.x + box.width / 2, y: box.y + box.width / 2 };
      const to = { x: size.w - 170, y: size.h / 2 };
      await p.mouse.move(from.x, from.y);
      await p.mouse.down();
      const steps = 16;
      let early = 'pas mesuré';
      for (let i = 1; i <= steps; i += 1) {
        await p.mouse.move(from.x + ((to.x - from.x) * i) / steps, from.y + ((to.y - from.y) * i) / steps);
        await p.waitForTimeout(25);
        // Loin du bord droit, la place du panneau fermé ne s’allume pas encore.
        if (i === 2) { await p.waitForTimeout(150); early = await panel(p); }
      }
      await p.waitForTimeout(200);
      const during = await panel(p);
      if (during) during.early = early;
      if (shot) await p.screenshot({ path: `${OUT}/${shot}.png` });
      await p.mouse.up();
      await p.waitForTimeout(1200);
      return during;
    };
    const closePanel = async () => {
      await p.evaluate(async () => (await import('/js/panel.js')).closePanel());
      await p.waitForTimeout(200);
    };

    await home(p);
    check(`${tag} : panneau fermé au départ`, (await panel(p)) === null, JSON.stringify(await panel(p)));
    const albumCard = `#reprendre .tile >> nth=${albumIndex}`;
    const albumName = resumed[albumIndex].name;
    let during = await realDrag(albumCard, 'drag-album-during');
    check(`${tag} : loin du bord droit, la place du panneau reste éteinte`, during && during.early === null, JSON.stringify(during));
    check(`${tag} : près du bord droit, la place du panneau s’allume`, during && during.zone && during.over, JSON.stringify(during));
    let s = await panel(p);
    check(`${tag} : au lâcher, le panneau s’ouvre sur l’album glissé`, s && s.kind === 'album' && s.name === albumName, JSON.stringify(s));
    await p.screenshot({ path: `${OUT}/drag-album-after.png` });
    await closePanel();

    during = await realDrag(`#reprendre .tile >> nth=${mixIndex}`);
    s = await panel(p);
    check(`${tag} : une carte de mix personnel glissée ouvre le mix dans le panneau`,
      s && s.kind === 'custom-mix' && s.name === resumed[mixIndex].name, JSON.stringify(s));
    await closePanel();

    during = await realDrag('.mixes .mixcard >> nth=0');
    s = await panel(p);
    check(`${tag} : une carte de mix du jour glissée ouvre le mix dans le panneau`,
      s && s.kind === 'mix' && s.name === api.mixes[0].name, JSON.stringify(s));
    await closePanel();

    // Lâchée ailleurs que dans la place du panneau : rien ne s’ouvre, la place s’éteint.
    {
      await home(p);
      await p.locator(albumCard).scrollIntoViewIfNeeded();
      const box = await p.locator(albumCard).boundingBox();
      await p.mouse.move(box.x + 40, box.y + 40);
      await p.mouse.down();
      for (let i = 1; i <= 10; i += 1) { await p.mouse.move(box.x + 40 + i * 20, box.y + 40 + i * 8); await p.waitForTimeout(25); }
      await p.mouse.up();
      await p.waitForTimeout(800);
      s = await panel(p);
      check(`${tag} : lâchée hors de la place, la carte n’ouvre rien`, s === null, JSON.stringify(s));
    }

    // ------------------------------------------------------------ 3. clic droit réel
    const rightClick = async (sel) => {
      await home(p);
      // La ligne est amenée au milieu de la fenêtre : au bas de l’écran, elle passe sous la barre de
      // lecture, et le clic tomberait sur la barre. Le défilement est doux : sans cette pause, la
      // boîte est mesurée pendant qu’elle bouge et le clic tombe à côté.
      await p.locator(sel).first().evaluate((el) => el.scrollIntoView({ block: 'center' }));
      await p.waitForTimeout(450);
      const box = await p.locator(sel).first().boundingBox({ timeout: 5000 });
      await p.mouse.click(box.x + box.width / 2, box.y + box.height / 2, { button: 'right' });
      await p.waitForTimeout(450);
      const items = await p.evaluate(() => [...document.querySelectorAll(':is(.pop, .sheet) .menu :is(button, a)')].map((b) => b.textContent.trim()));
      return items;
    };
    const cases = [
      ['carte d’album', albumCard, (x) => x.kind === 'album' && x.name === albumName],
      ['carte de playlist (Mes mix et mes playlists)', '#mes-mix .tile[href^="#/playlist/"] >> nth=0',
        (x) => x.kind === 'playlist' && x.name === api.playlists[0].name],
      ['carte de playlist (Reprendre)', `#reprendre .tile >> nth=${plIndex}`,
        (x) => x.kind === 'playlist' && x.name === resumed[plIndex].name],
      ['carte de mix du jour', '.mixes .mixcard >> nth=0', (x) => x.kind === 'mix' && x.name === api.mixes[0].name],
      ['carte de mix personnel', `#reprendre .tile >> nth=${mixIndex}`, (x) => x.kind === 'custom-mix' && x.name === resumed[mixIndex].name],
      ['ligne de titre', '#ecoutes .trow >> nth=0', (x) => x.kind === 'lyrics' && (x.sub || '').startsWith(listened[0].name)],
    ];
    for (const [label, sel, good] of cases) {
      await closePanel();
      const items = await rightClick(sel);
      const has = items.includes('Ouvrir dans le panneau');
      check(`${tag} : clic droit sur une ${label} propose « Ouvrir dans le panneau »`, has, JSON.stringify(items));
      if (label === 'ligne de titre') await p.screenshot({ path: `${OUT}/menu-track.png` });
      if (!has) continue;
      await p.locator(':is(.pop, .sheet) .menu :is(button, a)', { hasText: 'Ouvrir dans le panneau' }).click();
      await p.waitForTimeout(1000);
      s = await panel(p);
      check(`${tag} : … et le panneau s’ouvre sur le bon contenu (${label})`, s && good(s), JSON.stringify(s));
      if (label === 'ligne de titre') await p.screenshot({ path: `${OUT}/panel-lyrics.png` });
    }
    // Une ligne de titre ailleurs (son menu ⋯ habituel) propose aussi le panneau, qui ouvre ses paroles.
    await closePanel();
    await p.goto(`${BASE}/?dev#/album/${api.albums[0].id}`);
    await p.waitForSelector('#main .trow', { timeout: 8000 });
    const row = await p.locator('#main .trow').first().boundingBox();
    await p.mouse.click(row.x + row.width / 3, row.y + row.height / 2, { button: 'right' });
    await p.waitForTimeout(400);
    const rowItems = await p.evaluate(() => [...document.querySelectorAll(':is(.pop, .sheet) .menu :is(button, a)')].map((b) => b.textContent.trim()));
    check(`${tag} : clic droit sur une ligne de titre : « Ouvrir dans le panneau », sans doublon « Paroles »`,
      rowItems.includes('Ouvrir dans le panneau') && !rowItems.includes('Paroles'), JSON.stringify(rowItems));
    await p.keyboard.press('Escape');
    await ctx.close();
  }
  check('aucune erreur JavaScript', errors.length === 0, errors.slice(0, 5).join(' | '));
  const failed = checks.filter((c) => !c.ok);
  return JSON.stringify({ total: checks.length, ok: checks.length - failed.length, failed, checks: checks.map((c) => (c.ok ? 'ok   ' : 'ÉCHEC ') + c.name) }, null, 1);
}
