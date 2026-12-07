# Vérification

Une ligne par point du jalon 12 de `docs/ROADMAP.md`, avec la preuve et la date. Trois états :
**fait** (mesuré), **écart** (mesuré et contraire à ce qu’on croyait), **non fait**.

Dernière passe : 7 décembre 2026, version 0.3.16, sur cette machine.

## R3. Les tests protègent-ils vraiment ? — fait pour trois règles

Méthode : casser la règle dans le code, lancer le test censé la protéger, vérifier qu’il échoue,
restaurer (`git checkout`). Un test qui passe avec la règle retirée ne protège rien.

| Règle cassée | Ce qui a été retiré | Résultat | Verdict |
|---|---|---|---|
| Un titre d’album aimé échappe à la rétention | la clause `AND COALESCE((SELECT liked FROM albums …), 0) = 0` (`follows.py`) | `test_retention_covers_every_passing_listen` **échoue** (1 échec, 3 passent) | protégé |
| La grille ne montre que les albums aimés | les deux `al.liked = 1` (`library.py`) | **3 tests échouent** dans `test_library.py`, dont `test_an_album_is_liked_for_itself_independently_of_its_tracks` | protégé |
| Le Wi-Fi local reste fermé par défaut | la condition `lan_access(app)` dans `client_allowed` (`access.py`) | **2 tests échouent** dans `test_access.py`, dont `test_lan_opens_with_the_setting` | protégé |

Code restauré après chaque essai : `git status` ne montre aucun fichier de code modifié. Les 531 tests
repassent au vert.

Les trois règles restantes ont été traitées le 7 décembre, chacune avec sa preuve de mutation.

- **La disponibilité d’un titre** (`melos/availability.py`). `tests/test_availability.py` : retirer
  la comparaison avec le seuil fait échouer deux tests (le titre reste grisé après le délai) ;
  remplacer par `None` le verdict faux en fait échouer trois.
- **Le refus d’écriture venue d’un autre site** (`melos/server.py`, `bad_origin`). Retirer le
  contrôle laisse réellement une page étrangère créer une playlist (200 au lieu de 403), et le test
  le dit. Le même garde couvre `Sec-Fetch-Site: cross-site` et `Origin: null`.
- **L’interdiction de supprimer un fichier non géré** (`models.can_delete_file`). Autoriser tout
  envoie un fichier importé à la corbeille ; ne garder que le dossier musique refuse le fichier
  géré d’ailleurs. Les deux mutations échouent sur le même test.

Deux défauts trouvés en chemin, et corrigés : la file de lecture ne consulte jamais la disponibilité
(seul l’affichage grise le titre, aucun test ne pouvait donc porter sur la file), et deux formats
d’horodatage cohabitaient (`…Z` pour les constats, `…+00:00` pour le seuil), ce qui rendait un
constat expiré encore frais pendant une seconde.

## R4. Les migrations ne perdent-elles rien ? — fait le 7 décembre

`tests/test_migrations.py` fabrique une base de chaque schéma de 1 à 8 à partir du DDL de l’époque
(recopié de l’historique Git dans `tests/fixtures/schemas/`), la peuple (titres importés et téléchargés,
aimés ou non, écoutes, playlists, réglages, suivis), migre jusqu’au schéma courant et compare ligne par
ligne. Il vérifie aussi l’effet propre de chaque migration et qu’une seconde initialisation ne change rien.

| Règle cassée | Résultat |
|---|---|
| Mise à jour des albums aimés (migration 8) retirée | 7 échecs (v1 à v7) |
| Copie du titre dans les écoutes (migration 5) retirée | 4 échecs (v1 à v4) |
| Suppression de la table des playlists à règles (migration 9) retirée | 9 échecs |

Limite : le schéma 2 a existé sur cinq commits avec un DDL différent ; seul le dernier est testé. Une
base née d’un commit intermédiaire ne manque que de tables que l’initialisation recrée.


**Ajout du 7 décembre, après la vague 3.** Le schéma 13 a sa base de référence
(`tests/fixtures/schemas/v13.sql`, 34 objets, générée depuis une base neuve et non recopiée), et une
migration 14 factice prouve qu’une version suivante s’y applique sans perte. Un nouveau test,
`test_every_migrated_base_ends_like_a_fresh_one`, exige que chaque version migrée ait la structure
d’une base neuve : colonnes, contraintes, clés étrangères, index.

Ce test a révélé que les références 5 à 8 décrivaient une table `plays` qu’aucune vraie base n’a
jamais eue (suppression d’un titre en cascade sur ses écoutes, sans copie du titre). Le code publié
fait passer toute base neuve par la migration 5 : vérifié en lançant `db.init` sur chacun des huit
commits sources, et sur la base réelle du Mac en lecture seule (schéma 8, `ON DELETE SET NULL`). Les
quatre fichiers sont corrigés, le seul écart mesuré. Remettre l’ancienne règle dans `v8.sql` fait
échouer le test en nommant la table.
## R1, R2, R5, R6, R7, R8 — non fait

