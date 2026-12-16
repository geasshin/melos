# Contrat technique de Melos

Ce document fixe les interfaces que les modules doivent respecter. Il complète les docstrings des fichiers `melos/*.py`, qui donnent la signature exacte de chaque fonction. En cas de doute, la docstring du module fait foi pour sa fonction, ce document fait foi pour les formes JSON partagées.

## Architecture

Un seul processus Python 3.13 (`python -m melos`) :

- serveur HTTP de la bibliothèque standard (`ThreadingHTTPServer`, HTTP/1.1), routeur maison dans `melos/http.py` ;
- SQLite en WAL, une connexion courte par opération (`with app.db() as conn:`), jamais tenue pendant un appel réseau ;
- un fil de téléchargement (`downloader.DownloadWorker`), un fil de tâches quotidiennes (`scheduler.Scheduler`) ;
- l’interface est une PWA en fichiers statiques (`static/`), servie par le même processus au Mac (fenêtre de l’app macOS) et à l’iPhone (Wi-Fi ou Tailscale).

Dépendances d’exécution : `yt-dlp[default]`, `ytmusicapi`, `mutagen`. Rien d’autre. Les appels HTTP sortants (Deezer, Spotify, images) passent par `urllib` de la bibliothèque standard.

## Conventions

- Identifiants et code en anglais, messages destinés à l’utilisateur en français (avec l’apostrophe ’).
- Une route est une fonction `handler(req)` décorée par `@route("GET", "/api/...")` (`melos/http.py`). Elle rend un `dict` (JSON 200) ou lève `HttpError(status, message_fr, code)`.
- Erreur JSON : `{"error": {"code": "snake_case", "message": "Phrase en français."}}`.
- Horodatage : `db.now_iso()`, UTC, `YYYY-MM-DDTHH:MM:SSZ`.
- Les chemins de fichiers ne sortent jamais vers le client, sauf dans les réglages (dossier musique, dossier de données) et le navigateur de dossiers d’import.
- Toute image distante passe par `models.image_proxy_url(url)` → `/api/image?u=…`. Le client ne contacte jamais YouTube, Deezer ni Spotify.
- `app.config.network` faux (tests, `--offline`) : aucun appel réseau, les clients rendent vide ou lèvent l’erreur prévue.
- Un fichier importé ne se déplace, ne se renomme et ne se modifie jamais. Seuls les fichiers créés par Melos (`managed = 1`) ou situés dans le dossier musique peuvent être supprimés (`models.can_delete_file`).

## Inventaire des routes

La table des routes publiées, une ligne par route, tenue par `tests/test_contract_doc.py` : une route absente d’ici fait échouer la suite, comme un chemin cité qui n’existe plus. Le détail de chaque forme est plus bas, dans sa section.

### La bibliothèque

```text
GET /api/tracks                                 morceaux de la bibliothèque, tri et recherche locale (`q, sort, limit, offset`)
GET /api/tracks/<int:track_id>                  un morceau et sa forme complète
DELETE /api/tracks/<int:track_id>               retire un morceau, fichier compris si `delete_file` et si le fichier peut partir
POST /api/tracks/<int:track_id>/like            aime ou n’aime plus un morceau (`{liked}`) ; un retrait
                                                pose `removed_at` et l’envoie à la Corbeille, un like le rallume
GET  /api/trash                                 titres de la Corbeille, du plus récent au plus ancien
                                                (`{items: [Track + days_left], count, days}`)
POST /api/trash/purge                           vide la Corbeille (`{days?}` : 0 vide tout de suite)
POST /api/tracks/<int:track_id>/mute            masque un morceau ou le remet dans les propositions (`{muted}`)
POST /api/tracks/delete                         supprime une sélection (`{ids, delete_file}`), s’arrête au premier refus en disant combien sont déjà partis
GET /api/albums                                 albums de la bibliothèque (`?sort=`)
GET /api/albums/<int:album_id>                  fiche d’un album : pochette, année, titre par titre
GET /api/albums/<int:album_id>/tracklist        pistes d’un album du catalogue, avec pour chacune sa présence en bibliothèque
POST /api/albums/<int:album_id>/like            aime ou n’aime plus un album (`{liked}`), et ses morceaux avec lui
DELETE /api/albums/<int:album_id>               supprime un album et ses morceaux, fichiers compris s’ils peuvent partir
GET /api/artists                                artistes de la bibliothèque (`?sort=`)
GET /api/artists/<int:artist_id>                fiche d’un artiste : albums, morceaux, cœur (`artist.liked`)
POST /api/artists/<int:artist_id>/like          aime ou n’aime plus un artiste (`{liked}`) : bibliothèque et Radar d’un seul geste
GET /api/artists/<int:artist_id>/top            titres les plus écoutés d’un artiste, avec les indisponibles grisés
POST /api/artists/open                          ouvre la fiche d’un artiste du catalogue (`{name|deezer_id}`), même absent de la bibliothèque
GET /api/liked                                  morceaux aimés
GET /api/home                                   accueil : Reprendre (albums, playlists, mix personnels ; aucun titre), albums écoutés récemment, mix du jour, playlists, Radar
PATCH /api/tracks/<int:track_id>                corrige les métadonnées d’un morceau (`{title?, artist?, album?, year?, …}`)
PATCH /api/albums/<int:album_id>                corrige le nom, l’artiste ou l’année d’un album ; le fichier audio n’est pas touché
POST /api/albums/<int:album_id>/cover           choisit la pochette d’un album (corps image brut ou `{url}`), et la verrouille contre la réparation automatique
GET /api/artists/<int:artist_id>/merge-preview  aperçu de la fusion avant application (`?into=`), sans rien changer
POST /api/artists/<int:artist_id>/merge         fusionne un artiste dans un autre (`{into}`)
```

### Recherche et paroles

```text
GET /api/search/local                  recherche dans la bibliothèque (`?q=`) : morceaux, albums, artistes
GET /api/search/catalog                recherche au catalogue (YouTube Music) pour télécharger (`?q=`)
GET /api/search/lyrics                 cherche une phrase dans les paroles des morceaux aimés (`?q=`)
GET /api/search/history                historique de la recherche : artistes récents et dernières requêtes
POST /api/search/history               retient une requête (`{q}`) ou un artiste ouvert depuis la recherche (`{artist_id}`)
DELETE /api/search/history             retire une requête (`?q=`) ; sans `q`, efface tout l’historique
GET /api/tracks/<int:track_id>/lyrics  paroles d’un morceau, synchronisées si elles existent
```

### Playlists

```text
GET /api/playlists                                     playlists de l’utilisateur, liste « Importés » et Radar (`?radar=0` pour exclure le Radar)
POST /api/playlists                                    crée une playlist (`{name, track_ids?, description?}`)
GET /api/playlists/<int:pid>                           une playlist et ses morceaux
PATCH /api/playlists/<int:pid>                         renomme une playlist ; refusé pour les listes système
DELETE /api/playlists/<int:pid>                        supprime une playlist ; refusé pour les listes système
POST /api/playlists/<int:pid>/tracks                   ajoute des morceaux (`{track_ids}`)
DELETE /api/playlists/<int:pid>/tracks/<int:track_id>  retire un morceau de la playlist
PUT /api/playlists/<int:pid>/order                     donne l’ordre complet des morceaux (`{track_ids}`)
POST /api/playlists/<int:pid>/image                    choisit l’image de la playlist (corps image brut)
DELETE /api/playlists/<int:pid>/image                  retire l’image choisie, la mosaïque revient
GET /api/playlists/<int:playlist_id>/export.m3u        playlist M3U de la playlist, en pièce jointe
GET /api/playlists/<int:playlist_id>/export.csv        export CSV de la playlist, en pièce jointe
GET /api/albums/<int:album_id>/export.m3u              playlist M3U de l’album, en pièce jointe
```

Les **listes système** (`kind` `radar` et `imports`) refusent toute écriture (`409 playlist_locked`) :
elles sont remplies par Melos. « Importés » contient les titres dont la source est `import` et qui ne sont pas retirés, du plus
récent au plus ancien, sans lignes à elle (`playlist_tracks`) ; elle ne s’affiche que si elle a au moins
un titre.

### Mix

```text
GET /api/mixes                               mix du jour et mix de la semaine
GET /api/mixes/<int:mix_id>                  un mix, ses morceaux et ses découvertes (`catalog`)
POST /api/mixes/regenerate                   recalcule les mix maintenant
GET /api/custom-mixes                        liste les mix d’artistes
POST /api/custom-mixes                       crée un mix d’artistes (`{name, artist_ids}`)
GET /api/custom-mixes/<int:mix_id>           un mix et ses morceaux
PATCH /api/custom-mixes/<int:mix_id>         renomme un mix
DELETE /api/custom-mixes/<int:mix_id>        supprime un mix
POST /api/custom-mixes/<int:mix_id>/image    choisit l’image du mix (corps image brut)
DELETE /api/custom-mixes/<int:mix_id>/image  retire l’image choisie, la mosaïque revient
```

