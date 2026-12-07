// Référence de géométrie de Melos : une mesure par route et par taille, en JSON, sans image.
//
//   playwright-cli -s=qa-ref open about:blank
//   playwright-cli -s=qa-ref run-code --filename=scripts/qa_reference.js > <scratch>/capture.txt
//   .venv/bin/python scripts/qa_compare.py --record docs/qa-reference.json <scratch>/capture.txt
//   .venv/bin/python scripts/qa_compare.py docs/qa-reference.json <scratch>/capture.txt
//
// `qa_compare.py` sait retirer l’en-tête de playwright-cli : on peut lui donner la sortie brute.
// run-code n’a ni process ni require : BASE, ROUTES et SIZES se règlent ici.
// MUTATE reste vide en temps normal. Une chaîne JavaScript appliquée à chaque page après
// stabilisation et avant la mesure : elle sert à prouver que le comparateur mord (docs/qa-reference.md).
async (page) => {
  const BASE = 'http://127.0.0.1:8793';
  const ROUTES = [
    '/', '/recherche', '/bibliotheque', '/bibliotheque/albums', '/bibliotheque/artistes',
    '/bibliotheque/playlists', '/album/5', '/artiste/1', '/playlist/1', '/mix/1', '/likes',
    '/radar', '/telechargements', '/reglages', '/bilan', '/import-spotify', '/file',
    '/historique', '/sauvegarde', '/fichiers',
  ];
  // 402 × 874 : l’iPhone 17 d’Aurélien, en PWA. La référence mobile se prend à sa taille (M-16).
  const SIZES = '402x874,1440x900'.split(',').map((dim) => {
    const [w, h] = dim.split('x').map(Number); return { w, h };
  });
  // Vide en temps normal. Voir docs/qa-reference.md § « Prouver que le comparateur mord » pour les
  // deux mutations d’essai (décaler .mixes de 40 px, retirer le bouton « Chercher un titre »).
  const MUTATE = '';

  // Un iPhone se déclare : sans agent utilisateur, WebKit rend la barre du Mac et la mesure ment.
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1';

  // Appliquée dans la page. Ne lit que des choses stables entre deux captures : aucune date,
  // aucun texte libre, aucune donnée de session (le lecteur n’a rien en file ici).
  const MEASURE = () => {
    const round = (v) => Math.round(v * 10) / 10;
    const rect = (el) => {
      const b = el.getBoundingClientRect();
      return [round(b.left), round(b.top), round(b.width), round(b.height)];
    };
    const one = (sel) => document.querySelector(sel);
    const many = (sel) => [...document.querySelectorAll(sel)];
    const visible = (el) => {
      const b = el.getBoundingClientRect();
      const s = getComputedStyle(el);
      return b.width > 0 && b.height > 0 && s.display !== 'none' && s.visibility !== 'hidden';
    };
    const texts = (sel, cap) => many(sel).filter(visible)
      .map((el) => (el.textContent || '').replace(/\s+/g, ' ').trim()).filter(Boolean).slice(0, cap);

    // Les éléments structurants : la coque, puis les briques que chaque vue compose.
    // Un sélecteur absent vaut null ; sa disparition d’une capture à l’autre est un écart.
    const BOXES = ['.app', '.sidebar', '.tabbar', '.main', '.view', '.topbar', '.page-title',
      '.hero', '.section', '.section-head', '.grid', '.tracks', '.trow', '.list', '.rail',
      '.mixes', '.mini', 'footer.bar'];
    const boxes = {};
    for (const sel of BOXES) { const el = one(sel); boxes[sel] = el ? rect(el) : null; }

    const rows = many('.trow, .li');
    const inFirstScreen = rows.filter((el) => {
      const b = el.getBoundingClientRect();
      return b.bottom > 0 && b.top < innerHeight;
    }).length;

    const counts = {};
    for (const sel of ['.section', '.section-head', '.tile', '.mixcard', '.trow', '.li', '.rail',
      '.grid', '.list', '.icon-btn']) counts[sel] = many(sel).length;

    return {
      scroll: {
        w: innerWidth, h: innerHeight,
        sw: document.documentElement.scrollWidth, sh: document.documentElement.scrollHeight,
        x: Math.round(scrollX), y: Math.round(scrollY),
      },
      boxes,
      counts,
      rows: {
        total: rows.length,
        visible: inFirstScreen,
        height: rows.length ? round(rows[0].getBoundingClientRect().height) : null,
      },
      titles: texts('.page-title, .sec-title, .hero .t', 16),
      // Les vrais boutons d’action portent `.btn` ; les tuiles et les lignes de titre sont des
      // boutons elles aussi, mais leur texte est une donnée de bibliothèque, pas une action.
      actions: texts('a.btn, button.btn', 16),
      // Les libellés d’accessibilité des seuls boutons d’action : les menus « Options pour … »
      // de chaque ligne se répètent et masqueraient le reste.
      labels: many('button[aria-label], a[aria-label]').filter(visible)
        .map((el) => el.getAttribute('aria-label')).filter((l) => l && !l.startsWith('Options pour '))
        .slice(0, 32),
    };
  };

  // Attend que la vue soit posée : données arrivées, polices prêtes, images chargées, animations finies.
  const settle = async (p) => {
    await p.waitForFunction(() => document.readyState === 'complete', null, { timeout: 15000 }).catch(() => {});
    await p.waitForFunction(() => !document.querySelector('.loader'), null, { timeout: 15000 }).catch(() => {});
    await p.evaluate(() => document.fonts.ready.then(() => true)).catch(() => {});
    await p.evaluate(async () => {
      const pending = [...document.images].filter((i) => !i.complete);
      await Promise.race([
        Promise.all(pending.map((i) => new Promise((r) => { i.onload = r; i.onerror = r; }))),
        new Promise((r) => setTimeout(r, 4000)),
      ]);
    }).catch(() => {});
    await p.evaluate(() => {
      window.scrollTo(0, 0);
      // L’entrée de vue (translateY 4px) décalerait toute mesure prise en plein vol.
      for (const a of document.getAnimations({ subtree: true })) { try { a.finish(); } catch (e) { /* infinies */ } }
    });
    await p.waitForTimeout(120);
  };

  const browser = page.context().browser();
  const pages = [];
  const jsErrors = [];
  let n = 0;
  for (const size of SIZES) {
    const mobile = size.w < 900;
    const ctx = await browser.newContext({
      viewport: { width: size.w, height: size.h }, deviceScaleFactor: 2, hasTouch: mobile, isMobile: mobile,
      ...(mobile ? { userAgent: UA } : {}),
    });
    const p = await ctx.newPage();
    // Date figée : certaines pages changent selon le mois (« Ton année » n’existe qu’en décembre). Une
    // référence capturée en décembre cesserait d’être juste en janvier. On mesure toujours le 12 juin.
    await p.addInitScript(() => {
      const V = Date;
      class Figee extends V {
        constructor(...a) { if (a.length) super(...a); else super(2026, 5, 12, 10, 0, 0); }
        static now() { return new V(2026, 5, 12, 10, 0, 0).getTime(); }
      }
      window.Date = Figee;
    });
    const errors = [];
    p.on('pageerror', (e) => errors.push(String(e)));
    p.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
    for (const route of ROUTES) {
      // Rechargement complet à chaque route : l’état d’une vue ne contamine pas la suivante.
      n += 1;
      await p.goto(`${BASE}/?dev&r=${n}#${route}`, { waitUntil: 'load' });
      await settle(p);
      if (MUTATE) await p.evaluate(MUTATE);
      const m = await p.evaluate(MEASURE);
      pages.push({ route, size: String(size.w) + 'x' + String(size.h), ...m });
    }
    jsErrors.push({ size: String(size.w) + 'x' + String(size.h), errors: errors.slice(0, 8) });
    await ctx.close();
  }

  return JSON.stringify({
    meta: {
      tool: 'melos-qa-reference', schema: 1, base: BASE,
      captured_at: new Date().toISOString(),
      routes: ROUTES, sizes: SIZES.map((s) => String(s.w) + 'x' + String(s.h)),
      mutated: MUTATE || null,
    },
    pages,
    jsErrors,
  });
}
