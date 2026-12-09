// G7 · capture des planches de logo (docs/design/g7/planches.html), à 2x.
// Servir la racine du dépôt : python3 -m http.server 8830 --bind 127.0.0.1
// playwright-cli -s=g7 open about:blank
// playwright-cli -s=g7 run-code --filename=docs/design/g7/planches.js
async (page) => {
  const BASE = 'http://127.0.0.1:8830/docs/design/g7/planches.html';
  // run-code n’a ni `process` ni `require` : le dossier de sortie est écrit en dur, relatif à la racine
  // du worktree où tourne playwright-cli.
  const OUT = 'docs/design/g7';
  const ctx = await page.context().browser().newContext({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 2 });
  const p = await ctx.newPage();
  await p.goto(BASE);
  await p.waitForSelector('body[data-ready="1"]', { timeout: 15000 });
  await p.evaluate(() => document.fonts.ready);
  await p.waitForFunction(() => [...document.images].every((i) => i.complete), null, { timeout: 20000 });
  await p.waitForTimeout(400);
  const ids = await p.$$eval('section[id]', (els) => els.map((e) => e.id));
  const done = [];
  for (const id of ids) {
    const el = await p.$('#' + id);
    const jpg = /dock|iphone|comparaison/.test(id);
    const file = `${OUT}/${id}.${jpg ? 'jpg' : 'png'}`;
    await el.screenshot(jpg ? { path: file, type: 'jpeg', quality: 80 } : { path: file });
    done.push(file);
  }
  await ctx.close();
  return done.join('\n');
}
