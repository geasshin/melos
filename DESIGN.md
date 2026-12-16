# DESIGN.md · Melos

**Direction définitive, arrêtée par Aurélien le 16 décembre 2026 : celle de l’application telle qu’elle est à cette date** (0.5.0), avec toutes les décisions prises depuis le 6 décembre (le motif à trois bandes retiré, le logo en M, les pochettes en mosaïque, etc.), et non la maquette d’origine de `docs/design/direction-a-bande.html`. Les deux autres directions restent en maquettes dans `docs/design/` pour mémoire ; elles ne sont plus des options. Ce fichier décrit ce qui est livré, jeton par jeton ; toute valeur vient de `static/css/melos.css`.

## L’idée

Un fond graphite froid, et des encres vives réservées à ce qui joue et aux mix que Melos compose : la jaquette d’un mix est un aplat franc avec un dessin de disques et de points, la pochette d’une playlist est faite de ses albums. La couleur ne décore pas, elle dit d’où vient ce qui joue. (Direction « Bande » du 6 décembre ; son motif à trois traits est retiré depuis G7.) Le reste reste sobre, comme Sylloge : capitales condensées pour les pages et les sections, police système pour tout ce qu’on lit en liste.

Scène d’usage qui a décidé le sombre : l’iPhone, le soir, souvent écran verrouillé, dans une main. Les pochettes portent l’image ; l’interface ne leur fait pas concurrence.

## Couleurs

| Jeton | Valeur | Rôle |
|---|---|---|
| `--bg` | `#0F1012` | fond graphite |
| `--bg-2` | `#131417` | barre latérale et barre de lecture (Mac) |
| `--surface` | `#17181B` | listes de réglages, cartes, survol de rangée |
| `--raised` | `#1F2024` | feuilles, boutons fantômes, champs actifs |
| `--raised-2` | `#27282D` | survol sur une surface élevée |
| `--line` / `--line-2` | `#2A2B30` / `#393A40` | filets, contours de boutons secondaires |
| `--line-3` | `#66666D` | filets et repères **porteurs de sens** : 3,34:1 sur `--bg`, seuil tenu là où le repère doit se voir (case à cocher, pastilles de légende) |
| `--ink` | `#F1F0EC` | texte principal, bouton principal (craie) |
| `--ink-2` | `#A6A7AE` | texte secondaire (contraste 7,7:1 sur le fond) |
| `--ink-3` | `#85868E` | onglets inactifs, indices |
| `--ink-inv` | `#111214` | texte sur craie et sur encre claire |

Les six encres : vermillon `#FF5B3A`, soleil `#FFC83D`, cobalt `#3E63FF`, menthe `#2FD69A`, fuchsia `#FF4DAE`, glacier `#7FD3FF`.

Rôles fixes, quelle que soit la collection : soleil = ce qui joue (rangée en cours, aléatoire et répétition actifs, badge de téléchargements) ; fuchsia = like ; menthe = nouveau et réussite ; vermillon adouci `#FF6A4D` = danger, et sa teinte de texte `#FF9A85` (`--danger-soft`) pour une phrase d’erreur ; glacier = focus clavier.

## Les encres, sans les bandes

Le motif des trois bandes a quitté l’application le 9 décembre 2026, décision d’Aurélien (G7). Les six
encres restent ; elles ne se posent plus en traits, et `tests/test_no_bands.py` empêche le motif de revenir.

- **Une collection reçoit ses encres de `bandFor()`** (`static/js/fmt.js`, le nom est resté) : l’encre
  principale vient de la teinte (mix, 0 à 359, fournie par le serveur) ou d’un hachage du nom (playlist,
  album) ; les deux autres sont décalées de deux et quatre rangs. Même nom, mêmes encres, d’un jour à l’autre.
- **Les mix d’un même jour ont chacun une encre différente** : le serveur décale la teinte d’un mix quand un
  mix précédent occupe déjà son encre (`mixes._day_hues`).