### Lecteur et file

```text
GET /api/player             état du lecteur partagé entre le Mac et l’iPhone : morceau, position, file
PUT /api/player             publie l’état du lecteur
POST /api/plays             enregistre une écoute (`{track_id, seconds, completed, played_at?, play_id?, context?}` → `{ok, duplicate}`) : `played_at` ISO avec fuseau, accepté de 30 jours en arrière à 10 min en avant (sinon 422 `invalid_played_at`) ; `play_id` (8 à 64 caractères `[A-Za-z0-9_-]`, sinon 422 `invalid`) déjà reçu → `duplicate: true`, rien n’est compté ; `context` (`{type, id}`) retenu seulement pour un album, une playlist de l’utilisateur ou un mix personnel qui existent, ignoré sinon, jamais une cause de refus
GET /api/queue              file de lecture commune aux appareils
PUT /api/queue              remplace la file commune (`{track_ids, index}`)
GET /api/history            dernières écoutes (`?limit=`)
POST /api/history/playlist  crée une playlist à partir des écoutes des N derniers jours (`{days, name}`)
```

### Catalogue, téléchargement et Radar

```text
GET /api/deezer/albums/<int:deezer_id>        fiche d’un album du catalogue Deezer, piste par piste
GET /api/artists/<int:artist_id>/discography  discographie complète d’un artiste au catalogue, une page d’album à la fois
POST /api/albums/download                     met un album du catalogue en file (`{deezer_album_id}`)
POST /api/downloads                           met une vidéo ou une recherche en file (`{video_id|query}`)
POST /api/downloads/batch                     met une liste d’albums ou de morceaux en file (`{source, items}`)
GET /api/downloads                            file de téléchargements (`?scope=active|recent`)
GET /api/downloads/<int:did>                  un téléchargement et ses candidats
DELETE /api/downloads/<int:did>               retire un téléchargement de la file
POST /api/downloads/<int:did>/choose          choisit une version parmi les candidats (`{video_id}`)
POST /api/downloads/<int:did>/preview         prépare l’écoute d’une version proposée (`{video_id}`)
GET  /api/downloads/<int:did>/preview/<video_id>  sert ce fichier temporaire, avec Range
POST /api/downloads/<int:did>/retry           relance un téléchargement en échec
POST /api/downloads/clear                     vide l’historique de la file, les travaux en cours restent (`?status=done|failed|all`)
POST /api/downloads/resume                    relance une file mise en pause par un refus de la plateforme → `{paused_until: null}`
GET /api/radar                                contenu du Radar : nouveautés des artistes aimés, et ces artistes
POST /api/radar/check                         vérifie les nouveautés maintenant (ouvre un travail de fond)
POST /api/radar/retention                     applique la rétention de trente jours au Radar
```

La file se lit sur deux portées. `scope=active` (défaut) rend les travaux en cours et ceux qui
attendent un choix, avec leurs compteurs (`items`, `active`, `choice`, `errors`). `scope=recent` rend
les cinquante derniers travaux dans `items` et, en plus, `failed` (les échecs et les annulations,
jusqu’à 300, jamais noyés par ces cinquante), `failed_total` et `choices` (jusqu’à 100). « Effacer »
prend `?status=` : `done` par défaut, les réussis seulement ; `failed`, les échecs et les
annulations ; `all`, tout. Un échec ne part donc plus avec l’effacement des réussis, et une page qui
aurait 700 échecs annonce « 300 sur 700 ».

**Un refus de cohérence devient un choix écoutable.** Quand aucune version ne correspond à la durée
attendue, le job passe en `choice` avec les trois versions les plus proches, chacune portant
`unverified: true`, et `ref_duration` dit la durée de référence. `POST /api/downloads/<id>/preview
{video_id}` prépare l’écoute (422 `video_required`, `candidate_unknown` ; 409 `not_choosing` ; 502
`preview_failed`, `preview_no_aac`), puis rend `{video_id, duration, url}`. Le fichier vit dans
`<musique>/.melos-tmp/preview/<id>-<video_id>.m4a`, est servi en `audio/mp4` avec Range
(`GET /api/downloads/<id>/preview/<video_id>`, 404 `preview_not_found`, `preview_not_ready`), et part
au choix, à l’annulation ou à l’effacement du job.

**Un refus de la plateforme arrête la file (C-52, 0.4.28).** Quand yt-dlp répond « confirm you’re not
a bot », le job repasse en `queued` (sans erreur ni essai compté) et la file attend : une heure, puis
le double si le refus revient dans les six heures qui suivent la reprise, huit heures au plus. Les deux
portées de `GET /api/downloads` portent `paused_until` (ISO 8601 UTC, ou `null` quand la file tourne) ;
`POST /api/downloads/resume` la relance tout de suite. **Une vidéo réservée aux adultes (C-53)** fait
essayer jusqu’à deux autres versions prouvables de la recherche ; sans elles, le job échoue avec
« Cette version est réservée aux adultes, et aucune autre version sûre n’a été trouvée. »

### Import et fichiers du Mac

```text
GET /api/fs                             navigateur de dossiers du Mac (`?path=`), dossiers et fichiers de musique distingués
POST /api/library/import                lance un import (`{path}` ou `{paths}`), dossier ou fichiers mêlés, un seul travail
GET /api/library/import                 avancement de l’import en cours
POST /api/library/adopt                 adopte des fichiers déjà présents (`{paths}`) : des fiches naissent sans déplacer les fichiers
POST /api/tracks/<int:track_id>/relink  relie un morceau à son fichier déplacé (`{path}`), même durée exigée
POST /api/tracks/relink-folder          répare d’un coup un dossier renommé (`{from, to}`)
GET /api/health/files                   morceaux introuvables sur le disque et fichiers orphelins
POST /api/health/files/forget           oublie les morceaux introuvables choisis (`{track_ids}`), sans toucher au disque
GET /api/library/verify                 contrôle jusqu’à N morceaux : la vidéo d’origine correspond-elle encore au titre
```

### Bilans et découvertes

Depuis le 9 décembre 2026 (H6), aucun écran n’appelle `/api/stats` ni `/api/stats/playlist` : il n’y a plus de route
d’interface `#/bilan` ni `#/mois`. Le calcul reste servi, tel que décrit ici, pour le récap de décembre (D12).

```text
GET /api/stats            bilan d’une année (`?year=`) ou d’un mois (`?month=AAAA-MM`)
POST /api/stats/playlist  crée une playlist à partir du bilan (`{year|month}`)
GET /api/discoveries      découvertes de la semaine, cinq artistes et leurs titres absents de la bibliothèque (sans page depuis D11 : la sélection est le mix « Découverte »)
```

### Sauvegarde

```text
GET /api/backup           liste les sauvegardes disponibles avec leur date et leur taille
POST /api/backup          crée une sauvegarde maintenant
POST /api/backup/inspect  ouvre une archive sans la restaurer (`{path}`) : contenu, intégrité
POST /api/backup/restore  restaure une archive (`{name}`) après contrôle d’intégrité ; remplace la base
```

### Réglages, service et mises à jour

```text
GET /api/settings                réglages du serveur. `addresses` : une entrée par adresse à ouvrir, `{label, url, secure, note}`.
                                 `secure` vrai pour la seule adresse HTTPS du tailnet, celle qui installe
                                 l’app sur le téléphone et garde sa musique ; `note` dit ce qu’elle permet.
PATCH /api/settings              change des réglages (réseau local, nivellement du volume, sauvegarde automatique, …)
POST /api/settings/restart       redémarre le serveur
POST /api/settings/ytdlp/update  met à jour yt-dlp maintenant
GET /api/service                 état du serveur permanent (LaunchAgent)
POST /api/service/install        installe le serveur permanent
POST /api/service/repair         réinstalle ou recharge le serveur permanent
POST /api/service/uninstall      désinstalle le serveur permanent
GET /api/update                  état de la mise à jour : version connue, contrôle précédent
POST /api/update/check           cherche une version plus récente maintenant
POST /api/update/install         installe la mise à jour (application macOS seulement, jamais sans clic)
```

### Import Spotify

```text
POST /api/spotify/parse  lit une playlist Spotify publique (`{url}`) et rend des correspondances
POST /api/spotify/csv    lit un export CSV Spotify (`{text, name}`) et rend des correspondances
```

