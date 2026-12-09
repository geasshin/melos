# Passe design du 7 décembre 2026

Revue de l’interface sur la bibliothèque fictive (`scripts/qa_library.py`, 32 titres, une playlist, quinze écoutes), vingt routes à 390 × 844 (WebKit, tactile) et à 1440 × 900. Chaque mesure compare le code de `main` (0.3.13) servi sur un port de test et la branche `design/opus-pass` servie sur un autre, avec les mêmes données.

Avant comme après : zéro débordement horizontal sur les quarante captures, zéro erreur JavaScript, 531 tests verts.

Les captures (`avant/` et `apres/`, nommées `m-<route>.png` et `d-<route>.png`) restent hors du dépôt : la recherche catalogue peut y faire paraître de vrais titres.

## Correctifs

| Écran | Défaut mesuré | Correctif | Fichiers | Capture |
|---|---|---|---|---|
| Sauvegarde, Radar, Réglages (version, yt-dlp), Album, Fiche catalogue, Historique, Bilan, Recherche (Écouter), Règles, Import Spotify, feuilles « Corriger les infos » et « Nouveau mix » | Le bouton change de texte pendant l’attente et change de largeur au clic : « Sauvegarder maintenant » 234 px au repos, 160 px pendant l’envoi, ses voisins se déplacent | Les deux libellés partagent la même case, le bouton prend la largeur du plus long : 234 px au repos, 234 px pendant l’envoi | `ui.js` (`BusyLabel`), `melos.css` (`.swap`), onze vues et `sheets.js` | `d-sauvegarde.png` |
| Toutes les pages, iPhone | Cibles sous 44 px : menu ⋯ des rangées 40 px, retour 36 px, petits boutons 32 px, lien « Bibliothèque » d’une section 13 px de haut et lien d’artiste d’un album 15 px (moins de 20 px de carré cliquable) | Zone invisible centrée sous `pointer: coarse`, sans changer le dessin. Carré cliquable mesuré : ⋯ 40 → 44, retour 36 → 44, petit bouton 32 → 44, lien d’artiste moins de 20 → 44, lien de section moins de 20 → 40 | `melos.css` | `m-bibliotheque.png`, `m-album_1.png`, `m-home.png` |
| Bibliothèque, iPhone | Onglets 32 px et tri 38 × 38, sous la cible minimale | Rangée à 44 px : onglets 38 px dans leur pilule de 44 px, tri 44 × 44, les deux alignés | `melos.css` | `m-bibliotheque.png` |
| Bilan, iPhone et Mac | Aucune gouttière : cartes et bouton de partage à 0 px des bords de l’écran, collés à la barre latérale sur Mac | La page suit `--gutter` : 16 px de chaque côté sur iPhone, 32 px sur Mac | `melos.css` (`.recap`) | `m-bilan.png`, `d-bilan.png` |
| Accueil, section « Mes mix » | Titre en police système 22,5 px minuscules, au lieu des capitales condensées 21 px des autres sections ; en-tête de 40 px au lieu de 24 px à cause du bouton + ; bouton « Créer un mix » posé dans le paragraphe | Titre en `.sec-title`, en-tête à 24 px et même distance au contenu que « Mix du jour » (15 px) ; texte puis bouton avec son icône, sur deux lignes | `home.js`, `melos.css` | `m-home.png`, `d-home.png` |
| Accueil iPhone, onglets, barre latérale | Pastille des téléchargements de l’accueil dessinée en style en ligne (16 px, police 10 px) quand celle des onglets fait 15 px et 9,5 px ; compteurs en chiffres proportionnels, la pastille change de largeur avec le nombre | Une seule règle `.dot` pour les deux pastilles, compteurs en chiffres tabulaires | `home.js`, `melos.css` | non capturé : il faut un téléchargement en cours |
| PWA installée | Sans changement de version, le service worker garde l’ancienne coque | Cache `melos-shell-1.0.31` | `sw.js` | |

## Ce que je n’ai pas touché, et pourquoi

- **Les onglets de la bibliothèque restent à 38 px de cible.** Leur pilule a 3 px de marge intérieure, qui reçoit le doigt sans déclencher l’onglet. Supprimer cette marge change le dessin du segment : c’est un choix de direction, pas un correctif.
- **Les styles en ligne des vues** (`settings.js`, `downloads.js`, `library.js`, `artist.js`, `queue.js`, `search.js`) : une quarantaine de valeurs en pixels écrites dans le JavaScript. La plupart tombent sur des jetons existants (8, 12, 16 px) et ne produisent pas d’écart visible ; les remplacer un par un est un chantier de propreté à mener vue par vue, avec une capture par vue.
- **Les états de chargement, d’erreur et le focus clavier des feuilles** n’ont pas été parcourus un par un, faute de temps : le parcours se limite aux vingt routes, sans ouvrir les feuilles (options, tri, création, confirmation, choix de version, minuteur, paroles).
- **Les pages Artiste et Fiche catalogue** affichent des données du catalogue en ligne ; sur la bibliothèque fictive elles restent partielles, et elles n’ont pas été revues au-delà de la mesure des cibles.
- **Aucun défaut d’API** n’a bloqué un écran.

## Seconde passe : feuilles, états, clavier (7 décembre, en session)

Reprise de ce que la première passe avait laissé : les douze feuilles ouvertes une à une sur la bibliothèque fictive, en 390 et 1440 px ; chaque route en erreur serveur, en chargement lent et sur une bibliothèque vide ; le parcours au clavier. Mesures par le DOM, pas par l’œil.

| Écran | Défaut mesuré | Correctif | Fichiers |
|---|---|---|---|
| Feuilles « Corriger les informations », « Nouveau mix », « Minuteur de sommeil », « Paroles » | Titre à 20 px du bord, mais description, champs, grilles et bouton à **0 px** : le contenu touchait les bords de la feuille | Le contenu passe dans le corps commun (`.body`) : tout est à 20 px des deux bords, sur iPhone comme sur Mac | `sheets.js` |
| Feuille « Paroles », erreur | Bandeau d’erreur maison sans icône, à 32 px du bord quand le titre est à 20 px | Bandeau d’erreur commun (`ErrorNotice`), aligné à 20 px ; pas de « Réessayer » sur un 404 | `sheets.js`, `melos.css` |
| Texte d’appoint, 12 usages (feuilles, playlists à règles, bilan) | La classe `.small` était utilisée sans jamais avoir été définie : ces textes sortaient à la taille du corps (15 px) | `.small` définie : 13 px, interligne 1,45 | `melos.css` |
| Minuteur de sommeil | Le choix en cours n’était indiqué nulle part ; sur iPhone, « Fin du morceau » élargissait sa colonne (121 px contre 101) | Le bouton actif est plein (`aria-pressed`) ; deux colonnes égales de 165 px sur iPhone, trois sur Mac | `sheets.js`, `player.js`, `melos.css` |
| Nouveau mix, Nouvelle playlist | Un artiste ou un genre choisi prenait `--raised`, le fond même de la feuille : seule la bague le distinguait | Fond `--raised-2` pour la sélection ; un champ actif garde son fond dans une feuille | `melos.css` |
| Toutes les feuilles, clavier | 6 appuis sur Tab sur 14 sortaient de la feuille vers la page masquée ; à l’ouverture à la souris, le premier bouton s’allumait d’un anneau sans avoir été choisi | Tab boucle dans la feuille (0 sur 14 après) ; le focus va au champ s’il y en a un, sinon à la feuille elle-même | `sheets.js` |
| Album, artiste, playlist supprimés | Bandeau « Album introuvable. » avec un « Réessayer » qui ne peut rien, sur une page vide | Page d’état vide « Album introuvable », une phrase, un bouton vers la bibliothèque | `ui.js` (`ErrorNotice`) |
| Lignes de titres, clavier | Une ligne prise au clavier gardait son numéro, alors que le survol montre la lecture | Le focus clavier montre le triangle de lecture, comme le survol | `melos.css` |
| Recherche hors ligne | Message « Le catalogue YouTube Music ne répond pas » : un nom de service à l’écran | « Le catalogue ne répond pas. Réessaie dans un instant. » | `melos/search.py`, test aligné |

Contrôles après correctif : 12 feuilles × 2 tailles sans élément à moins de 8 px d’un bord ni débordement ; 30 routes sans débordement ; 0 Tab sur 14 hors de la feuille, Échap ferme ; 531 tests verts. Le chargement (barre animée et « Chargement… ») et les bandeaux d’erreur des pages étaient déjà cohérents : alignés sur la gouttière, avec « Réessayer » ; rien n’y a été changé.

Reste hors de cette passe : les styles en ligne des vues (chantier de propreté, sans écart visible mesuré), la feuille de choix de version dans Téléchargements (elle demande un téléchargement réel en attente de choix).

## Ligne décalée sur les pages sans colonne album (7 décembre)

Signalé par Aurélien sur la page d’un album en 1440 px : les cœurs et la durée flottaient au milieu de la ligne, avec un grand vide à droite. Mesuré : le gabarit de bureau déclarait **quatre** colonnes (index, titre, album, fin), alors qu’une tracklist d’album n’en produit que trois. Le groupe de fin tombait donc dans la colonne centrale, et la colonne `auto` restait vide à 0 px.

Correctif : la ligne déclare `has-album` quand elle porte réellement une cellule album (`ui.js`), et le gabarit à quatre colonnes ne s’applique qu’à ce cas. La file d’attente de la page `/file` porte aussi un album : elle déclare la classe. La ligne de réordonnancement d’une playlist n’avait qu’une cellule album vide : elle est retirée.

Mesure après correctif, sur neuf routes et deux tailles : chaque ligne finit à **12 px** du bord sur Mac et **16 px** sur iPhone, sans exception (album, bibliothèque, file, historique, recherche). Les flèches de réordonnancement et les lignes grisées suivent le même gabarit.

## Carnet correctif : la règle des deux effets et les corrections d’interface (7 décembre, lot `ui-carnet`)

Bibliothèque fictive (`scripts/qa_library.py`, 32 titres), plus un artiste réel ouvert depuis le catalogue (Daft Punk, 39 sorties) et un titre semé dans son album *Discovery* pour obtenir un album partiel. Serveur de test sans téléchargeur (`--no-background`) : les gestes se prouvent par la requête envoyée, pas par un fichier téléchargé. « Avant » = le code de `roadmap/integration` servi sur les mêmes données ; « après » = cette branche. Captures hors dépôt, dans le dossier de captures du lot : `before/` et `after/`, `m-` pour 390 × 844 (WebKit, tactile), `d-` pour 1440 × 900.

Contrôles d’ensemble, 23 routes × 2 tailles : 0 débordement, 0 erreur JavaScript, 0 flèche de téléchargement visible ou masquée (avant : 1 à 40 par route), 0 bouton dont le libellé commence par « Télécharger » (avant : 39 sur la fiche artiste, 1 sur la fiche catalogue et sur l’album partiel). Balayage de `document.body.innerText` : 0 occurrence de YouTube, Deezer ou Apple Music, sauf Réglages (une, dans `settings.js`, laissée au lot des réglages, C-32i). 531 tests verts.

