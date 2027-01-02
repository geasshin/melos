# État de Melos

Dernière mise à jour : 16 décembre 2026 ; la dernière version publiée est la 0.5.0, et tout ce que ce document marque fait y est, au plus tard. Ce document dit ce qui marche, avec sa preuve, ce qui ne marche pas ou n’a pas été vérifié, et ce qu’il reste à faire à la main.

## Ce qui marche

Chaque ligne a été exercée sur cette machine, pas seulement écrite.

| # | Point du brief | Preuve |
|---|---|---|
| 1 | Bibliothèque : import d’un dossier, métadonnées, pochettes, tris | Import de 32 titres fictifs en 7 s (8 artistes, 8 albums, pochettes intégrées, 1 format ignoré) ; réimport = tout « inchangé » ; `tests/test_library.py` (16 tests) |
| 2 | Recherche YouTube Music, bon résultat, m4a/AAC, lecture immédiate | Recherche réelle « Kevin MacLeod Monkeys Spinning Monkeys » : 9 résultats, meilleur = piste officielle ; **appui → lecture en 2,6 s**, fichier AAC non fragmenté ; « Live and Let Die » non pénalisé, Radio Edit derrière l’album (`tests/test_scoring.py`, 33 tests) |
| 3 | Lecteur : audio HTML, Media Session, file, suivant, précédent, aléatoire, répétition, volume, progression | Parcours WebKit : lecture, suivant, précédent, aléatoire, répétition, enchaînement automatique en fin de titre ; reprise au rechargement (même titre, même position) ; volume sur Mac (iOS l’ignore, le curseur disparaît) |
| 4 | Playlists : création, renommage, ajout, retrait, réordonnancement | Parcours : création, deux ajouts, montée d’un titre, renommage, retrait ; playlist Radar verrouillée (409) |
| 5 | Mix du jour renouvelés chaque jour | Depuis D9, un seul « Mix quotidien » fait d’un mélange, à côté de « Nouveautés » et « En boucle » (ligne D9 plus bas) ; une encre par mix ; déterministe le même jour, différent le lendemain (`tests/test_mixes.py`, `tests/test_daily_mix.py`) |
| 6 | Artistes et albums : pages, discographie, album entier | Page artiste réelle (Kevin MacLeod) : 4 titres en bibliothèque, 100 albums Deezer, suivi ; album de QA : 4 titres, lecture en cours, en-tête complet |
| 7 | Suivi d’artiste, nouveautés Deezer, playlist radar, suppression à 30 jours sans like | Suivi réel (Deezer id 982875, dernière sortie 2026-05-15) ; vérification radar réelle : 1 artiste contrôlé, 0 nouveauté ; rétention mesurée sur 3 titres vieillis : 4 jours restants, 27 jours, « Gardé » pour un liké (`tests/test_follows.py`) |
| 8 | Likes : le like garde, son retrait propose la suppression | Like puis retrait : la feuille propose « Garder le morceau » ou « Supprimer le fichier », et refuse la suppression d’un fichier importé hors du dossier musique |
| 9 | PWA : manifeste, icône, installable, plein écran, reprise | Manifeste et icônes servis ; service worker actif sur localhost, coque ouverte hors ligne avec le bandeau « Le Mac ne répond pas » ; reprise de lecture vérifiée |
| 10 | Réglages : dossier musique, espace, mise à jour yt-dlp | Écran complet : dossier (changement validé, chemin non inscriptible refusé), jauge d’espace avec légende, yt-dlp 2026.12.06 avec mise à jour (vérifiée contre PyPI au premier lancement) et relance (coupure mesurée de 200 ms) |
| 11 | Import Spotify : lien, choix, même recherche, CSV sans identifiants | CSV Exportify de 3 titres libres → 3 téléchargements terminés en 14 s dans une playlist au même nom ; lien public réel (playlist de test Spotify) → 5 titres lus, propriétaire et pochette |
| 12 | Application macOS : icône, Dock, DMG, même serveur, pas de second backend | `dist/Melos.app` 65 Mo, DMG 44 Mo, SHA256 vérifiés ; lancement réel : prête en 500 ms, `*:8658 LISTEN`, interface chargée dans la fenêtre (journal des requêtes de la WKWebView), quittée proprement sans processus restant ; Python 3.13 embarqué, vérifié seul hors de l’app |

| 13 | Distribution : dépôt GitHub, release construite par Actions, installation depuis la page des releases, mise à jour depuis l’app | Workflow `.github/workflows/release.yml` (tests, DMG, zip, SHA256, release) ; Réglages › Version contrôle l’API GitHub, télécharge le zip, vérifie la somme et remplace le bundle (`tests/test_updates.py`, 18 tests dont un vrai remplacement de dossier) |

| 14 | Sécurité : barrière réseau, Wi-Fi local fermé par défaut, interrupteur explicite | Le serveur refuse tout client hors boucle locale et tailnet (403 `network_denied`) ; l’interrupteur Réglages › Sécurité ouvre ou ferme le Wi-Fi local, et l’adresse Wi-Fi n’apparaît dans les réglages que lorsqu’il est ouvert (`tests/test_access.py`, 9 tests) |

| 15 | Serveur permanent : Melos tourne sans l’application et se relance seul | LaunchAgent launchd (`melos/service.py`) : `bootstrap`, `SIGKILL` puis relance mesurée en 25 s avec un throttling de 30 s, désinstallation propre, port libéré ; surveillance de version du bundle (`tests/test_service.py`, 9 tests) |

| 16 | Accès aux options d’un titre sur les deux plateformes | `⋯` visible à 45 % sur Mac, pleine opacité sur iPhone, menu présent sur le mini-lecteur et la barre du Mac, appui long de 450 ms mesuré, tap suivant intact ; captures et mesures WebKit du 6 décembre |

| 17 | Récapitulatif de l’année (calcul seul depuis H6) | `melos/stats.py` + `GET /api/stats` ; la vue d’origine, retirée de l’interface le 9 décembre, dort dans `docs/wrapped/recap.js` : huit cartes (dont habitudes, artiste par mois), playlist « 2026 » figée, partage en PNG 1080 × 1350 en prototype, 12 tests à chiffres écrits à la main, mutation vérifiée sur la règle de découverte, aucune erreur JavaScript |

| 18 | Navigation précédent, suivant, recherche | barre en haut de chaque écran, historique indexé dans `history.state` ; mesuré en WebKit sur quatre navigations, états des boutons corrects, aucune erreur JavaScript |

| 19 | Recherche : bonne version en premier | banc `scripts/qa_search_bench.py` : 25 premiers justes, 2 radio edits, 0 faux sur 27 morceaux réels ; deux entrées du banc corrigées car elles nommaient des morceaux inexistants |
| 20 | Album téléchargé dans l’ordre | tri disque puis piste partagé par la file et la vue, charge utile mélangée, 4 tests dont la neutralisation du tri fait échouer |
| 21 | Import Spotify : messages exacts | playlist privée (page réelle), mur de connexion, playlist vide, panne réseau ; 8 cas, code et message vérifiés |
| 22 | Paroles synchronisées | `GET /api/tracks/<id>/lyrics` + feuille « Paroles » qui suit la lecture ; 1,6 s au premier appel, 2,5 ms au second (cache), 100 lignes sur « One More Time », 19 tests |
| 23 | Mix personnels (backend) | `melos/custom_mixes.py` + 4 routes + schéma ; 10 titres likés de deux artistes seulement, jour identique = même liste, jour suivant = autre ordre, repli signalé, 8 tests |
| 24 | Navigation précédent, suivant, recherche | voir ligne 18 |

| 25 | Hygiène du serveur permanent | PRAGMA vérifiés, WAL borné à 16 Mo puis remis à 0, pochettes plafonnées avec éviction, journal tournant à 5 Mo × 3, 5 tests |
| 26 | ~~Radio à partir d’un titre~~ | **Retirée** : peu utile, remplacée par la boucle de file. Ses 13 tests sont supprimés |
| 27 | ~~Playlists à règles~~ | **Retirées le 7 décembre** (décision D1) : code, table, routes, vue et tests partent ; la migration 9 supprime la table et, s’il y en avait, le dit une fois à l’écran par une notice (`/api/notices`). Retirer le `DROP` fait échouer neuf tests de migration |
| 28 | Historique d’écoute | pagination sans doublon, playlist depuis l’historique idempotente, 8 tests |
| 29 | Sauvegarde | archive datée avec manifeste, copie sans corruption avec écrivain ouvert, 5 archives gardées, 14 tests |
| 30 | Mix personnels à l’écran | création par artistes filtrés, apparition sur l’accueil, lecture mesurée en WebKit |

| 31 | Recherche locale plein texte | FTS5 insensible aux accents, 0,4 ms sur 10 001 morceaux contre 21,9 ms, index maintenu par déclencheurs, 15 tests |
| 32 | Métadonnées corrigeables | `PATCH /api/tracks/<id>`, chemin et fichier inchangés (vérifié par taille et mtime), 26 tests |
| 33 | File d’attente persistée | `GET`/`PUT /api/queue`, identifiants disparus écartés, index borné, 14 tests |
| 34 | Contrôle quotidien des mises à jour | `check_due` vrai une fois puis faux 20 h, tentative et succès séparés, aucun appel d’installation, interrupteur vérifié dans les réglages |

| 35 | Recherche instantanée en répétition | cache de dix minutes : 1,96 s à froid puis 6 ms et 4 ms sur le vrai serveur, mêmes 10 candidats, `cached: true`, 13 tests |
| 36 | Fichiers manquants et orphelins | `GET /api/health/files`, oubli sélectif sans toucher au disque, 19 tests |
| 37 | Export M3U et CSV | playlists et albums en pièce jointe, titres à virgule intacts, morceau sans fichier sauté, 15 tests |
| 38 | Correction des informations | feuille dans le menu d’un titre ; titre changé de « Après minuit » à « Titre corrigé », chemin du fichier identique, index plein texte à jour |

| 39 | Fichiers qui ne sont pas le bon morceau | garde de cohérence avant téléchargement (titre, artiste, durée) et contrôle `GET /api/library/verify` ; sur la bibliothèque réelle, 2 morceaux sur 21 pointés : « Autre monde » (vidéo « Le monde ou rien ») et « Cœurs » (vidéo « Recherche du bonheur ») |

| 40 | Écoute de passage, la bibliothèque étant les likes | Toucher un titre l’écoute sans l’aimer : il sort des listes et de la recherche locale, reste dans son album grisé, et la rétention l’efface au bout de 30 jours (relancés par une écoute, un like, une playlist ou un import) ; mesuré sur le serveur de QA : libération de 32 imports par la migration, retrait d’un titre de `/api/tracks` après unlike, présence conservée dans l’album |
| 41 | Artistes dans la recherche | « PNL » rend une pastille « PNL » ; l’appui ouvre `#/artiste/9` (0 titre en bibliothèque), 10 populaires Deezer et 11 albums de discographie, sans erreur JavaScript ; l’image d’artiste est stockée une seule fois |
| 42 | Fiche d’un album Deezer | `#/disque/11524812`, 17 pistes dans l’ordre officiel (mesuré sur la vraie API : Deezer ne donne pas de numéro, l’ordre reçu fait foi), tout télécharger ou titre par titre, titres déjà présents reconnus par ISRC ou titre et artiste |
| 43 | Bibliothèque : une rangée de filtres, tri dans un menu, playlists réunies | Mesuré en WebKit, 390 × 844 et 1280 × 860 : quatre onglets et un bouton de tri, aucun débordement ; « Nouvelle playlist » propose playlist ou playlist à règles ; mode « Ajouter des titres » coché en base après appui |
| 44 | Ordre des menus ⋯ | Une seule règle pour tous les menus (`static/js/menu-order.js`, appelé par `sheets.js`) : écouter, garder, aller ailleurs, modifier, exporter, puis l’action destructive seule, en dernier, derrière un trait. `scripts/qa_flow_menus.js` relève 19 menus à l’écran en 402 × 874 et 1440 × 900, dans WebKit et dans Chromium, tous dans l’ordre (l’album du catalogue demande le réseau et n’a pas été relevé) ; mutation à l’écran (tri neutralisé, « Supprimer l’album… » remis au milieu de la source) : 12 menus en échec ; tri neutralisé seul : 3 tests sur 6 en échec. 6 tests, dont l’obligation pour tout nouveau menu de s’inscrire dans `tests/test_menu_order.py` |
| 45 | Un transfert arrêté le dit | Les trois arrêts non demandés (le Mac ne répond plus, l’app suspendue par l’iPhone, un titre manquant) donnent la même ligne d’état sur l’écran « Sur cet iPhone » : « Transfert interrompu · 4 titres restants », Reprendre, jauge éteinte ; la marque de la collection passe à l’icône d’alerte (« 0/4 », « 3/4 ») et le titre manquant reste dit d’un lancement à l’autre. Le Mac revenu, tout repart seul. Parcours `scripts/qa_flow_transfer_halt.js` en 402 × 874 : six phases vertes dans Chromium, cinq dans WebKit (le relancement n’y est pas mesurable : WebKit de Playwright vide les réserves à chaque rechargement, code d’avant D7 compris). L’état paraît moins de 2 s après l’arrêt du Mac, une douzaine de secondes après le début d’un flux muet (seuil : 10 s sans un octet), et entre 0,5 et 4 s après un retour au premier plan (délai réglé à 1,5 s). Mutations : état jamais affiché, le parcours échoue (1 contrôle sur le flux muet, 5 sur le titre manquant) ; sans le délai court au retour au premier plan, 3 contrôles échouent. Parcours hors ligne existant toujours vert (fresh, torn, break, library : 32 titres sur 32, aucun fichier partiel) |
| 46 | Menus ⋯ ancrés, clic droit partout (H7) | Tous les ⋯ ouvrent un menu collé à leur bouton, centré sur lui ou décalé contre la marge de 8 px, en dessous s’il y a la place et sinon au-dessus, sans voile ni page bloquée (`Popover`, `static/js/sheets.js`) ; Échap le ferme et rend le focus au bouton, un clic ailleurs le ferme sans rien lancer, un défilement le ferme. Le clic droit ouvre le même menu à partir du pointeur (ligne de titre, ligne de la file, en-tête de page, barre de lecture, mini-lecteur) et ne laisse le menu du système qu’aux champs de saisie. `scripts/qa_flow_menu_pop.js` : 20 contrôles verts en WebKit et en Chromium, iPhone 402 × 874 et Mac 1440 × 900 (barre de lecture, lecture plein écran, ligne d’album, fiche artiste, ligne au ras du lecteur, ligne au milieu, dernière ligne de la file, clavier, balayage de 105 à 108 clics droits) ; mutations : feuille remise 18 contrôles sur 20 en échec, clic droit laissé au système 2, menu toujours en dessous 5. `tests/test_menu_anchor.py` (tout ⋯ porte `aria-haspopup="menu"`, mutation vérifiée). Géométrie au repos identique à `main` (40 mesures, même machine, même dossier). Limite : sur iPhone, un menu de titre ouvert depuis le milieu de l’écran défile dans sa boîte, 76 px cachés au pire (`docs/design-pass.md`) |
| 47 | « Toute la bibliothèque » sur l’iPhone suit les cœurs (17 décembre 2026, sur `main`, pas publié) | Une fois mise, la collection se recalcule depuis le Mac (`syncLibrary`, `static/js/offline.js`) à l’ouverture de l’app, au retour du Mac, au retour au premier plan et après chaque changement de la bibliothèque : les nouveaux aimés entrent dans la file de transfert habituelle, les titres dont le cœur est retiré quittent l’appareil s’ils ne sont gardés par rien d’autre ; une liste vide renvoyée par le Mac ne vide rien. Parcours `scripts/qa_flow_follow_library.js` en Chromium 402 × 874, service worker actif : 11 contrôles verts (29 titres mis, cœur posé dans l’app, cœur posé sur le Mac puis retour au premier plan, cœur retiré, fichier sorti de la réserve, titre d’un album gardé conservé, liste vide sans effet, cœur posé app fermée arrivé à la réouverture, aucun texte nouveau, aucune erreur JS). Cinq mutations vues rouges, fichier restauré à l’octet : sans le retrait, sans le déclencheur des changements de bibliothèque, sans celui de l’ouverture, sans celui du retour au premier plan, sans la garde de la liste vide. Non vérifié sur l’iPhone réel |

Autres preuves transverses : **1 312 tests** sans réseau (`pytest`), 24 routes capturées en iPhone 402 × 874 et Mac 1440 × 900 (48 captures) sans débordement ni erreur JavaScript, la référence de géométrie sans écart sur 40 mesures, trois téléchargements réels de titres sous licence Creative Commons, requêtes Range vérifiées en 206 et 416.

## Train 0.3.x, du 6 au 7 décembre

