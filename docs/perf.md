# Performances de Melos, mesurées le 7 décembre 2026

Tout ce qui suit a été mesuré sur la machine d’Aurélien. Les sections 1 à 4 et 6 viennent de la
branche `lot/banc` (schéma 8, yt-dlp non sollicité) ; la section 5, l’import, de `lot/perf-import`
(schéma 9). Chaque chiffre porte la commande qui le reproduit. Le banc ne remplace pas une mesure
sur iPhone : il dit ce que le serveur coûte, pas ce que l’écran affiche.

## La machine

| Élément | Valeur | Commande |
|---|---|---|
| Processeur | Apple M5 | `sysctl -n machdep.cpu.brand_string` |
| Système | macOS 27.0 | `sw_vers -productVersion` |
| Python | 3.13.12 | `.venv/bin/python -V` |
| SQLite | 3.50.4 | `.venv/bin/python -c "import sqlite3; print(sqlite3.sqlite_version)"` |
| Mémoire | 24 Go | `sysctl -n hw.memsize` |
| Cœurs | 10 | `sysctl -n hw.ncpu` |

Les chemins `<scratch>` valent
`/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/melos-wt` ; le dépôt est
celui du lot, `.venv` est celui du dépôt principal.

## 1. Le banc : une bibliothèque synthétique en une fraction de seconde (P1)

`scripts/qa_bench_library.py` crée la base par `melos.db.init`, puis insère en une seule
transaction des artistes (N/40), des albums (N/12), N titres (un sur huit hors
bibliothèque), N/4 écoutes réparties sur un an et quatre playlists. Les chemins pointent
sous `<data_dir>/../music` sans qu’aucun fichier ne soit écrit : on mesure les listes, pas
la lecture.

```
.venv/bin/python scripts/qa_bench_library.py <scratch>/banc-data/data --tracks 2000 --seed 7
.venv/bin/python scripts/qa_bench_library.py <scratch>/banc-data5k/data --tracks 5000 --seed 7
```

| Mesure | 2 000 titres | 5 000 titres |
|---|---|---|
| Durée du script, tout compris | **0,102 s** | **0,264 s** |
| Artistes | 50 | 125 |
| Albums | 166 | 416 |
| Titres aimés | 1 750 | 4 375 |
| Écoutes | 500 | 1 250 |
| Playlists (dont Radar) | 5 | 5 |
| Lignes dans `tracks_fts` | 2 000 | 5 000 |
| Recherche locale du titre échantillon | « Mirage lent » : 11 résultats | « Pixel lent » : 29 résultats |

Le script affiche son propre compte rendu en JSON, y compris `search_hits` : l’index plein
texte est bien rempli par les déclencheurs, sans passe de rattrapage. Deux exécutions avec
la même graine et le même dossier de données donnent la même base (empreinte SHA-256 des
six tables identique : `061bd5fc857ed240` pour 3 000 titres, graine 11, deux fois). Avec un
dossier différent, seuls les chemins changent, ils contiennent l’adresse du dossier.

## 2. Les routes de lecture à l’échelle (P3, P4)

Serveur d’essai, base générée, tâches de fond actives comme en service et appels réseau
sortants coupés par `--offline` (seuls le radar et le contrôle de version en dépendent) :

```
.venv/bin/python -m melos --port 8775 --data-dir <base>/data --music-dir <base>/music --offline
```

Protocole : une requête de chauffe par route (elle paie le premier accès disque et, pour
`/api/home`, la génération des mix du jour), puis cinq mesures séparées de 50 ms :

```
for i in 1 2 3 4 5; do
  curl -s -o /dev/null -w '%{time_total}\n' 'http://127.0.0.1:8775/api/tracks?limit=150'
done
```

La médiane des cinq est reportée ; deux passes complètes ont été faites à chaque échelle
pour voir la dispersion. `/api/health` a confirmé `data_dir` avant chaque passe.