| # | Fichiers | Mesure avant → après | Captures |
|---|---|---|---|
| C-12 | `icons.js`, `home.js`, `spotify.js`, `album.js`, `deezer-album.js`, `artist.js` | Flèches de téléchargement par route : 1 à 40 → 0. Le pictogramme de l’écran Téléchargements devient un bac (`inbox`) ; l’ancien nom `download`, encore passé par la barre latérale et la sauvegarde, dessine ce bac | `after/c12-m-home-header.png`, `before/d-disque_302127_artiste_9.png` → `after/c12-d-disque.png`, `before/d-album_9.png` → `after/c12-d-album9.png` |
| C-11 | `artist.js`, `deezer-album.js` (`likeAlbum`, `listenAlbum`), `views-extra.css` | Tuiles de discographie : 39 icônes de téléchargement, 0 cœur → 0 icône, 39 cœurs, 39 triangles au survol (Mac). Cœur d’un album absent : `POST /api/albums/download`, lecteur inchangé. Triangle : 15 `POST /api/downloads` en `like:false` dans l’ordre de la tracklist, aucun `like:true` | `before/c11-m-disco.png` → `after/c11-m-disco.png`, `after/c11-d-disco-hover-view.png` |
| C-11 / C-12, fiches d’album | `deezer-album.js`, `album.js` | Fiche catalogue : « Télécharger les 13 manquants » + « Lire les titres présents » → triangle, cœur, « Ouvrir l’album ». Page d’album : bouton « Télécharger les N manquants » → retiré, le cœur d’album aime et lance le lot (`POST /api/albums/9/like` puis `POST /api/albums/download`). Cœur d’un titre absent : `like:true`, le lecteur ne part plus (avant, il jouait le titre) | `after/c12-d-disque.png`, `after/c12-m-album9-heart.png`, `after/c12-d-album9-heart.png` |
| C-13 | `ui.js` (`RowArt`), `playerui.js`, `artist.js`, `melos.css` | Triangle au survol d’une ligne à pochette, souris réelle : recherche, bibliothèque, playlist `display` absent → `grid`, puis `none` à la sortie. Populaires d’artiste : bouton rond permanent → même ligne que les tracklists (numéro puis triangle, ligne entière cliquable). iPhone : aucun voile sur les pochettes | `before/c13-d-*.png` (aucun triangle) → `after/c13-d-recherche.png`, `after/c13-d-bibliotheque.png`, `after/c13-d-playlist.png` |
| C-01 | `melos.css`, `playerui.js` | Trait du mini-lecteur : 2 px à 14 % de blanc → 3 px à 26 % de craie ; partie écoutée dans l’encre du contexte (soleil sans contexte) | `before/c01-m-mini.png` → `after/c01-m-mini.png` |
| C-02 | `melos.css` | Haut du dégradé à 0 px, sous l’en-tête (bas à 54 px), sans ordre d’empilement → commence à 54 px, `z-index` 0 sous le contenu à 1 | `before/c02-m-player.png` → `after/c02-m-player.png` |
| C-04, C-32d | `search.js` | Paragraphe « Ta bibliothèque s’affiche dès… » présent → absent de `innerText` | `before/d-recherche.png` → `after/c14-d-recherche.png` |
| C-05 | `melos.css` | Marges du libellé dans son onglet, gauche / droite : Titres 10 / 25, Albums 10 / 13,9, Artistes 10 / 11,7 → 17,5 / 17,5, 12 / 12, 10,8 / 10,8 | `before/c05-m-bibliotheque.png` → `after/c05-m-bibliotheque.png` |
| C-08 | `artist.js`, `melos.css` | Rangée de l’en-tête, iPhone : lecture à 163 px, rien sur la gouttière gauche, aléatoire et Suivre à 40 px → Suivre à 16 px (gouttière), lecture et aléatoire finis à 374 px (gouttière droite) ; toutes les commandes à 44 px ou plus, même centre vertical. Les 44 px valent pour tous les en-têtes de collection | `before/c08-m-artiste.png` → `after/c08-m-artiste.png`, `after/c08-d-artiste.png` |
| C-09 | `artist.js` | Encart « Artiste » et « 1 titre dans ta bibliothèque · 1 album » présents → absents | `before/c08-m-artiste.png` → `after/c08-m-artiste.png` |
| C-14 | `search.js`, `melos.css` | Champ de 1128 px sur toute la largeur → 560 px, dans une colonne de 880 px centrée (188 px de chaque côté du titre) | `before/d-recherche.png` → `after/c14-d-recherche.png`, `after/d-recherche-catalogue.png` |
| C-15 | `library.js`, `melos.css` | Ligne de 1140 px, du titre à la durée 1020 px → colonne de 960 px centrée : ligne de 920 px, 800 px du titre à la durée, marges 130 / 130, barre d’onglets 142 / 142 | `before/c15-d-bibliotheque.png` → `after/c15-d-bibliotheque.png` |
| C-16 | `radar.js`, `playlist.js` | « Playlist gérée par Melos » sur le Radar et la playlist Radar → absent ; la description serveur (« gardées trente jours sans like ») ne s’affiche plus sous la playlist Radar | `before/c16-m-playlist-radar.png` → `after/c16-m-playlist-radar.png` |
| C-17, C-32e | `radar.js` | Deux phrases sur l’arrivée des sorties et la rétention → plus rien, seule « Dernière vérification » reste quand elle existe ; l’état vide garde une consigne (« Ouvre la page d’un artiste et appuie sur « Suivre ». ») | `before/c17-m-radar.png` → `after/c17-m-radar.png` |
| C-32a, C-32b, C-34 | `home.js`, `melos.css` | Mes mix vide : paragraphe et second bouton « Créer un mix », 2 boutons → « Aucun mix pour l’instant. », 1 bouton (le + de l’en-tête) | `before/c33-m-mesmix.png` → `after/c33-m-mesmix.png` |
| C-32c | `sheets.js` | Paragraphe d’explication de la feuille « Nouveau mix » : 1 → 0 ; toast « Mix créé » sans explication | `before/c32c-m-mix-sheet.png` → `after/c32c-m-mix-sheet.png` (et `d-`) |
| C-32g | `playlist.js`, `melos.css` | Barre de réordonnancement : « Utilise les flèches… Annuler Enregistrer » → « Annuler Enregistrer », calés à droite | `before/c32g-m-reorder.png` → `after/c32g-m-reorder.png` |
| C-32h | `downloads.js` | Phrase sur le téléchargement depuis l’adresse domestique, présente avec 50 jobs en attente → absente | `before/c32h-d-telechargements.png` → `after/c32h-d-telechargements.png` |
| C-32k | `spotify.js` | Phrase « Chaque titre est retrouvé par Melos… » → absente, le champ garde son libellé « Lien de la playlist » | `before/c32k-d-spotify.png` → `after/c32k-d-spotify.png` |
| C-32l | `liked.js` | « · gardés pour de bon » retiré du compteur. La vue n’est plus montée (`/likes` mène à la bibliothèque) : preuve par le code, pas de capture | aucune |
| C-33 | `melos.css` | Écart entre « Mes mix » et son + : 267 px, + collé au bord droit → 4 px, le + suit le titre | `before/c33-m-mesmix.png` → `after/c33-m-mesmix.png` |
| C-34, Bibliothèque vide | `library.js` | L’état vide doublait « Importer un dossier », déjà dans l’en-tête → retiré du corps | non capturé (bibliothèque non vide) |
| Discographie, débordement | `views-extra.css` | Un titre long élargissait sa tuile hors de l’écran (`scrollWidth` > largeur sur `/artiste/9`, avant comme avant ce lot) → 0 débordement | `after/m-artiste_9.png` |

Les six textes que l’inventaire garde sont toujours là : `files.js:52`, `files.js:73`, `backup.js:78`, `downloads.js:35`, la phrase de conséquence de `sheets.js` au moment de supprimer, et les conséquences des réglages.

## Contraste mesuré (7 décembre 2026, lot `contraste`)

G1 : les contrastes de l’interface n’avaient jamais été mesurés. Ce relevé part des couples réellement employés, pas d’une palette théorique : les couleurs viennent du bloc `:root` de `static/css/melos.css` et de `static/js/fmt.js` (`INKS`, `LIGHT_TEXT` pour la jaquette des mix), et chaque couple est tiré d’un sélecteur qui l’applique. La formule est celle de WCAG 2.1 (luminance relative, sRGB) ; une opacité de texte est composée en sRGB, un fond `rgba` est composé sur `--bg`.

Quarante-trois couples sont employés : quarante passent leur seuil, trois sont déclarés bas, et deux écarts mesurés restent hors du test faute d’un fond statique (la teinte d’un en-tête de collection, les fonds translucides posés sur une pochette). `tests/test_contrast.py` recalcule ces rapports à chaque exécution et refuse un couple sous son seuil qui ne serait pas déclaré, comme une déclaration devenue inutile. Aucune couleur n’a été changée dans ce lot : les écarts se déclarent et se décident, ils ne se corrigent pas en passant.

Les numéros de ligne renvoient à `static/css/melos.css`, sauf mention d’un autre fichier.

**Tranché par Aurélien le 8 décembre 2026 : on ne change rien sur les trois couples.** Les étiquettes
grises sur les fonds surélevés restent à 4,49, le titre clair de la jaquette cobalt à 4,15 et son
libellé à 80 % à 3,22. La raison, telle qu’il l’a dite : ce sont des écarts de lisibilité, ils ne
sont pas gênants, et changer la teinte ou la transparence toucherait le dessin pour un chiffre. Les
trois entrées de `KNOWN_LOW` restent donc des exceptions **décidées**, pas des dettes : le test
continue de mesurer et signale tout nouveau couple sous son seuil, sans rouvrir la question. Si l’un
des trois gêne un jour à l’usage, la sortie écrite est d’éclaircir `--ink-3` d’un cran (4,80) et de
réserver le petit libellé de la jaquette à un fond posé.
 « Déclaré bas » veut dire inscrit dans `KNOWN_LOW` du test avec son rapport et sa raison.

| Couple | Texte | Fond | Rapport | Seuil | Verdict | Preuve |
|---|---|---|---|---|---|---|
| ink/bg | `#f1f0ec` (`--ink`) | `#0f1012` (`--bg`) | 16,69 | 4,5 | passe | `body` (73) |
| ink-2/bg | `#a6a7ae` (`--ink-2`) | `#0f1012` (`--bg`) | 7,94 | 4,5 | passe | `.muted`, `.trow .s`, `.empty p` (87, 256, 383) |
| ink-3/bg | `#85868e` (`--ink-3`) | `#0f1012` (`--bg`) | 5,26 | 4,5 | passe | `.tab`, `.lyr-line` (113, 736) |
| ink/bg-2 | `#f1f0ec` (`--ink`) | `#131417` (`--bg-2`) | 16,15 | 4,5 | passe | `.bar .now .t` (585) |
| ink-2/bg-2 | `#a6a7ae` (`--ink-2`) | `#131417` (`--bg-2`) | 7,68 | 4,5 | passe | `.nav-item`, `.bar .now .s` (561, 587) |
| ink/surface | `#f1f0ec` (`--ink`) | `#17181b` (`--surface`) | 15,57 | 4,5 | passe | `.li .t`, `.dz-row .t`, `.trow:hover` (499, 852, 270) |
| ink-2/surface | `#a6a7ae` (`--ink-2`) | `#17181b` (`--surface`) | 7,41 | 4,5 | passe | `.li .s`, `.best .s`, `.chip-btn` (500, 304, 200) |
| ink-3/surface | `#85868e` (`--ink-3`) | `#17181b` (`--surface`) | 4,90 | 4,5 | passe | `.trow.missing .idx`, `.trow .end .heart` (838, 840) |
| ink/raised | `#f1f0ec` (`--ink`) | `#1f2024` (`--raised`) | 14,27 | 4,5 | passe | `.btn-ghost`, `.sheet`, `.menu button` (151, 462, 480) |
| ink-2/raised | `#a6a7ae` (`--ink-2`) | `#1f2024` (`--raised`) | 6,79 | 4,5 | passe | `.tag`, `.sheet .body p`, `.days` (285, 472, 549) |
| ink-3/raised | `#85868e` (`--ink-3`) | `#1f2024` (`--raised`) | 4,49 | 4,5 | **déclaré bas** | `.field span`, `.pick-round` (760, 772) |
| ink/raised-2 | `#f1f0ec` (`--ink`) | `#27282d` (`--raised-2`) | 12,90 | 4,5 | passe | `.pick.on`, `.icon-btn.add-one` (752, 806) |
| ink/mini | `#f1f0ec` (`--ink`) | `#232428` sans jeton | 13,60 | 4,5 | passe | `.mini .t` (400, 403) |
| ink-2/mini | `#a6a7ae` (`--ink-2`) | `#232428` sans jeton | 6,47 | 4,5 | passe | `.mini .s` (404) |
| active/bg | `#ffc83d` (`--soleil`) | `#0f1012` (`--bg`) | 12,31 | 4,5 | passe | `.trow.playing .t`, `.qitem.playing .t` (261, 351) |
| active/surface | `#ffc83d` (`--soleil`) | `#17181b` (`--surface`) | 11,48 | 4,5 | passe | rangée en lecture survolée (261, 270) |
| danger/bg | `#ff6a4d` (`--danger`) | `#0f1012` (`--bg`) | 6,73 | 4,5 | passe | `.btn-danger` sur une page (152) |
| danger/raised | `#ff6a4d` (`--danger`) | `#1f2024` (`--raised`) | 5,75 | 4,5 | passe | `.btn-danger` dans une feuille (`sheets.js:295, 309, 320`) |
| new/bg | `#2fd69a` (`--menthe`) | `#0f1012` (`--bg`) | 10,16 | 4,5 | passe | `.add-banner .count`, `.trow .s .ok` (809, 257) |
| like/bg | `#ff4dae` (`--fuchsia`) | `#0f1012` (`--bg`) | 6,28 | 4,5 | passe | `.icon-btn.liked`, `.trow .end .heart.liked` (167, 841) |
| soleil/raised | `#ffc83d` (`--soleil`) | `#1f2024` (`--raised`) | 10,53 | 4,5 | passe | `.update-box a` (504, 506) |
| new/tag | `#2fd69a` (`--menthe`) | `#122420` (`--new` à 10 % sur `--bg`) | 8,63 | 4,5 | passe | `.tag.good` (286) |
| danger/tag | `#ff6a4d` (`--danger`) | `#271918` (`--danger` à 10 % sur `--bg`) | 5,99 | 4,5 | passe | `.tag.bad` (288) |
| like/days | `#ff4dae` (`--fuchsia`) | `#271622` (`--like` à 10 % sur `--bg`) | 5,66 | 4,5 | passe | `.days.kept` (551) |
| ink-inv/ink | `#111214` (`--ink-inv`) | `#f1f0ec` (`--ink`) | 16,44 | 4,5 | passe | `.btn-primary`, `.play-btn`, `.toast` (149, 170, 489) |
| ink-inv/soleil | `#111214` (`--ink-inv`) | `#ffc83d` (`--soleil`) | 12,12 | 4,5 | passe | `.dot`, `.nav-item .count` (116, 565) |
| ink-inv/menthe | `#111214` (`--ink-inv`) | `#2fd69a` (`--menthe`) | 10,00 | 4,5 | passe | `.icon-btn.add-one.done` (808) |
| toast-error | `#ffd9d1` sans jeton | `#3a1712` sans jeton | 12,28 | 4,5 | passe | `.toast.error` (491) |
| focus/bg | `#7fd3ff` (`--focus`) | `#0f1012` (`--bg`) | 11,48 | 3 | passe | `:focus-visible` (84) |
| focus/surface | `#7fd3ff` (`--focus`) | `#17181b` (`--surface`) | 10,71 | 3 | passe | rangée survolée au clavier (84, 270) |
| focus/raised | `#7fd3ff` (`--focus`) | `#1f2024` (`--raised`) | 9,81 | 3 | passe | feuille au clavier (84, 462) |
| band:vermillon | `#111214` (`--ink-inv`) | `#ff5b3a` (`--vermillon`) | 6,08 | 4,5 | passe | jaquette et pochette de remplacement (333, `fmt.js:3-18`) |
| band:vermillon@80% | `#111214` à 80 %, soit `#41211c` | `#ff5b3a` (`--vermillon`) | 4,67 | 4,5 | passe | libellé de contexte de la jaquette (336) |
| band:soleil | `#111214` (`--ink-inv`) | `#ffc83d` (`--soleil`) | 12,12 | 4,5 | passe | idem (333, `fmt.js`) |
| band:soleil@80% | `#111214` à 80 %, soit `#41361c` | `#ffc83d` (`--soleil`) | 7,68 | 4,5 | passe | idem (336) |
| band:cobalt | `#f1f0ec` (`--ink`) | `#3e63ff` (`--cobalt`) | 4,15 | 4,5 | **déclaré bas** | idem (333, `fmt.js:5` choisit la craie) |
| band:cobalt@80% | `#f1f0ec` à 80 %, soit `#cdd4f0` | `#3e63ff` (`--cobalt`) | 3,22 | 4,5 | **déclaré bas** | idem (336) |
| band:menthe | `#111214` (`--ink-inv`) | `#2fd69a` (`--menthe`) | 10,00 | 4,5 | passe | idem (333, `fmt.js`) |
| band:menthe@80% | `#111214` à 80 %, soit `#17392f` | `#2fd69a` (`--menthe`) | 6,74 | 4,5 | passe | idem (336) |
| band:fuchsia | `#111214` (`--ink-inv`) | `#ff4dae` (`--fuchsia`) | 6,18 | 4,5 | passe | idem (333, `fmt.js`) |
| band:fuchsia@80% | `#111214` à 80 %, soit `#411e33` | `#ff4dae` (`--fuchsia`) | 4,75 | 4,5 | passe | idem (336) |
| band:glacier | `#111214` (`--ink-inv`) | `#7fd3ff` (`--glacier`) | 11,30 | 4,5 | passe | idem (333, `fmt.js`) |
| band:glacier@80% | `#111214` à 80 %, soit `#273943` | `#7fd3ff` (`--glacier`) | 7,23 | 4,5 | passe | idem (336) |