| Point | État | Ce qu’il faut |
|---|---|---|
| R1 Contrat des routes | non fait | Comparer `docs/contrat.md` au code route par route, et un test par code d’erreur |
| R2 Parcours de l’interface | partiel | Les parcours de `scripts/qa_flow_*.js` couvrent le like, la bibliothèque et le suivi ; la création de playlist, l’ajout de titres, les paroles et l’import restent à scripter |
| R5 Interface sans débordement | fait pour 30 routes × 2 tailles (dernière passe : 0 débordement, 0 erreur JS), à refaire après chaque passe de design |
| R6 Les textes disent la vérité | non fait | Balayer `document.body.innerText` sur chaque route et lister les écarts ; dépend de C-18 et C-32 |
| R7 iPhone réel | **fait sauf un point** | Constats d’Aurélien le 7 décembre : PWA installée depuis l’adresse HTTPS du tailnet, ouverture sans le Mac, **commandes de l’écran verrouillé fonctionnelles**, **réponse en 4G** au domicile. Reste la reprise après un appel entrant, à essayer une fois ; et l’usage loin du domicile |
| R8 Les releases s’installent | non fait dans cette passe | Installer un DMG neuf, puis mettre à jour depuis la version précédente par Réglages › Version |

## Ce que cette passe a produit

Trois règles sensibles sont confirmées protégées par leurs tests, avec la preuve par échec. Un écart
est ouvert sur les migrations (R4), et il se corrige en écrivant des bases de test de chaque version.
Le reste du jalon 12 n’a pas été abordé ici.


## Relecture des données du 7 décembre

Relecture du code serveur écrit le 7 décembre qui détruit ou réécrit des données : fusion d’artistes,
relier un fichier, suppression et corbeille, import relié au catalogue, sauvegarde et restauration,
migrations 9 à 13 et reprise des travaux. Chaque constat vient d’une sonde exécutée sur le code
d’avant (un test jetable qui affirmait le défaut et passait) ou d’une lecture, dit dans la colonne
« Preuve ». Gravité : **perte** (une donnée disparaît ou est écrasée sans retour), **faux** (l’écran ou
une réponse ment), **fragile** (rien de cassé, une modification voisine le casserait). Les tests des
corrections sont dans `tests/test_revue_donnees.py`.

