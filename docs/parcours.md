# Parcours de l’interface, scriptés et joués

Sept parcours réels, un par geste, joués le 7 décembre 2026 contre un serveur d’essai (port 8784) et
la bibliothèque fictive de `scripts/qa_library.py`. Chaque script est un `run-code` de playwright-cli,
avec `BASE` et `OUT` en tête, des assertions à chaque étape et un résumé JSON en retour. Aucun
`console.log` n’est affiché par `run-code` : c’est la chaîne rendue qui porte la preuve.

## Mise en place

```sh
SCRATCH=/Users/aurelientrouble/.hermes/profiles/promethee/cache/scratch/melos-wt/parcours-data
.venv/bin/python scripts/qa_library.py "$SCRATCH/library32" --tracks 32
.venv/bin/python scripts/qa_library.py "$SCRATCH/import36" --tracks 36
mkdir -p "$SCRATCH/import4" && cp -R "$SCRATCH/import36/Artiste 02" "$SCRATCH/import4/"
mkdir -p "$SCRATCH/shots"
.venv/bin/python -m melos --port 8784 --data-dir "$SCRATCH/data" --music-dir "$SCRATCH/music"
# puis, une fois : POST /api/library/import {"path": "$SCRATCH/library32"}
playwright-cli -s=parcours open about:blank
playwright-cli -s=parcours run-code --filename=scripts/qa_flow_search.js
```

Le serveur tourne sans `--offline` : le parcours artiste a besoin du catalogue Deezer. L’import de la
bibliothèque fictive a rendu `matched: 0`, aucun album n’a reçu d’identité de catalogue, et les six
autres parcours ne lisent que des données locales. `OUT` doit exister avant le premier script.

## Résultats

| Parcours | Script | Ce qui est prouvé | Résultat |
|---|---|---|---|
| Recherche | `qa_flow_search.js` | La liste locale se réduit à la frappe : 6 lignes pour « n », 4 pour « néon », 1 pour « néon bleu ». « Zone franche » ouvre ensuite la fiche de l’album (4 titres). | passe |
| Like d’un titre | `qa_flow_like.js` | Like retiré (31 titres aimés), remis par le cœur (32), titre présent dans la bibliothèque, retiré (31, absent de la vue), remis (32). | passe, avec le constat ci-dessous sur la vue « Aimés » |
| Like d’un album | `qa_flow_album_like.js` | L’album quitte puis réintègre la bibliothèque et la grille des albums ; ses quatre titres gardent leur propre like (un titre dé-aimé le reste pendant tout le parcours). | passe ; le like d’album ne se propage pas aux titres, règle voulue et testée dans `tests/test_library.py` |
| Playlist | `qa_flow_playlist.js` | Création de « Parcours du soir », ajout de « Pacifique » et « Vent du large » par le menu d’un titre, réordonnancement en « Vent du large », « Pacifique », lecture, file à deux titres dans cet ordre, suppression. | passe |
| Mix | `qa_flow_mix.js` | Le premier mix de l’accueil s’ouvre et se lance ; sa file porte ses 32 titres ; « Suivant » passe de « Atlas » à « Pixel ». | passe |
| Artiste | `qa_flow_artist.js` | « Kevin MacLeod » ouvert depuis l’étiquette d’artiste des résultats, aimé (cœur plein après rechargement, présent sous le Radar et dans Bibliothèque › Artistes), retiré des deux (cœur vide après rechargement). | réécrit pour le cœur le 9 décembre (C7), non rejoué depuis : il demande le réseau ; le même geste est prouvé hors ligne sur la bibliothèque fictive |
| En-tête de la fiche artiste (G8, 9 décembre) | `qa_flow_artist_header.js` | À 1 440 et 1 920 px : le bloc des titres likés est dans la bande de l’en-tête, à droite des commandes, sans fond ni cadre ; « 4 » et cœur plein pour Brume Électrique, « 0 titre liké » et cœur vide pour un artiste dont le parcours retire les likes (remis à la fin) ; un clic ouvre la Bibliothèque filtrée, 4 lignes ; aucun « titres likés » hors de l’en-tête, aucun encart gris dessous. À 402 × 874 : le bloc est dans l’en-tête, la fiche ne déborde pas. Onglet et barre latérale : cœur plein sur la Bibliothèque et ses pages, vide ailleurs. | passe ; échoue si l’ancien encart revient (mutation vue rouge) |
| Import et sauvegarde | `qa_flow_import_backup.js` | Import de `import4` par la feuille de la bibliothèque : 4 fichiers lus, 4 ajoutés, total 36, quatre « Piste 09 » présentes. Second passage : 4 inchangés, total 36. Sauvegarde : `melos-20261207-160850.zip`, 155,8 Ko, listée à l’écran. | passe |
| Hors ligne sur l’iPhone (8 décembre) | `qa_flow_offline.js`, derrière `qa_throttle.py` | Dix phases à lancer une à une (réglages et gestes entre deux en tête du script) : coupure de 30 s pendant un titre, garder un album, un titre, toute la bibliothèque, pause, reprise, rechargement en plein transfert, flux arrêté net et flux rompu, serveur arrêté et réseau coupé (lecture, seek, titre suivant), effacement par Safari puis remise, effacement par collection et total. 40 contrôles. | passe |
| Téléchargements et historique de recherche (11 décembre) | `qa_flow_downloads.js`, après `qa_seed_downloads.py` | À 1 440 : les sections À choisir, N’ont pas abouti et Réussis dans l’ordre, trois échecs dont deux messages, un choix à deux versions, aucun débordement. « Effacer » les réussis les retire et laisse les trois échecs (relu côté serveur). À 402 : mêmes sections, aucun débordement. Recherche : trois requêtes et un rond, la croix de l’en-tête vide tout, l’API rend deux listes vides et un rechargement ne ramène rien. Aucune erreur JavaScript. | 17 contrôles sur 17, en WebKit |
| Ligne d’album en cours (11 décembre) | `qa_flow_row_focus.js` | Clic sur la première ligne d’un album : une seule icône dans la case de l’index, le titre joue, aucun cadre autour de la ligne, le focus ne reste pas. Survol : toujours une seule icône. Espace : pause puis reprise, sans cadre. Focus forcé au clavier : contour de 2 px conservé. | 10 contrôles sur 10, en WebKit |
| Écoute avant de choisir (11 décembre) | `qa_flow_preview.js`, après `qa_seed_preview.py` | Un refus de cohérence affiche « Aucune version ne correspond à la durée attendue (3:08). Écoute et choisis. » et trois versions, chacune avec son bouton d’écoute et « Garder ». Le premier appui prépare et joue la version, le second met en pause, « Garder » reste disponible. Aucun débordement, aucune erreur JavaScript. | 9 contrôles sur 9, en WebKit |

