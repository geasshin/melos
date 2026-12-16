"""OWNER: lot « téléchargement ».

POST   /api/downloads                 {video_id, title, artist, album, duration, thumbnail, playlist_id?, like?}
                                      or {query} → {"download": Download}; already in library → status 'done'
                                      `like` (booléen) fait entrer le morceau dans la bibliothèque : par
                                      défaut une recherche ne l'aime pas, les autres sources si.
POST   /api/downloads/batch           {source: 'spotify'|'album', items: [{title, artist, album, duration, isrc}],
                                       playlist_name?: str, playlist_id?: int}
                                      → {"playlist_id", "queued", "already_in_library", "already_queued",
                                         "download_ids"}
                                      Tracks already in the library are added to the playlist right away
                                      and take the like of the source (album and spotify: liked; an
                                      album also likes the album of each such track);
                                      tracks already waiting in the queue are not queued twice.
GET    /api/downloads?scope=active|recent   → {"items": [Download], "active": int, "choice": int, "errors": int}
GET    /api/downloads/<id>            → {"download": Download}
POST   /api/downloads/<id>/choose     {video_id} → resolves a 'choice' job → queued
POST   /api/downloads/<id>/retry      → error|cancelled → queued
DELETE /api/downloads/<id>            → cancels a queued/choice job, or forgets a finished one
POST   /api/downloads/clear           → forgets done/error/cancelled rows
POST   /api/albums/download           {deezer_album_id, playlist_name?} → batch of the Deezer album tracks
                                      in tracklist order (source 'album'), same answer as the batch:
                                      only the absent titles are queued
"""
from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

from .. import audio, dlqueue, downloader, playlists
from ..deezer import sort_tracks
from ..http import HttpError, file_response, route
from ..models import name_key

MAX_BATCH = 2000
ACTIVE_STATUSES = tuple(dlqueue.ACTIVE)
FINISHED = ("done", "error", "cancelled")
CANCELLABLE = ("queued", "choice", "searching")
# Les échecs et les choix ne doivent pas sortir de la page : cinquante jobs récents peuvent les
# cacher, et « Effacer les réussis » ne doit pas les emporter. Bornés, mais jamais noyés.
MAX_FAILED = 300
MAX_CHOICES = 100
# « Effacer » a trois portées : les réussis seulement (le geste courant), les échecs, ou tout.
CLEARABLE = {"done": ("done",), "failed": ("error", "cancelled"), "all": ("done", "error", "cancelled")}
# Écoute d'une version avant de la choisir : un m4a temporaire dans le dossier de travail, servi au
# client avec Range. Le nom d'une vidéo est validé avant de toucher au disque.
PREVIEW_DIR = "preview"
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,20}$")
_preview_lock = threading.Lock()


def _row(conn, download_id: int):
    return conn.execute("SELECT * FROM downloads WHERE id = ?", (download_id,)).fetchone()


def _require(conn, download_id: int) -> dict:
    row = _row(conn, download_id)
    if row is None:
        raise HttpError(404, "Téléchargement introuvable.", "download_not_found")
    return dict(row)


def _candidates(job) -> list:
    try:
        value = json.loads(job.get("candidates") or "[]")
    except ValueError:
        return []
    return value if isinstance(value, list) else []


def _preview_dir(app) -> Path:
    return Path(app.music_dir()) / downloader.TEMP_DIR_NAME / PREVIEW_DIR


def _preview_path(app, download_id: int, video_id: str) -> Path:
    return _preview_dir(app) / f"{download_id}-{video_id}.m4a"


def _cleanup_previews(app, download_id: int | None = None) -> None:
    """Efface les écoutes temporaires d'un job, ou toutes quand l'identifiant est absent."""
    folder = _preview_dir(app)
    if not folder.is_dir():
        return
    pattern = f"{download_id}-*" if download_id is not None else "*"
    for leftover in folder.glob(pattern):
        try:
            leftover.unlink()
        except OSError:
            pass


