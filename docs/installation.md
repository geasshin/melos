# Installation

Ce document répond à une seule question : ce que publie la release s’installe-t-il ? Passe du
7 décembre 2026 sur cette machine (macOS 27.0, build 26A428, arm64), avec la release
[v0.4.0](https://github.com/geasshin/melos/releases/tag/v0.4.0) du dépôt public `geasshin/melos`.

Méthode : les trois fichiers de la release sont téléchargés par `gh`, les sommes sont comparées au
fichier publié et aux empreintes calculées par GitHub, le DMG est monté, l’application est copiée par
`ditto` dans un dossier jetable, puis lancée sur le port 8659 avec des données et un dossier musique
jetables (`MELOS_PORT`, `MELOS_DATA`, `MELOS_MUSIC`). Aucune action n’a visé `/Applications` ni le
port 8642. Le geste d’installation lui-même (DMG, glisser dans Applications, premier lancement) est
décrit dans `docs/RELEASE.md` ; ce document-ci ne fait que le vérifier.

## Ce qui a été vérifié

| Point | Commande | Résultat |
|---|---|---|
| Fichiers publiés | `gh release download v0.4.0 --repo geasshin/melos --pattern 'Melos-0.4.0*' --pattern SHA256SUMS` | trois fichiers : `Melos-0.4.0.dmg` 54 985 898 octets, `Melos-0.4.0-macos.zip` 31 398 824 octets, `SHA256SUMS` 170 octets |
| Somme du DMG | `shasum -a 256 Melos-0.4.0.dmg` | `81b57691…0aad2`, identique à `SHA256SUMS` et à l’empreinte GitHub de l’asset |
| Somme du zip | `shasum -a 256 Melos-0.4.0-macos.zip` | `13e13a48…276fa`, identique aux deux |
| Somme du fichier de sommes | `shasum -a 256 SHA256SUMS` | `239be04d…05eeb`, identique à l’empreinte GitHub de l’asset |
| Montage | `hdiutil attach Melos-0.4.0.dmg -nobrowse -readonly -mountpoint <jetable>` | CRC vérifiés par `hdiutil` ; volume `Melos` monté en lecture seule ; contenu : `Melos.app` et lien `Applications → /Applications` |
| Identité du bundle | `plutil -p Melos.app/Contents/Info.plist` | `fr.aurelientrouble.melos`, `CFBundleShortVersionString` 0.4.0, `LSMinimumSystemVersion` 13.0 |
| Architecture | `lipo -archs Melos.app/Contents/MacOS/Melos` | `arm64` seulement (pas de tranche Intel) |
| Signature | `codesign -dv --verbose=4 Melos.app` | `flags=0x2(adhoc)`, `Signature=adhoc`, `TeamIdentifier=not set`, 2 993 fichiers scellés |
| Vérification de signature | `codesign --verify --deep --strict --verbose=2 Melos.app` | `valid on disk` et `satisfies its Designated Requirement`, code de sortie 0 |
| Gatekeeper | `spctl -a -vvv -t exec Melos.app` | `rejected`, code de sortie 3 (`spctl --status` dit `assessments enabled`) |
| Contrôle pré-distribution | `syspolicy_check distribution Melos.app` | `Adhoc Signed App` (Warning) et `Notary Ticket Missing` (Fatal), code de sortie 70 |
| Quarantaine | `xattr -l` sur les fichiers téléchargés, l’app montée et l’app copiée | fichiers et copie : aucune `com.apple.quarantine`, seulement `com.apple.provenance` ; l’app montée n’a aucun attribut étendu |
| Copie | `ditto mnt/Melos.app app/Melos.app` | 86 Mo, signature toujours valide après copie |
| Lancement | `env MELOS_PORT=8659 MELOS_DATA=<jetable> MELOS_MUSIC=<jetable> app/Melos.app/Contents/MacOS/Melos` | coque lancée, enfant `python3 -m melos --host 0.0.0.0 --port 8659`, écoute sur 8659, données écrites dans le dossier jetable |
| État du serveur | `curl -s http://127.0.0.1:8659/api/health` | 200, `version` 0.4.0, `port` 8659, dossiers jetables, en-tête `Server: Melos/0.4.0 Python/3.13.18` |
| Page servie | `curl -s http://127.0.0.1:8659/` et `/css/melos.css` | 200, `<title>Melos</title>`, feuille de style 76 058 octets |
| Mise à jour, état | `GET /api/update` | `current` 0.4.0, `latest` v0.4.0, `available` false, `bundled` true |
| Mise à jour, contrôle réel | `POST /api/update/check` | même état, `checked_at` à l’instant du contrôle, aucune erreur |
| Garde-fou d’installation | `POST /api/update/install` | 422 `update_refused`, « Aucune version plus récente à installer. » ; le bundle jetable est resté intact (même date de binaire, aucun `Melos.app.old`) |
| Archive de mise à jour | `ditto -x -k Melos-0.4.0-macos.zip <jetable>` puis `codesign --verify --deep --strict` | 3 283 fichiers, liens `python → python3.13` préservés, signature valide, Python 3.13.18 relancé depuis le bundle extrait |
| Cohérence DMG et zip | `diff -rq app/Melos.app zip/Melos.app` | aucun écart |

## Les sommes

```
$ cat SHA256SUMS
81b57691c6dc0eedf76c96d78d3e33aa9d9f8425fb7872025d584e48dbc0aad2  Melos-0.4.0.dmg
13e13a482ac9d2fbee64c44c10a746d2649e6df1f5f647a3f61f2a3e2a4276fa  Melos-0.4.0-macos.zip

$ shasum -a 256 Melos-0.4.0.dmg Melos-0.4.0-macos.zip
81b57691c6dc0eedf76c96d78d3e33aa9d9f8425fb7872025d584e48dbc0aad2  Melos-0.4.0.dmg
13e13a482ac9d2fbee64c44c10a746d2649e6df1f5f647a3f61f2a3e2a4276fa  Melos-0.4.0-macos.zip

$ shasum -a 256 SHA256SUMS
239be04d64291e23fe4534e72be3aee15351289baaeb317619a04a988e205eeb  SHA256SUMS
```

GitHub publie aussi une empreinte par asset (`gh release view v0.4.0 --json assets`) :
`sha256:81b57691…aad2` pour le DMG, `sha256:13e13a48…76fa` pour le zip,
`sha256:239be04d…5eeb` pour `SHA256SUMS`. Les trois concordent avec les fichiers téléchargés, et les
deux lignes de `SHA256SUMS` concordent avec les fichiers qu’elles nomment.

## La signature, mot pour mot

`syspolicy_check` affiche une ligne de progression par tranche de 30 Ko lue ; ces lignes sont
retirées ici, le reste est tel quel.

```
$ codesign -dv --verbose=4 Melos.app
Executable=…/Melos.app/Contents/MacOS/Melos
Identifier=fr.aurelientrouble.melos
Format=app bundle with Mach-O thin (arm64)
CodeDirectory v=20400 size=2353 flags=0x2(adhoc) hashes=67+3 location=embedded
Hash type=sha256 size=32
CandidateCDHash sha256=0e9b241f40a1a80dda8f0f24785cb57fa3704ff9
CDHash=0e9b241f40a1a80dda8f0f24785cb57fa3704ff9
Signature=adhoc
Info.plist entries=17
TeamIdentifier=not set
Sealed Resources version=2 rules=13 files=2993
Internal requirements count=0 size=12
```

```
$ codesign --verify --deep --strict --verbose=2 Melos.app
Melos.app: valid on disk
Melos.app: satisfies its Designated Requirement
$ echo $?
0
```

```
$ spctl -a -vvv -t exec Melos.app
Melos.app: rejected
$ echo $?
3
```

```
$ syspolicy_check distribution Melos.app
Only one signature found in …/Melos.app, skipping dual signature check
App has failed one or more pre-distribution checks.
---------------------------------------------------------------
Adhoc Signed App
    Severity: Warning
    Full Error: This app is adhoc signed. While it may run locally, adhoc
        signed apps are not suitable for distribution.
    Type: Distribution Error
    Suggested Fix: Sign the app with a valid Developer ID certificate for
        distribution.

Notary Ticket Missing
    File: …/Melos.app
    Severity: Fatal
    Full Error: A Notarization ticket is not stapled to this application.
    Type: Distribution Error
---------------------------------------------------------------
$ echo $?
70
```

Traduction des trois verdicts, sans les confondre :

- **La signature est valide.** `codesign --verify --deep --strict` passe, y compris sur les Mach-O
  imbriqués (Python embarqué, `site-packages`) : `flags=0x2(adhoc)`, `TeamIdentifier=not set`. C’est
  la signature ad hoc attendue par `desktop/build.sh`, pas une signature Developer ID.
- **Gatekeeper refuse l’application.** `spctl` répond `rejected` : une signature ad hoc n’identifie
  aucun développeur et le bundle n’est pas notarié, donc macOS refuse par défaut. Le premier
  lancement passe par clic droit sur Melos puis **Ouvrir**, comme le dit déjà `docs/RELEASE.md`.
  C’est le sujet de E3 (notarisation), hors de ce lot.
- **Le contrôle de signature de la mise à jour passe.** `melos/updates.py` vérifie le bundle
  téléchargé avec `codesign --verify --deep` avant de le poser ; sur le bundle extrait du zip publié,
  cette commande renvoie 0. La mise à jour automatique ne bute donc pas sur la signature ad hoc.

## Le lancement, relevés bruts

L’application est lancée depuis le Terminal, pas par `open` : le port et les dossiers jetables passent
par l’environnement du processus, et `open` ne transmet pas de variables sans toucher à
l’environnement global de la session.

```
$ curl -s http://127.0.0.1:8659/api/health
{"ok":true,"app":"Melos","version":"0.4.0",
 "data_dir":"…/install-qa/data","music_dir":"…/install-qa/music","port":8659}

$ curl -s http://127.0.0.1:8659/api/update
{"current":"0.4.0","latest":"v0.4.0","available":false,
 "url":"https://github.com/geasshin/melos/releases/tag/v0.4.0",
 "notes":"Full Changelog: https://github.com/geasshin/melos/compare/v0.3.16...v0.4.0",
 "published_at":"2026-12-07T16:50:45Z","checked_at":"2026-12-07T17:04:05Z",
 "error":null,"bundled":true,"repo":"geasshin/melos","job":null}
```

Journal du serveur lancé depuis le bundle installé :

```
2026-12-07 18:03:51,383 INFO melos.db: Contrôle d’intégrité de la base : ok
2026-12-07 18:03:51,513 INFO melos: Melos 0.4.0 sur http://127.0.0.1:8659 (écoute 0.0.0.0), données …/install-qa/data
2026-12-07 18:03:51,764 INFO melos.updates: update check: current 0.4.0, latest v0.4.0
```

La version annoncée par l’application installée est donc 0.4.0 à trois endroits (en-tête HTTP,
`/api/health`, `Info.plist`), et `/api/update` répond `available: false` avec `latest: v0.4.0` : une
application à jour ne propose rien à installer.

## Ce qui n’est pas vérifié

- **Le vrai iPhone.** Aucune ouverture de la PWA installée depuis cette release dans Safari iOS,
  aucune lecture écran verrouillé. Le parcours téléphone (Tailscale, PWA installée, écran verrouillé)
  n’a pas été refait.
- **La mise à jour en place qui remplace le bundle.** Aucune version plus récente que 0.4.0 n’existe,
  donc `POST /api/update/install` refuse par conception et le script `SWAP_SCRIPT` n’a pas tourné.
  Le remplacement d’un `Melos.app` par un autre reste couvert par `tests/test_updates.py`, pas par
  une release réelle.
- **Le premier lancement par double-clic dans le Finder.** Le téléchargement par `gh` ne pose pas
  `com.apple.quarantine` (seulement `com.apple.provenance`). Un téléchargement par Safari en poserait
  un, et Gatekeeper refusant déjà la signature ad hoc, le chemin réel est clic droit puis Ouvrir.
  Ce dialogue n’a pas été ouvert : l’application a été lancée depuis le Terminal, sans passer par
  LaunchServices.
- **L’installation par glisser-déposer dans `/Applications`.** L’application a été copiée par `ditto`
  dans un dossier jetable. Au moment du test, `/Applications/Melos.app` n’existait pas sur cette
  machine, rien n’écoutait sur le port 8642 et aucun LaunchAgent `fr.aurelientrouble.melos.server`
  n’était chargé : la coexistence avec une installation réelle n’a donc pas pu être observée.
- **Les autres macOS et les Mac Intel.** Testé sur macOS 27.0 (build 26A428), arm64 seulement ; le
  binaire n’a pas de tranche x86_64 et `LSMinimumSystemVersion` vaut 13.0.
- **L’écran Réglages › Version.** Le contrat `/api/update` est vérifié, l’affichage dans la fenêtre
  ne l’est pas.

## Une observation d’arrêt

Le serveur enfant ne meurt pas avec la coque quand celle-ci reçoit un `SIGTERM` : quatre secondes
après l’arrêt de la coque, le Python écoutait encore sur 8659 et il a fallu l’arrêter à la main.
L’arrêt par le menu de l’application n’a pas été exercé, donc ce document ne dit pas si ⌘Q arrête le
serveur. Rien à corriger dans ce lot, mais à savoir pour toute QA qui tue la coque par signal.
