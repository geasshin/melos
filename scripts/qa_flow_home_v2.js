// Parcours de l’accueil réorganisé (structure arrêtée le 10 décembre 2026), à la vraie souris de Playwright.
//
// 1. 1 280 × 800 puis 402 × 718 : les quatre sections dans l’ordre (Mix du jour, Reprendre, Écoutés
//    récemment, Mes mix et mes playlists) ; « Tes playlists », « Albums écoutés récemment » et la rangée
//    « Radar » ont quitté le DOM ; Mix du jour porte cinq tuiles, la cinquième est « Radar de sorties »
//    et mène à #/radar.
// 2. Reprendre ne contient plus de titre (albums, playlists, mix personnels, dans l’ordre du serveur) et
//    Écoutés récemment ne contient qu’eux : un album de Reprendre et un titre d’Écoutés récemment n’ont
//    ni la même classe ni la même géométrie, et les valeurs lues sont rendues dans le rapport.
// 3. Chaque porte mène à sa page : tuile Radar, carte d’album, de playlist, de mix ; un titre lance la
//    file des réécoutés (contexte « recent »).
// 4. Radar vide : /api/radar et le bloc radar de /api/home sont vidés par interception, la tuile
//    « Radar de sorties » est toujours là, à la même place, sans compte.
// 5. À 402 px : mêmes sections, aucun débordement, aucun titre qui s’arme au glisser.
//
// Serveur de QA sur 8874, bibliothèque de scripts/qa_library.py importée, puis
// `.venv/bin/python scripts/qa_seed_plays.py 8874 <scratch>/data` (écoutes des quatre types, Radar).
// run-code n’a ni process ni require : BASE et OUT se règlent ici, OUT n’est pas écrit par ce parcours.
// playwright-cli -s=accueil open "http://127.0.0.1:8874/?dev" --browser=webkit,
// puis run-code --filename=scripts/qa_flow_home_v2.js
async (page) => {
  const BASE = 'http://127.0.0.1:8874';
  const SECTIONS = ['Mix du jour', 'Reprendre', 'Écoutés récemment', 'Mes mix et mes playlists'];
  // Les quatre mix du jour, dans l’ordre voulu. « Découverte » n’existe qu’avec une sélection de la
  // semaine : le parcours vérifie l’ordre relatif, pas la présence des quatre.
  const MIX_ORDER = ['Mix quotidien', 'Nouveautés', 'En boucle', 'Découverte'];
  const KINDS = { album: 'Album', playlist: 'Playlist', mix: 'Mix' };
  const checks = [];
  const check = (name, ok, detail = '') => { checks.push({ name, ok: !!ok, detail: ok ? '' : String(detail) }); return !!ok; };
  const browser = page.context().browser();
  const errors = [];
  // Le harnais de Playwright jette ses propres « access control checks » sur une requête dont la page
  // se ferme : ce n’est pas une erreur de la vue (l’ancien parcours de l’accueil filtre de même).
  const noise = (text) => /due to access control checks|Context is stopped/.test(text);
  const watch = (p) => {
    p.on('pageerror', (e) => { if (!noise(String(e))) errors.push(String(e)); });
    p.on('console', (m) => {
      if (m.type() !== 'error' || noise(m.text())) return;
      errors.push(`${m.text()} ${(m.location() || {}).url || ''}`);
    });
  };
  const home = async (p) => {
    await p.goto(`${BASE}/?dev#/`);
    await p.waitForSelector('#mix-du-jour .mixcard', { timeout: 8000 });
    await p.waitForTimeout(400);
  };
  // La forme d’un élément : sa balise, sa classe, sa boîte, et le visuel qu’il porte. Mesurée par un
  // localisateur Playwright (donc un rang possible), jamais par `querySelector`.
  const form = (p, sel, index = 0) => p.locator(sel).nth(index).evaluate((el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    const round = (v) => Math.round(v * 10) / 10;
    const cover = el.querySelector('.cover');
    const art = el.querySelector('.art');
    return {
      tag: el.tagName, cls: el.className.trim().replace(/\s+/g, ' '),
      box: { w: round(r.width), h: round(r.height) },
      image: cover ? { cls: cover.className.trim().replace(/\s+/g, ' '), w: round(cover.getBoundingClientRect().width), h: round(cover.getBoundingClientRect().height) } : null,
      rowArt: art ? { w: round(art.getBoundingClientRect().width), h: round(art.getBoundingClientRect().height) } : null,
    };
  });
  const layout = (p) => p.evaluate(() => ({
    titles: [...document.querySelectorAll('#main .sec-title')].map((e) => e.textContent.trim()),
    mixes: [...document.querySelectorAll('#mix-du-jour .mixes > *')].map((e) => ({
      tag: e.tagName, cls: e.className.trim(), name: (e.querySelector('.t') || {}).textContent,
      sub: (e.querySelector('.s') || {}).textContent || null, href: e.getAttribute('href'),
      art: (e.querySelector('.jcard, .cover') || {}).className || null,
      pictures: e.querySelectorAll('.cover.mosaic img, .cover > img').length,
    })),
    resume: [...document.querySelectorAll('#reprendre .tile')].map((e) => ({
      name: (e.querySelector('.t') || {}).textContent, kind: (e.querySelector('.tile-type') || {}).textContent,
      href: e.getAttribute('href'),
    })),
    rows: [...document.querySelectorAll('#ecoutes .trow')].map((e) => ({
      t: (e.querySelector('.t') || {}).textContent,
      s: (e.querySelector('.s') || {}).textContent || null,
      note: (e.querySelector('.note') || {}).textContent || null,
      tiles: e.querySelectorAll('.tile').length,
    })),
    ecoutesTiles: document.querySelectorAll('#ecoutes .tile').length,
    mine: [...document.querySelectorAll('#mes-mix .tile')].map((e) => ({
      name: (e.querySelector('.t') || {}).textContent, href: e.getAttribute('href'),
    })),
    plus: !!document.querySelector('#mes-mix .section-head .icon-btn[aria-label="Nouveau mix"]'),
    overflow: document.documentElement.scrollWidth - innerWidth,
    old: ['Tes playlists', 'Albums écoutés récemment', 'Radar'].filter((t) => [...document.querySelectorAll('#main .sec-title')].some((e) => e.textContent.trim() === t)),
    radarRow: document.querySelectorAll('#main .tile .new').length,
  }));
  await page.goto(`${BASE}/?dev#/`);
  // Le lecteur part vide : un état laissé par un autre parcours fausserait le toucher d’un titre.
  await page.evaluate(async (b) => fetch(`${b}/api/player`, { method: 'PUT', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ queue: [], index: 0, position: 0, playing: false }) }), BASE);
  const api = await page.evaluate(async (u) => (await fetch(u)).json(), `${BASE}/api/home`);
  const resumed = api.recent.filter((e) => e.kind !== 'track');
  const listened = api.recent.filter((e) => e.kind === 'track');
  const albumAt = resumed.findIndex((e) => e.kind === 'album');
  const plAt = resumed.findIndex((e) => e.kind === 'playlist');
  const mixAt = resumed.findIndex((e) => e.kind === 'mix');
  const mixes = await page.evaluate(async (u) => (await fetch(u)).json(), `${BASE}/api/custom-mixes`);
  const customMixCount = (mixes.items || []).length;

  const measured = {};
  for (const size of [{ w: 1280, h: 800 }, { w: 402, h: 718 }]) {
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

    // ------------------------------------------------------------ 1. l’ordre et les cinq tuiles
    const L = await layout(p);
    check(`${tag} : quatre sections dans l’ordre`, JSON.stringify(L.titles) === JSON.stringify(SECTIONS), JSON.stringify(L.titles));
    check(`${tag} : « Tes playlists », « Albums écoutés récemment » et la rangée « Radar » ont quitté le DOM`,
      L.old.length === 0 && L.radarRow === 0, JSON.stringify({ titles: L.old, new: L.radarRow }));
    check(`${tag} : Mix du jour porte cinq tuiles quand le radar a des sorties`,
      L.mixes.length === api.mixes.length + 1, JSON.stringify(L.mixes.map((m) => m.name)));
    const renderedMixes = L.mixes.slice(0, api.mixes.length);
    check(`${tag} : les mix du jour suivent l’ordre du serveur`,
      JSON.stringify(renderedMixes.map((m) => m.name)) === JSON.stringify(api.mixes.map((m) => m.name)),
      JSON.stringify(renderedMixes.map((m) => m.name)));
    check(`${tag} : … et l’ordre arrêté (Quotidien, Nouveautés, En boucle, Découverte)`,
      renderedMixes.every((m, i) => !i || MIX_ORDER.indexOf(renderedMixes[i - 1].name) < MIX_ORDER.indexOf(m.name)),
      JSON.stringify(renderedMixes.map((m) => m.name)));
    check(`${tag} : chacun des quatre est une jaquette de mix`,
      renderedMixes.every((m) => m.cls === 'mixcard' && /jcard/.test(m.art || '')), JSON.stringify(renderedMixes.map((m) => m.cls)));
    const radar = L.mixes[L.mixes.length - 1];
    check(`${tag} : la cinquième est « Radar de sorties », et son libellé est exactement celui-là`,
      radar && radar.name === 'Radar de sorties', radar && radar.name);
    check(`${tag} : la tuile Radar mène à /radar`, radar && radar.href === '#/radar', radar && radar.href);
    check(`${tag} : la tuile Radar compte les sorties du radar`,
      radar && radar.sub === `${api.radar.count} sortie${api.radar.count > 1 ? 's' : ''}`, radar && radar.sub);
    check(`${tag} : la tuile Radar montre la mosaïque de ses pochettes`,
      radar && radar.pictures === Math.min(4, api.radar.tracks.length), radar && radar.pictures);
    check(`${tag} : aucun débordement horizontal`, L.overflow <= 0, L.overflow);

    // ------------------------------------------------------------ 2. Reprendre et Écoutés récemment
    check(`${tag} : Reprendre suit le serveur, du plus récent au plus ancien, sans les titres`,
      JSON.stringify(L.resume.map((c) => c.name)) === JSON.stringify(resumed.map((e) => e.name)), JSON.stringify(L.resume));
    check(`${tag} : chaque carte de Reprendre dit son type (album, playlist ou mix)`,
      L.resume.every((c, i) => c.kind === KINDS[resumed[i].kind]), JSON.stringify(L.resume.map((c) => c.kind)));
    check(`${tag} : Reprendre ne porte aucun titre`, !L.resume.some((c) => c.kind === 'Titre'), JSON.stringify(L.resume.map((c) => c.kind)));
    check(`${tag} : les cartes de Reprendre mènent à leur page`,
      L.resume.every((c, i) => c.href === '#' + resumed[i].href), JSON.stringify(L.resume.map((c) => c.href)));
    check(`${tag} : Écoutés récemment ne porte que des titres, dans l’ordre du serveur`,
      JSON.stringify(L.rows.map((r) => r.t)) === JSON.stringify(listened.map((e) => e.name)), JSON.stringify(L.rows.map((r) => r.t)));
    check(`${tag} : chaque titre écrit son contexte dessous (l’album d’où il vient)`,
      L.rows.every((r, i) => r.note === (listened[i].track.album || null)), JSON.stringify(L.rows.map((r) => r.note)));
    check(`${tag} : aucun titre de cette section n’a la forme d’une carte`, L.ecoutesTiles === 0, L.ecoutesTiles);
    const albumForm = await form(p, '#reprendre .tile', albumAt);
    const rowForm = await form(p, '#ecoutes .trow');
    measured[tag] = { album: albumForm, titre: rowForm };
    check(`${tag} : un album de Reprendre et un titre d’Écoutés récemment n’ont pas la même forme`,
      albumAt >= 0 && rowForm !== null && albumForm.tag === 'A' && albumForm.cls === 'tile'
      && rowForm.tag === 'DIV' && /\btrow\b/.test(rowForm.cls || '')
      && rowForm.box.w > albumForm.box.w && rowForm.box.h < albumForm.box.h
      && rowForm.rowArt.w < albumForm.image.w,
      JSON.stringify({ album: albumForm, titre: rowForm }));

    // ------------------------------------------------------------ 3. Mes mix et mes playlists
    check(`${tag} : « Mes mix et mes playlists » réunit les mix personnels et les playlists`,
      L.mine.length === customMixCount + api.playlists.length, JSON.stringify({ rendu: L.mine.map((m) => m.href), mix: customMixCount, playlists: api.playlists.length }));
    check(`${tag} : les mix personnels d’abord, puis les playlists`,
      L.mine.every((m, i) => (i < customMixCount ? m.href.startsWith('#/mes-mix/') : m.href.startsWith('#/playlist/'))),
      JSON.stringify(L.mine.map((m) => m.href)));
    check(`${tag} : le « + » de la section crée un mix`, L.plus);

    // ------------------------------------------------------------ 4. chaque porte mène à sa page
    const goto = async (sel) => {
      await home(p);
      await p.locator(sel).first().click();
      await p.waitForTimeout(600);
      const route = await p.evaluate(() => location.hash);
      await p.goto(`${BASE}/?dev#/`);
      return route;
    };
    check(`${tag} : la tuile Radar ouvre #/radar`, (await goto('#mix-du-jour .mixes > *:last-child')) === '#/radar');
    check(`${tag} : une carte d’album de Reprendre ouvre son album`,
      (await goto(`#reprendre .tile >> nth=${albumAt}`)) === `#/album/${resumed[albumAt].id}`);
    check(`${tag} : une carte de playlist de Reprendre ouvre sa playlist`,
      (await goto(`#reprendre .tile >> nth=${plAt}`)) === `#/playlist/${resumed[plAt].id}`);
    check(`${tag} : une carte de mix personnel de Reprendre ouvre son mix`,
      (await goto(`#reprendre .tile >> nth=${mixAt}`)) === `#/mes-mix/${resumed[mixAt].id}`);
    check(`${tag} : une carte de « Mes mix et mes playlists » ouvre sa page`,
      (await goto('#mes-mix .tile >> nth=0')) === '#/mes-mix/' + (mixes.items[0] || {}).id);
    await home(p);
    await p.locator('#ecoutes .trow').first().click();
    await p.waitForTimeout(900);
    const playing = await p.evaluate(async () => (await import('/js/player.js')).playerStore.get());
    check(`${tag} : un titre d’Écoutés récemment lance la file des réécoutés`,
      playing.queue[playing.index] && playing.queue[playing.index].id === listened[0].id
      && playing.context && playing.context.type === 'recent'
      && JSON.stringify(playing.queue.map((t) => t.id).sort()) === JSON.stringify(listened.map((e) => e.id).sort()),
      JSON.stringify({ q: playing.queue.map((t) => t.id), i: playing.index, c: playing.context }));
    await p.evaluate(async () => (await import('/js/player.js')).pause());

    if (mobile) {
      // ------------------------------------------------------------ 5. iPhone : rien qui s’arme
      await home(p);
      const armed = await p.evaluate(() => document.querySelectorAll('#main [draggable="true"]').length);
      check(`${tag} : aucune ligne de titre ne s’arme au glisser`, armed === 0, armed);
      await ctx.close();
      continue;
    }
    await ctx.close();
  }

  // ------------------------------------------------------------ 6. Radar vide : la tuile reste
  {
    const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 });
    const p = await ctx.newPage();
    watch(p);
    let homeCalls = 0;
    let radarCalls = 0;
    // Le Radar n’a plus rien : la route le dit, et le bloc `radar` de /api/home aussi. La tuile est la
    // porte du Radar depuis que sa rangée et son entrée de barre latérale ont quitté l’accueil.
    await p.route('**/api/radar', async (route) => {
      radarCalls += 1;
      await route.fulfill({ status: 200, contentType: 'application/json',
        body: JSON.stringify({ playlist_id: api.radar.playlist_id, retention_days: 30, last_check_at: null, job: null, tracks: [], releases: [], artists: [] }) });
    });
    await p.route('**/api/home', async (route) => {
      homeCalls += 1;
      const res = await route.fetch();
      const body = await res.json();
      body.radar = { playlist_id: body.radar.playlist_id, count: 0, tracks: [] };
      await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(body) });
    });
    await home(p);
    const empty = await p.evaluate(() => {
      const mixes = [...document.querySelectorAll('#mix-du-jour .mixes > *')];
      const last = mixes[mixes.length - 1];
      return {
        count: mixes.length,
        name: (last.querySelector('.t') || {}).textContent,
        sub: (last.querySelector('.s') || {}).textContent || null,
        href: last.getAttribute('href'),
        art: (last.querySelector('.cover') || {}).className || null,
        titles: [...document.querySelectorAll('#main .sec-title')].map((e) => e.textContent.trim()),
        overflow: document.documentElement.scrollWidth - innerWidth,
        mixHs: [...document.querySelectorAll('#mix-du-jour .mixcard .jcard')].map((n) => Math.round(n.getBoundingClientRect().height)),
        radarH: Math.round((last.querySelector('.cover') || { getBoundingClientRect: () => ({ height: -2 }) }).getBoundingClientRect().height),
        mixTextYs: [...document.querySelectorAll('#mix-du-jour .mixcard .t')].map((n) => Math.round(n.getBoundingClientRect().y)),
        radarTextY: Math.round((last.querySelector('.t') || { getBoundingClientRect: () => ({ y: -2 }) }).getBoundingClientRect().y),
      };
    });
    check('radar vide : la tuile « Radar de sorties » est toujours là', empty.name === 'Radar de sorties', JSON.stringify(empty));
    check('radar vide : elle est toujours la cinquième tuile de Mix du jour', empty.count === api.mixes.length + 1, JSON.stringify(empty.count));
    check('radar vide : elle mène toujours à /radar', empty.href === '#/radar', empty.href);
    check('radar vide : elle n’annonce aucun compte', empty.sub === null, empty.sub);
    check('radar vide : les quatre sections ne bougent pas', JSON.stringify(empty.titles) === JSON.stringify(SECTIONS), JSON.stringify(empty.titles));
    check('radar vide : la pochette de remplacement prend la place de la mosaïque', /ph-box/.test(empty.art || ''), empty.art);
    check('radar vide : la page ne déborde pas', empty.overflow <= 0, empty.overflow);
    check('radar vide : l’accueil ne demande jamais /api/radar, c’est /api/home qui porte le compte', radarCalls === 0, radarCalls);
    // Les mix ne s'alignent pas tous entre eux (relevé : deux textes à 391, un à 383) : comparer le
    // Radar à « la première » mesurait un hasard. La promesse est qu'il a la hauteur d'une jaquette et
    // qu'il rejoint l'une des mises en page de la rangée, pas qu'il invente la sienne.
    check('radar vide : il a la hauteur de toutes les jaquettes de mix et rejoint leur texte',
      empty.mixHs.length > 0 && empty.mixHs.every((h) => h === empty.radarH)
      && empty.mixTextYs.some((y) => Math.abs(y - empty.radarTextY) <= 1),
      JSON.stringify({ mixHs: empty.mixHs, radarH: empty.radarH, mixTextYs: empty.mixTextYs, radarTextY: empty.radarTextY }));
    await p.screenshot({ path: '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/wave2/accueil/shots/radar-vide.png' });
    await ctx.close();
  }

  check('aucune erreur JavaScript', errors.length === 0, errors.slice(0, 5).join(' | '));
  const failed = checks.filter((c) => !c.ok);
  return JSON.stringify({
    total: checks.length, ok: checks.length - failed.length,
    failed: failed.map((c) => `${c.name} — ${c.detail}`),
    forms: measured,
    checks: checks.map((c) => (c.ok ? 'ok   ' : 'ÉCHEC ') + c.name),
  }, null, 1);
}