- **Jaquette d’un mix déjà fait** (quotidien, Nouveautés, En boucle, Découverte, dans cet ordre) : un aplat
  vif, le numéro et « Mix » (ou le nom du mix), tout le texte en blanc, et un dessin géométrique, `MixArt`
  (`ui.js`). L’aplat est le fond de jaquette de l’encre principale (`JACKET`, `fmt.js`) : l’encre foncée juste
  assez pour que le blanc tienne 3:1, le seuil du grand texte ; le soleil y devient orange vif. Composition :
  le texte tient le haut à gauche, les formes le bas et n’y montent jamais ; un grand disque (deuxième encre)
  dans un coin du bas, un anneau (troisième encre) accroché à son bord, de l’autre côté une trame de points
  blancs et un petit disque noir ; une jaquette numérotée ajoute un petit disque en haut à droite, une
  jaquette à nom non (son nom prend la largeur). Déterministe (graine : l’identifiant du mix). C’est le seul
  endroit où l’app est franchement pop ; il ne s’applique pas aux playlists d’Aurélien.
- **Texte d’une jaquette**, mesuré à sa largeur (`cqw`) : le numéro à 44 % de la largeur, « MIX » centré dessous
  à la même largeur que lui (29,1 %), un nom centré, à la taille où « NOUVEAUTÉS » remplit la jaquette (23,4 %). Pas de
  disque noir.
- **Logo** : l’égaliseur en M, cinq barres posées sur une ligne (hauts 18, 34, 52, 34, 18 sur 100), blanches
  (`#FFFFFF`) sur une tuile verte, `#1ed760`, le vert de Spotify (tuile choisie par Aurélien le 9 décembre
  2026 ; l’app est personnelle et locale, la ressemblance avec Spotify est assumée). Les barres étaient
  noires jusqu’au 16 décembre 2026 : en mode sombre, iOS et macOS assombrissent le fond de l’icône et
  gardent la clarté du signe, et le noir disparaissait. Aurélien a choisi le blanc (option A de
  `docs/design/icone-sombre/`), puis le même soir un blanc cassé `#F2F2F2`, le blanc pur lui paraissant trop vif, et la tuile passe à `#1DB954` (l’ancien vert de Spotify), le Dock de macOS éclaircissant `#1ed760` en menthe pâle : plus de 10:1 en sombre, un blanc doux sur le vert en clair (1,9:1), lu par la
  forme. Une seule source, `scripts/make_icons.py` : `BG` va avec `--logo` et `INK` avec `--logo-ink`
  dans `melos.css`. La marque de l’interface est `Logo` (`ui.js`),
  la tuile en petit. Barre latérale du Mac et en-tête de l’iPhone : la tuile puis le mot Melos ; sur le Mac,
  les deux flèches d’historique à droite, à la craie pleine quand elles servent.
- **Pochette d’une playlist** : la mosaïque de ses quatre premiers albums **ajoutés** (`playlists.playlist_json`,
  ordre d’ajout, la position ne départage qu’un ajout groupé : réordonner ne rebat pas la mosaïque). Quatre :
  deux sur deux ; trois : la quatrième case prend la surface ; deux : deux moitiés ; un : la pochette seule.
  Partout où la playlist s’affiche (barre latérale, bibliothèque, accueil, feuille d’ajout, panneau, en-tête),
  par `Artwork`. Une image choisie à la main l’emporte.
- **Pochette de remplacement** (aucune image) : l’encre principale mêlée à 46 % à la surface (`color-mix`
  en oklab), l’initiale en craie ; au moins 4,7:1 sur les six encres.
- **Le trait de progression du lecteur** prend encore l’encre principale du contexte en cours.

## Typographie

