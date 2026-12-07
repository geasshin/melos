# La première peinture de la Bibliothèque, mesurée le 7 décembre 2026

`docs/perf.md` §6 le disait : le temps serveur des listes est connu, la première peinture ne l’est
pas. Ce document la mesure, en 390 px, à 2 000 et 5 000 titres. Rien n’a été optimisé : c’est un
relevé, avec son banc, ses chiffres et ce qu’ils ne couvrent pas.

## Ce qui est mesuré

Le délai entre le début de la navigation et l’instant où la première ligne de titre de
`#/bibliotheque` est réellement à l’écran. Ni un réseau au repos ni un `load` : un marqueur dans le
DOM (`.tracks .trow`), surveillé à chaque image, et l’heure relevée à l’image suivante, celle qui ne
peut s’exécuter qu’une fois la ligne peinte.

Trois instants sont rendus pour chaque passage :

- `seen`, l’horodatage au début de l’image qui voit la ligne dans le DOM : la peinture ne peut pas
  être antérieure ;
- `painted`, l’horodatage au début de l’image suivante : la peinture ne peut pas être postérieure.
  La vérité est entre les deux, sur une largeur d’une image (16,7 ms à 60 Hz), et c’est `painted`,
  la borne haute, qui est retenue : elle ne flatte jamais la mesure ;
- `settled`, la fin de l’entrée de vue (`.view`, opacité .4 → 1, 180 ms). À `painted`, la liste est
  à l’écran mais l’écran n’est pas encore stable ; c’est ce troisième instant qui répond à
  « l’écran doit être stabilisé ».

## Le banc

La machine est celle de `docs/perf.md` : Apple M5, macOS 27.0, Python 3.13.12, SQLite 3.50.4. Le
navigateur est le Chromium de `playwright-cli` 0.1.22, en **HeadlessChrome 158.0.0.0**, avec un
profil iPhone déclaré (390 × 844, densité x2, tactile, agent utilisateur iOS).

Elle portait pendant la mesure une charge de fond qu’il faut dire : `uarpd` et `WindowServer` à
environ 100 % de processeur chacun, charge moyenne autour de 3. C’est une des causes de la
dispersion relevée plus bas ; les médianes en tiennent compte, pas les extrêmes.

Les deux bibliothèques viennent de `scripts/qa_bench_library.py`, même graine, deux dossiers :

```
.venv/bin/python scripts/qa_bench_library.py <scratch>/paint2k/data --tracks 2000 --seed 7
.venv/bin/python scripts/qa_bench_library.py <scratch>/paint5k/data --tracks 5000 --seed 7
```

Aucun fichier audio n’est écrit : le banc ne mesure que la liste. Conséquence à garder en tête,
aucune pochette n’existe sur disque et `cover` vaut `null` dans chaque titre, donc aucune requête
`/api/image` n’est faite. Une vraie bibliothèque en déclencherait une par album visible.

Le serveur d’essai, un seul à la fois, toujours sur le port 8805 :

```
.venv/bin/python -m melos --port 8805 --data-dir <scratch>/paint2k/data \
  --music-dir <scratch>/paint2k/music --offline
```

## Le protocole

```
playwright-cli -s=paint open about:blank
playwright-cli -s=paint run-code --filename=scripts/measure_first_paint.js
```

`scripts/measure_first_paint.js` porte ses réglages en tête (`BASE`, `RUNS`, `CPU_RATES`, `OUT`,
`LABEL`). Pour chaque série il ouvre un contexte neuf, y pose un script d’initialisation avant le
premier octet de la page, puis recharge six fois `/?dev&r=<n>#/bibliotheque` :

- `?dev` coupe le service worker (`app.js`, `registerServiceWorker`) et `r=<n>` change l’URL, donc
  le document n’est jamais servi depuis le cache : chaque passage repaie le HTML, pas les assets ;
- la navigation `r=0` est la mise en chauffe : elle paie le cache vide du contexte et n’est pas
  comptée. Les cinq suivantes sont les mesures ;
- le contexte reste le même d’un passage à l’autre, donc les ressources du démarrage sont en cache
  à partir du deuxième, comme lors d’une deuxième visite sur l’iPhone.