| Route | 2 000, passe 1 | 2 000, passe 2 | 5 000, passe 1 | 5 000, passe 2 | Réponse |
|---|---|---|---|---|---|
| `/api/tracks?limit=150` | 13,3 ms | 11,0 ms | 11,3 ms | 11,0 ms | 54 à 56 Ko |
| `/api/tracks?limit=150&offset=fin` | 14,2 ms | 10,2 ms | 26,8 ms | 15,3 ms | 55 à 57 Ko |
| `/api/albums` | 3,6 ms | 2,1 ms | 5,6 ms | 3,3 ms | 38 à 97 Ko |
| `/api/artists` | 4,3 ms | 2,3 ms | 4,4 ms | 4,1 ms | 7 à 18 Ko |
| `/api/home` | 3,8 ms | 3,8 ms | 5,5 ms | 5,2 ms | 9 Ko |
| `/api/search/local?q=mirage%20lent` | 5,0 ms | 9,7 ms | 10,3 ms | 10,6 ms | 3,9 à 7,5 Ko |

Offset de fin : 1 600 pour 2 000 titres (1 750 aimés), 4 225 pour 5 000 (4 375 aimés).
`/api/search/local` est la route de recherche locale ; `/api/search/catalog` sort sur le
réseau et n’est pas mesurée ici.

**Verdict par route**, contre les cibles de `docs/ROADMAP.md` (§11 pour P3 et P4, §2 pour le
coût de veille). La cible nommée est « résultat local sous 100 ms » et « première page
rapide » ; la première peinture sous 1 s n’est pas mesurée ici, voir §6.

| Route | Cible | Mesuré | Verdict |
|---|---|---|---|
| `/api/tracks?limit=150` | première page rapide, sous 100 ms | 11 ms à 13 ms quel que soit l’effectif | **tient** |
| `/api/tracks` avec offset en fin de liste | sous 100 ms | 10 à 27 ms | **tient**, mais c’est la route la plus chère : elle trie tout et jette 4 225 lignes |
| `/api/albums` | sous 100 ms | 2 à 6 ms | **tient** |
| `/api/artists` | sous 100 ms | 2 à 5 ms | **tient** |
| `/api/home` | sous 100 ms | 4 à 6 ms | **tient** (mix du jour déjà générés) |
| `/api/search/local` | sous 100 ms | 5 à 11 ms | **tient** |

Aucune route ne dépasse 30 ms. L’écart entre 2 000 et 5 000 titres (11 ms contre 11 ms sur
la première page, 10 contre 15 sur l’offset) est du même ordre que la dispersion entre deux
passes : à ces tailles, tout tient dans le cache disque du Mac. Ce que la mesure dit
vraiment, c’est que la première page ne dépend pas de l’effectif, et que l’offset en fin de
liste, lui, en dépend (voir les plans ci-dessous).

## 3. Plans d’exécution de la liste des titres

Obtenus sur la base de 5 000 titres, avec la fonction `melos_key` enregistrée sur la
connexion comme le fait `melos/library.py` (elle est déterministe, donc utilisable dans un
plan) :

```
PYTHONPATH=<dépôt> .venv/bin/python - "<base>/data/melos.db" <<'PY'
import sqlite3, sys
from melos import models
conn = sqlite3.connect(sys.argv[1])
conn.create_function("melos_key", 1, models.name_key, deterministic=True)
sql = ("EXPLAIN QUERY PLAN " + models.TRACK_SELECT + " WHERE t.liked = 1 "
       "ORDER BY melos_key(t.title) ASC, ar.name_key ASC, t.id ASC LIMIT 150 OFFSET 0")
for row in conn.execute(sql):
    print(row[3])
PY
```

```
== COUNT des titres aimés
SEARCH t USING INDEX tracks_liked (liked=?)
SEARCH ar USING INTEGER PRIMARY KEY (rowid=?)
SEARCH al USING INTEGER PRIMARY KEY (rowid=?) LEFT-JOIN

== première page
SEARCH t USING INDEX tracks_liked (liked=?)
SEARCH ar USING INTEGER PRIMARY KEY (rowid=?)
SEARCH al USING INTEGER PRIMARY KEY (rowid=?) LEFT-JOIN
USE TEMP B-TREE FOR ORDER BY

== page de fin
SEARCH t USING INDEX tracks_liked (liked=?)
SEARCH ar USING INTEGER PRIMARY KEY (rowid=?)
SEARCH al USING INTEGER PRIMARY KEY (rowid=?) LEFT-JOIN
USE TEMP B-TREE FOR ORDER BY
```

