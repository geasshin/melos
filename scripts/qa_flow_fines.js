// Parcours fines (M4, M5) : deux textes à 402 × 718, mesurés et non jugés à l’œil.
//
//   1. Le titre d’une ligne de Bibliothèque s’autorise deux lignes. Le parcours renomme un titre
//      en une phrase de 62 caractères (PATCH /api/tracks, la base seule, le fichier n’est pas
//      touché), mesure scrollWidth/clientWidth et le pourcentage caché de chaque ligne, puis rend
//      le titre à son état d’origine.
//   2. Le titre de la barre de navigation loge ses accents : scrollHeight doit égaler clientHeight
//      sur les cinq routes, dont Fichiers, Réglages › Musique et Téléchargements.
//
//   402 × 718, iPhone déclaré (sans agent utilisateur, WebKit rend la barre du Mac).
//   playwright-cli -s=fines-a run-code --filename=scripts/qa_flow_fines.js
//   ETAT = 'apres' écrit les captures dans docs/captures/audit/ ; 'avant' ou 'mutation' les met
//   dans le scratch, pour ne pas écraser la preuve du lot.
async (page) => {
  const BASE = 'http://127.0.0.1:8885';
  const ETAT = 'apres';
  const DOCS = '/Users/aurelientrouble/Documents/Hermes/melos-wt/fines/docs/captures/audit';
  const SCRATCH = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/wave2/fines-a/shots';
  const OUT = ETAT === 'apres' ? DOCS : SCRATCH;
  const PROBE = 'Ce soir, le dernier métro file sous la pluie et sans un bruit.'; // 62 caractères, 408 px
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1';
  const ROUTES = [
    ['bibliotheque', '/bibliotheque'],
    ['album', '/album/1'],
    ['fichiers', '/fichiers'],
    ['reglages-musique', '/reglages?s=musique'],
    ['telechargements', '/telechargements'],
  ];
  const browser = page.context().browser();
  const ctx = await browser.newContext({ viewport: { width: 402, height: 718 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true, userAgent: UA });
  const p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', (e) => errors.push(String(e)));
  p.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  const api = (path, opts) => p.evaluate(async ([path, opts]) => (await fetch(path, opts)).json(), [path, opts || {}]);
  const checks = [];
  const check = (ok, name, detail) => checks.push({ ok, name, detail });
  const shot = async (name) => {
    await p.screenshot({ path: `${OUT}/fines-${name}-${ETAT}.png` });
  };
  const rowsAt = () => p.evaluate(() => [...document.querySelectorAll('.trow')].map((r) => {
    const t = r.querySelector('.txt .t');
    if (!t) return null;
    const cs = getComputedStyle(t);
    const lh = parseFloat(cs.lineHeight) || 0;
    const rr = r.getBoundingClientRect();
    const art = r.querySelector('.art, .cover');
    const ar = art && art.getBoundingClientRect();
    return {
      titre: t.textContent,
      chars: t.textContent.length,
      largeur: t.clientWidth,
      requise: t.scrollWidth,
      cache: t.scrollWidth ? Math.round(Math.max(0, 1 - t.clientWidth / t.scrollWidth) * 1000) / 10 : 0,
      boite: t.clientHeight,
      contenu: t.scrollHeight,
      lignes: lh ? Math.round(t.clientHeight / lh) : null,
      interligne: cs.lineHeight,
      blanc: cs.whiteSpace,
      clamp: cs.webkitLineClamp,
      ligne: Math.round(rr.height),
      pochette: art ? { haut: Math.round(ar.top - rr.top), bas: Math.round(rr.bottom - ar.bottom) } : null,
    };
  }).filter(Boolean));
  const navAt = () => p.evaluate(() => {
    const bar = document.querySelector('.navbar');
    const t = document.querySelector('.navbar .nav-title');
    if (!bar || !t) return null;
    const cs = getComputedStyle(t);
    const br = bar.getBoundingClientRect();
    const back = document.querySelector('.navbar .nav-back');
    return {
      titre: t.textContent,
      boite: t.clientHeight,
      contenu: t.scrollHeight,
      debord: t.scrollHeight - t.clientHeight,
      interligne: cs.lineHeight,
      police: cs.fontSize,
      barre: Math.round(br.height * 100) / 100,
      retourHaut: back ? Math.round(back.getBoundingClientRect().top * 100) / 100 : null,
      titreHaut: (() => { const h = document.querySelector('#main .view h1'); return h ? Math.round(h.getBoundingClientRect().top * 100) / 100 : null; })(),
    };
  });

  let renamed = null;
  try {
    // ---------------------------------------------------------------- état de départ
    await p.goto(`${BASE}/?dev#/bibliotheque`);
    await p.waitForSelector('.trow');
    await p.waitForTimeout(900);
    const tracks = await api('/api/tracks?sort=title&limit=50');
    const target = tracks.items.find((t) => t.title !== PROBE);
    if (!target) {
      check(false, 'fixture', 'aucun titre à renommer : la bibliothèque est vide ou ne porte que la phrase de sonde');
    } else {
      const res = await api(`/api/tracks/${target.id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title: PROBE }) });
      renamed = { id: target.id, avant: target.title, apres: res.track && res.track.title };
      check(res.track && res.track.title === PROBE, 'sonde renommée', renamed);
      ROUTES[1][1] = target.album_id ? `/album/${target.album_id}` : '/bibliotheque';
      // Un changement de titre ne recharge pas la vue déjà montée : on repart de la page.
      await p.reload();
      await p.waitForTimeout(900);
    }

    // ---------------------------------------------------------------- les cinq routes
    const report = {};
    for (const [name, route] of ROUTES) {
      await p.goto(`${BASE}/?dev#${route}`);
      await p.waitForTimeout(1400);
      const rows = await rowsAt();
      const nav = await navAt();
      report[name] = { route, lignes: rows, nav };

      const pire = rows.reduce((a, b) => (b.cache > (a ? a.cache : -1) ? b : a), null);
      check(!rows.length || (pire && pire.cache <= 0.1), `${name} · aucun titre coupé en largeur`,
        pire ? { pire: pire.titre, cache: pire.cache, largeur: pire.largeur, requise: pire.requise } : { lignes: 0 });
      const sonde = rows.find((r) => r.titre === PROBE);
      if (sonde) {
        // Largeur que la phrase demanderait sur une seule ligne : c’est elle qui dit combien de
        // lignes il lui faut dans la boîte réelle (220 px en Bibliothèque, 196 px sur un album).
        const naturelle = await p.evaluate((texte) => {
          const t = [...document.querySelectorAll('.trow .txt .t')].find((e) => e.textContent === texte);
          if (!t) return null;
          const clone = t.cloneNode(true);
          clone.style.cssText = 'position:absolute;visibility:hidden;white-space:nowrap;display:block;width:auto';
          t.parentElement.appendChild(clone);
          const w = clone.getBoundingClientRect().width;
          clone.remove();
          return Math.round(w * 10) / 10;
        }, PROBE);
        const besoin = naturelle ? Math.ceil(naturelle / sonde.largeur) : null;
        const entiere = besoin > 2 || sonde.contenu <= sonde.boite;
        check(sonde.lignes === Math.min(2, besoin) && entiere, `${name} · la sonde prend deux lignes, entière si elle tient`,
          { chars: sonde.chars, naturelle, besoin, lignes: sonde.lignes, boite: sonde.boite, contenu: sonde.contenu, cache: sonde.cache });
        check(sonde.pochette === null || Math.abs(sonde.pochette.haut - sonde.pochette.bas) <= 1, `${name} · la pochette reste centrée`,
          { ligne: sonde.ligne, pochette: sonde.pochette });
        await p.evaluate((texte) => {
          const t = [...document.querySelectorAll('.trow .txt .t')].find((e) => e.textContent === texte);
          if (t) t.closest('.trow').scrollIntoView({ block: 'center', behavior: 'instant' });
        }, PROBE);
        await p.waitForTimeout(250);
      }
      await shot(name);
      if (nav) {
        check(nav.contenu === nav.boite, `${name} · le titre de la barre loge ses accents`,
          { titre: nav.titre, boite: nav.boite, contenu: nav.contenu, interligne: nav.interligne });
        check(nav.barre === 52, `${name} · la barre garde 52 px`, { barre: nav.barre, retourHaut: nav.retourHaut, titreHaut: nav.titreHaut });
        // Le titre ne devient visible qu’une fois le h1 passé sous la barre : une page courte ne
        // défile pas (Téléchargements vide), on lui donne de la hauteur le temps de la photo, et
        // on descend juste ce qu’il faut pour que le h1 de la page (sous la pochette d’un album)
        // soit passé.
        await p.evaluate(() => {
          const h = document.querySelector('#main .view h1');
          document.body.style.minHeight = '2000px';
          const top = h ? h.getBoundingClientRect().top + window.scrollY : 0;
          window.scrollTo(0, Math.round(top) + 80);
        });
        await p.waitForTimeout(450);
        await p.locator('.navbar').screenshot({ path: `${OUT}/fines-barre-${name}-${ETAT}.png` });
        await p.evaluate(() => { document.body.style.minHeight = ''; window.scrollTo(0, 0); });
      }
    }
    const ok = checks.every((c) => c.ok) && errors.length === 0;
    return JSON.stringify({ etat: ETAT, ok, checks, routes: report, sonde: renamed, errors }, null, 1);
  } finally {
    // Le titre rendu, même si une mesure a échoué : la bibliothèque de QA reste réutilisable.
    if (renamed) {
      await p.goto(`${BASE}/?dev#/bibliotheque`).catch(() => {});
      await p.waitForTimeout(400);
      await api(`/api/tracks/${renamed.id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ title: renamed.avant }) }).catch(() => {});
    }
    await ctx.close();
  }
}
