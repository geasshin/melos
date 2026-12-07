// Parcours des Réglages : sections, textes retirés, erreur affichée sous le geste, bouton
// « Réparer le serveur » (A9). Sur la bibliothèque fictive, serveur de QA lancé sans bundle :
// GET /api/service est simulé (« installé, pas en marche »), POST /api/service/repair part au vrai
// serveur, qui refuse en 409 hors de l’application. Rend { checks, failed } ; failed doit valoir 0.
// playwright-cli -s=<session> run-code --filename=scripts/qa_flow_settings.js
async (page) => {
  const BASE = 'http://127.0.0.1:8766';
  const browser = page.context().browser();
  const checks = [];
  const ok = (name, pass, detail) => checks.push({ name, pass: !!pass, ...(detail !== undefined ? { detail } : {}) });
  const UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1';
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, userAgent: UA });
  const p = await ctx.newPage();
  const errors = [];
  // Une navigation coupe l’envoi de position du lecteur (POST /api/player) : WebKit le signale en
  // « access control checks ». Ce n’est pas une erreur des Réglages, on l’écarte.
  p.on('pageerror', (e) => { if (!/access control checks/.test(String(e))) errors.push(String(e)); });
  const api = (path, opts) => p.evaluate(async ([path, opts]) => { const r = await fetch(path, opts); return { status: r.status, body: await r.json().catch(() => null) }; }, [path, opts || {}]);
  const go = async (route) => { await p.goto(`${BASE}/?dev#${route}`); await p.waitForSelector('.set-col', { timeout: 8000 }); await p.waitForTimeout(400); };
  const text = () => p.evaluate(() => document.querySelector('#main').innerText);

  // 1. Page d’entrée : cinq sections, chacune mène à sa page.
  await go('/reglages');
  const links = await p.evaluate(() => [...document.querySelectorAll('.set-col a.li-link')].map((a) => [a.querySelector('.t').textContent, a.getAttribute('href')]));
  ok('cinq sections', links.length === 5, links);
  const pages = ['/reglages', ...links.map(([, href]) => href.replace(/^#/, ''))];

  // 2. Aucune page ne porte les textes retirés ni un nom de service.
  const forbidden = /Mot de passe|garde Melos actif|YouTube change souvent|n’as pas liké|titre du radar|YouTube|Deezer|Apple Music/;
  for (const route of pages) {
    await go(route);
    const t = await text();
    const m = t.match(forbidden);
    ok(`textes ${route}`, !m, m && m[0]);
    const sw = await p.evaluate(() => document.documentElement.scrollWidth === innerWidth);
    ok(`largeur ${route}`, sw);
  }

  // 3. Lecture : une durée refusée s’affiche dans la ligne, avec le message du serveur.
  await go('/reglages?s=lecture');
  await p.fill('.set-days input', '3');
  await p.click('.set-days button[type=submit]');
  await p.waitForTimeout(500);
  const refused = await p.evaluate(() => {
    const err = document.querySelector('.set-err');
    return err ? { text: err.textContent, sameRow: err.closest('.li') === document.querySelector('.set-days').closest('.li') } : null;
  });
  ok('durée refusée, message dans la ligne', refused && refused.sameRow && /entre 7 et 365/.test(refused.text), refused);
  await p.fill('.set-days input', '45');
  await p.click('.set-days button[type=submit]');
  await p.waitForTimeout(500);
  ok('durée enregistrée', (await api('/api/settings')).body.radar_days === 45);
  await p.evaluate(() => fetch('/api/settings', { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ radar_days: 30 }) }));

  // 4. Serveur permanent : installé, pas en marche → bouton Réparer ; le refus s’affiche dessous.
  let service = { available: true, enabled: true, running: false, pid: null };
  await p.route('**/api/service', (route) => route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(service) }));
  await go('/reglages?s=application');
  const repairBtn = p.locator('.set-service button', { hasText: 'Réparer le serveur' });
  ok('Réparer visible quand le serveur est arrêté', await repairBtn.count() === 1);
  if (await repairBtn.count()) {
    await repairBtn.click();
    await p.waitForTimeout(600);
    const err = await p.evaluate(() => { const e = document.querySelector('.set-service .set-err'); return e && e.textContent; });
    ok('refus du serveur affiché sous le bouton', err && /application Melos/.test(err), err);
  }
  // Une saisie faite dès l’ouverture de la page n’est pas réécrite par la valeur enregistrée : on
  // tape au moment même où le champ apparaît, avant que les effets de montage ne passent.
  await p.evaluate(() => {
    const mo = new MutationObserver(() => {
      const i = document.querySelector('.set-days input');
      if (!i) return;
      mo.disconnect();
      i.value = '3';
      i.dispatchEvent(new Event('input', { bubbles: true }));
    });
    mo.observe(document.body, { childList: true, subtree: true });
  });
  await p.goto(`${BASE}/?dev#/reglages?s=lecture`);
  await p.waitForSelector('.set-days');
  await p.waitForTimeout(400);
  const typed = await p.evaluate(() => [document.querySelector('.set-days input').value, !!document.querySelector('.set-days button[type=submit]')]);
  ok('saisie immédiate gardée', typed[0] === '3' && typed[1], typed);
  service = { available: true, enabled: true, running: true, pid: 42 };
  await go('/reglages?s=application');
  ok('pas de Réparer quand le serveur tourne', await p.locator('.set-service button', { hasText: 'Réparer' }).count() === 0);
  service = { available: true, enabled: false, running: false, pid: null };
  await go('/reglages?s=application');
  ok('pas de Réparer quand le serveur n’est pas installé', await p.locator('.set-service button', { hasText: 'Réparer' }).count() === 0);
  service = { available: false, enabled: false, running: false, pid: null };
  await go('/reglages?s=application');
  ok('aucun bloc serveur hors de l’application', await p.locator('.set-service').count() === 0);
  await p.unroute('**/api/service');

  // 5. Réseau : l’interrupteur suit le serveur, sa phrase change avec l’état.
  await go('/reglages?s=reseau');
  const before = (await api('/api/settings')).body.lan_access;
  await p.click('.switch');
  await p.waitForTimeout(500);
  const after = (await api('/api/settings')).body.lan_access;
  const sub = await p.evaluate(() => document.querySelector('.li .s').textContent);
  ok('Wi-Fi local basculé', after === !before && /Wi-Fi/.test(sub), sub);
  await p.click('.switch');
  await p.waitForTimeout(500);
  ok('Wi-Fi local rétabli', (await api('/api/settings')).body.lan_access === before);

  ok('aucune erreur JavaScript', errors.length === 0, errors.slice(0, 3));
  await ctx.close();
  return JSON.stringify({ failed: checks.filter((c) => !c.pass).length, checks });
}
