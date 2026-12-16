"""Contrat HTTP de Melos : une route, un test ; un code d'erreur, un test.

Ce fichier fige la surface de l'API telle que le routeur la publie. Chaque route de
`melos/routes/*.py` a son entrée dans `ROUTES` (un test paramétré chacune) et chaque code
d'erreur qu'un gestionnaire peut rendre a son entrée dans `FAILURES`. Deux tests méta
refusent une route du routeur sans test et une entrée qui ne correspond à aucune route :
ajouter une route sans l'inscrire ici fait échouer la suite.

Inventaire (méthode, chemin, paramètres, codes d'erreur). Les chemins entre chevrons sont
ceux du routeur (`<int:...>`, `<str:...>`) ; les codes sont ceux que le gestionnaire et les
modules appelés peuvent rendre, pas seulement ceux documentés.

    POST   /api/backup                    —                         (un échec d'écriture remonte en 500 internal)
    GET    /api/backup                    —                         —
    POST   /api/backup/inspect            {path}                    422 path_missing, backup_invalid
    POST   /api/backup/restore            {name}                    422 name_missing,
                                                                   400 backup_name_invalid, backup_invalid,
                                                                   404 backup_not_found, 409 download_in_progress
    GET    /api/custom-mixes              —                         —
    POST   /api/custom-mixes              {name, artist_ids}        422 name_required, artist_ids_invalid,
                                                                   artist_id_invalid, artist_required, artist_not_found
    GET    /api/custom-mixes/<id>         —                         404 custom_mix_not_found
    PATCH  /api/custom-mixes/<id>         {name}                    404 custom_mix_not_found, 422 name_required
    DELETE /api/custom-mixes/<id>         —                         404 custom_mix_not_found
    POST   /api/custom-mixes/<id>/image   corps image brut          404 custom_mix_not_found,
                                                                  422 image_missing, image_invalid, 413 image_too_large
    DELETE /api/custom-mixes/<id>/image   —                         404 custom_mix_not_found
    GET    /api/deezer/albums/<id>        —                         404 album_not_found
    GET    /api/discoveries               —                         —
    GET    /api/trash                     —                         —
    POST   /api/trash/purge               {days?}                   —
    POST   /api/downloads                 {video_id|query, ...}     422 video_required, invalid_like, playlist_invalid,
                                                                   404 playlist_not_found
    POST   /api/downloads/batch           {source, items, ...}      422 source_invalid, items_invalid, items_empty,
                                                                   batch_too_large, playlist_invalid, 404 playlist_not_found
    GET    /api/downloads                 ?scope=active|recent       —
    GET    /api/downloads/<id>            —                         404 download_not_found
    POST   /api/downloads/<id>/choose     {video_id}                404 download_not_found, 422 video_required,
                                                                   409 not_choosing
    POST   /api/downloads/<id>/retry      —                         404 download_not_found, 409 not_failed
    POST   /api/downloads/<id>/preview    {video_id}                404 download_not_found, 422 video_required,
                                                                   409 not_choosing, candidate_unknown,
                                                                   502 preview_failed, preview_no_aac
    GET    /api/downloads/<id>/preview/<video_id> —                 404 preview_not_found, preview_not_ready
    DELETE /api/downloads/<id>            —                         404 download_not_found, 409 download_running
    POST   /api/downloads/clear           ?status=done|failed|all   422 clear_status_invalid
    POST   /api/downloads/resume          —                         —
    POST   /api/albums/download           {deezer_album_id, ...}    422 album_id_invalid, album_empty,
                                                                   502 deezer_unavailable
    PATCH  /api/tracks/<id>               {title?, artist?, ...}    422 unknown_field, no_fields, title_invalid,
                                                                   artist_invalid, album_invalid, year_invalid,
                                                                   track_no_invalid, disc_no_invalid,
                                                                   404 track_not_found
    PATCH  /api/albums/<id>               {title?, artist?, year?}  422 unknown_field, no_fields, title_invalid,
                                                                   artist_invalid, year_invalid,
                                                                   404 album_not_found, 409 album_exists
    GET    /api/artists/<id>/merge-preview ?into=<id>               404 artist_not_found, 422 artist_invalid,
                                                                   same_artist
    POST   /api/artists/<id>/merge        {into}                    404 artist_not_found, 422 artist_invalid,
                                                                   same_artist
    POST   /api/albums/<id>/cover         corps image brut|{url}    404 album_not_found, 413 image_too_large,
                                                                   422 image_invalid, image_missing,
                                                                   image_host_refused, image_unavailable
    GET    /api/playlists/<id>/export.m3u  —                        404 playlist_not_found
    GET    /api/playlists/<id>/export.csv  —                        404 playlist_not_found
    GET    /api/albums/<id>/export.m3u     —                        404 album_not_found
    POST   /api/artists/<id>/like          {liked: bool}            404 artist_not_found, 422 liked_invalid
    GET    /api/radar                      —                        —
    POST   /api/radar/check                —                        —
    POST   /api/radar/retention            —                        —
    GET    /api/artists/<id>/discography   —                        404 artist_not_found
    GET    /api/health/files               —                        —
    POST   /api/health/files/forget        {track_ids}              422 invalid_track_ids
    POST   /api/tracks/<id>/relink         {path}                   404 track_not_found, 422 path_invalid,
                                                                   format_unsupported, duration_mismatch,
                                                                   409 path_in_use
    POST   /api/tracks/relink-folder       {from, to}               422 path_invalid
    GET    /api/history                    ?limit=&before=          422 limit_invalid, before_invalid
    POST   /api/history/playlist           {days, name?}            422 days_invalid, period_empty
    GET    /api/home                       —                        —
    GET    /api/jobs                       —                        —
    POST   /api/jobs/<name>/resume         —                        404 job_not_found, 409 job_running,
                                                                   422 job_not_resumable
    GET    /api/tracks                     ?sort=&order=&q=&artist=  400 artist_invalid, bad_request (limit/offset)
    GET    /api/tracks/<id>                —                        404 track_not_found
    DELETE /api/tracks/<id>                ?delete_file=            404 track_not_found, 500 trash_failed
    POST   /api/tracks/<id>/like           {liked}                  422 invalid_liked, 404 track_not_found
    POST   /api/tracks/delete              {ids, delete_file?}      422 no_tracks, 500 trash_failed
    DELETE /api/albums/<id>                ?delete_file=            404 album_not_found, 500 trash_failed
    POST   /api/albums/<id>/like           {liked}                  422 liked_invalid, 404 album_not_found
    GET    /api/albums                     ?sort=                    —
    GET    /api/albums/<id>/tracklist      —                        404 album_not_found
    GET    /api/albums/<id>                —                        404 album_not_found
    GET    /api/artists                    ?sort=                    —
    GET    /api/artists/<id>               —                        404 artist_not_found
    POST   /api/artists/open               {deezer_id?, name, picture?} 422 artist_required, deezer_id_invalid
    GET    /api/artists/<id>/top           —                        404 artist_not_found
    GET    /api/liked                      —                        —
    POST   /api/library/import             {path} | {paths}         422 path_invalid, 409 import_running
    POST   /api/library/adopt              {paths}                  422 paths_required
    GET    /api/library/import             —                        —
    GET    /api/fs                         ?path=                   422 path_invalid
    GET    /api/search/local               ?q=                       —
    GET    /api/tracks/<id>/lyrics         —                        404 track_not_found, lyrics_not_found,
                                                                   503 offline, lyrics_rate_limited,
                                                                   502 lyrics_unavailable
    GET    /api/search/lyrics              ?q=                       —
    GET    /api/health                     —                        —
    GET    /api/stream/<id>                Range                    404 track_not_found, file_missing,
                                                                   206 / 416 (pas de corps JSON)
    GET    /media/covers/<name>            Range                    404 not_found, file_missing
    GET    /api/image                      ?u=                      400 image_host_refused, 503 offline,
                                                                   502 image_unavailable
    GET    /api/version                    —                        —
    GET    /api/mixes                      —                        —
    GET    /api/mixes/<id>                 —                        404 mix_not_found
    POST   /api/mixes/regenerate           —                        —
    GET    /api/notices                    —                        —
    GET    /api/offline/library            —                        —
    POST   /api/offline/tracks             {ids}                    422 ids_invalid
    GET    /api/offline/device             ?name=                   422 device_name_invalid
    PUT    /api/offline/device             {name, collections, …}   422 device_invalid, device_name_invalid
    DELETE /api/notices/<id>               —                        (idempotent, jamais d'erreur)
    GET    /api/queue                      —                        —
    PUT    /api/queue                      {track_ids, index}       422 queue_invalid, queue_too_long,
                                                                   queue_index_invalid
    GET    /api/player                     —                        —
    PUT    /api/player                     état du lecteur           —
    POST   /api/plays                      {track_id, seconds, played_at?, play_id?}  422 invalid, invalid_played_at, 404 track_not_found
    GET    /api/playlists                  ?radar=0|1                —
    POST   /api/playlists                  {name, track_ids?}       422 name_required
    GET    /api/playlists/<id>             —                        404 playlist_not_found
    PATCH  /api/playlists/<id>             {name}                   404 playlist_not_found, 422 name_required,
                                                                   409 playlist_locked
    DELETE /api/playlists/<id>             —                        404 playlist_not_found, 409 playlist_locked
    POST   /api/playlists/<id>/tracks      {track_ids}              404 playlist_not_found, 422 invalid
    DELETE /api/playlists/<id>/tracks/<id> —                        404 playlist_not_found
    PUT    /api/playlists/<id>/order       {track_ids}              404 playlist_not_found, 422 invalid,
                                                                   order_mismatch
    POST   /api/playlists/<id>/image       corps image brut          404 playlist_not_found, 409 playlist_locked,
                                                                   422 image_missing, image_invalid, 413 image_too_large
    DELETE /api/playlists/<id>/image       —                        404 playlist_not_found, 409 playlist_locked
    GET    /api/search/catalog             ?q=&limit=               422 query_too_short, 400 bad_request,
                                                                   503 catalog_unavailable
    GET    /api/search/history             —                        —
    POST   /api/search/history             {q} | {artist_id}        422 query_empty, artist_id_invalid,
                                                                   404 artist_not_found
    DELETE /api/search/history             ?q= (absent : tout)      —
    GET    /api/service                    —                        —
    POST   /api/service/install            —                        422 service_refused
    POST   /api/service/uninstall          —                        422 service_refused
    POST   /api/service/repair             —                        409 not_bundle, 422 service_refused
    GET    /api/settings                   —                        —
    PATCH  /api/settings                   {réglages}               422 radar_days_invalid, music_dir_invalid,
                                                                   spotify_invalid, invalid_settings
    POST   /api/settings/ytdlp/update      —                        —
    POST   /api/settings/restart           —                        —
    POST   /api/spotify/parse              {url}                    422 invalid_link, 404 spotify_not_found,
                                                                   422 spotify_login_required, spotify_empty,
                                                                   502 spotify_unreachable, spotify_error,
                                                                   503 offline
    POST   /api/spotify/csv                CSV brut | {csv, name}   422 csv_empty, csv_invalid, csv_columns,
                                                                   invalid_name
    GET    /api/stats                      ?period=&year=&month=     422 month_invalid, year_invalid
    POST   /api/stats/playlist             {year}                   422 year_invalid, year_empty
    GET    /api/update                     —                        —
    POST   /api/update/check               —                        —
    POST   /api/update/install             —                        422 update_refused
    GET    /api/library/verify             ?limit=                  200 {checked, errors, mismatches}
                                                                   (défaut connu : 500 internal, voir plus bas)

Ce qui n'est pas ici : les refus transverses (origine étrangère, barrière réseau, corps trop
gros) sont testés une fois pour toutes par `test_writes_from_a_foreign_origin_are_refused` et
`tests/test_access.py`, pas une fois par route.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import pytest

from conftest import FIXTURES
from melos import custom_mixes, db, dlqueue, follows, library, mixes, models, notices, playlists, settings
from melos import spotify as spotify_module
from melos.http import router
from melos.scheduler import local_day

MISSING = 9_999_999
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 60
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 60
IMAGE_URL = "https://e-cdns-images.dzcdn.net/images/cover/contrat.jpg"
DEEZER_ALBUM = {
    "id": 71,
    "title": "Disque du catalogue",
    "artist": "PNL",
    "cover": "https://e-cdns-images.dzcdn.net/images/cover/album.jpg",
    "release_date": "2019-11-22",
    "nb_tracks": 2,
    "tracks": [
        {"id": 111, "title": "DA", "artist": "PNL", "duration": 230, "isrc": "FRAAA1900011",
         "track_position": 1, "disk_number": 1},
        {"id": 112, "title": "Naha", "artist": "PNL", "duration": 286, "isrc": "FRAAA1900012",
         "track_position": 2, "disk_number": 1},
    ],
}


# ---------------------------------------------------------------- fixtures

class World:
    """Identifiants et chemins d'une bibliothèque de test complète."""

    def __init__(self, **values: Any) -> None:
        self.__dict__.update(values)