| Id | Où | Ce qui peut arriver | Gravité | Preuve | État |
|---|---|---|---|---|---|
| V1 | `edit.py:405` `merge_artists` | Fusionner deux artistes qui ont chacun un album du même nom efface le like, la pochette choisie, l’année et l’identifiant catalogue de l’album absorbé | perte | sonde : like 1 → 0, pochette choisie → aucune | corrigé |
| V2 | `edit.py:426` `merge_artists` | Si les deux artistes étaient suivis, le suivi de l’ancien est supprimé, et ses sorties du Radar avec lui (cascade) ; l’aperçu n’en dit rien | perte | sonde : suivis 111 et 444 → 444 seul, 1 sortie du Radar → 0 ; `test_merge_keeps_a_single_follow_when_both_artists_were_followed` fige ce comportement | à décider |
| V3 | `edit.py:310` `update_album` | Changer l’artiste d’un album réécrit l’artiste et le crédit de tous ses titres : sur une compilation, chaque interprète et chaque « feat. » devient l’artiste de l’album | perte | sonde : « Artiste A feat. C » et « Artiste B » → « VA » et « VA » ; le contrat prescrit la règle | à décider |
| V4 | `library.py:1353` `remove_album` | La corbeille refuse un fichier au milieu d’un album : la réponse dit « Rien n’a été supprimé » alors que les autres morceaux sont partis et leurs lignes effacées | faux | sonde : 500 « Rien n’a été supprimé », 1 ligne sur 3 restante | corrigé |
| V5 | `library.py:720` `_apply_catalogue_album` | Un fichier relu d’un album pas encore relié au catalogue fait remplacer la pochette choisie à la main par celle du catalogue ; si l’album rejoint la fiche d’un téléchargement, la pochette choisie disparaît avec la fiche | perte | test rouge avant correction (`catalogue.jpg` au lieu de `choisie.png`, deux cas) | corrigé |
| V6 | `library.py:540` `album_title_matches` | « Greatest Hits » se relie à « Greatest Hits II », « Best Of » à « Best Of Vol 2 » : identifiant, pochette et année d’un autre album ; si une fiche porte déjà cet identifiant, les titres importés la rejoignent et l’album importé s’efface | faux | sonde : `album_title_matches` vrai sur les deux paires | à décider |
| V7 | `library.py:328` `_write_batch` | Un fichier modifié sur le disque puis réimporté écrase les corrections faites dans Melos (titre, artiste, album, année, numéro), défait une fusion pour ses titres et réaime un album désaimé | perte | sonde : « Corrigé », piste 7 → « Cime », piste 1 ; album désaimé → aimé | à décider |
| V8 | `routes/jobs.py:41` `resume_job` | Un import de plusieurs dossiers ou fichiers interrompu ne se relance pas : la reprise lisait le libellé « <premier> et N autres », qui n’est pas un chemin, et répondait « Chemin introuvable » à la notice qui la proposait | faux | sonde : 422 `path_invalid` | corrigé |
| V9 | `backup.py:270` `verify` | Une archive dont un chemin de pochette sort du dossier était refusée après le remplacement de la base : « restauration refusée » sur une bibliothèque déjà restaurée | faux | sonde : titres de l’archive en base après le refus | corrigé |
| V10 | `health.py:268` `_write_relink` | Un titre relié à un autre fichier (autre encodage) garde le niveau sonore mesuré sur l’ancien : le nivèlement applique le gain d’un fichier qui n’est plus lu | faux | sonde : `loudness` −9,0 gardé après changement de taille | corrigé |
| V11 | `models.py:212`, `playlists.py:28` | Un titre arrivé après le choix d’une pochette d’album (import, téléchargement, fichier relu) affiche sa propre image sur la fiche album et dans la mosaïque des playlists ; le contrat dit que les titres suivent la pochette choisie | faux | sonde : « Brume » en `integree.jpg` sous un album verrouillé | corrigé |
| V12 | `stats.py:50, 57, 137, 164` | Choisir la pochette d’un album efface celle de ses titres ; le bilan, qui ne lisait que la pochette du titre, les montre ensuite sans image (titres, artistes, révélation, obsessions) | faux | test rouge avant correction (`None`) | corrigé |
| V13 | `models.py:164` `prune_orphans` | Supprimer le dernier titre d’un artiste le retire en silence de chaque mix personnalisé où il figurait (cascade de `custom_mix_artists`) ; un retéléchargement ne l’y remet pas | perte | sonde : mix A + B → A | à décider |
| V14 | `db.py:433` migration 9 | Le premier lancement de la version qui porte le schéma 9 supprime les playlists à règles sans archive préalable ; la notice dit combien, pas lesquelles. Le schéma 8 est le dernier publié (0.3.16) : rien n’est encore parti | perte (décidée, D1) | lecture, `git show v0.3.16:melos/db.py` | à décider |
| V15 | `backup.py:157` `prune` | Cinq sauvegardes manuelles d’affilée, ou une restauration (son archive de sécurité compte), font partir les hebdomadaires : un défaut remarqué tard n’a plus de version saine | fragile | lecture | noté |
| V16 | `models.py:366` `can_delete_file` | Un lien symbolique hors du dossier musique qui pointe dans le dossier est jugé supprimable : c’est le lien qui part à la corbeille, le fichier reste | fragile | sonde : la corbeille reçoit le chemin du lien | noté |
| V17 | `health.py:224`, `289` | Le contrôle « fichier déjà pris » se fait hors de la transaction d’écriture : deux reliures simultanées donnent un 500 (même chemin) ou deux fiches sur le même fichier réel (lien symbolique) | fragile | lecture | noté |
| V18 | `health.py:264` | Relier un titre géré (`managed = 1`) à un fichier posé par l’utilisateur dans le dossier musique garde `managed = 1` ; si le dossier musique change, ce fichier reste supprimable | fragile | lecture | noté |
| V19 | `library.py:449` `start_import` | « Import en cours ? » puis écriture de l’état : deux demandes simultanées (deux reprises, par exemple) lancent deux imports | fragile | lecture | noté |
| V20 | `backup.py:325` `restore` | La restauration n’attend ni un import ni le planificateur ; et si `db.init` échoue après le remplacement, la base reste non migrée, le retour passe par l’archive de sécurité, à la main | fragile | lecture | noté |
| V21 | `edit.py:392` `merge_artists` | Les lectures de la fusion précèdent l’ouverture de la transaction d’écriture (BEGIN différé de `sqlite3`) : un album créé entre-temps donne un 500, sans rien perdre | fragile | lecture | noté |
| V22 | `db.py:336` `init` | `executescript(FTS_SYNC)` valide les migrations avant `user_version` : une interruption entre les deux les rejoue. Les migrations actuelles le supportent ; une migration future non rejouable casserait | fragile | `_migrate(conn, 0)` rejoué sur des bases v1, v5 et v8 migrées : comptes identiques ; `test_migrations` le vérifie sur bases peuplées | noté |
| V23 | `library.py:1103` `_remember_album` | Le verrou de pochette est lu avant l’appel réseau et l’écriture vient après : une pochette choisie pendant l’appel peut être remplacée | fragile | lecture | noté |
| V24 | `health.py:155` `forget_missing` | Un disque débranché rend tous ses titres « introuvables » ; les oublier retire aussi leurs places dans les playlists (cascade). Relier les aurait gardées | fragile | lecture | noté |
| V25 | `covers.py:236` `set_album_cover` | Choisir une pochette met à vide celle de chaque titre de l’album, et rien ne déverrouille : l’image intégrée d’un titre ne revient qu’en relisant son fichier | fragile | lecture | noté |