### Décision du 7 décembre : rien ne change

Aurélien a lu les captures réelles (jaquette cobalt de la page d’un mix, et la même carte en quatre versions :
libellé à 100 %, bleu `#3351d1`, bleu `#304dc7`, aujourd’hui). Verdict : l’actuel est parfaitement lisible, aucune
raison de changer. Les trois couples restent donc en l’état et restent déclarés dans `KNOWN_LOW`, avec la raison
de la décision ; le test continue de refuser toute baisse.

Deux arguments ont pesé, à garder si la question revient. Le grand `03` est du grand texte, dont le seuil est 3, et
il est à 4,15. Le cobalt est une des six encres de bande : l’assombrir ne retouche pas qu’une carte, il retouche
toutes les bandes et toutes les pochettes de remplacement. La transparence du libellé fait partie du motif.

### Les trois écarts, et ce qu’il faut décider

1. **`--ink-3` sur `--raised`, 4,49:1.** Les étiquettes de champ en capitales 11 px de « Corriger les informations » et le nom d’artiste des pastilles de « Nouveau mix » sont à un centième du seuil. Il faut choisir entre éclaircir `--ink-3` (ce qui remonte aussi les onglets inactifs et le libellé d’artiste d’une ligne) et assombrir `--raised` (ce qui change le fond de toutes les feuilles) : une seule des deux valeurs ne peut pas servir les deux fonds.
2. **`--ink` sur `--cobalt`, 4,15:1.** Sur cette encre, aucun des deux textes n’atteint 4,5 : craie 4,15, encre inverse 3,96, et `LIGHT_TEXT` a retenu la craie parce qu’elle est la moins mauvaise. Le numéro de mix est du grand texte et passe à 3:1 ; c’est le petit libellé de contexte qui manque. Il faut décider d’un cobalt plus sombre pour la seule jaquette, ou d’un fond posé derrière ce libellé.
3. **`--ink` à 80 % sur `--cobalt`, 3,22:1.** L’opacité de 80 % du libellé de contexte retire près d’un point au couple précédent. C’est la même décision que le point 2 : l’opacité ne peut pas être le remède, elle est la cause.

### Ce qui n’a pas pu être mesuré

- **Les dégradés sous du texte** : `.hero-tint` (teinte de la collection à 30 %, dégradé vers le transparent sur 420 px) et `.sheet-player .tint` (22 %, 70 vh). Mesuré aux bornes du dégradé, avec la teinte la plus claire : le petit texte `--ink-2` de `.hero .meta` et de `.hero .kind` va de 3,77:1 en haut du dégradé (soleil) à 7,94:1 sur le fond net, selon la place qu’il occupe ; le titre, en `--ink` et en grand texte, reste au-dessus de 7,92 partout. La décision porte donc sur `.hero .meta` : baisser l’opacité de la teinte sous 20 %, ou passer ce texte en `--ink`. Le test ne le garde pas, la position du texte dans le dégradé ne se lit pas dans le CSS.
- **Les images derrière du texte ou un pictogramme** : `.nav-back` (`--raised-2` à 72 % sur une pochette), `.trow .art .hover-play` (fond à 50 % sur une pochette), `.crow-play` (45 %, 30 % au doigt), `.badge-own` (`rgba(15, 16, 18, .82)` sur une pochette). Le fond réel dépend de l’image : seul un contrôle sur des pochettes réelles le dirait.
- **Le verre dépoli** : `.navbar.stuck` (`--bg` à 84 % avec flou d’arrière-plan). Ce qui défile dessous change le fond effectif.
- **Les états désactivés par opacité** : `.btn[disabled]` 0,45, `.trow.unavailable` 0,45 et 0,5, `.pick.owned` 0,55, `.hist-btn:disabled` 0,35. WCAG ne demande rien pour un contrôle désactivé, et un texte composé sous une opacité n’a pas de couleur fixe à déclarer.
- **Le voile d’attente du mini-lecteur** : `.mini .pending` (`rgba(35, 36, 40, .94)` sur `#232428`) ne change le fond que de 0,03 de rapport, la mesure ne dit rien d’utile.
- **Le texte dessiné dans un canevas** : `views/recap.js` peint les libellés de l’image de partage avec `#f1f0ec`, `#a6a7ae` et `#85868e` sur un dégradé `#17181b` vers `#0f1012`. Le calcul sur les deux extrémités du dégradé donne 16,15 / 7,68 / 5,09 au plus clair, donc au-dessus des seuils, mais ce texte n’existe que dans une image exportée, hors du document.

### Limites de composant, mesurées mais non gardées

Le test ne garde que du texte et l’anneau de focus. Quatre limites de composant méritent une décision d’interface, chiffrées ici pour ne pas les redécouvrir :

