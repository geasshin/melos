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