| Usage | Police | Taille |
|---|---|---|
| Titre de page | Sofia Sans Extra Condensed 800, capitales | 40 px iPhone, 56 px Mac |
| Titre de collection (album, playlist, artiste) | idem | `clamp(34px, 10vw, 64px)`, 88 px max sur Mac |
| Titre de section | idem, 0,025 em d’approche | 21 px, 24 px sur Mac |
| Numéro de mix | idem 900 | 44 à 84 px |
| Nombre de titres likés (fiche artiste) | idem 800 | 44 px iPhone ; `clamp(56px, 4.4vw, 72px)` sur Mac, sous le titre de collection |
| Libellés de contexte (« Depuis », « Mix ») | idem 800, 0,06 à 0,1 em | 12 à 16 px |
| Titres de morceaux | police système (SF Pro) 600 | 15 px, 14,5 px sur Mac |
| Texte secondaire | police système 400 | 13 px |
| Méta, indices | police système | 12 px |
| Durées et temps | chiffres tabulaires (`font-variant-numeric: tabular-nums`) | |

Sofia Sans Extra Condensed est auto-hébergée (`static/fonts/`, sous-ensembles latin et latin-ext, licence OFL). Les champs de saisie restent à 16 px pour qu’iOS ne zoome pas.

## Espacements, rayons, mouvement

- Espacements : 2, 4, 6, 8, 10, 12, 16, 20, 24, 32, 40, 48, 64 px (`--s-1` à `--s-13`). Gouttière : 16 px sur iPhone, 12 px sous 360 px, 32 px sur Mac.
- Rayons : 4 (petites pochettes), 6 (pochettes de rangée), 10 (cartes, jaquettes), 14 (mini-lecteur), 20 (feuilles), pilule.
- Mouvement : 120, 180 et 280 ms, courbe `cubic-bezier(.2, .8, .2, 1)`. Pression : échelle 0,97 sur les boutons, 0,92 sur les boutons ronds. Tout est neutralisé en mouvement réduit.

## Coque

- **Le cœur est l’icône de la Bibliothèque** (G8, décision du 9 décembre 2026) : la Bibliothèque est la liste de ce qu’on aime, le même cœur aime un titre, un album, un artiste et la désigne dans la navigation ; le nom « Bibliothèque » reste. Onglet de l’iPhone et entrée de la barre latérale : cœur au trait au repos, cœur plein quand la Bibliothèque ou une de ses pages (album, artiste) est ouverte, dans l’encre des autres entrées de la navigation, jamais en `--like` : la couleur reste réservée à ce qui est aimé. Les boutons qui mènent à la Bibliothèque portent le cœur au trait. L’ancien pictogramme à trois traits est retiré (`tests/test_library_heart.py`).
- **iPhone (moins de 900 px)** : quatre onglets en bas (Accueil, Recherche, Bibliothèque, Créer), mini-lecteur flottant au-dessus (60 px, coins de 14 px, trait de progression de 3 px, la partie écoutée dans l’encre du contexte), contenu qui s’estompe sous les deux. Le lecteur plein écran monte du bas et se ferme en glissant vers le bas. Les toasts arrivent en haut, sous la barre d’état. Les zones sûres sont respectées (`viewport-fit=cover`).
- **Mac (900 px et plus)** : barre latérale de 248 px (navigation, playlists, téléchargements, réglages), contenu au centre, barre de lecture de 84 px en bas (morceau, commandes et progression, contexte, file, volume). Les feuilles deviennent des fenêtres centrées.
- **Navigation de page, une forme par appareil, jamais deux.** Sur Mac, deux flèches compactes (28 px, rayon `--r-sm`, encre `--ink-2`, éteintes à 35 % d’opacité) à droite du mot Melos dans la barre latérale, qui ne défile pas ; raccourcis ⌘[ et ⌘]. Sur iPhone, un seul bouton retour rond (36 px) en haut à gauche des pages de détail, jamais sur Accueil, Recherche ni Bibliothèque ; sa barre reste collée en haut, transparente au repos, floutée avec un filet `--line` dès qu’on défile, et le titre de la page s’y loge en condensé capitales quand il passe dessous. Pas de flèche « suivant » ni de loupe sur iPhone : les onglets et le geste natif s’en chargent. Aucune vue ne dessine son propre bouton retour.

## Composants et états

