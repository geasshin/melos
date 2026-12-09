# Référence de géométrie

Une capture dit « ça a l’air bon ». Une référence dit « voilà ce qui a changé depuis hier ».

`scripts/qa_reference.js` mesure vingt routes à deux tailles et rend un JSON ; `scripts/qa_compare.py`
compare une capture à la référence et nomme les écarts. Aucune image n’est produite : la référence
(`docs/qa-reference.json`) se lit en diff, route par route, taille par taille.

`scripts/qa_capture.js` reste le banc des captures : PNG des treize routes, débordements, erreurs
JavaScript. Les deux se complètent ; aucun ne remplace l’autre.

## Le banc

Le serveur et la bibliothèque de QA, dans des dossiers jetables :

```sh
.venv/bin/python scripts/qa_library.py <scratch>/import          # 32 titres fictifs, 8 albums
.venv/bin/python -m melos --port 8793 --data-dir <scratch>/data --music-dir <scratch>/music
curl -s -X POST http://127.0.0.1:8793/api/library/import \
  -H 'Content-Type: application/json' -d '{"path":"<scratch>/import"}'
```

La référence est liée à cette bibliothèque : les routes `/album/5` (Après minuit) et `/artiste/1`
(Brume Électrique) désignent ces identifiants. Une autre bibliothèque, et ce sont d’autres pages.

## Enregistrer

```sh
playwright-cli -s=qa-ref open about:blank
playwright-cli -s=qa-ref run-code --filename=scripts/qa_reference.js > <scratch>/capture.txt
.venv/bin/python scripts/qa_compare.py --record docs/qa-reference.json <scratch>/capture.txt
```

`qa_compare.py` accepte la sortie brute de `playwright-cli` : il reconnaît l’en-tête `### Result`
et décode la valeur retournée, sans qu’on ait à la découper.

## Comparer

```sh
playwright-cli -s=qa-ref run-code --filename=scripts/qa_reference.js > <scratch>/capture.txt
.venv/bin/python scripts/qa_compare.py docs/qa-reference.json <scratch>/capture.txt
```

Sortie 0 : aucune mesure ne bouge. Sortie 1 : au moins un écart, chacun nommant route, taille,
élément et les deux valeurs. Sortie 2 : capture illisible ou référence absente.

```
/                      390x844   boîte .mixes y             104 → 144  (+40.0 px)
/telechargements       390x844   boutons                    « Chercher un titre » → disparu
```

**Le seuil.** Un déplacement ou une taille sous 2 px ne compte pas (`TOLERANCE_PX` en tête de
`qa_compare.py`, réglable par `--tolerance`). Un écart de 1 px est du bruit d’arrondi ; 40 px sont
une régression. Les comptages et les listes de textes sont comparés exactement : un bouton retiré
est un écart même s’il ne déplace rien.

## Ce qui est mesuré

| Mesure | Détail |
|---|---|
| `scroll` | `innerWidth`, `innerHeight`, `scrollWidth`, `scrollHeight`, position de défilement (toujours 0) |
| `boxes` | rectangle `[x, y, largeur, hauteur]` du premier élément de 18 sélecteurs structurants : `.app`, `.sidebar`, `.tabbar`, `.main`, `.view`, `.topbar`, `.page-title`, `.hero`, `.section`, `.section-head`, `.grid`, `.tracks`, `.trow`, `.list`, `.rail`, `.mixes`, `.mini`, `footer.bar` |
| `counts` | nombre d’éléments de 10 sélecteurs (sections, tuiles, lignes, cartes de mix, boutons d’icône…) |
| `rows` | lignes de titre au total, lignes dans le premier écran, hauteur d’une ligne |
| `titles` | textes des titres de page et de section |
| `actions` | textes des boutons d’action (`a.btn`, `button.btn`) |
| `labels` | libellés d’accessibilité des boutons d’action, hors menus « Options pour … » de chaque ligne |

Tout est arrondi à 0,1 px. Les tailles sont 402 × 874 (iPhone 17 déclaré, `isMobile`, x2 ; 390 × 844 jusqu’au 7 décembre) et
1440 × 900 (bureau), comme dans `qa_capture.js`.