Chaque point a été exercé sur une bibliothèque jetable ou sur une copie de la vraie ; aucun n’est une intention.

| Version | Ce qui a changé | Preuve |
|---|---|---|
| 0.3.1 → 0.3.5 | Écoute sans surprise : la bonne version est servie ou le refus est explicite ; morceaux inservables grisés (`unavailable_tracks`, schéma 6) ; tracklist d’album complète même sans fichier ; en-tête d’album sans encart | Parcours WebKit, 15 refus mesurés sur *Deux frères* |
| 0.3.6 → 0.3.7 | Aucun nom de service dans l’interface ni dans les erreurs serveur ; « Catalogue » remplace « YouTube Music » | 14 routes × 2 tailles, 0 mention restante ; message de recherche hors ligne neutralisé en 0.3.15 |
| 0.3.8 | Pochette d’album carrée ou rien (une vignette 16:9 avait été enregistrée), réparée à la lecture ; durée d’album = tracklist publiée (8 min → 1 h 38) | `sips` 400 × 225 → 640 × 640 ; 5908 s mesurées |
| 0.3.9 | Un clip officiel plus long que la piste d’album est la même chanson (tolérance +75 s / +25 %, jamais plus court) ; un refus avec candidats n’est plus une absence (TTL 7 jours) ; schéma 7 | 15 titres : 3 repartent, 11 réellement absents ; téléchargement prouvé (`5bV2KYNWDZA`, 332,997 s) |
| 0.3.10 → 0.3.13 | Un titre se lance d’un clic : le numéro devient lecture au survol, un titre absent se télécharge et se joue, la flèche de téléchargement laisse la place à un cœur ; un album s’aime pour lui-même (schéma 8, `POST /api/albums/<id>/like`), sans aimer ses morceaux ; « Téléchargé » n’est plus annoncé « dans ta bibliothèque » | Clics réels en WebKit : lecture sans nouveau job, like mesuré, album retiré puis remis dans la grille |
| 0.3.14 | Passe design d’Opus 5.5 : boutons d’attente à largeur stable, cibles de 44 px au doigt, gouttière du Bilan, en-tête « Mes mix », pastilles de compte | 20 routes × 2 tailles, `docs/design-pass.md` |
| 0.3.15 | Feuilles alignées sur leur titre, `.small` défini, minuteur qui montre son choix, sélection visible, Tab qui reste dans la feuille, page « introuvable » sur un 404, focus clavier d’une ligne | 12 feuilles × 2 tailles, 0 Tab sur 14 hors de la feuille, `docs/design-pass.md` |

## Vague du 7 décembre, branche `roadmap/integration` (publiée)

Chaque ligne a sa preuve ; « vérifié par l’orchestrateur » veut dire que la règle a été retirée du code, que son test a échoué, puis qu’elle a été remise.

