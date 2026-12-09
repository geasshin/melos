// Masquer un titre depuis son album : la ligne s’éteint, le cœur devient barré, l’album le saute,
// et le geste se défait. Le serveur (mix, découverte) est tenu par tests/test_mute.py.
async (page) => {
  const BASE = 'http://127.0.0.1:8871';
  const OUT = '/tmp/mute-shots';
  const log = [];
  const assert = (ok, message) => { if (!ok) throw new Error(message); };

  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto(`${BASE}/?dev#/album/1`);
  await page.reload();
  await page.waitForSelector('.trow', { timeout: 15000 });
  await page.waitForTimeout(400);

  const row = () => page.evaluate(() => {
    const r = document.querySelector('.trow');
    const b = r.querySelector('.icon-btn.heart');
    return {
      muted: r.classList.contains('muted'),
      label: b ? b.getAttribute('aria-label') : null,
      iconPaths: b ? b.querySelectorAll('path').length : 0,
      title: r.querySelector('.t').textContent,
      opacity: getComputedStyle(r.querySelector('.t')).opacity,
    };
  });

  const before = await row();
  assert(!before.muted, 'la ligne doit commencer normale');
  assert(before.iconPaths === 1, `un cœur simple attendu, ${before.iconPaths} tracés`);

  // Masquer par le menu de la ligne, comme au clic droit.
  await page.click('.trow .icon-btn.more');
  await page.waitForTimeout(250);
  const clicked = await page.evaluate(() => {
    const item = [...document.querySelectorAll('button')].find((b) => /Masquer ce titre/.test(b.textContent || ''));
    if (!item) return false;
    item.click();
    return true;
  });
  assert(clicked, 'l’entrée « Masquer ce titre » doit exister dans le menu');
  await page.waitForTimeout(600);

  const after = await row();
  assert(after.muted, 'la ligne doit être masquée');
  assert(/Ne plus masquer/.test(after.label || ''), `libellé attendu « Ne plus masquer », reçu ${after.label}`);
  assert(after.iconPaths === 2, `cœur barré attendu (2 tracés), ${after.iconPaths}`);
  assert(Number(after.opacity) < 0.7, `la ligne doit s’éteindre, opacité ${after.opacity}`);
  log.push({ step: 'masquer', before, after });

  await page.screenshot({ path: `${OUT}/album-masque.png`, clip: { x: 0, y: 0, width: 1280, height: 620 } });

  // Lancer l’album : le titre masqué est sauté.
  await page.click('.play-btn');
  await page.waitForTimeout(1200);
  const playing = await page.evaluate(() => {
    const r = document.querySelector('.trow.playing');
    return r ? { title: r.querySelector('.t').textContent, muted: r.classList.contains('muted') } : null;
  });
  assert(playing, 'la lecture doit démarrer');
  assert(!playing.muted, `l’album ne doit pas commencer sur un titre masqué (${playing.title})`);
  log.push({ step: 'lecture', playing });

  // Le geste se défait par le cœur barré.
  await page.evaluate(() => document.querySelector('.trow .icon-btn.heart.muted').click());
  await page.waitForTimeout(700);
  const restored = await row();
  assert(!restored.muted, 'le titre doit être remis dans les propositions');
  assert(restored.iconPaths === 1, `le cœur simple doit revenir, ${restored.iconPaths} tracés`);
  log.push({ step: 'remettre', restored });

  return { ok: true, log };
}