def _track(app, path: Path, title: str, artist: str, album: str | None = None, **extra: Any) -> int:
    """Une ligne `tracks` pointant sur un vrai fichier, sans passer par l'import."""
    with app.db() as conn:
        artist_id = models.upsert_artist(conn, artist)
        album_id = models.upsert_album(conn, album, artist_id) if album else None
        fields = {"title": title, "artist_id": artist_id, "album_id": album_id, "path": str(path),
                  "size": path.stat().st_size if path.exists() else 0, "mime": "audio/mp4",
                  "duration": 230.0, "source": extra.pop("source", "import")}
        fields.update(extra)
        track_id, _ = models.save_track(conn, fields)
    return track_id


def _copy(source: str, target: Path) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURES / source, target)
    return target


@pytest.fixture
def world(app, tmp_path):
    """Une bibliothèque complète : morceaux, albums, artistes, playlist, radar, mix, file, suivis."""
    music = app.music_dir()
    a = _copy("tone-a.m4a", music / "da.m4a")
    b = _copy("tone-b.mp3", music / "naha.mp3")
    track = _track(app, a, "DA", "PNL", "Deux frères", liked=1, yt_id="vid-da",
                   isrc="FRAAA1900011", liked_at=db.now_iso())
    other = _track(app, b, "Naha", "PNL", "Deux frères", liked=1, liked_at=db.now_iso())
    gone = _track(app, music / "disparu.m4a", "Disparu", "PNL", "Deux frères", liked=1)
    with app.db() as conn:
        album = conn.execute("SELECT album_id FROM tracks WHERE id = ?", (track,)).fetchone()[0]
        artist = conn.execute("SELECT artist_id FROM tracks WHERE id = ?", (track,)).fetchone()[0]
        second = models.upsert_album(conn, "Dans la légende", artist)
        other_artist = models.upsert_artist(conn, "Autre Groupe")
        empty_artist = models.upsert_artist(conn, "Personne")
        followed_id = models.upsert_artist(conn, "Artiste suivi")
        playlist = playlists.create(conn, "Soirée", [track, other])
        radar = db.radar_playlist_id(conn)
        conn.execute("UPDATE artists SET liked = 1, liked_at = ?, deezer_id = ? WHERE id = ?",
                     (db.now_iso(), 424242, followed_id))
        notices.push(conn, "contrat:1", "Message de test du contrat.")

    # Hors de la connexion ouverte : ces fonctions prennent la leur (une connexion par opération).
    custom = custom_mixes.create(app, "Mix PNL", [artist])
    custom_mix = int(custom["id"])

    # Trois titres tout neufs ne font aucun mix du jour (D9 : moins de six titres hors des autres mix).
    # La route se vérifie donc sur une ligne posée à la main, de la forme qu'écrit `mixes.generate`.
    assert mixes.generate(app, local_day()) == []
    with app.db() as conn:
        mix = int(conn.execute(
            "INSERT INTO mixes (day, slot, kind, name, subtitle, seed_artist_id, track_ids, created_at) "
            "VALUES (?, 1, 'daily', 'Mix quotidien', 'PNL', NULL, ?, ?)",
            (local_day(), json.dumps([track, other]), db.now_iso())).lastrowid)
        done_dl = dlqueue.create_download(conn, source="search", title="DA", artist="PNL",
                                          video_id="vid-da", status="done", track_id=track)
        queued_dl = dlqueue.create_download(conn, source="search", title="En attente", artist="PNL")
        choice_dl = dlqueue.create_download(conn, source="search", title="Choix", artist="PNL",
                                            status="choice")
        dlqueue.update_download(conn, choice_dl, candidates=[
            {"video_id": "vid-choix", "title": "Choix", "artist": "PNL", "duration": 230,
             "thumbnail": "/api/image?u=x", "thumbnail_raw": "https://i.ytimg.com/vi/x/hq.jpg"}])
        error_dl = dlqueue.create_download(conn, source="search", title="Échec", artist="PNL",
                                           status="error")
        dlqueue.update_download(conn, error_dl, error="Version introuvable.")
        running_dl = dlqueue.create_download(conn, source="search", title="En cours", artist="PNL",
                                             status="downloading")

    # Un import interrompu (relançable), un travail en cours et un travail fini.
    import_dir = tmp_path / "a-importer"
    import_dir.mkdir()
    app.jobs.set(library.IMPORT_JOB, {"status": "interrupted", "path": str(import_dir),
                                      "paths": [str(import_dir)]})
    app.jobs.set("demo-running", {"status": "running"})
    app.jobs.set("demo-done", {"status": "done"})
    app.jobs.set("ytdlp", {"status": "done", "from_version": "2026.01.01"})

    # Une écoute d'il y a dix jours : de quoi lire l'historique et de quoi refuser une période vide.
    played = datetime.now(timezone.utc) - timedelta(days=10)
    with app.db() as conn:
        conn.execute("INSERT INTO plays (track_id, played_at, seconds, completed, title, artist, duration) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?)",
                     (track, played.strftime("%Y-%m-%dT%H:%M:%SZ"), 200.0, 1, "DA", "PNL", 230.0))

    backup_path = app.config.data_dir / "backups"
    from melos import backup
    archive = str(backup.export(app))
    bad = backup_path / "melos-abime.zip"
    bad.write_bytes(b"pas une archive zip")

    cover_name = "c" * 20 + ".jpg"
    (app.config.covers_dir / cover_name).write_bytes(JPEG)
    cache = app.config.cache_dir / "img"
    cache.mkdir(parents=True, exist_ok=True)
    (cache / hashlib.sha1(IMAGE_URL.encode()).hexdigest()).write_bytes(JPEG)

    browse = tmp_path / "parcours"
    (browse / "Un album").mkdir(parents=True)
    (browse / "note.txt").write_text("rien d'audio", encoding="utf-8")
    audio_file = _copy("tone-c.flac", tmp_path / "adopte.flac")
    opus = _copy("tone-d.opus", tmp_path / "ignore.opus")
    relink_file = tmp_path / "relie.m4a"
    relink_file.write_bytes(b"\x00" * 64)

    return World(
        track=track, other=other, gone=gone, album=int(album), second_album=int(second),
        artist=int(artist), other_artist=int(other_artist), empty_artist=int(empty_artist),
        followed_artist=followed_id, playlist=int(playlist), radar=int(radar), mix=mix,
        custom_mix=custom_mix, done_dl=int(done_dl), queued_dl=int(queued_dl),
        choice_dl=int(choice_dl), error_dl=int(error_dl), running_dl=int(running_dl),
        preview_video="vid-choix",
        import_dir=str(import_dir), browse_dir=str(browse), audio_file=str(audio_file),
        opus_file=str(opus), relink_file=str(relink_file), archive=archive,
        archive_name=Path(archive).name, bad_archive=bad.name, cover_name=cover_name,
        image_url=IMAGE_URL, played_year=played.year, missing=MISSING, import_job="import",
    )


