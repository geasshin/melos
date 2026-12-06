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

## Formes JSON partagées

Produites uniquement par `melos/models.py`, `melos/playlists.py` et `melos/dlqueue.py`.

```text
Track    {id, title, artist, artist_id, artist_credit, album, album_id, track_no, disc_no, year,
          duration (s), cover (url|null), liked, source, yt_id, play_count, added_at, last_played_at,
          stream ("/api/stream/<id>"), deletable}
Album    {id, title, artist, artist_id, year, cover, track_count, duration, added_at}
Artist   {id, name, image, cover, track_count, album_count, followed, deezer_id}
Playlist {id, name, kind ('user'|'radar'), description, track_count, duration, covers [≤4], created_at,
          updated_at, editable}
Download {id, status, source, title, artist, album, video_id, thumbnail, progress (0..1), error,
          track_id, track (Track|null), playlist_id, candidates ([Candidate] si status 'choice'),
          created_at, updated_at}
Candidate {video_id, title, artists [str], artist, album, duration, video_type, thumbnail (proxy),
           thumbnail_raw, is_explicit, year, score (0..100), reasons [str], flags [str],
           in_library (track id|null), download ({id, status, progress}|null)}
```

Statuts d’un téléchargement : `queued` → `searching` → `downloading` → `processing` → `done`, ou `error`, `choice` (un humain doit choisir parmi `candidates`), `cancelled`. Sources : `search` (un humain attend : prioritaire), `spotify`, `radar`, `album`.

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
GET  /api/stats?period=month&month=    → même forme
POST /api/stats/playlist              {year} → {playlist_id, created, tracks?}
GET  /api/smart-playlists             → {items}
POST /api/smart-playlists             {name, rules} → {playlist}
GET  /api/smart-playlists/<id>        → {playlist, tracks}
PATCH /api/smart-playlists/<id>       {name?, rules?} → {playlist}
DELETE /api/smart-playlists/<id>      → 204
GET  /api/history?limit=&before=      → {items, next_before}
POST /api/history/playlist            {days} → {playlist_id, created, tracks}
POST /api/backup                      → {archive, size, created_at}
GET  /api/backup                      → {items}
POST /api/backup/inspect              {path} → {manifest}
```

```
PATCH /api/tracks/<id>                {title?, artist?, album?, year?, track_no?, disc_no?} → {track}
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

`/api/search/catalog` porte `cached: true` quand la réponse vient du cache de dix minutes.
`/api/tracks?q=` passe par l’index plein texte dès deux caractères : l’ordre est alors pertinence puis
titre, et `sort` est ignoré. Réglage `auto_update_check` (vrai par défaut) dans `/api/settings`.

```
POST /api/tracks/delete  {ids: [1, 2, …], delete_file: true}  → {deleted, files}

GET  /api/library/verify?limit=100   → {checked, errors, mismatches: [{track_id, title, artist,
                                        duration, yt_id, video: {title, author, duration}}]}
```

```
GET  /api/deezer/albums/<deezer_id>   → {album: Album Deezer + {in_library: bool, library_album_id},
                                         tracks: [Track Deezer + in_library: track_id|null], missing}
                                         présence reconnue comme au téléchargement d’album (ISRC, puis
                                         titre et artiste normalisés) ; pistes dans l’ordre de Deezer,
                                         numérotées d’après lui quand il ne donne pas de position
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

La file de lecture se répète : à la fin d'une playlist, d'un album ou d'un artiste, la lecture
reprend au début de la même liste (`repeat = "all"` par défaut). Plus de radio automatique.

Supprimer un titre ne supprime plus sa trace d'écoute : `plays.track_id` passe à NULL et la ligne
garde le titre, l'artiste et la durée du moment. L'historique et le bilan annuel s'appuient dessus.

Un morceau qui entre dans la bibliothèque est aimé d'office (`liked = 1`) : le like ne sert plus à
ajouter un titre, seulement à retirer de la lecture sans effacer le fichier. Exception : le radar,
qui reste une boîte de suggestions (`liked = 0` tant que rien n'est aimé). Le mix « Redécouvertes »
se fonde désormais sur l'écoute et non sur le like.

Règles des playlists à règles : `artists`, `decade`, `year_min`, `year_max`, `liked`, `min_plays`,
`not_played_days`, `max_duration`. Une règle inconnue est refusée en 422.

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
