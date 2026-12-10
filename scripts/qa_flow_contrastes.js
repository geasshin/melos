// Parcours des fines du lot `fines-b` (M6, M7), à 402 × 718, iPhone déclaré.
//
//   1. M6 : la cible utile de « Vérifier à nouveau » (page Fichiers) est mesurée sur la zone
//      invisible de 44 px du bouton. Le parcours sonde chaque pixel de cette zone avec
//      `elementFromPoint` : un pixel couvert par une barre fixe ne compte pas. Rend la largeur et
//      la hauteur utiles (pixels atteignables) et échoue sous 44.
//   2. M7 : les couleurs calculées du bord de la case à cocher de Fichiers et des deux pastilles
//      de Réglages › Musique, contre le fond effectif de la page ; calcule le rapport WCAG et
//      échoue sous 3:1. Pour « Libre », la pastille garde le fond de la jauge (c’est un carré
//      vide) : c’est son filet qui porte le repère et qui est mesuré.
//
// La bibliothèque de QA doit porter un morceau introuvable (un fichier importé déplacé hors de
// son dossier) : sans lui, la page Fichiers ne dessine pas de case à cocher et le parcours le dit.
//
// Captures : ETAT = 'apres' les écrit dans docs/captures/audit/ ; 'avant' ou 'mutation' les met
// dans le scratch, pour ne pas écraser la preuve du lot.
// playwright-cli -s=fines-b run-code --filename=scripts/qa_flow_contrastes.js
async (page) => {
  const BASE = 'http://127.0.0.1:8886';
  const ETAT = 'apres';
  const DOCS = '/Users/aurelientrouble/Documents/Hermes/melos-wt/fines/docs/captures/audit';
  const SCRATCH = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/wave2/fines-b/shots';
  const OUT = ETAT === 'apres' ? DOCS : SCRATCH;
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1';
  const browser = page.context().browser();
  const ctx = await browser.newContext({ viewport: { width: 402, height: 718 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true, userAgent: UA });
  const p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', (e) => errors.push(String(e)));
  p.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });
  const checks = [];
  const check = (ok, name, detail) => checks.push({ ok: !!ok, name, detail });

  // ---------------------------------------------------------------- couleurs et WCAG
  const channel = (c) => { c /= 255; return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4; };
  const parse = (value) => {
    const m = String(value).match(/rgba?\(([^)]+)\)/);
    if (!m) return null;
    const [r, g, b, a] = m[1].split(',').map((x) => Number(x.trim()));
    return { r, g, b, a: a === undefined ? 1 : a };
  };
  const luminance = ({ r, g, b }) => 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
  const contrast = (fg, bg) => {
    const a = luminance(fg), b = luminance(bg);
    return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
  };
  const round2 = (n) => Math.round(n * 100) / 100;

  // ---------------------------------------------------------------- lecture dans la page
  const readMarkers = () => p.evaluate(() => {
    // Le fond effectif : le premier ancêtre qui peint une couleur opaque (la page, ici).
    const effectiveBg = (el) => {
      for (let e = el; e && e !== document.documentElement; e = e.parentElement) {
        const c = getComputedStyle(e).backgroundColor;
        const m = c.match(/rgba?\(([^)]+)\)/);
        if (m && (m[1].split(',').length < 4 || Number(m[1].split(',')[3]) > 0)) return c;
      }
      return getComputedStyle(document.documentElement).backgroundColor;
    };
    const pick = (sel, prop) => {
      const el = document.querySelector(sel);
      if (!el) return null;
      const cs = getComputedStyle(el);
      const r = el.getBoundingClientRect();
      return {
        couleur: cs[prop], fond: effectiveBg(el), taille: { largeur: r.width, hauteur: r.height },
        epaisseur: prop === 'borderTopColor' ? cs.borderTopWidth : null,
      };
    };
    return {
      page: effectiveBg(document.body),
      check: pick('.frow-pick .check', 'borderTopColor'),
      rest: pick('.legend i.rest', 'backgroundColor'),
      free: pick('.legend i.free', 'borderTopColor'),
      freeFond: (() => { const el = document.querySelector('.legend i.free'); return el && getComputedStyle(el).backgroundColor; })(),
      meterRest: (() => { const el = document.querySelector('.meter i.rest'); return el && getComputedStyle(el).backgroundColor; })(),
    };
  });

  // ---------------------------------------------------------------- M6 : cible utile
  const measureTarget = () => p.evaluate(() => {
    const b = document.querySelector('.topbar .icon-btn[aria-label="Vérifier à nouveau"]');
    if (!b) return null;
    const r = b.getBoundingClientRect();
    const before = getComputedStyle(b, '::before');
    const pw = parseFloat(before.width) || 0;
    const ph = parseFloat(before.height) || 0;
    // La zone invisible est centrée sur le bouton : c’est elle que le doigt atteint.
    const box = {
      left: r.left - (pw - r.width) / 2, right: r.right + (pw - r.width) / 2,
      top: r.top - (ph - r.height) / 2, bottom: r.bottom + (ph - r.height) / 2,
    };
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    const couverts = [];
    for (let y = Math.ceil(box.top); y <= Math.floor(box.bottom); y += 1) {
      for (let x = Math.ceil(box.left); x <= Math.floor(box.right); x += 1) {
        const el = document.elementFromPoint(x, y);
        if (el && (el === b || b.contains(el))) {
          minX = Math.min(minX, x); maxX = Math.max(maxX, x);
          minY = Math.min(minY, y); maxY = Math.max(maxY, y);
        } else if (couverts.length < 3) {
          couverts.push({ x, y, dessus: el ? el.tagName + '.' + String(el.className).slice(0, 30) : null });
        }
      }
    }
    return {
      bouton: { x: r.x, y: r.y, largeur: r.width, hauteur: r.height },
      zone: { largeur: pw, hauteur: ph, top: box.top, bottom: box.bottom },
      utile: maxX >= minX ? { gauche: minX, droite: maxX, haut: minY, bas: maxY, largeur: maxX - minX + 1, hauteur: maxY - minY + 1 } : null,
      couverts,
    };
  });

  try {
    // ---------------------------------------------------------------- M6, page Fichiers
    await p.goto(`${BASE}/?dev#/fichiers`);
    await p.waitForTimeout(1400);
    const target = await measureTarget();
    check(target && target.utile && target.utile.largeur >= 44 && target.utile.hauteur >= 44,
      'M6 · « Vérifier à nouveau » atteint 44 × 44 utiles',
      target ? { utile: target.utile, zone: target.zone, bouton: target.bouton, couverts: target.couverts } : 'bouton absent');
    await p.screenshot({ path: `${OUT}/m6-fichiers-${ETAT}.png` });

    // ---------------------------------------------------------------- M7, case de Fichiers
    const files = await readMarkers();
    const F = parse(files.check && files.check.couleur);
    const FB = parse(files.page);
    const checkRatio = F && FB ? contrast(F, FB) : 0;
    const checkWidth = files.check ? parseFloat(files.check.epaisseur || '0') : 0;
    check(files.check && checkWidth >= 1 && checkRatio >= 3, 'M7 · case à cocher de Fichiers ≥ 3:1',
      files.check
        ? { couleur: files.check.couleur, fond: files.page, epaisseur: files.check.epaisseur, ratio: round2(checkRatio) }
        : 'case absente : la bibliothèque de QA n’a pas de morceau introuvable');

    // ---------------------------------------------------------------- M7, légende de Musique
    await p.goto(`${BASE}/?dev#/reglages?s=musique`);
    await p.waitForTimeout(1400);
    const settings = await readMarkers();
    const R = parse(settings.rest && settings.rest.couleur);
    const freeWidth = settings.free ? parseFloat(settings.free.epaisseur || '0') : 0;
    // « Libre » est un carré vide : sans filet, le repère retombe sur le fond de la jauge.
    const freeInk = freeWidth >= 1 ? settings.free.couleur : settings.freeFond;
    const FR = parse(freeInk);
    const SB = parse(settings.page);
    const restRatio = R && SB ? contrast(R, SB) : 0;
    const freeRatio = FR && SB ? contrast(FR, SB) : 0;
    check(settings.rest && restRatio >= 3, 'M7 · pastille « Autres fichiers » ≥ 3:1',
      { couleur: settings.rest && settings.rest.couleur, fond: settings.page, ratio: round2(restRatio) });
    check(settings.free && freeRatio >= 3, 'M7 · pastille « Libre » ≥ 3:1 (son filet)',
      { couleur: freeInk, fond: settings.page, epaisseur: settings.free && settings.free.epaisseur, ratio: round2(freeRatio), remplissage: settings.freeFond });
    if (files.check && settings.rest && settings.free) {
      check(files.check.couleur === settings.rest.couleur && settings.rest.couleur === settings.free.couleur,
        'M7 · les trois repères sortent du même jeton', { check: files.check.couleur, rest: settings.rest.couleur, free: settings.free.couleur });
    }
    if (settings.meterRest && settings.rest) {
      check(settings.meterRest === settings.rest.couleur,
        'M7 · la part « Autres fichiers » de la jauge garde la teinte de sa pastille', { jauge: settings.meterRest, pastille: settings.rest.couleur });
    }
    await p.screenshot({ path: `${OUT}/m7-musique-${ETAT}.png` });
    const disk = await p.$('.li.col');
    if (disk) await disk.screenshot({ path: `${OUT}/m7-legende-${ETAT}.png` });

    check(errors.length === 0, 'aucune erreur JavaScript', errors.slice(0, 4));
    return JSON.stringify({
      etat: ETAT, failed: checks.filter((c) => !c.ok).length, checks,
      ratios: { check: round2(checkRatio), rest: round2(restRatio), free: round2(freeRatio) },
      utile: target && target.utile,
    }, null, 1);
  } finally {
    await ctx.close();
  }
}