| Point | Ce qui a changé | Preuve |
|---|---|---|
| C-28, D1 | Playlists à règles retirées, notice à l’écran si la migration en supprime | `tests/test_migration_9.py`, `tests/test_notices.py` ; `/api/smart-playlists` répond 404 |
| C-38, R4 | Chaque schéma de 1 à 8 migre jusqu’au schéma courant sans perdre une ligne ni une valeur, et une seconde initialisation ne change rien | `tests/test_migrations.py` (DDL de chaque version recopié de l’historique Git, `tests/fixtures/schemas/`) ; retirer la mise à jour des albums aimés ou la copie des titres dans les écoutes fait échouer 7 et 4 tests |
| A5, D2 | Supprimer un fichier le met à la corbeille du Mac | voir la ligne A5 de la feuille de route ; essai réel, fichier retrouvé dans `~/.Trash` |
| A2, A3 | Job interrompu repris, disque plein et fichier illisible refusés | `tests/test_files.py` |
| B1, B2, B3 | Restauration depuis l’app après vérification, sauvegarde hebdomadaire | `tests/test_backup.py` (34 tests), restauration réelle au curl |
| A8, A9, A11, C3, C5 | Discographie paginée (Radar sur une page), route de réparation du serveur, adoption d’un fichier, doublons par lien symbolique, filtre par artiste côté serveur | `tests/test_deezer.py`, `test_service.py`, `test_library.py`, `test_follows.py` |
| P1, P3, P4, P7 | Banc de 2 000 et 5 000 titres, temps des routes de lecture, réveils au repos | `docs/perf.md` |
| A7 | L’état d’un import ou du radar survit à un redémarrage, et se relance d’un appui | Au démarrage, un import ou une vérification du radar coupés reviennent `interrupted` avec leur dossier ; à l’ouverture de l’app (ou au retour du Mac, page restée ouverte), un toast le dit avec **Relancer** et une croix, et attend le geste. Relancer suit le travail à l’écran (« Import de X en cours · 640 sur 1 280 ») puis dit le résultat ; un dossier disparu est refusé par son nom (`422 job_not_resumable`), message affiché tel quel. Parcours réel du 8 décembre sur un serveur d’essai : import de 1 280 fichiers tué à 1 050, redémarrage, Relancer au doigt à 402 × 874, `running` puis `done` côté serveur (230 ajoutés, 1 050 déjà là), notice retirée ; refus sur un dossier supprimé (rien d’importé : 1 980 titres avant et après) ; radar relancé jusqu’à `done`. `tests/test_jobs.py` (19 tests), `tests/test_notices.py` ; cinq mutations. L’acquittement d’une notice dont l’identifiant porte « : » ne retirait rien : corrigé. Limite : la relance relit tout le dossier |
| A10 | Le volume est nivelé vers le bas | `tests/test_loudness.py` (15 tests) ; deux titres à 12 dB d’écart ramenés à 5,8 dB, valeur appliquée lue dans le navigateur ; sur iPhone, sans effet (Safari ignore le volume d’un média) |
| J1, J2, J3 | Un seul import pour un dossier ou des fichiers ; un dossier cohérent rejoint la fiche du catalogue ; le vrac reste du vrac | `tests/test_library.py` (15 tests de plus) ; jamais exercé contre le vrai catalogue |
| D2, D3, D4 | Le mois, « En boucle », les découvertes de la semaine, la recherche par paroles | `tests/test_stats.py`, `test_mixes.py`, `test_discoveries.py`, `test_lyrics_search.py` |
| A6, A12, C1, C4, C-29, C-30 | Relier un fichier ou un dossier déplacé, corriger un album, fusionner deux artistes, choisir une pochette ou l’image d’une playlist | `tests/test_meta.py` (62 tests) ; essai réel : 32 fichiers reliés après renommage du dossier, pochette posée sans toucher au fichier audio |
| G3, R1 | Un test par route et par code d’erreur, et le contrat écrit tenu par le code | `tests/test_contract.py` (110 routes, 189 cas d’erreur), `tests/test_contract_doc.py` ; inventaire des routes dans `docs/contrat.md` ; trois défauts trouvés et corrigés : `/api/library/verify` rendait 500, le verrou du Radar ne couvrait pas l’ajout de morceaux, le seuil de disponibilité changeait de format d’horodatage |
| R3 | Les trois règles sensibles restantes prouvées par mutation | `tests/test_availability.py`, `tests/test_core.py`, `tests/test_files.py` ; cinq mutations rapportées dans `docs/verification.md` |
| P5 | L’import de 500 fichiers mesuré | `docs/perf.md` §5 ; 0,28 s de médiane, mémoire stable, aucune correction justifiée |
| E1, E2, C-25 | Menu Lecture et raccourcis, notification de fin de téléchargement, avis de mise à jour dans la coque macOS | build `desktop/build.sh`, application lancée sur un dossier jetable ; menu lu par l’accessibilité, Recherche ouverte par le menu, volume lu par `/api/player` ; notification refusée hors `/Applications` (voir E3) |
| C-21, C-23, C-24, C-32i, A9, A13 | Réglages en sections | cinq pages chargées à 1440, `scrollWidth` égal à `innerWidth` partout, zéro erreur JS ; les textes retirés n’existent plus dans `static/` |
| — | La mise à jour en place ne peut plus effacer l’application | `SWAP_SCRIPT` copie dans `Melos-nouveau.app`, vérifie signature et exécutable, puis échange par deux renommages ; cinq tests, dont un qui casse la copie et exige que l’application reste intacte. La 0.4.0 avait supprimé `/Applications/Melos.app` le 7 décembre à 18 h 04 |
| — | Barre de lecture du Mac | le titre, les options puis le cœur forment un bloc à gauche : le texte ne prend que sa largeur, les deux icônes le suivent à 12 px (titre court : 75 px plus près qu’avant), aucun débordement avec un titre long |
| C-39 | Fermeture de l’app macOS | cinq tests ; un vrai serveur sous-processus lancé avec `MELOS_PARENT_PID` meurt seul en moins de 10 s, le même sans la variable survit ; mutation sur `parent_alive` : 2 tests rouges |
| G4 | Styles en ligne des vues | 129 → 18 `style=${…}`, toutes calculées ; `qa_compare.py` : zéro écart de géométrie, 42 captures sans débordement ; jeton `--danger-soft` ajouté |
| P8 | Espace disque annoncé | Réglages › Musique dit « 147 Go libres », avertit sous 5 Go ; décision testée à l’octet, mutation du seuil vérifiée |
| C-18 | Textes qui documentaient le moteur | cinq passages supprimés, cinq chaînes interdites par `tests/test_settings_texts.py` |
| P3 | Première peinture de la Bibliothèque | 104,5 ms médiane à 2 000 titres, 124,2 ms à 5 000 en 390 px ; `docs/perf-liste.md` et `scripts/measure_first_paint.js` |
| G2 | Référence de géométrie | régénérée le 7 décembre après les réglages : elle annonçait 64 écarts sur `/reglages` (8 sections devenues 1) ; nouvelle capture, puis « Aucun écart » sur une seconde capture |
| — | Effets du lot iPhone sur le Mac | sans déplacer un pixel : la ligne d’un artiste dit « titres likés » avec son cœur, le menu d’une playlist vide n’offre plus export ni file d’attente, « Réordonner » n’apparaît qu’à partir de deux titres. Le rectangle « PLAYLIST » et « N titres en téléchargement » restent sur le Mac |
| J2 | Albums importés reliés au catalogue, essayé pour de vrai | sept cas contre l’API publique ; deux défauts corrigés (mention d’édition dans la requête, année d’une réédition dans le titre comparé), puis Play, Discovery remasterisé et Nevermind 20e anniversaire reliés au bon disque ; trois tests, deux mutations |
| P4 | Recherche mesurée de la frappe à l’écran | aucune requête par touche ; local en 300 ms après la dernière touche mais souvent déjà affiché avant ; catalogue 1,5 s de médiane sur le réseau (`docs/perf.md` §8) |
| J1 | Importer, d’un seul geste | une feuille « Importer » pour un dossier ou des fichiers, partout où l’on importait ; prouvé au doigt sur un serveur vierge (2 fichiers, puis le dossier : 30 ajoutés, 2 inchangés) ; référence de géométrie réenregistrée pour le seul libellé renommé |
| D1 | File d’attente réordonnable | une poignée par titre à suivre, au doigt, à la souris et au clavier, sur la page File, le panneau du Mac et le lecteur plein écran de l’iPhone ; le lecteur ne se ferme plus quand on glisse un titre vers le bas. Trois mutations ; 1 283 tests, référence de géométrie sans écart, 46 captures |
| H3, H2, H4 | Le panneau du Mac tient une page, et reçoit les titres qu’on y glisse | à partir de 1 100 px, un album ou une playlist s’ouvrent à droite (clic droit puis « Ouvrir dans le panneau », ou ⌥-clic) pendant que la page du centre reste où elle est ; le panneau garde sa page en changeant de page et au rechargement. Une playlist ouverte là reçoit les titres glissés depuis la page centrale, ou ajoutés par « Ajouter à « Nom » » dans le menu ⋯ ; un album n’accepte rien. Parcours `scripts/qa_flow_panel.js` : 34 contrôles sur 34 en WebKit et en Chrome à 1440 × 900, souris réelle, ajouts lus côté serveur. Quatre mutations : dépôt qui n’ajoute rien, dépôt accepté hors du panneau, panneau fermé au changement de page, clic droit sur le nom d’album d’une ligne (le panneau prenait le menu du titre : corrigé). Référence de géométrie sans écart panneau fermé ; 46 captures sans débordement ni erreur JS ; panneau ouvert, douze routes à 1 440 et 1 180, rien ne passe sous le panneau. Limites : les lignes de la page d’un album, de la fiche catalogue et de la page File ne se glissent pas ; une piste absente jouée depuis le panneau n’a pas été exercée ; dans WebKit sans défilement en surimpression, les seuils de largeur se lisent sans la barre de défilement (le panneau tient une page à partir de 1 112 px de fenêtre), CSS et JavaScript ensemble |
| C-45 | Vue « Titres likés » supprimée | la vue n’était atteinte par aucune route ; la Bibliothèque est la liste des titres aimés, `#/likes` y mène ; `/api/liked` garde son contrat |
| R6 | Les textes disent la vérité | sept textes corrigés sur 26 routes auditées : plus de « YouTube » dans les erreurs, plus d’états vides qui décrivent le moteur, plus de promesse fausse sur la suppression ; cinq phrases interdites par test (deux mutations) ; référence de géométrie réenregistrée pour /fichiers, /historique et /telechargements, plus courts |
| — | Discographie triée, fusion honnête, volume égal (C-10, V2, A10) | la discographie d’un artiste se filtre par type (albums, singles, EP, compilations) et se trie par date, vérifié sur 173 sorties réelles ; la feuille de fusion disait quand un suivi et ses sorties du Radar disparaissaient (depuis C7, rien ne disparaît : le cœur et les sorties passent à l’artiste gardé) ; Réglages › Lecture a l’interrupteur du volume égal, absent sur iPhone où il n’agirait pas. Mutations : tri, filtre, absence sur iPhone. 1 283 tests, référence de géométrie sans écart, 46 captures |
| — | Ton mois et Découvertes de la semaine (D2, D3), tous deux retirés de l’écran | `#/mois` n’existe plus depuis le 9 décembre (H6) : le calcul au mois reste côté serveur, la vue dort dans `docs/wrapped/month.js`. `#/decouvertes` et sa rangée d’accueil sont remplacées par le mix « Découverte » (D11). Essayé contre le vrai catalogue (25 titres, écouter et garder vérifiés côté serveur). Un titre téléchargé puis joué depuis un album, un artiste ou un mix annonce sa provenance au lieu de « Recherche ». 3 tests serveur, 3 mutations, référence de géométrie inchangée, 44 routes capturées |
| D4 | Chercher dans les paroles depuis la recherche | une phrase tapée dans Recherche fait apparaître « Dans les paroles » sous les titres de la bibliothèque, avant le catalogue : pochette, titre, artiste et la ligne chantée entre guillemets, la phrase cherchée en craie ; un appui joue le titre dans le contexte de la recherche. La section se tait sous trois caractères, quand rien ne correspond, et pour un titre déjà affiché au-dessus. Le serveur coupe la ligne en morceaux (`parts`) avec les règles de l’index (accents et casse ignorés). Parcours réel sur la bibliothèque fictive à 402 × 874 et 1440 × 900 (paroles semées dans un dossier jetable) : bonne ligne et bonne phrase, rien sous trois caractères, page intacte pour une phrase absente ; recherche servie en 10 ms. 6 tests serveur ; mutations : seuil de trois caractères, accents, phrase d’un seul tenant (pytest), doublon avec la bibliothèque et coupe d’un vers long (mesure dans la page) ; référence de géométrie sans écart, 44 routes capturées sans débordement ni erreur |
| H6 | Aucune statistique d’écoute à l’écran | `#/bilan`, `#/mois` et `#/mois/AAAA-MM` ne sont plus routés (une ancienne adresse ouvre l’accueil) ; plus de « Ton mois » à l’accueil ni de « Ton année » en décembre dans la Bibliothèque ; aucun écran n’appelle `/api/stats`, que le serveur garde avec `melos/stats.py` ; l’Historique d’écoute reste dans Réglages › Lecture. `tests/test_no_listening_stats_ui.py` (4 tests) et `scripts/qa_flow_no_stats.js` (iPhone et Mac, zéro erreur JavaScript) ; trois mutations font échouer le parcours (entrée `bilan` remise au routeur, lien « Ton mois » remis, ligne Historique retirée) |
| C-03 | L’historique de la recherche | avant toute saisie, « Récents » : les artistes ouverts depuis la recherche ou écoutés, en ronds, puis les dix dernières requêtes ; un rond ouvre la fiche, une requête se relance, une croix la retire ; dès qu’on tape, la section laisse la place aux résultats. Gardé sur le Mac (`settings`, clé `search_history`), donc commun à l’iPhone et au Mac, sans schéma nouveau ; `GET`, `POST`, `DELETE /api/search/history`. Dix requêtes et dix artistes au plus, ni vide ni doublon (accents, casse et espaces ignorés). Parcours au doigt à 402 × 874 sur la bibliothèque fictive : artiste cherché puis retrouvé en rond, requête validée puis retrouvée, relancée, retirée, absente après rechargement. Le parcours a trouvé un défaut : le même appui retenait la requête et l’artiste, et les deux écritures s’écrasaient ; un verrou les sérialise. `tests/test_search_history.py` (15 tests) et 7 cas de contrat ; mutations : bornes des requêtes et des artistes, retrait, refus du vide, verrou (rouge trois fois sur trois) ; référence de géométrie sans écart ; captures sans débordement ni erreur JS, `/recherche` vide ajoutée au script |
| — | Images des playlists et des mix d’artistes (C-29, C-30) | choisir l’image d’une playlist ou d’un mix depuis son ⋯, revenir à la mosaïque ; page d’un mix d’artistes (lire, aléatoire, file, renommer, supprimer) ; cartes de playlist et de mix avec la même image que leur page. Parcours au doigt rejoué à 402 × 874, référence de géométrie inchangée (écarts du seul mix du jour, venus du passage à minuit, prouvés en remesurant sans les changements), deux mutations. `sw.js` cite enfin tous les modules (`panel.js` manquait), gardé par `tests/test_sw_shell.py` |
| — | Mise en page iPhone à 402 × 874 (M-16) | les outils de QA se prennent à la taille de l’iPhone 17 ; une carte au nom long ne sort plus de la grille (accueil, bibliothèque, Mac compris) ; mix et radar centrés sur un seul axe comme les albums ; file d’attente et sauvegarde sans texte écrasé. Prouvé par la référence de géométrie (Mac inchangé) et une mutation sur la règle de l’en-tête |
| A1 | Le Mac qui ne répond plus | bandeau posé en 7,6 s, lecture mise en pause à 10,3 s, reprise à 10,1 → même document (`performance.timeOrigin` inchangé), like refusé en 0,96 s sans rien écrire |
| J4 | Importer un fichier seul | `tests/test_import_single_file.py` : album créé, fichier d’origine identique (taille, date, SHA-256), second import « inchangé », `.opus` refusé en 422 avant tout travail |
| P2, P8 | Les chiffres du débit et de l’espace | 39,6 ms par morceau hors réseau (2 182 ms avec avconvert au lieu de ffmpeg), 3,83 Go pour 1 000 titres, 19,16 Go pour 5 000, décision « pas de parallélisme » ; `docs/perf.md` §7 et §8 |
| G2 | Une référence visuelle qui se compare | `docs/qa-reference.json` + `qa_compare.py` : 40 mesures, tolérance 2 px, décalage de 40 px et bouton retiré nommés ; ma propre capture sur un autre dossier donne zéro écart |
| R8 | La 0.4.0 s’installe | sommes à trois sources, DMG monté, app lancée en 0.4.0 sur 8659, `/api/update` à jour ; signature ad hoc valide, `spctl` refusé (E3) ; `docs/installation.md` |
| — | Le cache des mises à jour se vide | `cleanup_workdirs` n’était appelée nulle part : 13 dossiers, 2,9 Go sur cette machine. Elle part maintenant au démarrage du serveur, testée et prouvée par mutation |
| A12, C4 | Corriger un album et choisir sa pochette depuis sa fiche | `docs/design-pass.md`, lot `ecrans-fiches` : 409 `album_exists` affiché sous les champs, fichier audio identique (SHA-256), `cover_locked` posé |
| C1 | Fusionner deux artistes avec un aperçu | Aperçu « 1 titre, 0 album, suivi qui passe à l’autre », `same_artist` refusé dans la feuille, page qui suit l’artiste gardé |
| A6 | Retrouver un fichier déplacé, ou un dossier renommé | `422 duration_mismatch`, `409 path_in_use` affichés dans la feuille ; `relink-folder` rend `{relinked: 4, missing: 0}` ; fichiers reliés intacts (taille, date, SHA-256), `managed = 0` |
| C5, C6, C-36 | Bibliothèque filtrée par artiste, depuis la fiche | puce « Artiste : X » retirée d’un appui ; `GET /api/tracks?artist=8` rend 4 lignes sur 32 |
| C-38 | L’iPhone n’a plus de curseur de volume ni de bouton de file | `APPLE_TOUCH` dans `playerui.js` : 0 `input[type=range]` sur iPhone et iPad, volume conservé sur le Mac (0,3 → 0,8 mesuré) |
| R2 | Sept parcours scriptés | `scripts/qa_flow_*.js`, tableau des preuves dans `docs/parcours.md` |
| V2, V3, V6, V7, V13 | Décisions de la relecture appliquées (schéma 14) | `tests/test_decisions_edit.py`, `tests/test_reimport_edits.py` ; corrections à la main conservées au réimport, album désaimé qui le reste |
| G1 | Contrastes mesurés et gardés | `tests/test_contrast.py` (43 couples, 3 déclarés bas avec leur rapport) ; `docs/design-pass.md` |
| R4, suite | Le schéma 13 a sa base de référence, et chaque version migrée rejoint une base neuve | `tests/test_migrations.py` (30 tests) ; références 5 à 8 corrigées sur le code publié réel, base du Mac vérifiée en lecture seule |
| C-11, C-12, C-13 | La règle des deux effets dans toute l’interface : plus aucune flèche ni bouton « Télécharger », le cœur garde sans jouer, le triangle joue sans garder, triangle au survol sur toutes les lignes à pochette (passe d’Opus 5.5) | 23 routes × 2 tailles, 0 flèche de téléchargement (avant : 1 à 40 par route) ; requêtes de chaque geste relevées (`like:false` pour l’écoute, `/api/albums/download` pour le cœur) ; `docs/design-pass.md` |
| C-47 | Les lignes d’un album s’alignent | Le cœur et la durée tombent au même endroit que la ligne ait son bouton « options », une case à sa place (titre absent) ou pas de cœur du tout : les cases qui remplacent un bouton prennent sa taille (40 px). Constaté le 9 décembre 2026 sur une capture de la vraie bibliothèque : 6 px d’écart entre une ligne présente et une ligne absente, mesuré au pixel (2 195 contre 2 206) et retrouvé au même chiffre dans `qa_flow_album_like.js`, qui échoue si l’écart revient |
| C-48 | Masquer un titre | Depuis le menu de toute ligne (album, playlist, mix, recherche) : le titre s’éteint et son cœur devient barré partout où il apparaît, « Lire », « Aléatoire » et le passage au titre suivant le sautent, un clic sur sa ligne le joue, et il ne sort plus dans les quatre mix ni dans la découverte. Il reste aimé et sur le disque. Publié en 0.4.11 pour l’album ; la 0.4.11 laissait encore passer le titre masqué par le bouton aléatoire de l’en-tête, par « Lire l’album » d’un album incomplet et par l’aléatoire de la bibliothèque, corrigé ensuite (option B). Preuves : `tests/test_mute.py`, `tests/test_muted_queue.py`, `scripts/qa_flow_mute.js` |
| — | Aimer un album ne perd plus les titres déjà là | constat `perte` de l’audit du 9 décembre, cause du 6 décembre : un titre déjà dans la bibliothèque comme écoute de passage recevait « déjà dans la bibliothèque » sans le like de la source, et la rétention le mettait à la corbeille trente jours plus tard ; il reçoit maintenant le like de la source, et l’album aimé pour une source album, comme un titre téléchargé. `tests/test_integration.py`, mutation vue rouge ; `test_audit_album_download.py` de l’audit échoue désormais |
| — | « Nouveautés » et « Ajouts récents » ne montrent que la bibliothèque | constat 8 de l’audit : une écoute de passage et une sortie du Radar non aimée y figuraient alors que la Bibliothèque est la liste des titres aimés (D4) ; seuls les titres aimés y entrent. `tests/test_mixes.py`, mutation vue rouge |
| — | Le Radar dit un délai de suppression vrai | constat 10 : « 0 j » s’affichait pour un titre que la rétention gardait encore un mois. Le délai et la rétention lisent une seule règle (`EXPIRING_SQL`, `FRESHNESS_SQL`), et un titre épargné affiche « Gardé ». `tests/test_follows.py`, mutation vue rouge |
| — | Un mix d’artistes ne prend plus un titre masqué | constat 4 : la sélection ne regardait pas `muted`. `tests/test_custom_mixes.py`, mutation vue rouge |
| — | La part de découvertes du quotidien tient sur une petite bibliothèque | constat 13 : 29 % mesurés sur 20 titres pour un sixième promis par D9 ; bornée à ce que la bibliothèque remplit (20 titres : 4 découvertes, 17 %). `tests/test_daily_mix.py`, mutation vue rouge |
| — | Une découverte masquée ne se joue plus dans un mix | trou de la correction B, vu dans le rapport d’audit : les entrées d’un mix rejoignent la file une par une, et un ajout d’un seul titre vaut un choix ; l’entrée du catalogue porte désormais `muted` et la lecture écarte les titres masqués sauf celui qu’on clique. `tests/test_mute.py` |
| — | Le titre masqué reste lisible | constat 9 de l’audit design : la classe d’état `muted` croisait l’utilitaire `.muted` et l’opacité s’empilait, 2,52:1 mesuré, plus pâle qu’un titre absent ; la classe s’appelle `is-muted` et une seule encre (ink-3, 5,26:1 mesuré au navigateur) l’éteint. `tests/test_contrast.py`, deux mutations vues rouges |
| C-01, C-02, C-04, C-05, C-08, C-09, C-14 à C-17 | Corrections d’une ligne et mise en page Mac : trait de progression à 3 px, dégradé sous l’en-tête, onglets centrés, rangée de l’artiste à 44 px, recherche en colonne de 880 px, Bibliothèque en colonne bornée, encarts retirés | une mesure DOM par correction dans `docs/design-pass.md` ; ligne de Bibliothèque remesurée par l’orchestrateur : 920 px, 136 px de marge de chaque côté |
| C-32 (sauf i et j), C-33, C-34 | Onze sous-textes retirés, le `+` de « Mes mix » collé à son titre, une seule action par section | texte absent de `innerText` mesuré avant et après ; écart titre-`+` de 267 à 4 px |
| I1 à I7 | La musique gardée sur l’iPhone se joue sans le Mac et sans réseau (branche `lot/offline`, publiée) | « Mettre sur l’iPhone » dans le ⋯ d’un album, d’une playlist, d’un mix et d’un titre, toute la bibliothèque depuis l’écran « Sur cet iPhone » (Réglages et Bibliothèque) ; transfert un par un avec progression, pause et reprise ; le morceau en cours descend en entier pendant qu’il joue. Sans le Mac : bibliothèque, albums, playlists et mix lus sur l’appareil, titres absents grisés, « Pas sur l’iPhone » pour une page absente. Effacement par Safari constaté au lancement grâce au témoin du Mac, remise en un geste. Preuve : `scripts/qa_flow_offline.js`, dix phases en Chromium 402 × 874 tactile derrière `scripts/qa_throttle.py` (débit bridé, flux coupés à la demande, requêtes comptées), 40 contrôles verts, aucune erreur JS : coupure de 30 s sans arrêt de la lecture (14,4 → 44,5 s), serveur arrêté et réseau coupé (rechargement, lecture, seek, titre suivant), titre gardé joué sans requête au Mac, 206 depuis l’appareil, flux arrêté net et flux rompu repris entiers à l’octet, place rendue à l’effacement (14,2 → 1,7 Mo → 0). Six mutations, fichiers restaurés à l’octet : garde du fichier entier, préférence de la copie locale, réponse 206, relance après rupture, republication du témoin, témoin par stockage. Référence de géométrie : zéro écart à 1440 et sur les routes non touchées, 22 écarts attendus à 402 sur la Bibliothèque, les Réglages et le mix (à réenregistrer à l’intégration). 48 captures sans débordement ni erreur JS |
| C7 | Aimer un artiste, au lieu de le suivre (branche `lot/c7`, publiée) | un cœur dans l’en-tête de la fiche artiste remplace la cloche « Suivre » ; l’aimer le met dans Bibliothèque › Artistes, même sans titre (petit cœur devant « Aucun titre »), et sous le Radar ; le retirer l’ôte des deux. Un seul état (`artists.liked`, schéma 16), la table `follows` et `/api/follows` ont disparu. Appui réel au doigt à 402 × 874 sur une bibliothèque fictive : `liked` faux → vrai → faux, l’artiste apparaît puis disparaît des deux listes au même appui. Migration rejouée sur une base d’essai au schéma 15 (deux abonnements, dont un sans fiche, et une sortie repérée) : dates de suivi, dernières sorties vues et sortie repérée conservées, `integrity_check` « ok » ; et sur les 12 bases de référence (`tests/test_migrations.py`). 1 320 tests, onze mutations vues rouges ; référence de géométrie : seule la fiche artiste change (« Suivre » → cœur), aucune boîte déplacée ; 48 captures sans débordement ni erreur JavaScript. Non rejoués : `qa_flow_artist.js` et `qa_flow_follow.js`, réécrits pour le cœur, demandent le réseau |
| D9 | Un seul mix quotidien, fait d’un mélange (branche `lot/d9`, publiée) | Les trois « Mix quotidien » et « Redécouvertes » laissent la place à un seul mix de deux heures et demie (40 à 60 entrées) : un tiers de ce qui tourne ces deux semaines (partagé avec « En boucle » depuis le 9 décembre, ligne suivante), un quart de titres aimés délaissés depuis deux mois, un quart de titres entamés ou d’artistes aimés peu parcourus, un sixième de découvertes du catalogue. Mesuré sur 136 titres fictifs et un historique fabriqué : 15, 11, 11 et 8 entrées sur 45 (33,3 %, 24,4 %, 24,4 %, 17,8 %), deux titres familiers en tête et jamais deux découvertes de suite sur sept jours tirés, zéro titre en commun avec « En boucle », « Nouveautés » et la sélection de la semaine, même tirage deux fois le même jour et autre tirage le lendemain ; sans réseau, la bibliothèque remplit la part des découvertes ; une petite bibliothèque donne ce qui reste sans rien prendre aux autres mix. `tests/test_daily_mix.py` (8 tests) ; mutations vues rouges, fichier restauré à l’octet : « En boucle » retiré de l’exclusion (4 tests), graine sans la date, découvertes collées, tête non familière |
| D11 | Les découvertes deviennent le mix « Découverte » (branche `lot/d11`, publiée) | La page « Découvertes » et sa rangée à l’accueil disparaissent ; la sélection de la semaine devient le quatrième mix de la liste, « Découverte », le même toute la semaine et renouvelé le lundi. Sa page montre les titres comme ceux d’un mix ordinaire : toucher écoute, le cœur garde ; « Lire le mix » enchaîne, et une découverte ne se télécharge qu’à l’approche de son tour (deux titres prêts d’avance). Les découvertes du mix quotidien (D9) s’affichent enfin à leur place dans sa liste. Une découverte gardée ou écoutée depuis se reconnaît (`in_library`) et se joue depuis le Mac. Preuves : `tests/test_discovery_mix.py` (8 tests : même ordre lundi, mercredi et dimanche, autre ordre avec la graine d’une autre semaine et autres titres la semaine suivante, pas d’artiste deux fois de suite, aucun créneau sans réseau ni sélection gardée, ajout sans réseau à un jour déjà tiré, découverte gardée reconnue) ; mutations vues rouges, fichier restauré à l’octet : graine sur le jour au lieu de la semaine (le test de la semaine échoue), mix vide accepté, reconnaissance retirée, ajout au jour déjà tiré retiré. Navigateur, serveur d’essai hors ligne : `#/decouvertes` mène à l’accueil, aucun « Découvertes » à l’écran ; « Lire le mix » demande 3 titres, puis un de plus à chaque « Suivant », et rien après avoir lancé un album (avec deux d’avance remplacés par vingt : 12 titres demandés d’un coup) ; dans un mix mêlé, titre, album et durée alignés au pixel sur les titres de la bibliothèque (Mac : 332, 912, 1330 px). Référence de géométrie : aucun écart sur 40 mesures contre D9 sur le même dossier ; 52 captures sans débordement ni erreur JS |
| D11 | Le mix Découverte accepte un titre entendu sans like (branche `lot/d11b`, publiée en 0.4.6) | Un titre jamais aimé, écouté une à trois fois, d’un artiste d’affinité, ajouté depuis plus de quinze jours et dont le fichier est là, redevient éligible et se joue depuis le Mac ; registre `discoveries:proposed` de douze mois ; sorties des trois dernières années devant ; échelle de popularité 1/4/7 décalée par artiste et par semaine. 1 375 tests, mutations rouges rejouées par l’orchestrateur. **Reste** : la part 70 % artistes inconnus / 30 % artistes aimés, plafond de deux titres chez un inconnu (correctif écrit, lot suivant) |
| D10 | « Nouveautés » ne disparaît plus quand la bibliothèque ne bouge pas (branche `lot/d10`, publiée) | le mix prend les titres ajoutés depuis 30 jours ou les 30 derniers ajoutés, le plus grand des deux, du plus récent au plus ancien, dès cinq titres en bibliothèque. `tests/test_mixes.py` (quatre tests neufs, cinq tests ajustés qui attendaient l’absence du mix sur une bibliothèque ancienne) ; mutations : fenêtre de 21 jours seule, plus petit des deux ensembles, toutes deux rouges. Bibliothèque fictive : 32 titres importés → 32 ; vieillis de 40 jours → 30 |
| D9 + D10 | Le mix quotidien et « En boucle » partagent leurs titres (décidé par Aurélien le 9 décembre, publié) | Le tiers « ce qui tourne » du quotidien est par nature ce qu’« En boucle » tient : la règle qui les séparait est retirée. « Nouveautés » ne prive le quotidien de ses titres que si la bibliothèque a de quoi remplir les deux ; une bibliothèque toute neuve (cas réel : 68 titres de moins de trois semaines) a donc son mix quotidien. `tests/test_daily_mix.py`, dix tests : le quotidien contient des titres d’« En boucle », il reprend tout quand « En boucle » tient toute la bibliothèque, il laisse « Nouveautés » de côté quand il le peut et pas sinon. Mutations rouges : « En boucle » de nouveau exclu, « Nouveautés » jamais exclu, « Nouveautés » toujours exclu |
| G8 | La fiche artiste sur Mac remplit sa largeur, et le cœur désigne la Bibliothèque (branche `lot/g8`, publiée en 0.4.4) | Sur Mac, la photo de l’artiste passe de 232 à 272 px (la hauteur de la jaquette d’un mix) ; le nom garde sa taille. L’encart gris « ♥ 4 titres likés › » sous l’en-tête disparaît : les titres likés de l’artiste occupent la droite de l’en-tête (cœur, nombre en grands chiffres posé sur la ligne de base du nom, « titres likés », les trois plus écoutés, leurs pochettes), et tout le bloc ouvre leur liste. À zéro, le bloc reste (cœur vide, « 0 titre liké »), sans lien. Sur iPhone, la fiche ne change pas : le même bloc se pose sous les commandes, centré. Mesure à 1 920 px : l’en-tête occupait 813 × 232 px (51 % de la page), il occupe 1 584 × 272 px (98 %) ; un mix occupe 684 × 269 px. À 1 440 px : 750 × 232 → 1 128 × 272 ; à 1 280 px : 696 × 232 → 968 × 272. Quand la page centrale fait moins de 980 px (fenêtre réduite, panneau de droite ouvert), le bloc passe sous les commandes, à côté de la photo. L’onglet de l’iPhone et l’entrée de la barre latérale « Bibliothèque » portent le cœur (plein quand la Bibliothèque, un album ou un artiste est ouvert), comme les boutons qui y mènent ; l’ancien pictogramme à trois traits est retiré. Preuves : `scripts/qa_flow_artist_header.js` (1 440 et 1 920 px, artiste à 4 titres likés et artiste à zéro, clic jusqu’aux 4 lignes, puis 402 × 874) ; cinq mutations le font échouer : l’ancien encart remis sous l’en-tête, un encart gris sous un autre texte, le bloc rangé sous les commandes, un mauvais nombre, l’ancienne icône dans la barre latérale ; `tests/test_library_heart.py` (3 tests, deux mutations rouges) ; `scripts/qa_flow_mobile_hero.js` repris pour le bloc ; 1 353 tests (3 de plus) ; 58 captures sans débordement ni erreur JavaScript ; géométrie comparée à une capture du commit de départ sur le même dossier de données : seule `/artiste/1` bouge, aux deux tailles (détail dans la feuille de route) ; captures avant et après dans `docs/captures/g8/` |
| C-46, C-47 | Le mini-lecteur de l’iPhone tient sur une ligne, et le titre du lecteur plein écran ouvre son album (branche `lot/lecteur`, publiée en 0.4.4) | La grille du mini-lecteur avait quatre colonnes pour cinq éléments : le bouton lecture passait sur une deuxième ligne, et toute la barre remontait de 10 px, ce qui coupait le haut de la pochette. Une colonne ajoutée, tout est centré. Dans le lecteur plein écran, toucher le titre ouvre l’album, toucher l’artiste sa fiche, et la feuille se referme ; la cible du titre fait 44 px. Preuve : `scripts/qa_flow_mini_player.js` en WebKit à trois tailles, contrôles vrais, puis faux avec la grille d’origine et avec le titre en texte simple |
| C2 | Un dossier lâché sur la fenêtre du Mac s’importe (branche `lot/glisser`, publiée en 0.4.5) | La coque accepte le dépôt avant WebKit, lit les chemins locaux du presse-papiers et les passe à la page, qui mène à la bibliothèque et ouvre la feuille d’import : même progression, mêmes erreurs. Une adresse distante ou un dépôt vide se refuse. Preuves : banc natif `MELOS_DROP_TEST` sur un port d’essai et des données jetables (application construite, import allé au bout, huit albums), parcours `scripts/qa_flow_drop.js` (refus, démarrage, route, travail fini, 32 titres) avec deux mutations rouges, 58 captures sans défaut. **Non vérifié** : le vrai glisser depuis le Finder sur l’application installée |
| H4 | Les trois gestes retenus marchent (branche `lot/h4`, publiée en 0.4.6) | Réordonner une playlist par la poignée (glisser, flèches, focus), déposer un titre sur une playlist de la barre latérale, glisser une carte d’album ou de playlist vers le panneau de droite. Prouvé au vrai glisser, 33 contrôles sur 33 en WebKit rejoués par l’orchestrateur, mutation de l’envoi d’ordre rouge (5 contrôles), 29 routes sans débordement ni erreur JavaScript, référence de géométrie sans écart en Chromium |
| G7 | Le motif des trois bandes a quitté l’interface (publié en 0.4.7) | Pochette de playlist en mosaïque de ses quatre premiers albums ajoutés (4, 3, 2, 1, 0), partout où elle s’affiche ; jaquette de mix au dessin déterministe ; états vides, chargement et « Depuis » sans bande. Logo égaliseur en M, barres blanches sur tuile verte `#1ed760` (noires jusqu’au 16 décembre 2026), appliqué aux icônes, à l’icône du Mac, à la barre latérale du Mac (tuile puis mot Melos, flèches à droite) et à l’en-tête de l’iPhone. Sa fenêtre de dessin contient les cinq barres entières (corrigé le 9 décembre 2026 : elle s’arrêtait à 82 pour des barres allant jusqu’à 85, les deux barres du bord sortaient rognées, 38 px contre 62 sur le rendu ; `tests/test_logo.py` le garde) ; jaquettes au texte blanc qui prend la largeur, noms centrés. Garde `test_no_bands.py`, parcours `qa_flow_g7.js`, 58 captures propres |
| G8b | Le bloc des titres aimés ne cite plus de titres (publié en 0.4.7) | Chiffre plus grand, quatre pochettes et « titres likés › » alignés sur le bouton de lecture ; mesuré à 1 280, 1 440 et 1 920 px, iPhone sans la ligne de titres |
| D11c | La Découverte donne 70 % aux artistes inconnus (publié en 0.4.7) | Deux titres au plus par inconnu ; 30 % d’artistes connus (tous les aimés, pas les cinq d’affinité), trois à cinq titres à tour de rôle ; rangs tirés ; sept mutations vues rouges |

