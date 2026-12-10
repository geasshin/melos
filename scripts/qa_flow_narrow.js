// Parcours « textes coupés à 402 px » : une rangée de la Corbeille (titre et sous-titre) et le nom
// d'une version dans le choix d'un téléchargement.
//
// Préparation (serveur d'essai sur 8880, base de QA sous wave2/audit-a) :
//   1. bibliothèque fictive : `<python> scripts/qa_library.py <scratch>/import`, puis
//      POST /api/library/import {path} ;
//   2. une ligne de Corbeille au dernier jour : « Ligne de flottaison », removed_at à 30 jours ;
//   3. un téléchargement en attente de choix (status 'choice') avec deux candidates, dont
//      « Pigalle 2h — reprise au piano par un inconnu très bavard ».
// Le parcours garnit lui-même la Corbeille par l'API : « Sous la pluie fine » aimé puis retiré.
//
//   playwright-cli -s=audit-a open "http://127.0.0.1:8880/?dev"
//   playwright-cli -s=audit-a run-code --filename=scripts/qa_flow_narrow.js
//
// TAG ne change que le nom des captures (avant / apres / mutation).
async (page) => {
  const TAG = 'apres';
  const BASE = 'http://127.0.0.1:8880';
  const OUT = '/Users/aurelientrouble/Documents/Hermes/melos-wt/audit/docs/captures/audit';
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.0 Mobile/15E148 Safari/604.1';

  const browser = page.context().browser();
  const ctx = await browser.newContext({ viewport: { width: 402, height: 718 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true, userAgent: UA });
  const p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', (e) => errors.push(String(e)));
  const log = [];
  const fail = [];
  const check = (name, ok, detail) => { log.push({ check: name, ok: !!ok, detail }); if (!ok) fail.push(name); };
  const api = (path, opts) => p.evaluate(async ([path, opts]) => {
    const r = await fetch(path, opts || {});
    return { status: r.status, body: await r.json() };
  }, [path, opts || {}]);
  const post = (path, body) => api(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });

  // 1. Garnir la Corbeille par l'API : un titre aimé puis retiré.
  await p.goto(`${BASE}/?dev`);
  const all = (await api('/api/tracks')).body.items;
  const target = all.find((t) => t.title === 'Sous la pluie fine');
  if (!target) throw new Error('« Sous la pluie fine » absente de la bibliothèque de QA');
  for (const liked of [true, false]) {
    const r = await post(`/api/tracks/${target.id}/like`, { liked });
    if (r.status !== 200) throw new Error(`like ${liked} : HTTP ${r.status}`);
  }
  const trashApi = (await api('/api/trash')).body;
  const fresh = trashApi.items.find((t) => t.id === target.id);
  check('le titre retiré entre dans la Corbeille', !!fresh && fresh.days_left === 30, { id: target.id, days_left: fresh && fresh.days_left });
  const lastDay = trashApi.items.find((t) => t.days_left === 0);
  check('une ligne au dernier jour est présente', !!lastDay, lastDay && { title: lastDay.title, days_left: lastDay.days_left });

  // Part du texte réellement cachée : ellipse (largeur) ou lignes coupées (hauteur).
  const MEASURE = `(el) => {
    const r = el.getBoundingClientRect();
    const sw = el.scrollWidth, cw = el.clientWidth, sh = el.scrollHeight, ch = el.clientHeight;
    const h = sw > 0 ? (sw - cw) / sw : 0;
    const v = sh > 0 ? (sh - ch) / sh : 0;
    return { text: el.textContent.trim(), sw, cw, sh, ch,
      hidden: Math.max(0, h, v), hHidden: Math.max(0, h), vHidden: Math.max(0, v),
      left: Math.round(r.left), right: Math.round(r.right), width: Math.round(r.width), height: Math.round(r.height) };
  }`;

  // 2. La Corbeille, à 402 × 718.
  await p.goto(`${BASE}/?dev#/corbeille`);
  await p.waitForSelector('.trash-row .t', { timeout: 10000 });
  await p.waitForTimeout(250);
  const trashRows = await p.evaluate((src) => {
    const measure = eval(src);
    return [...document.querySelectorAll('.trash-row')].map((row) => ({
      title: measure(row.querySelector('.t')),
      sub: measure(row.querySelector('.s')),
      deadline: row.querySelector('.trash-left').textContent.trim(),
      button: (() => { const b = row.querySelector('.trash-recover'); const r = b.getBoundingClientRect();
        const pseudo = getComputedStyle(b, '::before');
        return { width: Math.round(r.width), height: Math.round(r.height),
          targetW: Math.round(parseFloat(pseudo.width) || 0), targetH: Math.round(parseFloat(pseudo.height) || 0),
          label: b.getAttribute('aria-label') }; })(),
    }));
  }, MEASURE);
  await p.screenshot({ path: `${OUT}/corbeille-402-${TAG}.png` });
  for (const row of trashRows) {
    check(`Corbeille, titre lisible : ${row.title.text}`, row.title.hidden === 0 && row.title.right <= 402 && row.title.left >= 0, row.title);
    check(`Corbeille, sous-titre lisible : ${row.sub.text}`, row.sub.hidden === 0 && row.sub.right <= 402 && row.sub.left >= 0, row.sub);
    check(`Corbeille, échéance visible : ${row.deadline}`, row.deadline.length > 0 && row.button.label, { deadline: row.deadline, button: row.button });
    check(`Corbeille, cible tactile de « Récupérer » ≥ 44 × 44 : ${row.deadline}`, row.button.targetW >= 44 && row.button.targetH >= 44, row.button);
  }

  // « Récupérer » reste utilisable : un clic ramène le titre dans la bibliothèque.
  const before = (await api('/api/trash')).body.count;
  await p.click(`.trash-row:has-text("Sous la pluie fine") .trash-recover`);
  await p.waitForTimeout(600);
  const after = (await api('/api/trash')).body.count;
  check('le bouton « Récupérer » fonctionne à 402 px', after === before - 1, { before, after });
  await p.waitForFunction(() => !document.querySelector('.toast'), null, { timeout: 6000 }).catch(() => {});

  // 3. Le choix d'une version, à 402 × 718.
  await p.goto(`${BASE}/?dev#/telechargements`);
  await p.waitForSelector('.choices .choice .t', { timeout: 10000 });
  await p.waitForTimeout(250);
  const choices = await p.evaluate((src) => {
    const measure = eval(src);
    return [...document.querySelectorAll('.choice .t')].map((el) => measure(el));
  }, MEASURE);
  const choiceCount = await p.$$eval('.choice', (els) => els.length);
  check('deux candidates dans la file de choix', choiceCount === 2, { choiceCount });
  await p.screenshot({ path: `${OUT}/choix-version-402-${TAG}.png` });
  for (const c of choices) {
    check(`Choix d'une version, titre lisible : ${c.text}`, c.hidden === 0 && c.right <= 402 && c.left >= 0, c);
    check(`Choix d'une version, deux lignes au plus : ${c.text}`, c.height <= 36, { height: c.height, lines: Math.round(c.height / 17.5) });
  }

  // Aucune erreur JavaScript, aucun débordement horizontal de la page.
  const doc = await p.evaluate(() => ({ scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth,
    coarse: matchMedia('(pointer: coarse)').matches }));
  check('aucune erreur JavaScript', errors.length === 0, errors);
  check('la page ne déborde pas horizontalement', doc.scrollWidth <= doc.innerWidth, doc);
  check('le doigt est bien émulé (pointer: coarse)', doc.coarse, doc);

  await ctx.close();
  return JSON.stringify({ tag: TAG, ok: fail.length === 0, fail, log, errors }, null, 1);
}
