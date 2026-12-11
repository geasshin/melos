// L’écoute d’une version avant de la choisir (11 décembre 2026).
//
// Un refus de cohérence ouvre un choix de trois versions, chacune écoutable. Le parcours vérifie la
// phrase qui explique le refus, les trois lignes, l’écoute et la pause d’une version, sans réseau :
// le fichier de la première est préparé par `qa_seed_preview.py`.
//
// Serveur de QA sur 8766, bibliothèque de scripts/qa_library.py importée, puis
// `.venv/bin/python scripts/qa_seed_preview.py <scratch>/data <scratch>/music`.
async (page) => {
  const BASE = 'http://127.0.0.1:8766';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/melos-qa-dl/shots';
  const checks = [];
  const check = (name, ok, detail = '') => { checks.push({ name, ok: !!ok, detail: ok ? '' : String(detail) }); return !!ok; };
  const errors = [];
  page.on('pageerror', (e) => { if (!/due to access control checks/.test(String(e))) errors.push(String(e)); });
  page.on('console', (m) => { if (m.type() === 'error' && !/due to access control checks/.test(m.text())) errors.push(m.text()); });

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`${BASE}/?dev#/telechargements`);
  await page.waitForSelector('.choices', { timeout: 8000 });
  await page.waitForTimeout(300);

  const block = await page.evaluate(() => {
    const box = document.querySelector('.choices');
    return {
      hint: (box.querySelector('.hint') || {}).textContent || '',
      rows: box.querySelectorAll('.choice').length,
      buttons: box.querySelectorAll('.choice-play').length,
      keep: Array.from(box.querySelectorAll('button')).filter((b) => b.textContent.trim() === 'Garder').length,
      overflow: document.documentElement.scrollWidth - window.innerWidth,
    };
  });
  check('La phrase dit pourquoi aucune version ne colle', /Aucune version ne correspond à la durée attendue/.test(block.hint), block.hint);
  check('Trois versions proposées', block.rows === 3, String(block.rows));
  check('Chacune a son bouton d’écoute', block.buttons === 3, String(block.buttons));
  check('Chacune a son bouton « Garder »', block.keep === 3, String(block.keep));
  check('Aucun débordement', block.overflow <= 0, String(block.overflow));
  await page.screenshot({ path: `${OUT}/preview-1440.png`, fullPage: true });

  // Écoute de la première version, puis pause.
  await page.locator('.choices .choice .choice-play').first().click();
  await page.waitForFunction(() => document.querySelector('.choice-play.playing'), { timeout: 10000 });
  const playing = await page.evaluate(() => ({
    cls: document.querySelector('.choice-play').className,
    icon: document.querySelector('.choice-play .state svg') ? 'svg' : '',
  }));
  check('Le premier appui prépare et joue la version', /playing/.test(playing.cls), JSON.stringify(playing));
  await page.waitForTimeout(900);
  await page.locator('.choices .choice .choice-play').first().click();
  await page.waitForTimeout(300);
  const paused = await page.evaluate(() => document.querySelector('.choice-play').className);
  check('Le second appui met l’écoute en pause', /paused/.test(paused), paused);

  // Le choix reste à un clic : le bouton « Garder » est là, actif, et l’écoute ne le déclenche pas.
  const keepEnabled = await page.evaluate(() => Array.from(document.querySelectorAll('.choice'))
    .every((row) => !row.querySelector('button.btn').disabled));
  check('« Garder » reste disponible pendant l’écoute', keepEnabled === true, String(keepEnabled));

  check('Aucune erreur JavaScript', errors.length === 0, errors.join(' | '));
  return { checks, errors };
}