@pytest.fixture(autouse=True)
def _no_launch_agent(monkeypatch, tmp_path):
    """Aucun test ne touche ~/Library/LaunchAgents ni ne lance launchctl."""
    from melos import service
    monkeypatch.setattr(service, "plist_path", lambda: tmp_path / "fr.aurelientrouble.melos.test.plist")
    monkeypatch.setattr(service, "LOG_DIR", tmp_path / "logs")
    monkeypatch.setattr(service, "_run", lambda args: (0, ""))


@pytest.fixture(autouse=True)
def _no_network_update(monkeypatch):
    """La mise à jour de yt-dlp tourne dans un fil : ici elle ne fait rien, aucun accès réseau."""
    monkeypatch.setattr(settings, "_run_update", lambda app, state: state)


# ---------------------------------------------------------------- tables

@dataclass(frozen=True)
class Route:
    """Une route, sa forme de succès et, si besoin, la préparation qui la rend atteignable."""

    method: str
    path: str
    root: dict[str, Any] | None = None
    body: Any = None
    status: int = 200
    binary: str | None = None
    raw: bytes | None = None
    headers: dict[str, str] | None = None
    prepare: Callable[[Any, Any, World], None] | None = None
    covered_by: str | None = None     # succès prouvé par un test dédié, hors table


@dataclass(frozen=True)
class Failure:
    """Un code d'erreur qu'une route peut rendre, et le corps qui le déclenche."""

    method: str
    path: str
    status: int
    code: str
    body: Any = None
    raw: bytes | None = None
    headers: dict[str, str] | None = None
    prepare: Callable[[Any, Any, World], None] | None = None


class FakeDeezer:
    def __init__(self, album: dict | None) -> None:
        self._album = album

    def album(self, album_id: int) -> dict | None:
        return dict(self._album, id=album_id) if self._album else None

    def artist(self, artist_id: int) -> dict | None:
        return None

    def top_tracks(self, artist_id: int, limit: int = 10) -> list:
        return []


def _with_deezer(app, monkeypatch, world) -> None:
    app.deezer = FakeDeezer(DEEZER_ALBUM)


def _with_preview(app, monkeypatch, world) -> None:
    """Le téléchargement d'une écoute est remplacé par la fixture audio, déjà posée au bon endroit."""
    from conftest import FIXTURES
    from melos import downloader as downloader_module

    def fake(app_, video_id, target_stem, progress):
        path = str(target_stem) + ".m4a"
        shutil.copy(FIXTURES / "tone-a.m4a", path)
        return path

    monkeypatch.setattr(downloader_module, "download_audio", fake)
    folder = Path(app.music_dir()) / downloader_module.TEMP_DIR_NAME / "preview"
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURES / "tone-a.m4a", folder / f"{world.choice_dl}-{world.preview_video}.m4a")


def _no_deezer(app, monkeypatch, world) -> None:
    app.deezer = FakeDeezer(None)


def _catalog_reply(app, monkeypatch, world) -> None:
    """Le routeur garde une alias de module : c'est lui qu'on remplace, pas le client."""
    from melos.routes import search as search_routes
    monkeypatch.setattr(search_routes, "_search_catalog", lambda app_, query, limit: {
        "query": query, "reference": None, "best": None, "needs_choice": False,
        "candidates": [], "artists": [], "cached": False})


def _spotify_reply(app, monkeypatch, world) -> None:
    monkeypatch.setattr(spotify_module, "fetch_playlist", lambda app_, url: {
        "source": "embed", "name": "Liste", "owner": None, "cover": None, "total": 0,
        "truncated": False, "notes": [], "items": []})


def _followable(app, monkeypatch, world) -> None:
    monkeypatch.setattr(follows, "resolve_deezer_artist",
                        lambda app_, artist_id=None, name=None: {"id": 777, "name": name or "PNL",
                                                                 "picture": None})


def _cover_fetch_fails(app, monkeypatch, world) -> None:
    """Une adresse d'hôte autorisé qui ne répond pas : jamais de réseau dans un test."""
    from melos import covers
    monkeypatch.setattr(covers, "fetch_image",
                        lambda url, timeout=8.0: (_ for _ in ()).throw(OSError("hôte muet")))


def _lyrics_reply(payload: Any, status: int = 200):
    class FakeLyrics:
        def get_json(self, path, params=None):
            return status, payload

    def prepare(app, monkeypatch, world):
        app.lyrics_client = FakeLyrics()

    return prepare


def _lyrics_network_error(app, monkeypatch, world):
    class Broken:
        def get_json(self, path, params=None):
            raise OSError("LRCLIB injoignable")

    app.lyrics_client = Broken()