- **Rangée de morceau** : pochette 48 px (40 sur Mac), titre, artiste (et album sur iPhone), durée, menu ⋯. Sur Mac, une colonne album cliquable. En lecture : titre en soleil, numéro remplacé par un égaliseur animé. Appui = lecture dans le contexte de la liste ; appui long ou clic droit = menu.
- **Résultat du catalogue** : pochette, titre, artistes et album, étiquettes (Officiel pour la piste du label, Clip, Vidéo, et en rouge Live, Remix, Reprise…), durée. Deux gestes seulement (règle des deux effets) : l’appui ou le triangle écoute, le cœur garde ; aucune flèche de téléchargement. Le meilleur résultat est une carte avec son bouton « Écouter » et la raison du choix.
- **Image d’une collection** (playlist, mix d’artistes) : la même sur la carte et sur la page (`Artwork`, `ui.js`). L’image choisie à la main d’abord ; sinon les photos des artistes, en une à quatre cases (deux côte à côte ; trois : la première tient la moitié gauche) ; sinon quatre pochettes en mosaïque ; sinon la première pochette, ou la bande au nom. Une mosaïque ne descend pas sous 40 px : la vignette d’une feuille garde l’image choisie ou la première pochette.
- **En-tête de collection** : sur iPhone, un seul axe pour l’album, l’artiste, la playlist, le mix du jour, le mix d’artistes et le radar (image, titre, détails, puis aléatoire, play, ⋯ sur trois cases). Titre et ligne de détails s’équilibrent sur leurs lignes (`text-wrap: balance`) : pas de mot seul en bas. Aucun surtitre au-dessus du titre (« Mix du jour », « Playlist »…), sur aucune page : décision du 9 décembre 2026 (G5), gardée par `tests/test_header_surtitle.py`.
- **Bilan d’une période** (dormant depuis H6 : `docs/wrapped/recap.js`, `month.js`, `bilan.css`, aucun écran ne l’affiche) : une colonne de cartes ; l’année et le mois partagent leurs cartes. Le mois remplace la courbe des mois par celle des jours et le « titre de l’année » par un classement de cinq. Une courbe qui ouvre une période (les mois du bilan) a des barres-boutons dont la zone d’appui couvre toute la hauteur, même vide. Les flèches de période partagent la ligne du titre.
- **Résultat dans les paroles** (recherche) : la rangée de morceau, avec une troisième ligne, le vers entre guillemets en `--ink-2`, deux lignes au plus (`text-wrap: pretty`), la phrase cherchée en craie `--ink` et graisse 600, sans fond. Un vers long perd son début (« … ») pour que la phrase reste visible. La section vient sous les titres de la bibliothèque, avant le catalogue, et ne s’affiche que si elle apporte un titre absent au-dessus.
- **Historique de la recherche** : avant toute saisie seulement, une section « Récents » à la place des résultats : les artistes en ronds (la rangée du catalogue, photo de 92 px), puis les requêtes en lignes de 48 px, horloge `--ink-3`, texte `--ink` en police système 500, croix `--ink-3` qui la retire. Sur Mac, la ligne prend le survol arrondi des résultats du catalogue. Rien ne s’affiche quand l’historique est vide, et la section disparaît à la première lettre.
- **Réordonner** (file d’attente) : une poignée en bout de ligne, après la croix ; elle seule porte le geste (`touch-action: none`), la ligne tenue passe au-dessus (`--raised`, `--shadow-float`), les autres glissent d’un cran en `--d-base`. Les flèches du clavier la déplacent d’un cran. Un geste commencé sur une poignée ne ferme jamais la feuille qui la contient.
- **Reprendre** (accueil, 10 décembre 2026) : une seule rangée de cartes ordinaires (`.tile`, pochette carrée, nom, sous-titre d’une ligne), titres, albums, playlists et mix personnels mêlés du plus récent au plus ancien. Le type se lit sous le sous-titre, en condensé 800 de 11 px en capitales, `--ink-3`, à la même place que « Nouveau » sur une carte du Radar : « Titre », « Album », « Playlist », « Mix ». Le sous-titre tient sur une ligne pour que le type tombe à la même hauteur sous chaque carte. Un titre en cours se dit par la couleur de son nom (`--active`), comme une ligne.
- **La place du panneau fermé** (Mac, 1 100 px et plus, H4b) : pendant qu’on glisse une carte, quand le pointeur approche du bord droit (la largeur du panneau plus 160 px), la place du panneau apparaît avec son fond, son filet et le pointillé `--line-2` de l’accueil d’une carte ; une étiquette au milieu, « Déposer pour ouvrir ici », en `--ink-2` puis `--ink` au survol, où le filet passe en `--focus`. Plus loin du bord, rien ne s’allume.
- **Une page dans le panneau** (Mac, 1 100 px et plus) : un album, une playlist, un mix du jour ou un mix personnel s’ouvrent à droite pendant que la page du centre reste où elle est. Clic droit sur une carte ou une ligne de la barre latérale : « Ouvrir dans le panneau » ou « Ouvrir la page » ; l’en-tête de la page ouvre son propre ⋯, qui porte « Ouvrir dans le panneau » ; ⌥-clic et ⌥-Entrée sur le lien l’ouvrent directement. En-tête compact (image de 112 px, nom sur deux lignes au plus, détails sur une ligne, lecture, « Ouvrir la page » quand le centre ne montre pas déjà cette page), puis la liste des titres sans colonne album. Le panneau garde sa page en changeant de page au centre et au rechargement ; entre 900 et 1 099 px, la page s’ouvre au centre comme avant. Le clic droit sur une ligne de titre reste à la ligne, y compris sur son nom d’album : le menu du titre l’emporte, l’album passe dans le panneau par ⌥-clic sur ce nom.
- **Glisser un titre vers le panneau** : seulement quand une playlist modifiable y est ouverte, et seulement depuis une ligne de titre de la bibliothèque (`TrackRow`) ; ailleurs, rien ne se glisse (ni curseur, ni image fantôme). Pendant le geste, une étiquette au nom du titre suit le pointeur, une zone pointillée « Déposer pour ajouter » apparaît en bas du panneau, et le bord du panneau s’allume en `--focus` quand le pointeur le survole. Au lâcher : le toast d’ajout ordinaire, la liste défile jusqu’au titre et sa ligne s’allume 1,6 s en `--raised-2`. Un album dans le panneau ne propose aucun geste plutôt qu’un refus affiché. Repli clavier, dans le menu ⋯ du titre : « Ajouter à « Nom de la playlist » », qui nomme la destination au lieu de dire « la playlist ouverte ».
- **Aimer un artiste** (C7, décision du 9 décembre 2026) : un cœur dans la rangée de l’en-tête de la fiche, le même bouton que le cœur d’un album (`.icon-btn.heart`, 44 px, `--like` quand il est plein). Sur Mac, il vient après lecture et aléatoire, avant le ⋯ ; sur iPhone il prend la case de gauche, devant le play. Un appui l’allume ou l’éteint, sans feuille ni message. Aimer met l’artiste dans la bibliothèque et sous le Radar ; il n’y a plus de cloche ni de bouton « Suivre ». Dans Bibliothèque › Artistes, une seule grille : un artiste aimé porte un petit cœur `--like` devant son compte de titres (« Aucun titre » s’il n’en a pas encore), les autres n’ont rien. Pas de section à part, parce qu’un artiste aimé avec des titres serait sinon rangé deux fois ou coupé de ses voisins alphabétiques.
- **En-tête de la fiche artiste sur Mac** (G8, décision du 9 décembre 2026) : la construction des en-têtes reste (image, puis nom et commandes), la photo passe de 232 à 272 px, la hauteur de la jaquette d’un mix (269 px) ; le nom garde la taille de tous les titres de collection. L’album, la playlist et le mix ne changent pas. Mesure à 1 920 px : l’en-tête occupait 813 × 232 px (51 % de la page) et laisse place à 1 584 × 272 px (98 %) ; un mix occupe 684 × 269 px.
- **Titres likés d’un artiste** (G8) : un bloc de l’en-tête, sans fond, sans cadre, sans surtitre. Le cœur `--like` et le nombre en condensé 800, puis « titres likés » avec un chevron `--ink-3`, puis les trois titres les plus écoutés en `--ink-2` séparés par « · » (deux lignes au plus, « … » s’il y en a d’autres). Tout le bloc mène à la liste des titres likés de l’artiste (la Bibliothèque filtrée sur lui) ; au survol, le chevron avance de 4 px et les titres passent en `--ink`. À zéro, le bloc reste : cœur au trait `--ink-3`, « 0 » en `--ink-2`, « titre liké », ni titres ni lien. Sur Mac, il occupe une troisième colonne de l’en-tête, calé sur le bord droit des lignes de titres, avec deux lignes partagées avec le nom : le chiffre se pose sur la ligne de base du nom, le libellé et les titres sont centrés sur la rangée de commandes (56 px), précédés des pochettes des titres likés (48 px, une à trois, sans doublon, empilées avec un recouvrement de 16 px et un liseré du fond ; jamais une pochette de remplacement). Quand la page centrale fait moins de 980 px (fenêtre réduite, panneau ouvert), le bloc passe sous les commandes, à côté de la photo, plutôt que d’écraser le nom. Sur iPhone, la fiche ne change pas : le bloc se pose sous la rangée de commandes, centré sur l’axe de la photo, chiffre à gauche du libellé, sans pochettes. Parcours de preuve : `scripts/qa_flow_artist_header.js`.
- **Filtrer une longue liste** (discographie) : des puces de type à gauche (« Tout » d’abord, seulement les types présents, aucune puce s’il n’y en a qu’un), le tri à droite sur la même ligne ; sur iPhone les puces défilent, le tri ne passe jamais à la ligne.
- **Titre du catalogue absent de la bibliothèque** (recherche, page d’un mix) : deux gestes, toucher écoute, le cœur garde ; l’anneau de téléchargement se pose sur la pochette. L’album n’apparaît sous le titre que s’il dit autre chose que lui. Dans un mix (D11), la ligne a la forme d’un titre de la bibliothèque, même hauteur et mêmes colonnes ; depuis le 10 décembre 2026, son cœur se pose à la place du cœur, avant la durée, et la case du ⋯ reste vide, tandis qu’un titre de la bibliothèque du même mix garde une case vide à la place du cœur. Sur Mac, la colonne album ne répète jamais le titre : quand l’album porte le même nom, la ligne n’a pas de colonne album et son titre en prend la largeur, plutôt qu’une case vide qui se lirait comme une donnée manquante.
- **Ligne de titre, une seule grammaire** (10 décembre 2026, audit du 9) : la page d’album est la référence. De gauche à droite : index (ou pochette), titre et sous-titre, puis la place du cœur, la durée, le ⋯. Le sous-titre est l’artiste pour un titre possédé et « Absent de ta bibliothèque » pour un titre du catalogue qu’on n’a pas (« En téléchargement » pendant le téléchargement, l’anneau à la place du cœur). Une case qui remplace un bouton prend sa taille exacte (40 px) : une ligne a la même hauteur et ses colonnes la même place, possédée ou non (iPhone : 60 px, cœur 264-304, durée 308-342, ⋯ 346-386 sur 402). La fiche catalogue (`#/disque`) et l’album du panneau du Mac suivent ce dessin ; le panneau réutilise la ligne de la page d’album (`AlbumRow`, `ui.js`). Les listes sans geste de cœur (Bibliothèque, playlist, recherche…) gardent durée et ⋯ seulement, dans le même ordre. Gardé par `tests/test_row_grammar.py`.
- **Titre de page et ses boutons** (10 décembre 2026) : un titre de page ne se coupe jamais au milieu d’un mot pour laisser la place à un bouton ; s’il ne tient pas à côté (« Téléchargements » et « Effacer les terminés » sur iPhone), le bouton passe à la ligne sous le titre, à la même taille. Les onglets de la Bibliothèque offrent 44 px au doigt : boutons de 38 px dans une pilule de 44, zone invisible de chaque onglet sur toute la hauteur de la pilule, dessin inchangé.
- **Boutons** : principal (craie, texte sombre), secondaire (contour), fantôme (surface élevée), danger (contour vermillon). 40 px de haut, 32 en petit, 48 en grand ; au doigt, une zone invisible porte toute commande à 44 × 44 px sans changer son dessin (`tests/test_touch_targets.py`). Désactivé : opacité 0,45.
- **Feuilles** : confirmations, formulaires d’un champ, choix d’une playlist. Échap ferme ; le focus revient au déclencheur. Un menu ⋯ n’est plus une feuille.
- **Menu ⋯ ancré** (H7, 9 décembre 2026) : collé à son bouton, centré sur lui, en dessous s’il y a la place et sinon au-dessus, à 6 px du bouton ; décalé contre une marge de 8 px quand le bouton touche un bord. Pas de voile, la page reste vivante, le morceau continue. `--raised`, rayon `--r-lg`, filet `--line`, `--shadow-pop`, apparition `--d-fast` depuis le côté du bouton. 44 px par entrée au doigt, 34 à la souris, icône de 20 px ; ni en-tête ni titre, la ligne qui l’a ouvert s’allume (`--surface`). Trop haut pour la place, il défile dans sa boîte. Se ferme au clic ailleurs (ce clic ne fait rien d’autre), à Échap (le focus revient au ⋯), au défilement. Au clavier : Entrée ouvre sur la première entrée, flèches, Début, Fin, Tab boucle. Le clic droit ouvre le même menu à partir du pointeur, comme un menu du Mac : ligne de titre, ligne de la file, en-tête de page, barre de lecture, mini-lecteur ; ailleurs il ne fait rien, et seul un champ de saisie garde le menu du système. Tout ⋯ porte `aria-haspopup="menu"`. Sur iPhone aussi (mesure dans `docs/design-pass.md`).
- **Ordre d’un menu ⋯** (décision D8) : écouter (lecture aléatoire, lire ensuite, ajouter à la file d’attente, ajouter à une playlist), garder (mettre sur l’iPhone, retirer de l’iPhone), aller ailleurs (l’artiste, l’album, les paroles, le panneau), modifier (corriger, pochette, renommer, réordonner, liker, fusionner), exporter, puis **l’action destructive seule, en dernier, derrière un trait**. Un trait sépare quatre familles : écouter et garder, aller ailleurs, modifier et exporter, la suppression. Un groupe vide disparaît, et son trait avec lui. Chaque entrée déclare son groupe ; le menu les range dans cet ordre quel que soit l’ordre écrit par la vue (`static/js/menu-order.js`, appelé par `sheets.js`). Un menu de choix (« Créer », les périodes de l’historique) ne déclare aucun groupe et garde son ordre écrit.
- **États vides** : un titre condensé, une phrase qui dit quoi faire, les actions. Jamais d’écran vide sans issue.
- **Erreurs** : bandeau sur surface avec icône, message du serveur en français, « Réessayer ». Mac injoignable : bandeau persistant en haut de page.
- **Toast qui attend un geste** (travail interrompu par un redémarrage) : le toast ordinaire (craie, texte `--ink`), une phrase qui dit ce qui s’est arrêté, l’action soulignée (« Relancer ») puis une croix à 0,72 d’opacité ; les deux gardent 44 px de cible sans épaissir le toast (55 px). Il ne part qu’au geste, n’est jamais chassé par les toasts ordinaires, et ne sert qu’à ce qui attend une réponse. Pendant le travail, il dit l’avancement avec sa seule croix, puis le résultat, qui part seul après 6 s.
- **Chargement** : l’anneau indéterminé (`Ring`) et une phrase (« Le Mac interroge le catalogue… »).
- **Progression d’un téléchargement** : anneau soleil autour de la pochette ou à droite de la rangée, puis lecture automatique.
- **Musique sur l’iPhone** (hors ligne, iPhone, iPad et Android seulement) : le geste s’appelle « Mettre sur l’iPhone » (« Retirer de l’iPhone » pour défaire), icône téléphone, dans le ⋯ d’une collection et le menu d’un titre ; le libellé suit l’appareil. Une collection gardée porte la même icône au bout de sa ligne de détails, en `--ink-2`, avec « 3/4 » tant qu’elle n’y est pas entière. L’écran « Sur cet iPhone » reprend la colonne et les listes des réglages : la place prise et la place accordée (la jauge `.meter` de Réglages › Musique, partie gardée en soleil), le transfert en cours avec Pause ou Reprendre, une ligne par collection (pochette de 40 px, nom, taille, corbeille). **Aucun texte de consigne** : pas de paragraphe sur le hors ligne, Safari ni la veille du Mac (D7).
- **Transfert arrêté** (décision D7) : quand un transfert vers l’appareil s’arrête sans qu’on l’ait demandé, l’écran « Sur cet iPhone » et la marque de la collection le disent au moment où ça arrive, d’une ligne d’état : « Transfert interrompu · 12 titres restants », un bouton « Reprendre », la jauge éteinte. La même phrase sert aux trois causes (le Mac ne répond plus, l’app a été suspendue par l’iPhone, un titre n’est pas venu), sans en nommer aucune. La marque d’une collection passe alors à l’icône d’alerte en `--danger-soft` avec ses « 3/4 ». Le Mac revenu, le transfert repart seul et l’état disparaît ; « Reprendre » rejoue les titres manquants et relance un flux muet. Un titre arrivé plus tard efface son échec. Le transfert vers l’iPhone n’apparaît jamais dans l’écran Téléchargements, qui suit ce que le Mac va chercher.
- **Sans le Mac** : si de la musique est sur l’iPhone, le bandeau perd sa couleur d’erreur (icône téléphone, « La musique sur l’iPhone se joue quand même », lien « Voir ») ; un titre absent est grisé comme un titre indisponible, sans texte ; une page qui n’est pas sur l’appareil n’affiche que son état vide, titre seul : « Pas sur l’iPhone ».

