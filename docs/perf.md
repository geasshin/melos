# Performances de Melos, mesurées le 7 décembre 2026

Tout ce qui suit a été mesuré sur la machine d’Aurélien, avec le code de la branche
`lot/banc` (schéma 8, yt-dlp non sollicité). Chaque chiffre porte la commande qui le
reproduit. Le banc ne remplace pas une mesure sur iPhone : il dit ce que le serveur coûte,
pas ce que l’écran affiche.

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
rapide » ; la première peinture sous 1 s n’est pas mesurée ici, voir §5.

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

## 5. Ce que ces chiffres ne disent pas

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