def _routes() -> list[Route]:
    return [
        # ------------------------------------------------------------ backup
        Route("POST", "/api/backup", {"archive": str, "size": int, "created_at": str}),
        Route("GET", "/api/backup", {"items": list}),
        Route("POST", "/api/backup/inspect",
              {"format": str, "format_version": int, "app_version": str, "created_at": str,
               "tracks": int, "covers": int, "database": str, "schema_version": int},
              body={"path": "{archive}"}),
        # La restauration remplace la base : sa forme de succès a son propre test.
        Route("POST", "/api/backup/restore",
              covered_by="test_restore_returns_the_archive_state"),

        # ------------------------------------------------------------ custom mixes
        Route("GET", "/api/custom-mixes", {"day": str, "items": list}),
        Route("POST", "/api/custom-mixes", {"mix": dict},
              body={"name": "Nouveau mix", "artist_ids": ["{artist}"]}),
        Route("GET", "/api/custom-mixes/{custom_mix}", {"mix": dict, "tracks": list}),
        Route("PATCH", "/api/custom-mixes/{custom_mix}", {"mix": dict}, body={"name": "Renommé"}),
        Route("DELETE", "/api/custom-mixes/{custom_mix}", {"ok": bool}),
        Route("POST", "/api/custom-mixes/{custom_mix}/image", {"mix": dict},
              raw=JPEG, headers={"Content-Type": "image/jpeg"}),
        Route("DELETE", "/api/custom-mixes/{custom_mix}/image", {"mix": dict}),

        # ------------------------------------------------------------ catalogue
        Route("GET", "/api/deezer/albums/{album}",
              {"album": dict, "tracks": list, "missing": int}, prepare=_with_deezer),
        Route("GET", "/api/discoveries", {"week": str, "items": list}),
        # La Corbeille : les titres retirés, et leur sort (décision du 10 décembre 2026).
        Route("GET", "/api/trash", {"items": list, "count": int, "days": int}),
        Route("POST", "/api/trash/purge", {"deleted": int, "file_trashed": int}),

        # ------------------------------------------------------------ downloads
        Route("POST", "/api/downloads", {"download": dict},
              body={"query": "pnl da", "title": "DA", "artist": "PNL"}),
        Route("POST", "/api/downloads/batch",
              {"playlist_id": "any", "queued": int, "already_in_library": int,
               "already_queued": int, "download_ids": list},
              body={"items": [{"title": "Nouveau", "artist": "PNL", "album": "Disque"}]}),
        Route("GET", "/api/downloads", {"items": list, "active": int, "choice": int, "errors": int,
                                        "paused_until": "any"}),
        Route("GET", "/api/downloads?scope=recent",
              {"items": list, "active": int, "choice": int, "errors": int,
               "failed": list, "failed_total": int, "choices": list}),
        Route("GET", "/api/downloads/{done_dl}", {"download": dict}),
        Route("POST", "/api/downloads/{choice_dl}/choose", {"download": dict},
              body={"video_id": "vid-choix"}),
        Route("POST", "/api/downloads/{error_dl}/retry", {"download": dict}),
        Route("POST", "/api/downloads/{choice_dl}/preview",
              {"video_id": str, "duration": "any", "url": str},
              body={"video_id": "vid-choix"}, prepare=_with_preview),
        Route("GET", "/api/downloads/{choice_dl}/preview/{preview_video}", binary="audio/mp4",
              prepare=_with_preview),
        Route("DELETE", "/api/downloads/{queued_dl}", {"cancelled": bool, "deleted": bool}),
        Route("POST", "/api/downloads/clear", {"cleared": int}),
        Route("POST", "/api/downloads/resume", {"paused_until": "any"}, body={}),
        Route("POST", "/api/albums/download",
              {"playlist_id": "any", "queued": int, "already_in_library": int,
               "already_queued": int, "download_ids": list},
              body={"deezer_album_id": 71}, prepare=_with_deezer),

        # ------------------------------------------------------------ edit
        Route("PATCH", "/api/tracks/{track}", {"track": dict}, body={"title": "DA (édit)"}),
        Route("PATCH", "/api/albums/{album}", {"album": dict}, body={"year": 2019}),
        Route("GET", "/api/artists/{artist}/merge-preview?into={other_artist}",
              {"from": dict, "into": dict, "tracks": int, "albums": int, "conflicts": list}),
        Route("POST", "/api/artists/{artist}/merge", {"artist": dict},
              body={"into": "{other_artist}"}),
        Route("POST", "/api/albums/{album}/cover", {"album": dict},
              raw=JPEG, headers={"Content-Type": "image/jpeg"}),

        # ------------------------------------------------------------ export
        Route("GET", "/api/playlists/{playlist}/export.m3u", binary="audio/x-mpegurl"),
        Route("GET", "/api/playlists/{playlist}/export.csv", binary="text/csv"),
        Route("GET", "/api/albums/{album}/export.m3u", binary="audio/x-mpegurl"),

        # ------------------------------------------------------------ artiste aimé, Radar
        Route("POST", "/api/artists/{artist}/like", {"artist": dict}, body={"liked": True},
              prepare=_followable),
        Route("GET", "/api/radar",
              {"playlist_id": int, "tracks": list, "releases": list, "retention_days": int,
               "last_check_at": "any", "job": "any", "artists": list}),
        Route("POST", "/api/radar/check", {"job": dict}),
        Route("POST", "/api/radar/retention", {"deleted": int, "kept_liked": int}),
        Route("GET", "/api/artists/{artist}/discography",
              {"artist_id": int, "deezer_id": "any", "items": list}),

        # ------------------------------------------------------------ health
        Route("GET", "/api/health/files", {"missing": list, "orphans": list, "counts": dict}),
        Route("POST", "/api/health/files/forget", {"forgotten": list, "ignored": list, "counts": dict},
              body={"track_ids": ["{gone}"]}),
        Route("POST", "/api/tracks/{track}/relink", {"track": dict},
              body={"path": "{relink_file}"}),
        Route("POST", "/api/tracks/relink-folder", {"relinked": int, "missing": int},
              body={"from": "/dossier/absent", "to": "/dossier/absent-aussi"}),

        # ------------------------------------------------------------ history
        Route("GET", "/api/history?limit=20", {"items": list, "next_before": "any"}),
        Route("POST", "/api/history/playlist", {"playlist_id": int, "created": bool, "tracks": int},
              body={"days": 30, "name": "Écoutes du contrat"}),
        Route("GET", "/api/home",
              {"track_count": int, "mixes": list, "recent": list, "albums": list, "added": list,
               "playlists": list, "radar": dict, "downloads": dict}),

        # ------------------------------------------------------------ jobs
        Route("GET", "/api/jobs", {"jobs": dict}),
        Route("POST", "/api/jobs/{import_job}/resume", {"job": dict}),

        # ------------------------------------------------------------ library
        Route("GET", "/api/tracks?artist={artist}", {"items": list, "total": int}),
        Route("GET", "/api/tracks/{track}", {"track": dict}),
        Route("DELETE", "/api/tracks/{other}", {"deleted": bool, "file_deleted": bool}),
        Route("POST", "/api/tracks/{track}/like", {"track": dict, "can_delete_file": bool},
              body={"liked": True}),
        Route("POST", "/api/tracks/{track}/mute", {"track": dict}, body={"muted": True}),
        Route("POST", "/api/tracks/delete", {"deleted": int, "files": int},
              body={"ids": ["{other}"]}),
        Route("DELETE", "/api/albums/{second_album}", {"deleted": int, "files": int, "album": str}),
        Route("POST", "/api/albums/{album}/like", {"album": dict}, body={"liked": True}),
        Route("GET", "/api/albums", {"items": list}),
        Route("GET", "/api/albums/{album}/tracklist",
              {"album": dict, "rows": list, "missing": int, "present": int, "source": str,
               "deezer_id": "any"}),
        Route("GET", "/api/albums/{album}", {"album": dict, "tracks": list}),
        Route("GET", "/api/artists", {"items": list}),
        Route("GET", "/api/artists/{empty_artist}",
              {"artist": dict, "albums": list, "singles": list, "top_tracks": list,
               "track_count": int}),
        Route("POST", "/api/artists/open", {"artist_id": int}, body={"name": "Artiste ouvert"}),
        Route("GET", "/api/artists/{artist}/top", {"items": list}),
        Route("GET", "/api/liked", {"items": list}),
        Route("POST", "/api/library/import", {"job": dict}, body={"path": "{import_dir}"}),
        Route("POST", "/api/library/adopt", {"added": list, "skipped": list},
              body={"paths": ["{audio_file}"]}),
        Route("GET", "/api/library/import", {"job": "any"}),
        Route("GET", "/api/fs?path={browse_dir}", {"path": str, "parent": "any", "home": str,
                                                   "entries": list}),
        Route("GET", "/api/search/local?q=pnl",
              {"tracks": list, "albums": list, "artists": list, "playlists": list}),

        # ------------------------------------------------------------ lyrics
        Route("GET", "/api/tracks/{other}/lyrics",
              {"track_id": int, "synced": list, "plain": "any", "instrumental": bool,
               "source": dict, "cached": bool},
              prepare=_lyrics_reply([{"id": 5, "trackName": "Naha", "artistName": "PNL",
                                      "albumName": "Deux frères", "duration": 230,
                                      "syncedLyrics": "[00:01.00]Salut",
                                      "plainLyrics": "Salut"}])),
        Route("GET", "/api/search/lyrics?q=salut", {"items": list}),

        # ------------------------------------------------------------ media
        Route("GET", "/api/health",
              {"ok": bool, "app": str, "version": str, "data_dir": str, "music_dir": str,
               "port": int}),
        Route("GET", "/api/stream/{track}", binary="audio/mp4"),
        Route("GET", "/media/covers/{cover_name}", binary="image/jpeg"),
        Route("GET", "/api/image?u={image_url}", binary="image/jpeg"),
        Route("GET", "/api/version", {"version": str}),

        # ------------------------------------------------------------ mixes
        Route("GET", "/api/mixes", {"day": str, "items": list}),
        Route("GET", "/api/mixes/{mix}", {"mix": dict, "tracks": list}),
        Route("POST", "/api/mixes/regenerate", {"items": list}),

        # ------------------------------------------------------------ notices
        Route("GET", "/api/notices", {"notices": list}),
        Route("DELETE", "/api/notices/{missing}", {"ok": bool}),

        # ------------------------------------------------------------ offline
        Route("GET", "/api/offline/library", {"items": list, "bytes": int}),
        Route("POST", "/api/offline/tracks", {"items": list, "missing": list, "bytes": int},
              body={"ids": ["{track}"]}),
        Route("GET", "/api/offline/device?name=iPhone", {"device": "any"}),
        Route("PUT", "/api/offline/device", {"device": "any"},
              body={"name": "iPhone", "collections": [], "track_count": 0, "bytes": 0}),

        # ------------------------------------------------------------ player
        Route("GET", "/api/queue", {"track_ids": list, "index": int, "updated_at": "any"}),
        Route("PUT", "/api/queue", {"track_ids": list, "index": int, "updated_at": str},
              body={"track_ids": ["{track}"], "index": 0}),
        Route("GET", "/api/player", {"state": "any", "tracks": list}),
        Route("PUT", "/api/player", {"ok": bool}, body={"queue": ["{track}"], "index": 0}),
        Route("POST", "/api/plays", {"ok": bool, "duplicate": bool},
              body={"track_id": "{track}", "seconds": 31, "play_id": "contrat-0001"}),

        # ------------------------------------------------------------ playlists
        Route("GET", "/api/playlists", {"items": list}),
        Route("POST", "/api/playlists", {"playlist": dict}, body={"name": "Nouvelle liste"}),
        Route("GET", "/api/playlists/{playlist}", {"playlist": dict, "tracks": list}),
        Route("PATCH", "/api/playlists/{playlist}", {"playlist": dict}, body={"name": "Renommée"}),
        Route("DELETE", "/api/playlists/{playlist}", {"ok": bool}),
        Route("POST", "/api/playlists/{playlist}/tracks", {"added": int, "playlist": dict},
              body={"track_ids": ["{track}"]}),
        Route("DELETE", "/api/playlists/{playlist}/tracks/{other}", {"removed": bool}),
        Route("PUT", "/api/playlists/{playlist}/order", {"ok": bool},
              body={"track_ids": ["{track}", "{other}"]}),
        Route("POST", "/api/playlists/{playlist}/image", {"playlist": dict},
              raw=JPEG, headers={"Content-Type": "image/jpeg"}),
        Route("DELETE", "/api/playlists/{playlist}/image", {"playlist": dict}),

        # ------------------------------------------------------------ search
        Route("GET", "/api/search/history", {"artists": list, "queries": list}),
        Route("POST", "/api/search/history", {"artists": list, "queries": list}, body={"q": "pnl"}),
        Route("DELETE", "/api/search/history?q=pnl", {"artists": list, "queries": list}),
        Route("DELETE", "/api/search/history", {"artists": list, "queries": list}),
        Route("GET", "/api/search/catalog?q=pnl",
              {"query": str, "reference": "any", "best": "any", "needs_choice": bool,
               "candidates": list, "artists": list, "cached": bool}, prepare=_catalog_reply),

        # ------------------------------------------------------------ service
        Route("GET", "/api/service",
              {"available": bool, "enabled": bool, "running": bool, "pid": "any", "label": str,
               "plist": "any"}),
        Route("POST", "/api/service/uninstall",
              {"available": bool, "enabled": bool, "running": bool, "pid": "any", "label": str,
               "plist": "any"}),

        # ------------------------------------------------------------ settings
        Route("GET", "/api/settings",
              {"version": str, "music_dir": str, "data_dir": str, "radar_days": int, "disk": dict,
               "ytdlp": dict, "tools": dict, "spotify": dict, "lan_access": bool,
               "auto_update_check": bool, "auto_backup": bool, "normalize_volume": bool,
               "addresses": list}),
        Route("PATCH", "/api/settings",
              {"version": str, "music_dir": str, "normalize_volume": bool},
              body={"normalize_volume": False}),
        Route("POST", "/api/settings/ytdlp/update", {"job": dict}),
        Route("POST", "/api/settings/restart", {"ok": bool}),

        # ------------------------------------------------------------ spotify
        Route("POST", "/api/spotify/parse",
              {"source": str, "name": "any", "owner": "any", "cover": "any", "total": "any",
               "truncated": bool, "notes": list, "items": list},
              body={"url": "https://open.spotify.com/playlist/3cEYpjA9oz9GiPac4AsH4n"},
              prepare=_spotify_reply),
        Route("POST", "/api/spotify/csv",
              {"source": str, "name": "any", "owner": "any", "cover": "any", "total": "any",
               "truncated": bool, "notes": list, "items": list},
              raw=(FIXTURES / "spotify" / "exportify.csv").read_bytes(),
              headers={"Content-Type": "text/csv; charset=utf-8"}),

        # ------------------------------------------------------------ stats
        Route("GET", "/api/stats",
              {"period": dict, "totals": dict, "top": "any", "shapes": "any",
               "discoveries": "any", "obsessions": "any"}),
        Route("POST", "/api/stats/playlist", {"playlist_id": int, "created": bool, "tracks": int},
              body={"year": "{played_year}"}),

        # ------------------------------------------------------------ updates
        Route("GET", "/api/update",
              {"current": str, "latest": "any", "available": bool, "checked_at": "any",
               "notes": "any", "url": "any", "published_at": "any", "error": "any", "job": "any",
               "repo": str, "bundled": bool}),
        Route("POST", "/api/update/check",
              {"current": str, "latest": "any", "available": bool, "error": "any"}),

        # ------------------------------------------------------------ verify
        Route("GET", "/api/library/verify", root={"checked": int, "errors": int, "mismatches": list},
              prepare=_verifiable),
    ]


