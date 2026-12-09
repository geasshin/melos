// G7 · captures de l’application avec les variantes posées au moment de la capture : rien n’est
// changé dans le code servi. Trois jeux :
//   - « bandes-0-… » : l’état actuel, pour comparer ;
//   - « bandes-1-… » et « bandes-2-… » : les deux traitements qui remplacent les bandes ;
//   - « logo-X-interface-… » : chaque logo à la place de la marque actuelle (barre latérale du Mac,
//     en-tête de l’accueil sur iPhone), bandes retirées selon le traitement 2.
//
// Prérequis : bibliothèque fictive (scripts/qa_library.py) sur un serveur d’essai, avec les
// playlists « Route de nuit » (12 titres, id 2), « Pour courir », « Dimanche matin » et « Vinyles à
// racheter » (vides, id 3 à 5), un mix d’artistes et quinze écoutes (voir docs/design-pass.md § G7).
// Les SVG des logos sont servis par un second serveur statique à la racine du dépôt.
//
//   playwright-cli -s=g7w open --browser=webkit about:blank     (depuis la racine du dépôt)
//   playwright-cli -s=g7w run-code --filename=docs/design/g7/captures.js
async (page) => {
  const BASE = 'http://127.0.0.1:8831';
  const SVG = 'http://127.0.0.1:8830/docs/design/g7/svg/';
  const OUT = 'docs/design/g7/captures';      // relatif au dossier où la session a été ouverte
  const ONLY = '';                            // '' pour tout ; « bandes », « depuis » ou « logos » pour un seul jeu
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1';
  const DEVICES = {
    iphone: { viewport: { width: 402, height: 874 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true, userAgent: UA },
    mac: { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 2 },
  };

  // ---------------------------------------------------------------- feuilles des variantes
  // Commun aux deux traitements : plus aucune bande, nulle part.
  const STRIP = `
    .band, .band-chip, .band-run { display: none !important; }
    .mark { background: none !important; border-radius: 0 !important; overflow: visible !important; }
    .mark i { display: none !important; }
    .mark img { width: 100%; height: 100%; display: block; }
    .mini, .bar, .sheet-player { --lead: var(--ink) !important; }   /* progression à la craie, sans encre de contexte */`;

  // Traitement 1 · « Teinte » : chaque collection garde sa couleur, en teinte mate et profonde (six
  // teintes, une par ancienne encre ; la craie y passe 4,5:1 en haut du dégradé, mesuré) ; une
  // pochette sans image devient une carte typographique, nom en haut, initiale en bas ; état vide
  // avec son pictogramme dans une tuile ; chargement en anneau ; « Depuis » en carré de teinte.
  const TONES = [['#ff5b3a', '#a8432f', '#6e2a1f'], ['#ffc83d', '#985a14', '#5a3410'], ['#3e63ff', '#3a4fb4', '#232f6e'],
    ['#2fd69a', '#1d755d', '#124537'], ['#ff4dae', '#9c3a72', '#5c2244'], ['#7fd3ff', '#2c6f94', '#1a4058']];
  const toneRules = TONES.map(([ink, top, bottom]) => `
    [style*="--lead: ${ink}"], [style*="--lead:${ink}"] { --g7-a: ${top}; --g7-b: ${bottom}; }`).join('');
  const T1 = STRIP + toneRules + `
    .cover.ph-box, .mixcard .jcard, .hero.mixhero .jcard, .g7-chip { background: linear-gradient(165deg, var(--g7-a), var(--g7-b)) !important; color: var(--ink) !important; }
    .cover .ph { padding: 10%; display: grid; align-content: space-between; }
    .cover .ph::before { content: attr(data-name); font: 800 clamp(9px, 8.5cqw, 22px)/1.05 var(--cond); letter-spacing: .05em; text-transform: uppercase;
      color: rgba(241, 240, 236, .9); display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
    .cover .ph b { color: rgba(241, 240, 236, .94) !important; font-size: clamp(16px, 50cqw, 140px); line-height: .76; }
    @container (max-width: 96px) { .cover .ph::before { display: none; } .cover .ph { align-content: end; } }
    .mixcard .covers .cover { box-shadow: 0 0 0 2px var(--g7-b) !important; }
    .jcard .k { opacity: 1 !important; color: var(--ink); }
    .hero ~ .empty .g7-ic { display: none; }   /* sous un en-tête, la pochette dit déjà de quoi il s’agit */
    .hero-tint { background: linear-gradient(to bottom, var(--g7-a, var(--raised)), transparent) !important; }
    .g7-ic { width: 56px; height: 56px; border-radius: 16px; display: grid; place-items: center; background: var(--raised); color: var(--ink); }
    .g7-ic svg { width: 26px; height: 26px; }
    .g7-spin { width: 22px; height: 22px; border-radius: 50%; border: 2px solid var(--line-2); border-top-color: var(--ink); animation: g7spin .9s linear infinite; }
    @keyframes g7spin { to { transform: rotate(360deg); } }
    .g7-chip { width: 18px; height: 18px; border-radius: 5px; display: inline-grid; place-items: center; flex: none;
      font: 900 11px/1 var(--cond); text-transform: uppercase; }`;

  // Traitement 2 · « Graphite » : aucune couleur fabriquée. Les images portent la couleur : la jaquette
  // d’un mix est faite de ses pochettes ; une pochette sans image est une surface graphite avec le
  // pictogramme de son genre ; l’état vide porte un pictogramme au trait, sans cadre ; le chargement
  // dessine la page qui arrive ; « Depuis » est du texte. Dans les deux traitements, la progression
  // de lecture passe à la craie (règle commune ci-dessus).
  const T2 = STRIP + `
    .cover.ph-box { background: linear-gradient(160deg, #2a2b30, #1b1c20) !important; }
    .cover.ph-box .ph b { display: none; }
    .cover.ph-box .ph::after { content: ""; position: absolute; inset: 0; margin: auto; width: 34%; height: 34%; background: #8b8c94;
      -webkit-mask: var(--g7-glyph) center / contain no-repeat; mask: var(--g7-glyph) center / contain no-repeat; }
    .cover.ph-box { --g7-glyph: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='black' stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M9 18V5l12-2v13'/%3E%3Ccircle cx='6' cy='18' r='3'/%3E%3Ccircle cx='18' cy='16' r='3'/%3E%3C/svg%3E"); }
    .mixcard .jcard, .hero.mixhero .jcard { background: #1b1c20 !important; color: var(--ink) !important; }
    .g7-mos { position: absolute; inset: 0; display: grid; grid-template-columns: 1fr 1fr; grid-template-rows: 1fr 1fr; z-index: 0; }
    .g7-mos img { width: 100%; height: 100%; object-fit: cover; min-width: 0; min-height: 0; }
    .g7-mos::after { content: ""; position: absolute; inset: 0; background: linear-gradient(to top, rgba(10, 10, 12, .88) 0%, rgba(10, 10, 12, .55) 38%, rgba(10, 10, 12, 0) 68%); }
    .jcard:has(.g7-mos) { display: flex; flex-direction: column; justify-content: flex-end; }
    .jcard > :not(.g7-mos) { position: relative; z-index: 1; }
    .jcard .n, .jcard .k { text-shadow: 0 1px 10px rgba(0, 0, 0, .5); }
    .jcard .k { opacity: 1 !important; }
    .mixcard .covers { display: none !important; }
    .hero-tint { display: none !important; }
    .g7-ic { color: var(--ink-3); margin-bottom: var(--s-2); }
    .g7-ic svg { width: 40px; height: 40px; stroke-width: 1.5; display: block; }
    .hero ~ .empty .g7-ic { display: none; }
    .g7-skel { display: grid; gap: 14px; width: min(100%, 720px); }
    .g7-skel > div { display: grid; grid-template-columns: 44px 1fr; gap: 12px; align-items: center; }
    .g7-skel i { display: block; border-radius: 6px; background: linear-gradient(90deg, var(--surface) 0%, var(--raised) 50%, var(--surface) 100%); background-size: 200% 100%; }
    .g7-skel i:first-child { width: 44px; height: 44px; }
    .g7-skel span { display: grid; gap: 7px; }
    .g7-skel span i { height: 10px; } .g7-skel span i + i { width: 55%; height: 8px; }
    .loader:has(.g7-skel) > span { display: none; }`;

  const ICONS = {
    list: '<path d="M3 6h12M3 12h12M3 18h8"/><path d="M17 18V8l4-1"/><circle cx="15" cy="18" r="2"/>',
    download: '<path d="M12 4v11"/><path d="m7 10 5 5 5-5"/><path d="M5 20h14"/>',
    queue: '<path d="M4 6h16M4 12h16M4 18h10"/>',
    radar: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.5"/><path d="M12 12 18 6"/>',
    note: '<path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>',
  };

  // ---------------------------------------------------------------- injection dans la page
  // Posée avant le chargement ; un observateur la rejoue après chaque rendu de Preact, sans doublon.
  const injector = ({ variant, logo, svg, icons }) => {
    const svgIcon = (name) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name]}</svg>`;
    let mixCovers = null;
    const m = location.hash.match(/^#\/mix\/(\d+)/);
    if (m && variant === '2') fetch(`/api/mixes/${m[1]}`).then((r) => r.json()).then((d) => { mixCovers = (d.mix && d.mix.covers) || []; run(); });
    const nameOf = (el) => {
      const pick = (s) => { const n = el.closest(s.split('|')[0]); return n && n.querySelector(s.split('|')[1]); };
      const n = pick('.tile|.t') || pick('.hero|h1') || pick('.qitem|.t') || pick('.trow|.t') || pick('.li|.t');
      return (n && n.textContent.trim()) || '';
    };
    function run() {
      if (logo) document.querySelectorAll('.wordmark .mark').forEach((mk) => {
        if (mk.dataset.g7 === logo) return; mk.dataset.g7 = logo; mk.innerHTML = `<img src="${svg}logo-${logo}-tuile.svg" alt="">`;
      });
      if (variant === '0') return;
      document.querySelectorAll('.cover.ph-box .ph').forEach((ph) => { if (!ph.dataset.name) ph.dataset.name = nameOf(ph); });
      if (variant === '1' || variant === '2') {
        document.querySelectorAll('.empty').forEach((e) => {
          if (e.querySelector('.g7-ic')) return;
          const t = (e.querySelector('h2') || {}).textContent || '';
          const name = /playlist/i.test(t) ? 'list' : /télécharg/i.test(t) ? 'download' : /file/i.test(t) ? 'queue' : /neuf|radar/i.test(t) ? 'radar' : 'note';
          const ic = document.createElement('div'); ic.className = 'g7-ic'; ic.innerHTML = svgIcon(name); e.prepend(ic);
        });
      }
      if (variant === '1') {
        document.querySelectorAll('.loader').forEach((l) => {
          if (l.querySelector('.g7-spin')) return; const s = document.createElement('div'); s.className = 'g7-spin'; l.prepend(s);
        });
        document.querySelectorAll('.band-chip').forEach((c) => {
          if (c.previousElementSibling && c.previousElementSibling.classList.contains('g7-chip')) return;
          const name = (c.nextElementSibling && c.nextElementSibling.textContent.trim()) || '?';
          const chip = document.createElement('span'); chip.className = 'g7-chip'; chip.setAttribute('style', c.getAttribute('style') || '');
          chip.textContent = name.charAt(0); c.before(chip);
        });
      }
      if (variant === '2') {
        document.querySelectorAll('.jcard').forEach((j) => {
          if (j.querySelector('.g7-mos')) return;
          const card = j.closest('.mixcard');
          const srcs = card ? [...card.querySelectorAll('.covers img')].map((i) => i.src) : (mixCovers || []);
          if (!srcs.length) return;
          const four = [0, 1, 2, 3].map((i) => srcs[i % srcs.length]);
          const mos = document.createElement('div'); mos.className = 'g7-mos';
          mos.innerHTML = four.map((s) => `<img src="${s}" alt="">`).join(''); j.prepend(mos);
        });
        document.querySelectorAll('.loader').forEach((l) => {
          if (l.querySelector('.g7-skel')) return;
          const s = document.createElement('div'); s.className = 'g7-skel';
          s.innerHTML = '<div><i></i><span><i></i><i></i></span></div>'.repeat(6); l.prepend(s);
        });
      }
    }
    let queued = false;
    const schedule = () => { if (queued) return; queued = true; requestAnimationFrame(() => { queued = false; run(); }); };
    document.addEventListener('DOMContentLoaded', () => { run(); new MutationObserver(schedule).observe(document.body, { childList: true, subtree: true }); });
  };

  const api = async (method, path, body) => {
    const r = await page.request.fetch(BASE + path, { method, headers: { 'Content-Type': 'application/json', Origin: BASE }, data: body ? JSON.stringify(body) : undefined });
    return r.ok();
  };
  const clearPlayer = () => api('PUT', '/api/player', { queue: [], index: 0, position: 0, playing: false });

  const logoShot = (file) => file.startsWith('logo-');
  const browser = page.context().browser();
  const done = [];
  // shot : une capture. route, variante (0, 1, 2), logo (A, B, C ou null), options.
  async function shot(device, file, route, variant, logo, opts = {}) {
    try { await shot1(device, file, route, variant, logo, opts); } catch (e) { done.push(`${file} ÉCHEC ${String(e.message).split('\n')[0]}`); }
  }
  async function shot1(device, file, route, variant, logo, opts) {
    // Les écrans du Mac des comparaisons se lisent réduits : 1x suffit et allège le dépôt. Les
    // captures de logo gardent le 2x, la marque y est petite.
    const ctx = await browser.newContext({ ...DEVICES[device], ...(device === 'mac' && !logoShot(file) ? { deviceScaleFactor: 1 } : {}) });
    const css = { 0: '', 1: T1, 2: T2 }[variant] + (logo && variant === '0' ? STRIP.split('\n').filter((l) => /mark/.test(l)).join('\n') : '');
    await ctx.addInitScript((c) => { document.addEventListener('DOMContentLoaded', () => { const s = document.createElement('style'); s.id = 'g7'; s.textContent = c; document.head.append(s); }); }, css);
    await ctx.addInitScript(injector, { variant, logo, svg: SVG, icons: ICONS });
    if (opts.panel) await ctx.addInitScript((k) => localStorage.setItem('melos-panel', k), opts.panel);
    const p = await ctx.newPage();
    if (opts.hang) await p.route(opts.hang, () => { /* jamais servie : la page reste sur son chargement */ });
    await p.goto(`${BASE}/?dev#${route}`);
    await p.waitForSelector(opts.wait || '.view', { timeout: 10000 });
    await p.waitForTimeout(opts.hang ? 900 : 1200);
    await p.evaluate(() => document.getAnimations().forEach((a) => { if (!/spin|run/.test(a.animationName || '')) { try { a.finish(); } catch (e) {} } }));
    await p.waitForTimeout(250);
    const check = await p.evaluate(() => ({ sw: document.documentElement.scrollWidth, iw: innerWidth, bands: [...document.querySelectorAll('.band, .band-chip, .band-run')].filter((e) => e.getClientRects().length && getComputedStyle(e).display !== 'none').length }));
    const path = `${OUT}/${file}.jpg`;
    await p.screenshot({ path, type: 'jpeg', quality: 78, clip: opts.clip });
    done.push(`${file} débordement=${check.sw > check.iw} bandes_visibles=${check.bands}`);
    await ctx.close();
  }

  const SCREENS = [
    // nom, route, appareils, options
    ['accueil', '/', ['iphone', 'mac'], {}],
    ['playlists', '/bibliotheque/playlists', ['iphone', 'mac'], {}],
    ['playlist-vide', '/playlist/3', ['iphone', 'mac'], {}],
    ['playlist', '/playlist/2', ['iphone', 'mac'], {}],
    ['mix', '/mix/1', ['iphone', 'mac'], {}],
    ['telechargements', '/telechargements', ['iphone', 'mac'], {}],
    ['chargement', '/playlist/2', ['iphone', 'mac'], { hang: '**/api/playlists/2', wait: '.loader' }],
  ];

  if (ONLY === '' || ONLY === 'bandes') {
    await clearPlayer();
    for (const v of ['0', '1', '2']) {
      const logo = v === '0' ? null : 'A';
      for (const [name, route, devices, opts] of SCREENS) {
        for (const d of devices) await shot(d, `bandes-${v}-${name}-${d}`, route, v, logo, opts);
      }
    }
  }
  if (ONLY === '' || ONLY === 'bandes' || ONLY === 'depuis') {
    // « Depuis » : la file du panneau, sur Mac, pendant la lecture de « Route de nuit ».
    // L’état est reposé avant chaque capture : une page qui se ferme publie le sien en partant.
    for (const v of ['0', '1', '2']) {
      await page.waitForTimeout(1500);
      await api('PUT', '/api/player', { queue: [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12], index: 2, position: 61, playing: false,
        context: { type: 'playlist', id: 2, name: 'Route de nuit' } });
      await shot('mac', `bandes-${v}-depuis-mac`, '/bibliotheque/playlists', v, v === '0' ? null : 'A', { panel: 'queue', wait: '.panel-from' });
    }
    await clearPlayer();
  }

  if (ONLY === '' || ONLY === 'logos') {
    for (const k of ['A', 'B', 'C']) {
      await shot('mac', `logo-${k}-interface-mac`, '/', '2', k, {});
      await shot('mac', `logo-${k}-barre-laterale-mac`, '/', '2', k, { clip: { x: 0, y: 0, width: 520, height: 300 } });
      await shot('iphone', `logo-${k}-interface-iphone`, '/', '2', k, {});
    }
  }
  return done.join('\n');
}
