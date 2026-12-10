// Parcours réel : le balayage horizontal de la feuille du lecteur, au doigt.
// playwright-cli -s=balayage run-code --filename=scripts/qa_flow_swipe.js
//
// run-code n’a ni process ni require : BASE et OUT se règlent ici. Le serveur doit servir une
// bibliothèque de `scripts/qa_library.py` (album 1 : Atlas, Méridien, Boréal, Équateur).
//
// Les gestes sont de vrais événements tactiles, envoyés par CDP `Input.dispatchTouchEvent`
// (touchStart, douze touchMove, touchEnd) dans un contexte `hasTouch: true, isMobile: true` :
// aucun événement synthétique de page, donc ce que reçoit le code est ce que reçoit un doigt.
//
// Ce que le parcours prouve : le morceau change au relâchement et pas avant ; la gauche va au
// suivant, la droite au précédent ; un petit mouvement ne fait rien ; un geste parti du curseur
// de la piste déplace la lecture sans changer de morceau ; un geste vertical ferme toujours la
// feuille ; le glissement du curseur de la piste fonctionne toujours.
async (page) => {
  const BASE = 'http://127.0.0.1:8872';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/wave2/balayage/shots';
  const checks = [];
  const log = [];
  const check = (name, ok, got) => { checks.push({ name, ok, got }); };

  const browser = page.context().browser();
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true });
  const p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', (e) => errors.push(String(e)));
  const cdp = await ctx.newCDPSession(p);

  const read = () => p.evaluate(() => {
    const sheet = document.querySelector('.sheet-player');
    const a = document.getElementById('audio');
    const title = document.querySelector('.np-meta .t');
    return {
      open: !!sheet && sheet.classList.contains('open'),
      title: title ? title.textContent.trim() : null,
      hash: location.hash,
      t: a ? Math.round(a.currentTime * 10) / 10 : null,
      duration: a ? Math.round((a.duration || 0) * 10) / 10 : null,
      src: a && a.currentSrc ? a.currentSrc.replace(location.origin, '') : null,
    };
  });

  // Un point du cadre d’un élément, en fraction de sa largeur et de sa hauteur. Un cadre vide est
  // une erreur du parcours, pas un geste dans le vide : la barre du Mac cache son propre curseur.
  const at = async (sel, fx = 0.5, fy = 0.5) => {
    const r = await p.evaluate(([s, x, y]) => {
      const box = document.querySelector(s).getBoundingClientRect();
      return { x: box.left + box.width * x, y: box.top + box.height * y, left: box.left, w: box.width, h: box.height };
    }, [sel, fx, fy]);
    if (!r.w || !r.h) throw new Error(`cadre vide pour ${sel}`);
    return r;
  };

  // Le geste : posé, douze pas, relâché. `during` lit l’état juste avant le relâchement.
  const gesture = async (from, to, { steps = 12, sample = false } = {}) => {
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x: from.x, y: from.y, id: 1 }] });
    let during = null;
    for (let i = 1; i <= steps; i += 1) {
      const x = from.x + ((to.x - from.x) * i) / steps;
      const y = from.y + ((to.y - from.y) * i) / steps;
      await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x, y, id: 1 }] });
      await p.waitForTimeout(14);
      if (sample && i === steps - 2) during = await read();
    }
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    return during;
  };

  await p.goto(`${BASE}/?dev#/album/1`);
  await p.waitForSelector('.hero .play-btn', { timeout: 20000 });
  await p.waitForTimeout(600);
  const rows = await p.$$eval('.trow .t', (els) => els.map((e) => e.textContent.trim()));
  await p.click('.hero .play-btn');
  await p.waitForTimeout(1500);
  await p.click('.mini .tap');
  await p.waitForTimeout(600);
  const opened = await read();
  check('feuille ouverte', opened.open === true, opened);
  check('départ sur le premier titre', opened.title === 'Atlas', opened.title);
  log.push({ step: 'album', rows, opened });

  // 1. Vers la gauche, sur la pochette : le suivant, au relâchement.
  const art = await at('.sheet-player .np-art', 0.5, 0.5);
  const duringLeft = await gesture(art, { x: art.x - 150, y: art.y - 4 }, { sample: true });
  await p.waitForTimeout(900);
  const afterLeft = await read();
  check('pendant le geste, rien ne change', duringLeft && duringLeft.title === 'Atlas', duringLeft);
  check('balayage gauche → Méridien', afterLeft.title === 'Méridien', afterLeft);
  check('le flux a changé', afterLeft.src !== opened.src && /\/api\/stream\/2$/.test(afterLeft.src), afterLeft.src);
  check('la feuille reste ouverte', afterLeft.open === true, afterLeft.open);
  check('aucune navigation', afterLeft.hash === '#/album/1', afterLeft.hash);
  log.push({ step: 'gauche', during: duringLeft, after: afterLeft });

  // 2. Vers la droite, sur le titre : le précédent (le bouton Précédent relance sous 3 s).
  await p.evaluate(() => { document.getElementById('audio').currentTime = 0.4; });
  await p.waitForTimeout(120);
  const meta = await at('.sheet-player .np-meta', 0.5, 0.5);
  const duringRight = await gesture(meta, { x: meta.x + 150, y: meta.y }, { sample: true });
  await p.waitForTimeout(900);
  const afterRight = await read();
  check('pendant le geste, rien ne change (droite)', duringRight && duringRight.title === 'Méridien', duringRight);
  check('balayage droite → Atlas', afterRight.title === 'Atlas', afterRight);
  check('la feuille reste ouverte (droite)', afterRight.open === true, afterRight.open);
  log.push({ step: 'droite', during: duringRight, after: afterRight });

  // 3. Sous le seuil : 44 px ne changent rien.
  const small = await gesture(art, { x: art.x - 44, y: art.y });
  await p.waitForTimeout(500);
  const afterSmall = await read();
  check('44 px ne changent rien', afterSmall.title === 'Atlas', afterSmall);
  log.push({ step: 'petit', after: afterSmall });

  // 4. Parti du curseur de la piste : la lecture bouge, le morceau ne change pas.
  const seek = await at('.sheet-player .seek', 0.7, 0.5);
  const beforeSeekSwipe = await read();
  await gesture({ x: seek.x, y: seek.y }, { x: seek.x - 140, y: seek.y });
  await p.waitForTimeout(500);
  const afterSeekSwipe = await read();
  check('curseur : le morceau ne change pas', afterSeekSwipe.title === 'Atlas', afterSeekSwipe.title);
  const wantRatio = Math.max(0, Math.min(1, (seek.x - 140 - seek.left) / seek.w));
  check('curseur : la lecture a bougé', Math.abs(afterSeekSwipe.t - wantRatio * afterSeekSwipe.duration) < 2,
    [afterSeekSwipe.t, Math.round(wantRatio * afterSeekSwipe.duration * 10) / 10]);
  check('curseur : la feuille reste ouverte', afterSeekSwipe.open === true, afterSeekSwipe.open);
  log.push({ step: 'curseur-balayage', before: beforeSeekSwipe, after: afterSeekSwipe });

  // 5. Vers le bas, sur la pochette : la feuille se ferme (le geste d’avant, intact).
  const down = await at('.sheet-player .np-art', 0.5, 0.35);
  await gesture({ x: down.x, y: down.y }, { x: down.x + 2, y: down.y + 180 }, { steps: 10 });
  await p.waitForTimeout(700);
  const afterDown = await read();
  check('balayage bas → feuille fermée', afterDown.open === false, afterDown);
  log.push({ step: 'fermeture', after: afterDown });

  // 6. Le curseur de la piste, glissé de 20 % à 80 % : la position suit, le morceau non.
  await p.click('.mini .tap');
  await p.waitForTimeout(600);
  const beforeDrag = await read();
  const a20 = await at('.sheet-player .seek', 0.2, 0.5);
  const a80 = await at('.sheet-player .seek', 0.8, 0.5);
  await gesture({ x: a20.x, y: a20.y }, { x: a80.x, y: a80.y });
  await p.waitForTimeout(500);
  const afterDrag = await read();
  const want = afterDrag.duration * 0.8;
  check('curseur glissé : la position suit', Math.abs(afterDrag.t - want) < 2.5, [afterDrag.t, want]);
  check('curseur glissé : le morceau ne change pas', afterDrag.title === beforeDrag.title, [beforeDrag.title, afterDrag.title]);
  check('curseur glissé : la feuille reste ouverte', afterDrag.open === true, afterDrag.open);
  log.push({ step: 'curseur-glisse', before: beforeDrag, after: afterDrag, want });

  await p.screenshot({ path: `${OUT}/flow-swipe.png` });
  await ctx.close();
  const failed = checks.filter((c) => !c.ok);
  const out = { ok: !failed.length, checks, log, errors };
  if (failed.length) throw new Error('Parcours ROUGE — ' + JSON.stringify(out));
  return JSON.stringify(out);
}