def _verifiable(app, monkeypatch, world):
    """Un titre venu de YouTube et un client qui répond : la route interroge le catalogue."""
    from melos import models
    with app.db() as conn:
        artist_id = models.upsert_artist(conn, "Brume Électrique")
        album_id = models.upsert_album(conn, "Atlas", artist_id, None)
        models.save_track(conn, {
            "title": "Atlas", "artist_id": artist_id, "album_id": album_id,
            "duration": 231, "path": "/tmp/atlas.m4a", "yt_id": "atlas", "source": "download",
        })

    class Client:
        def video(self, video_id):
            return {"video_id": video_id, "title": "Atlas", "author": "Brume Électrique", "duration": 231}

    app.ytm = Client()


def _failures() -> list[Failure]:
    return [
        # ------------------------------------------------------------ backup
        Failure("POST", "/api/backup/inspect", 422, "path_missing", body={}),
        Failure("POST", "/api/backup/inspect", 422, "backup_invalid",
                body={"path": "/nope/absent.zip"}),
        Failure("POST", "/api/backup/restore", 422, "name_missing", body={}),
        Failure("POST", "/api/backup/restore", 400, "backup_name_invalid",
                body={"name": "../evasion.zip"}),
        Failure("POST", "/api/backup/restore", 404, "backup_not_found",
                body={"name": "melos-inexistant.zip"}),
        Failure("POST", "/api/backup/restore", 400, "backup_invalid",
                body={"name": "{bad_archive}"}),
        Failure("POST", "/api/backup/restore", 409, "download_in_progress",
                body={"name": "{archive_name}"}),

        # ------------------------------------------------------------ custom mixes
        Failure("POST", "/api/custom-mixes", 422, "name_required", body={}),
        Failure("POST", "/api/custom-mixes", 422, "artist_ids_invalid",
                body={"name": "Mix", "artist_ids": "pnl"}),
        Failure("POST", "/api/custom-mixes", 422, "artist_id_invalid",
                body={"name": "Mix", "artist_ids": ["abc"]}),
        Failure("POST", "/api/custom-mixes", 422, "artist_required",
                body={"name": "Mix", "artist_ids": []}),
        Failure("POST", "/api/custom-mixes", 422, "artist_not_found",
                body={"name": "Mix", "artist_ids": [MISSING]}),
        Failure("GET", "/api/custom-mixes/{missing}", 404, "custom_mix_not_found"),
        Failure("PATCH", "/api/custom-mixes/{missing}", 404, "custom_mix_not_found",
                body={"name": "x"}),
        Failure("PATCH", "/api/custom-mixes/{custom_mix}", 422, "name_required", body={}),
        Failure("DELETE", "/api/custom-mixes/{missing}", 404, "custom_mix_not_found"),
        Failure("POST", "/api/custom-mixes/{custom_mix}/image", 422, "image_missing",
                raw=b"", headers={"Content-Type": "image/jpeg"}),
        Failure("POST", "/api/custom-mixes/{custom_mix}/image", 422, "image_invalid",
                raw=b"pas une image", headers={"Content-Type": "image/jpeg"}),
        Failure("POST", "/api/custom-mixes/{missing}/image", 404, "custom_mix_not_found",
                raw=JPEG, headers={"Content-Type": "image/jpeg"}),
        Failure("DELETE", "/api/custom-mixes/{missing}/image", 404, "custom_mix_not_found"),

        # ------------------------------------------------------------ catalogue
        Failure("GET", "/api/deezer/albums/71", 404, "album_not_found", prepare=_no_deezer),

        # ------------------------------------------------------------ downloads
        Failure("POST", "/api/downloads", 422, "video_required", body={}),
        Failure("POST", "/api/downloads", 422, "invalid_like",
                body={"query": "pnl", "like": "oui"}),
        Failure("POST", "/api/downloads", 422, "playlist_invalid",
                body={"query": "pnl", "playlist_id": "abc"}),
        Failure("POST", "/api/downloads", 404, "playlist_not_found",
                body={"query": "pnl", "playlist_id": MISSING}),
        Failure("POST", "/api/downloads/batch", 422, "source_invalid", body={"source": "nope"}),
        Failure("POST", "/api/downloads/batch", 422, "items_invalid", body={"items": "nope"}),
        Failure("POST", "/api/downloads/batch", 422, "items_empty", body={"items": []}),
        Failure("POST", "/api/downloads/batch", 422, "batch_too_large",
                body={"items": [{"title": "x"}] * 2001}),
        Failure("GET", "/api/downloads/{missing}", 404, "download_not_found"),
        Failure("POST", "/api/downloads/{missing}/choose", 404, "download_not_found",
                body={"video_id": "v"}),
        Failure("POST", "/api/downloads/{done_dl}/choose", 422, "video_required", body={}),
        Failure("POST", "/api/downloads/{queued_dl}/choose", 409, "not_choosing",
                body={"video_id": "v"}),
        Failure("POST", "/api/downloads/{missing}/retry", 404, "download_not_found"),
        Failure("POST", "/api/downloads/{done_dl}/retry", 409, "not_failed"),
        Failure("DELETE", "/api/downloads/{missing}", 404, "download_not_found"),
        Failure("DELETE", "/api/downloads/{running_dl}", 409, "download_running"),
        Failure("POST", "/api/albums/download", 422, "album_id_invalid", body={}),
        Failure("POST", "/api/albums/download", 502, "deezer_unavailable",
                body={"deezer_album_id": 71}, prepare=_no_deezer),
        Failure("POST", "/api/albums/download", 422, "album_empty",
                body={"deezer_album_id": 71},
                prepare=lambda app, mp, w: setattr(app, "deezer", FakeDeezer({"tracks": []}))),

        # ------------------------------------------------------------ edit
        Failure("PATCH", "/api/tracks/{missing}", 404, "track_not_found", body={"title": "x"}),
        Failure("PATCH", "/api/tracks/{track}", 422, "unknown_field", body={"nope": 1}),
        Failure("PATCH", "/api/tracks/{track}", 422, "no_fields", body={}),
        Failure("PATCH", "/api/tracks/{track}", 422, "title_invalid", body={"title": "  "}),
        Failure("PATCH", "/api/tracks/{track}", 422, "artist_invalid", body={"artist": ""}),
        Failure("PATCH", "/api/tracks/{track}", 422, "album_invalid", body={"album": 7}),
        Failure("PATCH", "/api/tracks/{track}", 422, "year_invalid", body={"year": "abc"}),
        Failure("PATCH", "/api/tracks/{track}", 422, "track_no_invalid", body={"track_no": 1.5}),
        Failure("PATCH", "/api/tracks/{track}", 422, "disc_no_invalid", body={"disc_no": True}),
        Failure("PATCH", "/api/albums/{missing}", 404, "album_not_found", body={"title": "x"}),
        Failure("PATCH", "/api/albums/{album}", 422, "unknown_field", body={"nope": 1}),
        Failure("PATCH", "/api/albums/{album}", 422, "no_fields", body={}),
        Failure("PATCH", "/api/albums/{album}", 422, "title_invalid", body={"title": ""}),
        Failure("PATCH", "/api/albums/{album}", 422, "artist_invalid", body={"artist": ""}),
        Failure("PATCH", "/api/albums/{album}", 422, "year_invalid", body={"year": -1}),
        Failure("PATCH", "/api/albums/{second_album}", 409, "album_exists",
                body={"title": "Deux frères"}),
        Failure("GET", "/api/artists/{missing}/merge-preview?into={other_artist}", 404,
                "artist_not_found"),
        Failure("GET", "/api/artists/{artist}/merge-preview", 422, "artist_invalid"),
        Failure("GET", "/api/artists/{artist}/merge-preview?into={artist}", 422, "same_artist"),
        Failure("POST", "/api/artists/{artist}/merge", 422, "artist_invalid", body={}),
        Failure("POST", "/api/artists/{artist}/merge", 422, "same_artist",
                body={"into": "{artist}"}),
        Failure("POST", "/api/artists/{missing}/merge", 404, "artist_not_found",
                body={"into": "{other_artist}"}),
        Failure("POST", "/api/albums/{missing}/cover", 404, "album_not_found",
                raw=JPEG, headers={"Content-Type": "image/jpeg"}),
        Failure("POST", "/api/albums/{album}/cover", 422, "image_host_refused",
                body={"url": "https://exemple.invalid/pochette.jpg"}),
        Failure("POST", "/api/albums/{album}/cover", 422, "image_unavailable",
                body={"url": "{image_url}"}, prepare=_cover_fetch_fails),
        Failure("POST", "/api/albums/{album}/cover", 422, "image_missing",
                raw=b"", headers={"Content-Type": "image/jpeg"}),
        Failure("POST", "/api/albums/{album}/cover", 422, "image_invalid",
                raw=b"pas une image", headers={"Content-Type": "image/jpeg"}),
        Failure("POST", "/api/albums/{album}/cover", 413, "image_too_large",
                raw=JPEG + b"\x00" * (8 * 1024 * 1024),
                headers={"Content-Type": "image/jpeg"}),

        # ------------------------------------------------------------ export
        Failure("GET", "/api/playlists/{missing}/export.m3u", 404, "playlist_not_found"),
        Failure("GET", "/api/playlists/{missing}/export.csv", 404, "playlist_not_found"),
        Failure("GET", "/api/albums/{missing}/export.m3u", 404, "album_not_found"),

        # ------------------------------------------------------------ artiste aimé, Radar
        Failure("POST", "/api/artists/{missing}/like", 404, "artist_not_found", body={"liked": True}),
        Failure("POST", "/api/artists/{artist}/like", 422, "liked_invalid", body={"liked": "oui"}),
        Failure("GET", "/api/artists/{missing}/discography", 404, "artist_not_found"),

        # ------------------------------------------------------------ health
        Failure("POST", "/api/health/files/forget", 422, "invalid_track_ids", body={}),
        Failure("POST", "/api/tracks/{missing}/relink", 404, "track_not_found",
                body={"path": "{relink_file}"}),
        Failure("POST", "/api/tracks/{track}/relink", 422, "path_invalid", body={}),
        Failure("POST", "/api/tracks/{gone}/relink", 422, "path_invalid",
                body={"path": "/nope/absent.m4a"}),
        Failure("POST", "/api/tracks/{gone}/relink", 422, "path_invalid",
                body={"path": "{import_dir}"}),
        Failure("POST", "/api/tracks/{gone}/relink", 422, "format_unsupported",
                body={"path": "{opus_file}"}),
        Failure("POST", "/api/tracks/{gone}/relink", 409, "path_in_use",
                body={"path": "{relink_file}"}, prepare=_relink_taken),
        Failure("POST", "/api/tracks/{gone}/relink", 422, "duration_mismatch",
                body={"path": "{audio_file}"}),
        Failure("POST", "/api/tracks/relink-folder", 422, "path_invalid", body={}),
        Failure("POST", "/api/tracks/relink-folder", 422, "path_invalid", body={"from": "/nope"}),

        # ------------------------------------------------------------ history
        Failure("GET", "/api/history?limit=abc", 422, "limit_invalid"),
        Failure("GET", "/api/history?limit=0", 422, "limit_invalid"),
        Failure("GET", "/api/history?before=nimporte-quoi", 422, "before_invalid"),
        Failure("POST", "/api/history/playlist", 422, "days_invalid", body={"days": "abc"}),
        Failure("POST", "/api/history/playlist", 422, "days_invalid", body={"days": 0}),
        Failure("POST", "/api/history/playlist", 422, "period_empty", body={"days": 1}),

        # ------------------------------------------------------------ jobs
        Failure("POST", "/api/jobs/inconnu/resume", 404, "job_not_found"),
        Failure("POST", "/api/jobs/demo-running/resume", 409, "job_running"),
        Failure("POST", "/api/jobs/demo-done/resume", 422, "job_not_resumable"),
        Failure("POST", "/api/jobs/ytdlp/resume", 422, "job_not_resumable"),

        # ------------------------------------------------------------ library
        Failure("GET", "/api/tracks?artist=abc", 400, "artist_invalid"),
        Failure("GET", "/api/tracks?limit=abc", 400, "bad_request"),
        Failure("GET", "/api/tracks/{missing}", 404, "track_not_found"),
        Failure("DELETE", "/api/tracks/{missing}", 404, "track_not_found"),
        Failure("POST", "/api/tracks/{missing}/mute", 404, "track_not_found", body={"muted": True}),
        Failure("POST", "/api/tracks/{track}/mute", 422, "invalid_muted", body={"muted": "oui"}),
        Failure("POST", "/api/tracks/{missing}/like", 404, "track_not_found",
                body={"liked": True}),
        Failure("POST", "/api/tracks/{track}/like", 422, "invalid_liked", body={"liked": "oui"}),
        Failure("POST", "/api/tracks/delete", 422, "no_tracks", body={}),
        Failure("POST", "/api/tracks/delete", 422, "no_tracks", body={"ids": []}),
        Failure("DELETE", "/api/albums/{missing}", 404, "album_not_found"),
        Failure("POST", "/api/albums/{missing}/like", 404, "album_not_found",
                body={"liked": True}),
        Failure("POST", "/api/albums/{album}/like", 422, "liked_invalid", body={}),
        Failure("GET", "/api/albums/{missing}/tracklist", 404, "album_not_found"),
        Failure("GET", "/api/albums/{missing}", 404, "album_not_found"),
        Failure("GET", "/api/artists/{missing}", 404, "artist_not_found"),
        Failure("POST", "/api/artists/open", 422, "artist_required", body={}),
        Failure("POST", "/api/artists/open", 422, "deezer_id_invalid",
                body={"name": "PNL", "deezer_id": "abc"}),
        Failure("GET", "/api/artists/{missing}/top", 404, "artist_not_found"),
        Failure("POST", "/api/library/import", 422, "path_invalid", body={"path": "/nope/absent"}),
        Failure("POST", "/api/library/import", 422, "path_invalid", body={"paths": []}),
        Failure("POST", "/api/library/import", 422, "path_invalid", body={"paths": "nope"}),
        Failure("POST", "/api/library/adopt", 422, "paths_required", body={}),
        Failure("GET", "/api/fs?path=/nope/absent", 422, "path_invalid"),

        # ------------------------------------------------------------ lyrics
        Failure("GET", "/api/tracks/{missing}/lyrics", 404, "track_not_found"),
        Failure("GET", "/api/tracks/{track}/lyrics", 503, "offline"),
        Failure("GET", "/api/tracks/{track}/lyrics", 404, "lyrics_not_found",
                prepare=_lyrics_reply([])),
        Failure("GET", "/api/tracks/{track}/lyrics", 503, "lyrics_rate_limited",
                prepare=_lyrics_reply(None, status=429)),
        Failure("GET", "/api/tracks/{track}/lyrics", 502, "lyrics_unavailable",
                prepare=_lyrics_reply(None, status=500)),
        Failure("GET", "/api/tracks/{track}/lyrics", 502, "lyrics_unavailable",
                prepare=_lyrics_network_error),

        # ------------------------------------------------------------ media
        Failure("GET", "/api/stream/{missing}", 404, "track_not_found"),
        Failure("GET", "/api/stream/{gone}", 404, "file_missing"),
        Failure("GET", "/media/covers/pas-une-pochette", 404, "not_found"),
        Failure("GET", "/media/covers/absenteabsente.jpg", 404, "file_missing"),
        Failure("GET", "/api/image", 400, "image_host_refused"),
        Failure("GET", "/api/image?u=https://exemple.invalid/x.jpg", 400, "image_host_refused"),
        Failure("GET", "/api/image?u=https://e-cdns-images.dzcdn.net/images/cover/absente.jpg",
                503, "offline"),

        # ------------------------------------------------------------ mixes
        Failure("GET", "/api/mixes/{missing}", 404, "mix_not_found"),

        # ------------------------------------------------------------ player
        Failure("POST", "/api/offline/tracks", 422, "ids_invalid", body={"ids": "nope"}),
        Failure("POST", "/api/offline/tracks", 422, "ids_invalid", body={"ids": [0]}),
        Failure("GET", "/api/offline/device", 422, "device_name_invalid"),
        Failure("PUT", "/api/offline/device", 422, "device_name_invalid", body={"name": ""}),
        Failure("PUT", "/api/offline/device", 422, "device_invalid",
                body={"name": "iPhone", "collections": [{"key": "x", "kind": "nope"}]}),
        Failure("PUT", "/api/queue", 422, "queue_invalid", body={"track_ids": "nope"}),
        Failure("PUT", "/api/queue", 422, "queue_too_long", body={"track_ids": [1] * 501}),
        Failure("PUT", "/api/queue", 422, "queue_invalid", body={"track_ids": ["abc"]}),
        Failure("PUT", "/api/queue", 422, "queue_invalid", body={"track_ids": [-1]}),
        Failure("PUT", "/api/queue", 422, "queue_invalid", body={"track_ids": [True]}),
        Failure("PUT", "/api/queue", 422, "queue_index_invalid",
                body={"track_ids": [], "index": 3}),
        Failure("PUT", "/api/queue", 422, "queue_index_invalid",
                body={"track_ids": ["{track}"], "index": "0"}),
        Failure("PUT", "/api/queue", 422, "queue_index_invalid",
                body={"track_ids": ["{track}"], "index": 5}),
        Failure("POST", "/api/plays", 422, "invalid", body={}),
        Failure("POST", "/api/plays", 404, "track_not_found", body={"track_id": MISSING}),
        Failure("POST", "/api/plays", 422, "invalid_played_at",
                body={"track_id": "{track}", "seconds": 31, "played_at": "2001-01-01T00:00:00Z"}),

        # ------------------------------------------------------------ playlists
        Failure("POST", "/api/playlists", 422, "name_required", body={}),
        Failure("GET", "/api/playlists/{missing}", 404, "playlist_not_found"),
        Failure("PATCH", "/api/playlists/{missing}", 404, "playlist_not_found",
                body={"name": "x"}),
        Failure("PATCH", "/api/playlists/{playlist}", 422, "name_required", body={}),
        Failure("PATCH", "/api/playlists/{radar}", 409, "playlist_locked", body={"name": "x"}),
        Failure("DELETE", "/api/playlists/{missing}", 404, "playlist_not_found"),
        Failure("DELETE", "/api/playlists/{radar}", 409, "playlist_locked"),
        Failure("POST", "/api/playlists/{missing}/tracks", 404, "playlist_not_found",
                body={"track_ids": []}),
        Failure("POST", "/api/playlists/{playlist}/tracks", 422, "invalid",
                body={"track_ids": "nope"}),
        Failure("DELETE", "/api/playlists/{missing}/tracks/{track}", 404, "playlist_not_found"),
        Failure("PUT", "/api/playlists/{missing}/order", 404, "playlist_not_found",
                body={"track_ids": []}),
        Failure("PUT", "/api/playlists/{playlist}/order", 422, "invalid", body={}),
        Failure("PUT", "/api/playlists/{playlist}/order", 422, "order_mismatch",
                body={"track_ids": []}),
        Failure("POST", "/api/playlists/{missing}/image", 404, "playlist_not_found",
                raw=JPEG, headers={"Content-Type": "image/jpeg"}),
        Failure("POST", "/api/playlists/{playlist}/image", 422, "image_missing",
                raw=b"", headers={"Content-Type": "image/jpeg"}),
        Failure("POST", "/api/playlists/{playlist}/image", 422, "image_invalid",
                raw=b"pas une image", headers={"Content-Type": "image/jpeg"}),
        Failure("POST", "/api/playlists/{radar}/image", 409, "playlist_locked",
                raw=JPEG, headers={"Content-Type": "image/jpeg"}),
        Failure("DELETE", "/api/playlists/{radar}/image", 409, "playlist_locked"),
        Failure("DELETE", "/api/playlists/{missing}/image", 404, "playlist_not_found"),

        # ------------------------------------------------------------ search
        Failure("GET", "/api/search/catalog", 422, "query_too_short"),
        Failure("GET", "/api/search/catalog?q=a", 422, "query_too_short"),
        Failure("GET", "/api/search/catalog?q=pnl&limit=abc", 400, "bad_request"),
        Failure("GET", "/api/search/catalog?q=pnl", 503, "catalog_unavailable"),
        Failure("POST", "/api/search/history", 422, "query_empty", body={"q": "  "}),
        Failure("POST", "/api/search/history", 422, "artist_id_invalid", body={"artist_id": "x"}),
        Failure("POST", "/api/search/history", 404, "artist_not_found", body={"artist_id": "{missing}"}),

        # ------------------------------------------------------------ service
        Failure("POST", "/api/service/install", 422, "service_refused"),
        Failure("POST", "/api/service/repair", 409, "not_bundle"),

        # ------------------------------------------------------------ settings
        Failure("PATCH", "/api/settings", 422, "radar_days_invalid", body={"radar_days": "abc"}),
        Failure("PATCH", "/api/settings", 422, "radar_days_invalid", body={"radar_days": 3}),
        Failure("PATCH", "/api/settings", 422, "music_dir_invalid", body={"music_dir": ""}),
        Failure("PATCH", "/api/settings", 422, "music_dir_invalid", body={"music_dir": "relatif"}),
        Failure("PATCH", "/api/settings", 422, "spotify_invalid",
                body={"spotify_client_id": 7}),

        # ------------------------------------------------------------ spotify
        Failure("POST", "/api/spotify/parse", 422, "invalid_link", body={}),
        Failure("POST", "/api/spotify/parse", 422, "invalid_link",
                body={"url": "https://spotify.link/abc"}),
        Failure("POST", "/api/spotify/parse", 503, "offline",
                body={"url": "https://open.spotify.com/playlist/3cEYpjA9oz9GiPac4AsH4n"}),
        Failure("POST", "/api/spotify/csv", 422, "csv_empty", raw=b"",
                headers={"Content-Type": "text/csv"}),
        Failure("POST", "/api/spotify/csv", 422, "csv_empty", body={"csv": 5}),
        Failure("POST", "/api/spotify/csv", 422, "invalid_name",
                body={"csv": "Track Name,Artist Name(s)\nDA,PNL\n", "name": 5}),
        Failure("POST", "/api/spotify/csv", 422, "csv_columns",
                raw="Artist Name(s)\nOdiseo\n".encode(), headers={"Content-Type": "text/csv"}),

        # ------------------------------------------------------------ stats
        Failure("GET", "/api/stats?month=2026-13", 422, "month_invalid"),
        Failure("GET", "/api/stats?period=month&month=nimporte", 422, "month_invalid"),
        Failure("GET", "/api/stats?year=abc", 422, "year_invalid"),
        Failure("GET", "/api/stats?year=1800", 422, "year_invalid"),
        Failure("POST", "/api/stats/playlist", 422, "year_invalid", body={"year": "abc"}),
        Failure("POST", "/api/stats/playlist", 422, "year_empty", body={"year": 1970}),

        # ------------------------------------------------------------ updates
        Failure("POST", "/api/update/install", 422, "update_refused"),
    ]


