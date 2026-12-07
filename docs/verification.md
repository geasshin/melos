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

À faire dans cette catégorie : la disponibilité d’un titre (`unavailable_tracks`), le refus
d’écriture quand l’en-tête `Origin` désigne un autre site, et l’interdiction de supprimer un fichier
non géré par Melos. Ce sont les trois règles dont la casse aurait le plus de conséquences.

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