### Autres

```text
GET /api/jobs                    état des longs travaux (import, radar), y compris interrompus par un redémarrage
POST /api/jobs/<name>/resume     relance un travail interrompu, si de quoi le relancer existe encore
GET /api/notices                 messages à montrer une fois (import interrompu, migration)
DELETE /api/notices/<notice_id>  marque un message comme lu, idempotent
GET /api/health                  état du serveur : version, dossiers de données et de musique, réseau
GET /api/version                 version du serveur
GET /api/image                   pochettes distantes vues par le Mac (`?u=`), jamais contactées par le client
GET /api/stream/<int:track_id>   flux audio du morceau, avec Range
GET /media/covers/<str:name>     pochette mise en cache, immuable
```

### Musique gardée sur l’appareil (hors ligne)

```text
GET /api/offline/library         toute la bibliothèque, chaque Track avec `size` (octets, null si le fichier manque), et `bytes`
POST /api/offline/tracks         `{ids}` → `{items: [Track + size], missing: [id], bytes}`, dans l’ordre reçu ; 422 ids_invalid
GET /api/offline/device          `?name=iPhone` → `{device: {name, collections, track_count, bytes, updated_at} | null}`
PUT /api/offline/device          remplace le témoin d’un appareil ; une liste vide l’efface (`device: null`)
```

Côté client (`static/js/offline.js`, `static/sw.js`), sans route de plus :

- **Où vivent les fichiers.** L’audio et les pochettes dans le Cache API (`melos-audio-v1`,
  `melos-art-v1`), parce que le service worker y répond aux requêtes de l’`<audio>` et des `<img>`
  sous leurs adresses habituelles, plages comprises (206, 416) : un seul titre, une seule adresse
  `/api/stream/<id>`, la copie locale passe avant le Mac. Les fiches (Track, collections, file) dans
  IndexedDB (`melos-offline`), parce qu’elles se lisent par identifiant et par collection. Le morceau en
  cours, non gardé, va dans `melos-now-v1` (trois au plus). Une nouvelle coque ne vide jamais ces
  réserves.
- **Un fichier n’entre qu’entier** : sa taille doit égaler `size` rendu par `/api/offline/tracks` et,
  s’il est annoncé, le `Content-Length` de la réponse ; `melos-now-v1` refuse un flux sans `Content-Length`.
- **Le nom du témoin** est celui de l’appareil (`iPhone`, `iPad`, `Android`) pour l’app de l’écran
  d’accueil, suivi de « navigateur » pour un onglet (`iPhone navigateur`) : les deux ont chacun leur
  stockage. Le témoin est republié à chaque lancement d’un appareil qui garde quelque chose.
- La fonction n’existe que sur iPhone, iPad et Android, en contexte sécurisé ; ni dans l’app macOS
  (`window.melosNative`) ni dans un navigateur de bureau.

## Formes JSON partagées

Produites uniquement par `melos/models.py`, `melos/playlists.py` et `melos/dlqueue.py`.

```text
Track    {id, title, artist, artist_id, artist_credit, album, album_id, track_no, disc_no, year,
          duration (s), cover (url|null), liked, muted, removed_at (date|null), source, yt_id,
          play_count, added_at, last_played_at, stream ("/api/stream/<id>"), deletable,
          gain (1.0 si non mesuré)}
Album    {id, title, artist, artist_id, year, cover, track_count, duration, added_at}
Artist   {id, name, image, cover, track_count, album_count, liked, liked_at, deezer_id}
Playlist {id, name, kind (user|radar|imports), description, image, track_count, duration, covers [≤4],
          created_at, updated_at, editable}
CustomMix {id, name, created_at, day, artists [{id, name}], track_count, duration, covers [≤4],
          image, pictures [≤4]}
Download {id, status, source, title, artist, album, video_id, thumbnail, progress (0..1), error,
          track_id, track (Track|null), playlist_id, candidates ([Candidate] si status 'choice'),
          created_at, updated_at}
Candidate {video_id, title, artists [str], artist, album, duration, video_type, thumbnail (proxy),
           thumbnail_raw, is_explicit, year, score (0..100), reasons [str], flags [str],
           in_library (track id|null), download ({id, status, progress}|null)}
```

Statuts d’un téléchargement : `queued` → `searching` → `downloading` → `processing` → `done`, ou `error`, `choice` (un humain doit choisir parmi `candidates`), `cancelled`. Sources : `search` (un humain attend : prioritaire), `spotify`, `radar`, `album`.

## Écoute de passage, bibliothèque et artistes du catalogue

La bibliothèque, ce sont les titres aimés : `list_tracks`, la recherche locale, `/api/albums` et
`/api/artists` ne rendent que `liked = 1`. Un album apparaît quand il est aimé lui-même ; un artiste
quand il porte au moins un titre aimé **ou qu’il est aimé lui-même, même sans aucun titre** (schéma 16),
et ses compteurs ne comptent que les titres aimés. `album_detail` et `artist_detail` gardent tous les
titres présents, chacun avec son `liked`. Un fichier importé entre aimé, avec la date de son like ; une base d’avant cette règle
voit ses imports aimés au démarrage, sauf ceux retirés à la main (qui gardent `liked_at`).

```
GET  /api/search/catalog               → {…, artists: [{deezer_id, name, picture, picture_raw,
                                          library_artist_id}], cached}
                                         jusqu’à 3 artistes Deezer dont le nom normalisé est
                                         contenu dans la requête ou la contient ; une seule
                                         pastille par nom ; panne Deezer → artists: []
POST /api/artists/open                 {deezer_id?, name, picture?} → {artist_id}
                                         retrouve par deezer_id puis par nom, complète l’image
                                         (adresse d’origine, jamais une adresse proxifiée)
GET  /api/artists/<id>                 → 200 même sans aucun titre (track_count 0, top_tracks [])
POST /api/artists/<id>/like            {liked: bool} → {artist: Artist}
                                         404 artist_not_found | 422 liked_invalid
                                         voir « Aimer un artiste » plus bas
GET  /api/artists/<id>/top             → {items: [{title, artist, album, duration, cover, deezer_id,
                                          in_library: track_id|null}]}
                                         populaires selon Deezer ; [] hors ligne ou sans deezer_id
POST /api/downloads                    {…, like: true|false} → {download}
                                         `like` fait entrer le titre dans la bibliothèque. Absent,
                                         la source décide : search et radar → non aimé (écoute de
                                         passage), album, spotify et playlist → aimé. Un job ne
                                         retire jamais un like. `ref_duration` porte la durée de
                                         référence quand elle est connue.
```

Un lot (`POST /api/downloads/batch`, `POST /api/albums/download`) traite un titre déjà dans la
bibliothèque comme un titre qu’il télécharge : il reçoit le like de la source (album et spotify :
aimé), et pour un album, la fiche d’album de ce titre est aimée aussi. Une écoute de passage déjà
là n’est donc jamais laissée à la rétention par le geste qui demandait de la garder.

Une écoute de passage (`liked = 0`, source autre qu’`import`) est effacée par la rétention quand
`MAX(liked_at, added_at, last_played_at)` dépasse `radar_days` (30 par défaut) : seul un like, un
fichier importé, une place dans une playlist à soi ou un album aimé la garde.

Le délai que montre le Radar (`days_left` de chaque titre de `GET /api/radar`) lit cette même règle
(`follows.EXPIRING_SQL` et `FRESHNESS_SQL`) : `radar_days` moins les jours entiers écoulés depuis cette
fraîcheur, donc une écoute relance le délai, et 0 ou moins veut dire que le prochain passage l’efface.
Il vaut `null` pour un titre que la rétention ne prendra pas : aimé, rangé dans une playlist à soi ou
dans un album aimé.

### Aimer un artiste (schéma 16, décision du 9 décembre 2026)

Un seul état, `artists.liked`, lu par la bibliothèque et par le Radar : il n’y a plus d’abonnement à
part (la table `follows` et les routes `/api/follows` ont disparu). Le Radar garde seulement ses repères
sur la ligne de l’artiste : `radar_release_date` (la sortie la plus récente déjà vue) et
`radar_checked_at` (son dernier passage).

```
POST /api/artists/<id>/like  {liked: true}  → {artist: Artist}   liked = 1 ; liked_at posé au premier
                                             cœur et gardé ensuite (c’est la date de suivi). Puis, hors
                                             connexion SQLite, le repère du Radar : identifiant de
                                             catalogue résolu s’il manque, radar_release_date = la
                                             sortie la plus récente déjà parue (le catalogue n’est
                                             jamais une nouveauté). Le cœur ne dépend pas du réseau :
                                             sans catalogue, le repère reste vide et le premier
                                             passage du Radar le pose sans rien mettre en file.
POST /api/artists/<id>/like  {liked: false} → {artist: Artist}   liked = 0 ; repères effacés et sorties
                                             repérées de l’artiste oubliées : il quitte la bibliothèque
                                             (s’il n’a aucun titre aimé) et le Radar en même temps.
GET  /api/radar → {…, artists: [Artist + {last_release_date}]}   les artistes aimés, par nom
```