def _relink_taken(app, monkeypatch, world):
    """Le fichier de relink appartient déjà à un autre titre : 409 path_in_use."""
    with app.db() as conn:
        row = conn.execute("SELECT artist_id, album_id FROM tracks WHERE id = ?",
                           (world.other,)).fetchone()
        models.save_track(conn, {"title": "Occupant", "artist_id": row["artist_id"],
                                 "album_id": row["album_id"], "path": str(world.relink_file),
                                 "duration": 10.0, "source": "import"})


ROUTES: list[Route] = _routes()
FAILURES: list[Failure] = _failures()

# Routes dont la seule réponse atteignable dans les tests est un refus : hors de Melos.app,
# installer le serveur permanent ou la mise à jour n'a pas de bundle à lancer. Leur test est
# dans FAILURES (le code et le message prouvent qu'elles existent et respectent le contrat) ;
# en inventer un succès demanderait de simuler un bundle, donc de ne plus tester la route.
ERROR_ONLY: set[tuple[str, str]] = {
    ("POST", "/api/service/install"),
    ("POST", "/api/service/repair"),
    ("POST", "/api/update/install"),
}


# ---------------------------------------------------------------- helpers

_REF = re.compile(r"^\{([a-z_]+)\}$")
_TYPES: dict[str, Any] = {
    "int": int, "str": str, "bool": bool, "list": list, "dict": dict,
    "number": (int, float), "null": type(None), "any": object,
}


