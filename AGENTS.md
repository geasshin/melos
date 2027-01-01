# AGENTS.md · Melos

Application musicale personnelle d’Aurélien : une seule architecture **100 % Melos Cloud** depuis le 1er janvier 2027 (l’ancien serveur local Python/SQLite est archivé sous le tag Git `v0.5.6`).

- **Backend unique** : Cloudflare Worker (`cloud/`) + D1 (SQLite/`fts5`) + R2 privé + Passkeys + Cron quotidien (`0 4 * * *`).
- **PWA unique** : `static/` (Preact + htm vendorisés, sans build, servie par Workers Static Assets).
- **Coque macOS native** : `desktop/MelosApp.swift` (AppKit/WKWebView), lit `~/.config/melos/cloud.json`, propose un écran natif de configuration, gère le glisser-déposer et la sélection de fichiers vers R2, et embarque l’agent Python d’ingestion (`melos.cloud_sync agent --interval 15`).
- **Moteur Python d’ingestion** : `melos/` ne conserve que ce qui doit tourner depuis l’IP domestique du Mac (recherche/scoring, `yt-dlp`, remux/loudness/pochettes, push et backup D1). Zéro serveur HTTP local, zéro SQLite applicatif.

À lire avant d’agir : `docs/CLOUD.md` (configuration et déploiement Cloudflare), `docs/ROADMAP.md` §15 (décisions), `DESIGN.md` (système visuel).

## État

Version 0.5.0, publiée le 16 décembre 2026 sur https://github.com/geasshin/melos (dépôt public) : la version qu’Aurélien laisse tourner un moment, détail et limites dans `docs/ETAT.md`. La bibliothèque réelle (environ mille titres) vit dans `~/Library/Application Support/Melos` et `~/Music/Melos` : aucune donnée de QA n’y entre, et elle ne se lit qu’en lecture seule. Les releases sont construites par GitHub Actions et installées par l’utilisateur depuis la page des releases ; l’app macOS sait se mettre à jour elle-même (Réglages › Version).

## Tenir la feuille de route

`docs/ROADMAP.md` est le document de travail du projet, pas une archive. Toute session qui touche au
code le lit d’abord et le met à jour ensuite, sans qu’on ait à le demander.

- **Commencer par §15** (décisions), puis **§9** (chantiers), puis **§10** (carnet de corrections). Les
  sections 1 à 8 sont le plan d’origine du 6 décembre : plusieurs de leurs entrées sont terminées, ce
  n’est pas une liste de tâches.
- **Un chantier terminé se marque fait** dans sa ligne, avec la version, la date et la preuve (test,
  mesure, capture). Sans preuve, l’entrée reste ouverte.
- **Une correction faite sort du carnet §10.** Sa ligne est supprimée, et le résultat s’inscrit dans
  `docs/ETAT.md` avec sa preuve. Le carnet se nettoie, il ne s’empile pas : une liste de 200 lignes dont
  150 sont faites ne dit plus rien.
- **Rien n’entre dans la feuille de route sans une observation réelle** : un défaut constaté, une
  mesure, une décision d’Aurélien. Une idée qui ne répond à rien se dit en conversation.
- **Une décision ne reste pas une option** : elle s’écrit dans §15 avec sa date et ce qu’elle engage,
  et les entrées qui en dépendaient sont ajustées dans la même passe.
- Une entrée devenue fausse ou sans objet se supprime, et le commit dit pourquoi.

## Commandes

| But | Commande |
|---|---|
| Agent d’ingestion Mac | `./run.sh` (ou `.venv/bin/python -m melos.cloud_sync agent --interval 15`) |
| Push de fichiers audio vers R2/D1 | `.venv/bin/python -m melos.cloud_sync push "/chemin"` |
| Sauvegarde JSON de D1 | `.venv/bin/python -m melos.cloud_sync backup` |
| Tests Python (ingestion + garde-fous UI) | `.venv/bin/python -m pytest` |
| Tests & typecheck Cloud Worker | `cd cloud && npm run typecheck && npm test` |
| Dev local Cloudflare Worker | `cd cloud && npm run dev` (port 8787) |
| Vérification Swift | `swiftc -typecheck desktop/MelosApp.swift -framework AppKit -framework WebKit -framework UserNotifications` |
| App macOS, DMG, zip | `bash desktop/build.sh` (sortie dans `dist/`) |
| Icônes (logo) | `python3 scripts/make_icons.py`, puis `playwright-cli -s=<s> run-code --filename=scripts/render_icons.js` (`ROOT` en tête du fichier) |
| Publier une version | `./scripts/release.sh 0.2.0` (ou `patch`/`minor`/`major`) : version, tests, commit, tag, push, release par GitHub Actions |
| Suivre une release | `gh run watch`, `gh release view vX.Y.Z` |

