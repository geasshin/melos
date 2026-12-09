// Masquer un titre (décision du 9 décembre 2026, option B) : la ligne s’éteint et le cœur devient barré
// dans l’album comme dans la bibliothèque ; « Lire » et « Lecture aléatoire » le sautent ; un clic sur
// une ligne masquée la joue ; le geste se défait. La règle de la file est tenue par
// tests/test_muted_queue.py, le serveur (mix, découverte) par tests/test_mute.py.
async (page) => {
  const BASE = 'http://127.0.0.1:8871';
  const OUT = '/tmp/mute-shots';
  const log = [];
  const assert = (ok, message) => { if (!ok) throw new Error(message); };
  const mute = (id, muted) => page.evaluate(async ([id, muted]) => {
    await fetch(`/api/tracks/${id}/mute`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ muted }) });
  }, [id, muted]);
  // La file lue dans le lecteur lui-même : le module déjà chargé par l’app est la même instance.
  // (Le stockage local s’écrit en différé et peut rendre un état ancien.)
  const queue = async () => {
    await page.waitForTimeout(300);
    return page.evaluate(async () => {
      const { playerStore } = await import('/js/player.js');
      const s = playerStore.get();
      return { ids: s.queue.map((t) => t.id), current: (s.queue[s.index] || {}).id };
    });
  };
  const openAlbum = async () => {
    await page.goto(`${BASE}/?dev#/album/1`);
    await page.reload();
    await page.waitForSelector('.trow', { timeout: 15000 });
    await page.waitForTimeout(400);
  };
  const row = (n) => page.evaluate((n) => {
    const r = document.querySelectorAll('.tracks .trow')[n];
    const b = r.querySelector('.icon-btn.heart');
    return {
      muted: r.classList.contains('is-muted'),
      label: b ? b.getAttribute('aria-label') : null,
      iconPaths: b ? b.querySelectorAll('path').length : 0,
      title: r.querySelector('.t').textContent,
      opacity: getComputedStyle(r.querySelector('.t')).opacity,
      color: getComputedStyle(r.querySelector('.t')).color,
    };
  }, n);

  await page.setViewportSize({ width: 1280, height: 900 });
  await openAlbum();
  await mute(1, false); await mute(3, false);
  await openAlbum();
  // Départ propre : un lecteur restauré d’un passage précédent sur cet album ferait reprendre
  // « Lire » au lieu de relancer l’album, et l’aléatoire resterait allumé.
  await page.evaluate(async () => {
    const { playerStore } = await import('/js/player.js');
    playerStore.set({ queue: [], original: null, index: -1, context: null, shuffle: false });
  });

  const before = await row(0);
  assert(!before.muted, 'la ligne doit commencer normale');
  assert(before.iconPaths === 1, `un cœur simple attendu, ${before.iconPaths} tracés`);

  // 1. Masquer par le menu de la ligne, comme au clic droit.
  await page.click('.tracks .trow .icon-btn.more');
  await page.waitForTimeout(250);
  const clicked = await page.evaluate(() => {
    const item = [...document.querySelectorAll('button')].find((b) => /Masquer ce titre/.test(b.textContent || ''));
    if (!item) return false;
    item.click();
    return true;
  });
  assert(clicked, 'l’entrée « Masquer ce titre » doit exister dans le menu');
  await page.waitForTimeout(600);
  const after = await row(0);
  assert(after.muted, 'la ligne doit être masquée');
  assert(/Ne plus masquer/.test(after.label || ''), `libellé attendu « Ne plus masquer », reçu ${after.label}`);
  assert(after.iconPaths === 2, `cœur barré attendu (2 tracés), ${after.iconPaths}`);
  // Le titre s’éteint par l’encre (ink-3, contraste mesuré par tests/test_contrast.py), pas par une
  // opacité posée sur l’encre : deux réglages empilés le rendaient plus pâle qu’un titre absent.
  assert(after.color !== before.color, `le titre masqué doit changer d’encre : ${after.color}`);
  assert(after.color === 'rgb(133, 134, 142)', `encre attendue ink-3, reçue ${after.color}`);
  assert(after.opacity === '1', `aucune opacité sur le titre, ${after.opacity}`);
  log.push({ step: 'masquer', after });
  await page.screenshot({ path: `${OUT}/album-masque.png`, clip: { x: 0, y: 0, width: 1280, height: 620 } });

  // 2. « Lire l’album » saute le titre masqué.
  await page.click('.play-btn');
  const played = await queue();
  assert(played && !played.ids.includes(1), `« Lire » ne doit pas mettre le titre masqué en file : ${JSON.stringify(played)}`);
  assert(played.current === 2, `l’album doit commencer au titre 2, pas au ${played.current}`);
  log.push({ step: 'lire', played });

  // 3. Le bouton « Lecture aléatoire » de l’en-tête aussi (il passait encore le titre masqué en 0.4.11).
  await page.evaluate(() => document.querySelector('[aria-label="Lecture aléatoire"]').click());
  const shuffled = await queue();
  assert(shuffled && !shuffled.ids.includes(1), `l’aléatoire ne doit pas mettre le titre masqué en file : ${JSON.stringify(shuffled)}`);
  log.push({ step: 'aleatoire', shuffled });

  // 4. Un clic sur une ligne masquée au milieu la joue, et la file garde les autres titres non masqués.
  await mute(3, true);
  await openAlbum();
  await page.evaluate(() => document.querySelectorAll('.tracks .trow')[2].click());
  const chosen = await queue();
  assert(chosen && chosen.current === 3, `la ligne masquée cliquée doit jouer : ${JSON.stringify(chosen)}`);
  assert(!chosen.ids.includes(1), `les autres titres masqués restent sautés : ${JSON.stringify(chosen)}`);
  assert([2, 4].every((id) => chosen.ids.includes(id)), `les titres non masqués restent en file : ${JSON.stringify(chosen)}`);
  log.push({ step: 'clic-masque', chosen });

  // 5. Ailleurs (la bibliothèque), le titre masqué s’éteint et porte le cœur barré.
  await page.goto(`${BASE}/?dev#/bibliotheque`);
  await page.waitForSelector('.trow', { timeout: 15000 });
  await page.waitForTimeout(500);
  const elsewhere = await page.evaluate(() => {
    const r = document.querySelector('.trow[data-track="1"]');
    if (!r) return null;
    return { muted: r.classList.contains('is-muted'), mark: !!r.querySelector('.s .heart.is-muted'),
             color: getComputedStyle(r.querySelector('.t')).color };
  });
  assert(elsewhere, 'le titre masqué doit rester visible dans la bibliothèque');
  assert(elsewhere.muted && elsewhere.mark, `la bibliothèque doit montrer l’état masqué : ${JSON.stringify(elsewhere)}`);
  log.push({ step: 'bibliotheque', elsewhere });
  await page.screenshot({ path: `${OUT}/bibliotheque-masque.png`, clip: { x: 0, y: 0, width: 1280, height: 620 } });

  // 6. Le geste se défait par le cœur barré de l’album.
  await mute(3, false);
  await openAlbum();
  await page.evaluate(() => document.querySelector('.tracks .trow .icon-btn.heart.is-muted').click());
  await page.waitForTimeout(700);
  const restored = await row(0);
  assert(!restored.muted, 'le titre doit être remis dans les propositions');
  assert(restored.iconPaths === 1, `le cœur simple doit revenir, ${restored.iconPaths} tracés`);
  log.push({ step: 'remettre', restored });

  return { ok: true, log };
}