Deux séries par taille :

| Série | Ce qu’elle simule |
|---|---|
| `CPU_RATES: 1` | le Mac au repos, sans ralentissement |
| `CPU_RATES: 4` | un processeur quatre fois plus lent, par `Emulation.setCPUThrottlingRate` (CDP) |

La série ×4 est une **borne pessimiste, pas un iPhone** : un iPhone récent est loin d’être quatre
fois plus lent qu’un cœur de M5. Elle sert à voir ce qui, dans le délai, dépend du processeur et ce
qui n’en dépend pas.

## Les chiffres

Cinq mesures par taille et par série, en millisecondes, deuxième passe (voir la dispersion plus
bas) :

| Taille | CPU | Peinte, médiane | Étendue | `seen`, médiane | Stable, médiane |
|---|---|---|---|---|---|
| 2 000 titres | Mac | **104,5 ms** | 90,8 à 206,1 | 91,3 | 297,2 ms |
| 5 000 titres | Mac | **124,2 ms** | 91,5 à 159,5 | 109,6 | 266,8 ms |
| 2 000 titres | ×4 | **189,0 ms** | 161,7 à 207,8 | 130,1 | 303,9 ms |
| 5 000 titres | ×4 | **194,0 ms** | 180,4 à 230,4 | 133,6 | 308,3 ms |

Le détail des cinq passages, pour voir la dispersion :

| Taille | CPU | Passages (`painted`) | Médiane |
|---|---|---|---|
| 2 000 | Mac | 104,5 · 206,1 · 95,7 · 113,7 · 90,8 | 104,5 |
| 5 000 | Mac | 119,9 · 159,5 · 91,5 · 124,2 · 139,5 | 124,2 |
| 2 000 | ×4 | 190,1 · 181,3 · 161,7 · 207,8 · 189,0 | 189,0 |
| 5 000 | ×4 | 230,4 · 194,0 · 223,4 · 180,4 · 192,0 | 194,0 |

Chaque passage a bien peint 150 lignes (`rows: 150`, premier titre « Aurore »), sans débordement
horizontal (`scrollWidth` 390 pour `innerWidth` 390). La capture prise après le premier passage
compté le montre : `bibliotheque-1x.png` et `bibliotheque-4x.png` dans le dossier de sortie du
script.

**Sur le Mac, la première peinture est de l’ordre de 100 à 125 ms, et la taille de la bibliothèque
ne la déplace presque pas.** 104,5 ms à 2 000, 124,2 ms à 5 000 : 20 ms d’écart, dont 8 ms viennent
de la requête elle-même (10,3 contre 18,0 ms) ; le reste est dans le bruit d’un passage à l’autre,
qui monte à 206 ms sur un des cinq essais. La vue demande toujours 150 lignes, et la route qui les
sert ne dépend presque pas de l’effectif (voir plus bas). Ce qui coûte, c’est de démarrer
l’application puis de peindre ces 150 lignes, deux choses constantes.

**L’écran est stable vers 270 à 310 ms, quelle que soit la taille.** L’entrée de vue dure 180 ms et
commence au montage de la vue, pas à la peinture de la liste : elle finit donc 115 à 195 ms après
la première ligne. C’est plus du double de la première peinture, et c’est le délai au bout duquel
l’écran ne bouge plus.

**Le processeur, lui, se voit.** À quatre fois plus lent, la médiane passe de 124,2 à 194,0 ms
(5 000 titres). Le délai est multiplié par 1,6, pas par 4 : une partie du temps est de l’attente
(réseau local, serveur), que ralentir le processeur ne touche pas.

## L’écart avec le temps serveur

La même page déclenche deux requêtes au démarrage : `/api/tracks?sort=title&order=asc&limit=150`
(la liste) et `/api/home` (le compteur de titres). Mesurées à la main sur le même serveur, avec
`curl`, dans les deux conditions :

