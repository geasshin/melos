// Capture QA de Melos : chaque route, à la taille iPhone puis bureau, en résolution x2.
// playwright-cli -s=<session> run-code --filename=scripts/qa_capture.js
// run-code n’a ni process ni require : BASE, OUT, ROUTES et SIZES se règlent ici.
async (page) => {
  const BASE = 'http://127.0.0.1:8777';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/melos-ui5/shots';
  const ROUTES = '/,/recherche,/recherche?q=lune,/bibliotheque,/bibliotheque/albums,/bibliotheque/artistes,/bibliotheque/playlists,/bibliotheque?artiste=8,/album/5,/album/1,/artiste/1,/artiste/5,/playlist/1,/mix/1,/mix/4,/mix/5,/radar,/mois,/decouvertes,/telechargements,/reglages,/reglages?s=musique,/reglages?s=lecture,/reglages?s=reseau,/reglages?s=application,/reglages?s=avance,/import-spotify,/file,/historique,/sauvegarde,/fichiers,/bilan,/appareil'.split(',');
  // Avec une playlist, une playlist vide et un mix d’artistes créés à la main (lot R5), ajouter :
  // /playlist/2, /playlist/3, /mes-mix/1.
  // 402 × 874 : l’iPhone 17 d’Aurélien, en PWA. Pour un contrôle à 390 × 844, ajoute « s:390x844 ».
  const SIZES = 'm:402x874,d:1440x900'.split(',').map((s) => {
    const [name, dim] = s.split(':'); const [w, h] = dim.split('x').map(Number); return { name, w, h };
  });
  const browser = page.context().browser();
  const report = [];
  for (const size of SIZES) {
    const mobile = size.w < 900;
      // Un iPhone se déclare : sans agent utilisateur, WebKit rend la barre du Mac et la capture ment.
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1';
  const ctx = await browser.newContext({ viewport: { width: size.w, height: size.h }, deviceScaleFactor: 2, hasTouch: mobile, isMobile: mobile,
    ...(mobile ? { userAgent: UA } : {}) });
    const p = await ctx.newPage();
    const errors = [];
    p.on('pageerror', (e) => errors.push(String(e)));
    p.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
    // Un changement d’ancre garde la vue montée quand le chemin ne change pas : `/recherche` puis
    // `/recherche?q=…` montrait encore la recherche vide. On passe alors par l’accueil, sans recharger
    // la page (un rechargement par route interrompt l’enregistrement du lecteur et pollue la console).
    let prev = null;
    for (const route of ROUTES) {
      const path = route.split('?')[0];
      if (path === prev) { await p.goto(`${BASE}/?dev#/`); await p.waitForTimeout(300); }
      prev = path;
      await p.goto(`${BASE}/?dev#${route}`);
      await p.waitForTimeout(1300);
      const m = await p.evaluate(() => ({
        sw: document.documentElement.scrollWidth, iw: innerWidth,
        errors: [...document.querySelectorAll('.notice.error')].map((e) => e.textContent.trim()).slice(0, 2),
        wide: [...document.querySelectorAll('body *')].filter((e) => { const r = e.getBoundingClientRect(); return r.right > innerWidth + 1 && getComputedStyle(e).position !== 'fixed' && !e.closest('.rail') && !e.closest('.artist-rail') && !e.closest('.mixes') && !e.closest('.seg'); }).slice(0, 4).map((e) => e.className || e.tagName),
      }));
      const file = `${OUT}/${size.name}-${route.replace(/\W+/g, '_').replace(/^_|_$/g, '') || 'home'}.png`;
      await p.screenshot({ path: file });
      report.push({ size: size.name, route, overflow: m.sw > m.iw, sw: m.sw, iw: m.iw, notice: m.errors, wide: m.wide });
    }
    report.push({ size: size.name, jsErrors: errors.slice(0, 6) });
    await ctx.close();
  }
  return JSON.stringify(report);
}