Un sélecteur absent vaut `null`, et son apparition ou sa disparition est un écart : c’est ainsi
qu’un bloc retiré se voit.

**Le seul champ exclu du diff est `meta.captured_at`**, l’heure de la capture. `meta.base` est
signalé en note si le port diffère (la géométrie ne dépend pas du port), pas compté comme écart.

## Pourquoi deux captures se ressemblent

- Chaque route est chargée par un rechargement complet (`?dev&r=<n>`, service worker désactivé) :
  aucune vue ne contamine la suivante, aucun cache d’état ne s’installe.
- La mesure attend `document.readyState === 'complete'`, la disparition du `.loader`, `fonts.ready`,
  le chargement des images (4 s de garde) et `document.getAnimations().finish()` : l’entrée de vue
  (`translateY(4px)`) ne peut pas être mesurée en plein vol.
- Le défilement est remis à 0 avant de mesurer.

Mesuré le 7 décembre 2026 : trois captures successives, dont une après fermeture et réouverture du
navigateur, donnent `Aucun écart : 40 mesures identiques (tolérance 2 px)`. Si un champ se met à
bouger, c’est une mesure à corriger (ou à exclure explicitement ici), pas une référence à réécrire.

## Prouver que le comparateur mord

`MUTATE`, en tête de `qa_reference.js`, est vide en temps normal. On y met une chaîne JavaScript
appliquée à chaque page après stabilisation et avant la mesure, puis on relance la capture. Les deux
mutations d’essai, vérifiées le 7 décembre 2026 :

```js
// Décaler un bloc de 40 px
'document.querySelectorAll(".mixes").forEach((m) => { m.style.position = "relative"; m.style.top = "40px"; });'
// Retirer un bouton d’action
'document.querySelectorAll("a.btn, button.btn").forEach((b) => { if (b.textContent.trim() === "Chercher un titre") b.remove(); });'
```

Résultats obtenus, comparateur en sortie 1 :

```
/                      390x844   boîte .mixes y             104 → 144  (+40.0 px)
/                      1440x900  boîte .mixes y             112 → 152  (+40.0 px)
2 écarts sur 40 mesures (2 mesures touchées).
```

```
/telechargements       390x844   boîte .main hauteur        442.3 → 402.3  (-40.0 px)
/telechargements       390x844   boîte .view hauteur        310.3 → 270.3  (-40.0 px)
/telechargements       390x844   boutons                    « Chercher un titre » → disparu
/telechargements       1440x900  boîte .main hauteur        478 → 438  (-40.0 px)
/telechargements       1440x900  boîte .view hauteur        322 → 282  (-40.0 px)
/telechargements       1440x900  boutons                    « Chercher un titre » → disparu
6 écarts sur 40 mesures (2 mesures touchées).
```

`MUTATE` remis à vide, la capture suivante repasse en sortie 0.

Note de terrain : décaler `.mixes` par `margin-top: 40px` ne déplace que de 28 px, parce que la marge
fusionne avec celle du titre de section. C’est pour ça que la preuve utilise `position: relative`.

## Enregistrer une nouvelle référence

Une référence suit le code, elle ne le précède pas : si on la réécrit après chaque changement, elle
ne peut plus signaler aucune régression. Le geste est donc en deux temps, et il se dit :

1. comparer d’abord (`qa_compare.py`, sans `--record`) et lire chaque écart ;
2. si les écarts sont voulus (un déplacement décidé, un bloc ajouté), réécrire avec `--force`, et
   écrire dans le commit ce qui a changé et pourquoi.

`--record` refuse d’écraser une référence existante sans `--force`, précisément pour que
l’écrasement soit un choix et pas un réflexe. Un écart accepté sans un mot dans le commit est un
trou dans le banc.

## Ce qui n’est pas couvert

- **Les animations** : elles sont terminées avant la mesure. Une animation cassée, un enchaînement
  trop lent ou un état intermédiaire ne se voient pas ici ; `scripts/qa_flow_*.js` et les captures
  restent les outils de ce terrain.
- **Les contenus asynchrones lents** : la mesure attend le chargeur au plus 15 s et les images 4 s.
  Un serveur qui répond au delà mesurera un écran vide, et le diff le dira, mais sans dire pourquoi.
