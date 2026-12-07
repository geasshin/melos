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