## Le retrait d’un titre et sa Corbeille (10 décembre 2026, fusionné)

**Un seul état : aimé ou pas.** Retirer le like sort le titre de la bibliothèque, des quatre mix, de la
recherche et des playlists. Il ne perd ni sa ligne, ni son fichier, ni ses écoutes : il part dans une
**Corbeille**, ouverte depuis la barre latérale entre Téléchargements et Réglages, avec un compteur.

- Chaque entrée dit combien de jours il reste (trente, comme la rétention d’une écoute de passage) et
  porte un bouton **Récupérer** au cœur, qui repose le like : le titre revient avec ses écoutes et sa
  place dans ses playlists.
- **Vider la corbeille** efface pour de bon la ligne et ses écoutes. Le fichier d’un titre importé reste
  où il est ; celui que Melos a téléchargé part à la corbeille macOS, où le Finder peut encore le rendre.
- La page d’un album continue de montrer une piste retirée, « absente de ta bibliothèque », avec un cœur
  pour la reprendre. C’est le seul endroit, avec la barre de lecture, où elle reste visible.
- Réimporter le fichier d’un titre retiré le rallume, avec ses statistiques.
- Une écoute de passage jamais aimée ne reçoit pas de date de retrait : la rétention s’en occupe comme
  avant.

**Les mix recentrés.** Le quotidien fait **trente titres** quelle que soit la durée de la bibliothèque,
et perd sa part découverte : un tiers de rotation, un quart de négligés, le reste en exploration.
« Nouveautés » prend **les trente derniers titres aimés** dans l’ordre du like, sans fenêtre de date ;
« En boucle », **trente**, aimés seulement ; « Découverte », **vingt par semaine**, et une découverte
proposée une fois **ne revient jamais** (le registre ne se purge plus). Les quatre mix ne puisent que
dans les titres aimés, y compris par leur échelle de repli.

Preuves : schéma 18 avec sa référence `v18.sql` et la migration éprouvée depuis chaque schéma publié ;
**1 440 tests** ; **huit mutations** vues rouges (retrait, filtre des playlists, écoutes de la purge,
fichier importé, réimport, réserves des mix, repli du quotidien, et le retrait lui-même) ; 60 captures
sans débordement ni erreur JavaScript ; parcours dans le navigateur : retirer, retrouver dans la
Corbeille, récupérer, vérifier le retour dans la bibliothèque.

## Les textes et la recherche de catalogue (10 décembre 2026, publié)

- **L’état vide du Radar** dit le geste réel, « Aime un artiste depuis sa page. », la même phrase que
  `#/radar` : il parlait encore de « suivre », un bouton qui n’existe plus depuis le 9 décembre. Le
  test refuse l’ancienne phrase par un motif.
- **Réglages › État des fichiers** ne montre plus ses deux conseils quand il n’y a rien à signaler.
- `DESIGN.md` décrit les quatre onglets et la barre latérale réelle.
- **La recherche de catalogue ne rend plus de voisins sans rapport.** Un candidat qui ne partage aucun
  mot avec la requête, son titre, son artiste ou son album, ne sort pas : « zzzqqq » ne renvoie plus
  Mariah Carey, « brume » trouve Brume Électrique, « lisiere » trouve « Lisière », « Homework » trouve
  les titres de l’album.

Deux limites écrites : une faute de frappe (« atllas ») ne partage aucun mot et ne trouve donc rien,
la tolérer demanderait un signal flou dans le score ; et « zzzqqq » sur le vrai catalogue rend deux
envois qui portent littéralement ce nom, pas zéro.

Preuves : test du plancher et test de l’album, deux mutations vues rouges, suite à **1 447 tests**.

## Cinq défauts de l’audit côté client (10 décembre 2026, publié)

- **Le masquage quitte le cœur.** Un titre masqué porte un œil barré, dans sa ligne, dans le menu et sur
  la page de son album. Le cœur ne dit plus que l’appartenance à la bibliothèque.
- **« Aller à l’album » disparaît** du menu d’un titre quand on est déjà sur la page de cet album.
- **Le bouton « Lire » d’une fiche artiste devient « Pause »** quand c’est cet artiste qui joue, et
  redevient « Lire » au clic suivant.
- **Supprimer l’album en cours retire ses titres de la file**, au lieu de laisser le lecteur rejouer un
  fichier effacé.
- **Corriger le titre d’un morceau met la barre de lecture à jour** tout de suite, sans attendre le
  morceau suivant.
- **Le Mac qui ne répond pas se dit une fois** : le bandeau du haut, sans le second message en bas. Un
  échec d’écriture garde sa phrase, elle est différente et compte.

Preuves : six parcours joués dans le navigateur sur WebKit (menu ouvert, œil présent sur le titre
masqué, Lire puis Pause puis Lire, file vidée après suppression de l’album, barre de lecture renommée,
bandeau seul serveur coupé) ; 58 captures sans débordement ni erreur JavaScript ; suite à
**1 447 tests**.

## Une seule grammaire de liste de titres (10 décembre 2026, publié)

La ligne d’album est devenue `AlbumRow` dans `ui.js`, et **trois écrans la partagent** : la page d’un
album, la fiche catalogue d’un album qu’on ne possède pas (`#/disque`), et l’album ouvert dans le
panneau du Mac. Même ordre (cœur, durée, ⋯), même sous-titre, mêmes cases vides qui gardent la largeur
du bouton qu’elles remplacent.

- La fiche catalogue perd « Dans tes titres aimés » et sa coche : le cœur plein dit déjà que le titre
  est dans la bibliothèque. Un titre absent dit « Absent de ta bibliothèque ».
- Le panneau du Mac affiche un titre masqué comme masqué, au lieu de l’ignorer.
- **Mix avec découvertes** : le cœur d’une découverte passe avant la durée et sa case ⋯ reste vide ;
  les titres de la bibliothèque ont une case vide à la place du cœur, pour que tout s’aligne. La
  colonne album ne répète plus le titre quand l’album porte son nom.
- **« Brouillard » réapparaît** pour « Brouillard sur la Garonne », que l’ancienne règle de troncature
  masquait entièrement.
- **Téléchargements sur iPhone** : le titre tient sur une ligne (370 px au lieu de 206) et « Effacer
  les terminés » passe dessous ; la taille du titre ne change pas, le Mac est identique.
- **Onglets de la Bibliothèque** : le dessin ne bouge pas, mais chaque onglet répond au doigt sur
  44 px de haut (pilule de 44, boutons de 38, zone invisible sur toute la hauteur).

Mesures relevées dans la page : iPhone, rangées de 60 px, cœur de 264 à 304, durée de 308 à 342, ⋯ de
346 à 386 ; Mac, rangées de 56 px, cœur à 1286, durée à 1330, ⋯ à 1368. Page album identique au pixel
avant et après ; 58 captures sans débordement ni erreur JavaScript ; **1 450 tests**, dont
`tests/test_row_grammar.py` qui vérifie l’ordre cœur, durée, ⋯ dans tout le client.

Reste ouvert, et assumé : dans le panneau du Mac, la place du cœur laisse 149 px au texte au lieu de
193, et « Absent de ta bibliothèque » s’y coupe. La Bibliothèque, les playlists et la recherche n’ont
pas de colonne cœur, seulement durée et ⋯ : leur en ajouter une serait une décision produit.

## Relecture du 10 décembre : la Corbeille tenait mal pour les titres téléchargés (corrigé)

La nuit du 9 au 10 décembre a tourné en grande partie sur un modèle de repli, après une coupure de
quota. La relecture du 10 décembre au matin a trouvé deux défauts dans le retrait d’un titre, tous deux
absents des tests parce que ceux-ci n’utilisaient que des fichiers importés :

- **La rétention effaçait un titre retiré le jour même.** Un titre téléchargé, aimé il y a plus d’un
  mois puis retiré, ressemblait à une écoute de passage expirée : le balayage quotidien effaçait sa
  ligne et envoyait son fichier à la corbeille macOS, au lieu de lui laisser ses trente jours. La règle
  de rétention ignore désormais les titres de la Corbeille (`EXPIRING_SQL`, `melos/follows.py`).
- **La fiche d’un artiste montrait encore les titres retirés**, dans ses populaires et ses singles, et
  les comptes de titres d’un album ou d’un artiste les incluaient. Le détail d’un album, la fiche
  artiste et les comptes les écartent.

Preuves : deux tests dans `tests/test_retired.py`, qui échouaient avant la correction ; trois mutations
(clause de rétention, filtre de la fiche artiste, compte des albums) qui font chacune rougir un test ;
suite complète verte.

## Le bloc Spotify des Réglages est retiré (10 décembre 2026)

Réglages › Avancé ne propose plus d’« Identifiants de l’API Spotify ». Décision d’Aurélien : Melos s’en
servait pour importer une playlist publique au-delà de cent titres ; sans le bloc, la voie par l’API est
inatteignable, et un lien de playlist s’arrête à cent titres. Le fichier CSV reste la voie complète.

## Réglages : la bonne adresse pour le téléphone (10 décembre 2026)

