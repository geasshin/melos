# L’icône noire sur noire en mode sombre

Constat d’Aurélien, 16 décembre 2026 : sur l’iPhone, quand l’écran d’accueil passe en sombre, l’icône de Melos devient noire sur noire. En mode clair, elle est juste (tuile verte `#1ed760`, barres noires, choix du 9 décembre, ROADMAP G7).

## Ce que fait iOS

- Depuis iOS 18, l’écran d’accueil fabrique lui-même une version sombre de toute icône qui n’en fournit pas. Le moteur d’icônes du système (IconServices) sépare le signe du fond, remplace le fond par du sombre et garde le signe ; quand il n’y arrive pas, il assombrit l’icône entière (relevé de Gui Rambo dans le code d’iOS 18, rapporté par [9to5Mac](https://9to5mac.com/2024/07/15/this-is-how-apple-is-modding-your-app-icons-in-ios-18s-dark-mode), essais sur simulateur de [Classmethod](https://dev.classmethod.jp/articles/about-dark-mode-app-icons-in-ios18)).
- Une web app ajoutée à l’écran d’accueil n’a qu’une image, celle que Safari a prise au moment de l’ajout. Aucun moyen documenté de lui donner une variante sombre : la question posée à Apple depuis 2024 reste sans réponse ([forum Apple](https://developer.apple.com/forums/thread/761615)) ; l’attribut `media` sur `apple-touch-icon` n’a pas d’effet ([Stack Overflow](https://stackoverflow.com/questions/78780916)) et le collecteur d’icônes de WebKit ne le lit pas (lecture de `LinkIconCollector.cpp` rapportée par [Spideryarn](https://github.com/spideryarn/reading2/blob/dev/docs/project/main-icon.md)) ; une règle `prefers-color-scheme` dans une icône SVG est ignorée ([WebKit 309949](https://bugs.webkit.org/show_bug.cgi?id=309949)) ; un fond transparent est rempli de noir ([WebKit 255596](https://bugs.webkit.org/show_bug.cgi?id=255596)).
- Le même défaut, noir sur noir, est signalé sur une autre web app en décembre 2026 ([magpie #9238](https://github.com/yetone/magpie/issues/9238)).

## La mesure faite ici

Le Mac porte le même moteur d’icônes. `scripts/icon_appearance.sh` fabrique un faux `.app` autour d’une icône et la fait dessiner par macOS en apparence claire puis sombre. Sur l’icône actuelle du Mac (`static/icons/icon-macos-1024.png`), le rendu sombre donne une tuile gris `27` et des barres gris `20` : contraste 1,1:1, le symptôme de l’iPhone. Le Mac est donc touché lui aussi, dès que ses icônes sont réglées en « Sombre » (Réglages Système › Apparence).

Deux corrections qui ne changeaient rien en mode clair ont été essayées, sans succès : retirer l’ombre de l’icône, et un grain de ±5 % sur le vert pour empêcher la séparation du signe. Dans les deux cas, le rendu sombre reste noir sur noir. Le moteur garde la clarté du signe et assombrit le fond : des barres noires restent noires, quel que soit le vert derrière. Aucune image unique à barres noires ne survit au mode sombre. La correction passe donc par la couleur, et la décision revient à Aurélien.

Choisir l’icône au moment de l’ajout, selon le mode du téléphone, ne règle rien : l’image prise reste la même ensuite, et un téléphone en mode automatique passe d’un mode à l’autre chaque jour.

## Les options

`planche.png` : chaque option en mode clair et en mode sombre, rendue par le moteur du système, en grand et à la taille réelle.

| Option | Mode clair | Mode sombre | Prix |
|---|---|---|---|
| Actuel | barres noires sur vert, 7,8:1 | noir sur noir, 1,1:1 | le défaut |
| A | barres blanches sur vert, 1,7:1 | barres blanches sur noir, 13:1 | en clair, le blanc sur vert vif est doux, les barres se lisent par leur forme |
| B | barres vertes sur tuile noire, 7,4:1 | identique, 7,1:1 | l’icône est sombre dans les deux modes ; le vert passe des fonds aux barres |
| C | barres noires cerclées de blanc sur vert, 9,8:1 | barres dessinées par leur seul liseré blanc | le plus proche de l’actuel en clair ; en sombre, des barres en contour, plus fines à la taille réelle |

Le contraste est mesuré au centre de la barre du milieu et sur la tuile au-dessus d’elle.

## Appliquer le choix

Une seule source : `BG` et `INK` de `scripts/make_icons.py` (pour C, un trait blanc ajouté à `sign`), puis `scripts/render_icons.js`, la version du service worker, et `scripts/icon_appearance.sh` sur la nouvelle icône du Mac pour vérifier le rendu sombre. À trancher en même temps : la marque de l’interface (`--logo` de `melos.css`, `Logo` de `ui.js`) suit-elle l’icône, ou garde-t-elle la tuile verte à barres noires ?

L’iPhone garde l’image prise à l’ajout : après la correction, supprimer l’icône de l’écran d’accueil et la rajouter depuis Safari.

## Option retenue : A

Choisie par Aurélien le 16 décembre 2026 au soir : barres blanches sur la tuile verte, partout. La tuile, la géométrie et les proportions ne changent pas. Le blanc est le blanc pur de la planche, `#FFFFFF`, sans adoucissement.

- Source : `INK` de `scripts/make_icons.py`, relié à `--logo-ink` de `static/css/melos.css` (la marque `.mark` de l’interface suit l’icône) ; puis `scripts/render_icons.js` pour les PNG, dont `icon-macos-1024.png` que `desktop/build.sh` embarque.
- `apparence-mac-option-a.png` : l’icône du Mac avant et après, rendue par le moteur d’icônes du système. Barres sur tuile : 8,2:1 → 1,7:1 en clair, 1,1:1 → 13,8:1 en sombre (centre de la barre du milieu contre la tuile au-dessus, rendu à 512 px).
- `marque-avant-apres.png` : la marque dans la barre latérale du Mac (1 440 px) et l’en-tête de l’iPhone (402 px). Seuls les pixels des barres changent ; la géométrie de l’app est identique (38 mesures, aucun écart).
- `tests/test_icon_ink.py` garde la règle : barres claires sur les huit PNG servis, dans les sources SVG et dans la marque.