Le compte exact, vérifié ligne à ligne le 7 décembre : **25 constats**, dont **8 corrigés** (V1, V4, V5,
V8, V9, V10, V11, V12), **6 à décider** (V2, V3, V6, V7, V13, V14) et **11 notés fragiles** (V15 à V25).

### Les options des constats à décider

- **V2** (a) garder les deux suivis sur l’artiste gardé (rien ne s’efface, la liste des suivis montre les
  deux) ; (b) garder la suppression et l’annoncer dans l’aperçu de fusion.
- **V3** (a) ne réécrire que les titres dont l’artiste était celui de l’album ; (b) garder la règle et
  l’annoncer avant d’appliquer.
- **V6** (a) n’admettre la contenance que si les mots en plus sont des mentions d’édition ; (b) exiger
  aussi un nombre de pistes proche ; (c) garder la règle actuelle.
- **V7** (a) une ligne corrigée dans Melos garde ses corrections, les tags ne remplissent que le vide
  (il faut marquer les champs édités : une migration) ; (b) garder « le fichier fait foi ».
- **V13** (a) `prune_orphans` épargne les artistes d’un mix comme ceux qui sont suivis ; (b) garder, et
  le dire au moment de supprimer.
- **V14** (a) écrire une archive de la base avant toute migration qui supprime une table ; (b) garder,
  D1 assumée.

### Les corrections et leur mutation

Méthode : `mutation_probe.py` casse la règle dans le code, lance `tests/test_revue_donnees.py`,
constate l’échec, remet le fichier à l’octet près et relance.

| Id | Mutation | Résultat |
|---|---|---|
| V1 | retirer `models.absorb_album` de `merge_artists` | 1 échec, puis vert |
| V4 | neutraliser le message partiel (`if deleted:` → `if False:`) | 1 échec, puis vert |
| V5 | rendre `cover = COALESCE(?, cover)` sans la garde `cover_locked` | 2 échecs, puis vert |
| V5 | retirer `models.absorb_album` du rattachement à une autre fiche | 1 échec, puis vert |
| V8 | relancer par le libellé (`len(paths) > 99`) | 2 échecs, puis vert |
| V9 | retirer le contrôle des chemins de `verify` | 1 échec, puis vert |
| V10 | ne jamais remettre la mesure à zéro ; puis la remettre toujours | 1 échec chacune, puis vert |
| V11 | neutraliser `cover_locked` dans `TRACK_COVER_SQL` | 2 échecs, puis vert |
| V12 | revenir à `t.cover` seul dans le bilan | 1 échec, puis vert |

Suite complète après la dernière correction : 1200 tests passés, 1 ignoré.

### Ce qui a été vérifié et tient

- Une fusion est une seule transaction ; un artiste fusionné dans lui-même est refusé (422), un artiste
  supprimé entre l’aperçu et l’application rend 404. Titres, écoutes et playlists gardent leurs
  identifiants, le bilan regroupe par artiste à travers les titres : la fusion s’y voit aussitôt.
- Relier refuse un fichier déjà pris par une autre fiche, lien symbolique compris ; relier ne pose
  jamais `managed = 1` et n’ouvre aucun fichier en écriture (test existant).
- Aucun chemin ne supprime un morceau sans passer par la corbeille (recherche de `unlink`, `remove`,
  `rmtree`, `replace` : seuls les fichiers temporaires de Melos, le cache de pochettes et les archives
  de sauvegarde) ; une corbeille qui refuse garde la ligne.
- Le catalogue ne remplit que le vide pour le numéro de piste, le disque et l’année.
- La restauration vérifie l’archive (manifeste, intégrité, schéma plus récent refusé) avant l’archive de
  sécurité ; la rétention garde les cinq plus récentes par date de fichier.
- Les migrations 9 à 13 sont additives sauf la 9 (V14) ; une reprise d’import sur un dossier qui a
  changé importe ce qui a changé et compte le reste « inchangé ».