Réglages › Réseau et appareils listait toutes les adresses en `http://`, celle du tailnet comprise.
Or iOS n’accorde le stockage hors ligne qu’à une page servie en HTTPS : installée depuis l’adresse en
clair, l’application fonctionne mais ne peut rien garder, et l’entrée « Mettre sur l’iPhone » disparaît
sans un mot. C’est ce qui est arrivé à Aurélien, qui avait réinstallé l’app un jour où Tailscale était
coupé.

L’écran sert maintenant :

- **Tailscale, en HTTPS**, en tête, avec le QR dessus : `https://<machine>.<tailnet>.ts.net` (avec son
  port quand ce n’est pas 443, voir la section du 16 décembre), lue auprès de `tailscale serve`, la seule
  adresse qui installe l’app et garde la musique. Elle disparaît quand Tailscale est coupé, et l’écran
  le dit alors.
- **Wi-Fi local** : `http://<ip>:<port>`, seulement quand l’accès au Wi-Fi local est ouvert, avec la
  phrase qui dit qu’elle ouvre Melos sans rien garder.
- **Ce Mac** : `http://127.0.0.1:<port>`.

Chaque adresse porte une phrase qui dit ce qu’elle permet. Preuves : quatre tests sur `addresses`
(l’adresse du tailnet en tête et seule marquée sûre, le Wi-Fi caché quand l’accès local est fermé,
sans `ifconfig`), rendu lu dans le navigateur à la taille d’un iPhone avec deux adresses (QR sur
l’adresse HTTPS, aucun débordement, aucune erreur), suite à **1 454 tests**.

## L’adresse HTTPS annoncée est celle que Tailscale publie vraiment (16 décembre 2026)

Le 16 décembre 2026, l’adresse Tailscale principale du Mac
(`https://macbook-pro-de-aurlien-1.tail9cb260.ts.net`) sert Hermes, sur le port 443 ; Melos a été
déplacé vers `https://macbook-pro-de-aurlien-1.tail9cb260.ts.net:8443`. Or `_tailscale_https`
cherchait `127.0.0.1:8642` dans tout le JSON de `tailscale serve status` et rendait toujours
`https://<nom>` sans port : les Réglages annonçaient donc l’adresse d’Hermes comme « Tailscale, en
HTTPS », et le QR code y menait.

La fonction lit maintenant le port de la clé `Web` du relais (`<hôte>:<port>`) dont le `Proxy` pointe
vers `127.0.0.1:<port>` (`_tailscale_published_port`, pure). L’adresse rendue porte le port publié,
sauf pour 443 où elle reste nue. Le cache garde aussi une adresse par port, et non plus une seule :
tel quel, dans la même minute, `_tailscale_https(9120)` rendait l’adresse de 8642 et un port non
publié la dernière adresse mise en cache. Sur la machine le 16 décembre 2026, la sortie réelle de
`tailscale serve status` donne `_tailscale_https(8642)` =
`https://macbook-pro-de-aurlien-1.tail9cb260.ts.net:8443`, `_tailscale_https(9120)` =
`https://macbook-pro-de-aurlien-1.tail9cb260.ts.net` et `None` pour un port non publié.

Preuves : trois tests dans `tests/test_settings.py` (relais sur 443 seul ; deux relais, 443 vers 9120
et 8443 vers 8642, plus un port non publié ; cache séparé par port), et quatre mutations vues rouges :
retirer le suffixe du port casse deux tests, écrire toujours le port casse trois tests, ignorer le port
visé par le Proxy casse cinq tests, revenir à un cache unique casse un test.

Conséquence pour l’iPhone : l’icône installée depuis l’adresse sans port (8 décembre) ouvre désormais
Hermes. Melos se réinstalle depuis `https://…ts.net:8443` (l’adresse et le QR des Réglages), et sa
musique gardée est à retransférer, l’origine ayant changé.

## Écran verrouillé : le titre suivant part avant la fin (10 décembre 2026)

Sur iPhone écran verrouillé, la fin d’un morceau laissait le suivant affiché mais muet, la barre figée sur
la fin de l’ancien. Écran allumé, l’enchaînement marchait : c’est donc la règle d’iOS, qui laisse une page
en arrière-plan finir le média qu’elle joue mais lui refuse d’en démarrer un autre.

Le lecteur passe maintenant la main au titre suivant 0,45 s avant la fin, pendant que l’élément joue
encore (`handOverTheEnd` dans `static/js/player.js`). La fin du morceau, ces 0,45 s, n’est pas entendue :
c’est le prix du seul mécanisme que Safari autorise. Le passage est sauté quand le minuteur de fin de
morceau est armé, en répétition d’un titre, et quand le Mac coupe la file.

Le saut d’avance d’iOS colle à la dernière image quand il reste moins de dix secondes, et la lecture
s’arrête là : ce saut est donc repéré (`seeking`) et la main passe immédiatement au suivant.

Preuve : dans WebKit à la taille d’un iPhone, un titre lancé puis avancé à 0,2 s de sa fin passe au
suivant sans l’événement `ended` (source audio 1 → 2) ; un saut collé à la toute fin passe aussi au
suivant et continue de jouer (source 1 → 2, 2,5 s de lecture, aucune erreur).

Sur l’écran verrouillé, les boutons de saut de ±10 s sont ceux d’iOS, pas les nôtres : Melos déclare
précédent, suivant, lecture, pause et arrêt, et iOS n’affiche que lecture, pause et les sauts. Précédent
et suivant n’existent pas pour une application web, quelle que soit la PWA.

## Un avis de version dans la barre latérale (10 décembre 2026, publié)

Le contrôle des mises à jour existait, mais rien ne le disait hors de Réglages › Version. La barre
latérale porte maintenant, au-dessus de Téléchargements, un avis d’une ligne quand une version est
publiée : le numéro, « Installer » sur le Mac et « Plus tard » partout. Sur le téléphone, l’avis informe
seulement (« t’attend sur le Mac ») : la mise à jour est celle du Mac, et un bouton sans effet ne s’y
affiche pas. « Plus tard » retient la version écartée, elle ne revient pas à chaque écran.

Le contrôle tourne une fois par jour par le planificateur quand `auto_update_check` est ouvert, donc
l’avis apparaît dans la journée qui suit une publication, sans geste.

Preuves : dans le navigateur, un Mac simulé affiche « 0.4.17 · disponible · Installer · Plus tard » et un
iPhone simulé « 0.4.17 · t’attend sur le Mac · Plus tard » ; « Plus tard » fait disparaître l’avis et il
ne revient pas après rechargement ; aucune erreur JavaScript. La capture de la barre est lue.

## L’accueil par type, et le panneau qu’on ouvre en glissant (10 décembre 2026, fusionné et publié en 0.4.17)

Ce qui a changé à l’écran :

- **L’accueil** suit l’ordre décidé : Reprendre, Mix du jour, Tes playlists, Albums écoutés récemment,
  Mes mix, Radar. « Ajouts récents » a disparu (ses titres sont dans le mix Nouveautés).
- **Reprendre** est une seule rangée, du plus récent au plus ancien, douze cartes au plus : titres,
  albums, playlists et mix personnels mêlés, chaque carte portant son type en petit sous son nom
  (« Titre », « Album », « Playlist », « Mix »). Un titre se lance et démarre la file des titres de
  Reprendre ; les autres cartes ouvrent leur page. Un album écouté du début à la fin fait une carte
  d’album, pas douze cartes de titres. Les mix du jour, le Radar et la recherche ne font pas de carte
  à eux : leurs titres reviennent un par un, comme avant.
- **Albums écoutés récemment** : huit au plus, du plus récent au plus ancien, même ajoutés depuis
  longtemps ; « Tout » mène à Bibliothèque › Albums.
- **Glisser une carte vers la droite ouvre le panneau, même fermé** (Mac, 1 100 px et plus) : album,
  playlist, mix du jour, mix personnel, ou titre, qui ouvre ses paroles. Quand la carte approche du
  bord droit, la place du panneau s’allume (« Déposer pour ouvrir ici ») ; lâchée ailleurs, rien ne
  s’ouvre.
- **Clic droit** sur une carte d’album, de playlist, de mix du jour ou de mix personnel : « Ouvrir dans
  le panneau » et « Ouvrir la page ». Sur une carte de titre de Reprendre, le menu du titre. Dans le
  menu de tout titre, sur Mac, l’entrée « Paroles » s’appelle désormais « Ouvrir dans le panneau » et
  ouvre ses paroles dans le panneau ; sur iPhone elle reste « Paroles ». Le ⋯ d’un mix personnel
  propose aussi le panneau.
- Le panneau tient deux contenus de plus : un mix du jour (ses titres et ses découvertes, comme sur sa
  page) et un mix personnel.

Côté serveur : `POST /api/plays` accepte `context` (`{type, id}`) et retient un album, une playlist de
l’utilisateur ou un mix personnel qui existent (schéma 19, `plays.context_kind` et `context_id`) ;
`GET /api/home` rend `recent` en entrées mêlées et une clé `albums`. Trois déclencheurs détachent les
écoutes d’un album, d’une playlist ou d’un mix supprimés ; une fusion d’albums les passe à l’album qui
reste. Forme et règles : `docs/contrat.md` § « L’accueil par type ».

Preuves :

- Suite : 1 468 tests (1 454 au départ), dont `tests/test_home_resume.py` (11) ; douze mutations vues
  rouges puis restaurées à l’octet (`mutation_probe.py`) : contexte écrit, contexte disparu ou du Radar
  refusé (double garde prouvée par une mutation des deux à la fois), carte du contexte, titre retiré,
  douze cartes, déclencheurs de rétention, fusion d’albums, ordre et nombre des albums, migration 19,
  retrait des déclencheurs avant le renommage de `plays` quand une base est rejouée depuis zéro.
- Migration : une base au schéma 18 (DDL de `v18.sql`) avec 50 écoutes, dont un tiers détachées,
  passe au schéma 19 avec ses 50 écoutes identiques colonne par colonne et le contexte vide
  (`test_schema_18_base_keeps_every_play_when_it_gains_the_context`). Sur une vraie base fictive : la
  bibliothèque de `scripts/qa_library.py` importée et écoutée (36 écoutes) par un serveur du commit de
  départ `4579fee`, au schéma 18, puis ouverte par `db.init` du lot : schéma 19, 36 écoutes avant et
  après, même empreinte SHA-256 des neuf colonnes d’origine, contexte vide sur les 36.
- Parcours réel `scripts/qa_flow_accueil.js` en WebKit, 50 contrôles sur 50 à 1 280 et 402 px : ordre des
  sections, « Ajouts récents » absente du DOM, type et destination de chaque carte, file des titres,
  ordre des albums ; glisser à la vraie souris d’une carte d’album, de mix personnel, de mix du jour et
  de titre, panneau fermé ; clic droit réel sur six cartes et une ligne de titre ; à 402 px, rien ne
  s’arme. Mutations d’interface rejouées dans une session neuve : sans la place du panneau fermé,
  6 contrôles rouges ; place allumée dès le départ du geste, 1 ; ancienne entrée « Paroles », 2 ; liens
  de mix hors du panneau, 3.
- `scripts/qa_flow_accueil_play.js` : une playlist neuve jouée 19 s dans WebKit passe en tête de
  Reprendre ; avec le contexte retiré du lecteur, elle n’y entre pas.
- 66 captures (33 routes, iPhone et Mac, dont `/playlist/2` et `/mes-mix/1`) sans débordement ni erreur
  JavaScript. Référence de géométrie comparée entre le code de départ et le lot sur la même
  bibliothèque : seule `/` bouge (la section disparue, et la barre de défilement de 12 px qui s’en va
  avec elle à 1 440 px). `docs/qa-reference.json` n’est pas réenregistrée.

Limites : la séparation entre titres et contextes vaut à partir de ce lot ; les écoutes d’avant n’ont
pas de contexte et restent des cartes de titres. Une longue écoute d’un mix du jour remplit Reprendre
de ses titres, comme avant.

**Le glisser d’une carte de titre dans l’app macOS (0.4.18).** Les cartes d’album, de playlist et de mix
se glissaient dans l’app, pas celles de titre : WebKit n’amorce un glisser que pour un lien ou une
image, et une carte de titre est un bouton. `[draggable="true"] { -webkit-user-drag: element; }` lève
la différence. Le glisser d’une carte de titre était vert dans WebKit de Playwright avant ce correctif
comme après : ce moteur-là n’a pas la règle de WKWebView, donc seule l’application tranche, et le
correctif est une règle de plateforme documentée, pas une mesure reproduite.

## La barre de progression (10 décembre 2026, 0.4.19)

Le lecteur plein écran montrait le point blanc du curseur et rien d’autre : la piste était absente.
Cause racine, mesurée : `.bar { display: none; }` (le lecteur du bas, caché sur mobile) portait aussi
sur `.seek .bar`, la piste du curseur, qui ne fixait jamais son `display`. Elle n’a donc jamais été
rendue, ni sur le téléphone, ni au Mac, depuis le début. `.seek .bar` fixe maintenant `display: block`.

Sur la feuille du lecteur, la partie jouée prenait la teinte de la pochette et se confondait avec le
fond : elle passe en blanc, et la piste reste à 24 % de blanc pour rester discrète sur une pochette
claire comme sur une sombre. Vérifié par les styles calculés au Mac (piste `rgb(46, 47, 52)`,
`display: block`) et sur la capture du lecteur du bas, où la piste apparaît enfin. La feuille du
téléphone n’a pas pu être capturée hors de l’appareil : la confirmation est celle d’Aurélien.

## L’icône de l’iPhone redevient celle de Melos (10 décembre 2026)

L’icône posée sur l’écran d’accueil était un carré noir à rayures rouge, jaune et bleu, resté d’un
autre projet : `static/apple-touch-icon.png` et `static/apple-touch-icon-precomposed.png` ne venaient
pas de Melos, et `static/index.html` déclarait deux fois la taille 180 × 180, dont une vers le fichier
de la racine. Les deux fichiers de la racine sont maintenant des copies octet pour octet de
`static/icons/apple-touch-icon.png` (180 × 180, RGB sans transparence), `index.html` ne garde qu’une
déclaration par taille (180 et 512) vers la vraie icône, et `scripts/render_icons.js` les rend avec
les autres. Preuves : SHA-256 égaux entre `/apple-touch-icon.png`, `/apple-touch-icon-precomposed.png`
et `/icons/apple-touch-icon.png` ; coins au vert du logo `rgb(30, 215, 96)` ; suite complète verte ;
re-mesuré le 10 décembre sur le serveur en marche et dans le bundle installé (même empreinte partout).

**Reste à la main, et c’est iOS qui le tient** : l’icône déjà posée sur l’écran d’accueil garde son
ancien dessin, parce qu’iOS ne rafraîchit jamais l’icône d’une app web installée. Il faut retirer
l’icône puis la remettre depuis l’adresse du tailnet ; les titres gardés sur le téléphone partent avec
le stockage du site, et le témoin propose de les remettre (I7).

## Le logo reste lisible quand l’écran passe en sombre (16 décembre 2026)

En mode sombre, l’écran d’accueil de l’iPhone et le Dock du Mac assombrissent le fond de l’icône et
gardent la clarté du signe : les barres noires devenaient noires sur noir. Elles sont blanches
désormais (option A choisie par Aurélien ; d’abord `#FFFFFF`, puis le blanc cassé `#F2F2F2` le même soir, le blanc pur étant jugé trop vif ; la tuile passe ensuite à `#1DB954`, l’ancien vert de Spotify, parce que le Dock éclaircissait `#1ed760` en menthe pâle), sur la même tuile verte, avec la même géométrie :
les icônes servies, les deux copies Apple de la racine, la source SVG, l’icône du Mac et la marque de
l’interface (barre latérale du Mac, en-tête de l’iPhone). Preuves : rendu de l’icône du Mac par le
moteur d’icônes du système (`scripts/icon_appearance.sh`), barres sur tuile à 13,8:1 en sombre contre
1,1:1 avant, 1,7:1 en clair ; `tests/test_icon_ink.py` (pixels des huit PNG servis, sources SVG,
marque), trois mutations vues rouges ; géométrie identique sur les 38 mesures de la référence ;
planches dans `docs/design/icone-sombre/`.

**Reste à la main** : l’icône déjà posée sur l’iPhone garde l’ancienne image ; la retirer de l’écran
d’accueil et la remettre depuis Safari. L’app du Mac prend la nouvelle icône à la prochaine release.

## La liste « Importés » et le tri par défaut (10 décembre 2026, publié en 0.4.24 le 11 décembre)

