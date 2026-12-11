// La ligne d’un album en cours de lecture : une seule icône, pas de cadre bleu après un clic suivi
// de la barre espace, et le focus clavier conservé.
//
// Défaut relevé par Aurélien le 11 décembre 2026 : sur une tracklist d’album, le titre en cours
// affichait deux icônes pause empilées (l’icône fixe de la ligne et le bouton de survol, tous deux
// visibles), et la barre espace dessinait un cadre bleu autour de toute la rangée.
//
// Serveur de QA sur 8766, bibliothèque de scripts/qa_library.py importée, un album d’au moins deux
// titres. playwright-cli -s=row open about:blank --browser=webkit, puis run-code --filename.
async (page) => {
  const BASE = 'http://127.0.0.1:8766';
  const checks = [];
  const check = (name, ok, detail = '') => { checks.push({ name, ok: !!ok, detail: ok ? '' : String(detail) }); return !!ok; };
  const errors = [];
  page.on('pageerror', (e) => { if (!/due to access control checks/.test(String(e))) errors.push(String(e)); });
  page.on('console', (m) => { if (m.type() === 'error' && !/due to access control checks/.test(m.text())) errors.push(m.text()); });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`${BASE}/?dev#/`);
  const albums = await page.evaluate(async (b) => (await (await fetch(`${b}/api/albums`)).json()).items, BASE);
  const album = albums.find((a) => (a.track_count || 0) >= 2) || albums[0];
  await page.goto(`${BASE}/?dev#/album/${album.id}`);
  await page.waitForSelector('.trow', { timeout: 8000 });

  // 1. Clic souris : la ligne joue, une seule icône, pas de cadre.
  await page.click('.trow');
  await page.waitForTimeout(900);
  const clicked = await page.evaluate(() => {
    const row = document.querySelector('.trow.playing');
    return { icons: row.querySelectorAll('.idx svg').length,
             outline: getComputedStyle(row).outlineStyle,
             focus: document.activeElement.tagName,
             paused: document.querySelector('audio').paused };
  });
  check('Clic : une seule icône dans la ligne', clicked.icons === 1, `${clicked.icons} icônes`);
  check('Clic : le titre joue', clicked.paused === false, JSON.stringify(clicked));
  check('Clic : aucun cadre autour de la ligne', clicked.outline === 'none', clicked.outline);
  check('Clic : la ligne ne garde pas le focus', clicked.focus === 'BODY', clicked.focus);

  // 2. Survol de la ligne en cours : toujours une seule icône.
  await page.hover('.trow.playing');
  await page.waitForTimeout(250);
  const hovered = await page.evaluate(() => document.querySelector('.trow.playing').querySelectorAll('.idx svg').length);
  check('Survol : une seule icône dans la ligne', hovered === 1, `${hovered} icônes`);

  // 3. Barre espace : pause puis reprise, sans cadre.
  await page.keyboard.press('Space');
  await page.waitForTimeout(500);
  const paused = await page.evaluate(() => ({
    paused: document.querySelector('audio').paused,
    outline: getComputedStyle(document.querySelector('.trow.playing')).outlineStyle,
    focus: document.activeElement.tagName,
  }));
  check('Espace : le titre se met en pause', paused.paused === true, JSON.stringify(paused));
  check('Espace : aucun cadre bleu', paused.outline === 'none', paused.outline);
  await page.keyboard.press('Space');
  await page.waitForTimeout(500);
  const resumed = await page.evaluate(() => document.querySelector('audio').paused);
  check('Espace : le titre reprend', resumed === false, String(resumed));

  // 4. Le focus clavier reste visible : sans lui, on ne saurait plus où l’on est au clavier.
  const keyboard = await page.evaluate(() => {
    const row = document.querySelector('.trow');
    row.focus();
    return { outline: getComputedStyle(row).outlineStyle, width: getComputedStyle(row).outlineWidth };
  });
  check('Clavier : le focus reste visible', keyboard.outline === 'solid' && keyboard.width === '2px', JSON.stringify(keyboard));

  check('Aucune erreur JavaScript', errors.length === 0, errors.join(' | '));
  return { album: album.id, checks, errors };
}