Un artiste aimé sans titre n’est jamais retiré par le nettoyage des orphelins. La vérification du
Radar relit le cœur avant d’écrire : un artiste qui n’est plus aimé pendant la vérification n’a rien
en file.

## Bilans et ajouts du 6 décembre

```
GET  /api/tracks/<id>/lyrics          → {track_id, synced: [{time, text}], plain, instrumental,
                                          source, cached}
                                         404 track_not_found | lyrics_not_found
                                         503 offline | lyrics_rate_limited | 502 lyrics_unavailable
GET  /api/custom-mixes                → {day, items: [MixSummary + artists]}
POST /api/custom-mixes                {name, artist_ids} → {mix}
GET  /api/custom-mixes/<id>           → {mix, tracks}
PATCH /api/custom-mixes/<id>          {name?, artist_ids?} → {mix}
DELETE /api/custom-mixes/<id>         → 204
GET  /api/stats?period=year&year=      → {period, totals, top, shapes, discoveries, obsessions}
GET  /api/stats?period=month&month=    → même forme, plus shapes.days (minutes par jour du mois)
GET  /api/stats?month=YYYY-MM          → même mois sans `period` ; mois invalide : 422 month_invalid
POST /api/stats/playlist              {year} | {month} → {playlist_id, created, tracks?}
                                       422 year_empty | month_empty | month_invalid
GET  /api/history?limit=&before=      → {items, next_before}
POST /api/history/playlist            {days} → {playlist_id, created, tracks}
POST /api/backup                      → {archive, size, created_at}
GET  /api/backup                      → {items}
POST /api/backup/inspect              {path} → {manifest}
POST /api/backup/restore              {name} → {restored: {created_at, version, tracks, albums, playlists},
                                        safety} ; 404 archive inconnue, 400 archive refusée par la
                                        vérification, 409 téléchargement en cours
```

Une sauvegarde ne contient jamais l’audio. `restore` vérifie l’archive avant toute écriture
(manifeste et format, base présente, `PRAGMA integrity_check`, `user_version` au plus égal au
schéma du serveur, pochettes annoncées), refuse tant qu’un téléchargement est en cours, écrit
d’abord une archive de sécurité de l’état courant (`safety`), puis remet la base et les
pochettes de l’archive sans toucher aux fichiers audio. `name` est un nom d’archive du dossier
des sauvegardes : un chemin absolu ou un `..` est refusé. Réglage `auto_backup` (vrai par
défaut) dans `/api/settings` : le planificateur écrit une archive quand la dernière réussie a
plus de sept jours, garde les cinq dernières, et attend six heures après un échec.

```
PATCH /api/tracks/<id>                {title?, artist?, album?, year?, track_no?, disc_no?} → {track, edited}
GET   /api/queue                      → {track_ids, index, updated_at}
PUT   /api/queue                      {track_ids, index} → état enregistré
```

```
GET  /api/health/files                → {missing, orphans, counts}
POST /api/health/files/forget         {track_ids} → {forgotten}
GET  /api/playlists/<id>/export.m3u   → pièce jointe audio/x-mpegurl
GET  /api/playlists/<id>/export.csv   → pièce jointe text/csv
GET  /api/albums/<id>/export.m3u      → pièce jointe audio/x-mpegurl
```

```
GET /api/albums/<id>/tracklist → {album, rows, missing, present, source, deezer_id}
  source : "deezer" (l’album est connu du catalogue) ou "library" (Deezer muet, la bibliothèque seule)
  rows[] : {position, disc, title, duration, deezer_id, isrc, track, liked}
           track = le Track local quand la piste est possédée, sinon null ; liked suit le like du jour
```

La tracklist est celle de Deezer, dans l’ordre, possédée ou non : un album réduit à un seul titre
téléchargé depuis une fiche d’artiste ne cache plus les autres. L’album retient alors son `deezer_id`
et sa pochette, ramenée sur le Mac (`albums.cover` porte un nom de fichier, jamais une URL).

Un téléchargement qui ne trouve aucune version **prouvable** (durée de Deezer connue, aucune piste
dans les 10 s, ou version signalée remix/reprise/ralentie) finit en `error` avec un message qui donne
la durée attendue : `Version introuvable : l’original dure 3 min 08, et aucune version vérifiable n’est
disponible. Rien n’a été gardé.` Aucun fichier, aucun titre en bibliothèque. Quand au
moins une version est prouvable et que plusieurs se disputent la place, le job passe en `choice`.

`/api/search/catalog` porte `cached: true` quand la réponse vient du cache de dix minutes.
`/api/tracks?q=` passe par l’index plein texte dès deux caractères : l’ordre est alors pertinence puis
titre, et `sort` est ignoré. Réglage `auto_update_check` (vrai par défaut) dans `/api/settings`.

```
POST /api/tracks/delete  {ids: [1, 2, …], delete_file: true}  → {deleted, files}

GET  /api/library/verify?limit=100   → {checked, errors, mismatches: [{track_id, title, artist,
                                        duration, yt_id, video: {title, author, duration}}]}
```

```
GET  /api/deezer/albums/<deezer_id>   → {album: Album Deezer + {in_library: bool, library_album_id, liked,
                                                local_artist_id},
                                         tracks: [Track Deezer + in_library: track_id|null], missing}
                                         présence reconnue comme au téléchargement d’album (ISRC, puis
                                         titre et artiste normalisés) ; pistes dans l’ordre de Deezer,
                                         numérotées d’après lui quand il ne donne pas de position ;
                                         `album.contributors` [{id, name}] liste ses artistes principaux,
                                         `local_artist_id` la fiche locale de son artiste (ou null), et
                                         l’album de la bibliothèque retient ces crédits (schéma 20)
POST /api/albums/download             {deezer_album_id} → {playlist_id, queued, already_in_library,
                                         already_queued, download_ids}
POST /api/downloads/batch             même réponse
```

Un téléchargement d’album ou de lot ne met en file que les titres absents : un titre déjà dans la
bibliothèque compte dans `already_in_library`, un titre qui attend déjà dans la file (ou un choix)
compte dans `already_queued`. Un titre seul d’un album Deezer part en lot d’un élément
(`source: "album"`, avec `track_no`, `disc_no`, `year`, `thumbnail`). Route client : `#/disque/<deezer_id>`.

Un candidat dont la vidéo ne ressemble pas au morceau demandé (titre, artiste ou durée) ne part plus
tout seul au téléchargement : la recherche le marque `unsure` et impose le choix manuel.

La file de lecture se répète : à la fin d’une playlist, d’un album ou d’un artiste, la lecture
reprend au début de la même liste (`repeat = "all"` par défaut). Plus de radio automatique.

Supprimer un titre ne supprime plus sa trace d’écoute : `plays.track_id` passe à NULL et la ligne
garde le titre, l’artiste et la durée du moment. L’historique et le bilan annuel s’appuient dessus.

Un morceau qui entre dans la bibliothèque est aimé d’office (`liked = 1`) : le like ne sert plus à
ajouter un titre, seulement à retirer de la lecture sans effacer le fichier. Exception : le radar,
qui reste une boîte de suggestions (`liked = 0` tant que rien n’est aimé). Le mix « Redécouvertes »,
retiré par D9, se fondait sur l’écoute et non sur le like.

## Notices

```text
GET    /api/notices            → {"notices": [{"id", "message"}]}
DELETE /api/notices/<id>       → {"ok": true}      idempotent, un id inconnu répond aussi ok
```

Une notice est un message que le serveur doit à l’utilisateur une seule fois : une migration qui
retire quelque chose (les playlists à règles au schéma 9, par exemple) en dépose une. Le client lit
`/api/notices` au démarrage, au retour du Mac et au retour de l’app au premier plan, affiche chaque
message, puis acquitte chaque id. Une notice `job_interrupted:<name>` fait exception : elle s’affiche
avec « Relancer » et une croix, et n’est acquittée qu’à l’un de ces deux gestes (voir « État des
longs travaux »). Le stockage est la clé de réglage `notices` (liste JSON de `{id, message}`), pas
une table ; un même id ne s’empile pas. L’id du chemin de `DELETE` est décodé
(`job_interrupted%3Aimport` acquitte `job_interrupted:import`) : le client l’encode avec
`encodeURIComponent`.

