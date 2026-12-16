# AGENTS.md · Melos

Application musicale personnelle d’Aurélien : un seul processus Python sert une bibliothèque SQLite, un dossier de m4a et une interface web (PWA) au Mac et à l’iPhone, avec une coque macOS native autour du même serveur. Le nom Melos est figé.

À lire avant d’agir : `docs/00-cadrage.md` (décisions, mesures, pièges), `docs/ETAT.md` (ce qui marche et ce qui ne marche pas), `docs/contrat.md` (formes JSON partagées), `DESIGN.md` (système visuel). L’ordre de mission d’origine est `PROMPT.md`.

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
| Lancer (port 8642, toutes interfaces) | `./run.sh` |
| Tests (sans réseau) | `.venv/bin/python -m pytest` |
| Serveur de QA isolé | `.venv/bin/python -m melos --port 8766 --data-dir <scratch>/data --music-dir <scratch>/music` |
| Bibliothèque fictive de QA | `.venv/bin/python scripts/qa_library.py <scratch>/import` puis `POST /api/library/import` |
| Captures des 13 routes, iPhone et Mac | `playwright-cli -s=<s> run-code --filename=scripts/qa_capture.js` (réglages en tête du fichier) |
| Parcours réels scriptés | `scripts/qa_flow_play.js`, `qa_flow_library.js`, `qa_flow_follow.js` |
| Icônes (logo) | `python3 scripts/make_icons.py`, puis `playwright-cli -s=<s> run-code --filename=scripts/render_icons.js` (`ROOT` en tête du fichier) |
| App macOS, DMG, zip | `bash desktop/build.sh` (sortie dans `dist/`) |
| Publier une version | `./scripts/release.sh 0.2.0` (ou `patch`/`minor`/`major`) : version, tests, commit, tag, push, release par GitHub Actions |
| Suivre une release | `gh run watch`, `gh release view vX.Y.Z` |

Ports : 8642 pour le vrai Melos (jamais pour un essai), 8766 pour la QA navigateur, 8658 et 8659 pour la QA de l’app macOS. Aucun serveur ne doit tourner en fin de séance.

## Architecture

```
melos/                 serveur (Python 3.13, bibliothèque standard + yt-dlp, ytmusicapi, mutagen)
  __main__.py          CLI ; data_dir/pylib passe devant les paquets embarqués (mises à jour de yt-dlp)
  server.py            MelosApp, gestionnaire HTTP, relance par os.execv
  http.py              routeur, réponses JSON, fichiers avec Range (206/416)
  db.py, models.py     schéma SQLite (WAL), formes JSON Track/Album/Artist, garde de suppression
  dlqueue.py           file de téléchargements (données) ; downloader.py exécute (un fil, un job à la fois,
                       pause de la file au premier refus « not a bot », autre version si la vidéo est restreinte)
  search.py, scoring.py, ytmusic.py, deezer.py   recherche YouTube Music, score déterministe, Deezer
  updates.py           mise à jour depuis les releases GitHub (contrôle, zip, somme, remplacement)
  service.py           serveur permanent (LaunchAgent launchd) : tourne sans l’application
  library.py           import de dossier, requêtes de bibliothèque, likes
  credits.py           artistes principaux d’un album (album_credits, vue track_artists) : un album compte pour chacun
  album_merge.py       rattache le titre d’un invité à l’album de l’artiste du disque, d’après la tracklist du catalogue
  cache_prune.py       ménage quotidien : images distantes, réponses expirées du catalogue, dossiers de mise à jour
  offline.py           tailles avant transfert et témoin de ce que chaque appareil garde ; la musique gardée vit sur le téléphone (static/js/offline.js, static/sw.js)
  playlists.py, mixes.py, follows.py, spotify.py, settings.py
  scheduler.py         tâches de fond, une par minute au plus, chacune isolée (mix, radar, crédits, ménage…)
  routes/              une route par fonction, enregistrée par décorateur
static/                PWA : index.html, sw.js, manifest, css/melos.css, js/ (Preact + htm vendorisés, sans build)
desktop/               coque AppKit/WKWebView, Info.plist, build.sh (Python embarqué)
docs/                  cadrage, état, contrat, design/ (trois directions)
scripts/               QA : bibliothèque fictive, captures, parcours
tests/                 pytest ; fixtures audio et Spotify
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
