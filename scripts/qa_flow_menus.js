// Parcours « menus ⋯ dans l’ordre » (décision D8 du 8 décembre 2026) : chaque menu ouvert au doigt
// en iPhone 17 (402 × 874) et à la souris en Mac (1440 × 900), l’ordre relevé à l’écran.
//
// La règle vérifiée sur ce qui est affiché, pas dans le code : les groupes se suivent dans l’ordre
// écouter, garder, aller ailleurs, modifier, exporter, détruire (attribut data-group posé par
// sheets.js) ; un trait sépare chaque famille et seulement elles ; l’entrée destructive, s’il y en a
// une, est la seule rouge, la dernière, et un trait la précède. Les menus de choix (« Créer », les
// périodes de l’historique) n’ont pas de groupe : on relève leur ordre sans le juger.
//
// Serveur d’essai : une copie de la bibliothèque fictive, avec une playlist modifiable et un mix
// d’artistes (le parcours les crée s’ils manquent). run-code n’a ni process ni require : BASE ici.
async (page) => {
  const BASE = 'http://127.0.0.1:8851';
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1';
  const GROUPS = ['play', 'keep', 'go', 'edit', 'export', 'danger'];
  const FAMILY = { play: 0, keep: 0, go: 1, edit: 2, export: 2, danger: 3 };
  const browser = page.context().browser();
  const H = { Origin: BASE };

  // Une playlist modifiable avec deux titres et un mix d’artistes, une fois.
  const api = page.request;
  const lists = await (await api.get(`${BASE}/api/playlists`)).json();
  let pl = lists.items.find((p) => p.kind === 'user' && p.name === 'Essai menus');
  const tracks = (await (await api.get(`${BASE}/api/tracks?limit=4`)).json()).items;
  if (!pl) {
    pl = (await (await api.post(`${BASE}/api/playlists`, { data: { name: 'Essai menus' }, headers: H })).json()).playlist;
    await api.post(`${BASE}/api/playlists/${pl.id}/tracks`, { data: { track_ids: tracks.slice(0, 3).map((t) => t.id) }, headers: H });
  }
  const mixes = (await (await api.get(`${BASE}/api/custom-mixes`)).json()).items;
  let cm = mixes.find((m) => m.name === 'Essai menus');
  if (!cm) {
    const artists = (await (await api.get(`${BASE}/api/artists?limit=3`)).json()).items;
    cm = (await (await api.post(`${BASE}/api/custom-mixes`, { data: { name: 'Essai menus', artist_ids: artists.map((a) => a.id) }, headers: H })).json()).mix;
  }
  // Une écoute, pour que l’historique propose « En faire une playlist ».
  const hist = (await (await api.get(`${BASE}/api/history?limit=1`)).json()).items;
  if (!hist.length) await api.post(`${BASE}/api/plays`, { data: { track_id: tracks[0].id, seconds: 120, completed: true }, headers: H });
  await api.put(`${BASE}/api/player`, { data: { queue: [], index: 0, position: 0, playing: false }, headers: H });

  const read = (p) => p.$$eval(':is(.pop, .sheet) .menu > *', (els) => els.map((el) => (el.classList.contains('sep') ? '-'
    : { label: (el.querySelector('span') || el).textContent.trim(), group: el.getAttribute('data-group'), danger: el.classList.contains('danger') })));

  const judge = (items) => {
    const errs = [];
    const entries = items.filter((x) => x !== '-');
    if (!entries.length) return ['menu vide'];
    if (items[0] === '-' || items[items.length - 1] === '-') errs.push('trait en bord de menu');
    if (!entries.some((x) => x.group)) return errs;           // menu de choix : ordre écrit
    let prev = -1; let fam = null;
    items.forEach((x, i) => {
      if (x === '-') {
        const before = items[i - 1]; const after = items[i + 1];
        if (!before || !after || before === '-' || after === '-' || FAMILY[before.group] === FAMILY[after.group]) errs.push(`trait inutile avant « ${after && after.label} »`);
        return;
      }
      const r = GROUPS.indexOf(x.group);
      if (r < 0) errs.push(`« ${x.label} » sans groupe`);
      if (r < prev) errs.push(`« ${x.label} » (${x.group}) après un groupe plus bas`);
      if (fam !== null && FAMILY[x.group] !== fam && items[i - 1] !== '-') errs.push(`pas de trait avant « ${x.label} »`);
      prev = Math.max(prev, r); fam = FAMILY[x.group];
    });
    const red = entries.filter((x) => x.danger);
    if (red.length > 1) errs.push('plusieurs entrées destructives');
    if (red.length === 1 && (entries[entries.length - 1] !== red[0] || items[items.length - 2] !== '-')) errs.push('l’entrée destructive n’est pas la dernière, derrière un trait');
    return errs;
  };

  const results = [];
  const errors = [];
  for (const size of [{ name: 'iPhone', w: 402, h: 874, mobile: true }, { name: 'Mac', w: 1440, h: 900, mobile: false }]) {
    const ctx = await browser.newContext({ viewport: { width: size.w, height: size.h }, deviceScaleFactor: 1, hasTouch: size.mobile, isMobile: size.mobile, ...(size.mobile ? { userAgent: UA } : {}) });
    const p = await ctx.newPage();
    p.on('pageerror', (e) => errors.push(`${size.name} : ${e}`));
    const open = async (route) => {
      await p.goto(`${BASE}/?dev#${route}`);
      await p.waitForTimeout(900);
    };
    const tap = async (sel) => {
      const el = await p.$(sel);
      if (!el) return false;
      if (size.mobile) await el.tap(); else await el.click();
      await p.waitForSelector(':is(.pop, .sheet) .menu', { timeout: 3000 });
      await p.waitForTimeout(150);
      return true;
    };
    const record = async (name, how) => {
      const ok = await how();
      if (!ok) { results.push({ size: size.name, menu: name, absent: true }); return; }
      const items = await read(p);
      results.push({ size: size.name, menu: name, order: items.map((x) => (x === '-' ? '—' : x.label)), errors: judge(items) });
      await p.keyboard.press('Escape');
      await p.waitForTimeout(200);
      if (await p.$(':is(.pop, .sheet)')) { await p.mouse.click(5, 5).catch(() => {}); await p.waitForTimeout(200); }
    };
    const rowMenu = async (sel) => {
      const row = await p.$(sel);
      if (!row) return false;
      const more = await row.$('button.more');
      if (more) { if (size.mobile) await more.tap(); else await more.click(); }
      else await row.click({ button: 'right' });
      await p.waitForSelector(':is(.pop, .sheet) .menu', { timeout: 3000 });
      await p.waitForTimeout(150);
      return true;
    };

    await open('/album/5');
    await record('album', () => tap('.hero .hero-more'));
    await record('titre (album)', () => rowMenu('.tracks .trow'));
    await open(`/playlist/${pl.id}`);
    await record('playlist', () => tap('.hero .hero-more'));
    await record('titre (playlist)', () => rowMenu('.tracks .trow'));
    await open('/mix/1');
    await record('mix du jour', () => tap('.hero [aria-label="Plus d’options"]'));
    await open(`/mes-mix/${cm.id}`);
    await record('mix d’artistes', () => tap('.hero .hero-more'));
    await open('/artiste/1');
    await record('artiste', () => tap('.hero .hero-more'));
    await open('/historique');
    await record('historique', async () => {
      const b = await p.$('text=En faire une playlist');
      if (!b) return false;
      if (size.mobile) await b.tap(); else await b.click();
      await p.waitForSelector(':is(.pop, .sheet) .menu', { timeout: 3000 });
      return true;
    });
    await open('/');
    await record('Créer', () => tap(size.mobile ? '.tab[aria-haspopup="menu"]' : '.side-add'));
    if (!size.mobile) {
      // Le menu d’une page pour le panneau : clic droit sur la ligne de la playlist dans la barre latérale.
      await record('page (panneau)', async () => {
        const a = await p.$(`.sidebar a[href="#/playlist/${pl.id}"]`);
        if (!a) return false;
        await a.click({ button: 'right' });
        await p.waitForSelector(':is(.pop, .sheet) .menu', { timeout: 3000 });
        return true;
      });
      // La playlist dans le panneau : le menu d’un titre ailleurs propose « Ajouter à « Essai menus » ».
      await p.click(`.sidebar a[href="#/playlist/${pl.id}"]`, { button: 'right' });
      await p.waitForSelector(':is(.pop, .sheet) .menu');
      await p.click(':is(.pop, .sheet) .menu >> text=Ouvrir dans le panneau');
      await p.waitForTimeout(600);
      await open('/album/5');
      await record('titre (panneau ouvert)', () => rowMenu('#main .tracks .trow'));
    }
    // L’album du catalogue (menu iPhone seulement) : lecture publique, peut manquer sans réseau.
    if (size.mobile) {
      await open('/disque/302127');
      await p.waitForTimeout(2500);
      await record('album du catalogue', () => tap('.hero .hero-more'));
    }
    await ctx.close();
  }
  const bad = results.filter((r) => r.errors && r.errors.length);
  return JSON.stringify({ ok: !bad.length && !errors.length, bad: bad.length, errors, results }, null, 1);
}
