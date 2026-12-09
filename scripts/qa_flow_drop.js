// Parcours du dépôt d’un dossier sur la fenêtre (C2), côté page, sans la coque : un faux pont
// `melosNative` est posé avant le chargement de l’application, exactement comme le vrai (mêmes noms,
// même `_drop`), puis on l’appelle comme le fait la coque.
//
//   <python> -m melos --port 8833 --data-dir … --music-dir …   (bibliothèque vide au départ)
//   playwright-cli -s=<s> run-code --filename=scripts/qa_flow_drop.js
//
// Le dossier déposé est passé en tête du fichier (DOSSIER). Chaque règle est un `assert` : une règle
// cassée arrête le parcours sur une erreur qui la nomme. Il échoue si `importDropped` cesse d’écarter
// une adresse distante, s’il n’ouvre pas la feuille sur un dossier local, ou si le dépôt ne mène pas à
// la bibliothèque.

async (page) => {
  const BASE = 'http://127.0.0.1:8833';
  const DOSSIER = '__DOSSIER__';
  const log = [];
  const assert = (ok, message) => { if (!ok) throw new Error(message); };
  const browser = page.context().browser();

  const ctx = await browser.newContext();
  // Le pont de la coque, avant le premier octet de la page : mêmes propriétés que MelosApp.swift.
  await ctx.addInitScript(() => {
    const pont = {
      platform: 'macos',
      onDrop: null,
      _n: 0,
      _cb: {},
      _resolve(id, value) { const cb = this._cb[id]; delete this._cb[id]; if (cb) cb(value); },
      _drop(paths) { return typeof this.onDrop === 'function' ? this.onDrop(paths) : 'unready'; },
      pickFolder() { return new Promise((resolve) => { const id = ++this._n; this._cb[id] = resolve; window.webkit.messageHandlers.melos.postMessage({ type: 'pickFolder', id }); }); },
      openExternal() {},
    };
    window.melosNative = pont;
    // La coque pose le pont avant la page ; sans lui, le module attend un handler de messages.
    window.webkit = window.webkit || { messageHandlers: { melos: { postMessage() {} } }, messageHandlers: {} };
    window.webkit.messageHandlers = window.webkit.messageHandlers || { melos: { postMessage() {} } };
    window.webkit.messageHandlers.melos = window.webkit.messageHandlers.melos || { postMessage() {} };
  });

  const p = await ctx.newPage();
  const errors = [];
  p.on('pageerror', (e) => errors.push(String(e)));
  // On part d’une autre vue : le dépôt doit mener à la bibliothèque tout seul.
  await p.goto(`${BASE}/?dev#/recherche`, { waitUntil: 'load' });
  // La coque interroge la page dès le premier rendu : elle peut répondre « unready » une seconde.
  await p.waitForFunction(() => typeof window.melosNative?.onDrop === 'function', null, { timeout: 8000 });
  log.push({ etape: 'départ', route: await p.evaluate(() => location.hash) });

  // 1 · Une adresse distante se refuse : rien ne s’ouvre, rien ne part.
  const distant = await p.evaluate(() => window.melosNative._drop(['https://example.com/x']));
  assert(distant === 'refused', `une adresse distante n’est pas refusée (réponse : ${distant})`);
  const vide = await p.evaluate(() => window.melosNative._drop([]));
  assert(vide === 'refused', `un dépôt vide n’est pas refusé (réponse : ${vide})`);
  await p.waitForTimeout(300);
  const ouvertApresRefus = await p.evaluate(() => !!document.querySelector('dialog, .sheet, [role="dialog"]'));
  assert(!ouvertApresRefus, 'un refus a quand même ouvert une feuille');
  log.push({ etape: 'refus', distant, vide });

  // 2 · Un dossier local : la feuille s’ouvre, l’import part, la vue devient la bibliothèque.
  const answer = await p.evaluate((dossier) => window.melosNative._drop([dossier]), DOSSIER);
  assert(answer === 'started', `un dossier local ne démarre pas l’import (réponse : ${answer})`);
  await p.waitForTimeout(1500);
  const apres = await p.evaluate(() => ({ route: location.hash, feuille: !!document.querySelector('[role="dialog"], .sheet, dialog') }));
  assert(apres.route.startsWith('#/bibliotheque'), `le dépôt n’a pas mené à la bibliothèque (route : ${apres.route})`);
  assert(apres.feuille, 'la feuille d’import ne s’est pas ouverte sur un dossier déposé');
  log.push({ etape: 'dépôt', answer, ...apres });

  // 3 · Le serveur a bien un travail, et les titres arrivent.
  const sp = await ctx.newPage();
  await sp.goto(`${BASE}/?dev#/reglages`, { waitUntil: 'load' });
  let job = null;
  for (let i = 0; i < 40 && !(job && job.status === 'done'); i += 1) {
    job = (await sp.evaluate(async (base) => (await (await fetch(`${base}/api/library/import`)).json()).job, BASE)) || job;
    if (!job || job.status !== 'done') await p.waitForTimeout(1000);
  }
  const total = await sp.evaluate(async (base) => (await (await fetch(`${base}/api/tracks?limit=1`)).json()).total, BASE);
  assert(job && job.status === 'done', `le travail d’import n’a pas abouti (${JSON.stringify(job)})`);
  assert(total > 0, 'aucun titre n’est arrivé après le dépôt');
  log.push({ etape: 'serveur', travail: job.status, titres: total });

  assert(errors.length === 0, `erreurs JavaScript : ${errors.join(' | ')}`);
  await ctx.close();
  return { ok: true, log };
}