def _prepare_preview_audio(app, path: Path, stem: Path) -> Path:
    """Rend le fichier lisible par le client : AAC dans un m4a non fragmenté, comme la bibliothèque."""
    if path.suffix.lower() not in (".m4a", ".mp4"):
        if not app.tools.get("ffmpeg"):
            raise HttpError(502, "Cette version n’est pas lisible ici.", "preview_no_aac")
        converted = Path(str(stem) + "-aac.m4a")
        audio.transcode_to_aac(path, converted, app.tools["ffmpeg"])
        path.unlink(missing_ok=True)
        path = converted
    audio.ensure_standard_m4a(path, ffmpeg=app.tools.get("ffmpeg"), avconvert=app.tools.get("avconvert"))
    downloader._ensure_readable_audio(path)
    if not downloader._mp4_codec(path).startswith("mp4a"):
        if not app.tools.get("ffmpeg"):
            raise HttpError(502, "Cette version n’est pas lisible ici.", "preview_no_aac")
        converted = Path(str(stem) + "-aac2.m4a")
        audio.transcode_to_aac(path, converted, app.tools["ffmpeg"])
        path.unlink(missing_ok=True)
        path = converted
        if not downloader._mp4_codec(path).startswith("mp4a"):
            raise HttpError(502, "Cette version n’est pas lisible ici.", "preview_no_aac")
    return path


def _ensure_preview(app, download_id: int, video_id: str) -> Path:
    """Télécharge la version une seule fois, dans le dossier de travail, et rend son m4a."""
    path = _preview_path(app, download_id, video_id)
    if path.is_file():
        return path
    with _preview_lock:
        if path.is_file():
            return path
        folder = path.parent
        folder.mkdir(parents=True, exist_ok=True)
        stem = folder / f"{download_id}-{video_id}"
        try:
            received = Path(downloader.download_audio(app, video_id, str(stem), lambda fraction: None))
            prepared = _prepare_preview_audio(app, received, stem)
            if prepared != path:
                os.replace(prepared, path)
        except HttpError:
            raise
        except Exception as exc:
            raise HttpError(502, "L’écoute n’a pas pu être préparée. Réessaie plus tard.",
                            "preview_failed") from exc
        finally:
            for leftover in folder.glob(f"{download_id}-{video_id}*"):
                if leftover.resolve() != path.resolve():
                    try:
                        leftover.unlink()
                    except OSError:
                        pass
        return path


def _number(value) -> float | None:
    try:
        return float(value) if value is not None and value != "" else None
    except (TypeError, ValueError):
        return None


def _clean(value) -> str | None:
    text = str(value or "").strip()
    return text or None


def _items(value) -> list:
    if not isinstance(value, list):
        raise HttpError(422, "items doit être une liste.", "items_invalid")
    return value


def _playlist(conn, playlist_name, playlist_id) -> int | None:
    if _clean(playlist_name):
        return playlists.create(conn, playlist_name)
    if playlist_id is not None:
        try:
            pid = int(playlist_id)
        except (TypeError, ValueError):
            raise HttpError(422, "Identifiant de playlist invalide.", "playlist_invalid")
        playlists.get_row(conn, pid)  # 404 when unknown
        return pid
    return None


def _pending_keys(conn) -> tuple[set[str], set[tuple[str, str]]]:
    """ISRCs and (title, artist) keys of the jobs still waiting or running, choices included.

    A second tap on « Télécharger l’album » must not queue the same titles again, and must not
    announce them as new downloads either."""
    statuses = (*ACTIVE_STATUSES, "choice")
    marks = ", ".join("?" for _ in statuses)
    isrcs: set[str] = set()
    pairs: set[tuple[str, str]] = set()
    for row in conn.execute(f"SELECT isrc, title, artist FROM downloads WHERE status IN ({marks})",
                            statuses).fetchall():
        if row["isrc"]:
            isrcs.add(str(row["isrc"]).strip().upper())
        tkey, akey = name_key(row["title"]), name_key(row["artist"])
        if tkey and akey:
            pairs.add((tkey, akey))
    return isrcs, pairs


def _queue_batch(app, source: str, items: list, playlist_name=None, playlist_id=None) -> dict:
    """Create the jobs of a batch, adding the tracks already in the library to the playlist now.

    Only the absent titles are queued: a title already in the library counts in
    `already_in_library`, a title already waiting in the queue counts in `already_queued`."""
    queued = 0
    already = 0
    pending = 0
    download_ids: list[int] = []
    with app.db() as conn:
        pid = _playlist(conn, playlist_name, playlist_id)
        pending_isrcs, pending_pairs = _pending_keys(conn)
        for item in items:
            if not isinstance(item, dict):
                continue
            title = _clean(item.get("title"))
            if not title:
                continue
            artist = _clean(item.get("artist"))
            album = _clean(item.get("album"))
            isrc = _clean(item.get("isrc"))
            duration = _number(item.get("duration"))
            found = dlqueue.find_existing_track(conn, isrc=isrc, title=title, artist=artist)
            if found:
                already += 1
                # Un titre déjà là reçoit le like de la source, comme un titre téléchargé : sinon une
                # écoute de passage reste hors de la bibliothèque et la rétention l'efface trente
                # jours plus tard, alors qu'on vient de demander l'album ou la playlist entière.
                dlqueue.apply_liked(conn, found, dlqueue.default_liked(source))
                if source == "album":
                    row = conn.execute("SELECT album_id FROM tracks WHERE id = ?", (found,)).fetchone()
                    dlqueue.like_album(conn, row["album_id"] if row else None)
                if pid:
                    playlists.add_tracks(conn, pid, [found], internal=True)
                continue
            if (isrc and isrc.upper() in pending_isrcs) or (name_key(title), name_key(artist)) in pending_pairs:
                pending += 1
                continue
            download_ids.append(dlqueue.create_download(
                conn, source=source, title=title, artist=artist, album=album, duration=duration,
                ref_duration=duration, isrc=isrc, thumbnail=_clean(item.get("thumbnail")),
                playlist_id=pid, track_no=item.get("track_no"), disc_no=item.get("disc_no"),
                year=item.get("year")))
            queued += 1
    app.wake_downloader()
    return {"playlist_id": pid, "queued": queued, "already_in_library": already, "already_queued": pending,
            "download_ids": download_ids}