Ports : 8642 pour le vrai Melos (jamais pour un essai), 8766 pour la QA navigateur, 8658 et 8659 pour la QA de l’app macOS. Aucun serveur ne doit tourner en fin de séance.

## Architecture

```
cloud/                 Cloudflare Worker (Hono, D1, R2, WebAuthn Passkeys, Cron quotidien)
  src/                 index.ts, auth.ts, db.ts, deezer.ts, env.ts, passkey.ts, util.ts, routes/
  migrations/          schéma D1
  tests/               worker.test.ts (Vitest + SQLite/R2 en mémoire)
melos/                 agent d’ingestion Mac (zéro serveur HTTP, zéro SQLite applicatif)
  __main__.py          CLI ; data_dir/pylib passe devant les paquets embarqués (mises à jour de yt-dlp)
  cloud_sync.py        AgentContext, heartbeat, résolution, upload R2/D1, push_files, backup, migrate (ro)
  downloader.py        téléchargement yt-dlp pur + classification des refus plateforme
  scoring.py, ytmusic.py, deezer.py, text.py   recherche catalogue et score déterministe
  audio.py, loudness.py, covers.py, tags.py    remux m4a/AAC, EBU R128, pochettes, métadonnées
  config.py            chemins par défaut et détection ffmpeg/avconvert/JS runtime
static/                PWA : index.html, sw.js, manifest, css/, img/mixes/, js/ (Preact + htm, sans build)
desktop/               coque AppKit/WKWebView 100 % Cloud, Info.plist, build.sh (Python embarqué)
docs/                  CLOUD.md, ROADMAP.md, ETAT.md, DESIGN.md
tests/                 pytest (ingestion sans réseau + garde-fous statiques sur static/)
```

Données : `~/Library/Application Support/Melos` (base, pochettes, caches, journaux, `pylib`), musique `~/Music/Melos`. La CLI et l’app macOS lisent les mêmes : une seule bibliothèque.

## Invariants

- iOS ne lit pas l’Opus : tout fichier de Melos est un m4a/AAC non fragmenté. yt-dlp tourne sans ffmpeg (`fixup: never`), puis `audio.ensure_standard_m4a` remet le conteneur à plat (ffmpeg s’il existe, sinon `avconvert` de macOS).
- Le téléchargement part de l’adresse domestique du Mac, jamais d’un serveur loué.
- Un fichier importé ne se déplace, ne se renomme, ne se modifie ni ne se supprime jamais. La suppression d’un fichier n’est permise que s’il est géré par Melos (`managed = 1`) ou dans le dossier musique (`models.can_delete_file`).
- Le client ne parle qu’au Mac : pochettes distantes par `/api/image` (liste d’hôtes), audio par `/api/stream/<id>`.
- Une connexion SQLite par opération, jamais tenue pendant un appel réseau.
- Écritures refusées si l’en-tête Origin désigne un autre site.
- Aucune authentification par choix, mais une barrière réseau (`melos/access.py`) : la boucle locale et le tailnet (`100.64.0.0/10`, `fd7a:115c:a1e0::/48`) passent, le Wi-Fi local seulement si le réglage `lan_access` est ouvert (fermé par défaut), le reste reçoit un 403 `network_denied`. Toute nouvelle route passe par cette barrière sans exception.
- Données de QA et données réelles ne se mélangent jamais.
- Le lecteur est un seul `<audio>` (index.html), avec l’API Media Session ; jamais Web Audio (il ne joue pas écran verrouillé sur iPhone).
- Une mise à jour ne s’installe jamais sans clic : le contrôle est automatique, le remplacement du bundle ne l’est pas. Le remplacement vérifie la somme SHA-256 publiée par la release, décompresse avec `ditto` (jamais `zipfile`, qui détruit les liens symboliques du Python embarqué) et restaure l’ancien bundle en cas d’échec.
- Hors de l’application macOS (`MELOS_BUNDLE` absent), `/api/update/install` refuse : la mise à jour se fait par `git pull`.

## Serveur permanent

`melos/service.py` écrit un LaunchAgent `fr.aurelientrouble.melos.server` dans `~/Library/LaunchAgents` (KeepAlive, RunAtLoad, ThrottleInterval 10, journaux dans `~/Library/Logs/Melos/service.log`) et le charge avec `launchctl bootstrap`. L’app macOS sonde le port au lancement et s’y connecte, donc elle ne possède plus forcément le processus. Le serveur surveille aussi la version de son propre bundle (`melos/__init__.py` sur disque) et se relance par `execv` quand une mise à jour a remplacé les fichiers : sans ça, une mise à jour en place laisserait l’ancien code en mémoire jusqu’au prochain redémarrage.