def _expand(value: Any, world: World) -> Any:
    if isinstance(value, str):
        match = _REF.match(value)
        return getattr(world, match.group(1)) if match else value
    if isinstance(value, dict):
        return {key: _expand(item, world) for key, item in value.items()}
    if isinstance(value, list):
        return [_expand(item, world) for item in value]
    return value


def _norm(path: str) -> str:
    """Chemin comparable : sans requête, paramètres du routeur et placeholders confondus."""
    path = path.split("?")[0]
    path = re.sub(r"<[^>]*>", "{}", path)
    return re.sub(r"\{[a-z_]+\}", "{}", path)


def _call(client, world: World, method: str, path: str, body: Any = None, raw: bytes | None = None,
          headers: dict | None = None, extra: dict | None = None, prepare=None, app=None,
          monkeypatch=None):
    if prepare is not None:
        prepare(app, monkeypatch, world)
    target = path.format(**vars(world))
    sent = dict(headers or {})
    sent.update(extra or {})
    if raw is not None:
        response = client.request(method, target, body=raw, headers=sent, raw=True)
    elif body is None and method in ("GET", "DELETE"):
        response = client.request(method, target, headers=sent, raw=True)
    else:
        response = client.request(method, target,
                                  body=_expand(body if body is not None else {}, world),
                                  headers=sent, raw=True)
    status, headers_out, payload = response
    parsed = None
    if payload and headers_out.get("content-type", "").startswith("application/json"):
        parsed = json.loads(payload)
    return status, parsed, headers_out


def _assert_shape(body: Any, root: dict[str, Any], label: str) -> None:
    assert isinstance(body, dict), f"{label} : corps {type(body).__name__}, objet JSON attendu"
    for key, expected in root.items():
        assert key in body, f"{label} : clé racine {key!r} absente (reçu : {sorted(body)})"
        value = body[key]
        types = _TYPES.get(expected, expected) if isinstance(expected, str) else expected
        numerics = expected in ("int", "number")
        assert isinstance(value, types) and not (numerics and isinstance(value, bool)), (
            f"{label} : {key!r} vaut {value!r} ({type(value).__name__}), {expected} attendu")


# ---------------------------------------------------------------- tests

@pytest.mark.parametrize("case", ROUTES, ids=lambda case: f"{case.method} {case.path}")
def test_route_contract(app, client, monkeypatch, world, case):
    label = f"{case.method} {case.path}"
    if case.covered_by:
        pytest.skip(f"couvert par {case.covered_by}")
    status, body, headers = _call(client, world, case.method, case.path, case.body, case.raw,
                                  case.headers, prepare=case.prepare, app=app,
                                  monkeypatch=monkeypatch)
    assert status == case.status, f"{label} → {status}, attendu {case.status} : {body}"
    if case.binary:
        assert body is None, f"{label} : corps JSON inattendu {body!r}"
        assert headers.get("content-type", "").startswith(case.binary), (
            f"{label} : Content-Type {headers.get('content-type')!r}, {case.binary!r} attendu")
    else:
        _assert_shape(body, case.root, label)


@pytest.mark.parametrize("case", FAILURES, ids=lambda case: f"{case.method} {case.path} {case.code}")
def test_error_contract(app, client, monkeypatch, world, case):
    label = f"{case.method} {case.path}"
    status, body, _ = _call(client, world, case.method, case.path, case.body, case.raw,
                            case.headers, prepare=case.prepare, app=app, monkeypatch=monkeypatch)
    assert status == case.status, f"{label} → {status}, attendu {case.status} ({case.code}) : {body}"
    assert isinstance(body, dict) and "error" in body, f"{label} : pas de corps d'erreur ({body!r})"
    error = body["error"]
    assert error.get("code") == case.code, f"{label} → code {error.get('code')!r}, attendu {case.code!r}"
    message = error.get("message")
    assert isinstance(message, str) and message.strip(), f"{label} : message vide"