## Téléchargement interrompu, disque plein, fichier illisible

Au démarrage, le fil de téléchargement vide `<musique>/.melos-tmp` (les `.part` et les fichiers
laissés par un job tué) puis remet en `queued`, `progress` à 0, les jobs restés en `searching`,
`downloading` ou `processing` : le job repart de zéro sans intervention. Un fichier partiel n’entre
jamais dans `tracks`.

Un job ne se lance pas sous 200 Mo libres dans le dossier musique ; un `OSError` `ENOSPC` pendant le
téléchargement, la conversion ou les écritures nettoie les partiels. Dans les deux cas le job finit en
`error` avec le même message, N étant l’espace libre arrondi au mégaoctet :

    Le disque du Mac est presque plein (il reste N Mo). Libère de la place, puis relance le téléchargement.

Après `audio.ensure_standard_m4a`, le fichier produit doit s’ouvrir dans mutagen (`MP4`) et durer plus
d’une seconde ; sinon il est supprimé (c’est un fichier de Melos, pas un import) et le job finit en
`error` : `Le fichier reçu est illisible. Rien n’a été gardé.`

## Suppression d’un fichier : la corbeille du Mac

Supprimer un morceau (`DELETE /api/tracks/<id>?delete_file=1`), une sélection
(`POST /api/tracks/delete` avec `delete_file: true`) ou un album
(`DELETE /api/albums/<id>?delete_file=1`) ne détruit jamais le fichier : il part dans la corbeille du
Mac (`melos/trash.py`) et se restaure depuis le Finder. La rétention automatique des écoutes de passage
suit la même règle. Les fichiers temporaires du téléchargeur (`.part`, `.melos-tmp`), eux, sont effacés :
ce ne sont pas des morceaux.

Si la corbeille refuse le fichier, rien n’est supprimé : la ligne reste en base et la route répond

```text
{"error": {"code": "trash_failed",
           "message": "Impossible de mettre le fichier à la corbeille. Rien n’a été supprimé."}}
```

Une sélection s’arrête au premier refus. Si des morceaux sont déjà partis, le message le dit et le
corps porte les compteurs : `{"error": {"code": "trash_failed", "message": "2 morceaux sont déjà partis
dans la corbeille. Le suivant n’a pas pu y aller : la suppression s’est arrêtée là.", "deleted": 2,
"files": 2}}`. Un album suit la même logique : les morceaux acceptés partent, l’album reste tant qu’un
morceau refusé y demeure, et la réponse porte le même code `trash_failed` avec `deleted` et `files`, le
message disant combien sont partis et combien de fichiers n’ont pas pu aller à la corbeille.

`models.can_delete_file` ne change pas : un fichier importé hors du dossier musique n’est jamais envoyé
à la corbeille, seule sa ligne disparaît.

### Les décisions d’Aurélien, appliquées le 7 décembre (schéma 14)

- **Aperçu de fusion** : `GET /api/artists/<id>/merge-preview?into=<id>` porte en plus
  `"liked": {"kept": bool, "absorbed": bool}` (schéma 16, qui remplace `followed` et
  `radar_releases`) : un artiste aimé qui est absorbé rend l’artiste gardé aimé, avec la date de son
  cœur, et ses sorties du Radar passent à lui. La fusion n’efface plus aucun suivi ; la feuille dit
  seulement que le cœur passe quand l’artiste gardé n’était pas aimé.
- **Corriger l’artiste d’un album** (`PATCH /api/albums/<id>`) : seuls les titres qui portaient
  l’ancien artiste de l’album changent d’artiste et de crédit. Les invités, les `feat.` et les
  interprètes d’une compilation gardent le leur.
- **Corriger un titre** (`PATCH /api/tracks/<id>`) rend `{"track": Track, "edited": [...]}` : `edited`
  liste, dans l’ordre `title`, `artist`, `album`, `year`, `track_no`, `disc_no`, les champs corrigés à
  la main sur ce morceau. **Un réimport ne les remplace plus** : les tags du fichier ne remplissent que
  les champs jamais corrigés, et un album corrigé n’est pas réécrit par le titre d’un fichier. Une
  fusion et une correction d’album marquent aussi ce qu’elles changent.
- **Schéma 14** : `tracks.edited TEXT` (JSON), `NULL` par défaut. Une base du schéma 13 migre sans
  perte, le champ vide.

## Ce que la relecture des données a précisé (7 décembre)

- **Fusion de deux artistes** : l’album gardé reprend ce qui lui manque de l’album absorbé, le like (avec
  sa date), la pochette choisie à la main, l’année et l’identifiant du catalogue. Ce que l’album gardé
  avait déjà ne change pas.
- **La pochette choisie pour un album l’emporte sur celle d’un titre** (`models.TRACK_COVER_SQL`), et pas
  seulement sur la fiche d’album : la mosaïque d’une playlist et le bilan d’écoute lisent la même
  expression. Un titre arrivé après le choix (import, téléchargement, fichier relu) suit donc la pochette
  de son album.
- **Reprise d’un import interrompu** : elle repart des sources gardées dans `paths` (plusieurs dossiers ou
  fichiers), et non du libellé affiché dans `path` (« <premier> et N autres »), qui n’est pas un chemin.

## Ajouts du 7 décembre

```
GET  /api/tracks?artist=<id>              → {items, total}
                                            filtre par artiste ; se combine avec sort, order, q,
                                            limit et offset ; le total suit le filtre. Un id non
                                            entier : 400 artist_invalid. Un artiste inconnu :
                                            200 {items: [], total: 0}, jamais une erreur.
POST /api/service/repair                  → status du serveur permanent (même forme que
                                            /api/service) : réécrit le LaunchAgent et le recharge.
                                            Hors de Melos.app (MELOS_BUNDLE absent) :
                                            409 not_bundle, « La réparation n’est possible que
                                            depuis l’application Melos. »
POST /api/library/adopt  {paths: [...]}   → {added: [track ids], skipped: [{path, reason}]}
                                            raisons : « Chemin invalide. », « Fichier introuvable. »,
                                            « Ce n’est pas un fichier. », « Format non pris en
                                            charge. », « Déjà dans la bibliothèque. »,
                                            « Fichier illisible. »
```

`artist=` s’applique à la bibliothèque telle qu’elle est (titres aimés uniquement), comme le reste de
`/api/tracks` : les écoutes de passage ne sortent pas, même quand l’artiste est le bon.

`/api/library/adopt` importe exactement les chemins donnés, sans jamais les déplacer, les renommer ni
les modifier. Chaque fichier entre comme un import de dossier : aimé, `source = "import"`,
`managed = 0`, mêmes métadonnées lues (tags, repli sur le nom du fichier, pochette intégrée ou du
dossier), et les albums apportés sont aimés. Un album qui existait déjà garde son état : un album
désaimé le reste, un réimport ne réaime plus. Un fichier déjà en bibliothèque est refusé, y compris
atteint par un lien symbolique : l’import de dossier compare les chemins réels, donc un même fichier
vu par deux chemins ne crée qu’une ligne et compte comme déjà présent.

La discographie (`/api/artists/<id>/discography`) n’est plus arrêtée à 100 albums : le client Deezer
lit les pages suivantes (`next`) jusqu’à épuisement, avec un plafond de sécurité de 1000 albums ou
10 pages. La forme de `items` ne change pas, et le cache existant s’applique page par page.

**Les artistes principaux d’un album (schéma 20, C-49, 16 décembre 2026).** Un album n’a qu’un
artiste en base, celui de ses titres ; `album_credits` garde tous ses artistes principaux selon le
catalogue (nom normalisé et identifiant Deezer), et la vue `track_artists` en tire les titres de
chaque artiste local. Ce qui la lit : `artist=` de `/api/tracks` (et son total), la recherche
plein texte (`q=`, le nom d’un artiste principal est indexé avec l’artiste du titre),
`/api/search/local`, la fiche `/api/artists/<id>` (`track_count`, `top_tracks`, `albums`), les
compteurs de Bibliothèque › Artistes et les mix d’artistes. La discographie reconnaît un album rangé
sous un autre de ses artistes (`in_library`, `album_id`) quand les crédits le disent, ou quand la
fiche du catalogue nomme l’artiste de l’album local parmi ses artistes principaux (huit fiches au
plus par discographie ; un titre égal seul ne suffit jamais). Les crédits s’écrivent à la lecture
d’une fiche (page d’album, fiche du catalogue d’un album présent, discographie) et par une tâche de
fond qui lit cinq albums par minute (`albums.credits_checked_at`). Aucune forme de réponse ne change,
hormis `contributors` et `local_artist_id` sur `/api/deezer/albums/<id>`.