- **Les états d’interaction** : rien n’est joué, aucune feuille ni panneau n’est ouvert, le lecteur
  est vide. Mini-lecteur, barre de lecture, file d’attente, recherche, Spotify, Deezer ne sont pas
  dans la référence.
- **Le défilement** : seule la position 0 est mesurée. Le bas d’une longue page n’est vu qu’à travers
  `scrollHeight` et les comptages.
- **Les pixels** : couleurs, typographie, images, ombres, arrondis ne sont pas mesurés. Une palette
  qui change sans déplacer une boîte passe inaperçue ; c’est le rôle des captures.
- **Le réseau** : les routes retenues ne font aucun appel à YouTube Music, Deezer ou Spotify. La
  référence se capture hors ligne, sur la bibliothèque fictive.

## Le dossier de données fait partie de l’instrument

`/sauvegarde` affiche le chemin du dossier de données. Deux captures prises avec des dossiers de noms
différents (`qa-ref-8793` contre `qa-ml`) donnent donc cinq écarts sur cette route, tous de 18,2 px : le
chemin plus court déplace la section d’une ligne. Ce n’est pas une régression. Pour comparer, relance le
serveur avec exactement le dossier de la référence ; sinon, enregistre une référence qui va avec ton dossier.

## L’état du lecteur fait partie de l’instrument aussi

`.mini` (le mini-lecteur) apparaît dès qu’un morceau est en cours, et il pousse toute la page de 12 px :
une capture avec un morceau en lecture contre une référence prise à l’arrêt donne 358 écarts sur 40 mesures.
Avant chaque capture de référence, vide le lecteur :

    curl -X PUT localhost:8793/api/player -H 'Content-Type: application/json' \
      -d '{"queue":[],"index":0,"position":0,"playing":false}'

Et vérifie ensuite `curl -s localhost:8793/api/player` : `"queue":[]`.

## La date est figée au 12 juin

Certaines pages changent selon le mois : « Ton année » n’existe qu’en décembre. Une référence capturée en
décembre cesserait donc d’être juste en janvier, sans qu’aucun code n’ait bougé. `scripts/qa_reference.js`
remplace `Date` par le 12 juin 2026 dans chaque page ; garde ce bloc quand tu copies le script ailleurs.

## Le mix du jour change à minuit, côté serveur

La date figée du navigateur ne touche pas le serveur : le mix du jour (`/mix/1`) se recalcule chaque jour
avec une autre sélection. Le lendemain d’un enregistrement, la comparaison signale `/mix/1` aux deux tailles
(nombre de lignes, hauteurs de `.tracks`, `.view`, `.main`), sans qu’aucun code n’ait bougé : le
8 décembre à 0 h 07, 32 lignes sont devenues 27. Pour trancher, remesure sans tes modifications
(`git stash -u`, mesure, `git stash pop`) : si les mêmes écarts reviennent, ils viennent du jour, et la
référence se réenregistre avec `--record --force`.

## Le navigateur aussi

La référence se capture dans le navigateur par défaut de `playwright-cli` (Chromium), ouvert par
`playwright-cli -s=<s> open about:blank` sans `--browser`. Une session ouverte en `--browser webkit`
dessine une barre de défilement de 12 px : toute page plus haute que la fenêtre perd 12 px de largeur
(`.app`, `.main`, `.view`, `footer.bar`, 1 440 → 1 428) et la comparaison signale près de 80 écarts
sans qu’aucun code n’ait bougé (mesuré le 9 décembre 2026, lot `r5`). WebKit y ajoute en console
l’interruption de `PUT /api/player` au `pagehide` de chaque rechargement. Les captures d’écran à lire
(`qa_capture.js`) se font en WebKit ; la référence de géométrie, en Chromium.

Réenregistrée le 9 décembre 2026 (lot `r5`) : les seuls écarts étaient le mix du jour (32 lignes au
lieu de 27, la sélection change chaque jour) et `/bilan` (−21 px, surtitre « Ton année » retiré par G5),
puis une seconde capture a rendu « Aucun écart : 40 mesures identiques ».