Une entrée **« Importés »** ouvre la section Playlists, dans la barre latérale du Mac comme dans
l’onglet de la Bibliothèque : une liste système (le type `imports`), remplie toute seule par les
titres venus d’un import, du plus récent au plus ancien, en lecture seule. Elle ne s’affiche qu’à
partir du premier fichier importé, ne liste pas les titres retirés, et `?radar=0` ne la retire pas.
Le compte, la durée et la mosaïque sont calculés par la même requête que le contenu ; il n’y a aucune
ligne de playlist à tenir. Preuves : `tests/test_imports_playlist.py` (cinq tests), trois mutations
vues rouges (filtre d’affichage retiré, `removed_at` ignoré, verrou des écritures levé) ; sur un
serveur d’essai, treize fichiers importés donnent « Importés · 13 titres » en tête de la grille et une
page sans « Ajouter des titres » ni Renommer et Supprimer dans le menu ; captures à 402 et 1 440 px,
zéro erreur JavaScript. Contrat : `docs/contrat.md`, qui porte ce troisième type de liste.

Le **tri par défaut** de la Bibliothèque est « Ajout récent » pour les titres, les albums et les
artistes ; les playlists gagnent le même choix (ajout récent, ou nom), les listes système gardant leur
place. Le tri n’est pas enregistré : chaque ouverture repart sur « Ajout récent ». Preuve : captures à
402 et 1 440 px, première ligne « Dernier métro » dans l’ordre d’import, albums dans l’ordre d’import
et non alphabétique, « Ajout récent » écrit à côté de l’icône de tri sur Mac ; suite complète verte.

**À trancher : « Supprimer de la bibliothèque… » efface la ligne tout de suite.** Le menu d’un titre
porte une entrée destructive qui appelle `DELETE /api/tracks/<id>` : la ligne part avec ses écoutes,
sans les trente jours de la Corbeille ; pour un fichier importé, seul le fichier reste. Relevé le
10 décembre en cherchant pourquoi le fichier d’essai importé sur le Bureau (`Essai import Melos.m4a`)
n’était plus dans la base : l’import l’avait bien écrit (`imported: 1`, et les traces de l’album
« Banc d’essai » et du chemin sont restées dans les pages libres du fichier SQLite), puis la ligne a
été effacée. Les seules voies qui effacent une ligne sont ce geste, la purge des trente jours et
« Vider la corbeille ». Deux options : (A) l’entrée passe par la Corbeille, qui devient le seul
chemin d’effacement définitif ; (B) on garde deux gestes distincts, et la feuille dit qu’elle ne se
rattrape pas.

## La page du Radar et sa pochette (11 décembre 2026, publié en 0.4.24)

Trois demandes d’Aurélien, faites ensemble. La section « Sorties repérées » part : elle répétait en
tuiles ce que la liste du Radar montre déjà, et il la trouvait inutile. La liste se lit désormais de
la plus récente à la plus ancienne (`radar_view` trie par `added_at` décroissant). « Artistes aimés »
garde sa rangée et gagne **« Voir la liste »**, qui ouvre une feuille avec tous les artistes suivis,
un rond, leur nom, leur dernière sortie, et un cœur plein pour en retirer un du suivi sans quitter la
page ; la feuille reste ouverte après un retrait, la page se recharge à la fermeture.

La pochette du Radar rejoint la famille des pochettes de mix : le mot **RADAR** en haut, et les
pochettes des sorties **en bas à droite**, à 22 px avec 6 px de recouvrement, exactement la taille de
celles des autres mix ; le grand carré en bas à gauche et sa taille de 34 px disparaissent. La cible
et la trame restent le dessin propre du Radar.

Le titre du Radar suit **la règle même des noms de mix**, partagée dans la feuille de style
(`.jcard .k.big, .radar-art .k.big`) : mesuré à 1 440 px le 11 décembre, « RADAR » et « NOUVEAUTÉS »
font 80,18 px de haut, même police, même graisse, même interligne, et le mot du Radar est centré à
0,5 px près sur sa carte (pixels de l’encre : 1 144 → 1 311 pour un centre de carte à 1 226,6). Sa
première version lui donnait une taille à part de 38 cqw, visiblement plus grosse : c’était faux, et
Aurélien l’a vu tout de suite. Corrigé et publié en 0.4.25 le 11 décembre.

Preuves : captures à 402 et 1 440 px de l’accueil (tuile) et de la page ; un retrait d’artiste exercé
au doigt (2 → 1 puis remis à 2 côté serveur), zéro erreur JavaScript ; `tests/test_follows.py` vert.
Limites : la feuille n’a été vue qu’avec deux artistes, et le mot RADAR n’a pas été comparé à un nom
de mix très long sur la même rangée.

**Reste à trancher (relevé le 11 décembre).** Dans Bibliothèque › Artistes, le cœur marque le suivi du
Radar, pas les titres aimés : H JeuneCrack a quinze titres aimés et pas de cœur, Alpha Wann n’a aucun
titre et en a un. Deux options : (A) le cœur reste le suivi, et le geste de suivre devient possible
depuis la liste ; (B) aimer un titre aime l’artiste, et le Radar surveille alors tous les artistes de
la bibliothèque. L’option B élargit le Radar et ses téléchargements à des artistes seulement croisés.

## « Reprendre » : les titres ne mangent plus les cartes (11 décembre 2026, publié en 0.4.24)

Aurélien ne voyait plus « Reprendre » sur son accueil alors qu’il avait écouté des albums la veille.
Mesuré dans sa base : deux albums écoutés avec contexte le 10 décembre à 18 h 56 et 18 h 06, puis
quarante lectures de titres lancées depuis la bibliothèque et les mix, qui ne portent aucun contexte.
`resume_entries` remplissait ses douze cartes avec ces titres, et l’accueil, qui les écarte depuis le
10 au soir, n’avait plus rien à montrer. « Récemment » ne veut pas dire « ce mois-ci » : c’est la
suite des douze derniers contextes, du plus récent au plus ancien, sans fenêtre de temps.

Le flux prend maintenant `contexts_only` : l’accueil demande les seuls contextes (album, playlist à
soi, mix personnel) et le flux complet garde les titres pour une autre surface. Preuves :
`tests/test_home_resume.py`, douze tests dont un qui noie un album sous quinze titres, mutation du
filtre vue rouge ; contrat mis à jour (`GET /api/home`) ; suite complète verte.

## Le balayage du lecteur plein écran (10 décembre 2026)

Dans la feuille du lecteur, un doigt posé sur la pochette ou sur le titre passe au morceau suivant
s’il part vers la gauche, au précédent s’il part vers la droite : plus de 60 px, et l’action tombe
au relâchement, jamais pendant le geste. Le balayage appelle `player.next()` et `player.prev()`, les
mêmes fonctions que les boutons, qui n’ont pas bougé ; vers la droite, le bouton Précédent relance
donc le titre au delà de 3 s, comme avant. L’axe le plus long tranche entre les deux gestes : un
mouvement surtout vertical ferme toujours la feuille (plus de 120 px vers le bas, vue en haut), et un
geste parti du curseur de la piste ne déplace que la lecture, la piste gardant son `touch-action: none`.
Rien ne s’affiche pour l’annoncer.

Mesuré par `scripts/qa_flow_swipe.js` (CDP `Input.dispatchTouchEvent`, `touchStart`, douze
`touchMove`, `touchEnd`, contexte 390 × 844 `hasTouch` et `isMobile`) sur la bibliothèque de
`scripts/qa_library.py`, album 1 : Atlas → Méridien à gauche, titre inchangé pendant le geste, flux
`/api/stream/2`, feuille restée ouverte, adresse `#/album/1` inchangée ; Méridien → Atlas à droite ;
44 px sans effet ; glissé de 0,2 à 0,8 sur le curseur, la lecture passe à 26,9 s pour 26,4 s
attendues, même titre ; 180 px vers le bas, la feuille se ferme. Deux mutations vues rouges :
l’appel à `player.next()` retiré (le titre ne change plus), et l’action déplacée dans `touchMove`
(le titre changeait pendant le geste). Restent non observés : le doigt sur l’iPhone lui-même, et le
balayage parti du bord gauche de l’écran, que Safari garde pour son propre retour.

## Ce qui ne marche pas, ou n’a pas été vérifié

- **iPhone réel** : la PWA est installée sur l’écran d’accueil depuis l’adresse HTTPS du tailnet, elle s’ouvre sans le Mac, **les commandes de l’écran verrouillé fonctionnent** et **l’app répond en 4G** (constats d’Aurélien, 7 décembre). La reprise après un appel entrant est confirmée par Aurélien le 16 décembre 2026.
- **Tailscale** : installé et appairé sur le Mac et l’iPhone (vérifié le 7 décembre : `serve status` publiait `https://macbook-pro-de-aurlien-1.tail9cb260.ts.net` vers `127.0.0.1:8642`, et `/api/health` répond 200 à travers cette adresse). **Depuis le 16 décembre 2026**, 443 publie Hermes (`127.0.0.1:9120`) et Melos vit sur `https://macbook-pro-de-aurlien-1.tail9cb260.ts.net:8443`, vers `127.0.0.1:8642` ; les Réglages affichent cette adresse avec son port.
- **API Spotify** : sans identifiants, seul le chemin page publique et CSV a été exercé. Le chemin API (liste complète, ISRC) est écrit et testé avec un faux serveur, jamais contre le vrai Spotify. Les applications Spotify récentes se voient parfois refuser des endpoints : à vérifier le jour où des identifiants sont enregistrés.
- **Page publique Spotify** : plafonnée à 100 titres, sans album ni ISRC. Au-delà, il faut un CSV ou des identifiants.
- **Discographie paginée** : écrite et testée avec un faux client qui reproduit la forme documentée, jamais exercée contre la vraie API.
- **Hors ligne sur iPhone** : un service worker exige localhost ou HTTPS. L’installation se fait donc par l’adresse HTTPS du tailnet, et non par l’IP locale ; en HTTP, la PWA joue mais ne s’ouvre pas hors ligne, et rien ne se garde sur le téléphone.
- **Hors ligne sur l’iPhone, confirmé sur l’appareil le 10 décembre 2026** : mode avion, un album gardé écouté en entier, et la place réellement accordée lue dans Réglages › Sur cet iPhone (50 Mo pour un album, effacé derrière). Un titre gardé sur le téléphone, écouté écran verrouillé, enchaîne sur le suivant : confirmé par Aurélien le 16 décembre 2026. Limites connues, sans essai sur l’appareil : iOS suspend une app en arrière-plan, un transfert attend donc que Melos revienne au premier plan ; `navigator.storage.persist()` a répondu `false` en Chromium ; deux iPhone partageraient le même témoin sur le Mac.
- **À vérifier sur l’iPhone, lot menus (D7)** : les trois arrêts d’un transfert sont prouvés dans Chromium et WebKit au format iPhone (Mac arrêté, flux muet, titre manquant), et la suspension est simulée (`visibilitychange` avec `visibilityState` forcé et un flux que le relais tait). Une vraie mise en arrière-plan par iOS, avec la coupure de socket qu’elle suppose, n’a pas été observée sur l’appareil.
- **Mix « Découverte », sélection vue contre le vrai catalogue le 16 décembre 2026** (D11) : sur le vrai Melos (0.4.26, 1 002 titres), le mix compte 20 titres, 16 de huit artistes absents de la bibliothèque (deux chacun) et 4 d’artistes connus, soit la part 70/30 prévue. Restait prouvé seulement sur un faux catalogue (tests) et sur une sélection fabriquée. Un vrai téléchargement déclenché par la lecture du mix n’a pas été fait : l’enchaînement est prouvé avec des découvertes que la bibliothèque possédait déjà, et le téléchargement lui-même passe par le geste existant de la recherche. Une découverte que le Mac n’arrive pas à télécharger est sautée, et la suivante prend sa place.
- **Dépendance à YouTube** : un changement côté YouTube peut casser les téléchargements jusqu’à la mise à jour de yt-dlp (bouton dans les réglages, vérification automatique chaque semaine).
- **Signature** : ad hoc, sans notarisation. macOS demande une confirmation au premier lancement (clic droit › Ouvrir). App arm64 seulement, macOS 13 ou plus.

## Ce qu’il te reste à faire à la main

Revu le 16 décembre 2026 : l’installation sur le Mac et sur l’iPhone, l’accès hors du domicile et les
mises à jour depuis Réglages › Version sont faits et confirmés, et la direction artistique est arrêtée
(celle de l’application telle qu’elle est, décision du 16 décembre). Il ne reste que :

1. **Facultatif, pour les playlists Spotify de plus de 100 titres** : une application Spotify gratuite,
   dont le Client ID et le secret se collent dans les réglages (ou un export CSV).
2. **Facultatif, la mesure de consommation pendant une lecture (P6)** : elle demande le mot de passe
   administrateur pour `powermetrics`.

Pour réinstaller de zéro : le DMG de https://github.com/geasshin/melos/releases/latest, glisser Melos
dans Applications, premier lancement par clic droit › Ouvrir (app non notarisée, décision du
8 décembre) ; sur l’iPhone, l’adresse HTTPS du tailnet ouverte dans Safari, puis Partager › Sur l’écran
d’accueil.

## Réglages et maintenance

- Réglages › dossier musique : changeable à tout moment ; les morceaux existants ne bougent pas.
- Réglages › yt-dlp : « Mettre à jour » puis « Relancer Melos » quand un téléchargement échoue par refus de YouTube.
- Sauvegarde : une archive par semaine (base et pochettes, jamais l’audio), restaurable depuis la vue Sauvegarde. La musique elle-même se sauvegarde en copiant `~/Music/Melos`.
- Journal : `~/Library/Logs/Melos/server.log` (application macOS) et `~/Library/Application Support/Melos/logs/melos.log` (serveur).

## Le Mac qui s’endort pendant la lecture (A4, 8 décembre 2026, branche `lot/reveil`, publié)

Mesuré par `scripts/qa_flow_sleep.js` (relais `scripts/qa_sleep.py` : `SIGSTOP` puis `SIGCONT` sur le vrai serveur, audio bridé), sans aucun geste, `performance.timeOrigin` et une marque de page inchangés (aucun rechargement).

| Cas | Pendant le sommeil | Au réveil |
|---|---|---|
| Morceau diffusé par le Mac (30 et 180 s) | joue ~12 s de tampon puis se met en pause | reprend à la position quittée, son en 0 à 0,2 s |
| Coupure au début d’un titre en descente | joue ce qui est arrivé, pause | reprend à la position quittée |
| Morceau entier sur l’iPhone, suivant absent (30 et 180 s) | joue jusqu’à sa fin, puis silence | **le suivant part de son début en 0,2 s** (avant : lecture arrêtée) |
| Le même, fini avant que la coupure soit constatée | le suivant attend le Mac | il part au réveil, de son début |
| Titres gardés | s’enchaînent sans silence (0,3 s) | la file continue |
| Seul titre gardé de la file | il est rejoué depuis son début (répétition sur ce qui est jouable) | il continue, puis la file reprend |
| Mac 1440 × 900 | rien n’est gardé : pause à la coupure, même un morceau entier en tampon | reprise à la position, puis le suivant |
| Reprise refusée faute de geste (simulé) | | aucun son ; « Lecture interrompue » avec Reprendre, qui relance le bon titre et part avec le son |

Écoutes : gardées sur l’appareil (`static/js/plays.js`, `localStorage`) avec leur heure et un identifiant, envoyées au retour du Mac (0 s après son retour, mesuré), au lancement et à chaque nouvelle écoute ; le Mac les compte une fois (cinq écoutes faites pendant un sommeil de 3 min, toutes reçues à leur heure). App relancée pendant le sommeil : ouverte en 3,1 s par la coque gardée (23 s avant, au réveil), l’écoute gardée part au réveil, comptée une fois à son heure (il y a deux heures).

Preuves : 26 parcours verts sur le code final (Chromium et WebKit, iPhone et Mac, 30 et 180 s) ; suite 1324 ; mutations vues rouges : `play_id` retiré de l’insertion (3 tests), reprise à la frontière retirée (3 contrôles du parcours), envoi au retour retiré (parcours, sommeil de 45 s), coque d’avant (ouverture à 23 s).

Non fait dans ce lot : la référence de géométrie (`qa_reference.js` + `qa_compare.py`) et les 48 captures (`qa_capture.js`) n’ont pas été rejouées, faute de temps ; une seule ligne d’interface est née (« Lecture interrompue », visible seulement après un refus).

Limites et à voir sur l’iPhone réel : un refus de `play()` sans geste par Safari n’est que simulé ; une vraie veille du Mac (capot fermé) et le tailnet qui se rebranche au réveil ne sont pas mesurés ; au lancement pendant le sommeil, le lecteur et les vues attendent encore jusqu’à 15 s le délai des requêtes avant de passer à ce que l’appareil garde ; un arrêt de 3 s au réveil sur un titre gardé a été vu une fois sur deux essais du cas « seul titre gardé » en Chromium, non reproduit ensuite.

## Lecture à l’œil de l’interface (R5, G5, 9 décembre 2026, branche `lot/r5`, publié)