Lecture : le `COUNT` et la page passent par `tracks_liked`, qui porte `(liked, liked_at)` ;
les deux jointures sont des recherches par clé primaire. Le tri, lui, ne peut pas utiliser
d’index : `melos_key(t.title)` est une fonction Python, SQLite ne sait pas indexer son
résultat, donc chaque requête trie les 4 375 titres aimés dans un B-tree temporaire et
garde les 150 premiers. C’est ce qui explique la première page à 11 ms et l’offset à 15 ms :
la première page s’arrête après le tri, la dernière paie le tri plus le rejet de 4 225
lignes. Le tri complet reste sous 20 ms à 5 000 titres ; c’est le premier endroit qui
coûtera cher à 20 000, avec un index sur une colonne normalisée écrite par le code plutôt
que par une fonction Python.

`/api/albums` et `/api/artists` trient aussi dans un B-tree temporaire (`ORDER BY
al.title_key`, `GROUP BY ar.id` avec `COUNT(DISTINCT t.album_id)`), mais sur 416 albums et
125 artistes, ce tri ne se voit pas.

## 4. Réveils du serveur au repos (P7)

Relevé dans le code (`grep -rn "Thread\|sleep\|Timer\|Event().wait" melos`), puis vérifié
sur le serveur d’essai.

| Fil ou minuterie | Période | Ce qu’il fait quand il n’y a rien à faire | Réveils par 24 h |
|---|---|---|---|
| `melos-scheduler` (`scheduler.py`) | 60 s, premier réveil à 8 s | six tâches, chacune ouvre une connexion SQLite : un `SELECT` sur les mix du jour, puis cinq lectures de réglage. Aucune ne travaille avant son échéance | **1 440** ticks, 8 640 connexions |
| `melos-downloader` (`downloader.py`) | 5 s tant que la file est vide | une connexion, un `SELECT` sur `downloads` (`next_job`), puis attend | **17 280** |
| `melos-version` (`server.py`) | 20 s | lit `melos/__init__.py` (2 Ko) et compare `__version__` | **4 320** |
| `melos-db-check` (`db.py`) | une fois par démarrage | `PRAGMA quick_check` sur toute la base, dans un fil | 1 |
| Boucle HTTP (`serve_forever`, `server.py`) | 0,5 s | `selector.poll` : rien si aucune connexion n’arrive | 172 800 (sans réveil du processeur) |
| Fils à la demande | jamais au repos | import d’un dossier, radar, mise à jour de yt-dlp, installation d’une mise à jour, arrêt | 0 |

Total hors boucle HTTP : **23 040 réveils et 25 920 connexions SQLite par jour**, dont
17 280 viennent du seul fil de téléchargement qui interroge une file vide toutes les cinq
secondes.

Ce que ces réveils coûtent, mesuré serveur au repos après plusieurs minutes de marche et
aucune requête pendant la mesure :

```
ps -o pid=,%cpu=,rss=,time= -p $(lsof -ti tcp:8775 -sTCP:LISTEN)
# temps processeur : 0:00.97 puis 0:01.01 cent vingt secondes plus tard
# soit 0,04 s de processeur en 120 s = 0,03 % d’un cœur, 46 Mo résidents
```

Verdict : la cible de P7 (« un réveil par minute est acceptable s’il coûte moins de
0,1 % ») **tient largement**, à 0,03 %. Le tick de soixante secondes n’est pas le poste
coûteux ; le fil de téléchargement, qui se réveille douze fois plus souvent, ne l’est pas
non plus puisqu’il ne fait qu’un `SELECT` sur une table vide. Rien ici ne justifie un
réveil à l’événement.

## 5. L’import d’un dossier de 500 fichiers (P5)

Un dossier de 500 titres (183 Mo, 374 Ko par titre, 125 albums, 23 artistes, huit pochettes de
dossier) fabriqué par le générateur de QA, importé dans une base neuve par un serveur d’essai en
`--offline`. Mesures du 7 décembre 2026, sur la machine décrite en tête de ce document. Le serveur
d’essai écoute sur 8773 et n’a jamais le port du vrai Melos. `<mesure>` est un dossier jetable hors du
dépôt, par exemple `…/cache/scratch/melos-wt/perf-import-data`.