## Constats

- **La vue « Titres likés » n’a pas de route.** `#/likes` est déclaré vers `library` dans
  `static/js/router.js`, alors que `LikedView` est monté sous le nom `liked` dans `static/js/app.js`.
  Le parcours du like ouvre `#/likes` et constate « Bibliothèque » : le like est prouvé par l’API et
  par la bibliothèque (qui est la liste des titres aimés), pas par une vue « Aimés » qui reste
  inatteignable. `static/` est hors de ce lot, le défaut n’est pas corrigé.
- **La feuille d’import peut perdre un chemin saisi trop tôt.** Son premier listage du dossier
  personnel arrive après l’ouverture et réécrit le champ. Un humain le voit et attend la liste ; le
  script attend désormais `.folder-list` avant de remplir. Défaut d’interface mineur, non corrigé.
- **Le like d’album ne fait pas suivre les titres**, contrairement à ce que le brief laisse entendre.
  C’est une décision du produit, tenue par
  `tests/test_library.py::test_an_album_is_liked_for_itself_independently_of_its_tracks`. Le parcours
  fige ce comportement et le signale, il ne le contourne pas.

## Hors de portée

- **Téléchargement** (recherche d’un titre absent, file de téléchargement, apparition dans la
  bibliothèque) et **paroles synchronisées** : ils demandent YouTube Music et Deezer. Les tests
  unitaires les tiennent avec des clients simulés (`tests/test_downloader.py`, `tests/test_lyrics.py`).
- **Catalogue distant** : le parcours de recherche ne juge que les résultats locaux ; ouvrir une fiche
  `/disque/<id>`, choisir une version ou aimer un album absent n’est pas couvert.
- **Copie de la vraie bibliothèque** et **iPhone réel** : le lot ne couvre que la bibliothèque fictive.
- `scripts/qa_capture.js` n’a pas été relancé, comme demandé. `scripts/qa_flow_library.js`, antérieur,
  cite des libellés de feuilles qui n’existent plus (« Garder le morceau », « Retirer des titres
  likés ») ; il n’a pas été relancé ni modifié.