def test_every_router_route_has_a_contract_test():
    """Aucune route du routeur sans test : la table est la liste, le routeur est la vérité."""
    covered = {(case.method, _norm(case.path)) for case in ROUTES} | ERROR_ONLY
    missing = sorted({(method, _norm(route.pattern)) for route in router.routes
                      for method in route.methods} - covered)
    assert not missing, (
        "Routes du routeur sans test de contrat : "
        + ", ".join(f"{method} {path}" for method, path in missing))


def test_the_contract_table_names_only_real_routes():
    """Une entrée qui ne correspond à aucune route est un fantôme : le routeur a changé."""
    real = {(method, _norm(route.pattern)) for route in router.routes for method in route.methods}
    ghosts = sorted(({(case.method, _norm(case.path)) for case in ROUTES} | ERROR_ONLY) - real)
    assert not ghosts, (
        "Entrées de test sans route correspondante : "
        + ", ".join(f"{method} {path}" for method, path in ghosts))


def test_error_only_routes_have_their_error_test():
    """Une route déclarée « erreur seulement » doit vraiment avoir son test d'erreur."""
    failures = {(case.method, _norm(case.path)) for case in FAILURES}
    missing = sorted(ERROR_ONLY - failures)
    assert not missing, ("Routes sans test : "
                         + ", ".join(f"{method} {path}" for method, path in missing))


def test_writes_from_a_foreign_origin_are_refused(app, client, monkeypatch, world):
    """Un seul test paramétré par la table : inutile de le refaire route par route."""
    origin = {"Origin": "https://evil.example"}
    writes = [case for case in ROUTES if case.method in ("POST", "PUT", "PATCH", "DELETE")]
    assert writes, "la table ne contient aucun écrit : le test ne prouverait rien"
    for case in writes:
        # L'origine est vérifiée avant le routage : aucune préparation ni effet de bord.
        status, body, _ = _call(client, world, case.method, case.path, case.body, case.raw,
                                case.headers, extra=origin)
        label = f"{case.method} {case.path}"
        assert status == 403, f"{label} : {status} au lieu de 403 pour une origine étrangère"
        assert body["error"]["code"] == "bad_origin", f"{label} : {body!r}"


def test_stream_supports_range_and_refuses_an_impossible_one(client, world):
    status, headers, payload = client.request("GET", f"/api/stream/{world.track}",
                                              headers={"Range": "bytes=0-1"}, raw=True)
    assert status == 206 and headers["content-range"].startswith("bytes 0-1/")
    assert payload == b"\x00\x00"

    status, headers, payload = client.request("GET", f"/api/stream/{world.track}",
                                              headers={"Range": "bytes=999999-"}, raw=True)
    assert status == 416 and headers["content-range"].startswith("bytes */")
    assert payload == b""


def test_a_head_request_answers_like_a_get(client, world):
    status, headers, payload = client.request("HEAD", "/api/version", raw=True)
    assert status == 200 and payload == b"" and headers["content-type"].startswith(
        "application/json")


def test_restore_returns_the_archive_state(app, client, world):
    """La restauration remplace la base : elle a son test, hors table paramétrée."""
    with app.db() as conn:
        conn.execute("UPDATE downloads SET status = 'done'")
    status, body, _ = _call(client, world, "POST", "/api/backup/restore",
                            body={"name": "{archive_name}"})
    assert status == 200, body
    assert set(body) == {"restored", "safety"}
    assert set(body["restored"]) >= {"created_at", "tracks", "albums", "playlists"}
    assert isinstance(body["safety"], str) and body["safety"]


def test_import_refuses_a_second_import_while_one_runs(app, client, monkeypatch, world):
    """409 import_running : un travail en cours refuse le suivant, même dossier."""
    import time

    real = library.import_sources

    def slow(app_, sources, progress=None):
        time.sleep(0.5)
        return real(app_, sources, progress=progress)

    monkeypatch.setattr(library, "import_sources", slow)
    status, body, _ = _call(client, world, "POST", "/api/library/import",
                            body={"path": "{import_dir}"})
    assert status == 200 and body["job"]["status"] == "running"
    status, body, _ = _call(client, world, "POST", "/api/library/import",
                            body={"path": "{import_dir}"})
    assert status == 409 and body["error"]["code"] == "import_running"


def test_image_proxy_reports_an_unreachable_host_when_online(app, client, world, monkeypatch):
    """502 image_unavailable : réseau ouvert, hôte autorisé, image qui ne répond pas."""
    from melos.routes import media as media_module

    def broken(url, timeout=8.0):
        raise OSError("hôte injoignable")

    app.config.network = True
    monkeypatch.setattr(media_module, "fetch_image", broken)
    status, body, _ = _call(client, world, "GET",
                            "/api/image?u=https://e-cdns-images.dzcdn.net/neuve.jpg")
    assert status == 502 and body["error"]["code"] == "image_unavailable"


def test_trash_failure_keeps_the_row_and_names_the_code(app, client, world, monkeypatch):
    """500 trash_failed : la corbeille refuse, la ligne reste, le message le dit."""
    from melos import trash

    def refuse(path):
        raise trash.TrashError("Impossible de mettre le fichier à la corbeille. Rien n’a été supprimé.")

    monkeypatch.setattr(trash, "move_to_trash", refuse)
    status, body, _ = _call(client, world, "DELETE", "/api/tracks/{track}?delete_file=1")
    assert status == 500 and body["error"]["code"] == "trash_failed"
    status, body, _ = _call(client, world, "GET", "/api/tracks/{track}")
    assert status == 200, "la ligne est restée"


def test_batch_delete_reports_what_already_left_before_the_refusal(app, client, world, monkeypatch):
    """Le lot s'arrête au premier refus et dit combien de morceaux sont déjà partis."""
    from melos import trash

    calls = {"n": 0}

    def refuse_the_second(path):
        calls["n"] += 1
        if calls["n"] >= 2:
            raise trash.TrashError("La corbeille refuse.")

    monkeypatch.setattr(trash, "move_to_trash", refuse_the_second)
    status, body, _ = _call(client, world, "POST", "/api/tracks/delete",
                            body={"ids": ["{track}", "{other}"]})
    assert status == 500 and body["error"]["code"] == "trash_failed"
    assert body["error"]["deleted"] == 1 and body["error"]["files"] == 1


# ---------------------------------------------------------------- formes imbriquées

TRACK_FIELDS = {
    "id": int, "title": str, "artist": str, "artist_id": int, "artist_credit": str,
    "album": "any", "album_id": "any", "track_no": "any", "disc_no": "any", "year": "any",
    "duration": "any", "cover": "any", "liked": bool, "source": str, "yt_id": "any",
    "play_count": int, "added_at": str, "last_played_at": "any", "stream": str,
    "deletable": bool, "gain": "number",
}
ALBUM_FIELDS = {"id": int, "title": str, "artist": str, "artist_id": "any", "year": "any",
                "cover": "any", "track_count": int, "duration": "any", "added_at": "any"}
ARTIST_FIELDS = {"id": int, "name": str, "image": "any", "cover": "any", "track_count": int,
                 "album_count": int, "liked": bool, "liked_at": "any", "deezer_id": "any"}
PLAYLIST_FIELDS = {"id": int, "name": str, "kind": str, "description": "any", "image": "any",
                   "track_count": int, "duration": "any", "covers": list, "created_at": str,
                   "updated_at": str, "editable": bool}


def test_track_shape_matches_the_contract(client, world):
    status, body, _ = _call(client, world, "GET", "/api/tracks/{track}")
    assert status == 200
    _assert_shape(body["track"], TRACK_FIELDS, "Track")
    assert body["track"]["stream"] == f"/api/stream/{world.track}"


def test_album_shape_matches_the_contract(client, world):
    status, body, _ = _call(client, world, "GET", "/api/albums/{album}")
    assert status == 200
    _assert_shape(body["album"], ALBUM_FIELDS, "Album")


def test_artist_shape_matches_the_contract(client, world):
    status, body, _ = _call(client, world, "GET", "/api/artists/{artist}")
    assert status == 200
    _assert_shape(body["artist"], ARTIST_FIELDS, "Artist")


def test_playlist_shape_matches_the_contract(client, world):
    status, body, _ = _call(client, world, "GET", "/api/playlists/{playlist}")
    assert status == 200
    _assert_shape(body["playlist"], PLAYLIST_FIELDS, "Playlist")


def test_download_shape_matches_the_contract(client, world):
    status, body, _ = _call(client, world, "GET", "/api/downloads/{choice_dl}")
    assert status == 200
    download = body["download"]
    _assert_shape(download, {"id": int, "status": str, "source": str, "title": "any",
                             "artist": "any", "album": "any", "video_id": "any",
                             "thumbnail": "any", "progress": "number", "error": "any",
                             "track_id": "any", "track": "any", "playlist_id": "any",
                             "candidates": list, "created_at": str, "updated_at": str},
                  "Download")
    assert download["status"] == "choice" and download["candidates"]


def test_custom_mix_shape_matches_the_contract(client, world):
    status, body, _ = _call(client, world, "GET", "/api/custom-mixes/{custom_mix}")
    assert status == 200
    _assert_shape(body["mix"], {"id": int, "name": str, "created_at": str, "day": str,
                                "artists": list, "track_count": int, "duration": "number",
                                "covers": list, "image": "any", "pictures": list}, "CustomMix")


def test_job_states_are_namespaced_by_name(client, world):
    status, body, _ = _call(client, world, "GET", "/api/jobs")
    assert status == 200
    assert {"import", "demo-running", "demo-done"} <= set(body["jobs"])
    assert body["jobs"]["demo-done"]["status"] == "done"
