// Parcours réel de la fiche artiste (G8) : l’en-tête grandit, les titres likés de l’artiste occupent la
// droite de l’en-tête sur Mac et passent sous les commandes sur iPhone, et le cœur devient l’icône de la
// Bibliothèque. Bibliothèque fictive (`scripts/qa_library.py`) : l’artiste 1 (Brume Électrique) garde ses
// titres likés ; le parcours retire le like de tous les titres d’un autre artiste pour le cas « zéro »,
// puis les remet tels qu’il les a trouvés.
//
//   playwright-cli -s=<s> run-code --filename=scripts/qa_flow_artist_header.js
//
// Chaque règle est un `assert` : une règle cassée arrête le parcours sur une erreur qui la nomme. Le
// parcours échoue si l’ancien encart gris « ♥ N titres likés › » revient sous l’en-tête : tout texte
// « titre(s) liké(s) » de la page doit vivre dans `.hero`, et rien entre l’en-tête et la première section
// ne peut porter le fond `--surface` ou `--raised`.
async (page) => {
  const BASE = 'http://127.0.0.1:8820';
  const LIKED = 1;     // Brume Électrique, quatre titres likés
  const ZERO = 7;      // Ocelot Club : le parcours retire ses likes, puis les remet
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1';
  const HEART = 'M12 20.3';        // début du tracé de l’icône « heart » (icons.js)
  const HEART_FILL = 'M12 20.8';   // début du tracé de « heart-fill »
  const log = [];
  const assert = (ok, message) => { if (!ok) throw new Error(message); };
  const browser = page.context().browser();

  // Les appels d’API passent par une page ouverte sur le serveur d’essai (même origine).
  const setup = await browser.newContext();
  const sp = await setup.newPage();
  await sp.goto(`${BASE}/?dev#/reglages`, { waitUntil: 'load' });
  const call = (method, path, body) => sp.evaluate(async ([m, u, b]) => {
    const r = await fetch(u, { method: m, headers: { 'Content-Type': 'application/json' }, body: b ? JSON.stringify(b) : undefined });
    return r.json();
  }, [method, BASE + path, body || null]);
  const total = async (id) => (await call('GET', `/api/tracks?artist=${id}&limit=1`)).total;

  const likedTotal = await total(LIKED);
  assert(likedTotal > 0, `l’artiste ${LIKED} n’a aucun titre liké : bibliothèque fictive attendue`);
  // Le cas zéro : tous les titres de l’artiste, aimés ou non, d’après sa fiche ; on note ceux qui étaient aimés.
  const zeroTracks = (await call('GET', `/api/artists/${ZERO}`)).top_tracks;
  const relike = zeroTracks.filter((t) => t.liked).map((t) => t.id);
  for (const id of relike) await call('POST', `/api/tracks/${id}/like`, { liked: false });

  const errors = [];
  try {
    assert(await total(ZERO) === 0, `l’artiste ${ZERO} garde des titres likés après le retrait`);

    // ------------------------------------------------------------------ Mac
    for (const [w, h] of [[1440, 900], [1920, 1080]]) {
      const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
      const p = await ctx.newPage();
      p.on('pageerror', (e) => errors.push(`${w} : ${e}`));
      let n = 0;
      const open = async (route) => {
        n += 1;
        await p.goto(`${BASE}/?dev&g8=${n}#${route}`, { waitUntil: 'load' });
        await p.waitForFunction(() => document.querySelector('.artist-hero h1') && !document.querySelector('.artist-likes.is-loading'), null, { timeout: 15000 });
        await p.waitForTimeout(600);
        assert(await p.evaluate(() => !!document.querySelector('.artist-hero .artist-likes')), `${w} ${route} : le bloc des titres likés manque dans l’en-tête`);
      };
      const geo = () => p.evaluate(([raisedVar, surfaceVar]) => {
        const box = (el) => { const b = el.getBoundingClientRect(); return { l: b.left, t: b.top, r: b.right, b: b.bottom }; };
        const hero = document.querySelector('.artist-hero');
        const likes = document.querySelector('.artist-likes');
        const buttons = [...hero.querySelectorAll('.actions > *')].filter((e) => e.getBoundingClientRect().width > 0).map(box);
        const photo = box(hero.querySelector(':scope > .cover'));
        const h1 = box(hero.querySelector('h1'));
        // Tout texte « titre(s) liké(s) » de la vue, et l’endroit où il vit.
        const view = document.querySelector('#main .view') || document.querySelector('#main');
        const walker = document.createTreeWalker(view, NodeFilter.SHOW_TEXT);
        const outside = [];
        for (let t = walker.nextNode(); t; t = walker.nextNode()) {
          if (/titres? likés?/i.test(t.textContent) && !t.parentElement.closest('.hero')) outside.push(t.parentElement.className || t.parentElement.tagName);
        }
        // Un encart sous l’en-tête : un élément entre le bas de l’en-tête et la première section, avec un fond.
        const css = getComputedStyle(document.documentElement);
        const tone = (v) => { const d = document.createElement('i'); d.style.color = css.getPropertyValue(v).trim(); document.body.appendChild(d); const c = getComputedStyle(d).color; d.remove(); return c; };
        const fills = [tone(raisedVar), tone(surfaceVar)];
        const heroBottom = hero.getBoundingClientRect().bottom;
        const first = view.querySelector('section');
        const firstTop = first ? first.getBoundingClientRect().top : Infinity;
        const boxes = [...view.querySelectorAll('*')].filter((e) => !e.closest('.hero') && !e.closest('section')).filter((e) => {
          const b = e.getBoundingClientRect();
          return b.height > 0 && b.top >= heroBottom - 1 && b.bottom <= firstTop + 1 && fills.includes(getComputedStyle(e).backgroundColor);
        }).map((e) => e.className || e.tagName);
        return {
          hero: box(hero), likes: box(likes), photo, h1, btnRight: Math.max(...buttons.map((b) => b.r)), btnTop: Math.min(...buttons.map((b) => b.t)), btnBottom: Math.max(...buttons.map((b) => b.b)),
          num: likes.querySelector('.likes-num').textContent.trim(), label: likes.querySelector('.likes-label').textContent.trim(),
          // G8b : ni titre cité ni « … » ; le texte du bloc n’est que le nombre et le libellé.
          text: likes.innerText.replace(/\s+/g, ' ').trim(), names: likes.querySelectorAll('.likes-names, .likes-txt').length,
          covers: likes.querySelectorAll('.likes-covers .cover').length,
          coversRight: (() => { const c = [...likes.querySelectorAll('.likes-covers .cover')].pop(); return c ? c.getBoundingClientRect().right : 0; })(),
          headRight: (() => { const h = likes.querySelector('.likes-head'); return h ? h.getBoundingClientRect().right : 0; })(),
          row: (() => { const r = likes.querySelector('.likes-covers') || likes.querySelector('.likes-row'); if (!r) return null; const b = r.getBoundingClientRect(); return { t: b.top, h: b.height }; })(),
          heart: (likes.querySelector('.likes-heart path') || {}).getAttribute ? likes.querySelector('.likes-heart path').getAttribute('d').slice(0, 8) : null,
          isLink: likes.tagName === 'A', href: likes.getAttribute('href'), bg: getComputedStyle(likes).backgroundColor, border: getComputedStyle(likes).borderTopWidth,
          kinds: document.querySelectorAll('#main .kind').length, oldLib: document.querySelectorAll('.artist-lib').length,
          outside, boxes, sw: document.documentElement.scrollWidth, iw: innerWidth, mainRight: document.querySelector('.main').getBoundingClientRect().right,
          navHeart: (document.querySelector('.sidebar .nav-item[href="#/bibliotheque"] path') || { getAttribute: () => '' }).getAttribute('d').slice(0, 8),
          navCurrent: document.querySelector('.sidebar .nav-item[href="#/bibliotheque"]').getAttribute('aria-current'),
        };
      }, ['--raised', '--surface']);
      const check = (g, what, want) => {
        assert(g.sw <= g.iw, `${what} : débordement horizontal (${g.sw} > ${g.iw})`);
        // Même bande verticale que l’en-tête, et à droite des commandes.
        assert(g.likes.t >= g.hero.t - 1 && g.likes.b <= g.hero.b + 1, `${what} : le bloc n’est pas dans la bande de l’en-tête (${Math.round(g.likes.t)}–${Math.round(g.likes.b)} contre ${Math.round(g.hero.t)}–${Math.round(g.hero.b)})`);
        assert(g.likes.t < g.photo.b && g.likes.b > g.photo.t, `${what} : le bloc ne partage aucune hauteur avec la photo`);
        assert(g.likes.l > g.btnRight, `${what} : le bloc commence à ${Math.round(g.likes.l)}, avant le bord droit des commandes (${Math.round(g.btnRight)})`);
        assert(g.likes.r <= g.mainRight + 1, `${what} : le bloc sort de la page (${Math.round(g.likes.r)} > ${Math.round(g.mainRight)})`);
        assert(g.num === String(want), `${what} : le bloc affiche « ${g.num} », attendu ${want}`);
        assert(g.heart === (want ? HEART_FILL : HEART), `${what} : cœur ${g.heart}, attendu ${want ? 'plein' : 'vide'}`);
        assert(g.label === (want > 1 ? 'titres likés' : 'titre liké'), `${what} : libellé « ${g.label} »`);
        assert(g.bg === 'rgba(0, 0, 0, 0)' && g.border === '0px', `${what} : le bloc a un fond ou un cadre (${g.bg}, ${g.border})`);
        assert(g.kinds === 0, `${what} : ${g.kinds} élément(s) .kind dans la page`);
        assert(g.oldLib === 0 && !g.outside.length, `${what} : « titres likés » hors de l’en-tête (${g.outside.join(', ') || '.artist-lib'})`);
        assert(!g.boxes.length, `${what} : encart à fond gris sous l’en-tête (${g.boxes.join(', ')})`);
        // G8b : le bloc ne cite aucun titre, montre au plus quatre pochettes, et sa rangée de pochettes tient
        // sur la rangée des commandes : même haut, même hauteur que le bouton de lecture.
        assert(!g.names && g.text.replace(/\s/g, '').toLowerCase() === `${g.num}${g.label}`.replace(/\s/g, '').toLowerCase() && !g.text.includes('…'), `${what} : le bloc cite des titres (« ${g.text} »)`);
        assert(g.covers <= 4, `${what} : ${g.covers} pochettes dans le bloc, quatre au plus`);
        assert(g.row && Math.abs(g.row.t + g.row.h - g.btnBottom) <= 1, `${what} : le bas des pochettes (${g.row && Math.round(g.row.t + g.row.h)}) n’est pas celui des commandes (${Math.round(g.btnBottom)})`);
        assert(g.covers < 4 || Math.abs(g.coversRight - g.headRight) <= 1, `${what} : les pochettes (bord ${Math.round(g.coversRight)}) ne tiennent pas la largeur de la première ligne (${Math.round(g.headRight)})`);
      };

      await open('/artiste/' + LIKED);
      let g = await geo();
      check(g, `${w} artiste aimé`, likedTotal);
      assert(g.isLink && g.href === `#/bibliotheque?artiste=${LIKED}`, `${w} : le bloc ne mène pas à la liste (${g.href})`);
      assert(g.navHeart === HEART_FILL && g.navCurrent === 'page', `${w} : l’entrée Bibliothèque de la barre latérale n’a pas le cœur plein sur une fiche artiste (${g.navHeart}, ${g.navCurrent})`);
      await p.click('.artist-likes');
      await p.waitForFunction((id) => location.hash.startsWith('#/bibliotheque') && location.hash.includes('artiste=' + id), LIKED, { timeout: 10000 });
      await p.waitForFunction(() => document.querySelectorAll('.trow').length > 0, null, { timeout: 10000 });
      const rows = await p.evaluate(() => document.querySelectorAll('.trow').length);
      assert(rows === likedTotal, `${w} : la liste ouverte montre ${rows} titres, le bloc en annonçait ${likedTotal}`);
      log.push({ taille: w, artiste: LIKED, bloc: [Math.round(g.likes.l), Math.round(g.likes.t), Math.round(g.likes.r), Math.round(g.likes.b)], commandes: Math.round(g.btnRight), photo: Math.round(g.photo.r - g.photo.l), ouvre: rows });

      await open('/artiste/' + ZERO);
      g = await geo();
      check(g, `${w} artiste sans like`, 0);
      assert(!g.isLink, `${w} : à zéro, le bloc ne doit pas être un lien`);
      log.push({ taille: w, artiste: ZERO, bloc: [Math.round(g.likes.l), Math.round(g.likes.t), Math.round(g.likes.r), Math.round(g.likes.b)], texte: `${g.num} ${g.label}` });

      // Ailleurs, le cœur de la Bibliothèque est vide.
      await p.goto(`${BASE}/?dev&g8=home#/`, { waitUntil: 'load' });
      await p.waitForFunction(() => document.querySelector('.sidebar .nav-item[href="#/bibliotheque"] path'), null, { timeout: 10000 });
      const rest = await p.evaluate(() => document.querySelector('.sidebar .nav-item[href="#/bibliotheque"] path').getAttribute('d').slice(0, 8));
      assert(rest === HEART, `${w} : l’entrée Bibliothèque n’a pas le cœur vide sur l’accueil (${rest})`);
      await ctx.close();
    }

    // ------------------------------------------------------------------ iPhone
    const ctx = await browser.newContext({ viewport: { width: 402, height: 874 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true, userAgent: UA });
    const p = await ctx.newPage();
    p.on('pageerror', (e) => errors.push(`402 : ${e}`));
    for (const [id, want] of [[LIKED, likedTotal], [ZERO, 0]]) {
      await p.goto(`${BASE}/?dev&g8=m${id}#/artiste/${id}`, { waitUntil: 'load' });
      await p.waitForFunction(() => document.querySelector('.artist-hero h1') && !document.querySelector('.artist-likes.is-loading'), null, { timeout: 15000 });
      await p.waitForTimeout(600);
      assert(await p.evaluate(() => !!document.querySelector('.artist-likes')), `402 artiste ${id} : le bloc des titres likés manque`);
      const g = await p.evaluate(() => {
        const likes = document.querySelector('.artist-likes'); const b = likes.getBoundingClientRect();
        const tab = document.querySelector('.tabbar a[href="#/bibliotheque"]');
        return { inHero: !!likes.closest('.hero'), l: b.left, r: b.right, num: likes.querySelector('.likes-num').textContent.trim(),
          sw: document.documentElement.scrollWidth, iw: innerWidth, oldLib: document.querySelectorAll('.artist-lib').length,
          tab: tab.querySelector('path').getAttribute('d').slice(0, 8), tabCurrent: tab.getAttribute('aria-current') };
      });
      assert(g.inHero, `402 artiste ${id} : le bloc n’est pas dans l’en-tête`);
      assert(g.num === String(want), `402 artiste ${id} : « ${g.num} », attendu ${want}`);
      assert(g.sw <= g.iw && g.l >= 0 && g.r <= g.iw, `402 artiste ${id} : débordement (${g.sw}/${g.iw}, bloc ${Math.round(g.l)}–${Math.round(g.r)})`);
      assert(g.oldLib === 0, `402 artiste ${id} : l’ancien encart est revenu`);
      assert(g.tab === HEART_FILL && g.tabCurrent === 'page', `402 : l’onglet Bibliothèque n’a pas le cœur plein sur une fiche artiste (${g.tab})`);
      log.push({ taille: 402, artiste: id, bloc: [Math.round(g.l), Math.round(g.r)], texte: g.num });
    }
    await p.goto(`${BASE}/?dev&g8=mh#/`, { waitUntil: 'load' });
    await p.waitForFunction(() => document.querySelector('.tabbar a[href="#/bibliotheque"] path'), null, { timeout: 10000 });
    const tab = await p.evaluate(() => { const a = document.querySelector('.tabbar a[href="#/bibliotheque"]'); return [a.querySelector('path').getAttribute('d').slice(0, 8), a.textContent.trim()]; });
    assert(tab[0] === HEART && tab[1] === 'Bibliothèque', `402 : onglet « ${tab[1]} », icône ${tab[0]} sur l’accueil, attendu le cœur vide et « Bibliothèque »`);
    await ctx.close();
  } finally {
    for (const id of relike) await call('POST', `/api/tracks/${id}/like`, { liked: true });
    await setup.close();
  }
  assert(!errors.length, 'erreurs JavaScript : ' + errors.join(' | '));
  return JSON.stringify({ ok: true, log });
}
