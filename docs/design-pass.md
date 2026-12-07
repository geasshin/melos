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