# ---------------------------------------------------------------- routes

@route("POST", "/api/downloads")
def create(req):
    app = req.app
    data = req.json()
    video_id = _clean(data.get("video_id"))
    query = _clean(data.get("query"))
    if not video_id and not query:
        raise HttpError(422, "Il manque la vidéo ou la recherche.", "video_required")

    title = _clean(data.get("title")) or (query if not video_id else None)
    artist = _clean(data.get("artist"))
    album = _clean(data.get("album"))
    duration = _number(data.get("duration"))
    thumbnail = _clean(data.get("thumbnail"))
    isrc = _clean(data.get("isrc"))
    playlist_id = data.get("playlist_id")
    like = data.get("like")
    if like is not None and not isinstance(like, bool):
        raise HttpError(422, "like doit valoir true ou false.", "invalid_like")

    music_dir = app.music_dir()
    with app.db() as conn:
        if playlist_id is not None:
            try:
                playlist_id = int(playlist_id)
            except (TypeError, ValueError):
                raise HttpError(422, "Identifiant de playlist invalide.", "playlist_invalid")
            playlists.get_row(conn, playlist_id)

        if video_id:
            existing = dlqueue.find_existing_track(conn, video_id=video_id, isrc=isrc, title=title, artist=artist)
            if existing:
                if playlist_id:
                    playlists.add_tracks(conn, playlist_id, [existing], internal=True)
                dlqueue.apply_liked(conn, existing, like)
                download_id = dlqueue.create_download(
                    conn, source="search", video_id=video_id, title=title, artist=artist, album=album,
                    duration=duration, ref_duration=duration, isrc=isrc, thumbnail=thumbnail,
                    playlist_id=playlist_id, status="done", track_id=existing, liked=like)
                return {"download": dlqueue.download_json(conn, _row(conn, download_id), music_dir)}
            active = dlqueue.active_download_for_video(conn, video_id)
            if active:
                # Un like demandé pendant qu'un job identique attend déjà ne se perd pas ; il ne
                # peut que monter, jamais redescendre.
                if like and not active.get("liked"):
                    dlqueue.update_download(conn, active["id"], liked=1)
                    active = _row(conn, active["id"])
                return {"download": dlqueue.download_json(conn, active, music_dir)}

        download_id = dlqueue.create_download(
            conn, source="search", query=query, video_id=video_id, title=title, artist=artist, album=album,
            duration=duration, ref_duration=duration, isrc=isrc, thumbnail=thumbnail,
            playlist_id=playlist_id, liked=like)
        payload = dlqueue.download_json(conn, _row(conn, download_id), music_dir)
    app.wake_downloader()
    return {"download": payload}


@route("POST", "/api/downloads/batch")
def create_batch(req):
    data = req.json()
    source = _clean(data.get("source")) or "spotify"
    if source not in ("spotify", "album"):
        raise HttpError(422, "Source de lot inconnue.", "source_invalid")
    items = _items(data.get("items"))
    if not items:
        raise HttpError(422, "Aucun morceau à télécharger.", "items_empty")
    if len(items) > MAX_BATCH:
        raise HttpError(422, "Un lot ne peut pas dépasser 2000 morceaux.", "batch_too_large")
    return _queue_batch(req.app, source, items, data.get("playlist_name"), data.get("playlist_id"))