Conséquence à garder en tête : un serveur permanent rend inutile un « bouton de réveil » dans la PWA, qui ne peut rien recevoir quand le serveur est arrêté. La bonne réponse à « relancer depuis le téléphone » est un serveur qui ne s’arrête pas.

## Publier

`main` est toujours publiable. Une release se crée uniquement par `./scripts/release.sh`, jamais par un tag posé à la main : le workflow vérifie que le tag correspond à `__version__` et que les tests passent avant de construire le DMG. Voir `docs/RELEASE.md`.

**Numérotation, décidée par Aurélien le 7 décembre 2026, mise à jour le 16 décembre.** La 0.5.0 est
sortie à sa demande ; on reste désormais dans le train `0.5.x` (`patch`), une release par lot vérifié,
aussi longtemps qu’il ne demande pas explicitement la `0.6`. `minor` et `major` ne se choisissent jamais
tout seuls : le passage à la version suivante est sa décision, pas une conséquence du nombre de commits.

**La direction artistique est définitive** (16 décembre 2026) : celle de l’application telle qu’elle
est, décrite par `DESIGN.md`. Une retouche part de l’existant ; on ne repropose pas les maquettes B ou C.

**La distribution reste non signée, et c’est décidé.** Aucun compte Apple développeur payant (décision d’Aurélien, 8 décembre 2026) : pas de notarisation, pas de passage à 99 $/an, et l’avertissement de macOS au premier lancement est assumé tel quel. Le premier lancement se fait par clic droit sur Melos › Ouvrir, puis l’app se met à jour toute seule depuis les releases. Une session qui propose de « régler l’avertissement » propose une dépense que le propriétaire a refusée.

Le dépôt est public : rien de personnel n’y entre (pas de bibliothèque musicale, pas de captures de la vraie bibliothèque, pas de secret Spotify). Les captures de `docs/captures/` viennent de la bibliothèque fictive `scripts/qa_library.py`.

## Conventions

- Code et identifiants en anglais ; messages pour l’utilisateur en français, apostrophe typographique ’, sans tiret cadratin.
- Erreurs d’API : `{"error": {"code", "message"}}`, message en français prêt à afficher.
- Interface : toute couleur, taille, rayon et durée passe par les jetons de `static/css/melos.css` (voir `DESIGN.md`). Pas de nouveau gabarit de vue : composer les briques de `static/js/ui.js`.
- Une vue = un fichier de `static/js/views/`. Les hooks d’état passent par `useStore` (`store.js`) ; un nouveau magasin d’état se crée avec `createStore`.
- Une modification de contrat (forme JSON, statut, code d’erreur) se reporte dans `docs/contrat.md` et dans les tests qui figent l’ancienne valeur.
- Après une modification de l’interface : `scripts/qa_capture.js` (aucun débordement, aucune erreur JavaScript), puis lecture des captures. Le service worker n’est pas enregistré quand l’URL porte `?dev`.

## Ce qui demande l’accord d’Aurélien

Tout déploiement, envoi, achat, publication (pas de dépôt GitHub public, pas de release), toute action sur un service externe avec un compte (Spotify, Tailscale, Apple). Les lectures publiques que l’application fait par fonction (YouTube Music, Deezer, page publique Spotify, PyPI pour yt-dlp) ne sont pas concernées.

## Pièges déjà payés

Feuille de route vide : les défauts réels se trouvent dans le journal du vrai serveur
(`~/Library/Application Support/Melos/logs/melos.log`, groupé par type) et dans la taille des dossiers
de données. Le bundle décompressé d’une mise à jour a des dossiers en lecture seule :
`shutil.rmtree(ignore_errors=True)` n’efface rien et ne dit rien (22 dossiers, 1,8 Go restés jusqu’à la
0.5.0). La sortie d’erreur du serveur ne garde que les avertissements : un message qu’un test ou la
coque doit lire dans `server.log` s’écrit en `warning`.

Voir `docs/00-cadrage.md` § « Les pièges mesurés » et le skill `melos-app`. Les plus coûteux du chantier du 6 décembre : un abonnement de composant posé après une restauration rapide (le mini-lecteur ne revenait pas après rechargement), le bouton d’effacement natif de `input[type=search]` sous WebKit, `run-code` de playwright-cli qui n’a ni `process` ni `require`, et l’ancien port 8765 de Sillon évité pour ne pas hériter d’un service worker périmé sur l’iPhone.