| Requête | Seule, 2 000 | Avec `/api/home`, 2 000 | Seule, 5 000 | Avec `/api/home`, 5 000 |
|---|---|---|---|---|
| `/api/tracks` (la liste) | 5,5 à 5,8 ms | 9,5 à 11,3 ms | 12,0 à 13,5 ms | 16,5 à 19,7 ms |
| `/api/home` | 6,4 ms | 4,2 à 18,2 ms | 6,4 ms | 9,4 à 11,1 ms |

Le navigateur, lui, voit la requête de liste à **10,3 ms** (2 000) et **18,0 ms** (5 000) dans ses
entrées de performance : un peu plus que `curl` seul, parce que les deux requêtes partent ensemble
et que le serveur, un `ThreadingHTTPServer` avec un GIL, les sérialise en partie.

La décomposition du délai, médianes de la deuxième passe (médianes de postes différents, elles ne
s’additionnent pas exactement) :

| Taille | CPU | Navigation → départ de la requête | Requête | Réponse → peinture | Total |
|---|---|---|---|---|---|
| 2 000 | Mac | 65,3 ms | 10,3 ms | 25,6 ms | 104,5 ms |
| 5 000 | Mac | 71,9 ms | 18,0 ms | 29,4 ms | 124,2 ms |
| 2 000 | ×4 | 87,2 ms | 10,6 ms | 83,9 ms | 189,0 ms |
| 5 000 | ×4 | 89,0 ms | 17,8 ms | 88,6 ms | 194,0 ms |

Lecture. Le serveur ne pèse **que 10 à 15 %** de la première peinture : 10,3 ms sur 104,5 à 2 000,
18,0 ms sur 124,2 à 5 000. Les 65 à 72 ms qui précèdent sont le démarrage de l’application (HTML,
46 requêtes, analyse du JavaScript, montage de Preact, routeur) avant même que la vue demande ses
titres. Les 25 à 30 ms qui suivent sont le rendu des 150 lignes. Autrement dit, diviser le temps
serveur par deux ne gagnerait que 5 à 9 ms sur l’écran ; c’est le démarrage et le rendu qui
décident.

À noter, la première page **n’est pas plate** sur ce banc : 5,6 ms à 2 000 contre 12,6 ms à 5 000
avec `curl`, un facteur 2,2 pour 2,5 fois plus de titres aimés. `docs/perf.md` relevait 11 à 13 ms
dans les deux cas ; l’écart entre les deux documents sur le 2 000 (un facteur deux) n’est pas
élucidé, mais la croissance est cohérente avec le tri complet des titres aimés décrit dans son §3.
À l’échelle de l’écran, les deux lectures disent la même chose : 10 à 20 ms, très loin des 100 ms
de la cible.

## La dispersion, et la passe de contrôle

Un passage va de 90 à 206 ms à 2 000 titres, pour une médiane à 104,5 : la dispersion d’un essai
dépasse l’écart entre les deux tailles. Elle vient de la machine (charge de fond citée plus haut),
du démarrage JavaScript et de la compilation à la volée, pas de la bibliothèque. C’est la médiane de
cinq passages qui se lit, jamais un passage seul.

La première passe complète, gardée comme contrôle, donne :

| Taille | CPU | Médiane, première passe | Médiane, deuxième passe |
|---|---|---|---|
| 2 000 | Mac | 125,7 ms (93,6 à 174,8) | 104,5 ms (90,8 à 206,1) |
| 5 000 | Mac | 129,1 ms (96,2 à 139,0) | 124,2 ms (91,5 à 159,5) |
| 2 000 | ×4 | 180,3 ms (174,1 à 205,4) | 189,0 ms (161,7 à 207,8) |
| 5 000 | ×4 | 201,9 ms (184,7 à 238,5) | 194,0 ms (180,4 à 230,4) |

Elle n’est pas systématiquement plus lente : de 9 ms plus rapide à 21 ms plus lente selon la série.
Les deux passes se rejoignent à 5 et 21 ms près, sauf quand un passage isolé part à 206 ms. Les
chiffres retenus sont ceux de la deuxième passe, faite dans les mêmes conditions pour les deux
tailles ; la première passe sert à montrer que la médiane ne dépend pas du moment où on la prend.