36 routes lues une à une en 402 × 874 et 1 440 × 900 (72 captures, bibliothèque fictive), chaque constat recontrôlé par une mesure DOM. Ce qui change à l’écran :

| Où | Avant | Maintenant |
|---|---|---|
| Mix du jour, playlist, mix d’artistes (Mac) | un rectangle gris « MIX DU JOUR », « PLAYLIST », « MON MIX » au-dessus du titre | plus rien au-dessus du titre (G5), sur aucune page |
| Aperçu d’un import Spotify | « FICHIER CSV » au-dessus du nom | le nom seul ; le propriétaire de la playlist passe dans la ligne de détails |
| Barre latérale (Mac) | filet de Téléchargements plus court que celui des playlists | les deux filets d’un bord à l’autre |
| Bibliothèque › Playlists | « Radar · 0 titre » sous « Radar » | « 0 titre » |
| Sur cet iPhone | « Place accordée » décalée de 14 px sous sa ligne | serrée comme les autres lignes |
| Recherche, ronds d’artistes | « Brume Électri… » | le nom entier, sur deux lignes au besoin |
| Tous les boutons, iPhone | 40 px de cible | 44 px, dessin inchangé |
| Radar et mix d’artistes vides, iPhone | état vide calé à gauche sous un en-tête centré | centré |
| Réglages › Réseau | « Ouvre une de ces adresses » pour une seule adresse | « Ouvre cette adresse » |
| Paragraphes d’aide | un mot seul en fin de paragraphe (« que ce soit. ») | lignes équilibrées |

Preuves : `tests/test_header_surtitle.py` et `tests/test_touch_targets.py` (une mutation chacun, vue rouge puis verte) ; `scripts/qa_capture.js` sur 36 routes × 2 tailles sans débordement ni erreur JavaScript (seul le 503 du catalogue coupé, attendu hors ligne) ; référence de géométrie : seuls écarts le mix du jour (date) et `/bilan` (−21 px, G5), réenregistrée puis reconfirmée sans écart. Détail et captures avant/après : `docs/design-pass.md` § « Lecture à l’œil des routes », `docs/captures/r5/`.

Pas appliqué : les pages larges (G6) attendent un choix entre trois directions montrées en planches (`docs/captures/r5/g6/`). À voir sur l’iPhone réel : la cible de 44 px des boutons se mesure ici par `elementFromPoint` dans WebKit émulé, pas au doigt.

## Une ligne de titre se glisse vers le panneau, depuis toutes les listes (10 décembre 2026, fusionné)

Le glisser d’une ligne de titre porte désormais deux types de données dans le même geste :
`application/x-melos-track` (dépôt dans une playlist, inchangé) et `application/x-melos-page` (le
panneau, qui ouvre les paroles du titre). Les deux sont posés une seule fois, dans `useTrackDrag`
(`static/js/panel.js`) : la Bibliothèque, une playlist, un mix, un artiste, la recherche, l’historique
et le Radar en héritent, aucune vue n’a changé. Le geste s’arme à partir de 1 100 px, la largeur où le
panneau tient une page ; sous 900 px il ne s’arme pas du tout, et entre les deux seul le dépôt dans une
playlist reste armé. Au dépôt, la playlist modifiable que le panneau tient passe avant l’ouverture :
un titre lâché sur ce panneau s’y ajoute comme avant ; lâché sur tout autre panneau (paroles, file,
album, mix), il ouvre ses paroles.

Preuves : `scripts/qa_flow_drag_panel.js`, 31 contrôles verts en Chromium à 1 440 × 900 sur la
bibliothèque fictive. Mesures relevées : `dragstart` d’une ligne de bibliothèque
`["application/x-melos-track", "application/x-melos-page"]`, panneau `page-drop-ready drop-over`
pendant le survol, puis `.panel-sub` = « Après minuit · Lune Basse », le titre de la ligne glissée ;
idem depuis une ligne de playlist et une ligne de mix, et avec la barre latérale vidée de toute
playlist (le panneau suffit à armer le geste). Le dépôt dans une playlist de la barre latérale et dans
celle que le panneau tient ajoute toujours côté serveur (`GET /api/playlists/<id>`), sans ouvrir de
paroles. À 860 px, aucune ligne ne s’arme. Mutation : `setData(PAGE_TYPE)` retiré de `dragTrack`,
10 contrôles rouges sur 31, remis, 31 verts. `scripts/qa_flow_panel.js` (35 contrôles, dont un qui
figeait l’ancien « rien ne s’ouvre » sur un album, et le geste vers la barre latérale vérifié à
1 000 px) et `scripts/qa_flow_h4.js` (33) verts ; suite 1 468 tests, 1 ignoré.

Limites : les lignes de la file d’attente (`.queue-list`) gardent leur réordonnancement au pointeur et
ne se glissent pas vers le panneau ; les lignes d’une tracklist d’album (`AlbumRow`) ne sont pas des
`TrackRow` et ne portent pas le geste. Rien mesuré sur l’iPhone réel : à 402 px aucune ligne ne
s’arme, ce qui était déjà le cas.

## L’accueil en quatre sections (10 décembre 2026, fusionné)

« Mix du jour » en tête, avec **cinq tuiles** : Quotidien, Nouveautés, En boucle, Découverte et
**Radar de sorties**, à droite, présent même quand le radar n’a rien (il n’annonce alors aucun compte
et garde sa pochette de remplacement). Puis « Reprendre » avec les seuls contextes (album, playlist,
mix), « Écoutés récemment » avec les titres seuls et l’album où ils vivent écrit dessous, et « Mes mix
et mes playlists » en une section. « Tes playlists », « Albums écoutés récemment » et l’ancienne
rangée Radar ont quitté la page.

Mesures : à 1 280 px, une tuile de Reprendre fait 176 × 230,8 avec un visuel carré de 176, une ligne
d’Écoutés récemment 916 × 63,9 avec une vignette de 40 ; à 402 px, 136 × 190,8 (visuel 136) contre
370 × 68,5 (vignette 48). La tuile du Radar a la hauteur de toutes les jaquettes de mix (263 × 227,
bas à 375 px) et rejoint leur texte.

Reste connu : les mix ne s’alignent pas tous entre eux dans la rangée (deux textes à 391 px, un à
383) ; le contexte d’un titre est l’album où il vit, pas la playlist d’où il a été lancé, parce que
`/api/home` ne transporte pas ce champ ; un titre lâché sur le panneau qui tenait un album remplace la
vue par ses paroles.

## Les téléchargements qui n’aboutissent pas, et la croix de l’historique (11 décembre 2026)

Deux demandes d’Aurélien après son ajout de 975 titres à la main.

- **La page Téléchargements montre ce qui n’a pas abouti.** Elle n’avait qu’une liste de cinquante
  lignes, et « Effacer les terminés » emportait les échecs avec les réussis : un échec disparaissait au
  premier nettoyage, et un échec plus ancien sortait de la fenêtre. Elle a maintenant quatre sections
  (À choisir, En cours, N’ont pas abouti, Réussis), le compte des échecs et deux effacements séparés.
  Côté serveur, `scope=recent` transporte `failed` (jusqu’à 300, jamais noyés par les cinquante
  derniers), `failed_total` et `choices` (jusqu’à 100) ; l’effacement prend une portée, `done` par
  défaut, `failed` ou `all`. Preuves : `tests/test_downloader.py` (deux tests neufs, dont un échec
  ancien caché derrière soixante jobs), `scripts/qa_seed_downloads.py` et
  `scripts/qa_flow_downloads.js` (17 contrôles sur 17 en WebKit à 1440 et 402, captures lues), contrat
  mis à jour.
- **Une croix efface tout l’historique de recherche.** `DELETE /api/search/history` sans `q` vide les
  requêtes et les artistes, et pose `cleared_at` : les écoutes d’avant l’effacement ne ramènent plus
  les ronds par la table `plays`, qui les garde pour les statistiques. Une écoute d’après revient
  normalement. Preuves : `tests/test_search_history.py` (un test neuf), le parcours, l’API relue vide
  et un rechargement qui ne ramène rien.
- **La ligne d’un album en cours n’a plus deux icônes, ni de cadre bleu.** Relevé par Aurélien sur une
  capture : la ligne du titre en cours affichait son icône pause fixe et, au survol ou au focus, le
  bouton de survol par-dessus, empilés dans la même case. La barre espace dessinait en plus un cadre
  bleu autour de la rangée, parce que le clic souris laissait le focus dessus. Une seule icône
  maintenant, et un clic souris rend le focus : Espace met en pause sans rien dessiner. Le focus
  clavier reste visible quand on navigue au clavier. Preuve : `scripts/qa_flow_row_focus.js`
  (10 contrôles sur 10 en WebKit).
- **Un refus de cohérence s’écoute avant de choisir.** Quand aucune version ne correspond à la durée
  attendue, le job ne finit plus en échec : il passe en `choice` avec les **trois versions les plus
  proches**, chacune écoutable sur place et gardable d’un bouton. Le fichier est préparé par le Mac au
  premier appui, servi en Range, puis effacé au choix, à l’annulation ou à l’effacement du job. C’est
  la réponse à « Deux frères » : les quinze titres refusés le 7 décembre n’ont aucune version
  certifiable, et l’écoute permet de trancher sans que Melos garde un mauvais morceau tout seul.
  Preuves : `tests/test_preview.py` (sept tests, dont un refus hors du choix et l’effacement ciblé) et
  `tests/test_downloader.py` (le refus devient un choix de trois versions au plus) ; parcours
  `scripts/qa_flow_preview.js` (9 contrôles sur 9 en WebKit, capture lue).

Le constat qui a motivé la correction, mesuré sur la base réelle et les journaux : **864 échecs de
téléchargement enregistrés depuis le 6 décembre**, dont **799 sur un blocage anti-robot du catalogue**
(le 11 décembre entre 13 h 26 et 15 h 43), 64 « aucune version vérifiable » (le garde de cohérence) et
1 refus 403. Sur les 845 vidéos qui ont échoué au moins une fois, 730 n’apparaissent pas dans la
bibliothèque à la fin. Aucun fichier manquant en revanche : les 975 lignes de la bibliothèque ont
leur fichier sur le disque.

**Ce que la mise à jour du moteur fait, et ne fait pas.** yt-dlp se met à jour tout seul une fois par
semaine depuis le planificateur, et le bouton des réglages sert quand un téléchargement est refusé. Une
nouvelle version installée demande une relance de Melos, et l’écran le dit. Aujourd’hui le moteur est à
jour (2026.12.06, vérifié à 13 h 48) et aucune relance n’était nécessaire. En revanche, il ne débloque
pas un blocage anti-robot : c’est le catalogue qui refuse, pour quelques minutes, quand les
téléchargements s’enchaînent par centaines.

## Un album à plusieurs artistes (C-49, 16 décembre 2026, publié en 0.4.27)

Relevé par Aurélien le 15 décembre : sur la fiche de Huntrill, « REPLICA 2 » n’avait ni cœur ni
mention « dans ta bibliothèque », alors que l’album y est, aimé, avec ses 11 titres. Le catalogue
donne à l’album deux artistes principaux, Hologram Lo’ (le réalisateur) et Huntrill, mais tous ses
titres sont crédités Hologram Lo’ : la bibliothèque rangeait donc l’album sous Hologram Lo’ seul, et
Huntrill perdait aussi ces 11 titres dans la recherche, le filtre par artiste et le compteur de sa
fiche (14 au lieu de 25).

- **Les artistes principaux d’un album sont gardés** (schéma 20) : table `album_credits`, par nom
  normalisé et identifiant Deezer, sans créer de fiche d’artiste ; la vue `track_artists` en tire
  les titres de chaque artiste. Les deux fiches restent distinctes, rien n’est fusionné ni déplacé,
  comme Aurélien l’a précisé.
- **Ce qui les lit** : le filtre par artiste de la bibliothèque et le compteur de la fiche, la
  recherche (plein texte et page Recherche), la fiche artiste (titres, albums), Bibliothèque ›
  Artistes, les mix d’artistes.
- **La discographie reconnaît l’album** rangé sous un autre de ses artistes : cœur plein, « dans ta
  bibliothèque », le clic mène à `/album/<id>`. Un titre égal ne suffit jamais : la fiche du
  catalogue doit nommer l’artiste de l’album local.
- **La fiche catalogue d’un album mène à l’artiste de l’album** (nom de l’en-tête et « Aller à
  l’artiste »), plus à celui d’où l’on vient.
- **« Tout est déjà dans ta bibliothèque »** relit maintenant la bibliothèque, au lieu de laisser le
  cœur vide.
- **D’où viennent les crédits** : la page d’un album, la fiche catalogue d’un album présent, la
  discographie, et une tâche de fond qui lit cinq albums par minute jusqu’à avoir tout vu
  (`albums.credits_checked_at`).

Preuves. `tests/test_album_credits.py`, 14 tests (noms fictifs, dépôt public), suite complète à
1 524 tests verts. Mutations vues rouges puis restaurées à l’octet : le filtre par artiste remis sur
le seul artiste des titres, la vérification de la fiche retirée de la discographie (un album d’un
autre artiste au même titre est alors reconnu), les déclencheurs de l’index non recréés à la
migration (une base d’avant n’indexe jamais un crédit), le crédit retiré de la page Recherche.
Mesuré sur une copie de la vraie base, jamais sur l’originale : avant, 14 titres pour Huntrill au
filtre, à la recherche et sur la fiche ; après la seule visite de sa discographie, 25 partout, et
REPLICA 2 reconnu (album 55). La tâche de fond a lu les 199 autres albums en 97 s et trouvé leur
fiche pour 194 ; 15 albums ont plusieurs artistes principaux (dont « Bitume Caviar », « Air Max »,
« Soleil d’hiver »). Rendu vérifié dans WebKit à 1 440 px sur cette copie (chemins audio
neutralisés, serveur sans tâches de fond) : tuile avec cœur plein et « dans ta bibliothèque », lien
vers `#/album/55`, compteur « 25 titres likés », bibliothèque filtrée à 25 lignes, fiche catalogue
qui mène à Hologram Lo’, aucune erreur JavaScript. Temps mesurés sur cette copie : Bibliothèque ›
Artistes 4,8 ms, filtre par artiste 0,9 ms.

Limites. Un album en double (même disque rangé deux fois) n’est pas l’affaire des crédits : c’est
C-50, section suivante. La fusion de deux artistes
ne déplace pas les crédits qui portaient le nom de l’artiste absorbé (ils restent reliés par
l’identifiant Deezer quand l’artiste gardé en a un). La suite `qa_capture.js` n’a pas été rejouée :
le changement d’interface tient en un lien et un rafraîchissement, vérifiés sur les deux pages.

## Un disque coupé en deux (C-50, 16 décembre 2026, publié en 0.4.27)

Relevé en mesurant C-49 : quatre disques de la vraie bibliothèque existaient en double, chacun sous
un artiste différent, parce qu’un titre entre dans l’album de son propre artiste. « Erzulie
(Interlude) », crédité Pee Magnum, téléchargé avec l’album de Luidji, avait ouvert un second
« Tristesse Business : Saison 1 » sous Pee Magnum, et la page de l’album de Luidji l’affichait
absent. Même cas pour « Bitume Caviar (vol.1) », « Du pain et des jeux » et « R.I.P.R.O Volume 1 ».
Aurélien a choisi l’option A le 16 décembre : corriger pour l’avenir et réparer l’existant.

- **La règle** (`melos/album_merge.py`) : l’album principal est celui dont l’artiste est l’artiste
  de la fiche du catalogue (ou son seul artiste principal présent) ; un album d’invité ne le rejoint
  que si chacun de ses titres figure dans la tracklist de la fiche, par ISRC ou titre. Sans fiche,
  sans propriétaire clair ou avec un seul titre étranger au disque, rien ne bouge. Seul
  `tracks.album_id` change : le fichier reste où il est, le titre garde son artiste (la fiche de
  l’invité le montre toujours), l’album principal hérite du like, l’album vidé disparaît.
- **Quand** : après chaque téléchargement rangé dans un album dont le titre existe deux fois (aucun
  appel au catalogue sinon), et une fois par jour pour l’existant. Les quatre doublons de la vraie
  bibliothèque seront donc rattachés à la première passe qui suit l’installation.

Preuves. `tests/test_album_merge.py`, 6 tests (noms fictifs) : rattachement, deux albums au même
titre qui ne se touchent pas, propriétaire qui reste l’artiste du disque même quand l’invité arrive
le premier, aucun propriétaire présent, catalogue muet, déclenchement après un téléchargement sans
appel inutile. Mutations vues rouges puis restaurées : un titre accepté sans être dans la tracklist,
le propriétaire choisi par nombre de titres. Sur une copie de la vraie base : 4 albums rattachés,
4 titres déplacés, chemins des 1 002 titres identiques avant et après, `integrity_check` « ok »,
aucune clé étrangère cassée, seconde passe sans rien à faire.

