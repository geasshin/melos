// Une écoute réelle dans une playlist part au Mac avec son contexte : après ~17 s de lecture,
// « Reprendre » met la playlist en tête. Serveur de QA 8882 (lot accueil).
async (page) => {
  const BASE = 'http://127.0.0.1:8882';
  const browser = page.context().browser();
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 800 } });
  const p = await ctx.newPage();
  await p.goto(`${BASE}/?dev#/`);
  const before = await p.evaluate(async (u) => (await (await fetch(u)).json()).recent.map((e) => `${e.kind}:${e.id}`), `${BASE}/api/home`);
  // Une playlist neuve, jamais écoutée : elle ne peut entrer dans Reprendre que par cette écoute.
  const pl = await p.evaluate(async (b) => {
    const tracks = (await (await fetch(`${b}/api/tracks?limit=40`)).json()).items;
    const r = await fetch(`${b}/api/playlists`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name: `Écoute réelle ${Date.now() % 100000}`, track_ids: [tracks[20].id, tracks[21].id] }) });
    return (await r.json()).playlist;
  }, BASE);
  await p.goto(`${BASE}/?dev#/playlist/${pl.id}`);
  await p.waitForSelector('.hero .play-btn');
  await p.click('.hero .play-btn');
  await p.waitForTimeout(19000);
  const state = await p.evaluate(async () => { const s = (await import('/js/player.js')).playerStore.get(); return { playing: s.playing, pos: s.position, ctx: s.context }; });
  await p.evaluate(async () => (await import('/js/player.js')).pause());
  await p.waitForTimeout(1500);
  const after = await p.evaluate(async (u) => (await (await fetch(u)).json()).recent.map((e) => `${e.kind}:${e.id}`), `${BASE}/api/home`);
  await p.evaluate(async ([b, id]) => fetch(`${b}/api/playlists/${id}`, { method: 'DELETE' }), [BASE, pl.id]);
  await ctx.close();
  const ok = after[0] === `playlist:${pl.id}`;
  return JSON.stringify({ verdict: ok ? 'ok : la playlist écoutée est en tête de Reprendre' : 'ÉCHEC : la playlist n’est pas en tête', state, before: before.slice(0, 3), after: after.slice(0, 3) });
}
