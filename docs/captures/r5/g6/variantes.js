// G6 : trois directions pour les pages larges, appliquées au moment de la capture (rien dans le code servi).
// playwright-cli -s=r5 run-code --filename=g6.js
async (page) => {
  const BASE = 'http://127.0.0.1:8870';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/r5/g6';
  const ROUTES = ['/artiste/1', '/album/5', '/playlist/2', '/mix/1'];
  const SIZES = [[1280, 800], [1440, 900], [1920, 1080]];

  // A. Colonne commune : en-tête, sections et listes dans une même colonne de 1 200 px au plus,
  //    centrée dans la place que laisse la barre latérale. Les lignes finissent au bord de l’en-tête.
  const A = `
    @media (min-width: 900px) {
      .main { max-width: none; }
      .view { max-width: 1200px; margin-inline: auto; }
    }`;

  // B. Bandeau : la colonne de A, et un fond pleine largeur fabriqué avec l’image de la page
  //    (photo d’artiste, pochette, mosaïque ; l’encre pour un mix), agrandie, floutée, assombrie
  //    vers le fond. Le nom passe en très grand sur le bandeau.
  const B = A + `
    @media (min-width: 900px) {
      .hero { isolation: isolate; padding-top: 72px; padding-bottom: 40px; }
      .hero h1 { font-size: clamp(64px, 6.4vw, 120px); }
      .hero .meta { color: var(--ink); }
      .hero .cover, .hero.mixhero .jcard { box-shadow: 0 30px 80px rgba(0, 0, 0, .6); }
      .g6-clip { position: absolute; overflow: hidden; z-index: -1; pointer-events: none; }
      .g6-band { position: absolute; inset: -160px; background: var(--g6-img) center / cover no-repeat, var(--g6-ink, var(--raised));
        filter: blur(56px) saturate(1.35) brightness(.62); }
      .g6-clip::after { content: ""; position: absolute; inset: 0;
        background: linear-gradient(to bottom, rgba(15, 16, 18, .15) 0%, rgba(15, 16, 18, .35) 55%, var(--bg) 100%); }
      .hero-tint { display: none; }
    }`;

  // C. Deux colonnes : à partir de 1 440 px, l’en-tête devient une colonne fixe de 300 px à gauche
  //    (image, nom, détails, commandes) qui reste en place ; la liste remplit la droite.
  const C = `
    @media (min-width: 1400px) {
      .main { max-width: none; }
      .view:has(> .hero) { display: grid; grid-template-columns: 300px minmax(0, 1fr); column-gap: 56px;
        padding: 0 var(--gutter); align-items: start; max-width: 1560px; }
      .view:has(> .hero) > .hero { grid-column: 1; grid-row: 1 / span 40; position: sticky; top: 40px;
        grid-template-columns: 1fr; align-items: start; gap: var(--s-8); padding: 0; }
      .view:has(> .hero) > .hero .cover, .view:has(> .hero) > .hero.mixhero .jcard, .view:has(> .hero) > .hero .artwork { width: 300px; }
      .view:has(> .hero) > .hero h1 { font-size: 52px; }
      .view:has(> .hero) > .hero .actions { flex-wrap: wrap; }
      .view:has(> .hero) > :not(.hero) { grid-column: 2; min-width: 0; }
      .view:has(> .hero) .section { padding-inline: 0; }
      .view:has(> .hero) .section-head.pad { padding-inline: 0; }
      .view:has(> .hero) > .tracks .trow, .view:has(> .hero) .section .trow { margin-inline: 0; }
      .view:has(> .hero) > .list { margin-inline: 0; }
      .hero-tint { display: none; }
    }`;

  const VARIANTS = { actuel: '', A, B, C };
  const browser = page.context().browser();
  const report = [];
  for (const [w, h] of SIZES) {
    const ctx = await browser.newContext({ viewport: { width: w, height: h }, deviceScaleFactor: 1 });
    const p = await ctx.newPage();
    for (const [name, css] of Object.entries(VARIANTS)) {
      for (const route of ROUTES) {
        await p.goto(`${BASE}/?dev&g6=${name}#${route}`);
        await p.waitForSelector('.hero', { timeout: 8000 });
        await p.waitForTimeout(700);
        if (css) await p.addStyleTag({ content: css });
        if (name === 'B') {
          await p.evaluate(() => {
            const hero = document.querySelector('.hero'); const view = hero.closest('.view'); const main = document.querySelector('.main');
            const img = hero.querySelector('img');
            const ink = getComputedStyle(hero).getPropertyValue('--lead').trim();
            const clip = document.createElement('div'); clip.className = 'g6-clip';
            const band = document.createElement('div'); band.className = 'g6-band';
            if (img) band.style.setProperty('--g6-img', `url("${img.currentSrc || img.src}")`);
            if (ink) band.style.setProperty('--g6-ink', ink);
            clip.appendChild(band); hero.prepend(clip);
            const place = () => {
              const m = main.getBoundingClientRect(); const hr = hero.getBoundingClientRect();
              clip.style.left = (m.left - hr.left) + 'px'; clip.style.width = m.width + 'px';
              clip.style.top = (-hr.top - scrollY) + 'px'; clip.style.height = (hr.height + hr.top + scrollY) + 'px';
            };
            place();
          });
        }
        await p.evaluate(() => document.getAnimations().forEach((a) => { try { a.finish(); } catch (e) {} }));
        await p.waitForTimeout(300);
        const m = await p.evaluate(() => {
          const R = (e) => { if (!e) return null; const b = e.getBoundingClientRect(); return [Math.round(b.left), Math.round(b.right)]; };
          const hero = document.querySelector('.hero');
          const row = document.querySelector('.trow');
          const blocks = [...hero.querySelectorAll('.cover, .jcard, .artwork, h1, .meta, .actions')].map((e) => R(e)[1]);
          return { sw: document.documentElement.scrollWidth, iw: innerWidth, hero: R(hero), heroContentRight: Math.max(...blocks), row: R(row) };
        });
        const file = `${OUT}/${name}-${w}-${route.replace(/\W+/g, '_').replace(/^_|_$/g, '')}.png`;
        await p.screenshot({ path: file });
        report.push({ name, w, route, ...m });
      }
    }
    await ctx.close();
  }
  return JSON.stringify(report);
}