@route("GET", "/api/downloads")
def list_(req):
    app = req.app
    scope = req.q("scope", "active")
    music_dir = app.music_dir()
    failed: list = []
    choices: list = []
    failed_total = 0
    with app.db() as conn:
        if scope == "recent":
            rows = conn.execute("SELECT * FROM downloads ORDER BY id DESC LIMIT 50").fetchall()
            failed_rows = conn.execute(
                "SELECT * FROM downloads WHERE status IN ('error', 'cancelled') "
                "ORDER BY updated_at DESC, id DESC LIMIT ?", (MAX_FAILED,)).fetchall()
            choice_rows = conn.execute(
                "SELECT * FROM downloads WHERE status = 'choice' ORDER BY id DESC LIMIT ?",
                (MAX_CHOICES,)).fetchall()
            failed = [dlqueue.download_json(conn, r, music_dir) for r in failed_rows]
            choices = [dlqueue.download_json(conn, r, music_dir) for r in choice_rows]
            failed_total = conn.execute(
                "SELECT COUNT(*) FROM downloads WHERE status IN ('error', 'cancelled')").fetchone()[0]
        else:
            marks = ", ".join("?" for _ in (*ACTIVE_STATUSES, "choice"))
            rows = conn.execute(
                f"SELECT * FROM downloads WHERE status IN ({marks}) ORDER BY id", (*ACTIVE_STATUSES, "choice")
            ).fetchall()
        items = [dlqueue.download_json(conn, r, music_dir) for r in rows]
        marks = ", ".join("?" for _ in ACTIVE_STATUSES)
        active = conn.execute(f"SELECT COUNT(*) FROM downloads WHERE status IN ({marks})",
                              ACTIVE_STATUSES).fetchone()[0]
        choice = conn.execute("SELECT COUNT(*) FROM downloads WHERE status = 'choice'").fetchone()[0]
        errors = conn.execute("SELECT COUNT(*) FROM downloads WHERE status = 'error'").fetchone()[0]
    payload = {"items": items, "active": int(active), "choice": int(choice), "errors": int(errors),
               "paused_until": _paused_iso(app)}
    if scope == "recent":
        payload.update({"failed": failed, "failed_total": int(failed_total), "choices": choices})
    return payload


@route("GET", "/api/downloads/<int:did>")
def detail(req):
    music_dir = req.app.music_dir()
    with req.app.db() as conn:
        row = _require(conn, req.params["did"])
        return {"download": dlqueue.download_json(conn, row, music_dir)}


@route("POST", "/api/downloads/<int:did>/preview")
def preview(req):
    """Prépare l’écoute d’une version proposée : un m4a temporaire, rendu au client."""
    app = req.app
    video_id = _clean(req.json().get("video_id"))
    if not video_id or not VIDEO_ID_RE.match(video_id):
        raise HttpError(422, "Choisis une version.", "video_required")
    with app.db() as conn:
        job = _require(conn, req.params["did"])
    if job["status"] != "choice":
        raise HttpError(409, "Ce téléchargement n’attend pas de choix.", "not_choosing")
    candidate = next((c for c in _candidates(job) if c.get("video_id") == video_id), None)
    if candidate is None:
        raise HttpError(422, "Cette version ne fait pas partie du choix.", "candidate_unknown")
    _ensure_preview(app, job["id"], video_id)
    return {"video_id": video_id, "duration": candidate.get("duration"),
            "url": f"/api/downloads/{job['id']}/preview/{video_id}"}


@route("GET", "/api/downloads/<int:did>/preview/<video_id>")
def preview_audio(req):
    app = req.app
    video_id = req.params["video_id"]
    if not VIDEO_ID_RE.match(video_id):
        raise HttpError(404, "Écoute introuvable.", "preview_not_found")
    path = _preview_path(app, req.params["did"], video_id)
    if not path.is_file():
        raise HttpError(404, "Cette écoute n’est pas encore prête.", "preview_not_ready")
    return file_response(req, path, content_type="audio/mp4", cache_control="private, max-age=3600")


@route("POST", "/api/downloads/<int:did>/choose")
def choose(req):
    app = req.app
    music_dir = app.music_dir()
    video_id = _clean(req.json().get("video_id"))
    if not video_id:
        raise HttpError(422, "Choisis une vidéo.", "video_required")
    with app.db() as conn:
        job = _require(conn, req.params["did"])
        if job["status"] != "choice":
            raise HttpError(409, "Ce téléchargement n’attend pas de choix.", "not_choosing")
        fields: dict = {"status": "queued", "video_id": video_id, "error": None, "progress": 0.0,
                        "candidates": None}
        try:
            candidates = json.loads(job.get("candidates") or "[]")
        except ValueError:
            candidates = []
        for candidate in candidates if isinstance(candidates, list) else []:
            if candidate.get("video_id") == video_id:
                fields["thumbnail"] = candidate.get("thumbnail_raw") or candidate.get("thumbnail")
                for key in ("title", "artist", "album"):
                    if not job.get(key) and candidate.get(key):
                        fields[key] = candidate[key]
                break
        dlqueue.update_download(conn, job["id"], **fields)
        payload = dlqueue.download_json(conn, _row(conn, job["id"]), music_dir)
    _cleanup_previews(app, job["id"])
    app.wake_downloader()
    return {"download": payload}