## Le mix quotidien (C-51, 16 décembre 2026, publié en 0.4.27)

Aurélien trouvait le mix quotidien « quasiment le même à chaque fois ». Mesuré sur une copie de la
vraie base (955 titres aimés, 75 artistes, 860 titres jamais écoutés), en tirant les mix de quatorze
jours d’affilée :

- **Les titres changeaient bien** : 3 à 7 titres sur 30 en commun avec la veille, le mix est
  renouvelé chaque nuit (lignes du 16 décembre écrites à 00 h 00).
- **Les artistes, non** : 7 à 9 artistes par jour, 11 en quatorze jours, et H JeuneCrack prenait 8 à
  11 titres sur 30. La part « discographies peu parcourues » n’admettait qu’un artiste dont un titre
  avait déjà été écouté : 65 artistes sur 75 n’y entraient jamais. La part « délaissés depuis deux
  mois » est vide sur une bibliothèque de dix jours, et ses huit places retombaient sur les mêmes
  réserves. Ce n’était donc pas seulement le manque d’écoutes.

Correction : tout artiste de la bibliothèque entre dans la part d’exploration (la bibliothèque, ce
sont les titres aimés), et trois titres au plus par artiste, plafond qui monte d’un cran à la fois
quand la bibliothèque compte trop peu d’artistes. Après : 15 à 19 artistes par jour, 56 en quatorze
jours, 1 à 5 titres en commun avec la veille ; le mix du 16 décembre prend 10 titres sur 30 dans ce
qui tourne (le tiers prévu par D9) et s’ouvre toujours sur deux titres familiers. Preuves : `tests/test_daily_mix_breadth.py`, 3 tests ;
mutations vues rouges : l’ancienne règle d’exploration, le plafond retiré, le plafond qui saute d’un
coup au lieu de monter. La suite des mix existante passe sans retouche.

Les autres mix, vérifiés le même jour sur le vrai Melos : **Nouveautés** rend les 30 derniers titres
aimés dans l’ordre du like (décision du 10 décembre), soit aujourd’hui 15 titres de Médine d’affilée
en tête, l’album aimé en dernier ; **En boucle** rend les 30 titres les plus écoutés sur quatorze
jours (Alpha Wann 8, Kaaris 7, Asinine 6), il ne bouge qu’avec l’écoute ; **Découverte** change chaque
semaine (20 titres, 70/30). Les quatre mix sont régénérés chaque nuit. Suite complète : 1 533 tests.

## Quand la plateforme refuse (C-52, C-53, 16 décembre 2026, publié en 0.5.0)

Relevé dans le journal du vrai Melos : le 11 décembre, pendant l’ajout d’environ 900 titres, YouTube a
répondu « confirm you’re not a bot » de 14 h 22 à 15 h 43, et la file a continué. 781 téléchargements
ont échoué l’un après l’autre, chacun retenté une fois, soit environ 1 600 requêtes depuis l’adresse du
domicile pendant le blocage. Le même jour, 7 vidéos réservées aux adultes ont fait échouer leur titre
avec la phrase de la vérification (« réessaie plus tard ou mets à jour yt-dlp »), qui ne pouvait servir
à rien.

- **C-52** (`melos/downloader.py`) : au premier refus de l’adresse, le titre repasse en attente sans
  erreur, et la file s’arrête une heure ; la pause double si le refus revient dans les six heures qui
  suivent la reprise, jusqu’à huit heures. La page Téléchargements le dit en une ligne en tête de
  « En cours » (« En pause jusqu’à 14:33 · 12 titres en attente ») avec « Reprendre ». Mesuré en 402 et
  1 440 px sur la bibliothèque fictive : ligne alignée sur les titres, aucun débordement, « Reprendre »
  fait disparaître la ligne et relance la file.
- **C-53** : une vidéo réservée aux adultes fait essayer la version suivante de la recherche, deux au
  plus, seulement si elle est prouvable (même morceau, bonne durée) ; sinon le titre échoue avec
  « Cette version est réservée aux adultes, et aucune autre version sûre n’a été trouvée. » Une vidéo
  restreinte n’arrête pas la file. Passer la vérification d’âge demanderait les cookies d’un compte
  Google adulte vérifié : écarté pour l’instant (risque de blocage du compte).

Preuves : `tests/test_platform_refusals.py`, 8 tests ; mutations vues rouges puis restaurées : le titre
refusé passe en échec au lieu d’attendre, le fil qui ignore la pause, une autre version prise sans être
prouvable, la pause qui ne double pas, l’absence de nouvel essai sur une vidéo restreinte.

Rangement du même jour : la relecture de fond des crédits d’album s’arrête au premier silence du
catalogue au lieu de le solliciter album après album, désormais protégé par un test (mutation vue
rouge) ; les vérifications sur l’appareil (glisser depuis le Finder, titre gardé écouté écran verrouillé
qui enchaîne, reprise après un appel) sont inscrites comme faites, sur la confirmation d’Aurélien.

## Un serveur qu’on laisse tourner des mois (16 décembre 2026, publié en 0.5.0)

Audit du 16 décembre, avant une 0.5 qu’Aurélien veut laisser tourner sans y toucher : ce qui grossit
ou casse en silence. Mesuré dans `~/Library/Application Support/Melos` après dix jours, puis corrigé :

| Ce qui s’accumulait | Mesure | Maintenant |
|---|---|---|
| Images distantes (`cache/img`, servies par `/api/image`) | 528 Mo, 4 171 fichiers, aucune purge | une passe par jour : rien qui n’a pas servi depuis 60 jours, 200 Mo au plus, les moins récemment servies partent d’abord (une image servie rafraîchit sa date). Sur la vraie bibliothèque : 328 Mo à retirer à la première passe |
| Dossiers de mise à jour (`cache/melos-update-*`) | 22 dossiers, 1,8 Go | le bundle décompressé a des dossiers en lecture seule : `rmtree(ignore_errors=True)` échouait en silence (3 361 refus sur un dossier copié). Le droit d’écriture est rendu avant d’effacer ; nettoyage au démarrage et chaque jour. Essai sur une copie d’un vrai dossier : effacé |
| Réponses du catalogue sur disque (`cache/deezer`) | 1 285 fichiers, dont 760 expirés | les expirées partent chaque jour |
| Réponses du catalogue en mémoire | sans borne jusqu’au redémarrage | 2 000 au plus |
| Copie du journal par la sortie d’erreur (`~/Library/Logs/Melos/server.log`, qui ne tourne pas) | 1,4 Mo en dix jours, le même volume que `melos.log` | n’y vont plus que les avertissements et les erreurs ; `melos.log` tourne toujours à 5 Mo × 3. L’arrêt du serveur quand la coque disparaît passe en avertissement pour y rester |
| Une tâche de fond en panne durable | une trace complète par minute | la trace une fois par heure et par tâche, une ligne courte sinon |
| Sauvegarde hebdomadaire en échec | rien à l’écran | l’écran le dit une fois au premier échec (« La sauvegarde de la semaine n’a pas pu s’écrire. Melos réessaie toutes les six heures. »), pas à chaque réessai |
| Serveur permanent (LaunchAgent, option non activée chez Aurélien) | refusait d’installer une mise à jour : les variables de la coque n’étaient pas transmises | `MELOS_BUNDLE` et `MELOS_APP_PATH` passent dans le plist |

Preuves : `tests/test_long_run.py`, 10 tests ; une mutation par règle, toutes vues rouges puis
restaurées (plafond des images, date rafraîchie au service, purge des réponses expirées, borne de la
mémoire, effacement des dossiers en lecture seule, avis de sauvegarde une seule fois, niveau de la
sortie d’erreur, variables du plist, trace horaire des tâches en panne).

Laissé tel quel, jugé sans effet à l’échelle de la bibliothèque : le cache des paroles d’un titre
supprimé (7,9 Mo pour 1 002 titres), la table des écoutes sans rétention (297 lignes en dix jours), un
dossier `.data` de 400 Ko laissé par chaque mise à jour de yt-dlp, les fichiers temporaires d’une
sauvegarde coupée net, et les tâches de fond qui passent l’une après l’autre dans un seul fil (une
passe longue retarde les autres sans les empêcher). Le contrôle de version part à chaque ouverture de
Réglages ou retour sur l’app, au plus toutes les 30 minutes (13 par jour mesurés) : une requête à
GitHub, sans effet visible.

## Blocage à la fermeture lors d’une mise à jour macOS (2 janvier 2027, sur `main`)

Constaté sur Melos 0.5.9 (pid 675, relevé par `sample` et `~/Library/Application Support/Melos/logs/update.log`) :
après un clic sur la mise à jour, `swap.sh` attendait la fin du processus jusqu’à expiration (`le processus tourne encore, abandon`), l’application ne se fermait plus (⌘Q et Dock › Quitter sans effet), et les boutons « Vérifier » et « Mettre à jour » de Réglages › Application restaient indéfiniment sur « Vérification… » et « En cours… ».

- **Cause** (`desktop/MelosApp.swift`) : `installAppUpdate` appelait `NSApp.terminate(nil)` depuis `DispatchQueue.main.asyncAfter`. Lorsque l’agent Cloud tournait, `applicationShouldTerminate(_:)` renvoyait `.terminateLater` (boucle d’événements imbriquée dans `-[NSApplication _shouldTerminate]`) et attendait `NSApp.reply(toApplicationShouldTerminate: true)` via `DispatchQueue.main.async`. Comme la file principale GCD était déjà engagée dans `_dispatch_main_queue_drain` pour `NSApp.terminate(nil)`, aucun autre bloc `DispatchQueue.main` ne pouvait s’exécuter : `reply(toApplicationShouldTerminate:)` et `resolveJSON` restaient gelés à vie.
- **Correction** (`desktop/MelosApp.swift`) :
  - `NSApp.terminate(nil)` est planifié via un `Timer` sur `RunLoop.main` (mode `.common`), hors de `DispatchQueue.main`.
  - `NSApp.reply(toApplicationShouldTerminate: true)`, `resolveJSON` et `restartCloudAgent` (après mise à jour de `yt-dlp`) passent par `CFRunLoopPerformBlock(CFRunLoopGetMain(), commonModes)` + `CFRunLoopWakeUp`.
  - Garde anti-double lancement sur `installAppUpdate`, lecture concurrente de `stdout`/`stderr` dans `runUpdater`, validation JSON dans `resolveJSON`.
- **Preuves** : reproduction réelle dans un binaire AppKit (`bug`: blocage > 2 s, `fixed`: sortie code 0 en 0,233 s, `fixed_even_from_gcd`: sortie code 0 en 0,241 s) ; `swiftc -typecheck desktop/MelosApp.swift` ; `tests/test_updater.py::test_macos_shell_never_deadlocks_terminate_on_dispatch_main` (116 tests `pytest` verts, 10 tests Vitest + `tsc --noEmit` verts).

## Bouton cœur cliquable sur chaque ligne de titre (2 janvier 2027, publié en 0.5.13)

- **Constat** : le cœur d’une ligne d’album (`AlbumRow`) permettait déjà de retirer ou remettre un like en un clic à droite avant la durée, mais dans la bibliothèque (et les autres listes utilisant `TrackRow`), le cœur n’était qu’une icône statique sous le titre.
- **Correction** :
  - `static/js/ui.js` : `TrackRow` et `TrackList` acceptent `showLike = true`. Quand il est actif, le bouton cœur (ou l’œil barré si le titre est masqué) est affiché dans `.end` avant la durée, avec les mêmes appels `setLike` / `setMuted` que `AlbumRow`, et le badge statique sous le titre est retiré. `AwayRow` réserve la même case `.heart-slot`. Le `onKeyDown` de `.trow` ne déclenche la lecture que lorsque `e.target === e.currentTarget`.
  - `static/js/views/library.js` : le mode d’ajout à une playlist (`addTo`) passe `showLike=${false}` pour ne pas cumuler cœur et bouton `+` / `✓`.
  - `static/js/views/mix.js` : `MixEntries` n’ajoute plus de case `.heart-slot` manuelle sur `TrackRow`, les durées restant alignées avec `CatalogRow`.
  - `static/sw.js` : version de coque incrémentée à `melos-shell-1.0.112`.
  - `tests/test_row_grammar.py` : garde `test_track_row_has_interactive_like_button_in_end()`.
- **Preuves** : `pytest` vert (117 tests), `cloud` `tsc --noEmit` et Vitest verts (10/10), release `v0.5.13` et déploiement Melos Cloud.

## Retrait d’un like sans fenêtre modale (2 janvier 2027, publié en 0.5.14)

- **Constat** : cliquer sur le cœur pour retirer un titre ouvrait une fenêtre modale (`Unliked` : « Laisser faire » / « Supprimer maintenant ») après que le titre avait déjà été retiré côté serveur et de la liste.
- **Correction** :
  - `static/js/actions.js` : `setLike(track, false)` n’ouvre plus `openSheet('unliked', ...)` ; il affiche un toast non bloquant « Retiré de ta bibliothèque » avec le bouton « Annuler » (`setLike(track, true)`).
  - `static/js/sheets.js` : suppression de la feuille `Unliked` et de son `case 'unliked'`.
  - `static/sw.js` : version de coque incrémentée à `melos-shell-1.0.113`.
  - `tests/test_row_grammar.py` : garde `test_unlike_does_not_open_confirmation_sheet()`.
- **Preuves** : `pytest` vert (118 tests), `cloud` `tsc --noEmit` et Vitest verts (10/10), release `v0.5.14` et déploiement Melos Cloud.

## Disposition mobile des lignes de titres (2 janvier 2027, publié en 0.5.15)

- **Constat** : sur mobile (`<= 899 px`), la colonne de droite `.end` accumulait le cœur, la durée et le `⋯`, ce qui serrait le texte et éloignait le cœur du bord droit sous le pouce.
- **Correction** :
  - `static/js/ui.js` (`TrackRow`, `AwayRow`, `AlbumRow`), `static/js/views/mix.js` (`CatalogRow`), `static/js/views/deezer-album.js` (`Row`), `static/js/views/artist.js` (`DeezerTop`) : ajout de `<span class="dur-inline hide-desktop">` juste après `<span class="ellipsis">` dans `.s` (uniquement si la durée est connue). L’ordre DOM dans `.end` (`[cœur] [durée] [⋯]`) et la vue bureau restent inchangés.
  - `static/css/melos.css` : sous `@media (max-width: 899px)`, la durée de `.end` est masquée sur les lignes portant `.dur-inline`, `.more` / `.more-slot` passe en `order: 2` et `.heart` / `.eye` / `.heart-slot` en `order: 3` (tout à droite), avec `padding-right: var(--s-4)` et `gap: var(--s-5)` sur `.trow:has(.end)`.
  - `static/sw.js` : version de coque incrémentée à `melos-shell-1.0.114`.
  - `tests/test_row_grammar.py` : garde `test_mobile_row_puts_duration_inline_and_heart_rightmost()`.
- **Preuves** : `pytest` vert (119 tests), `cloud` `tsc --noEmit` et Vitest verts (10/10), release `v0.5.15` et déploiement Melos Cloud.

## Ordre mobile des trois colonnes à droite et rechargement SW (2 janvier 2027, publié en 0.5.16)

- **Constat** : sur mobile (`<= 899 px`), Aurélien souhaite garder les trois colonnes à droite dans l’ordre **durée · `⋯` · cœur** (la durée n’est pas déplacée dans le sous-titre). En outre, un nouveau Service Worker demandait parfois deux fermetures/ouvertures de la PWA iPhone pour s’afficher.
- **Correction** :
  - `static/js/ui.js`, `static/js/views/mix.js`, `static/js/views/deezer-album.js`, `static/js/views/artist.js` : retrait des `<span class="dur-inline hide-desktop">` ajoutés en `0.5.15`.
  - `static/css/melos.css` : sous `@media (max-width: 899px)`, `.trow:has(.heart, .eye, .heart-slot) .end` ordonne `.dur` (`order: 1`), `.more`/`.more-slot` (`order: 2`), `.heart`/`.eye`/`.heart-slot` (`order: 3`). Vue bureau inchangée.
  - `static/js/app.js` : rechargement automatique sur `controllerchange` lorsqu’un nouveau Service Worker prend la main et qu’aucun morceau ne joue.
  - `static/sw.js` : version de coque incrémentée à `melos-shell-1.0.115`.
  - `tests/test_row_grammar.py` : garde `test_mobile_row_orders_duration_more_heart()`.
- **Preuves** : `pytest` vert (119 tests), `cloud` `tsc --noEmit` et Vitest verts (10/10), release `v0.5.16` et déploiement Melos Cloud.
