// Parcours de la ligne yt-dlp (Réglages › Avancé), à 402 × 718 : le titre dit ce que l’outil fait,
// le sous-titre dit l’état, et aucun numéro de version n’apparaît — ni dans la ligne, ni dans le
// sommaire de la section sur la page d’entrée. Les deux états de `restart_required` sont servis par
// /api/settings simulé, avec le message exact mesuré le 10 décembre
// (« Relance Melos pour utiliser yt-dlp 2026.12.6. ») que la ligne ne doit plus reprendre.
// Serveur de QA : `python -m melos --port 8881 --data-dir <scratch>/data --music-dir <scratch>/music
// --no-background`. Rend { checks, failed } ; failed doit valoir 0.
// playwright-cli -s=audit-b run-code --filename=scripts/qa_flow_ytdlp.js
async (page) => {
  const BASE = 'http://127.0.0.1:8881';
  const browser = page.context().browser();
  const checks = [];
  const ok = (name, pass, detail) => checks.push({ name, pass: !!pass, ...(detail !== undefined ? { detail } : {}) });
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1';
  const ctx = await browser.newContext({ viewport: { width: 402, height: 718 }, hasTouch: true, isMobile: true, userAgent: UA });
  const p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', (e) => { if (!/access control checks/.test(String(e))) errors.push(String(e)); });
  // Un numéro de version datée, quelle que soit son écriture : 2026.12.06 comme 2026.12.6.
  const VERSION = /\b\d{4}\.\d{1,3}\.\d{1,3}\b/;
  // `goto` seul suffirait pour changer de section, mais il ne recharge pas un document déjà ouvert :
  // l’état simulé ne serait pas relu. On recharge donc la page, comme le ferait un retour sur l’app.
  const openAvance = async (reload = false) => {
    await p.goto(`${BASE}/?dev#/reglages?s=avance`);
    if (reload) await p.reload();
    await p.waitForSelector('.set-col .li', { timeout: 8000 });
    await p.waitForTimeout(350);
  };
  const openIndex = async () => {
    await p.goto(`${BASE}/?dev#/reglages`);
    await p.waitForSelector('.set-col a.li-link', { timeout: 8000 });
    await p.waitForTimeout(350);
  };
  // Le texte réellement rendu : titre, sous-titre, bouton, et tout le texte de la page.
  const row = () => p.evaluate(() => {
    const li = [...document.querySelectorAll('.set-col .li')].find((el) => el.querySelector('.t'));
    const button = li.querySelector('button');
    const sub = li.querySelector('.s');
    const card = li.getBoundingClientRect();
    return {
      title: li.querySelector('.t').textContent.trim(),
      sub: sub ? sub.textContent.trim() : '',
      action: button ? button.innerText.trim() : '',
      section: document.querySelector('#main').innerText,
      width: Math.round(card.width),
      overflow: Math.round(li.scrollWidth - li.clientWidth),
    };
  });
  // Le sommaire de la page d’entrée : la ligne « Avancé » de la liste des sections.
  const summary = () => p.evaluate(() => {
    const link = [...document.querySelectorAll('.set-col a.li-link')].find((a) => a.querySelector('.t').textContent.trim() === 'Avancé');
    const sub = link && link.querySelector('.s');
    return {
      sub: sub ? sub.textContent.trim() : '',
      section: document.querySelector('#main').innerText,
      overflow: document.documentElement.scrollWidth - innerWidth,
    };
  });
  const real = { current: null };
  let payload = null;
  const readReal = () => p.evaluate(async (base) => (await fetch(`${base}/api/settings`)).json(), BASE);
  const staleJob = (status) => ({
    status,
    from_version: '2026.12.06',
    to_version: '2026.12.6',
    message: 'Relance Melos pour utiliser yt-dlp 2026.12.6.',
    finished_at: new Date().toISOString(),
  });
  const serve = async (ytdlp) => {
    payload = { ...real.current, ytdlp: { ...real.current.ytdlp, ...ytdlp } };
    await openAvance(true);
    return row();
  };

  // 1. Le vrai serveur, bibliothèque vide : ni la version chargée ni celle du paquet ne s’écrivent.
  await openAvance();
  let r = await row();
  ok('titre de la ligne', r.title === 'Moteur de téléchargement', r.title);
  ok('bouton au repos', r.action === 'Mettre à jour', r.action);
  ok('aucune version au repos', !VERSION.test(r.section), r.section);
  ok('pas de débordement au repos', r.overflow === 0, { width: r.width, overflow: r.overflow });
  real.current = await readReal();
  await p.route('**/api/settings', (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(payload) }));

  // 2. restart_required faux, avec le message d’un travail terminé qui réclamait une relance.
  r = await serve({ version: '2026.12.06', installed: '2026.12.06', restart_required: false, job: staleJob('done'), last_update_at: null });
  ok('faux : sous-titre', r.sub === 'À jour, vérifié aujourd’hui.', r.sub);
  ok('faux : aucune relance', !/relanc/i.test(r.sub), r.sub);
  ok('faux : bouton Mettre à jour', r.action === 'Mettre à jour', r.action);
  ok('faux : aucune version', !VERSION.test(r.section), r.section);
  ok('faux : pas de débordement', r.overflow === 0, { width: r.width, overflow: r.overflow });
  await openIndex();
  let m = await summary();
  ok('faux : sommaire sans version', m.sub === 'Moteur de téléchargement' && !VERSION.test(m.section), m);
  ok('faux : sommaire pas de débordement', m.overflow === 0, m.overflow);

  // 3. restart_required vrai : la phrase le dit, le bouton le propose, toujours sans chiffre.
  r = await serve({ version: '2026.12.06', installed: '2026.12.07', restart_required: true, job: staleJob('done'), last_update_at: null });
  ok('vrai : sous-titre', r.sub === 'Mise à jour installée, relance Melos pour l’utiliser.', r.sub);
  ok('vrai : bouton Relancer', r.action === 'Relancer Melos', r.action);
  ok('vrai : aucune version', !VERSION.test(r.section), r.section);
  ok('vrai : pas de débordement', r.overflow === 0, { width: r.width, overflow: r.overflow });
  await openIndex();
  m = await summary();
  ok('vrai : sommaire sans version', m.sub === 'Mise à jour installée, relance nécessaire' && !VERSION.test(m.section), m);
  ok('vrai : sommaire pas de débordement', m.overflow === 0, m.overflow);

  // 4. Travail en cours : un état, pas un numéro.
  r = await serve({ version: '2026.12.06', installed: '2026.12.06', restart_required: false, job: { status: 'running', message: 'Mise à jour de yt-dlp…' }, last_update_at: null });
  ok('en cours : sous-titre', r.sub === 'Mise à jour en cours…', r.sub);
  ok('en cours : aucune version', !VERSION.test(r.section), r.section);

  // 5. Erreur : le message du serveur, tel quel, et rien d’autre.
  r = await serve({ version: '2026.12.06', installed: '2026.12.06', restart_required: false, job: { status: 'error', message: 'PyPI ne répond pas. Réessaie plus tard.' }, last_update_at: null });
  ok('erreur : sous-titre', r.sub === 'PyPI ne répond pas. Réessaie plus tard.', r.sub);
  ok('erreur : aucune version', !VERSION.test(r.section), r.section);

  await p.unroute('**/api/settings');
  await openAvance(true);
  ok('aucune erreur JavaScript', errors.length === 0, errors);
  await ctx.close();
  return { checks, failed: checks.filter((c) => !c.pass).length };
}
