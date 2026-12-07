// Première peinture de la Bibliothèque, en 390 × 844 : le délai entre le début de la navigation
// et l’affichage réel de la première ligne de titre.
// playwright-cli -s=<session> run-code --filename=scripts/measure_first_paint.js
//
// run-code n’a ni process ni require : BASE, RUNS, CPU_RATES et OUT se règlent ici.
// Le serveur doit servir une bibliothèque de `scripts/qa_bench_library.py` (aucun fichier audio).
//
// Méthode : chaque passage recharge la page à neuf (`?dev&r=<n>` : service worker coupé, document
// non cacheté) dans un contexte iPhone (390 × 844, x2, tactile). Un script posé avant le premier
// octet surveille `.tracks .trow` à chaque image. L’image qui voit la ligne donne la borne basse
// (`seen`) ; l’image suivante ne peut s’exécuter qu’une fois celle-ci peinte, et donne l’instant
// retenu (`painted`, en ms depuis `performance.timeOrigin`). L’écart entre les deux est la
// granularité d’une image, 16,7 ms à 60 Hz : `painted` est donc une borne haute, jamais un idéal.
// `settled` note la fin de l’entrée de vue (opacité .4 → 1, 180 ms) : peint n’est pas encore stable.
async (page) => {
  const BASE = 'http://127.0.0.1:8805';
  const ROUTE = '/?dev&r=';
  const HASH = '#/bibliotheque';
  const RUNS = 5;                 // mesures retenues ; la navigation de chauffe (r=0) est écartée
  const CPU_RATES = [1, 4];       // 1 = Mac au repos ; 4 = profil ralenti, borne pessimiste pour l’iPhone
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/melos-paint/shots';
  const LABEL = 'bibliotheque';   // préfixe des captures : à changer avec le jeu de données mesuré
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1';

  // Posé avant le premier octet de la page : ni le marqueur ni les entrées de peinture ne peuvent
  // être manqués.
  const INIT = () => {
    const state = { seen: null, painted: null, settled: null, animations: 0, rows: 0, title: null, fcp: null, lcp: null };
    window.__melosPaint = state;
    try {
      new PerformanceObserver((list) => {
        for (const e of list.getEntries()) {
          if (e.name === 'first-contentful-paint' && state.fcp === null) state.fcp = e.startTime;
        }
      }).observe({ type: 'paint', buffered: true });
      new PerformanceObserver((list) => {
        const last = list.getEntries()[list.getEntries().length - 1];
        if (last) state.lcp = last.startTime;
      }).observe({ type: 'largest-contentful-paint', buffered: true });
    } catch (e) { /* navigateur sans ces entrées : le marqueur DOM suffit */ }
    const tick = () => {
      if (state.seen === null && document.querySelector('.tracks .trow')) {
        state.seen = performance.now();
        state.rows = document.querySelectorAll('.tracks .trow').length;
        const first = document.querySelector('.tracks .trow .t');
        state.title = first ? first.textContent : null;
        requestAnimationFrame(() => {
          state.painted = performance.now();
          // L’entrée de vue (`.view`, opacité .4 → 1, 180 ms) court encore à cet instant : on note
          // aussi quand elle finit, pour que « peint » et « stable » ne se confondent pas.
          const view = document.querySelector('.view');
          const anims = view ? view.getAnimations({ subtree: false }) : [];
          state.animations = anims.length;
          Promise.all(anims.map((a) => a.finished.catch(() => {}))).then(() => {
            state.settled = performance.now();
          });
        });
        return;
      }
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  };

  const median = (values) => {
    const sorted = [...values].sort((a, b) => a - b);
    const mid = sorted.length >> 1;
    return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
  };
  const round = (n) => (n === null || n === undefined ? null : Math.round(n * 10) / 10);

  const browser = page.context().browser();
  const series = [];
  for (const rate of CPU_RATES) {
    const ctx = await browser.newContext({
      viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true,
      userAgent: UA,
    });
    await ctx.addInitScript(INIT);
    const p = await ctx.newPage();
    if (rate !== 1) {
      // Le ralentissement processeur n’existe qu’en CDP ; sans lui, la série est abandonnée
      // plutôt que rendue à la vitesse du Mac sous une étiquette trompeuse.
      try {
        const cdp = await ctx.newCDPSession(p);
        await cdp.send('Emulation.setCPUThrottlingRate', { rate });
      } catch (err) {
        series.push({ cpu: rate, error: String(err) });
        await ctx.close();
        continue;
      }
    }
    const runs = [];
    for (let i = 0; i <= RUNS; i += 1) {
      await p.goto(`${BASE}${ROUTE}${rate}-${i}${HASH}`, { waitUntil: 'commit' });
      await p.waitForFunction(() => window.__melosPaint && window.__melosPaint.settled !== null,
        null, { timeout: 20000, polling: 100 });
      const m = await p.evaluate(() => {
        const nav = performance.getEntriesByType('navigation')[0] || {};
        const res = performance.getEntriesByType('resource');
        const api = res.find((r) => r.name.indexOf('/api/tracks?') >= 0) || null;
        const home = res.find((r) => r.name.indexOf('/api/home') >= 0) || null;
        return {
          seen: window.__melosPaint.seen,
          painted: window.__melosPaint.painted,
          settled: window.__melosPaint.settled,
          animations: window.__melosPaint.animations,
          rows: window.__melosPaint.rows,
          title: window.__melosPaint.title,
          fcp: window.__melosPaint.fcp,
          lcp: window.__melosPaint.lcp,
          responseEnd: nav.responseEnd || null,
          dcl: nav.domContentLoadedEventEnd || null,
          load: nav.loadEventEnd || null,
          docBytes: nav.transferSize || 0,
          resources: res.length,
          resourceBytes: res.reduce((n, r) => n + (r.transferSize || 0), 0),
          apiStart: api ? api.startTime : null,
          apiMs: api ? api.duration : null,
          homeMs: home ? home.duration : null,
          width: innerWidth,
          height: innerHeight,
          scrollWidth: document.documentElement.scrollWidth,
        };
      });
      runs.push({ run: i, cold: i === 0, ...m });
      if (i === 1) await p.screenshot({ path: `${OUT}/${LABEL}-${rate}x.png` });
    }
    const kept = runs.filter((r) => !r.cold).map((r) => r.painted);
    const seen = runs.filter((r) => !r.cold).map((r) => r.seen);
    const settled = runs.filter((r) => !r.cold).map((r) => r.settled);
    series.push({
      cpu: rate,
      runs: runs.map((r) => ({
        run: r.run, cold: r.cold, seen: round(r.seen), painted: round(r.painted), settled: round(r.settled),
        animations: r.animations, fcp: round(r.fcp),
        lcp: round(r.lcp), responseEnd: round(r.responseEnd), dcl: round(r.dcl), load: round(r.load),
        apiStart: round(r.apiStart), apiMs: round(r.apiMs), homeMs: round(r.homeMs),
        rows: r.rows, title: r.title, docBytes: r.docBytes, resources: r.resources,
        resourceBytes: r.resourceBytes,
        width: r.width, height: r.height, scrollWidth: r.scrollWidth,
      })),
      painted: { median: round(median(kept)), min: round(Math.min(...kept)), max: round(Math.max(...kept)) },
      seen: { median: round(median(seen)), min: round(Math.min(...seen)), max: round(Math.max(...seen)) },
      settled: { median: round(median(settled)), min: round(Math.min(...settled)), max: round(Math.max(...settled)) },
    });
    await ctx.close();
  }
  return JSON.stringify({ base: BASE, runs: RUNS, series }, null, 2);
}