**Un disque coupé en deux (C-50).** Un titre d’invité rangé dans un second album au même titre
rejoint l’album de l’artiste du disque quand la fiche du catalogue le confirme (chaque titre dans sa
tracklist) : `tracks.album_id` change, l’album vidé disparaît, son `id` rend ensuite 404. Passe après
chaque téléchargement et une fois par jour ; aucune route nouvelle.

## État des longs travaux (schéma 10)

Un import de dossier, une vérification du radar et une mise à jour de yt-dlp écrivent leur état
dans la table `jobs` (`name` clé primaire, `status`, `state` JSON complet de l’état, `updated_at`)
en plus de la mémoire. La progression est écrite au plus une fois par seconde et par travail ;
un changement de `status` s’écrit toujours tout de suite. Au démarrage du serveur, tout travail
resté en cours (`running`, ou une étape de téléchargement et d’installation d’une mise à jour)
passe en `interrupted`, son état conservé, et une notice `job_interrupted:<name>` dit ce qui a été
interrompu, en une phrase sans renvoi vers un écran (« L’import du dossier X a été interrompu par
un redémarrage. », « La vérification des nouveautés a été interrompue par un redémarrage. ») : le
client y ajoute le bouton « Relancer » (`static/js/jobs.js`).

```text
GET  /api/jobs                  → {"jobs": {name: état}}
POST /api/jobs/<name>/resume    → {"job": état}
                                  relance un import interrompu sur le même dossier
                                  (library.start_import) ou une vérification du radar
                                  (follows.start_check).
                                  404 job_not_found : ce nom n’existe pas ;
                                  409 job_running : le travail est déjà en cours ;
                                  422 job_not_resumable : terminé, sans relance possible
                                  (la mise à jour de yt-dlp), ou une source de l’import
                                  qui n’existe plus (« « X » n’existe plus sur le Mac :
                                  l’import ne peut pas reprendre. », rien ne démarre).
                                  Une relance réussie retire la notice job_interrupted:<name>.
```

La relance d’un import relit ses sources entières : ce qui était entré avant la coupure revient
compté dans `unchanged`. C’est un état repris, pas une reprise au fichier près.

Statuts d’un travail : `running` puis `done` ou `error`, plus `interrupted` après un redémarrage ;
`interrupted` et `error` se relancent. `GET /api/library/import` et le champ `job` de
`GET /api/radar` rendent ces états, `interrupted` compris, sans changer de forme.

Le bloc SCHEMA déclare aussi, depuis le schéma 10, les colonnes `title`, `artist` et `duration` de
`plays` (la copie du titre, de l’artiste et de la durée au moment de l’écoute). Aucune base réelle
n’en manquait : la migration 5 tourne aussi à la création d’une base neuve. La déclaration aligne
seulement le texte du schéma sur la base que le code fabrique réellement, et
`tests/test_migrations.py` vérifie que chaque version migrée rejoint une base neuve.

## L’accueil par type (schéma 19, 10 décembre 2026)

`GET /api/home` garde toutes ses clés et en ajoute une :

```text
recent  [ResumeEntry], douze au plus, du plus récent au plus ancien
        {kind, id, name, subtitle, cover, covers, href, at}
        kind     track | album | playlist | mix (un mix personnel, jamais un mix du jour)
        id       l’identifiant du titre, de l’album, de la playlist ou du mix personnel
        subtitle l’artiste (titre, album), « N titres » (playlist), les artistes (mix)
        cover    url|null ; covers [url] pour la mosaïque d’une playlist ou d’un mix ;
                 pictures [url] en plus pour un mix (photos des artistes)
        href     /album/<id>, /playlist/<id>, /mes-mix/<id> ; pour un titre, la page de son album
                 (ou de son artiste)
        at       la dernière écoute qui fait la carte (ISO, UTC)
        track    Track, pour un titre seulement : de quoi le lancer
albums  [RecentAlbum], huit au plus : {id, name, artist, artist_id, cover, at}
added   [Track], inchangé ; plus aucune vue ne l’affiche
```

`recent` avant ce lot était une liste de Track : un appelant qui lit `recent[i].id` d’une carte de
titre lit toujours l’identifiant du titre.

Une écoute appartient à une seule carte : celle de son contexte quand il existe encore, sinon celle de
son titre. Le contexte vient de `plays.context_kind` (`album`, `playlist`, `custom-mix`) et
`plays.context_id`, deux colonnes additives du schéma 19, NULL pour les écoutes d’avant et pour toute
écoute faite ailleurs (mix du jour, Radar, recherche, artiste, bibliothèque). Un titre retiré de la
bibliothèque (`removed_at`) n’a plus de carte. Trois déclencheurs (`plays_context_albums`,
`plays_context_playlists`, `plays_context_custom_mixes`) effacent le contexte quand l’objet disparaît,
par quelque chemin que ce soit : l’écoute redevient celle de son titre, et une playlist neuve qui
reprend l’identifiant d’une ancienne n’hérite pas de ses écoutes. Une fusion d’albums
(`models.absorb_album`) passe les écoutes à l’album qui reste.

`albums` se déduit des écoutes de chaque titre, quel que soit le contexte (un album dont on a joué un
titre depuis la recherche y entre), plus les écoutes faites dans un album dont le titre a été supprimé.

## Volume nivelé vers le bas (A10)

Décision A10 du 7 décembre 2026. `tracks.loudness` garde le niveau intégré du fichier en LUFS,
mesuré par ffmpeg (`ebur128=framelog=quiet`) sans ré-encodage ni modification du fichier ;
`tracks.loudness_at` date la mesure. Un titre jamais mesuré porte `loudness = NULL` et
`loudness_at = NULL` ; une mesure sans résultat (silence, fichier illisible, ffmpeg absent) pose
`loudness_at` avec `loudness = NULL`, pour ne pas réessayer à chaque réveil. Un fichier remplacé
(taille ou date différente à l’import ou au re-téléchargement) repart sans mesure. Le
planificateur mesure un lot de dix titres par réveil, hors de toute connexion SQLite.

Cible : -16 LUFS, le repère de Sound Check d’Apple. Gain du titre :
`10 ** ((cible - niveau) / 20)`, borné à `1.0` (jamais d’amplification) et à `0.25` (plancher,
environ -12 dB). Un titre non mesuré garde `1.0`.

```text
Track {…, gain}                          le gain mesuré, 1.0 si le titre n’est pas mesuré
GET/PATCH /api/settings                  normalize_volume: bool, vrai par défaut
```

Le serveur rend toujours le gain mesuré : c’est le client qui l’applique, `audio.volume = volume
de l’utilisateur × gain` quand `normalize_volume` est vrai, au chargement d’un titre et à chaque
changement de volume. Le lecteur lit `/api/settings` au démarrage et à chaque retour au premier
plan. Sur iPhone, Safari ignore `audio.volume` : le nivèlement n’y fait rien, sans erreur, et la
lecture reste entière.

## Import de musique (7 décembre)

```
POST /api/library/import   {path}            → {"job": état}
POST /api/library/import   {paths: [...]}    → {"job": état}
GET  /api/library/import                     → {"job": état | null}
GET  /api/fs?path=                           → {path, parent, home,
                                                entries: [{name, path, kind, audio_files}]}
```

`path` accepte un dossier **ou** un fichier audio ; `paths` mêle dossiers et fichiers. Les deux formes
lancent le même travail, avec la même progression, et un fichier seul suit exactement les règles d’un
fichier de dossier : jamais déplacé, renommé ni modifié, `source = "import"`, aimé.

L’état du job porte les compteurs habituels (`scanned`, `imported`, `updated`, `unchanged`,
`skipped_unsupported`, `errors`), plus :

- `paths` : les sources telles qu’elles ont été données, dans l’ordre ;
- `matched` : le nombre d’albums reliés au catalogue par cet import.

Un chemin vide, absent, un fichier d’un format non pris en charge, ou un `paths` qui n’est pas une
liste non vide : 422 `path_invalid`, avec un message qui dit lequel. Au-delà de 500 sources, la liste
est coupée à 500.

**Un dossier qui est un album.** Après l’écriture des lignes, et seulement si le réseau est ouvert
(`--offline` coupe tout), l’import reprend les tags qu’il vient de lire (un fichier inchangé n’est pas
relu) et regroupe les fichiers par (artiste d’album, titre d’album). Un groupe d’au moins trois
pistes, avec un titre d’album non vide et un seul artiste d’album, est un album :