## Ce qui est interdit dans ce système

- Une couleur hors des jetons ; une encre pour décorer un élément qui n’identifie rien.
- Le motif des trois bandes, sous quelque forme que ce soit (trait, puce, chargement, en-tête).
- Une ombre décorative ; un dégradé sur du texte ; un verre dépoli décoratif.
- Un état de survol non protégé par `(hover: hover) and (pointer: fine)`.
- **Un sous-texte qui explique le mécanisme sur un écran de contenu** (accueil, listes, lecteur,
  feuilles) : un libellé oriente. **La règle s’arrête aux Réglages**, tranché par Aurélien le
  10 décembre 2026 : là, décrire ce que le réglage fait et à quelles conditions est permis, parce
  qu’une préférence ne se devine pas au geste. Les deux critères qui restent valables partout : on
  dit ce que ça change pour lui, jamais comment le moteur décide en interne, et une garantie qui pèse
  sur sa décision (« ta musique importée reste ») s’écrit.

## Les trois directions

Les trois maquettes, avec principes, palette et deux écrans d’iPhone chacune : `docs/design/direction-a-bande.html` (retenue), `direction-b-label.html`, `direction-c-ligne.html`, et leurs captures PNG. Pourquoi A : le sombre sert la scène réelle (iPhone le soir, écran verrouillé), la bande s’étend à tous les composants sans métaphore à tenir, et la parenté avec Sylloge reste lisible. B (Label, le vinyle) tombe dans la métaphore la plus attendue et coûte de la place avec ses ronds ; C (Ligne, le plan de métro) éblouit dans le noir et risque le costume.

Changer de direction plus tard ne demande pas de tout refaire : couleurs, polices, rayons et bandes passent par les jetons de `melos.css` et par `bandFor()`. Un passage à C toucherait surtout les jetons (fond clair) et la jaquette des mix ; un passage à B, la jaquette et la pochette du lecteur.