La navigation de chauffe, écartée, ne coûte presque rien de plus sur ce banc : 109,4 ms contre
104,5 à 2 000, 126,9 contre 124,2 à 5 000. Les 440 Ko d’assets retéléchargés (525 Ko à froid, 82 Ko
à chaud, dont 58 Ko de JSON pour la liste) passent en boucle locale sans se voir. Elle est écartée
par protocole, pas parce qu’elle serait lente : sur un vrai Wi-Fi, ce demi-mégaoctet compterait.

## Ce que ça dit pour l’iPhone

La cible de la feuille de route est « première peinture sous 1 s, défilement sans à-coup », en
390 px. La première moitié est tenue avec une marge de **5 à 8 fois** : 124 ms sur le Mac, 194 ms
avec un processeur quatre fois plus lent. La seconde n’est pas mesurée ici (voir les limites).

Trois choses se lisent dans ces chiffres.

1. **La bibliothèque peut grossir sans que l’écran s’allonge.** 2 000 ou 5 000 titres donnent le
   même ordre de grandeur, parce que la vue ne peint que 150 lignes et que la requête ne dépend
   presque pas de l’effectif. Le jour où 20 000 titres coûteront, ce sera le tri de la requête (voir
   `docs/perf.md` §3), pas le rendu.
2. **Le temps serveur n’est pas le levier.** Il pèse 10 à 15 % du délai. Les deux postes réels
   sont le démarrage de l’application (65 à 72 ms, dont 46 requêtes et l’analyse du JavaScript) et
   le rendu des 150 lignes (25 à 30 ms, 84 à 89 ms sous ralentissement processeur). Une optimisation
   qui ne touche pas ces deux-là ne se verra pas.
3. **Le ralentissement processeur reste confortable.** Même en multipliant par quatre le coût du
   processeur, on reste sous 250 ms au pire passage. Un iPhone plus lent que ce profil, ou un
   Safari moins rapide que Chromium sur ce type de rendu, garde de la marge avant la seconde.

## Ce que cette mesure ne dit pas

- **Ce n’est pas WebKit.** Le navigateur est Chromium en mode headless ; l’iPhone fait tourner
  Safari et WebKit. Le coût du démarrage JavaScript et le rendu de 150 lignes peuvent différer
  sensiblement, dans un sens comme dans l’autre. C’est la limite la plus lourde de ce document.
- **Le réseau n’est pas un réseau.** Le serveur est en boucle locale. Sur l’iPhone, la page passe
  par le Wi-Fi ou le tailnet : chaque requête paie une latence et un débit qui ne sont pas mesurés
  ici. À 58 Ko de JSON et 46 requêtes, l’effet peut dépasser le délai mesuré ici.
- **Aucune pochette.** La bibliothèque du banc n’a pas d’image : `cover` est nul et la ligne affiche
  un dégradé. Une vraie bibliothèque charge une pochette par album visible, par `/api/image` : ce
  coût, et le décodage des images, ne sont pas dans les chiffres.
- **Pas d’écran 3x ni de PWA installée.** La densité est x2, et `?dev` coupe le service worker. Une
  PWA installée, avec ses assets servis par le service worker, serait plus rapide que la navigation
  à froid mesurée ici, et peut-être plus lente au premier lancement.
- **Un seul Mac, un seul jour, sous charge.** Les étendues de 45 à 115 ms sur cinq passages disent
  la variabilité de la machine ; les médianes se comparent, les extrêmes non.
- **La peinture de la première ligne, pas la fin de la liste.** Les 150 lignes sont dans le même
  rendu, mais rien ici ne mesure le défilement, ni le moment où la page est utilisable au doigt.

## Reproduire

```
S=<scratch>/peinture
.venv/bin/python scripts/qa_bench_library.py $S/paint2k/data --tracks 2000 --seed 7
.venv/bin/python -m melos --port 8805 --data-dir $S/paint2k/data --music-dir $S/paint2k/music --offline
playwright-cli -s=paint open about:blank
playwright-cli -s=paint run-code --filename=scripts/measure_first_paint.js
```

Puis la même chose avec `paint5k/data` et `--tracks 5000`, après avoir arrêté le premier serveur :
un seul serveur écoute sur 8805, et ce port n’est jamais celui du vrai Melos (8642).