### La fabrication des 500 fichiers

```
scripts/qa_library.py <mesure>/import500 --tracks 500     # real 112,35 s (user 187,58, sys 8,41)
scripts/qa_library.py <mesure>/import50 --tracks 50       # real 10,92 s
```

0,225 s par titre, 4,4 titres par seconde, processeur bien au-delà du temps réel (ffmpeg encode de
l’AAC sur plusieurs cœurs). Au-delà des 32 titres de la bibliothèque des captures, le générateur
ajoute des albums numérotés de quatre pistes (« Album 09 », « Piste 09 1 ») et réutilise les huit
pochettes : c’est la même fabrication par fichier, donc le même coût à l’import.

### Le protocole

```
.venv/bin/python -m melos --port 8773 --data-dir <mesure>/run/data --music-dir <mesure>/run/music --offline
```

Puis, dans un autre terminal, le bloc ci-dessous collé tel quel (`python - <dossier> 0.02` : le
dossier importé, puis le pas de sondage). Il fait dix sondes au repos, lance l’import par
`POST /api/library/import`, et sonde toutes les 200 ms (ou 20 ms) trois choses en parallèle :
`GET /api/library/import`, un `curl -s -o /dev/null -w '%{time_total}'` sur
`/api/tracks?limit=50`, et `ps -o rss=` sur le processus à l’écoute.

```python
import json, statistics, subprocess, sys, threading, time, urllib.request
BASE, FOLDER = "http://127.0.0.1:8773", sys.argv[1]
STEP = float(sys.argv[2] if len(sys.argv) > 2 else 0.2)
PID = int(subprocess.run(["lsof", "-ti", "tcp:8773", "-sTCP:LISTEN"],
                         capture_output=True, text=True).stdout.split()[0])

def get(path):
    return json.loads(urllib.request.urlopen(BASE + path).read())

def latence():
    out = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{time_total}",
                          BASE + "/api/tracks?limit=50"], capture_output=True, text=True)
    return round(float(out.stdout.strip() or 0) * 1000, 1)

def rss():
    r = subprocess.run(["ps", "-o", "rss=", "-p", str(PID)], capture_output=True, text=True)
    return round(int(r.stdout) / 1024, 1)

def processeur():
    total = 0.0
    for part in subprocess.run(["ps", "-o", "time=", "-p", str(PID)], capture_output=True,
                               text=True).stdout.strip().split(":"):
        total = total * 60 + float(part)
    return total

repos, sondes, stop = [latence() for _ in range(10)], [], threading.Event()
rss_avant, cpu_avant = rss(), processeur()

def sonde():
    while not stop.is_set():
        sondes.append((latence(), rss()))
        time.sleep(STEP)

threading.Thread(target=sonde, daemon=True).start()
t0 = time.perf_counter()
subprocess.run(["curl", "-s", "-X", "POST", "-H", "Content-Type: application/json",
                "-d", json.dumps({"path": FOLDER}), BASE + "/api/library/import"],
               capture_output=True, check=True)
pas = []
while True:
    job = get("/api/library/import")["job"]
    pas.append(job["imported"] + job["updated"])
    if job["status"] != "running":
        break
    time.sleep(STEP)
duree, cpu = time.perf_counter() - t0, processeur() - cpu_avant
stop.set(); time.sleep(STEP + 0.1)
apres = [latence() for _ in range(10)]
print(json.dumps({
    "fichiers": job["imported"], "duree_s": round(duree, 3), "processeur_s": round(cpu, 3),
    "debit_par_s": round(job["imported"] / duree),
    "repos_ms": [statistics.median(repos), max(repos), len(repos)],
    "pendant_ms": [statistics.median(p[0] for p in sondes), max(p[0] for p in sondes), len(sondes)],
    "apres_ms": [statistics.median(apres), max(apres), len(apres)],
    "rss_mo": [rss_avant, max(p[1] for p in sondes), rss()],
    "progression": sorted(set(pas)),
}, ensure_ascii=False))
```

Une exécution de référence, 500 titres, pas de 20 ms, base neuve :

