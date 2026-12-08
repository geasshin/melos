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
//   CASE    'stream'    le morceau en cours vient du Mac, encore en train de descendre
//           'loading'   pareil, mais le Mac s’endort au tout début du titre (presque rien de chargé)
//           'boundary'  le morceau en cours est entier sur l’appareil et finit pendant le sommeil,
//                       une fois la coupure constatée ; le suivant n’est pas sur l’appareil
//           'edge'      pareil, mais il finit avant que la coupure soit constatée (au bout de 4 s)
//           'wrap'      le morceau en cours est le seul gardé de la file : il est rejoué
//           'kept'      le morceau en cours et les suivants sont gardés sur l’appareil
//           'relaunch'  une écoute gardée sur l’appareil, l’app relancée pendant le sommeil (iPhone)
//   SLEEP   durée du sommeil, en secondes (30, puis 180)
//   DENY    true : le navigateur refuse toute reprise qui ne vient pas d’un geste (`play()` rejeté
//           en NotAllowedError), comme Safari peut le faire sur l’iPhone ; un geste le lève
//
// Aucun geste pendant le sommeil ni au réveil (sauf « Reprendre » quand DENY le demande). On relève
// toutes les 250 ms, dans la page : la position de l’élément audio, s’il joue, le titre, le bandeau,
// la ligne d’état, les écoutes gardées sur l’appareil ; puis on contrôle ce qui s’entend pendant le
// sommeil, le délai jusqu’au son au réveil, la position et le titre repris, et que chaque écoute
// comptée pendant l’essai arrive au Mac une fois, à son heure réelle.
// Bibliothèque : copie de la bibliothèque fictive (scripts/qa_library.py) plus « Longue nuit » (33),
// un titre de 4 min ; l’album 5 (« Après minuit », titres 17 à 20) est celui qu’on met sur l’appareil.
async (page) => {
  const DEVICE = 'iphone';
  const CASE = 'stream';
  const SLEEP = 30;
  const DENY = false;
  const BASE = 'http://localhost:8861';
  const OUT = '/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/reveil/shots';
  const AFTER = 30;              // secondes d’observation après le réveil
  const SOUND_WITHIN = 3;        // le son revient au plus tard 3 s après le réveil
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1';
  // Les titres courts, le navigateur les charge en entier avant de jouer : le cas « stream » joue le
  // titre de 4 min, bridé, pour qu’il soit encore en train de descendre quand le Mac s’endort.
  const QUEUES = { stream: [33, 2, 3], loading: [33, 2, 3], boundary: [1, 5, 3], edge: [1, 5, 3], wrap: [17, 1, 5], kept: [17, 18, 19, 20] };
  const RATES = { stream: 64000, loading: 32000 };
  const KEEP = CASE === 'wrap' || CASE === 'kept';
  const STREAMED = CASE === 'stream' || CASE === 'loading';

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
  await ctx.addInitScript(() => {
    // Le refus de Safari, simulé : seul un geste (un appui, un clic) lève l’interdiction.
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
    // Chaque écoute que l’app garde sur l’appareil (static/js/plays.js), avec l’heure de l’écriture.
    window.__recorded = new Map();
    const setItem = Storage.prototype.setItem;
    Storage.prototype.setItem = function (k, v) {
      if (k === 'melos-plays') {
        try {
          const down = window.__store ? window.__store.ui.get().serverDown : null;
          for (const p of JSON.parse(v)) if (!window.__recorded.has(p.play_id)) window.__recorded.set(p.play_id, { ...p, at: Date.now(), down });
        } catch { /* rien */ }
      }
      return setItem.call(this, k, v);
    };
  });
  // Un appareil neuf : le Mac ne croit rien de lui.
  for (const name of ['iPhone', 'iPhone navigateur']) {
    await ctx.request.put(`${BASE}/api/offline/device`, { data: { name, collections: [], track_count: 0, bytes: 0 }, headers: { Origin: BASE } });
  }
  await ctx.request.put(`${BASE}/api/player`, { data: { queue: [], index: 0, position: 0 }, headers: { Origin: BASE } });
  const lastPlayId = async () => {
    const h = await (await ctx.request.get(`${BASE}/api/history?limit=1`)).json();
    return h.items.length ? h.items[0].id : 0;
  };
  const firstPlayId = await lastPlayId();
  const p = await ctx.newPage();
  p.on('pageerror', (e) => errors.push(String(e)));
  await p.goto(`${BASE}/#/`);
  if (DEVICE === 'iphone') await p.waitForFunction(() => navigator.serviceWorker.controller, null, { timeout: 15000 });
  await p.evaluate(async () => {
    window.__off = await import('/js/offline.js');
    window.__player = await import('/js/player.js');
    window.__store = await import('/js/store.js');
    window.__plays = await import('/js/plays.js');
    await window.__off.initOffline();
  });
  // Le même document du début à la fin : une marque posée dans la page, qu’un rechargement effacerait
  // (WebKit arrondit performance.timeOrigin à la milliseconde près d’une lecture à l’autre).
  const origin0 = await p.evaluate(() => { window.__doc = Math.random(); return { doc: window.__doc, origin: performance.timeOrigin }; });
  const shot = (name) => p.screenshot({ path: `${OUT}/sleep-${tag}-${name}.png` });

  // Le stockage de l’appareil : l’album 5 entier, à plein débit.
  if (KEEP) {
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
  if (RATES[CASE]) await relay(`rate?bps=${RATES[CASE]}`);
  // Les écoutes comptées par le Mac : la somme des compteurs de la bibliothèque.
  const playCount = () => p.evaluate(async () => (await (await fetch('/api/tracks?limit=500')).json()).items.reduce((n, t) => n + (t.play_count || 0), 0));
  const playsBefore = await playCount();

  if (CASE === 'relaunch') {
    // Une écoute comptée pendant une coupure, restée sur l’appareil ; l’app est relancée pendant que
    // le Mac dort encore (le service worker sert la coque), puis le Mac se réveille.
    const heard = { play_id: `relance${Date.now()}`, track_id: 2, seconds: 31, completed: false,
      played_at: new Date(Date.now() - 2 * 3600 * 1000).toISOString() };
    await p.evaluate((h) => localStorage.setItem('melos-plays', JSON.stringify([h])), heard);
    const slept = (await relay(`sleep?s=${SLEEP}`)).slept_at;
    await p.waitForTimeout(3000);
    // L’app s’ouvre pendant que le Mac dort : la coque gardée répond, les vues se posent.
    const t0 = Date.now();
    await p.reload({ waitUntil: 'domcontentloaded' });
    const opened = await p.waitForSelector('.tabbar', { timeout: SLEEP * 1000 }).then(() => (Date.now() - t0) / 1000, () => null);
    await p.waitForTimeout(Math.max(0, SLEEP * 1000 - 5000 - (Date.now() - t0)));
    const keptAsleep = await p.evaluate(() => JSON.parse(localStorage.getItem('melos-plays') || '[]').map((x) => x.play_id));
    let s2 = await relay('state');
    while (s2.asleep) { await p.waitForTimeout(200); s2 = await relay('state'); }
    const sent = await p.waitForFunction(() => !JSON.parse(localStorage.getItem('melos-plays') || '[]').length, null, { timeout: 15000 })
      .then(() => true, () => false);
    const sentAfter = (Date.now() - s2.woke_at) / 1000;
    const hist = (await (await ctx.request.get(`${BASE}/api/history?limit=200`)).json()).items;
    const want = heard.played_at.slice(0, 19) + 'Z';
    const after2 = await playCount();
    check('relancée pendant le sommeil, l’app s’ouvre en moins de 5 s', opened !== null && opened < 5, opened);
    check('relancée pendant le sommeil, l’app garde l’écoute', keptAsleep.includes(heard.play_id), keptAsleep);
    check('au réveil, l’écoute part au Mac', sent, { sent_after_s: sentAfter });
    check('le Mac la compte une fois', after2 - playsBefore === 1, { before: playsBefore, after: after2 });
    check('à son heure réelle (il y a deux heures)', hist.some((h) => h.track && h.track.id === 2 && h.played_at === want), { want, got: hist.slice(0, 5).map((h) => h.played_at) });
    const errs2 = errors.filter((e) => !/Failed to fetch|NetworkError|AbortError|aborted|due to access control checks/.test(e));
    check('aucune erreur JavaScript', !errs2.length, errs2);
    await ctx.close();
    return JSON.stringify({ ok: !fail.length, fail, report: { tag, opened_after_s: opened, sent_after_s: Math.round(sentAfter * 10) / 10 }, log }, null, 1);
  }
  // La file, puis la lecture (une mise en place, pas un geste pendant l’essai).
  const queue = await p.evaluate(async (ids) => {
    const all = (await (await fetch('/api/tracks?limit=200')).json()).items;
    const byId = new Map(all.map((t) => [t.id, t]));
    window.__player.playList(ids.map((id) => byId.get(id)), 0, { type: 'album', id: 0, name: 'Essai' });
    return ids.map((id) => ({ id, title: byId.get(id).title, duration: byId.get(id).duration }));
  }, QUEUES[CASE]);
  await p.waitForFunction(() => { const a = document.getElementById('audio'); return !a.paused && a.currentTime > 0.3; }, null, { timeout: 60000 });
  if (CASE === 'boundary' || CASE === 'edge') {
    // Le morceau en cours doit être entier sur l’appareil : récupéré au démarrage de sa lecture sur
    // l’iPhone (I1), entièrement en tampon dans le navigateur du Mac.
    const whole = await p.evaluate(async (iphone) => {
      const a = document.getElementById('audio');
      for (let i = 0; i < 80; i++) {
        const ok = iphone ? await window.__off.isLocal(window.__player.current().id)
          : a.buffered.length && a.buffered.end(a.buffered.length - 1) >= a.duration - 0.3;
        if (ok) return true;
        await new Promise((r) => setTimeout(r, 250));
      }
      return false;
    }, DEVICE === 'iphone');
    check('le morceau en cours est entier sur l’appareil', whole);
  }
  if (!STREAMED) {
    // Il finit pendant le sommeil : vingt secondes avant la fin (après la coupure constatée, entre 12
    // et 15 s), ou six (avant).
    const left = CASE === 'edge' ? 6 : 20;
    await p.evaluate((l) => { const a = document.getElementById('audio'); window.__player.seek(a.duration - l); }, left);
    await p.waitForTimeout(1500);
  } else if (CASE === 'stream') {
    await p.waitForFunction(() => document.getElementById('audio').currentTime > 3, null, { timeout: 60000 });
  }
  if (DENY) await p.evaluate(() => { window.__deny = true; });

  // Le relevé, dans la page.
  await p.evaluate(() => {
    const a = document.getElementById('audio');
    window.__samples = [];
    window.__toasts = new Set();
    window.__ended = 0;
    a.addEventListener('ended', () => { window.__ended += 1; });
    window.__sampler = setInterval(() => {
      const ps = window.__player.playerStore.get();
      const cur = ps.queue[ps.index];
      document.querySelectorAll('.toast').forEach((t) => window.__toasts.add(t.textContent.trim()));
      const halt = document.querySelector('.playback-halt');
      window.__samples.push({ t: Date.now(), ct: Math.round(a.currentTime * 100) / 100, paused: a.paused,
        id: cur ? cur.id : null, title: cur ? cur.title : null, index: ps.index, ended: window.__ended,
        down: window.__store.ui.get().serverDown, halt: halt ? halt.textContent.trim() : null,
        pending: window.__plays.pendingPlays().length });
    }, 250);
  });
  const sleptAt = (await relay(`sleep?s=${SLEEP}`)).slept_at;
  await p.waitForTimeout(Math.min(SLEEP * 1000 / 2, 20000));
  await shot('1-asleep');
  await p.waitForTimeout(SLEEP * 1000 - Math.min(SLEEP * 1000 / 2, 20000));
  let st = await relay('state');
  while (st.asleep) { await p.waitForTimeout(200); st = await relay('state'); }
  const wokeAt = st.woke_at;
  let tappedAt = null;
  if (DENY) {
    await p.waitForTimeout(6000);
    await shot('2-halted');
    const sel = '.playback-halt button';
    if (await p.locator(sel).count()) {
      tappedAt = Date.now();
      if (DEVICE === 'iphone') await p.tap(sel); else await p.click(sel);
    }
    await p.waitForTimeout(12000);
  } else {
    await p.waitForTimeout(AFTER * 1000);
  }
  await shot('3-awake');
  const samples = await p.evaluate(() => { clearInterval(window.__sampler); return window.__samples; });
  const toasts = await p.evaluate(() => [...window.__toasts]);
  const origin1 = await p.evaluate(() => ({ doc: window.__doc, origin: performance.timeOrigin }));
  const sameDoc = origin0.doc === origin1.doc && Math.abs(origin0.origin - origin1.origin) < 50;
  // Les écoutes : celles que l’app a gardées, puis ce que le Mac en a reçu.
  await p.waitForFunction(() => !window.__plays.pendingPlays().length, null, { timeout: 20000 }).catch(() => {});
  const recorded = await p.evaluate(() => [...window.__recorded.values()]);
  const pendingEnd = await p.evaluate(() => window.__plays.pendingPlays().length);
  const playsAfter = await playCount();
  const history = (await (await ctx.request.get(`${BASE}/api/history?limit=100`)).json()).items.filter((h) => h.id > firstPlayId);

  // Ce qui s’entend : la position avance d’un relevé au suivant, sur le même titre, élément non en pause.
  // Un segment s’arrête dès que la position recule (un titre rejoué depuis son début) ou que le son
  // s’interrompt : sans ça, deux passages du même titre se confondent en un seul.
  const heard = (from, to) => {
    const out = [];
    let open = false;
    for (let i = 1; i < samples.length; i++) {
      const a = samples[i - 1]; const b = samples[i];
      if (b.t < from || b.t > to) { open = false; continue; }
      const advancing = !b.paused && a.id === b.id && b.ct > a.ct + 0.05 && b.ct < a.ct + 2;
      if (advancing) {
        const last = out[out.length - 1];
        if (open && last) { last.to = b.ct; last.until = b.t; } else out.push({ id: b.id, title: b.title, from: a.ct, to: b.ct, since: a.t, until: b.t });
      }
      open = advancing;
    }
    return out;
  };
  const rel = (t, ref) => Math.round((t - ref) / 100) / 10;
  const atSleep = samples.find((s) => s.t >= sleptAt) || {};
  const during = heard(sleptAt, wokeAt);
  const bannerAt = samples.find((s) => s.t >= sleptAt && s.down);
  const after = heard(wokeAt, Infinity);
  const firstSound = after[0] || null;
  const soundAfter = firstSound ? (firstSound.since - wokeAt) / 1000 : null;
  const end = samples[samples.length - 1];
  const lastDuring = during[during.length - 1] || null;
  // Le Mac revenu (le bandeau tombe), les écoutes gardées pendant la coupure partent tout de suite,
  // sans attendre qu’une nouvelle écoute les pousse.
  const upAt = samples.find((s) => s.t >= wokeAt && !s.down);
  const beforeUp = upAt ? samples.filter((s) => s.t < upAt.t).pop() : null;
  const pendingAtUp = beforeUp ? beforeUp.pending : null;   // ce que l’appareil gardait juste avant
  const flushedAt = upAt ? samples.find((s) => s.t >= upAt.t && !s.pending) : null;
  // Le plus long silence pendant le sommeil (entre deux segments, ou entre le dernier et le réveil).
  let gap = 0;
  for (let i = 0; i < during.length; i++) {
    const next = i + 1 < during.length ? during[i + 1].since : wokeAt;
    gap = Math.max(gap, (next - during[i].until) / 1000);
  }
  if (!during.length) gap = (wokeAt - sleptAt) / 1000;
  const fmt = (s) => `${s.title} ${s.from.toFixed(1)} → ${s.to.toFixed(1)} s (de +${rel(s.since, sleptAt)} à +${rel(s.until, sleptAt)} s)`;
  const trackOf = (id) => queue.find((q) => q.id === id) || {};

  const report = {
    tag,
    at_sleep: { title: atSleep.title, position: atSleep.ct },
    during: during.map(fmt),
    banner_after_s: bannerAt ? rel(bannerAt.t, sleptAt) : null,
    longest_silence_while_asleep_s: Math.round(gap * 10) / 10,
    wake: firstSound ? { sound_after_s: Math.round(soundAfter * 100) / 100, title: firstSound.title, position: firstSound.from } : null,
    after: after.map((s) => `${s.title} ${s.from.toFixed(1)} → ${s.to.toFixed(1)} s (de +${rel(s.since, wokeAt)} s après le réveil)`),
    end: { title: end.title, position: end.ct, paused: end.paused },
    halt: [...new Set(samples.filter((s) => s.halt).map((s) => s.halt))],
    same_document: sameDoc,
    toasts,
    plays: {
      recorded: recorded.map((r) => `${trackOf(r.track_id).title || r.track_id} à +${rel(Date.parse(r.played_at), sleptAt)} s${r.down ? ' (Mac muet)' : ''}`),
      kept_on_device_max: Math.max(0, ...samples.map((s) => s.pending)),
      kept_when_mac_back: pendingAtUp,
      sent_after_s: flushedAt && upAt ? rel(flushedAt.t, upAt.t) : null,
      received: history.map((h) => `${h.track ? h.track.title : '?'} ${h.played_at}`),
      pending_at_end: pendingEnd,
    },
  };

  // ------------------------------------------------------------------ ce qui doit être vrai
  check('même document, sans rechargement', sameDoc, { origin0, origin1 });
  check('le bandeau se pose pendant le sommeil', !!bannerAt, report.banner_after_s);
  // Sur le Mac, le navigateur ne garde rien sur l’appareil : un morceau entier dans son tampon reste
  // « diffusé par le Mac », la coupure constatée le met en pause et le réveil le reprend là (A1).
  const pausedAtCut = STREAMED || (CASE === 'boundary' && DEVICE === 'mac');
  const expected = { stream: 33, loading: 33, boundary: DEVICE === 'mac' ? 1 : 5, edge: 5 }[CASE];
  if (pausedAtCut) {
    // A1 sous SIGSTOP : le tampon s’épuise ou la coupure est constatée, la lecture se met en pause.
    check('le son s’arrête pendant le sommeil', !lastDuring || lastDuring.until < wokeAt - 2000, report.during);
  }
  if (CASE === 'boundary' && DEVICE === 'mac') {
    const then = after.find((s) => s.id !== 1);
    check('puis le titre suivant prend la suite', then && then.id === 5 && then.from <= 1.5, report.after);
  }
  if (CASE === 'boundary' && DEVICE === 'iphone') {
    const first = during[0];
    check('le morceau gardé joue jusqu’à sa fin', first && first.id === 1 && first.to >= trackOf(1).duration - 1, report.during);
    check('rien d’autre ne joue tant que le Mac dort', during.every((s) => s.id === 1), report.during);
  }
  if (CASE === 'wrap' || CASE === 'kept') {
    check('le son ne s’arrête pas pendant le sommeil', gap < 1.5, report.longest_silence_while_asleep_s);
    check('le morceau en cours a fini pendant le sommeil', during.length >= 2, report.during);
  }
  if (CASE === 'kept') check('le titre gardé suivant prend la suite', during[1] && during[1].id === 18, report.during);
  if (CASE === 'wrap') check('seul titre jouable, le morceau gardé est rejoué', during[1] && during[1].id === 17 && during[1].from < 1, report.during);
  if (expected && !DENY) {
    check(`au réveil, le son revient en moins de ${SOUND_WITHIN} s sans geste`, soundAfter !== null && soundAfter <= SOUND_WITHIN, report.wake);
    check(`au réveil, c’est « ${trackOf(expected).title} » qui joue`, firstSound && firstSound.id === expected, report.wake);
    if (pausedAtCut) {
      const stopped = lastDuring ? lastDuring.to : atSleep.ct;
      check('au réveil, le morceau reprend où il s’était arrêté', firstSound && Math.abs(firstSound.from - stopped) <= 1.5, { stopped, wake: report.wake });
    } else {
      check('au réveil, le titre suivant part de son début', firstSound && firstSound.from <= 1.5, report.wake);
    }
    check('aucune ligne d’état quand la reprise a eu lieu', !report.halt.length, report.halt);
  }
  if (DENY) {
    const silent = !after.some((s) => s.since < (tappedAt || Infinity));
    check('reprise refusée : aucun son sans geste', silent, report.after);
    const line = 'Lecture interrompueReprendre';
    check('reprise refusée : la ligne d’état le dit, avec Reprendre', report.halt.includes(line), report.halt);
    const resumed = after.find((s) => s.since >= tappedAt);
    check('« Reprendre » relance le bon titre', tappedAt && resumed && resumed.id === expected && (resumed.since - tappedAt) / 1000 <= SOUND_WITHIN, { tappedAt: tappedAt && rel(tappedAt, wokeAt), after: report.after });
    check('la ligne d’état part quand le son revient', !end.halt, end.halt);
  }
  // Les écoutes : chacune arrive au Mac une fois, à l’heure où l’appareil l’a comptée. Le compte vient
  // des compteurs de la bibliothèque (un doublon le ferait monter) ; l’heure, de l’historique, qui
  // fond deux écoutes consécutives du même titre en une ligne (melos/history.py).
  check('aucune écoute ne reste sur l’appareil', pendingEnd === 0, pendingEnd);
  if (pendingAtUp) check('les écoutes gardées partent dès le retour du Mac', flushedAt && flushedAt.t - upAt.t <= 3000, report.plays);
  check('le Mac a compté chaque écoute une fois', playsAfter - playsBefore === recorded.length, { before: playsBefore, after: playsAfter, recorded: report.plays.recorded });
  const second = (iso) => new Date(iso).toISOString().slice(0, 19) + 'Z';
  const shown = (r) => history.some((h) => h.track && h.track.id === r.track_id && h.played_at === second(r.played_at));
  const folded = (r) => recorded.some((o) => o !== r && o.track_id === r.track_id && shown(o)
    && !history.some((h) => h.track && h.track.id !== r.track_id
      && h.played_at > second(r.played_at < o.played_at ? r.played_at : o.played_at)
      && h.played_at < second(r.played_at < o.played_at ? o.played_at : r.played_at)));
  const lost = recorded.filter((r) => !shown(r) && !folded(r));
  check('chaque écoute garde son heure réelle', !lost.length, { lost, received: report.plays.received });
  if (CASE === 'boundary' || CASE === 'kept' || CASE === 'wrap') {
    check('une écoute au moins a été comptée pendant le sommeil', recorded.some((r) => Date.parse(r.played_at) > sleptAt && Date.parse(r.played_at) < wokeAt), report.plays.recorded);
  }
  const errs = errors.filter((e) => !/Failed to fetch|NetworkError|AbortError|aborted|due to access control checks/.test(e));
  check('aucune erreur JavaScript', !errs.length, errs);
  await ctx.close();
  return JSON.stringify({ ok: !fail.length, fail, report, log }, null, 1);
}
