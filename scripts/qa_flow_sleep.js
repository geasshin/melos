// Parcours « le Mac s’endort pendant la lecture » (A4). Un Mac qui dort ne refuse rien : il se tait,
// les requêtes restent pendantes, puis tout revient d’un coup. Le relais scripts/qa_sleep.py le
// reproduit sur le vrai serveur (SIGSTOP, puis SIGCONT tout seul au bout de SLEEP secondes).
//
//   python scripts/qa_sleep.py 8861 8862 <pid du serveur>      (le navigateur parle au relais, 8861)
//   playwright-cli -s=reveil open about:blank                    (ou --browser=webkit)
//   playwright-cli -s=reveil run-code --filename=scripts/qa_flow_sleep.js
//
// Réglages, à changer avant chaque lancement :
//   DEVICE  'iphone' (402 × 874, tactile, agent de l’iPhone : le stockage de l’appareil existe)
//           ou 'mac' (1440 × 900, navigateur de bureau : rien ne se garde sur l’appareil)
//   CASE    'stream'    le morceau en cours vient du Mac (il n’est pas entier sur l’appareil)
//           'boundary'  le morceau en cours est entier sur l’appareil, le suivant ne l’est pas
//           'kept'      le morceau en cours et le suivant sont entiers sur l’appareil
//   SLEEP   durée du sommeil, en secondes (30, puis 180)
//   DENY    true : le navigateur refuse toute reprise qui ne vient pas d’un geste (`play()` rejeté
//           en NotAllowedError), comme Safari peut le faire sur l’iPhone ; un geste le lève
//
// Aucun geste pendant le sommeil ni au réveil. On relève toutes les 250 ms, dans la page : la
// position de l’élément audio, s’il joue, le titre, le bandeau, les toasts ; puis on en tire ce qui
// s’entend pendant le sommeil, le délai jusqu’au son au réveil, la position et le titre repris.
// Bibliothèque : copie de la bibliothèque fictive (scripts/qa_library.py) ; l’album 5 (« Après
// minuit », titres 17 à 20) est celui qu’on met sur l’appareil.
async (page) => {
  const DEVICE = 'iphone';
  const CASE = 'stream';
  const SLEEP = 30;
  const DENY = false;
  const BASE = 'http://localhost:8861';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/reveil/shots';
  const AFTER = 30;              // secondes d’observation après le réveil
  const RATE = 64000;            // octets par seconde pour l’audio du cas « stream » : le titre de 4 min met 45 s à descendre
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1';
  // 33 : « Longue nuit », un titre de 4 min ajouté à la bibliothèque fictive (voir docs/parcours.md) ;
  // les titres courts, Chromium les charge en entier avant de jouer, ils seraient déjà sur l’appareil.
  const QUEUES = { stream: [33, 2, 3], boundary: [17, 1, 5], kept: [17, 18, 19, 20] };

  const browser = page.context().browser();
  const log = [];
  const fail = [];
  const errors = [];
  const check = (name, ok, detail) => { log.push({ check: name, ok: !!ok, detail }); if (!ok) fail.push(name); };
  const relay = async (cmd) => (await page.request.get(`${BASE}/__qa/${cmd}`)).json();
  const tag = `${DEVICE}-${CASE}-${SLEEP}${DENY ? '-deny' : ''}`;

  for (const c of browser.contexts()) if (c !== page.context()) await c.close();
  await relay('wake');
  await relay('rate?bps=0');
  const opts = DEVICE === 'iphone'
    ? { viewport: { width: 402, height: 874 }, deviceScaleFactor: 2, hasTouch: true, isMobile: true, userAgent: UA }
    : { viewport: { width: 1440, height: 900 } };
  const ctx = await browser.newContext(opts);
  // Le refus de Safari, simulé : seul un geste (un appui, un clic) lève l’interdiction.
  await ctx.addInitScript(() => {
    const play = HTMLMediaElement.prototype.play;
    window.__deny = false;
    window.__gesture = false;
    const allow = () => { window.__gesture = true; setTimeout(() => { window.__gesture = false; }, 1000); };
    window.addEventListener('pointerdown', allow, true);
    window.addEventListener('touchstart', allow, true);
    window.addEventListener('click', allow, true);
    HTMLMediaElement.prototype.play = function () {
      if (window.__deny && !window.__gesture) return Promise.reject(new DOMException('La lecture demande un geste.', 'NotAllowedError'));
      return play.call(this);
    };
  });
  // Un appareil neuf : le Mac ne croit rien de lui.
  for (const name of ['iPhone', 'iPhone navigateur']) {
    await ctx.request.put(`${BASE}/api/offline/device`, { data: { name, collections: [], track_count: 0, bytes: 0 }, headers: { Origin: BASE } });
  }
  await ctx.request.put(`${BASE}/api/player`, { data: { queue: [], index: 0, position: 0 }, headers: { Origin: BASE } });
  const p = await ctx.newPage();
  p.on('pageerror', (e) => errors.push(String(e)));
  await p.goto(`${BASE}/#/`);
  if (DEVICE === 'iphone') await p.waitForFunction(() => navigator.serviceWorker.controller, null, { timeout: 15000 });
  await p.evaluate(async () => {
    window.__off = await import('/js/offline.js');
    window.__player = await import('/js/player.js');
    window.__store = await import('/js/store.js');
    await window.__off.initOffline();
  });
  const origin0 = await p.evaluate(() => performance.timeOrigin);
  const shot = (name) => p.screenshot({ path: `${OUT}/sleep-${tag}-${name}.png` });

  // Le stockage de l’appareil : l’album 5 entier, à plein débit.
  if (CASE !== 'stream') {
    const kept = await p.evaluate(async () => {
      const d = await (await fetch('/api/albums/5/tracklist')).json();
      const tracks = d.rows.filter((r) => r.track).map((r) => r.track);
      await window.__off.keep({ kind: 'album', id: 5, name: d.album.title, cover: d.album.cover, tracks, payload: d });
      for (let i = 0; i < 120; i++) {
        const s = window.__off.offlineStore.get();
        if (!s.queue.length && !s.active) break;
        await new Promise((r) => setTimeout(r, 250));
      }
      return Object.keys(window.__off.offlineStore.get().tracks).map(Number).sort((a, b) => a - b);
    });
    check('album 5 entier sur l’appareil', kept.join() === '17,18,19,20', kept);
  }
  if (CASE === 'stream') await relay(`rate?bps=${RATE}`);
  // Les écoutes comptées par le Mac : la somme des compteurs de la bibliothèque.
  const playCount = () => p.evaluate(async () => (await (await fetch('/api/tracks?limit=500')).json()).items.reduce((n, t) => n + (t.play_count || 0), 0));
  const playsBefore = await playCount();

  // La file, puis la lecture (une mise en place, pas un geste pendant l’essai).
  await p.evaluate(async (ids) => {
    const all = (await (await fetch('/api/tracks?limit=200')).json()).items;
    const byId = new Map(all.map((t) => [t.id, t]));
    window.__player.playList(ids.map((id) => byId.get(id)), 0, { type: 'album', id: 0, name: 'Essai' });
  }, QUEUES[CASE]);
  await p.waitForFunction(() => { const a = document.getElementById('audio'); return !a.paused && a.currentTime > 0.5; }, null, { timeout: 60000 });
  if (CASE !== 'stream') {
    // Vingt secondes avant la fin : le morceau finit pendant le sommeil, après que l’app l’a vu.
    await p.evaluate(() => { const a = document.getElementById('audio'); window.__player.seek(a.duration - 20); });
    await p.waitForTimeout(1500);
  } else {
    await p.waitForFunction(() => document.getElementById('audio').currentTime > 3, null, { timeout: 60000 });
  }
  if (DENY) await p.evaluate(() => { window.__deny = true; });

  // Le relevé, dans la page.
  await p.evaluate(() => {
    const a = document.getElementById('audio');
    window.__samples = [];
    window.__toasts = new Set();
    window.__sampler = setInterval(() => {
      const ps = window.__player.playerStore.get();
      const cur = ps.queue[ps.index];
      document.querySelectorAll('.toast').forEach((t) => window.__toasts.add(t.textContent.trim()));
      window.__samples.push({ t: Date.now(), ct: Math.round(a.currentTime * 100) / 100, paused: a.paused,
        id: cur ? cur.id : null, title: cur ? cur.title : null, down: window.__store.ui.get().serverDown });
    }, 250);
  });
  const sleptAt = (await relay(`sleep?s=${SLEEP}`)).slept_at;
  await p.waitForTimeout(Math.min(SLEEP * 1000 / 2, 20000));
  await shot('1-asleep');
  await p.waitForTimeout(SLEEP * 1000 - Math.min(SLEEP * 1000 / 2, 20000));
  let st = await relay('state');
  while (st.asleep) { await p.waitForTimeout(200); st = await relay('state'); }
  const wokeAt = st.woke_at;
  await p.waitForTimeout(AFTER * 1000);
  await shot('2-awake');
  const samples = await p.evaluate(() => { clearInterval(window.__sampler); return window.__samples; });
  const toasts = await p.evaluate(() => [...window.__toasts]);
  const origin1 = await p.evaluate(() => performance.timeOrigin);

  // Ce qui s’entend : la position avance d’un relevé au suivant, sur le même titre, élément non en pause.
  const heard = (from, to) => {
    const out = [];
    for (let i = 1; i < samples.length; i++) {
      const a = samples[i - 1]; const b = samples[i];
      if (b.t < from || b.t > to) continue;
      if (!b.paused && a.id === b.id && b.ct > a.ct + 0.05) {
        const last = out[out.length - 1];
        if (last && last.id === b.id && last.to >= a.ct - 0.3) { last.to = b.ct; last.until = b.t; } else out.push({ id: b.id, title: b.title, from: a.ct, to: b.ct, since: a.t - sleptAt, until: b.t });
      }
    }
    return out.map((s) => ({ ...s, until: s.until - sleptAt }));
  };
  const atSleep = samples.find((s) => s.t >= sleptAt) || {};
  const during = heard(sleptAt, wokeAt);
  const bannerAt = samples.find((s) => s.t >= sleptAt && s.down);
  const pausedAt = samples.find((s) => s.t >= sleptAt && s.paused);
  const after = heard(wokeAt, Infinity);
  const firstSound = after[0] || null;
  const end = samples[samples.length - 1];
  const playsAfter = await playCount();
  const pending = await p.evaluate(() => { try { return JSON.parse(localStorage.getItem('melos-plays') || '[]').length; } catch { return null; } });

  const report = {
    tag,
    at_sleep: { title: atSleep.title, position: atSleep.ct },
    during: during.map((s) => `${s.title} ${s.from.toFixed(1)} → ${s.to.toFixed(1)} s (de +${(s.since / 1000).toFixed(1)} à +${(s.until / 1000).toFixed(1)} s)`),
    banner_after_s: bannerAt ? (bannerAt.t - sleptAt) / 1000 : null,
    paused_after_s: pausedAt ? (pausedAt.t - sleptAt) / 1000 : null,
    wake: firstSound ? { sound_after_s: (firstSound.since + sleptAt - wokeAt) / 1000, title: firstSound.title, position: firstSound.from } : null,
    end: { title: end.title, position: end.ct, paused: end.paused },
    same_document: origin0 === origin1,
    toasts,
    plays: { before: playsBefore, after: playsAfter, pending_on_device: pending },
  };
  check('même document (performance.timeOrigin inchangé)', origin0 === origin1, { origin0, origin1 });
  const errs = errors.filter((e) => !/Failed to fetch|NetworkError|AbortError|aborted|due to access control checks/.test(e));
  check('aucune erreur JavaScript', !errs.length, errs);
  await ctx.close();
  return JSON.stringify({ ok: !fail.length, fail, report, log }, null, 1);
}