```
{"fichiers": 500, "duree_s": 0.285, "processeur_s": 0.21, "debit_par_s": 1755,
 "repos_ms": [0.9, 1.3, 10], "pendant_ms": [5.7, 9.5, 4], "apres_ms": [3.75, 8.3, 10],
 "rss_mo": [34.2, 39.3, 39.2], "progression": [0, 50, 150, 300, 450, 500]}
```

### Les chiffres

Douze passes de 500 titres, chacune sur une base neuve et un serveur relancé, pas de 20 ms. Les
douze durées, dans l’ordre : 0,455 / 0,285 / 0,279 / 0,245 / 0,243 / 0,275 / 0,378 / 0,295 / 0,288 /
0,281 / 0,260 / 0,284 s.

| Mesure, douze passes | Valeur |
|---|---|
| Durée de l’import de 500 titres | **0,243 à 0,455 s, médiane 0,28 s** |
| Débit | 1 100 à 2 060 fichiers par seconde, médiane **1 790** |
| Processeur | 0,21 à 0,28 s, médiane 0,24 s, soit **0,48 ms par fichier** |
| `/api/tracks?limit=50` pendant l’import | médiane 2,6 à 11,0 ms selon la passe, **13,9 ms au pire** |
| Mémoire résidente | 34,0 à 34,4 Mo au repos, **pic 38,8 à 39,4 Mo**, 39,1 à 39,4 Mo après |
| Valeurs de progression distinctes | 4 à 7 par passe |

La dispersion d’un facteur deux n’est pas élucidée : la première passe suivait de deux minutes
l’écriture des 183 Mo (0,455 s), les suivantes relisaient des fichiers déjà dans le cache de pages,
et deux passes isolées du même bloc ont donné 0,42 et 0,46 s sans qu’on sache quoi accuser (cache de
pages, écritures en attente, ramasse-miettes). Une passe faite juste après la génération, mesurée
avec un premier instrument, a donné 0,51 s : c’est le maximum vu. Le processeur, lui, ne bouge
presque pas (0,21 à 0,28 s) : ce qui varie est l’attente, pas le travail.

À 50 fichiers, même protocole, base neuve : **0,092 s** en médiane (0,049 à 0,136), processeur 0,03 s,
572 fichiers par seconde. La différence avec les 500 donne le coût marginal : **0,42 ms par fichier**
au-delà d’un coût fixe d’environ **0,07 s** (démarrage du fil, premières transactions, purge des
orphelins en fin d’import).

Réimporter le même dossier, une fois les 500 lignes en base : **0,105 s**, 500 fichiers comptés
« inchangés », 0,02 s de processeur, soit 0,21 ms par fichier. C’est le chemin `stat` et mtime, sans
lecture de tag.

### L’interface pendant l’import

Le serveur est un `ThreadingHTTPServer` : l’import tourne dans son fil, les requêtes dans le leur. La
disponibilité se mesure donc, et elle se mesure bien : `/api/tracks?limit=50` répond en **2,6 à
11 ms de médiane selon la passe et 13,9 ms au pire** pendant l’import, contre 0,8 à 1,2 ms au repos
sur une base vide et 3,5 à 4,2 ms après l’import sur une base de 500 titres. Le pire cas reste sept
fois sous la cible de 100 ms.
L’import prend le GIL par instants (lecture des tags en Python), ce qui explique qu’une requête qui
coûte 1 ms au repos en coûte 3 à 11 pendant, mais aucune requête n’attend jamais la fin du travail.

La progression, elle, ne se voit presque pas : 500 fichiers en 0,28 s, et le compteur ne bouge que
par lots de **50** (la taille d’un lot d’écriture, `BATCH_SIZE`), donc à 200 ms on ne relève que deux
ou trois valeurs (0, 450, 500 dans la passe à pas de 200 ms). À 20 ms on en relève quatre à sept. Le
« au moins dix valeurs distinctes » ne peut pas être observé sur 500 fichiers, non pas parce que la
progression ne marche pas mais parce que l’import est plus court que la boucle de sondage. À l’écran,
la feuille d’import et la page Fichiers interrogent `GET /api/library/import` toutes les secondes :
sur 500 fichiers, la première réponse montre déjà le travail terminé et le bandeau « Import
terminé : 500 titres ajoutés ». Le gel redouté n’existe pas, faute de durée.