def _paused_iso(app) -> str | None:
    """L’heure de reprise de la file quand un refus de la plateforme l’a arrêtée (C-52), sinon None."""
    until = downloader.queue_paused_until(app)
    if not until:
        return None
    return datetime.fromtimestamp(until, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@route("POST", "/api/downloads/resume")
def resume(req):
    """« Reprendre » : la file repart sans attendre la fin de la pause."""
    downloader.resume_queue(req.app)
    req.app.wake_downloader()
    return {"paused_until": None}


@route("POST", "/api/downloads/<int:did>/retry")
def retry(req):
    app = req.app
    music_dir = app.music_dir()
    with app.db() as conn:
        job = _require(conn, req.params["did"])
        if job["status"] not in ("error", "cancelled"):
            raise HttpError(409, "Ce téléchargement n’a pas échoué.", "not_failed")
        dlqueue.update_download(conn, job["id"], status="queued", error=None, progress=0.0)
        payload = dlqueue.download_json(conn, _row(conn, job["id"]), music_dir)
    app.wake_downloader()
    return {"download": payload}


@route("DELETE", "/api/downloads/<int:did>")
def delete(req):
    app = req.app
    with app.db() as conn:
        job = _require(conn, req.params["did"])
        if job["status"] in CANCELLABLE:
            dlqueue.update_download(conn, job["id"], status="cancelled")
            _cleanup_previews(app, job["id"])
            return {"cancelled": True, "deleted": False}
        if job["status"] in FINISHED:
            conn.execute("DELETE FROM downloads WHERE id = ?", (job["id"],))
            _cleanup_previews(app, job["id"])
            return {"cancelled": False, "deleted": True}
        raise HttpError(409, "Un téléchargement en cours ne peut pas être annulé.", "download_running")


@route("POST", "/api/downloads/clear")
def clear(req):
    status = (req.q("status") or "done").strip() or "done"
    statuses = CLEARABLE.get(status)
    if statuses is None:
        raise HttpError(422, "Portée d’effacement inconnue.", "clear_status_invalid")
    marks = ", ".join("?" for _ in statuses)
    with req.app.db() as conn:
        removed = [row[0] for row in conn.execute(
            f"SELECT id FROM downloads WHERE status IN ({marks})", statuses).fetchall()]
        cur = conn.execute(f"DELETE FROM downloads WHERE status IN ({marks})", statuses)
        cleared = int(cur.rowcount or 0)
    for download_id in removed:
        _cleanup_previews(req.app, download_id)
    return {"cleared": cleared}


@route("POST", "/api/albums/download")
def album_download(req):
    data = req.json()
    try:
        album_id = int(data.get("deezer_album_id"))
    except (TypeError, ValueError):
        raise HttpError(422, "Identifiant d’album invalide.", "album_id_invalid")
    album = req.app.deezer.album(album_id)
    if not album:
        raise HttpError(502, "Le catalogue ne répond pas. Réessaie plus tard.", "deezer_unavailable")
    tracks = album.get("tracks") or []
    if not isinstance(tracks, list) or not tracks:
        raise HttpError(422, "Cet album ne contient aucun morceau.", "album_empty")
    # Deezer does not always list the tracks in tracklist order, and another client may hand us
    # its raw order: sort before queueing so job ids, file names and the album view all agree.
    tracks = sort_tracks(tracks)
    if not tracks:
        raise HttpError(422, "Cet album ne contient aucun morceau.", "album_empty")
    release = str(album.get("release_date") or "")
    year = int(release[:4]) if release[:4].isdigit() else None
    items = [{
        "title": track.get("title"),
        "artist": track.get("artist") or album.get("artist"),
        "album": album.get("title") or track.get("album"),
        "duration": track.get("duration"),
        "isrc": track.get("isrc"),
        "track_no": track.get("track_position"),
        "disc_no": track.get("disk_number"),
        "year": year,
        "thumbnail": album.get("cover"),
    } for track in tracks if isinstance(track, dict)]
    return _queue_batch(req.app, "album", items, playlist_name=data.get("playlist_name"))