| Élément | Couple | Rapport |
|---|---|---|
| Champ `.input` au repos | `--surface` (#17181b) sur `--bg` (#0f1012), filet `--line` (#2a2b30) sur `--surface` | 1,07 et 1,26 |
| Champ `.input` au focus | `--raised` (#1f2024) sur `--bg`, filet `--line-2` (#393a40) sur `--raised` | 1,17 et 1,44 |
| Commutateur `.switch` au repos | piste `--line-2` sur `--raised` | 1,44 |
| Séparateurs `.list`, `.menu .sep` | `--line` sur `--surface` et sur `--raised` | 1,26 et 1,15 |

La forme d’un champ ne se lit aujourd’hui que par son remplissage à 1,07 du fond de page et son filet à 1,26 : c’est le seul endroit où l’écart touche la compréhension d’un composant et pas seulement son confort. Décision à prendre : éclaircir `--line` pour les champs, ou assumer un champ sans bord visible. Le commutateur, lui, se lit par son bouton `--ink` (9,94:1 sur la piste) et par la menthe allumée (8,68:1 sur la feuille) : sa piste n’est pas l’indice nécessaire. Les séparateurs ne portent aucun état.

### Couleurs écrites hors des jetons

Trois couples vivent hors du bloc `:root` : le fond du mini-lecteur `#232428` (400), le toast d’erreur `#3a1712` et `#ffd9d1` (491), l’erreur de téléchargement `#ff9a85` (536, et en style en ligne dans `views/files.js:167` et `views/library.js:187`). Tous passent largement (13,60, 12,28, 9,26 sur `--bg`), mais aucun ne suivra un changement de jeton : la pochette de remplacement et le bilan écrivent de même `#0f1012`, `#f1f0ec` et `#111214` en dur (`ui.js:50-51`, `views/recap.js:18-21`). Décision : les ramener aux jetons à la prochaine passe d’interface, ou garder ce constat écrit.

### Preuve du test

Trois essais de mutation, chacun suivi d’un `git checkout -- static/css/melos.css` et d’un `git status` propre : `--ink-2` assombri à `#5d5e66` fait échouer `test_couples_meet_their_threshold` en nommant cinq couples (2,41 à 2,95:1) ; `--ink-3` éclairci à `#b9bac2` fait échouer `test_known_low_is_up_to_date` (« ink-3/raised : 8,42:1, au-dessus du seuil 4,5:1, à retirer de KNOWN_LOW ») ; `--cobalt` décalé à `#4a5cff` fait échouer `test_band_inks_are_tokens` et signale les deux rapports déclarés devenus faux. Les trois tests repassent une fois la couleur restaurée.

## Panneau de droite et barre de lecture (7 décembre 2026, lot `ui-panneau`)

Bibliothèque fictive (`scripts/qa_library.py`, 32 titres, paroles synchronisées en cache pour chaque titre), serveur de test `--no-background --offline`, WebKit. « Avant » = `roadmap/integration` (`67baac0`) servi sur les mêmes données ; « après » = cette branche. Captures hors dépôt, dans le dossier de captures du lot : `before/` et `after/`, `m390-` pour 390 × 844 (tactile), `d1440-` et `d1280-` pour le Mac. Les ouvertures et fermetures par les icônes de la barre sont faites à la souris réelle (`page.mouse`, déplacement puis appui), pas par un `click()` dans la page.

Contrôles d’ensemble : `scripts/qa_capture.js` sur 19 routes × 2 tailles, panneau fermé : 0 débordement, 0 erreur JavaScript (la seule ligne de console est le 503 du catalogue coupé sur `/recherche?q=lune`, attendu sous `--offline`). Panneau ouvert sur 10 routes à 1440 et à 1280 : 0 débordement, la colonne centrale ne passe jamais sous le panneau. Mutation : sans la règle `.app.panel-open .main { margin-right }`, la page garde 1440 px et 4 lignes de l’album passent sous le panneau ; règle remise, 0. 1185 tests verts.

| # | Fichiers | Mesure avant → après | Captures |
|---|---|---|---|
| H1 | `panel.js` (nouveau), `app.js`, `melos.css` | Colonne centrale, panneau fermé puis ouvert : 1440 px, page 1180 et colonne 960 → page 820, colonne 820, panneau de 360 px à x = 1068 ; 1280 px, page 1020 et colonne 960 → 660. Refermé, la page revient à 1180 / 960. Entre 900 et 1199 px, le panneau se pose par-dessus avec une ombre et la page ne bouge pas (1024 px : page 776 → 776, panneau à x = 664). Le panneau reste ouvert d’une page à l’autre (file ouverte sur la Bibliothèque, toujours là sur la Recherche). Trois contenus : paroles, file (« Depuis » le contexte, en cours, à suivre, 50 titres puis « Toute la file »), fiche du morceau (pochette, titre, liens `#/artiste/5` et `#/album/5`, pochette à 16 px des deux bords). iPhone : aucun panneau rendu | `before/d1440-bibliotheque.png` → `after/d1440-bibliotheque-paroles.png`, `after/d1440-bibliotheque-file.png`, `after/d1440-recherche-morceau.png`, `after/d1280-ouvert-*.png`, `after/d1440-ouvert-*.png`, `after/d1024-ouvert-album_1.png` |
| H1, paroles | `panel.js` (`LyricsBody`, partagé avec la feuille de `sheets.js`), `melos.css` | Lecture réelle, ligne active à deux instants : t = 1,36 s ligne 0 → t = 7,45 s ligne 2. Toucher la ligne 10 amène la lecture à 25,83 s, ligne 10 active, boîte défilée de 46 px pour la centrer | `after/d1440-paroles-t1.png`, `after/d1440-paroles-t2.png` |
| H5, C-35 | `playerui.js`, `icons.js` (`lyrics`), `melos.css` | Droite de la barre : libellé de contexte, `⋯`, file (page `/file`), plein écran, volume → Paroles, File, plein écran, volume. `aria-pressed` de Paroles : `false` → `true` au clic → `false` au second clic ; même chose pour File, et pour la pochette (fiche du morceau). Clavier : Entrée sur Paroles met le focus dans le panneau, Tab va à « Fermer le panneau », Échap ferme et rend le focus à Paroles (`aria-pressed` `false`). Échap avec une feuille ouverte par-dessus : la feuille se ferme, le panneau reste | `before/d1440-bar.png` → `after/d1440-bar.png` |
| H5, iPhone | `playerui.js`, `panel.js` | Lecture plein écran : volume et « File d’attente » → Paroles, volume, File. Paroles ouvre la feuille (15 lignes) ; File mène à `#/file` et referme la lecture plein écran (défaut trouvé à la reprise : la feuille restait par-dessus la page) | `before/m390-player.png` → `after/m390-player.png`, `after/m390-paroles.png`, `after/m390-file.png` |
| C-19 | `sheets.js`, `panel.js` | « Paroles » dans le menu d’un titre qui ne joue pas : feuille centrée, panneau absent → aucune feuille, panneau ouvert sur ce titre (« Méridien · Brume Électrique », 16 lignes), icône Paroles à `true`. Quand ce titre se met à jouer, les paroles le suivent | `before/d1440-paroles-menu.png` → `after/d1440-paroles-menu.png` |
| C-26 | `playerui.js`, `melos.css` | `⋯` dans le bloc de droite à x = 1144 (1440) et 995 (1280) → dans le bloc du morceau (`now-acts`), à 40 px du cœur : x = 393 contre 353 (1440), 344 contre 304 (1280) | `before/d1440-bar.png` → `after/d1440-bar.png` |
| C-27 | `playerui.js`, `panel.js` | Voir « Décision D3 proposée ». Libellé de contexte de 56 à 110 px → absent ; l’album entre dans le bloc de gauche (« Brume Électrique · Atlas ») | `before/d3-d1440-*.png` → `after/d3-d1440-*.png` (et `d1280`) |
| C-06 | `actions.js` (`openCreate`), `app.js`, `melos.css` | Barre du bas : 3 onglets → 4 (Créer, 98 px chacun). Barre latérale : le `+` des playlists ouvrait deux choix → le même menu que l’onglet : Nouvelle playlist, Nouveau mix, Importer de Spotify. « Nouvelle playlist » ouvre la feuille existante | `before/m390-home.png` → `after/m390-home.png`, `after/m390-creer.png`, `after/m390-creer-playlist.png`, `after/d1440-creer.png` |
| C-20 | `app.js` | Entrées « Importer de Spotify » dans la barre latérale : 1 → 0. L’import vit dans le menu Créer (Mac et iPhone) et reste dans Bibliothèque › Playlists ; le texte vide de la barre latérale ne le cite plus (« Aucune playlist pour l’instant. ») | `before/d1440-bibliotheque.png` → `after/d1440-bibliotheque-ferme.png` |
| C-31 | `views/playlist.js`, `melos.css` | « Ajouter des titres » en `btn-sm` sous la ligne d’informations, hors de la rangée d’actions → `+` de 44 px juste après Lire, dans la rangée (Mac : Lire à x = 544, `+` à 608 ; iPhone : 110 et 174), 0 entrée ailleurs sur la page. Il mène à `#/bibliotheque?ajouter=2`, dont la bande reste « Vers Route de nuit · 12 titres ». L’état vide perd son bouton « Ajouter des titres », doublon du `+` de l’en-tête | `before/d1440-playlist.png` → `after/d1440-playlist.png`, `after/d1440-ajout-bande.png`, `before/m390-playlist.png` → `after/m390-playlist.png` |

### Décision D3, proposée puis validée le 7 décembre

Le libellé de contexte quitte la barre de lecture du Mac, sans bandeau ni version discrète. Le bloc de gauche porte le morceau entier : pochette (qui ouvre sa fiche), titre, puis « artiste · album » avec leurs liens. Le contexte de lecture s’affiche en tête de la file d’attente, dans le panneau (« Depuis Route de nuit », lien vers la playlist), comme il l’était déjà en haut de la lecture plein écran. La ligne de progression garde l’encre du contexte.

Mesure sur trois contextes, à 1440 et à 1280 px. Lecture d’un album : le libellé disait « Atlas », le titre de l’album, alors que l’album n’apparaissait nulle part ailleurs dans la barre ; il valait donc une ligne d’album mal placée. Lecture de la Bibliothèque : il disait « Bibliothèque », sans information. Lecture d’une playlist : seul cas où il apportait un fait nouveau (« Route de nuit »), et ce fait sert surtout à savoir ce qui vient après, qui est le sujet de la file. Après la décision, la barre dit dans les trois cas « titre » puis « artiste · album », et le libellé libère 56 à 110 px à droite, où sont arrivées les icônes Paroles et File. Le titre perd 40 px (301 → 261 à 1440) : c’est le prix du `⋯` déplacé par C-26.

Pourquoi pas les deux autres pistes. Un libellé sans rayures garde le doublon « Atlas » sur un album et le mot « Bibliothèque » qui ne dit rien. Un libellé conditionnel (masqué quand le contexte est l’album du titre) fait changer la barre de forme selon ce qu’on écoute, et laisse « Bibliothèque » ou « Écoutés récemment » ; c’est la règle la plus difficile à comprendre pour un gain qui tient en un seul cas. Captures : `before/d3-d1440-album.png`, `before/d3-d1440-playlist.png`, `before/d3-d1440-bibliotheque.png` → les mêmes noms dans `after/`, et `after/d1440-bibliotheque-file.png` pour la tête de la file.

## Fiches, maintenance et barre du téléphone (7 décembre 2026, lot `ecrans-fiches`)

Bibliothèque fictive (`scripts/qa_library.py`, 32 titres), serveur de test `--no-background --offline`, WebKit. Pour les gestes, l’état de test a été préparé à la main : un titre crédité « T. Vale » (second artiste à fusionner, suivi posé en base), le fichier de « Pixel » déplacé dans un autre dossier avec une copie d’un autre titre à côté, le dossier « Satellite » renommé « Satellite (2021) ». Chaque geste est fait dans la page (clic, saisie, sélecteur de fichier), et la réponse du serveur est relevée sur le réseau. Le profil iPhone porte l’agent utilisateur d’un iPhone ; le profil iPad annonce « MacIntel » et cinq points de contact, comme un iPad réel (WebKit émulé en annonce zéro). Captures hors dépôt, dans le dossier de captures du lot : `before/`, `after/`, `after/qa/`.

Contrôles d’ensemble : `scripts/qa_capture.js` (copie réglée sur le port du lot, agent utilisateur d’iPhone en 390) sur 20 routes × 2 tailles, dont `/bibliotheque?artiste=8`, `/artiste/8`, `/album/1` et `/fichiers` : 0 débordement, 0 erreur JavaScript (la seule ligne de console est le 503 du catalogue coupé sur `/recherche`, attendu sous `--offline`). Aucun nom de service dans les textes ajoutés. 1200 tests verts, 1 ignoré ; `melos/` et `tests/` n’ont pas bougé.

| # | Fichiers | Ce qui change | Preuve |
|---|---|---|---|
| A12 | `views/album.js`, `sheets.js` (`EditAlbum`, `FormError`) | Le menu `⋯` d’un album propose « Corriger l’album » : titre, artiste, année. Une erreur reste dans la feuille, sous les champs, avec le message du serveur, et s’efface dès qu’on retouche un champ. Après l’enregistrement, la fiche se met à jour sans rechargement | `PATCH /api/albums/1` `{title: "Après minuit", artist: "Lune Basse"}` → 409 `album_exists`, la feuille reste ouverte et affiche « Un album de ce nom existe déjà pour cet artiste. » ; puis `{title: "Atlas (édition corrigée)", year: "2024"}` → 200, feuille fermée, titre et ligne « Brume Électrique · 2024 · 4 titres » à jour, marqueur posé dans `window` intact (aucun rechargement). Les quatre fichiers de l’album : même taille, même date, même SHA-256 avant et après. `after/d-album-menu.png`, `d-album-corriger.png`, `d-album-409.png`, `d-album-corrige.png` |
| C4 | `views/album.js`, `api.js` (`api.upload`) | « Changer la pochette… » ouvre le sélecteur de fichiers dans le geste même (JPEG, PNG, WebP) ; l’image part brute, avec son type. Le refus du serveur s’affiche tel quel | Un fichier texte nommé `.png` → 422 `image_invalid`, toast « Ce fichier n’est pas une image (JPEG, PNG ou WebP). » ; une vraie image → 200, la pochette de la fiche change (`c153fe4c…` → `56c79f60…`), `albums.cover_locked = 1` en base. Fichiers audio inchangés (taille, date, somme). `after/d-album-pochette-refus.png`, `d-album-pochette.png` |
| C1 | `views/artist.js` (`MergeSheet`), `views-extra.css` | Un `⋯` dans l’en-tête de l’artiste propose « Fusionner avec… » : recherche de l’autre artiste (lui-même exclu de la liste), aperçu (titres, albums, suivi s’il existe, albums réunis s’il y en a), confirmation par un bouton de danger. Une erreur du serveur reste dans la feuille et désactive la confirmation. Après la fusion, la page passe à l’artiste qui reste | Aperçu `T. Vale` → `Tamsin Vale` : « Titres = 1, Albums = 0, Suivi = passe à « Tamsin Vale » ». Artistes et titres relus par l’API avant et après l’aperçu : identiques. Refus : la requête d’aperçu réécrite vers `into=9` (l’artiste lui-même) rend 422 `same_artist`, la feuille affiche « Choisis un artiste différent pour la fusion. » et « Fusionner » reste désactivé. Fusion : `POST /api/artists/9/merge {into: 8}` → 200, page `#/artiste/8`, `/api/artists/9` → 404, le suivi pointe l’artiste 8 en base. `after/d-fusion-choix.png`, `d-fusion-apercu.png`, `d-fusion-refus.png`, `d-artiste-8-fusionne.png` |
| A6 | `views/files.js` (`RelinkSheet`, `FolderBrowser`), `views-extra.css` | Chaque morceau introuvable porte « Retrouver le fichier ». La feuille s’ouvre sur le dossier existant le plus proche de l’ancien chemin, liste dossiers et fichiers lisibles, et relie le fichier choisi ; le refus s’affiche dans la feuille. Second geste, « Ce dossier a été renommé » : ancien dossier (remontable d’un niveau), nouveau dossier choisi dans la même liste, puis le compte de ce qui a été relié. La ligne réparée quitte la liste. iPhone : le bouton passe sous le texte, aligné sur le titre (x = 50 px), et le chemin garde toute la largeur | Ouverture sur « Courant alternatif » (le dossier d’origine existe encore). Copie d’un titre de 25 s pour « Pixel » (35 s) → 422 `duration_mismatch` ; fichier d’un autre titre → 409 `path_in_use` ; le bon fichier → 200, toast « Fichier retrouvé », 5 lignes → 4. Dossier : `POST /api/tracks/relink-folder` → `{relinked: 4, missing: 0}`, affiché « Morceaux reliés 4, Toujours introuvables 0 », puis « Chaque morceau de la bibliothèque a son fichier. ». Fichiers reliés : SHA-256, taille et date identiques avant et après, `managed = 0`. `after/d-fichiers.png`, `d-relier-ouvert.png`, `d-relier-duree.png`, `d-relier-pris.png`, `d-fichiers-pixel-relie.png`, `d-dossier-renomme.png`, `d-dossier-relie.png`, `d-fichiers-fin.png`, `m-fichiers.png`, `m-relier.png`, `m-dossier-renomme.png` |
| C5 | `views/library.js` (`ArtistChip`, `Tracks`), `views-extra.css` | `#/bibliotheque?artiste=<id>` réduit les titres à un artiste ; une puce « Artiste : X » avec sa croix se pose dans la barre des onglets et du tri, et la retire d’un appui. Mac : onglets, puce, tri sur une rangée. iPhone : la puce passe sous les onglets, qui gardent leur largeur | Mac : onglets x = 396, puce x = 689 (32 px de haut, centrée sur les 38 px des onglets), tri x = 1218 ; iPhone : onglets 306 × 44 et tri 44 × 44 sur la première rangée, puce à y = 124. `GET /api/tracks?…&artist=8` → 4 lignes, toutes « Tamsin Vale » ; appui sur la puce → `#/bibliotheque`, 32 titres. Mutation : `artist` retiré de la requête, la page filtrée montre 32 lignes de 8 artistes ; remis, 4. `after/d-bibliotheque-artiste.png`, `m-bibliotheque-artiste.png` |
| C6, C-36 | `views/artist.js` (`LibraryLink`), `views-extra.css` | Une carte « N titres dans ta bibliothèque » sous l’en-tête de l’artiste ouvre la bibliothèque filtrée ; elle n’apparaît pas quand l’artiste n’a aucun titre gardé. Les autres compteurs de la fiche (titres d’un album, « 5 sur 12 titres » d’une sortie) sont déjà dans des tuiles qui ouvrent l’album | « 1 titre dans ta bibliothèque » pour T. Vale, « 4 titres » pour Tamsin Vale après la fusion ; le clic mène à `#/bibliotheque?artiste=8`. Mac : carte de 480 px à la gouttière (x = 280) ; iPhone : 358 px, 16 px de chaque bord. `after/d-artiste-9.png`, `m-artiste-8.png` |
| C-38 | `playerui.js` (`APPLE_TOUCH`), `views-extra.css` | Sur iPhone et iPad, la lecture en cours perd le curseur de volume et le bouton « File d’attente » ; la barre du Mac n’a plus de volume non plus sur un iPad en paysage. La plateforme décide (agent utilisateur iPhone, iPad, iPod, ou « MacIntel » avec plus d’un point de contact), pas la relecture de `audio.volume`. Il ne reste que Paroles, centré sous le bouton de lecture. Le Mac ne change pas | Rangée `np-extra`, avant → après. iPhone 390 : Paroles (x = 24), volume (220 px), File (x = 326) → Paroles seul, x = 175, centre à 195 = milieu de l’écran ; 0 `input[type=range]` dans le DOM. iPad 820 : 3 enfants → Paroles seul, x = 390 ; iPad 1180 en paysage : 0 curseur dans la barre ni dans la lecture. Mac 1440 : inchangé (Paroles, volume, File), et le curseur règle l’élément audio (`audio.volume` 0,3 → 0,8). Mutation : la détection rendue toujours fausse, le curseur et File reviennent sur les profils iPhone et iPad, puisque la relecture du volume y réussit ; détection remise, ils repartent. `before/iphone-np.png` → `after/iphone-np.png`, de même `ipad-np.png` et `mac-np.png`, plus `after/ipad-paysage-np.png` |

## Réglages en sections (7 décembre 2026, lot `reglages`)

Bibliothèque fictive (`scripts/qa_library.py`, 32 titres), serveur de test sur 8791, `--no-background --offline`, WebKit, iPhone 390 × 844 (agent utilisateur d’iPhone, tactile) et Mac 1440 × 900. Captures hors dépôt, dans `~/.hermes/profiles/promethee/cache/scratch/melos-wt/reglages-data/shots/` : `avant/` (le code de `main`, 0.4.0) et `apres/`, `m-` pour l’iPhone, `d-` pour le Mac, pleine page.

### Ce qui change

Une page d’entrée liste cinq sections, chacune avec l’état qui compte (« 12,2 Mo · 32 titres », « Wi-Fi local fermé », « Melos 0.4.0 », et « 0.4.1 disponible » en menthe quand une version attend). Chaque section a sa page, `#/reglages?s=musique|lecture|reseau|application|avance` : on y entre et on revient par le retour de l’iPhone ou les flèches du Mac. Le routeur n’a pas bougé, la section passe par la requête de l’adresse.

| Section | Contenu |
|---|---|
| Musique | Dossier musique, espace utilisé, importer un dossier ; groupe « Entretien » : Sauvegarde, État des fichiers |
| Lecture | Écoutes de passage (durée de conservation), Historique d’écoute ; une ligne sous la liste : la file est la même sur tous les appareils (A13) |
| Réseau et appareils | Accès depuis le Wi-Fi local ; groupe « Sur l’iPhone » : code QR et adresses |
| Application | Version et mise à jour, Vérifier chaque jour, Ouvrir à la connexion (app Mac), Serveur permanent avec « Réparer le serveur » (A9) |
| Avancé | Version de yt-dlp et sa mise à jour, Identifiants Spotify (C-22 en attente de décision : bloc gardé, rangé ici), avertissement si aucun outil de conversion audio n’existe |

Le groupe « Entretien » que la coque ajoutait sous toutes les Réglages (`MaintenanceGroup`, posé par `app.js` pour ne pas toucher `settings.js`) disparaît : ses trois liens vont dans leurs sections. Avec des sous-pages, il se serait répété sous chacune.

Disparus (C-24, C-32i) : « Mot de passe », « Fermer la fenêtre garde Melos actif », « Données » (un chemin, rien à régler), « Conversion audio » quand un outil existe (l’état normal du Mac), l’explication de yt-dlp. Les toasts qui doublaient un interrupteur (« Wi-Fi local fermé : Tailscale seulement ») aussi : la phrase de la ligne change avec l’état.

**Règle du Radar (C-23).** Le texte disait « un titre du radar que tu n’as pas liké part dans la corbeille ». `follows.apply_retention` dit autre chose : tout titre sans like (ni album aimé), qui n’est pas un import, qui n’est dans aucune de tes playlists et que rien n’a rafraîchi (like, ajout, écoute) depuis le délai, part à la corbeille du Mac. La ligne s’appelle donc « Écoutes de passage » et vit dans Lecture. L’en-tête de la page Radar ne porte aucun texte de conservation (seul le compteur « N j » a pour info-bulle « Jours avant suppression sans like », juste pour un titre du Radar) : rien à y corriger.

**Erreurs.** Chaque geste garde le message du serveur sous sa ligne (`.set-err`, `role="alert"`) au lieu d’un toast : durée refusée, interrupteur refusé, dossier musique refusé (dans la feuille), vérification ou installation d’une mise à jour, réparation du serveur, identifiants Spotify. Le formulaire de durée est en `novalidate`, sinon le navigateur bloque « 3 » avec sa propre bulle et le message du serveur n’arrive jamais.

**Réparer le serveur (A9).** `POST /api/service/repair`. Le bouton n’apparaît que si le serveur permanent est installé sans tourner : c’est le seul cas où il y a quelque chose à réparer, et c’est justement le cas où l’application Mac sert la page avec son propre serveur, le seul qui accepte la réparation. Servie par le serveur permanent, la page ne montre pas le bouton, qui serait refusé en 409. L’interrupteur reste aligné sur le titre quand la ligne s’allonge.

### Mesures

| Mesure | Avant | Après |
|---|---|---|
| Hauteur de la page, iPhone | 2 764 px, 3,3 écrans, 17 lignes en 8 groupes | entrée et chaque section ≤ 844 px : tout tient dans un écran (`m-reglages*.png`) |
| Hauteur de la page, Mac | 2 192 px | ≤ 900 px pour chaque page (`d-reglages*.png`) |
| Largeur d’une ligne, Mac (du libellé à son interrupteur) | 1 116 px | 656 px, colonne de 720 px calée à gauche (le titre garde la place qu’il a sur les autres pages) |
| Largeur d’une ligne, iPhone | 358 px | 358 px |
| `documentElement.scrollWidth === innerWidth` | vrai | vrai sur les 12 captures (6 pages × 2 tailles) |
| Cible des interrupteurs, iPhone | 28 px de haut (sondé par `elementFromPoint`) | 45 px : zone invisible sous `pointer: coarse`, comme les petits boutons |
| Cible des autres commandes, iPhone | petits boutons 32 → 44 (déjà), champ de durée 36 px | toutes ≥ 44 px : `Changer`, `Importer`, `Vérifier`, `Mettre à jour`, `Enregistrer`, champ de durée 44, champs Spotify 44, lignes de section 59 à 60 |
| Erreur JavaScript | 0 | 0 |

Contrôle d’ensemble : `scripts/qa_capture.js` (copie réglée sur 8791) sur 20 routes, dont les cinq sections, × 2 tailles : 0 débordement, 0 erreur JavaScript ; les deux lignes de console sont le 503 du catalogue coupé sur `/recherche` (attendu sous `--offline`) et le 404 de `/album/9`, album qui n’existe pas dans cette bibliothèque fictive (`GET /api/albums/9` → 404 ; la route vient de la liste du script).

Couleurs de texte ajoutées sur `--surface` (fond des listes) : `--danger` 6,27:1, `--soleil` 11,48:1, `--menthe` 9,47:1.

**Valeur hors jeton, justifiée** : la colonne de 720 px. Les jetons n’ont pas de largeur de colonne ; la bibliothèque (960) et la recherche (880) ont déjà la leur. À 720 px, la ligne de texte d’un sous-texte tient autour de 85 signes et l’interrupteur reste dans le même mouvement d’œil que son libellé. Le champ de durée fait `--s-13 + --s-4` (72 px) de large, 32 px de haut sur Mac (`--s-10`, la hauteur d’un petit bouton) et 44 px au doigt.

### Preuves

`scripts/qa_flow_settings.js` (24 contrôles, 0 échec) : cinq sections, aucun texte retiré ni nom de service sur les six pages, largeur juste, durée refusée affichée dans sa ligne avec le message du serveur, durée enregistrée, saisie faite à l’apparition du champ gardée, bouton Réparer présent quand le serveur est arrêté et absent quand il tourne ou n’est pas installé, refus réel du serveur (409) affiché sous le bouton, bloc absent hors de l’application, Wi-Fi local basculé puis rétabli. `GET /api/service` y est simulé ; la réparation part au vrai serveur.

`tests/test_settings_texts.py` : aucun des textes retirés dans `static/`, aucun nom de service dans `settings.js`.

Mutations, chacune restaurée à l’octet près (somme MD5 comparée) :

| Règle cassée | Contrôle qui échoue |
|---|---|
| Bouton Réparer jamais affiché (`stopped = false`) | « Réparer visible quand le serveur est arrêté » |
| Bouton Réparer même serveur en marche (`stopped = st.enabled`) | « pas de Réparer quand le serveur tourne » |
| Refus de réparation non affiché | « refus du serveur affiché sous le bouton » |
| Erreur de durée non transmise à la ligne | « durée refusée, message dans la ligne » |
| Bloc serveur affiché hors application | « aucun bloc serveur hors de l’application » |
| Effet de montage qui recopie la durée enregistrée dans le champ | « saisie immédiate gardée » (le champ revient à la valeur enregistrée) |
| Bloc « Mot de passe », « Fermer la fenêtre garde Melos actif », ancienne règle du Radar remis | `test_removed_settings_texts_are_gone_everywhere` |
| Explication de yt-dlp remise, « YouTube » dans la vue | `test_settings_view_names_no_streaming_service` |

Le dernier défaut a été trouvé en route : la durée se recopiait dans le champ par un effet après le montage, qui écrasait une saisie faite tout de suite (le bouton OK ne venait pas). La ligne se remonte désormais quand la durée enregistrée change (`key`).

### Textes réécrits

| Où | Avant | Après |
|---|---|---|
| Lecture | « Garder un titre sans like » · « Au-delà, un titre du radar que tu n’as pas liké part dans la corbeille. » | « Écoutes de passage » · « Sans like ni playlist, un titre écouté part à la corbeille du Mac après ce délai sans nouvelle écoute. Ta musique importée reste. » |
| Lecture | (rien) | « Ta file d’attente est la même sur tous tes appareils. » |
| Réseau | « Fermé, seuls le Mac et les appareils Tailscale peuvent ouvrir Melos. L’ouvrir permet de s’en servir sur le Wi-Fi de la maison sans Tailscale, mais n’importe qui sur ce réseau pourra alors y entrer. » | fermé : « Seuls ce Mac et tes appareils Tailscale ouvrent Melos. » ; ouvert : « Tout appareil connecté à ce Wi-Fi peut ouvrir Melos. » |
| Réseau | titre « Ouvre cette adresse dans Safari, puis Partager › Sur l’écran d’accueil » | groupe « Sur l’iPhone » · « Ouvre une de ces adresses dans Safari, puis Partager › Sur l’écran d’accueil. » |
| Réseau | « … l’adresse Tailscale apparaîtra ici. » (toujours affiché) | « … son adresse apparaîtra ici. », seulement quand aucune adresse Tailscale n’existe |
| Application | « Melos 0.4.0 » · « Application macOS » ou « Ligne de commande ou navigateur » | « Melos 0.4.0 » · « À jour, vérifié le … » (l’état, rien d’autre) |
| Application | « Chercher les mises à jour » · « Une fois par jour, Melos regarde s’il existe une nouvelle version. Il ne l’installe jamais sans ton clic. » | « Vérifier chaque jour » · « Rien ne s’installe sans ton clic. » |
| Application | « La mise à jour automatique se fait depuis l’application macOS. Ici, récupère la version sur la page des releases. » | « Elle s’installe depuis l’application Mac. » |
| Application | « Melos démarre tout seul à l’ouverture de session : après un redémarrage du Mac, l’iPhone retrouve l’accès sans rien faire. » | « Melos se lance avec ta session sur le Mac. » |
| Application | « Melos reste en marche même application fermée, et redémarre seul après un plantage ou un redémarrage du Mac. Il prendra la main dès que l’application se ferme. » | « L’iPhone garde l’accès quand l’application est fermée, et après un redémarrage du Mac. » ; si arrêté : « Pas en marche pour l’instant. » et « Réparer le serveur » |
| Avancé | « L’outil qui télécharge l’audio. YouTube change souvent : une mise à jour règle la plupart des échecs. » · « Dernière vérification … Une vérification automatique a lieu chaque semaine. » | rien, ou « Mis à jour il y a 3 jours. » |
| Avancé | « Conversion audio » · « ffmpeg trouvé : la remise au format iPhone est instantanée. » | rien ; sans aucun outil : « Conversion audio introuvable » · « Les téléchargements peuvent échouer. » |
| Avancé | « Identifiants de l’API Spotify (facultatif) » · « Sans eux, le lien d’une playlist publique donne ses 100 premiers titres, et un export CSV donne tout. Avec eux, le lien donne la playlist entière, ISRC compris. » | « Identifiants Spotify » · « Avec eux, un lien de playlist importe tous ses titres, même au-delà de 100. » |
| Musique | feuille : « Les titres téléchargés arrivent ici, rangés par artiste et album. Les morceaux déjà présents restent où ils sont. » | « Les prochains téléchargements arriveront ici. Les titres déjà là ne bougent pas. » |
| Musique | « Ajoute la musique déjà présente sur le Mac, sans la déplacer. » | « Ta musique déjà sur le Mac, sans la déplacer. » |
| Musique | « Dont … téléchargés par Melos, le reste importé de tes dossiers. » | « Dont … téléchargés par Melos. » |
| Musique | « Sauvegarde » · « Archiver la base et les pochettes, voir les archives. » | « Sauvegarde » |
| Musique | « État des fichiers » · « Morceaux introuvables et fichiers sans fiche dans le dossier musique. » | « État des fichiers » · « Titres introuvables, fichiers sans fiche. » |
| Lecture | « Historique d’écoute » · « Ce qui a joué, jour par jour. » | « Historique d’écoute » |

### Ce qui reste hors de ce lot

- **C-18 hors des Réglages.** Les cinq textes relevés ailleurs (fiche artiste, mix du jour, état vide de la Bibliothèque, CSV de l’import Spotify, tête de la Sauvegarde) vivent dans des vues hors de ce périmètre.
- **Le message de refus de la durée** vient du serveur et nomme le champ : « radar_days doit être compris entre 7 et 365 jours. » Il s’affiche bien dans la ligne, mais sa formulation se corrige dans `melos/settings.py` (« La durée doit être comprise entre 7 et 365 jours. »).
- **La notification de mise à jour de l’app Mac** ouvre `#/reglages` (`desktop/MelosApp.swift`), donc la page d’entrée, où la ligne Application dit « 0.4.1 disponible ». Elle pourrait ouvrir `#/reglages?s=application` directement.
- **Un lien profond vers une section sans historique** (`#/reglages?s=lecture` ouvert à froid) : le retour de l’iPhone mène à l’Accueil, pas à la page d’entrée des Réglages, parce que `NavBar` donne `/` comme parent de toute route hors bibliothèque.
- **Le volume nivelé (A10)** a son réglage serveur (`normalize_volume`) mais pas d’interrupteur : sa place est la section Lecture, une ligne de plus.
- `static/sw.js` n’est pas touché : la version du cache monte à l’intégration.

## Lecture à l’œil des routes (9 décembre 2026, lot `r5`)

Bibliothèque fictive (`scripts/qa_library.py`, 32 titres), complétée sur le serveur d’essai par une playlist de 12 titres (« Route de nuit »), une playlist vide, un mix d’artistes (« Soirée calme ») et quinze écoutes ; serveur `--no-background --offline` sur 8870, WebKit. 36 routes, chacune en 402 × 874 (agent utilisateur d’iPhone, tactile) et en 1440 × 900, soit 72 captures lues une à une. « Avant » = `lot/r5` au départ (`388293c`), « après » = le commit qui porte la ligne. Captures avant/après dans `docs/captures/r5/` (pixels 1x, haut de page).

### G5 : le surtitre des en-têtes disparaît, cadre et texte

Mesuré avant : le libellé « Mix du jour » occupe 852 × 37 px de fond `rgb(23, 24, 27)` (`--surface`) au-dessus du titre de `#/mix/1` à 1440 px, de même « Playlist » sur `#/playlist/2` et « Mon mix » sur `#/mes-mix/1`. La cause : la règle `.kind { padding; background; box-shadow }` des cartes de genre de « Nouvelle playlist », retirées avec les playlists à règles (`eb062cb`) sans leur CSS, s’appliquait au libellé qui portait le même nom. Sur iPhone le libellé était déjà masqué page par page (`views-extra.css`).

| Écran | Ce qu’on voit | Ce qu’on veut | Capture |
|---|---|---|---|
| Mix du jour (`#/mix/1`), Mac | « MIX DU JOUR » dans un rectangle gris au-dessus du titre | Plus rien au-dessus du titre | `r5/g5-d-mix_1.png` |
| Playlist (`#/playlist/2`), Mac | « PLAYLIST » dans le même rectangle | Plus rien | `r5/g5-d-playlist_2.png` |
| Mix d’artistes (`#/mes-mix/1`), Mac | « MON MIX » dans le même rectangle | Plus rien | `r5/g5-d-mes_mix_1.png` |
| Aperçu d’un import Spotify, Mac et iPhone | « FICHIER CSV » (ou « Lien public », « API Spotify ») au-dessus du nom : le mode de lecture, donc le mécanisme | Plus rien au-dessus du nom ; le propriétaire de la playlist, quand le service le donne, passe en tête de la ligne de détails (« Nom · 3 titres lus ») | `r5/g5-d-import_spotify.png` |
| Bilan (`#/bilan`) et mois (`#/mois`), vues dormantes (H6) | « TON ANNÉE », « TON MOIS » dans le rectangle | Plus rien ; le titre (« 2026 », « Décembre ») reste seul | `r5/g5-d-bilan.png`, `r5/g5-d-mois.png` |

**Aucune exception gardée.** Les seuls surtitres restants étaient ceux-ci ; aucun ne portait une information introuvable ailleurs. Le type d’une sortie de catalogue (Album, Single, EP) ne s’affichait pas en surtitre : il vit dans les tuiles de la discographie, où il reste.

Le CSS mort des cartes de genre part avec `.hero .kind` et `.rec-head .kind` ; les quatre `display: none` de `views-extra.css` qui masquaient le libellé sur iPhone n’ont plus d’objet. `tests/test_header_surtitle.py` refuse le retour d’une classe `kind` dans une vue comme d’une règle `.kind` dans une feuille (mutation : surtitre remis dans `mix.js` et règle `.hero .kind` remise, les deux tests échouent ; restaurés, ils passent). Les parcours `qa_flow_playlist.js` et `qa_flow_mix.js` vérifient l’absence de surtitre ; `qa_flow_library.js` lit la ligne de détails au lieu du surtitre.

### Défauts relevés à la lecture, et corrigés

Chaque constat de l’outil de vision a été recontrôlé par une mesure DOM avant d’être retenu : sur les 72 captures, la vision a signalé une trentaine d’« alignements » et de « chevauchements » que la mesure a démentis (centres des commandes d’en-tête identiques au pixel, filets mesurés). Seuls les défauts mesurés figurent ici. Détecteurs passés sur les 72 captures (`getBoundingClientRect`, `elementFromPoint` autour de chaque commande, `scrollWidth` des textes en ellipse, rapport des images) : avant, 12 commandes de 40 px de haut au doigt et 1 nom coupé ; après, aucune hors des cas listés plus bas.

| Écran | Ce qu’on voit | Ce qu’on veut | Capture |
|---|---|---|---|
| Barre latérale, Mac | Deux filets frères dessinés différemment : celui des playlists va d’un bord à l’autre (0 → 247 px), celui de Téléchargements s’arrête à 12 px de chaque bord (12 → 235 px) | Les deux d’un bord à l’autre ; les entrées restent à 12 px | `r5/r5-d-barre-laterale.png` |
| Bibliothèque › Playlists, carte du Radar | « Radar » puis « Radar · 0 titre » : le nom répété dans le sous-titre, seul cas parmi les cartes | « Radar » puis « 0 titre », comme les autres cartes | `r5/r5-d-playlists-radar.png` |
| Sur cet iPhone, première ligne | « Rien sur l’iPhone pour l’instant » et « Place accordée : 1 Go » écartés de 14 px, quand la ligne voisine serre titre et sous-titre à 2 px (l’écart de 12 px de la grille `.li.col` s’ajoutait) | 2 px comme partout ; la jauge, quand elle est là, garde ses 22 px | `r5/r5-m-appareil.png` |
| Recherche, ronds d’artistes (« Récents » et résultats) | « Brume Électri… » : le nom demande 109 px, la colonne en a 104 | Le nom passe sur deux lignes équilibrées, sans ellipse | `r5/r5-m-recherche-ronds.png` |
| Toutes les pages, iPhone | Les boutons ordinaires (`.btn`, 40 px) n’avaient pas la zone invisible de 44 px des petits boutons : « Chercher », « Ajouter des titres », « Voir les artistes », « Ouvrir la bibliothèque », « Sauvegarder maintenant »… 40 px de cible mesurée | 44 px au doigt, dessin inchangé (zone étendue à `.btn`) | mesure seule : 12 commandes à 40 px → 0 |
| Radar et mix d’artistes vides, iPhone | L’en-tête est centré, l’état vide dessous reste calé à gauche | État vide centré sur le même axe, comme celui d’une playlist vide | `r5/r5-m-radar-vide.png`, `r5/r5-m-mix-artistes-vide.png` |
| Réglages › Réseau, une seule adresse | « Ouvre une de ces adresses » au-dessus d’une seule adresse | « Ouvre cette adresse » ; le pluriel revient dès qu’il y en a deux | `r5/r5-m-reseau.png` (coupée au-dessus du code QR : l’adresse réelle du tailnet n’entre pas dans le dépôt) |
| État des fichiers, Mac | « que ce soit. » seul sur la dernière ligne du paragraphe | Pas de mot seul en fin de paragraphe (`text-wrap: pretty` sur `.hint`, `.view-lead`, `.empty p`) | `r5/r5-d-fichiers.png` |
| Banc `scripts/qa_capture.js` | `/recherche?q=PNL` suivait `/recherche` : le changement d’ancre gardait la vue montée, et la capture montrait la recherche vide, sans résultats, depuis toujours | Le script repasse par l’accueil quand deux routes partagent leur chemin (un rechargement complet interrompait l’enregistrement du lecteur au `pagehide`) ; la liste passe de 24 à 33 routes | mesure seule |

`tests/test_touch_targets.py` fige la zone de 44 px : elle doit viser `.btn`, `.icon-btn`, `.nav-back` et `.switch` (mutation : `.btn` remis en `.btn-sm`, le test échoue ; restauré, il passe).

### G6 : les pages larges, trois directions à choisir sur les images

**Tranché par Aurélien le 9 décembre 2026 : aucune des trois.** La construction actuelle reste. B est écarté parce que Deezer ne donne qu’une photo par artiste, et un bandeau fait de l’avatar flouté derrière lui-même ne vaut pas une bannière. Le vide à droite de l’en-tête reçoit les titres aimés de l’artiste : chantier G8 de `docs/ROADMAP.md`. Les planches ci-dessous restent comme trace.

**Rien n’est appliqué dans le code servi.** Les trois directions sont posées au moment de la capture (feuille de style et un élément de fond injectés par Playwright, script gardé dans `docs/captures/r5/g6/variantes.js`), sur la bibliothèque fictive, en WebKit, à 1 280 × 800, 1 440 × 900 et 1 920 × 1 080, sur la fiche artiste, l’album, la playlist et le mix du jour.

**Mesure de départ, à 1 920 px** : l’en-tête finit à 57 % de la largeur sur la fiche artiste (x = 1 093), à 49 % sur l’album et à 50 % sur la playlist, quand les lignes de titres vont jusqu’à 98 % (x = 1 876). Rien ne borne la page : `.main` s’arrête à 1 400 px plus la barre latérale, et l’en-tête est un bloc calé à gauche.

**Deezer ne renvoie pas de bannière**, seulement une photo carrée (`picture_xl`, 1 000 × 1 000) et les pochettes. Ce que j’en tire : une bannière nette taillée dans cette photo ne tient pas sur un grand écran. À 1 920 px, le bandeau mesure 1 650 px de large : la photo serait agrandie 1,65 fois, et un bandeau de 4 pour 1 n’en garderait qu’un quart de la hauteur, souvent sans le visage. Une bannière se fabrique donc en floutant l’image (le flou efface l’agrandissement et le cadrage), ou elle ne se fait pas. La même image sert pour l’album (sa pochette), la playlist (sa première pochette) et le mix (son encre, faute d’image).

| Direction | Ce que ça change | Prix | Planches |
|---|---|---|---|
| **A · Colonne commune** | Toute la page (en-tête, sections, listes) tient dans une colonne de 1 200 px au plus, centrée dans la place que laisse la barre latérale. À 1 920 px, l’en-tête et les lignes partagent les deux bords (x = 478 à 1 678), avec deux marges égales. À 1 280 et 1 440 px, rien ne bouge. L’en-tête reste un bloc à gauche dans la colonne | 2 règles CSS. Le plus sûr, le moins spectaculaire | `r5/g6/g6-*-{1280,1440,1920}.jpg`, case en haut à droite |
| **B · Bandeau** | La colonne de A, plus un fond pleine largeur derrière l’en-tête, fait de l’image de la page agrandie, floutée et assombrie vers le fond ; le nom passe en très grand dessus, la photo nette reste à gauche. Le bandeau remplit la largeur que l’en-tête laissait vide | Un élément de fond et une variable d’image dans six en-têtes (artiste, album, fiche catalogue, playlist, mix, mix d’artistes), un bloc CSS, et une mesure de contraste du texte sur le fond flouté à ajouter au test (le texte passe en `--ink`) | case en bas à gauche |
| **C · Deux colonnes** | À partir de 1 400 px, l’en-tête devient une colonne de 300 px à gauche (image, nom, détails, commandes) qui reste en place pendant que la liste défile à droite (x = 636 à 1 776 à 1 920 px). Aucune zone vide sous l’en-tête, mais une page courte (un album de 4 titres) laisse un grand vide sous les deux colonnes | Le plus cher : six en-têtes à reprendre en mode large, et un seuil sur la largeur de la page centrale et non de la fenêtre, puisque le panneau de droite (H1, H3) la ramène à 820 px à 1 440 | case en bas à droite |

**Ma recommandation : B, posé sur la colonne de A.** C’est la seule qui donne à la fiche artiste la bannière demandée sans inventer d’image, et elle coûte un bloc CSS et un élément par en-tête ; son risque est la lisibilité du texte sur un fond flouté clair, qui se mesure. A seule est la sortie la moins chère si le bandeau déplaît.

Captures pleine taille à 1 920 px des quatre versions : `r5/g6/1920/`. Deux réserves sur ces images : la barre de défilement de 12 px à droite vient du WebKit de test (un Mac réglé sur « automatiquement » la cache), et la fiche artiste fictive n’a ni discographie ni populaires du catalogue (serveur hors ligne) : sur une vraie fiche, la liste sous l’en-tête est plus longue.

## À trancher

| Question | État mesuré | Ce qui se décide |
|---|---|---|
| G6, pages larges | Voir ci-dessus, planches `r5/g6/` | Tranché le 9 décembre : aucune, voir G8 |
| G7, logo et vie après les bandes | Trois logos et deux traitements en planches, § « G7 : directions » plus bas, `docs/design/g7/` | Un logo (A, B ou C) et un traitement (1 ou 2) ; recommandés : B et 1 |
| Le `+` d’une playlist sur Mac | Sur Mac, « Ajouter des titres » garde un aplat `--raised` (44 px, x = 608) quand ses voisins (aléatoire, réordonner, ⋯) n’en ont pas ; sur iPhone, l’aplat a déjà été retiré pour que les deux cases autour du play pèsent le même poids | Garder l’aplat sur Mac (il désigne l’action principale après la lecture) ou l’aligner sur l’iPhone |

## Vu à la lecture, laissé hors de ce lot

- **H6 pas encore fait** : le lien « Ton mois » de l’accueil (section Reprendre) et le bouton « Ton année » de Bibliothèque › Playlists sont encore à l’écran, et les routes `#/mois` et `#/bilan` répondent. La décision est prise (§15) ; son chantier retire aussi les routes et leurs tests, il n’a pas sa place dans une passe de lecture.
- **Bandes (G7)** : elles restent dans les états vides (File, Téléchargements, Découvertes, Radar, mix vide), sous le titre d’une playlist sur Mac, dans la pochette de remplacement (« V » sur bleu de la playlist vide) et dans le mot Melos. Non touchées : elles changent avec le logo.
- **Barre collante de l’iPhone** : elle recouvre les 2 px du haut de la zone tactile des boutons posés juste dessous (actualiser de l’État des fichiers, flèches du mois, partage du bilan) : 44 × 42 px au lieu de 44 × 44. Écart jugé négligeable.
- **Bilan (vue dormante, D12)** : les barres des mois font 28 × 31 px au doigt ; la vue sera refaite.
- **Enregistrement du lecteur au rechargement** : sur un rechargement de page, WebKit interrompt la requête `PUT /api/player` envoyée au `pagehide` (« Fetch API cannot load … due to access control checks » en console). `keepalive: true` sur cette requête la laisserait partir ; ce n’est pas un défaut d’affichage, il est noté pour le lecteur.

## Menus ⋯ ancrés (9 décembre 2026, lot `popup`, chantier H7)

Tous les ⋯ ouvrent maintenant un menu collé à leur bouton (`Popover`, `static/js/sheets.js`), sans voile.
La question ouverte par la feuille de route était l’iPhone : garder la feuille si le menu ancré ne
tient pas au doigt. **Décision : ancré sur iPhone aussi.** Les mesures qui l’appuient, relevées par
`scripts/qa_flow_menu_pop.js` en WebKit à 402 × 874 :

- Les entrées gardent 44 px de haut au doigt (34 à la souris). Le menu le plus long, celui d’un titre
  (dix entrées, trois traits), mesure 479 px : il ne dépasse jamais l’écran (874 px, moins 8 px de marge
  en haut et en bas).
- Il tient entier d’un côté ou de l’autre tant que le haut du ⋯ est au-dessus de 341 px ou en dessous
  de 493 px. Le mini-lecteur (⋯ à 752 px), la ligne au ras du lecteur (700 px) et une ligne d’album
  ouverte depuis le haut de sa page (513 px) s’ouvrent au-dessus sans rien cacher ; la fiche artiste,
  dont le menu fait 109 px, s’ouvre en dessous.
- Entre ces deux hauteurs (152 px sur 874), le menu défile dans sa propre boîte : au pire, un ⋯ au
  milieu exact de l’écran cache 76 px, soit la fin de « Retirer de la bibliothèque » et « Supprimer de la
  bibliothèque… ». La dernière entrée visible est coupée, ce qui montre qu’il reste à défiler ; c’est le
  comportement des menus d’iOS. Capture : `docs/captures/menu-pop-milieu-iphone.png`.
- Horizontalement, un ⋯ de ligne est à 16 px du bord droit : un menu de 282 px ne peut pas être centré
  sur lui. Il se cale contre la marge de 8 px, le bouton restant sous son étendue (écart de 113 px entre
  les deux centres). Le menu de la fiche artiste, au milieu, est centré à moins d’un pixel. Même règle
  sur Mac, où le ⋯ d’une ligne d’album à 1 388 px se cale à droite (écart de 97 px).

La feuille aurait évité le défilement du pire cas, au prix de deux comportements selon l’appareil et
d’un voile sur la page. Si l’usage dit le contraire, le retour est une condition dans `Frame`
(`sheets.js`). Ce qui n’a pas été mesuré : Safari dans un onglet (718 px de haut, barres déployées), où
la bande qui défile s’élargit et peut cacher jusqu’à trois entrées ; la PWA installée en plein écran
est la référence d’Aurélien.

### Le clic droit

Avant ce lot, le clic droit ouvrait un menu de Melos sur une ligne de titre (ui.js, album.js, et une
ligne possédée du catalogue), le choix du panneau sur un lien d’album ou de playlist à 1 100 px et plus,
et le menu du système partout ailleurs : en-têtes de page, barre de lecture, mini-lecteur, cartes,
barre latérale, lignes de la file, populaires d’un artiste, champs. Mesuré en retirant la nouvelle
règle : 2 contrôles en échec, des dizaines de clics droits qui atteignent le système.

Désormais : une ligne de titre et une ligne de la file (avec « Retirer de la file d’attente », entrée
qui existait sans être jamais atteinte) ouvrent le menu du titre ; une zone qui porte un seul ⋯ (en-tête
d’album, de playlist, de mix, d’artiste, barre de lecture, mini-lecteur, lecture plein écran) ouvre ce
⋯-là à partir du pointeur ; un lien d’album ou de playlist garde le choix du panneau. Partout ailleurs
le clic droit ne fait rien. Seuls les champs de saisie gardent le menu du système, pour coller. Le
choix du panneau sur l’en-tête de la page a disparu au profit du ⋯ de la page, qui porte désormais
« Ouvrir dans le panneau » (`panelMenuItem`, qui existait sans être branché).

Hors de ce lot : une ligne du catalogue qu’on ne possède pas et un populaire d’artiste n’ont pas de
menu ; leur clic droit ne fait rien. `static/sw.js` n’est pas touché : la version du cache monte à
l’intégration.

## G7 : directions (9 décembre 2026, lot `logo`)

**Rien n’est appliqué.** Ni `static/`, ni `melos/`, ni `desktop/` ne bougent : trois logos et deux
façons de remplacer les bandes, posés seulement au moment de la capture. Le choix revient à Aurélien
sur les images ; le temps 2 (icônes régénérées, bandes retirées du code, `DESIGN.md` réécrit) part
après sa réponse.

Banc : bibliothèque fictive (`scripts/qa_library.py`, 32 titres) sur un serveur d’essai `--offline`,
plus « Route de nuit » (12 titres), trois playlists vides (« Pour courir », « Dimanche matin »,
« Vinyles à racheter »), le mix d’artistes « Soirée calme » et quinze écoutes. WebKit, iPhone
402 × 874 (agent d’iPhone, tactile) et Mac 1 440 × 900, à 2x. Tout est dans `docs/design/g7/` :

- `logos.py` écrit les SVG de `svg/` (une géométrie par logo : icône macOS, carré plein pour l’iPhone,
  tuile seule, signe en une couleur) ;
- `planches.html` et `planches.js` font les planches de logos et les comparaisons ;
- `captures.js` capture l’application avec chaque variante injectée (feuille de style et quelques
  éléments posés par Playwright, comme `g6/variantes.js`) ; les images vont dans `captures/`.

### À regarder en premier

1. `logos-ensemble.png` : les trois logos côte à côte, de 256 à 16 px, et en une couleur.
2. `logo-A-dock-clair.jpg`, `logo-B-dock-clair.jpg`, `logo-C-dock-clair.jpg` (et `-dock-sombre`) :
   dans un Dock, entre des carrés arrondis neutres de la couleur d’apps courantes.
3. `logos-interface.png` : chaque logo dans la barre latérale du Mac et l’en-tête de l’accueil.
4. `bandes-comparaison-accueil.jpg`, `-playlists.jpg`, `-playlist-vide.jpg`, `-mix.jpg` : l’état
   actuel, le traitement 1 et le traitement 2 côte à côte, iPhone au-dessus, Mac dessous.
5. Le détail : `logo-X-tailles.png` (pixels agrandis à 32 et 16 px, une couleur, barre des menus),
   `logo-X-iphone.jpg` (écran d’accueil), `bandes-comparaison-telechargements.jpg`,
   `-chargement.jpg`, `-depuis.jpg`, et chaque capture seule dans `captures/`
   (`bandes-1-playlist-vide-iphone.jpg`…).

### Inventaire des bandes

Mesuré dans le code au commit `2bed13d`. « Rôle » : ce que la bande apporte vraiment ; « décor » :
rien qu’un autre élément de l’écran ne dise déjà.

| Surface | Où | Ce que la bande y fait | Ce qui la remplace |
|---|---|---|---|
| Icônes de l’application | `static/icons/icon.svg` et six PNG (`apple-touch-icon`, `icon-192`, `icon-512`, `icon-1024`, `icon-maskable-512`, `icon-macos-1024`) ; lus par `static/index.html:15-20`, `static/manifest.webmanifest:13-35`, `static/sw.js:25`, `desktop/build.sh:39` | Rôle : l’identité | Le logo retenu, régénéré par `logos.py` |
| Marque à côté du mot Melos | `static/js/app.js:79` (barre latérale du Mac), `static/js/views/home.js:55` (accueil de l’iPhone), `static/css/melos.css:135-139` | Rôle : l’identité | La tuile du logo (`svg/logo-X-tuile.svg`), 30 px |
| Pochette sans image (`.ph`) | `static/js/ui.js:74-79` (`Cover`), `static/css/melos.css:248-257` | Décor : l’aplat d’encre distingue déjà la collection, la lettre la nomme | T1 : carte en teinte, nom en haut, initiale en bas. T2 : surface graphite et pictogramme de note |
| Jaquette des mix | `static/js/ui.js:279-290` (`MixCard`), `static/js/views/mix.js:224-232`, `static/css/melos.css:368-379` et `413-421` | Décor pour la bande ; l’aplat, lui, a un rôle : deux mix du même jour n’ont jamais la même encre (`melos/mixes.py`, `_day_hues`) | T1 : l’aplat en teinte, sans bande. T2 : les pochettes du mix en mosaïque, voile sombre en bas, numéro dessus |
| En-tête de playlist (sous le titre, Mac) | `static/js/views/playlist.js:110`, `static/css/melos.css:412` ; déjà masquée sur iPhone, `static/css/views-extra.css:202` | Décor : doublon de la pochette | Rien |
| En-tête du Radar | `static/js/views/radar.js:56` ; masquée sur iPhone, `static/css/views-extra.css:220` | Décor | Rien |
| États vides | `static/js/ui.js:108-110` (`Empty`, donc toutes les vues qui l’appellent), `static/css/melos.css:429` | Décor : seul ornement de l’écran | T1 : pictogramme dans une tuile `--raised`. T2 : pictogramme au trait `--ink-3`, sans cadre. Sous un en-tête (playlist vide), rien |
| Chargement (`.band-run`) | `static/js/ui.js:89-91` (`Loader`), `static/css/melos.css:436-439` | Rôle : dire qu’on attend | T1 : un anneau. T2 : six lignes fantômes à la place de la liste |
| Puce « Depuis » (`band-chip`) | `static/js/panel.js:414-415` (file du panneau), `static/js/playerui.js:316` (lecture plein écran, Mac), `static/css/melos.css:234-235` | Faible : relie le contexte à sa couleur, que plus rien d’autre ne montre | T1 : carré de teinte avec l’initiale. T2 : rien, le nom suffit |
| Encre du trait de progression | `static/js/playerui.js:22-26`, `129-131`, `160-161`, `291-304` ; `static/css/melos.css:455`, `479` | Faible : rappelle l’encre du contexte | Les deux : la craie (`--ink`) |
| Teinte derrière l’en-tête d’un mix, ton de la lecture plein écran sans pochette | `static/js/views/mix.js:228` (`.hero-tint`, `static/css/melos.css:422`), `static/js/playerui.js:254` (`placeholderTone`) | Décor doux | T1 : la teinte. T2 : retirée ; la lecture plein écran garde la couleur dominante de la pochette, déjà calculée |
| Fonctions et jetons | `static/js/fmt.js:3-19` (`INKS`, `LIGHT_TEXT`, `bandFor`), `static/js/ui.js:56-67` (`bandStyle`, `Band`, `BandChip`), `static/css/melos.css:31-37` (six encres) | Le moteur des bandes | T1 : six teintes à la place des six encres. T2 : supprimés |
| Gardes | `tests/test_contrast.py:73-87`, `164-184`, `216-230`, `252-257` (texte sur les encres des jaquettes) ; `scripts/qa_flow_mobile_hero.js:46`, `111` (compte des bandes) | Mesurent l’existant | À réécrire au temps 2 |

Bandes visibles à l’écran, comptées par `captures.js` (`.band`, `.band-chip`, `.band-run` affichées) :

| Écran | Actuel, iPhone | Actuel, Mac | Traitements 1 et 2 |
|---|---|---|---|
| Accueil | 6 | 9 | 0 |
| Bibliothèque › Playlists | 4 | 7 | 0 |
| Playlist vide | 1 | 6 | 0 |
| Playlist (« Route de nuit ») | 0 | 4 | 0 |
| Mix du jour | 1 | 4 | 0 |
| Téléchargements, vide | 1 | 4 | 0 |
| Chargement | 1 | 4 | 0 |
| File du panneau, « Depuis » | | 8 | 0 |

Sur Mac, la barre latérale ajoute à chaque écran les pochettes de remplacement des playlists vides.
Aucun débordement horizontal sur les 54 captures.

### Trois logos

Grille des icônes macOS : toile de 1 024, corps en carré arrondi continu de 824 (superellipse
d’exposant 5) avec une ombre légère ; signe tenu dans 48 à 62 % du corps. iPhone : carré plein, iOS
pose son masque. Chaque logo a sa version en une couleur, utilisable dans la barre des menus.

| Logo | Ce que c’est | Lu à 32 px | Dans le Dock |
|---|---|---|---|
| **A · Capitale** | Le M de la police des titres de l’app (Sofia Sans Extra Condensed 900, converti en tracés), craie `#F1F0EC` sur graphite (`#2B2C32` vers `#101114`) | Net, et encore lisible à 16 px | Tuile sombre, comme Terminal : se voit par contraste, pas par sa couleur. À côté du mot Melos, il répète sa première lettre |
| **B · Arches** | Un m minuscule fait de deux arches d’un seul trait, graphite `#141518` sur un jaune autour du soleil de l’app (`#FFD65A` vers `#FFB224`) ; contraste de 10:1 au plus bas | Lisible, deux arches nettes ; à 16 px les creux se bouchent (onglet de Safari) | La seule tuile jaune parmi des bleus, des verts et des blancs : on la trouve d’un coup d’œil |
| **C · Onde** | Une période de sinusoïde, trait plein aux bouts ronds, graphite sur craie | Lisible comme une vague ; à 16 px, un trait gris qui ressemble à un tilde | Tuile blanche parmi d’autres blanches (Photos, Calendrier) ; le signe se lit « ~ » autant que « son » |

Les trois se lisent à 32 px : je les ai regardés à cette taille réelle sur fond clair et sombre, puis
agrandis au pixel (`logo-X-tailles.png`), pas jugés sur le 1 024.

### Deux traitements pour la vie après les bandes

Communs aux deux : plus aucune bande ; le trait de progression à la craie ; les en-têtes de playlist
et du Radar sans rien sous le titre ; la marque du logo à côté du mot Melos.

- **Traitement 1 · Teinte.** Chaque collection garde sa couleur, mais en teinte mate et profonde
  (brique, ambre, cobalt, vert, prune, pétrole, une par ancienne encre), en dégradé vertical léger. La
  craie y tient au moins 4,8:1 en haut du dégradé (brique 5,25, ambre 4,84, cobalt 6,23, vert 4,90,
  prune 5,65, pétrole 4,84). Une pochette sans image devient une carte : le nom en petites capitales
  condensées en haut, l’initiale en grand en bas ; sous 96 px, l’initiale seule. La jaquette d’un mix
  garde son numéro sur l’aplat. L’état vide prend son pictogramme dans une tuile, le chargement un
  anneau, « Depuis » un carré de teinte avec l’initiale.
- **Traitement 2 · Graphite.** Aucune couleur fabriquée : les images portent la couleur. La jaquette
  d’un mix est faite de ses pochettes en mosaïque, comme une playlist, avec un voile sombre en bas
  pour le numéro. Une pochette sans image est une surface graphite avec un pictogramme de note.
  L’état vide prend un pictogramme au trait sans cadre, le chargement six lignes fantômes, « Depuis »
  n’a plus que le nom.

Réserves sur les images : les pochettes fictives sont des motifs vifs (vagues, points, cercles), ce
qui charge la mosaïque du traitement 2 plus que ne le feraient de vraies pochettes ; et les
pictogrammes des états vides sont dessinés pour la capture, le temps 2 prendra ceux de
`static/js/icons.js` (`note`, `inbox`, `queue`, `radar` existent déjà).

### Recommandation

**Logo : B · Arches.** C’est le plus visuel des trois, le seul qu’on repère dans le Dock par sa
couleur, il se lit à 32 px et son jaune est déjà celui de l’app (« ce qui joue »). Son prix : les sept
fichiers d’icônes régénérés depuis `svg/logo-B-*.svg` (avec un rendu PNG à ajouter à `logos.py`), la
marque de deux vues (`app.js`, `home.js`) et les cinq règles `.mark` de `melos.css` ; aucun jeton
nouveau. Sa faiblesse est l’onglet de Safari à 16 px. A est le choix sûr si le jaune déplaît.

**Traitement : 1 · Teinte.** Il garde à l’accueil et dans la bibliothèque un repère de couleur par
collection, calme, et répond à la réserve d’Aurélien sur la lettre seule par une carte composée (nom
et initiale) ; le traitement 2 est plus neutre et ressemble davantage aux apps de streaming. Son
prix : environ treize fichiers (`ui.js`, `fmt.js`, `playerui.js`, `panel.js`, trois vues, `melos.css`,
`views-extra.css`, `tests/test_contrast.py`, `scripts/qa_flow_mobile_hero.js`, `DESIGN.md`, `sw.js`).
Les jetons `--vermillon` et `--cobalt` disparaissent (ils ne servaient qu’aux bandes et à la marque) ;
`--soleil`, `--menthe`, `--fuchsia` et `--glacier` restent pour leurs rôles ; six paires de teintes
arrivent à la place des six encres de `fmt.js`. Le serveur ne change pas : la teinte des mix
(`hue`) garde son usage. Le traitement 2 coûte les mêmes fichiers, supprime `bandFor` et les encres
sans rien ajouter, et rend `hue` inutile côté client.

## G7, temps 2 : ce qui est décidé (9 décembre 2026, soir)

Aurélien a lu les planches et n’a retenu ni les trois logos ni les deux traitements tels quels. Le sujet
se découpe par objet. Rien n’est appliqué à l’heure où cette section est écrite ; le travail se fait sur
images d’abord, puis s’applique une fois qu’il a vu.

### Pochette d’une playlist : la mosaïque de ses albums

La pochette d’une playlist est la mosaïque des **quatre premiers albums** de la playlist, dans l’ordre
où ils y sont entrés. Un morceau ajouté compte : le premier morceau d’un album le fait apparaître. Une
playlist qui reçoit deux morceaux du même album n’en montre qu’une pochette.

Le serveur fournit déjà la liste : `covers`, quatre URL de pochettes distinctes, triées par la première
position de la playlist (`melos/playlists.py`, `playlist_json`). Aucune migration, aucune route
nouvelle : c’est un travail de `static/`.

Une partie du chemin existe : `Artwork` (`static/js/ui.js:260`) fait déjà une grille de deux sur deux
au-delà de quatre pochettes, une seule pochette sinon, et retombe sur `Cover` sans image. Il manque les
cas **deux** et **trois**, et surtout le branchement : la liste des playlists (`static/js/app.js:92`),
la feuille d’ajout (`static/js/sheets.js:387`) et le panneau de droite lisent `covers[0]` au lieu de
passer par `Artwork`. La mosaïque à deux doit se peindre en deux moitiés, la troisième case de la grille
à trois prend l’encre de surface la plus sombre.

Composition, à tenir partout où une pochette de playlist s’affiche (liste des playlists, accueil, barre
de lecture, panneau de droite, en-tête de la page, iPhone comme Mac) :

| Pochettes | Dessin |
|---|---|
| 4 | grille de deux sur deux, sans gouttière visible, coins arrondis de la pochette |
| 3 | la même grille, la quatrième case prend l’encre de surface la plus sombre |
| 2 | deux moitiés verticales |
| 1 | la pochette seule, comme aujourd’hui |
| 0 | la pochette de remplacement actuelle, **sans les bandes** : fond mat de la teinte de la collection, initiale en craie |

La mosaïque doit rester lisible à 32 px (liste) comme à 400 px (en-tête). Une image de playlist posée à
la main garde la priorité sur la mosaïque : `image` non vide l’emporte.

### Jaquette d’un mix : la couleur reste, les bandes partent

Aurélien : « on garde un peu cette couleur un peu pop », « cette espèce de couleur flash un peu vive »,
un dessin exprès fait de « points, des cercles, des ronds ». Le numéro et « MIX » restent.

- Un fond vif par mix, franc, différent du voisin : le quotidien, « En boucle », « Nouveautés » et
  « Découverte » ne doivent pas se confondre dans une liste.
- À la place des trois bandes, un dessin géométrique coloré (points, anneaux, disques), généré en SVG
  dans la page, **déterministe** : le même mix donne le même dessin à chaque affichage, sinon la
  pochette scintille au rechargement. La graine est l’identifiant du mix, jamais un tirage au hasard.
- Le dessin tient à 32 px : les formes se simplifient quand la pochette rétrécit (container query ou
  deux jeux de formes), plutôt que de devenir une bouillie.
- Il ne s’applique qu’aux mixes déjà faits (quotidien, nouveautés, en boucle, découverte). Les playlists
  d’Aurélien suivent la règle de la mosaïque, pas celle-ci.

### En-tête d’une playlist

Les deux traitements y font la même chose : mesuré sur `bandes-0` et `bandes-1`, 3 770 pixels changent,
et ce sont les mêmes à 100 %. Il n’y a donc pas de choix à faire. L’en-tête perd ses bandes, le fond de
la couleur de la collection reste en teinte mate, et le reste de la page ne bouge pas.

### Logo : une onde qui se lit comme un M

Les trois directions sont écartées. L’onde seule aussi, « on dirait un peu un Z en horizontal ». Ce qui
est demandé : **une onde qui ressemble à un M**, lisible à 16 px comme à 512 px, en une seule encre,
sans dégradé.

Contraintes de forme : deux arches ou trois jambages, une seule épaisseur de trait, pas de fioriture,
et une version simplifiée pour 16 px si le dessin détaillé s’y perd. Les planches montrent le logo sur
trois fonds (craie, graphite, couleur du soleil), à 512, 128, 32 et 16 px, et dans une barre d’onglets
de navigateur simulée.

### Ce qui est attendu de l’agent

1. Des planches, pas une application : deux ou trois variantes de jaquette de mix, la mosaïque de
   playlist aux cinq cas, l’en-tête sans bandes, et trois tracés de logo. Captures sur les mêmes
   écrans, aux mêmes largeurs, avant et après.
2. Une recommandation par objet, en une phrase avec son prix.
3. Rien qui reste dans le code servi tant qu’Aurélien n’a pas choisi.
4. Une fois le choix fait : application, nettoyage de `bandFor` et des encres devenues inutiles,
   régénération des icônes, `DESIGN.md` réécrit, `sw.js` incrémenté, référence de géométrie
   régénérée et expliquée mesure par mesure.

## G8b : le bloc des titres aimés, sans les titres (9 décembre 2026, soir)

Le bloc de droite de la fiche artiste est gardé ; son contenu change. Aurélien ne veut pas lire la liste
dans l'en-tête : « je n'ai pas besoin que les titres soient cités », et les trois titres suivis d'un
« … » n'apportent rien.

Ce qui reste : **le nombre, et les pochettes**.

- « 15 titres likés » gagne en présence : c'est le chiffre qui porte le bloc, à la taille où il se lit
  d'un coup d'œil, cœur plein devant, et la ligne « titres likés › » sous lui si le lien vers la
  Bibliothèque filtrée devait disparaître avec les titres ;
- les **mini-pochettes** des albums, singles ou visuels des titres aimés restent (une à quatre, sans
  doublon, dans l'ordre des derniers aimés), posées sous le chiffre ;
- **aucun titre cité, aucun « … »** ;
- le bloc se recompose et se recentre sur la droite de l'en-tête : aujourd'hui il tient une colonne
  calée sur le bord droit des lignes de titres ; sans les titres, il n'a plus la même hauteur, et c'est
  cette composition qu'il faut refaire, pas seulement retirer deux lignes ;
- le cas zéro titre aimé garde sa règle (cœur vide, même hauteur, sans lien), et l'iPhone ne change pas.

Preuves attendues : captures avant et après sur Mac à 1 280, 1 440 et 1 920 px, avec un artiste à quinze
titres aimés et un à zéro, plus la géométrie de `docs/qa-reference.json` expliquée mesure par mesure.
Rien n'est appliqué tant qu'Aurélien n'a pas vu les images.
