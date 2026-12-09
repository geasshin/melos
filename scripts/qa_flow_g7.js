// Parcours réel de G7 : la pochette d’une playlist est la mosaïque de ses premiers albums (quatre, trois
// avec une case de surface, deux en moitiés, un seul, aucun : la pochette de remplacement), partout où elle
// s’affiche ; la jaquette d’un mix porte son dessin ; aucune bande ne reste à l’écran.
//
// Banc : serveur d’essai sur la bibliothèque fictive (`scripts/qa_library.py`), puis cinq playlists de 4, 3,
// 2, 1 et 0 album créées par l’API, un titre par appel (le parcours les crée lui-même et les supprime).
//
//   playwright-cli -s=<s> run-code --filename=scripts/qa_flow_g7.js
async (page) => {
  const BASE = 'http://127.0.0.1:8870';
  const assert = (ok, message) => { if (!ok) throw new Error(message); };
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(BASE + '/?dev#/reglages');
  await page.waitForTimeout(600);
  const call = (method, path, body) => page.evaluate(async ([m, u, b]) => {
    const r = await fetch(u, { method: m, headers: { 'Content-Type': 'application/json' }, body: b ? JSON.stringify(b) : undefined });
    return r.status === 204 ? {} : r.json();
  }, [method, path, body]);

  const tracks = (await call('GET', '/api/tracks?limit=200')).items;
  const albums = Object.values(tracks.reduce((acc, t) => { (acc[t.album_id] ||= []).push(t.id); return acc; }, {}));
  assert(albums.length >= 4, `il faut quatre albums, la bibliothèque en a ${albums.length}`);
  const plans = { 4: albums.slice(0, 4).map((a) => a[0]), 3: albums.slice(0, 3).map((a) => a[0]), 2: albums.slice(0, 2).map((a) => a[0]), 1: [albums[0][0]], 0: [] };
  const made = {};
  for (const [n, ids] of Object.entries(plans)) {
    const pid = (await call('POST', '/api/playlists', { name: `G7 ${n}` })).playlist.id;
    for (const id of ids) await call('POST', `/api/playlists/${pid}/tracks`, { track_ids: [id] });
    made[n] = pid;
  }
  const want = { 4: 'mosaic n4 img=4 vide=0', 3: 'mosaic n4+short img=3 vide=1', 2: 'mosaic n2 img=2 vide=0', 1: 'seule img=1', 0: 'remplacement' };
  const log = [];
  try {
    await page.goto(BASE + '/?dev#/bibliotheque/playlists');
    await page.reload();
    await page.waitForTimeout(1200);
    const seen = await page.evaluate((made) => {
      const desc = (c) => !c ? 'absente' : c.classList.contains('mosaic') ? `mosaic ${[...c.classList].filter((k) => /^n\d|short/.test(k)).join('+')} img=${c.querySelectorAll('img').length} vide=${c.querySelectorAll(':scope > i').length}` : c.classList.contains('ph-box') ? 'remplacement' : `seule img=${c.querySelectorAll('img').length}`;
      const out = {};
      for (const [n, pid] of Object.entries(made)) {
        out[n] = {
          barre: desc(document.querySelector(`.sidebar a[href="#/playlist/${pid}"] .cover`)),
          grille: desc(document.querySelector(`#main .tile[href="#/playlist/${pid}"] .cover`)),
        };
      }
      return { out, bands: document.querySelectorAll('.band, .band-chip, .band-run').length };
    }, made);
    for (const n of Object.keys(want)) {
      assert(seen.out[n].barre === want[n], `${n} album(s), barre latérale : « ${seen.out[n].barre} », attendu « ${want[n]} »`);
      assert(seen.out[n].grille === want[n], `${n} album(s), bibliothèque : « ${seen.out[n].grille} », attendu « ${want[n]} »`);
    }
    assert(seen.bands === 0, `${seen.bands} bande(s) dans la bibliothèque`);
    log.push(seen.out);
    for (const n of ['3', '0']) {
      await page.goto(BASE + `/?dev#/playlist/${made[n]}`);
      await page.waitForTimeout(700);
      const hero = await page.evaluate(() => ({ cls: document.querySelector('.pl-hero .cover')?.className || '', bands: document.querySelectorAll('.band').length }));
      assert(n === '3' ? /mosaic n4 short/.test(hero.cls) : /ph-box/.test(hero.cls), `en-tête de la playlist à ${n} album(s) : « ${hero.cls} »`);
      assert(hero.bands === 0, `en-tête de la playlist à ${n} album(s) : ${hero.bands} bande(s)`);
    }
    const mixes = (await call('GET', '/api/mixes')).items || [];
    if (mixes[0]) {
      await page.goto(BASE + `/?dev#/mix/${mixes[0].id}`);
      await page.waitForTimeout(700);
      const once = await page.evaluate(() => document.querySelector('.mixhero .mixart')?.outerHTML || '');
      await page.reload();
      await page.waitForTimeout(900);
      const twice = await page.evaluate(() => document.querySelector('.mixhero .mixart')?.outerHTML || '');
      assert(once && once === twice, 'la jaquette du mix ne redessine pas la même chose au rechargement');
      log.push({ mix: mixes[0].name, formes: (once.match(/<circle/g) || []).length });
    }
    // Les jaquettes (reprise du 9 décembre au soir) : 64 dessins, texte blanc, « MIX » de la largeur du
    // numéro (à 3 px près), un nom de mix sur une seule ligne et centré, et jamais une forme sous le texte.
    await page.goto(BASE + '/?dev#/reglages');
    await page.reload();
    await page.waitForTimeout(700);
    const jackets = await page.evaluate(async () => {
      await document.fonts.ready;
      const { html, render } = await import('/js/h.js');
      const { MixCard } = await import('/js/ui.js');
      const host = document.createElement('div');
      host.style.cssText = 'position:fixed;inset:0;z-index:9999;display:grid;grid-template-columns:repeat(8,180px);gap:10px;overflow:auto';
      document.body.appendChild(host);
      const kinds = [['daily', 'Mix quotidien'], ['recent', 'Nouveautés'], ['loop', 'En boucle'], ['discovery', 'Découverte']];
      const mixes = Array.from({ length: 64 }, (_, i) => ({ id: 1000 + i, kind: kinds[i % 4][0], slot: 1 + (i % 3), name: kinds[i % 4][1], hue: (i * 47) % 360 }));
      render(html`${mixes.map((m) => html`<${MixCard} mix=${m} />`)}`, host);
      await new Promise((r) => setTimeout(r, 300));
      const white = 'rgb(241, 240, 236)';
      const bad = [];
      for (const card of host.querySelectorAll('.jcard')) {
        const j = card.getBoundingClientRect();
        const text = card.querySelector('.num') || card.querySelector('.k.big');
        const tb = text.getBoundingClientRect();
        const label = card.textContent.trim();
        if (getComputedStyle(text).color !== white) bad.push(`${label} : texte ${getComputedStyle(text).color}`);
        const n = card.querySelector('.n'); const k = card.querySelector('.num .k');
        if (n && Math.abs(n.getBoundingClientRect().width - k.getBoundingClientRect().width) > 3) bad.push(`${label} : MIX ${Math.round(k.getBoundingClientRect().width)} px contre ${Math.round(n.getBoundingClientRect().width)} px pour le numéro`);
        if (!n && tb.height > parseFloat(getComputedStyle(text).fontSize) * 1.2) bad.push(`${label} : le nom passe sur deux lignes`);
        if (!n) {
          // Le nom est centré sur la largeur de la jaquette : l’encre du texte, pas sa boîte (à 2 px près).
          const range = document.createRange(); range.selectNodeContents(text); const ink = range.getBoundingClientRect();
          const cs = getComputedStyle(card); const inner = [j.left + parseFloat(cs.paddingLeft), j.right - parseFloat(cs.paddingRight)];
          if (Math.abs((ink.left - inner[0]) - (inner[1] - ink.right)) > 2) bad.push(`${label} : nom décentré (${Math.round(ink.left - inner[0])} px à gauche, ${Math.round(inner[1] - ink.right)} px à droite)`);
        }
        for (const c of card.querySelectorAll('.mixart circle')) {
          const b = c.getBoundingClientRect();
          if (b.top < j.top + j.height * 0.2 && b.left > tb.right) continue;   // l’accent en haut à droite
          if (b.top < tb.bottom + 2 && b.right > tb.left && b.left < tb.right) { bad.push(`${label} : une forme passe sous le texte`); break; }
        }
      }
      host.remove();
      return bad;
    });
    assert(!jackets.length, `jaquettes : ${jackets.slice(0, 4).join(' ; ')}`);
    log.push({ jaquettes: 64 });
  } finally {
    for (const pid of Object.values(made)) await call('DELETE', `/api/playlists/${pid}`);
  }
  return JSON.stringify({ ok: true, log });
}
