// Parcours H7 « les menus ⋯ s’ouvrent sur leur bouton » : chaque point d’ouverture, iPhone 17
// (402 × 874, au doigt) et Mac (1440 × 900, à la souris), mesuré à l’écran.
//
// Pour chaque menu ouvert : centré sur son bouton (écart ≤ 4 px, ou collé à la marge de 8 px quand le
// bouton est trop près du bord, le bouton restant sous le menu) ; au-dessus ou en dessous, jamais à
// cheval ; entier dans la fenêtre ; aucun voile semi-opaque plein écran, `overflow: hidden` absent du
// body ; Échap ferme et rend le focus au bouton ; un clic ailleurs ferme sans rien déclencher. Puis :
// le clic droit sur une ligne ouvre le même menu à partir du pointeur, et un balayage de clics droits
// sur toute l’app vérifie qu’aucun n’atteint le système (écouteur posé dans la page, en dernier).
// Le parcours échoue si la feuille modale revient à la place du menu ancré.
//
// Serveur d’essai : la bibliothèque fictive de scripts/qa_library.py, importée. run-code n’a ni
// process ni require : BASE et SHOTS (dossier des captures, vide pour n’en faire aucune) se règlent ici.
async (page) => {
  const BASE = 'http://127.0.0.1:8891';
  const SHOTS = '';
  // Les points capturés (docs/captures/menu-pop-<point>-<taille>.png) quand SHOTS est réglé.
  const SHOT_POINTS = ['barre', 'ligne', 'artiste', 'clic-droit', 'milieu'];
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1';
  const EDGE = 8;
  const H = { Origin: BASE };
  const api = page.request;
  const browser = page.context().browser();

  // Une file pleine (barre de lecture, file d’attente), un album à plusieurs titres, un artiste.
  const tracks = (await (await api.get(`${BASE}/api/tracks?limit=200`)).json()).items;
  const albums = (await (await api.get(`${BASE}/api/albums`)).json()).items;
  const album = albums.slice().sort((a, b) => (b.track_count || 0) - (a.track_count || 0))[0];
  const artist = (await (await api.get(`${BASE}/api/artists?limit=5`)).json()).items[0];
  await api.put(`${BASE}/api/player`, { data: { queue: tracks.map((t) => t.id), index: 0, position: 0, playing: false }, headers: H });

  const results = [];
  const errors = [];
  const fail = (size, what, detail) => results.push({ size, what, ok: false, detail });
  const pass = (size, what, detail) => results.push({ size, what, ok: true, detail });

  for (const size of [{ name: 'iphone', w: 402, h: 874, mobile: true }, { name: 'mac', w: 1440, h: 900, mobile: false }]) {
    const ctx = await browser.newContext({ viewport: { width: size.w, height: size.h }, deviceScaleFactor: 2,
      hasTouch: size.mobile, isMobile: size.mobile, ...(size.mobile ? { userAgent: UA } : {}) });
    // Le dernier écouteur de la page : il voit si quelqu’un a empêché le menu du système.
    await ctx.addInitScript(() => {
      window.__ctx = [];
      window.addEventListener('contextmenu', (e) => {
        const t = e.target;
        window.__ctx.push({ prevented: e.defaultPrevented, where: t && t.closest ? (t.closest('[class]') || t).className.toString().slice(0, 40) : '?', tag: t && t.tagName });
      });
    });
    const p = await ctx.newPage();
    p.on('pageerror', (e) => errors.push(`${size.name} : ${e}`));
    const goto = async (route) => { await p.goto(`${BASE}/?dev#${route}`); await p.waitForTimeout(1100); };
    const press = async (handle) => { if (size.mobile) await handle.tap(); else await handle.click(); };

    // La surface du menu ouverte, une fois son animation finie (une boîte qui grandit ment sur sa taille).
    const SURFACE = '.pop, .sheet';
    const settle = async () => {
      await p.waitForSelector(SURFACE, { timeout: 3000 });
      await p.waitForFunction((sel) => {
        const m = document.querySelector(sel);
        return m && m.getAnimations({ subtree: true }).every((a) => a.playState === 'finished');
      }, SURFACE, { timeout: 3000 }).catch(() => {});
      await p.waitForTimeout(60);
    };
    // Ce que l’écran montre : la boîte du menu, celle du bouton (ou du pointeur), les voiles éventuels.
    const measure = (btn, point) => p.evaluate(({ sel, btn, point }) => {
      const m = document.querySelector(sel);
      const box = (r) => ({ left: r.left, right: r.right, top: r.top, bottom: r.bottom });
      const vw = document.documentElement.clientWidth; const vh = innerHeight;
      const veil = [...document.querySelectorAll('body *')].filter((el) => {
        if (el.closest('.pop')) return false;
        const cs = getComputedStyle(el);
        if (!['fixed', 'absolute'].includes(cs.position) || cs.visibility === 'hidden' || cs.display === 'none' || Number(cs.opacity) === 0) return false;
        const r = el.getBoundingClientRect();
        const cover = Math.max(0, Math.min(r.right, vw) - Math.max(r.left, 0)) * Math.max(0, Math.min(r.bottom, vh) - Math.max(r.top, 0));
        if (cover < 0.9 * vw * vh) return false;
        const c = cs.backgroundColor.match(/rgba?\(([^)]+)\)/);
        const parts = c ? c[1].split(',').map(Number) : [0, 0, 0, 0];
        const a = parts.length > 3 ? parts[3] : 1;
        return a > 0.05 && a < 1;
      }).map((el) => String(el.className || el.tagName));
      return {
        kind: m ? (m.classList.contains('pop') ? 'pop' : 'sheet') : null,
        menu: m ? box(m.getBoundingClientRect()) : null,
        side: m ? m.dataset.side || null : null,
        scrolls: m ? m.scrollHeight > m.clientHeight + 1 : false,
        hidden: m ? Math.max(0, m.scrollHeight - m.clientHeight) : 0,
        full: m ? m.scrollHeight : 0,
        btn: btn ? box(btn.getBoundingClientRect()) : { left: point.x, right: point.x, top: point.y, bottom: point.y },
        vw, vh, veil,
        overflow: [getComputedStyle(document.body).overflow, getComputedStyle(document.documentElement).overflow],
        labels: m ? [...m.querySelectorAll('.menu button, .menu a')].map((b) => b.textContent.trim()) : [],
        hash: location.hash,
      };
    }, { sel: SURFACE, btn, point });

    const judge = (m, { centered = true } = {}) => {
      const errs = [];
      if (!m.menu) return ['aucun menu'];
      if (m.kind !== 'pop') errs.push(`le menu s’ouvre en ${m.kind}, pas ancré`);
      const mx = (m.menu.left + m.menu.right) / 2;
      const bx = (m.btn.left + m.btn.right) / 2;
      const atEdge = m.menu.left <= EDGE + 0.5 || m.menu.right >= m.vw - EDGE - 0.5;
      const covers = bx >= m.menu.left && bx <= m.menu.right;
      if (centered) {
        if (Math.abs(mx - bx) > 4 && !(atEdge && covers)) errs.push(`centre du menu à ${Math.round(mx)}, du bouton à ${Math.round(bx)}`);
      } else if (Math.abs(m.menu.left - bx) > 1 && !(atEdge && covers)) errs.push(`le menu part de ${Math.round(m.menu.left)}, le pointeur est à ${Math.round(bx)}`);
      const above = m.menu.bottom <= m.btn.top + 0.5;
      const below = m.menu.top >= m.btn.bottom - 0.5;
      if (!above && !below) errs.push('menu à cheval sur son bouton');
      if (m.menu.left < 0 || m.menu.right > m.vw || m.menu.top < 0 || m.menu.bottom > m.vh) errs.push(`hors de la fenêtre : ${JSON.stringify(m.menu)}`);
      if (m.veil.length) errs.push(`voile : ${m.veil.join(', ')}`);
      if (m.overflow.includes('hidden')) errs.push(`overflow hidden : ${m.overflow}`);
      return errs;
    };
    const summary = (m) => ({
      kind: m.kind, side: m.side || (m.menu && m.menu.bottom <= m.btn.top + 0.5 ? 'above' : 'below'), full: m.full, hidden: m.hidden,
      dx: m.menu ? Math.round(((m.menu.left + m.menu.right) / 2 - (m.btn.left + m.btn.right) / 2) * 10) / 10 : null,
      menu: m.menu && [m.menu.left, m.menu.top, m.menu.right, m.menu.bottom].map(Math.round),
      btn: [m.btn.left, m.btn.top, m.btn.right, m.btn.bottom].map(Math.round),
    });
    const isOpen = () => p.evaluate((sel) => !!document.querySelector(sel), SURFACE);
    // Pose une ligne au ras du lecteur (mini-lecteur et barre d’onglets sur iPhone, barre du bas sur Mac).
    const lift = (sel) => {
      const row = document.querySelector(sel);
      if (!row) return null;
      const chrome = [...document.querySelectorAll('.mini, .tabbar, .bar')].map((e) => e.getBoundingClientRect().top).filter((t) => t > 0);
      const floor = chrome.length ? Math.min(...chrome) : innerHeight;
      let sc = row.parentElement;
      while (sc && sc !== document.body && !(sc.scrollHeight > sc.clientHeight + 1 && /(auto|scroll)/.test(getComputedStyle(sc).overflowY))) sc = sc.parentElement;
      if (!sc || sc === document.body) sc = document.scrollingElement;
      sc.scrollTop += row.getBoundingClientRect().bottom - (floor - 2);
      return { floor, bottom: Math.round(row.getBoundingClientRect().bottom) };
    };

    // Un point d’ouverture : ouvrir, mesurer, capturer ; Échap ferme et rend le focus ; rouvrir, clic
    // ailleurs ferme sans rien déclencher.
    const openPoint = (slug, what, getBtn, expect = {}) => openPointRaw(slug, what, getBtn, expect)
      .catch(async (e) => { fail(size.name, what, `parcours interrompu : ${String(e).split('\n')[0]}`); await p.keyboard.press('Escape').catch(() => {}); });
    const openPointRaw = async (slug, what, getBtn, expect = {}) => {
      const btn = await getBtn();
      if (!btn) { fail(size.name, what, 'bouton introuvable'); return null; }
      await press(btn);
      await settle().catch(() => {});
      const m = await measure(btn);
      const errs = judge(m);
      if (expect.side && m.side !== expect.side) errs.push(`attendu ${expect.side}, ouvert ${m.side}`);
      if (SHOTS && m.kind && SHOT_POINTS.includes(slug)) await p.screenshot({ path: `${SHOTS}/menu-pop-${slug}-${size.name}.png` });
      // Échap.
      await p.keyboard.press('Escape');
      await p.waitForTimeout(250);
      const afterEsc = await p.evaluate(({ sel, btn }) => ({ open: !!document.querySelector(sel), focus: document.activeElement === btn, expanded: btn.getAttribute('aria-expanded') }), { sel: SURFACE, btn });
      if (afterEsc.open) errs.push('Échap ne ferme pas');
      if (!afterEsc.focus) errs.push('après Échap, le focus n’est pas sur le bouton');
      if (afterEsc.expanded !== 'false') errs.push(`aria-expanded après fermeture : ${afterEsc.expanded}`);
      // Clic ailleurs : un point loin du menu ; il ferme, et rien d’autre ne se passe (même route).
      await press(btn);
      await settle().catch(() => {});
      const m2 = await measure(btn);
      if (m2.menu) {
        const x = m2.menu.left > 48 ? 20 : m2.vw - 20;
        const y = Math.round(m2.vh * 0.42);
        if (size.mobile) await p.touchscreen.tap(x, y); else await p.mouse.click(x, y);
        await p.waitForTimeout(300);
        const after = await p.evaluate((sel) => ({ open: !!document.querySelector(sel), hash: location.hash }), SURFACE);
        if (after.open) errs.push('un clic ailleurs ne ferme pas');
        if (after.hash !== m2.hash) errs.push(`le clic qui ferme a aussi navigué : ${after.hash}`);
      }
      (errs.length ? fail : pass)(size.name, what, { ...summary(m), errs });
      return m;
    };

    // ---- 1. barre de lecture (mini-lecteur sur iPhone, barre du bas sur Mac) : collée au bas, le menu monte.
    await goto('/bibliotheque');
    await openPoint('barre', 'barre de lecture', () => p.$(size.mobile ? '.mini [aria-haspopup="menu"]' : '.bar .now-acts [aria-haspopup="menu"]'), { side: 'above' });

    // ---- 1 bis. iPhone : la lecture plein écran (au-dessus de tout, z-index 60) ; son ⋯, puis le clic
    // droit sur la pochette, qui ouvre le même menu.
    if (size.mobile) {
      await p.tap('.mini .tap').catch(() => {});
      await p.waitForTimeout(700);
      await openPoint('plein-ecran', 'lecture plein écran', () => p.$('.sheet-player.open .np [aria-haspopup="menu"]'));
      const art = await p.$('.sheet-player.open .np-art');
      const ab = art && await art.boundingBox().catch(() => null);
      if (!ab) fail(size.name, 'clic droit sur la pochette en plein écran', 'pochette introuvable');
      else {
        await p.mouse.click(ab.x + ab.width / 2, ab.y + ab.height / 2, { button: 'right' });
        await settle().catch(() => {});
        const m = await measure(null, { x: ab.x + ab.width / 2, y: ab.y + ab.height / 2 });
        const errs = judge(m, { centered: false });
        if (m.labels.length < 5) errs.push(`entrées : ${m.labels.join(' | ')}`);
        await p.keyboard.press('Escape');
        await p.waitForTimeout(250);
        (errs.length ? fail : pass)(size.name, 'clic droit sur la pochette en plein écran', { ...summary(m), errs });
      }
      await p.keyboard.press('Escape');
      await p.waitForTimeout(500);
    }

    // ---- 2. ligne d’album, au milieu de l’écran.
    await goto(`/album/${album.id}`);
    const rowSel = '#main .tracks .trow:nth-child(2)';
    await p.$eval(rowSel, (r) => r.scrollIntoView({ block: 'center' })).catch(() => {});
    await p.waitForTimeout(400);
    const rowMenu = await openPoint('ligne', 'ligne d’album', async () => { const r = await p.$(rowSel); return r && r.$('button.more'); });

    // ---- 3. clic droit sur la même ligne : le même menu, à partir du pointeur.
    {
      const row = await p.$(rowSel);
      const rb = await row.boundingBox();
      const pt = { x: Math.round(rb.x + Math.min(120, rb.width / 3)), y: Math.round(rb.y + rb.height / 2) };
      const before = await p.evaluate(() => window.__ctx.length);
      await p.mouse.click(pt.x, pt.y, { button: 'right' });
      await settle().catch(() => {});
      const m = await measure(null, pt);
      const errs = judge(m, { centered: false });
      const ctxEv = await p.evaluate((n) => window.__ctx.slice(n), before);
      if (!ctxEv.length || ctxEv.some((e) => !e.prevented)) errs.push(`menu du système non empêché : ${JSON.stringify(ctxEv)}`);
      if (rowMenu && JSON.stringify(m.labels) !== JSON.stringify(rowMenu.labels)) errs.push(`pas le même menu : ${m.labels.join(' | ')} ≠ ${rowMenu.labels.join(' | ')}`);
      if (SHOTS && m.kind && SHOT_POINTS.includes('clic-droit')) await p.screenshot({ path: `${SHOTS}/menu-pop-clic-droit-${size.name}.png` });
      await p.keyboard.press('Escape');
      await p.waitForTimeout(250);
      if (await isOpen()) errs.push('Échap ne ferme pas');
      (errs.length ? fail : pass)(size.name, 'clic droit sur une ligne de titre', { ...summary(m), entries: m.labels.length, errs });
    }

    // ---- 4. fiche artiste (« Fusionner avec… »).
    await goto(`/artiste/${artist.id}`);
    await openPoint('artiste', 'fiche artiste', () => p.$('.hero .hero-more'));

    // ---- 5. une ligne collée au bas de l’écran, juste au-dessus du lecteur : le menu passe au-dessus.
    await goto('/bibliotheque');
    const lowSel = '#main .tracks .trow:nth-child(12)';
    const placed = await p.evaluate(lift, lowSel);
    await p.waitForTimeout(500);
    await openPoint('bas', 'ligne au bas de l’écran', async () => { const r = await p.$(lowSel); return r && r.$('button.more'); }, { side: 'above' });
    if (placed) pass(size.name, 'ligne posée au ras du lecteur', placed);

    // ---- 5 bis. le pire cas : un ⋯ au milieu de la hauteur, où aucun des deux côtés n’a la place d’un
    // menu de titre entier. Le menu reste ancré et défile dans sa boîte ; on relève ce qui est caché.
    await goto('/bibliotheque');
    const midSel = '#main .tracks .trow:nth-child(10)';
    await p.evaluate((sel) => {
      const row = document.querySelector(sel);
      if (!row) return;
      let sc = row.parentElement;
      while (sc && sc !== document.body && !(sc.scrollHeight > sc.clientHeight + 1 && /(auto|scroll)/.test(getComputedStyle(sc).overflowY))) sc = sc.parentElement;
      if (!sc || sc === document.body) sc = document.scrollingElement;
      const r = row.getBoundingClientRect();
      sc.scrollTop += (r.top + r.bottom) / 2 - innerHeight / 2;
    }, midSel);
    await p.waitForTimeout(500);
    await openPoint('milieu', 'ligne au milieu de l’écran', async () => { const r = await p.$(midSel); return r && r.$('button.more'); });

    // ---- 6. dernière ligne de la file (Mac : clic droit, la file n’a pas de ⋯) : le menu monte, avec
    // « Retirer de la file d’attente ».
    if (!size.mobile) {
      await goto('/file');
      const last = '#main .queue-list .trow:last-child';
      await p.evaluate(lift, last);
      await p.waitForTimeout(500);
      const row = await p.$(last);
      const rb = row && await row.boundingBox();
      if (!rb) fail(size.name, 'dernière ligne de la file', 'ligne introuvable');
      else {
        const pt = { x: Math.round(rb.x + 80), y: Math.round(rb.y + rb.height / 2) };
        await p.mouse.click(pt.x, pt.y, { button: 'right' });
        await settle().catch(() => {});
        const m = await measure(null, pt);
        const errs = judge(m, { centered: false });
        if (m.side !== 'above') errs.push(`attendu au-dessus, ouvert ${m.side}`);
        if (!m.labels.includes('Retirer de la file d’attente')) errs.push(`entrées : ${m.labels.join(' | ')}`);
        if (SHOTS && m.kind && SHOT_POINTS.includes('file')) await p.screenshot({ path: `${SHOTS}/menu-pop-file-${size.name}.png` });
        await p.keyboard.press('Escape');
        await p.waitForTimeout(250);
        (errs.length ? fail : pass)(size.name, 'dernière ligne de la file (clic droit)', { ...summary(m), errs });
      }
    }

    // ---- 7. clavier (Mac) : Entrée sur le ⋯, le focus va à la première entrée, les flèches descendent,
    // Tab boucle, Échap rend le focus au ⋯.
    if (!size.mobile) {
      await goto(`/album/${album.id}`);
      const more = await p.$('.hero .hero-more');
      await more.focus();
      await p.keyboard.press('Enter');
      await settle().catch(() => {});
      const k = await p.evaluate(() => {
        const items = [...document.querySelectorAll('.pop .menu button, .pop .menu a')];
        return { first: document.activeElement === items[0], n: items.length, role: document.querySelector('.pop .menu') && document.querySelector('.pop .menu').getAttribute('role'), itemRole: items[0] && items[0].getAttribute('role') };
      });
      await p.keyboard.press('ArrowDown');
      const second = await p.evaluate(() => document.activeElement === [...document.querySelectorAll('.pop .menu button, .pop .menu a')][1]);
      await p.keyboard.press('End');
      await p.keyboard.press('Tab');
      const looped = await p.evaluate(() => document.activeElement === [...document.querySelectorAll('.pop .menu button, .pop .menu a')][0]);
      await p.keyboard.press('Escape');
      await p.waitForTimeout(250);
      const back = await p.evaluate(() => ({ open: !!document.querySelector('.pop, .sheet'), focus: document.activeElement && document.activeElement.classList.contains('hero-more') }));
      const errs = [];
      if (!k.first) errs.push('Entrée : le focus n’est pas sur la première entrée');
      if (k.role !== 'menu' || k.itemRole !== 'menuitem') errs.push(`rôles : ${k.role}/${k.itemRole}`);
      if (!second) errs.push('flèche bas : pas sur la deuxième entrée');
      if (!looped) errs.push('Tab après la dernière : pas revenu à la première');
      if (back.open || !back.focus) errs.push(`Échap : ${JSON.stringify(back)}`);
      (errs.length ? fail : pass)(size.name, 'clavier', { entries: k.n, errs });
    }

    // ---- 8. balayage du clic droit : aucun n’atteint le système hors des champs de saisie.
    {
      const SWEEP = {
        '/': ['h1', '.topbar', '.tile', '.qitem', '.section-head', '.mixcard', '#main'],
        '/bibliotheque': ['.page-title', '.seg button', '.trow .txt', '.trow .album a', '.trow .art', '#main'],
        [`/album/${album.id}`]: ['.hero h1', '.hero .cover', '.hero .meta a', '.tracks .trow .idx', '#main'],
        [`/artiste/${artist.id}`]: ['.hero h1', '.hero .cover', '.section-head', '.trow', '.tile'],
        '/recherche': ['h1', '.searchbox', '#main'],
        '/reglages': ['h1', '.list', '#main'],
        '/file': ['.trow', '.queue-list .trow', '.sec-title'],
      };
      const chrome = size.mobile ? ['.mini .txt', '.mini .cover', '.tabbar .tab'] : ['.sidebar', '.sidebar a', '.bar .now-txt', '.bar .center', '.bar .right', '.bar .now-art'];
      let total = 0; const leaks = []; const opened = [];
      for (const [route, sels] of Object.entries(SWEEP)) {
        await goto(route);
        for (const sel of [...sels, ...chrome]) {
          const el = await p.$(`${sel} >> visible=true`).catch(() => null);
          if (!el) continue;
          const bb = await el.boundingBox();
          if (!bb || bb.width < 2 || bb.height < 2) continue;
          const x = Math.round(bb.x + Math.min(bb.width / 2, 40)); const y = Math.round(bb.y + Math.min(bb.height / 2, 20));
          if (x < 0 || y < 0 || x > size.w || y > size.h) continue;
          const n = await p.evaluate(() => window.__ctx.length);
          await p.mouse.click(x, y, { button: 'right' });
          await p.waitForTimeout(150);
          const evs = await p.evaluate((k) => window.__ctx.slice(k), n);
          total += evs.length;
          for (const e of evs) if (!e.prevented && !/^(INPUT|TEXTAREA|SELECT)$/.test(e.tag)) leaks.push(`${route} ${sel} → ${e.tag}.${e.where}`);
          const kind = await p.evaluate(() => (document.querySelector('.pop') ? 'pop' : document.querySelector('.sheet') ? 'sheet' : null));
          if (kind) { opened.push(`${route} ${sel} → ${kind}`); await p.keyboard.press('Escape'); await p.waitForTimeout(200); }
        }
      }
      // Un champ de saisie garde le menu du système (coller) : c’est voulu.
      await goto('/recherche');
      const n = await p.evaluate(() => window.__ctx.length);
      const input = await p.$('input.input >> visible=true');
      if (input) { const bb = await input.boundingBox(); await p.mouse.click(bb.x + 30, bb.y + bb.height / 2, { button: 'right' }); await p.waitForTimeout(150); }
      const inField = await p.evaluate((k) => window.__ctx.slice(k), n);
      const errs = [];
      if (!total) errs.push('aucun clic droit relevé');
      if (leaks.length) errs.push(`menus du système : ${leaks.join(' ; ')}`);
      if (opened.some((o) => o.endsWith('sheet'))) errs.push(`feuille ouverte au clic droit : ${opened.filter((o) => o.endsWith('sheet')).join(' ; ')}`);
      (errs.length ? fail : pass)(size.name, 'clic droit sur toute l’app', { total, opened, fieldKeepsSystemMenu: inField.length > 0 && inField.every((e) => !e.prevented), errs });
    }
    await ctx.close();
  }
  await api.put(`${BASE}/api/player`, { data: { queue: [], index: 0, position: 0, playing: false }, headers: H });
  const bad = results.filter((r) => !r.ok);
  return JSON.stringify({ ok: !bad.length && !errors.length, bad: bad.length, total: results.length, errors, results }, null, 1);
}