### Où passe le temps, et pourquoi rien n’a été corrigé

`cProfile` sur un import complet (base neuve, 0,44 s au chronomètre du profileur, plus lent que les
0,28 s de la médiane parce que le profileur compte chaque appel) :

| Poste | Appels | Temps cumulé |
|---|---|---|
| `library._read_record` | 500 | 0,369 s (84 %) |
| `mutagen.File` | 1 000 | 0,284 s |
| dont `tags.read_tags` | 500 | 0,163 s |
| dont `tags.extract_cover` | 500 | 0,156 s |
| `library._write_batch` | 10 (lots de 50) | 0,045 s |
| `covers.save_cover` | 500 | 0,042 s |

Les trois goulots nommés dans la feuille de route sont absents : il n’y a **aucun `COUNT` FTS par
fichier** (l’index plein texte est tenu par les déclencheurs, une ligne par titre), **aucune
transaction par fichier** (`_write_batch` en groupe 50, ce que la progression par paliers de 50
montre), et les pochettes de dossier sont lues une fois par dossier puis servies par le cache. Un
import de 500 titres coûte moins d’une milliseconde de processeur par fichier : il n’y a pas de
goulot à corriger, et le seul poste qui pèse (72 % du temps) est une **double ouverture mutagen du
même fichier** : `read_tags` puis `extract_cover` analysent le fichier deux fois pour en tirer les
tags et la pochette. Le corriger demande de faire rendre la pochette par `tags.read_tags`, donc de
toucher `melos/tags.py`, hors du périmètre de ce lot ; le profileur chiffre ce gain à 0,15 s sur les
0,44 s qu’il chronomètre, un tiers du travail, pour une cible tenue sept fois. Il est noté ici pour
être tranché, pas corrigé au passage.

### Verdict contre les cibles de P5

| Cible (`docs/ROADMAP.md` §11) | Mesuré | Verdict |
|---|---|---|
| Import de 500 fichiers, durée connue | 0,28 s en médiane, 0,46 s au pire | **tient**, la mesure existe |
| Import sans gel de l’interface | `/api/tracks` à 2,6 à 11 ms de médiane, 13,9 ms au pire pendant l’import | **tient** (cible 100 ms) |
| Mémoire stable | +4,4 à +5,4 Mo pendant, identique après, +0 Mo au second import | **tient** |

Ce que cette section ne mesure pas : la phase catalogue (J2), qui sort sur le réseau quand
`--offline` n’est pas posé et qu’un album de trois pistes est reconnu ; les pochettes intégrées d’une
vraie bibliothèque (les huit pochettes de QA sont de petits JPEG, aucun redimensionnement `sips`) ;
et le rendu de la feuille d’import dans le navigateur, qui n’a pas été observé à 500 fichiers.

## 6. Ce que ces chiffres ne disent pas

- **La première peinture n’est pas mesurée.** La cible de P3 est « première peinture sous
  1 s, en 390 px » : elle dépend du navigateur, du rendu de 150 lignes et de la RAM de
  l’iPhone. Ce document ne couvre que le temps serveur.
- **La bibliothèque est synthétique.** Aucune pochette n’est sur disque : `/api/albums` ne
  paie pas la lecture des fichiers d’image, alors qu’une vraie bibliothèque en a un par
  album.
- **Les fichiers audio n’existent pas.** Rien ici ne mesure `/api/stream`, le décodage ni la
  consommation d’une lecture (P6).
- **Un seul Mac, cache chaud.** Les deux passes montrent une dispersion de 5 à 10 ms sur les
  routes les plus légères : c’est du bruit de mesure, pas un effet de l’effectif.
- **`/api/search/catalog` n’est pas mesurée** : elle sort sur le réseau, et la cible de
  1,5 s dépend de la latence du service interrogé.
- **Le coût de veille est mesuré sur deux minutes**, pas sur une journée : il ne dit rien
  des réveils programmés (radar toutes les 20 h, contrôle de version quotidien, mise à jour
  de yt-dlp hebdomadaire), qui n’ont pas été déclenchés.