- si sa ligne en base porte déjà un `deezer_id`, rien n’est demandé au catalogue ;
- sinon le catalogue est cherché une fois ; un résultat ne vaut que si l’artiste correspond par
  `name_key` et si le titre correspond par `name_key`, ou, mentions d’édition retirées (Deluxe,
  Remastered, Édition, collector…), si l’un contient l’autre mot pour mot, avec au moins deux mots du
  côté contenu ;
- quand un album est trouvé : `albums.deezer_id` est posé, la pochette du catalogue remplace une
  pochette absente ou tirée d’un fichier, l’année vide est remplie, et les pistes sans numéro
  reçoivent celui de la tracklist du catalogue (par titre normalisé) ;
- si une autre ligne d’album porte déjà ce `deezer_id` (une fiche de téléchargement, par exemple sous
  un titre un peu différent), les pistes importées la rejoignent et la ligne créée par l’import
  disparaît, vide.

La phase catalogue se fait hors de toute connexion SQLite tenue pendant le réseau, ne modifie jamais
un fichier audio, et une panne du catalogue laisse l’album tel quel : l’import reste complet.

**Un dossier en vrac** n’invente rien : sans tag d’album, le titre entre avec `album_id = NULL`, et un
groupe de moins de trois pistes ou des titres d’album tous différents ne déclenche aucune recherche.
Le nom du dossier ne devient jamais un album.

**Un fichier seul** (un `path` qui désigne un fichier) suit les mêmes règles, avec ses propres tags :
sans tag d’album, il entre en titre isolé ; avec un tag d’album, l’album est créé même s’il n’en porte
qu’une piste, sans recherche au catalogue (trois pistes au moins sont nécessaires pour relier un
album). Le fichier reste où il est : aucune copie n’est faite sous la bibliothèque, et sa ligne garde
son chemin, sa taille et sa date d’origine.

`GET /api/fs` liste les dossiers **et** les fichiers audio jouables du dossier demandé (les formats que
l’iPhone ne lit pas ne sont pas proposés) ; `kind` vaut `"folder"` ou `"file"`, et les dossiers viennent
en premier. `audio_files` ne compte que les formats jouables, comme avant.

### Bilan au mois, découvertes et paroles

```
GET  /api/trash                    → {items: [Track + days_left], count: 3, days: 30} ; `days_left`
                                     compte les jours avant le balayage (30 le jour du retrait)
POST /api/trash/purge              → {deleted: 3, file_trashed: 2} ; body `{days: 0}` vide tout de
                                     suite, sans body le balayage prend ce qui a passé trente jours
GET  /api/discoveries              → {week: "2026-W49", items: [Track Deezer + in_library, liked]}
                                     un titre non possédé : in_library et liked valent null ;
                                     même forme que les titres de /api/deezer/albums/<id>
GET  /api/search/lyrics?q=         → {items: [{track: Track, line, parts: [{text, match}]}]} ;
                                     30 au plus, titres aimés seulement ; q de moins de
                                     3 caractères : items vide
```

### Historique de la recherche

```
GET    /api/search/history           → {artists: [Artist], queries: [{q, at}]}
POST   /api/search/history {q}       → même forme ; 422 query_empty (vide ou espaces)
POST   /api/search/history {artist_id} → même forme ; 422 artist_id_invalid, 404 artist_not_found
DELETE /api/search/history?q=        → même forme, idempotent ; sans `q`, efface tout l’historique
```

L’historique vit sur le Mac (clé `search_history` de la table `settings`, aucun schéma nouveau) : une
recherche tapée sur l’iPhone se retrouve sur le Mac, comme la file. Dix requêtes et dix artistes au
plus. Une requête a ses espaces réduits et se coupe à 120 caractères ; la même requête aux accents, à
la casse et aux espaces près remonte en tête avec sa dernière graphie au lieu de doubler. Les artistes
récents mêlent, le plus récent d’abord, ceux qu’on a ouverts depuis la recherche et ceux qu’on a
écoutés (table `plays`) ; un artiste supprimé disparaît. Le client retient une requête quand on la
valide, quand on touche un de ses résultats, ou quand on quitte la page après que le catalogue a
répondu : la frappe seule n’écrit rien.

`DELETE /api/search/history` sans `q` efface tout, et pose `cleared_at` : les écoutes d’avant cet
instant ne ramènent plus d’artiste dans les ronds, alors que la table `plays` les garde pour les
statistiques. Une écoute d’après l’effacement revient normalement.

Le bilan au mois (`?month=` ou `period=month`) réutilise le calcul de l’année avec des bornes de
dates : mêmes totaux, classements et formes, bornés au mois. Il ajoute `shapes.days`, les minutes de
chaque jour du mois (jours vides compris, 28 à 31 valeurs) : la courbe des douze mois n’y aurait
qu’une barre. `POST /api/stats/playlist {month}` crée la playlist « Décembre 2026 » des cent titres
les plus écoutés du mois, figée comme celle de l’année. Un mois invalide rend 422
`month_invalid` (« Mois attendu au format AAAA-MM. »).

Le mix « Nouveautés » est le créneau 4 (`kind: "recent"`) : les titres aimés ajoutés depuis trente
jours, ou les trente derniers titres aimés si l’ensemble est plus grand, du plus récent au plus ancien,
seulement à partir de 5. Une écoute de passage ou une sortie du Radar non aimée n’en fait pas partie,
pas plus que de `added` de `GET /api/home` (que plus aucun écran n’affiche depuis l’accueil du
10 décembre 2026) : les deux suivent la Bibliothèque, qui est la liste des titres aimés.

Le mix « En boucle » est le créneau 6 des mixes quotidiens (`kind: "loop"`) : les titres les plus
écoutés des quatorze derniers jours, une écoute comptant si elle est terminée ou dure plus de 30 s,
30 titres au plus, seulement à partir de 8.

Un seul « Mix quotidien » depuis D9 (9 décembre 2026) : créneau 1, `kind: "daily"`,
`seed_artist_id: null`, nom fixe. Les créneaux 2 et 3 (« Mix quotidien 2 » et 3) et le 5
(« Redécouvertes », `kind: "rediscover"`) n’existent plus ; un jour tiré par l’ancien code est retiré
à la première lecture. Le mix vise deux heures et demie à la durée moyenne de la bibliothèque, entre 40
et 60 entrées, par parts : un tiers de titres écoutés ces quatorze jours, qu’« En boucle » peut tenir
aussi ; un quart de titres aimés écoutés trois fois ou plus, mais pas depuis soixante jours ; un quart
de titres entamés une ou deux fois et de titres jamais écoutés d’un artiste aimé dont moins de la moitié
des titres a été écoutée ; un sixième de découvertes du catalogue (artistes liés, jamais un titre de la
sélection de la semaine), aucune sans réseau ; une bibliothèque trop petite pour remplir sa part
garde les découvertes au sixième du mix réellement tiré (20 titres : 4 découvertes). Une part courte se complète par ce que les autres parts
n’ont pas pris, puis par les meilleurs titres libres. Les titres de « Nouveautés » sont laissés de côté
quand la bibliothèque a de quoi remplir les deux mix, jamais sinon. Moins de 6 titres libres : pas de
mix quotidien. Les deux premières entrées sont des titres familiers,
deux découvertes ne se suivent jamais. Tirage figé par la date (`random.Random("<jour>:1")`).

Le mix « Découverte » (D11, 9 décembre 2026) : créneau 7, `kind: "discovery"`, nom fixe, sous-titre fait
des deux premiers artistes. Il porte la sélection de la semaine (ci-dessous), entièrement en découvertes,
dans un ordre tiré par la semaine ISO (`random.Random("<semaine>:7")`), sans deux titres du même artiste
de suite quand c’est possible : il est le même du lundi au dimanche et change la semaine suivante. Sans
sélection (réseau coupé et rien de gardé), pas de créneau. Un jour déjà tiré sans lui le reçoit à la
lecture suivante dès que la sélection de la semaine est gardée, sans appel réseau.

```text
GET /api/mixes/<id> → {mix: MixSummary, tracks: [Track], catalog: [CatalogEntry]}
CatalogEntry = titre de catalogue de /api/discoveries + position (sa place dans le mix entier,
               titres de la bibliothèque et découvertes confondus, dans l’ordre d’écoute)
               + in_library (id du titre si la bibliothèque l’a désormais, ISRC puis titre et
               artiste, sinon null), liked (son like, sinon null) et muted (masqué, sinon null)
MixSummary.track_count et .duration comptent les deux ; .covers prend les pochettes des découvertes
               par /api/image quand la bibliothèque en donne moins de quatre
```

Le champ `track_ids` de la table `mixes` porte des identifiants de titres et, pour une découverte, un
objet `{"catalog": titre de catalogue}` à sa place dans l’ordre.

