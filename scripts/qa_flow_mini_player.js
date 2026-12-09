// Parcours réel C-46 / C-47 : géométrie du mini-lecteur de l’iPhone, puis liens du lecteur plein écran.
// playwright-cli -s=<session> open --browser webkit about:blank
// playwright-cli -s=<session> run-code --filename=scripts/qa_flow_mini_player.js
// run-code n’a ni process ni require : BASE, SHOT_DIR et SHOT_PREFIX se règlent ici.
async (page) => {
  const BASE = 'http://127.0.0.1:8840';
  const SHOT_DIR = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/melos-wt/lecteur/docs/captures/c46-c47';
  const SHOT_PREFIX = 'apres';
  // 402 × 718 et 402 × 754 : barre Safari déployée puis repliée ; 402 × 874 : l’iPhone 17 en PWA.
  const SIZES = [[402, 718], [402, 754], [402, 874]];
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1';
  const browser = page.context().browser();
  const sizes = [];
  const errors = [];

  const centerOf = (b) => (b.top + b.bottom) / 2;

  for (const [w, h] of SIZES) {
    const size = { size: `${w}x${h}` };
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 2, hasTouch: true, isMobile: true, userAgent: UA });
    const p = await ctx.newPage();
    p.on('pageerror', (e) => errors.push(`${size.size} ${String(e)}`));
    p.on('console', (m) => { if (m.type() === 'error') errors.push(`${size.size} ${m.text()}`); });

    // La file est enregistrée côté serveur : on repart d’un lecteur vide à chaque taille.
    await p.request.put(`${BASE}/api/player`, { data: { queue: [], index: 0, position: 0, playing: false } }).catch(() => {});

    // Lecture d’un album de la bibliothèque fictive, puis mesure du mini-lecteur.
    await p.goto(`${BASE}/?dev#/album/1`);
    await p.waitForSelector('.hero .play-btn');
    await p.click('.hero .play-btn');
    await p.waitForFunction(() => {
      const a = document.getElementById('audio');
      return a && a.currentSrc.includes('/api/stream/') && !a.paused && a.currentTime > 0.3;
    }, null, { timeout: 60000 });
    await p.waitForSelector('.mini .cover');
    await p.waitForTimeout(500);

    const mini = await p.evaluate(() => {
      const box = (e) => { const b = e.getBoundingClientRect(); return { top: +b.top.toFixed(2), bottom: +b.bottom.toFixed(2), left: +b.left.toFixed(2), right: +b.right.toFixed(2), height: +b.height.toFixed(2) }; };
      const el = document.querySelector('.mini');
      const info = { rect: box(el), columns: getComputedStyle(el).gridTemplateColumns, rows: getComputedStyle(el).gridTemplateRows };
      const one = (s) => { const e = el.querySelector(s); return e ? box(e) : null; };
      info.cover = one('.cover');
      info.txt = one('.txt');
      info.like = one('button[aria-pressed]');
      info.more = one('button[aria-label="Options du morceau"]');
      info.play = one('button[aria-label="Pause"], button[aria-label="Lecture"]');
      return info;
    });
    await p.screenshot({ path: `${SHOT_DIR}/${SHOT_PREFIX}-mini-754.png`, fullPage: false });

    const miniCenter = centerOf(mini.rect);
    const parts = [['cover', mini.cover], ['txt', mini.txt], ['like', mini.like], ['more', mini.more], ['play', mini.play]];
    const centres = Object.fromEntries(parts.map(([k, b]) => [k, b ? +(centerOf(b) - miniCenter).toFixed(2) : null]));
    const inside = mini.cover && mini.cover.top >= mini.rect.top - 0.5 && mini.cover.bottom <= mini.rect.bottom + 0.5;
    const aligned = parts.every(([, b]) => b && Math.abs(centerOf(b) - miniCenter) <= 1);
    const order = ['cover', 'txt', 'like', 'more', 'play'];
    const lefts = Object.fromEntries(parts.map(([k, b]) => [k, b ? b.left : null]));
    const oneLine = parts.every(([, b]) => b && Math.abs(centerOf(b) - centerOf(mini.cover)) <= 2);
    const ordered = order.every((k, i) => i === 0 || lefts[k] > lefts[order[i - 1]]);
    const noOverflow = parts.every(([, b]) => !b || b.right <= mini.rect.right + 0.5);

    // Le lecteur plein écran s’ouvre par la zone du morceau du mini-lecteur.
    await p.evaluate(() => { location.hash = '#/'; });
    await p.waitForTimeout(400);
    const openPlayer = async () => {
      const isOpen = await p.evaluate(() => document.querySelector('.sheet-player')?.classList.contains('open') || false);
      if (!isOpen) {
        await p.click('.mini .cover');
        await p.waitForSelector('.sheet-player.open', { state: 'attached' });
        await p.waitForTimeout(400);
      }
    };
    const closePlayer = async () => {
      const isOpen = await p.evaluate(() => document.querySelector('.sheet-player')?.classList.contains('open') || false);
      if (isOpen) await p.click('.np-top button[aria-label="Fermer la lecture en cours"]');
      await p.waitForTimeout(300);
    };
    const state = () => p.evaluate(() => ({
      hash: location.hash,
      open: document.querySelector('.sheet-player')?.classList.contains('open') || false,
    }));

    await openPlayer();
    const title = await p.evaluate(() => {
      const t = document.querySelector('.np-meta .t');
      const a = t ? t.querySelector('a') : null;
      const el = a || t;
      const b = el.getBoundingClientRect();
      const cs = getComputedStyle(el);
      const parentColor = getComputedStyle(t).color;
      // Zone réellement touchable : on balaie la colonne centrale de la boîte et on compte les
      // points qui retombent sur le titre, pas sur la ligne artiste qui le suit.
      const cx = b.left + b.width / 2;
      let hit = 0;
      for (let y = Math.ceil(b.top); y < Math.floor(b.bottom); y += 1) {
        const e = document.elementFromPoint(cx, y);
        if (e && (e === el || el.contains(e))) hit += 1;
      }
      return { isLink: !!a, height: +b.height.toFixed(2), top: +b.top.toFixed(2), bottom: +b.bottom.toFixed(2), hitSpan: hit,
        decoration: cs.textDecorationLine, color: cs.color, parentColor };
    });
    await p.screenshot({ path: `${SHOT_DIR}/${SHOT_PREFIX}-lecteur-754.png`, fullPage: false });

    // 1. Le titre ouvre l’album du morceau.
    await p.click('.np-meta .t');
    await p.waitForTimeout(500);
    const afterTitle = await state();

    // 2. L’album, depuis l’accueil, ouvre l’album et referme le lecteur.
    await p.evaluate(() => { location.hash = '#/'; });
    await p.waitForTimeout(400);
    await openPlayer();
    await p.click('.np-meta .s a[href="#/album/1"]');
    await p.waitForTimeout(500);
    const afterAlbum = await state();

    // 3. L’artiste, depuis l’accueil, ouvre sa fiche et referme le lecteur.
    await p.evaluate(() => { location.hash = '#/'; });
    await p.waitForTimeout(400);
    await openPlayer();
    await p.click('.np-meta .s a[href="#/artiste/1"]');
    await p.waitForTimeout(500);
    const afterArtist = await state();
    await closePlayer();

    size.mini = {
      columns: mini.columns, rows: mini.rows,
      rect: mini.rect, cover: mini.cover, txt: mini.txt, like: mini.like, more: mini.more, play: mini.play,
      centresVsMini: centres,
      coverInside: inside, centresAligned: aligned, oneLine, ordered, noRightOverflow: noOverflow,
    };
    size.player = {
      title,
      titleClick: afterTitle, albumClick: afterAlbum, artistClick: afterArtist,
    };
    size.checks = {
      coverInside: inside,
      centresAligned: aligned,
      oneLineAndOrder: oneLine && ordered,
      noRightOverflow: noOverflow,
      titleOpensAlbum: title.isLink && afterTitle.hash === '#/album/1' && afterTitle.open === false,
      albumOpensAlbum: afterAlbum.hash === '#/album/1' && afterAlbum.open === false,
      artistOpensArtist: afterArtist.hash === '#/artiste/1' && afterArtist.open === false,
      titleTarget44: title.height >= 44 && title.hitSpan >= 44,
      titleStyleKept: !title.isLink || (title.decoration === 'none' && title.color === title.parentColor),
    };
    size.ok = Object.values(size.checks).every(Boolean);
    sizes.push(size);
    await ctx.close();
  }

  return JSON.stringify({ base: BASE, sizes, errors, ok: sizes.every((s) => s.ok) });
}
