# Publier une version

Une release GitHub se crée en poussant un tag. Cette page dit comment, ce que fait le robot, et comment vérifier.

## Le geste normal

```bash
./scripts/release.sh 0.2.0          # version choisie
./scripts/release.sh patch          # 0.1.0 → 0.1.1
./scripts/release.sh minor          # 0.1.0 → 0.2.0
```

**Quel numéro choisir.** Décidé par Aurélien le 7 décembre 2026, et la session ne le change pas :

- **Le train courant est `0.4.x`** : `0.4.1`, `0.4.2`, `0.4.3`, une release par lot vérifié. C’est
  `patch`, sans exception, aussi longtemps qu’il ne demande pas autre chose.
- **Le passage à `0.5`, puis à la 1.0, est sa décision seule.** Aucun script ne le déclenche, aucun
  nombre de commits ne l’impose. La 0.4.0 a été coupée à la main le 7 décembre, en même temps que la
  règle : avant elle, le train était en `0.3.x`.

Sans cette règle, on atteint la 1.0 en une semaine.

Le script vérifie que tu es sur `main`, que l’arbre Git est propre et aligné avec `origin/main`, écrit la version dans `melos/__init__.py`, lance les tests, commit, pose le tag annoté `v0.2.0`, puis pousse le commit et le tag. Deux minutes plus tard, la release est en ligne.

Il refuse de publier si un test échoue. C’est volontaire : une release est une promesse d’installation.

## Ce que fait GitHub Actions

`.github/workflows/release.yml`, à chaque tag `v*` :

1. vérifie que le tag correspond à `__version__` ;
2. installe Python 3.13 avec uv ;
3. lance les 219 tests ;
4. construit `Melos.app` (Python 3.13 embarqué), le DMG et le zip ;
5. vérifie les sommes SHA-256 des fichiers produits ;
6. crée la release `vX.Y.Z` avec le DMG, le zip et `SHA256SUMS`, et des notes générées depuis les commits.

Le workflow peut aussi se lancer à la main (onglet **Actions** › Release › Run workflow), mais sans tag il échoue à la première étape : c’est un garde-fou, pas un mode normal.

## Vérifier une release

```bash
gh run watch                       # suivre le job en cours
gh release view v0.2.0             # titre, fichiers, notes
curl -sL https://api.github.com/repos/geasshin/melos/releases/latest | head -20
```

Sur la page de la release, le DMG se télécharge par un simple clic : c’est le chemin d’installation pour un appareil neuf.

## Comment Melos se met à jour

Réglages › Version dans l’app macOS :

- **Vérifier les mises à jour** interroge l’API GitHub et compare à la version installée ;
- si une version plus récente existe, **Installer et relancer Melos** télécharge le zip, vérifie sa somme SHA-256, le décompresse avec `ditto`, vérifie la signature, écrit un script qui attend la fermeture de l’app, remplace `Melos.app` (avec restauration en cas d’échec) et relance l’app.

Le contrôle se fait aussi une fois par ouverture des réglages, au plus une fois par heure. Aucune mise à jour ne s’installe sans clic.

En ligne de commande (hors application), la mise à jour est `git pull` puis `bash desktop/build.sh`. L’app le dit à la place du bouton.

## Quand GitHub Actions ne donne pas de machine macOS

Arrivé deux fois le 10 décembre 2026 : le job reste `queued` sans runner, et au bout de trente
minutes GitHub l’annule lui-même (`timeout-minutes: 30`), ce qui ressemble à un échec du build sans
en être un. Le statut public de GitHub peut dire « operational » : c’est la capacité macOS de leurs
runners, pas notre configuration.

Trois tentatives suffisent. Ensuite, le paquet se construit ici, avec exactement le script du
workflow :

```bash
bash desktop/build.sh                        # dist/ : .app, .dmg, .zip, SHA256SUMS
cd dist && shasum -a 256 -c SHA256SUMS       # les deux fichiers doivent répondre OK
defaults read "$PWD/Melos.app/Contents/Info.plist" CFBundleShortVersionString   # doit dire la version du tag
gh run cancel <id du run en file>            # sinon il publiera après coup et échouera
gh release create vX.Y.Z --title "Melos X.Y.Z" --notes-file /tmp/notes.md \
  dist/Melos-X.Y.Z.dmg dist/Melos-X.Y.Z-macos.zip dist/SHA256SUMS
```

La note de release dit que le paquet a été construit ici, et pourquoi. `main` a déjà été poussée par
`release.sh` avant l’échec : le tag existe, il ne reste que les actifs à joindre.

## Si le job échoue

- **« Le tag ne correspond pas à __version__ »** : le tag a été posé à la main sans changer la version. `git tag -d vX.Y.Z`, corriger, recommencer avec le script.
- **Tests en échec** : le job s’arrête avant de construire. Corriger, puis relancer la release avec une version de correctif.
- **« invalid destination for symbolic link in bundle »** : `desktop/build.sh` a embarqué un Python non autonome. Il doit choisir le `cpython-3.13.*` de `uv python dir`, jamais le `.venv` du dépôt.
- Une release publiée ne se supprime pas sans laisser de trace : `gh release delete vX.Y.Z --cleanup-tag` si elle est fausse, puis une nouvelle version. Éviter de réutiliser le même numéro.

## Première installation sur un Mac neuf

1. Télécharger `Melos-X.Y.Z.dmg` depuis la page des releases.
2. Ouvrir le DMG, glisser Melos dans Applications.
3. Premier lancement : clic droit sur Melos › Ouvrir (l’app est signée ad hoc, pas notarisée par Apple). C’est voulu et définitif : pas de compte Apple développeur payant (décision du 8 décembre 2026), donc l’avertissement reste.