Les découvertes sont une sélection hebdomadaire de titres du catalogue absents de la bibliothèque :
5 artistes de plus forte affinité, leurs artistes liés (Deezer), 2 à 3 titres populaires par artiste,
25 au plus, ordre mêlé stable pour la semaine. Un artiste ou un titre déjà en bibliothèque, et tout
titre de la semaine précédente, sont écartés. La sélection est gardée en réglage
(`discoveries:<semaine ISO>`), la semaine précédente reste pour l’exclusion, les plus vieilles
partent. Elle se construit à la demande, ou le lundi par le planificateur ; réseau coupé : liste vide,
rien n’est écrit.

`line` est le premier vers qui porte tous les mots cherchés (à défaut, le premier qui en porte un).
`parts` le découpe pour l’écran : joints, les morceaux redonnent `line` à l’identique ; `match` est vrai
sur un mot de la requête, accents et casse ignorés comme dans l’index, et des mots trouvés voisins
forment un seul morceau avec ce qui les sépare. Des morceaux plutôt que des positions : Python compte
en points de code, JavaScript en unités UTF-16, et un emoji dans un vers décalerait tout.

Les paroles trouvées entrent dans l’index plein texte `lyrics_fts` (schéma 12 : `track_id` non
indexé, texte brut, tokenizer `unicode61 remove_diacritics 2`) ; supprimer un titre emporte sa ligne
par déclencheur. Au premier démarrage, une passe bornée indexe les caches déjà présents. Le
planificateur récupère ensuite les paroles des titres aimés qui n’en ont pas, un titre par minute et
seulement réseau actif ; le cache négatif de sept jours évite de redemander.

## Ajouts du 7 décembre, lot « meta » (schéma 13)

Relier un fichier déplacé, corriger un album, fusionner deux artistes, choisir une pochette :
toutes ces routes écrivent la base seulement. Aucun fichier audio n’est ouvert, déplacé, renommé,
retagué ni supprimé, et chaque réponse d’écriture reste dans les formes ci-dessus.

```text
POST /api/tracks/<id>/relink        {path} → {"track": Track}
    422 path_invalid (« Fichier introuvable : … », « Ce n’est pas un fichier. »)
    422 format_unsupported | duration_mismatch
    409 path_in_use | 404 track_not_found
POST /api/tracks/relink-folder      {from, to} → {"relinked": n, "missing": n}
    422 path_invalid
POST /api/albums/<id>/cover         corps image brut (Content-Type image/*) ou {"url": …}
                                    → {"album": Album}
    413 image_too_large | 422 image_invalid | image_missing | image_host_refused |
        image_unavailable | 404 album_not_found
PATCH /api/albums/<id>              {title?, artist?, year?} → {"album": Album}
    422 unknown_field | no_fields | title_invalid | artist_invalid | year_invalid
    404 album_not_found | 409 album_exists
GET  /api/artists/<id>/merge-preview?into=<id2>
                                    → {"from": Artist, "into": Artist, "tracks": n, "albums": n,
                                       "conflicts": [titres d’albums présents chez les deux]}
    404 artist_not_found | 422 same_artist | artist_invalid
POST /api/artists/<id>/merge        {into} → {"artist": Artist}
    404 artist_not_found | 422 same_artist | artist_invalid
POST /api/playlists/<id>/image      corps image brut → {"playlist": Playlist}
DELETE /api/playlists/<id>/image    → {"playlist": Playlist}   (image: null)
    409 playlist_locked (le Radar est géré par Melos) | 404 playlist_not_found
POST /api/custom-mixes/<id>/image   corps image brut → {"mix": CustomMix}
DELETE /api/custom-mixes/<id>/image → {"mix": CustomMix}       (image: null)
    404 custom_mix_not_found
```

`relink` relie la ligne existante au fichier qui a bougé : l’identifiant, les likes, les écoutes et
les playlists ne changent pas, seuls `path`, `size` et `mtime` suivent le fichier. Le nouveau
fichier doit exister, être d’un format que Melos lit (`audio.PLAYABLE_EXTS`), n’être le fichier
d’aucun autre titre (même comparaison de chemin réel que l’import, un lien symbolique compris) et
durer à cinq secondes près de la durée connue quand les deux existent, sinon 422
« Ce fichier ne semble pas être le même morceau (durée différente). ». Un fichier hors du dossier
musique laisse `managed = 0` : `models.can_delete_file` refusera ensuite de l’envoyer à la corbeille.
`relink-folder` fait le même travail pour tous les titres introuvables dont le chemin commence par
`from`, en essayant `to` suivi du reste du chemin ; `missing` compte les titres visés qui n’ont pas
pu être reliés (fichier absent, durée différente ou fichier déjà pris), et `relinked + missing`
couvre exactement les chemins sous `from`.

Les images téléversées (pochette d’album, image de playlist ou de mix) sont validées par leurs
premiers octets (JPEG `FF D8 FF`, PNG `89 50 4E 47`, WebP `RIFF….WEBP`), refusées à plus de 8 Mo
(413) et enregistrées dans le dossier des pochettes sous un nom tiré de leur empreinte, servies par
`/media/covers/<nom>`. `image`, `covers` et `pictures` sont toujours des adresses, jamais un nom de
fichier : `pictures` passe par `/api/image?u=…` comme toute image distante. Une pochette choisie
pose `albums.cover_locked = 1` et ses titres la suivent : la réparation automatique des vignettes
(`library._remember_album`) ne remplace plus une pochette choisie, même non carrée.

Une fusion d’artistes est une transaction : les titres et les albums passent à `into`, un album dont
le titre normalisé existe chez les deux fusionne ses titres dans celui de `into`, le cœur, les
sorties du Radar et les mix qui pointaient l’ancien passent à `into` sans doublon, `deezer_id` et `image_url` de `into` sont
gardés et complétés par ceux de l’ancien s’ils manquaient, puis l’ancien artiste est supprimé.
`id == into` est un 422 `same_artist`.

## Les lots et leurs fichiers

Chaque lot possède ses fichiers. Il n’en modifie aucun autre. S’il lui manque quelque chose dans un fichier qui ne lui appartient pas, il le signale dans son retour au lieu de l’écrire.

| Lot | Fichiers possédés | Lit sans modifier |
|---|---|---|
| Socle (orchestrateur) | `melos/__init__.py`, `__main__.py`, `config.py`, `db.py`, `http.py`, `server.py`, `models.py`, `dlqueue.py`, `playlists.py`, `tags.py`, `audio.py`, `covers.py`, `scheduler.py`, `routes/__init__.py`, `routes/media.py`, `routes/player.py`, `routes/playlists.py`, `routes/home.py`, `tests/conftest.py`, `tests/test_core.py`, `static/` | tout |
| Recherche | `melos/scoring.py`, `melos/ytmusic.py`, `melos/deezer.py`, `melos/search.py`, `melos/routes/search.py`, `tests/test_scoring.py`, `tests/test_search.py`, `tests/test_deezer.py` | socle |
| Téléchargement | `melos/downloader.py`, `melos/routes/downloads.py`, `tests/test_downloader.py` | socle, `search.py` (appel de `resolve_track`, remplacé par un faux dans les tests) |
| Bibliothèque | `melos/library.py`, `melos/routes/library.py`, `tests/test_library.py` | socle |
| Mix et suivi | `melos/mixes.py`, `melos/follows.py`, `melos/routes/mixes.py`, `melos/routes/follows.py`, `tests/test_mixes.py`, `tests/test_follows.py` | socle, `deezer.py` (interface seulement, un faux client dans les tests) |
| Spotify et réglages | `melos/spotify.py`, `melos/settings.py`, `melos/routes/spotify.py`, `melos/routes/settings.py`, `tests/test_spotify.py`, `tests/test_settings.py`, `tests/fixtures/spotify/` | socle |
| App macOS | `desktop/` (tout le dossier) | socle, `static/icons/` |

## Tests

- `.venv/bin/python -m pytest` depuis la racine du dépôt (le `pytest.ini` ajoute `.` et `tests` au chemin).
- Fixtures communes dans `tests/conftest.py` : `app` (données jetables, réseau et fils coupés), `client` (serveur réel sur un port libre, méthodes `get/post/put/patch/delete` qui rendent `(status, json)`), `audio_dir` (dossier d’import avec m4a, mp3, flac, opus), `add_track(app, path, title, artist, album)`.
- Aucun test ne touche le réseau : Deezer, YouTube Music, Spotify et yt-dlp sont remplacés par des faux (`monkeypatch` ou attribut `app.deezer` / `app.ytm` réaffecté).
- Un test ne lit ni n’écrit `~/Library/Application Support/Melos` ni `~/Music/Melos`.
