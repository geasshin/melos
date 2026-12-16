"""The download worker: one job at a time, in a background thread of the server. OWNER: lot « téléchargement ».

Contract (see docs/contrat.md § Téléchargement):

    class DownloadWorker(threading.Thread):
        __init__(app); start(); wake(); stop()
        On start, the work dir is emptied and jobs left in searching/downloading/processing by a
        crash go back to queued (prepare_startup).
        Picks the next `queued` job: source 'search' first (a human is waiting), then oldest id.
        Batch jobs (spotify, radar, album) are spaced by BATCH_PAUSE seconds.

    cleanup_workdir(app) -> int        # vide <music>/.melos-tmp, rend le nombre d'entrées ôtées
    prepare_startup(app) -> {"removed", "requeued"}

    process(app, job_id) -> None
        Runs one job synchronously (the thread calls it; tests call it directly):
        1. no video_id → search.resolve_track(); needs_choice → status 'choice' + candidates when a
           version is provable, otherwise the job fails with the reason and nothing is stored.
        2. already in library (dlqueue.find_existing_track) → status 'done' with that track_id.
        3. free space: under 200 Mo in the music dir the job fails before writing anything.
        4. yt-dlp → m4a in a temp file inside the music dir (progress written ~1/s).
        5. audio.ensure_standard_m4a(); the file must open in mutagen and last more than a
           second, otherwise it is deleted (Melos created it) and the job fails « fichier
           illisible » ; the codec must then be AAC (mutagen MP4 info.codec 'mp4a…'),
           otherwise audio.transcode_to_aac() when ffmpeg exists, else a readable error.
        6. cover: covers.save_remote_cover(covers.bigger_thumbnail(thumbnail)) (failure is not fatal).
        7. tags.write_m4a_tags() (failure is not fatal), move to the final path:
           <music>/<Artist>/<Album or "Singles">/<NN - >Title.m4a (sanitized, (2), (3) on collision).
        8. models.upsert_artist/upsert_album/save_track with managed=1, source=job source, yt_id, isrc,
           then dlqueue.apply_liked(job.liked): a track carries the like of its job (0 for a passing
           listen from the search or the radar), and an existing track is never unliked by a job.
        9. job.playlist_id → playlists.add_tracks(); status 'done', progress 1, track_id.
        Errors end in status 'error' with a French message (see USER_ERRORS). An OSError ENOSPC
        anywhere in the download, the conversion or the writes cleans the partials and ends with
        the same « disque presque plein » message.

    download_audio(app, video_id, target_stem, progress) -> str
        The yt-dlp call, isolated so tests can monkeypatch it. First attempt without a JS runtime
        (measured 2 s), then one retry with app.tools["js_runtime"] when present (measured 8 s).
"""
from __future__ import annotations

import errno
import glob
import logging
import os
import re
import shutil
import socket
import threading
import time
import unicodedata
import urllib.error
from pathlib import Path

from . import audio, availability, covers, db, dlqueue, models, playlists, scoring, search, tags
from .db import now_iso

log = logging.getLogger("melos.downloads")

BATCH_PAUSE = 1.5

PROGRESS_DOWNLOAD_MAX = 0.9
PROGRESS_PROCESSING = 0.95
PROGRESS_WRITE_INTERVAL = 1.0

TEMP_DIR_NAME = ".melos-tmp"
SINGLES = "Singles"
MAX_COMPONENT = 120
MAX_FILE_TRIES = 999
# Un morceau pèse quelques mégaoctets ; sous 200 Mo, le Mac n'a pas la place de finir le travail.
MIN_FREE_BYTES = 200 * 1000 * 1000
MO = 1_000_000
MIN_AUDIO_SECONDS = 1.0

FORBIDDEN_CHARS = re.compile(r'[/\\:*?"<>|\x00-\x1f\x7f]')

USER_ERRORS = {
    "verify": "Le téléchargement demande une vérification. Réessaie plus tard ou mets à jour yt-dlp dans les réglages.",
    "restricted": "Cette version est réservée aux adultes, et aucune autre version sûre n’a été trouvée.",
    "unavailable": "Cette vidéo n’est plus disponible.",
    "refused": "Le téléchargement a été refusé. Mettre à jour yt-dlp dans les réglages règle souvent le problème.",
    "network": "Connexion perdue pendant le téléchargement.",
    "no_aac": "Aucune piste AAC disponible pour ce titre.",
    "not_found": "Introuvable.",
    "unreadable": "Le fichier reçu est illisible. Rien n’a été gardé.",
}


class ProcessError(RuntimeError):
    """A failure whose message is already the French sentence shown to the user."""


# ---------------------------------------------------------------- refus de la plateforme

def is_bot_block(exc: BaseException | str | None) -> bool:
    """La plateforme se méfie de l’adresse (« confirm you’re not a bot ») : c’est toute la file qui
    est refusée, pas ce titre. Insister prolonge le blocage (C-52)."""
    low = str(exc or "").casefold().replace("’", "'")
    return "not a bot" in low or (bool(re.search(r"\bbot\b", low)) and "sign in" in low)


def is_age_gate(exc: BaseException | str | None) -> bool:
    """Cette vidéo seule est réservée aux comptes adultes : une autre version du titre peut passer (C-53)."""
    low = str(exc or "").casefold()
    return "confirm your age" in low or "age-restricted" in low or "inappropriate for some users" in low


# Pause de la file après un refus de l’adresse : une heure, puis le double à chaque refus qui revient
# dans les six heures qui suivent la fin de la pause précédente, jusqu’à huit heures.
QUEUE_PAUSE_FIRST = 3600
QUEUE_PAUSE_MAX = 8 * 3600
QUEUE_PAUSE_MEMORY = 6 * 3600


def _now() -> float:
    return time.time()


def queue_paused_until(app) -> float | None:
    """L’instant (epoch) jusqu’auquel la file attend, ou None si elle tourne."""
    with app.db() as conn:
        value = db.get_setting(conn, "dl:paused_until")
    try:
        until = float(value) if value else None
    except (TypeError, ValueError):
        return None
    return until if until and until > _now() else None


def pause_queue(app) -> float:
    """Arrête la file après un refus de l’adresse. Rend l’instant de reprise."""
    now = _now()
    with app.db() as conn:
        last_until = float(db.get_setting(conn, "dl:paused_until") or 0)
        last_length = float(db.get_setting(conn, "dl:pause_length") or 0)
        recent = last_until and now - last_until < QUEUE_PAUSE_MEMORY
        length = min(QUEUE_PAUSE_MAX, last_length * 2) if recent and last_length else QUEUE_PAUSE_FIRST
        until = now + length
        db.set_setting(conn, "dl:paused_until", until)
        db.set_setting(conn, "dl:pause_length", length)
    log.info("download queue paused for %d min after a refusal of the address", length // 60)
    return until


def resume_queue(app) -> None:
    """« Reprendre » : la file repart tout de suite. La durée retenue reste, pour doubler si le refus
    revient aussitôt."""
    with app.db() as conn:
        db.set_setting(conn, "dl:paused_until", 0)


# ---------------------------------------------------------------- user errors

def user_message(exc: BaseException | str) -> str:
    """Map a yt-dlp / audio / network failure to the French sentence stored in downloads.error."""
    if isinstance(exc, ProcessError):
        return str(exc)
    text = str(exc or "").strip()
    low = text.casefold()
    if is_age_gate(exc):
        return USER_ERRORS["restricted"]
    if "sign in to confirm" in low or re.search(r"\bbot\b", low):
        return USER_ERRORS["verify"]
    if ("video unavailable" in low or "private video" in low
            or "this video is not available" in low or "video has been removed" in low):
        return USER_ERRORS["unavailable"]
    if "http error 403" in low or "403: forbidden" in low:
        return USER_ERRORS["refused"]
    if isinstance(exc, (urllib.error.URLError, TimeoutError, socket.timeout)) or any(
            hint in low for hint in ("timed out", "timeout", "connection reset", "connection aborted",
                                     "temporary failure in name resolution", "getaddrinfo", "network is unreachable",
                                     "connection refused")):
        return USER_ERRORS["network"]
    short = text.splitlines()[0].strip()
    short = re.sub(r"^ERROR:\s*", "", short)[:180].strip()
    return f"Le téléchargement a échoué : {short}" if short else "Le téléchargement a échoué."


# ---------------------------------------------------------------- disque plein

def free_bytes(path: str | Path) -> int:
    return int(shutil.disk_usage(str(path)).free)


def space_message(free: int | None) -> str:
    """Le refus du disque plein, dit avec ce qu’il reste pour que l’utilisateur sache quoi libérer."""
    if free is None:
        return "Le disque du Mac est presque plein. Libère de la place, puis relance le téléchargement."
    return (f"Le disque du Mac est presque plein (il reste {round(free / MO)} Mo). "
            "Libère de la place, puis relance le téléchargement.")


def disk_full_message(music_dir: str | Path) -> str:
    try:
        free = free_bytes(music_dir)
    except OSError:
        free = None
    return space_message(free)


def ensure_free_space(music_dir: str | Path) -> None:
    """Refuse de commencer un téléchargement sur un disque qui n’a plus de place.

    Si le volume ne répond pas, on ne bloque pas : l’écriture dira ce qu’il en est, et un vrai
    ENOSPC sera traduit par le même message.
    """
    try:
        free = free_bytes(music_dir)
    except OSError as exc:
        log.info("disk usage unavailable for %s: %s", music_dir, exc)
        return
    if free < MIN_FREE_BYTES:
        raise ProcessError(space_message(free))


def is_no_space(exc: BaseException | None) -> bool:
    """Vrai pour un ENOSPC, même enveloppé par yt-dlp ou par une conversion."""
    seen = 0
    while exc is not None and seen < 6:
        if isinstance(exc, OSError) and getattr(exc, "errno", None) == errno.ENOSPC:
            return True
        if "no space left on device" in str(exc).casefold():
            return True
        exc = exc.__cause__ or exc.__context__
        seen += 1
    return False


# ---------------------------------------------------------------- naming

def sanitize_component(text: str | None, fallback: str = "Sans titre") -> str:
    """One path component: / \\ : * ? " < > | and control characters removed, edges clean, 120 chars."""
    value = unicodedata.normalize("NFC", str(text or ""))
    value = FORBIDDEN_CHARS.sub(" ", value)
    value = re.sub(r"\s+", " ", value).strip()
    value = value.strip(". ")
    if len(value) > MAX_COMPONENT:
        value = value[:MAX_COMPONENT].rstrip(". ")
    return value or fallback


def file_stem(title: str, track_no: int | None = None) -> str:
    base = sanitize_component(title)
    return f"{int(track_no):02d} - {base}" if track_no else base


def final_path(music_dir: str | Path, artist: str | None, album: str | None, title: str,
               track_no: int | None = None) -> Path:
    """<music>/<Artist>/<Album or Singles>/<NN - >Title.m4a, suffixed (2), (3)… on collision."""
    folder = Path(music_dir) / sanitize_component(artist, models.UNKNOWN_ARTIST) / sanitize_component(album, SINGLES)
    base = file_stem(title, track_no)
    target = folder / f"{base}.m4a"
    if not target.exists():
        return target
    for n in range(2, MAX_FILE_TRIES + 1):
        candidate = folder / f"{base} ({n}).m4a"
        if not candidate.exists():
            return candidate
    raise ProcessError("Trop de fichiers portent déjà ce nom dans ce dossier.")


# ---------------------------------------------------------------- progress

class Progress:
    """Write 0 → 0.9 while yt-dlp downloads, at most once a second, never holding a connection open."""

    def __init__(self, app, download_id: int, ceiling: float = PROGRESS_DOWNLOAD_MAX):
        self.app = app
        self.download_id = download_id
        self.ceiling = ceiling
        self._last = 0.0

    def __call__(self, fraction: float) -> None:
        value = round(max(0.0, min(1.0, float(fraction))) * self.ceiling, 3)
        now = time.monotonic()
        if now - self._last < PROGRESS_WRITE_INTERVAL:
            return
        self._last = now
        try:
            with self.app.db() as conn:
                dlqueue.update_download(conn, self.download_id, progress=value)
        except Exception as exc:  # a progress write must never kill a download
            log.debug("progress write failed for download %s: %s", self.download_id, exc)


# ---------------------------------------------------------------- yt-dlp

class _SilentLogger:
    """yt-dlp wants debug/info/warning/error; the app logs its own short line on failure."""

    def debug(self, msg): pass

    def info(self, msg): pass

    def warning(self, msg): pass

    def error(self, msg): log.debug("yt-dlp: %s", msg)


def _ydl_options(app, target_stem: str, progress) -> dict:
    return {
        "format": "bestaudio[ext=m4a]/bestaudio[acodec^=mp4a]/bestaudio",
        "outtmpl": target_stem + ".%(ext)s",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "progress_hooks": [lambda d: _hook(d, progress)],
        "overwrites": True,
        "fixup": "never",
        "socket_timeout": 20,
        "retries": 3,
        "cachedir": str(app.config.cache_dir / "yt-dlp"),
        "logger": _SilentLogger(),
    }


def _hook(status: dict, progress) -> None:
    if status.get("status") != "downloading":
        return
    total = status.get("total_bytes") or status.get("total_bytes_estimate") or 0
    done = status.get("downloaded_bytes") or 0
    if total:
        progress(min(1.0, done / total))


def _produced_file(info: dict | None, target_stem: str) -> str | None:
    for entry in (info or {}).get("requested_downloads") or []:
        path = entry.get("filepath") or entry.get("_filename")
        if path and os.path.isfile(path):
            return path
    for path in sorted(glob.glob(glob.escape(target_stem) + ".*")):
        if os.path.splitext(path)[1].lower() in (".part", ".ytdl", ".temp"):
            continue
        if os.path.isfile(path) and os.path.getsize(path) > 0:
            return path
    return None


def download_audio(app, video_id: str, target_stem: str, progress) -> str:
    """Download the audio track as m4a. One retry with app.tools['js_runtime'] when the first pass fails."""
    import yt_dlp

    url = f"https://music.youtube.com/watch?v={video_id}"
    js_runtime = app.tools.get("js_runtime")
    attempts: list[tuple[str, str] | None] = [None]
    if js_runtime:
        attempts.append(js_runtime)

    last_error: BaseException | None = None
    for runtime in attempts:
        options = _ydl_options(app, target_stem, progress)
        if runtime:
            kind, path = runtime
            options["js_runtimes"] = {kind: {"path": path}}
            log.info("yt-dlp retry with the %s runtime for %s", kind, video_id)
        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                info = ydl.extract_info(url, download=True)
        except Exception as exc:  # DownloadError and friends
            last_error = exc
            log.info("yt-dlp failed for %s: %s", video_id, exc)
        else:
            path = _produced_file(info, target_stem)
            if path:
                return path
            last_error = ProcessError("Le téléchargement n’a produit aucun fichier.")
        for leftover in glob.glob(glob.escape(target_stem) + ".*"):
            try:
                os.unlink(leftover)
            except OSError:
                pass

    raise last_error or ProcessError("Le téléchargement n’a produit aucun fichier.")


# ---------------------------------------------------------------- database helpers

def _load(app, download_id: int) -> dict | None:
    with app.db() as conn:
        row = conn.execute("SELECT * FROM downloads WHERE id = ?", (download_id,)).fetchone()
    return dict(row) if row else None


def _update(app, download_id: int, **fields) -> None:
    with app.db() as conn:
        dlqueue.update_download(conn, download_id, **fields)


def cleanup_workdir(app) -> int:
    """Vide le dossier de travail du téléchargeur : aucun reste d'un job tué n'y survit.

    Seul `.melos-tmp` est regardé. Un fichier de la bibliothèque, même nommé `.part`, n'est
    jamais touché : Melos ne supprime que ce qu'il a créé.
    """
    tmp_dir = Path(app.music_dir()) / TEMP_DIR_NAME
    if not tmp_dir.is_dir():
        return 0
    removed = 0
    for entry in tmp_dir.iterdir():
        try:
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)
            else:
                entry.unlink(missing_ok=True)
            removed += 1
        except OSError as exc:
            log.warning("could not remove %s: %s", entry, exc)
    return removed


def reset_inflight(app) -> int:
    """Jobs left mid-flight by a crash go back to queued."""
    with app.db() as conn:
        cur = conn.execute(
            "UPDATE downloads SET status = 'queued', progress = 0, updated_at = ? "
            "WHERE status IN ('searching', 'downloading', 'processing')", (now_iso(),))
    return cur.rowcount


def prepare_startup(app) -> dict:
    """Au démarrage : le dossier de travail est vidé, puis les jobs interrompus repartent en file.

    Un job ne peut pas reprendre un fichier à mi-course (yt-dlp repart de zéro), mais il le peut
    sans intervention : il repasse en `queued`, avec son `progress` remis à zéro.
    """
    try:
        removed = cleanup_workdir(app)
    except Exception:  # le nettoyage ne doit jamais empêcher la file de repartir
        log.exception("could not empty the download work dir")
        removed = 0
    return {"removed": removed, "requeued": reset_inflight(app)}


def next_job(conn) -> dict | None:
    """The next queued job: source 'search' first (a human is waiting), then the oldest id."""
    row = conn.execute(
        "SELECT id, source FROM downloads WHERE status = 'queued' "
        "ORDER BY CASE source WHEN 'search' THEN 0 ELSE 1 END, id LIMIT 1").fetchone()
    return dict(row) if row else None


# ---------------------------------------------------------------- job steps

def _resolve(app, job: dict) -> dict | None:
    """Turn a (title, artist) job into a video_id. Returns the updated job, or None when it stopped."""
    download_id = job["id"]
    _update(app, download_id, status="searching", progress=0.0, error=None)
    title = (job.get("title") or job.get("query") or "").strip()
    try:
        result = search.resolve_track(app, title, job.get("artist"), job.get("album"),
                                      job.get("ref_duration"), job.get("isrc"))
    except Exception as exc:
        log.info("resolve_track failed for download %s: %s", download_id, exc)
        raise ProcessError("La recherche n’a pas répondu. Réessaie plus tard.") from exc

    result = result or {}
    candidates = result.get("candidates") or []
    if result.get("needs_choice") and candidates:
        if not result.get("verifiable", True):
            # Des versions existent mais aucune n’est certifiable (clip plus long, durée inconnue,
            # remix). On ne garde rien tout seul, mais on les propose à l'écoute : l'utilisateur
            # entend les trois plus proches et tranche. Chaque candidat porte `unverified`, pour que
            # la page dise pourquoi elle demande un choix.
            proposed = [dict(candidate, unverified=True) for candidate in candidates[:3]]
            _update(app, download_id, status="choice", candidates=proposed, progress=0.0, error=None)
            return None
        _update(app, download_id, status="choice", candidates=candidates, progress=0.0)
        return None
    if result.get("absent"):
        # Aucune version du morceau sur la plateforme : là seulement, le constat se retient et la
        # ligne se grisera aux visites suivantes (trente jours).
        with app.db() as conn:
            availability.remember(conn, job.get("title") or job.get("query"), job.get("artist"),
                                  result.get("reference_duration") or job.get("ref_duration"))
    best = result.get("best")
    if not best or not (best.get("video_id") or "").strip():
        raise ProcessError(USER_ERRORS["not_found"])

    fields = {
        "video_id": str(best["video_id"]).strip(),
        # Keep a cover the job already carries (Deezer album art is the same for every track of an album).
        "thumbnail": job.get("thumbnail") or best.get("thumbnail_raw") or best.get("thumbnail"),
    }
    for key in ("title", "artist", "album"):
        if not job.get(key) and best.get(key):
            fields[key] = best[key]
    _update(app, download_id, **fields)
    return {**job, **fields}


def _complete_with_existing(app, job: dict, track_id: int) -> None:
    with app.db() as conn:
        if job.get("playlist_id"):
            playlists.add_tracks(conn, int(job["playlist_id"]), [track_id], internal=True)
        # Un morceau déjà là garde son like : le job ne peut que l'ajouter, jamais le retirer.
        dlqueue.apply_liked(conn, track_id, dlqueue.job_liked(job))
        dlqueue.update_download(conn, job["id"], status="done", progress=1.0, track_id=track_id, error=None)


def _cleanup(stem: Path) -> None:
    for leftover in glob.glob(glob.escape(str(stem)) + "*"):
        try:
            os.unlink(leftover)
        except OSError:
            pass


def _mp4_codec(path: str | Path) -> str:
    try:
        from mutagen.mp4 import MP4
        return str(MP4(str(path)).info.codec or "")
    except Exception:
        return ""


def _ensure_readable_audio(path: str | Path) -> None:
    """Un fichier reçu doit s'ouvrir et durer : sinon ce n'est pas un morceau, rien ne se garde."""
    try:
        from mutagen.mp4 import MP4
        duration = float(MP4(str(path)).info.length or 0)
    except Exception:
        duration = 0.0
    if duration > MIN_AUDIO_SECONDS:
        return
    try:
        Path(path).unlink(missing_ok=True)  # fichier de Melos, pas un import : il peut partir
    except OSError:
        pass
    raise ProcessError(USER_ERRORS["unreadable"])


def _read_duration(path: str | Path, fallback: float | None) -> float | None:
    try:
        value = tags.read_tags(path).get("duration")
    except Exception:
        value = None
    return float(value) if value else (float(fallback) if fallback else None)


def _fetch_and_store(app, job: dict, video_id: str, thumbnail: str | None) -> int:
    """Download, remux, tag, move into the library and insert the track row. Returns the track id."""
    music_dir = Path(app.music_dir())
    ensure_free_space(music_dir)
    tmp_dir = music_dir / TEMP_DIR_NAME
    tmp_dir.mkdir(parents=True, exist_ok=True)
    stem = tmp_dir / f"{job['id']}-{sanitize_component(video_id, 'video')}"

    _update(app, job["id"], status="downloading", progress=0.0, error=None)
    path: Path | None = None
    try:
        path = Path(download_audio(app, video_id, str(stem), Progress(app, job["id"])))

        if path.suffix.lower() not in (".m4a", ".mp4"):
            if not app.tools.get("ffmpeg"):
                raise ProcessError(USER_ERRORS["no_aac"])
            converted = Path(str(stem) + "-aac.m4a")
            audio.transcode_to_aac(path, converted, app.tools["ffmpeg"])
            path.unlink(missing_ok=True)
            path = converted

        audio.ensure_standard_m4a(path, ffmpeg=app.tools.get("ffmpeg"), avconvert=app.tools.get("avconvert"))
        _ensure_readable_audio(path)

        if not _mp4_codec(path).startswith("mp4a"):
            if not app.tools.get("ffmpeg"):
                raise ProcessError(USER_ERRORS["no_aac"])
            converted = Path(str(stem) + "-aac2.m4a")
            audio.transcode_to_aac(path, converted, app.tools["ffmpeg"])
            path.unlink(missing_ok=True)
            path = converted
            if not _mp4_codec(path).startswith("mp4a"):
                raise ProcessError(USER_ERRORS["no_aac"])

        _update(app, job["id"], status="processing", progress=PROGRESS_PROCESSING)

        cover_name, cover_bytes = None, None
        try:
            cover_name, cover_bytes = covers.save_remote_cover(app.config.covers_dir,
                                                               covers.bigger_thumbnail(thumbnail))
        except Exception as exc:
            if is_no_space(exc):
                raise  # un disque plein n'est pas une pochette manquante : le fichier ne se garde pas
            log.info("cover failed for download %s: %s", job["id"], exc)

        title = (job.get("title") or "").strip() or "Sans titre"
        artist = (job.get("artist") or "").strip() or models.UNKNOWN_ARTIST
        album = (job.get("album") or "").strip() or None
        track_no = job.get("track_no") or None
        year = job.get("year") or None
        try:
            tags.write_m4a_tags(path, title=title, artist=artist, album=album, isrc=job.get("isrc"),
                                track_no=track_no, year=year, cover=cover_bytes)
        except Exception as exc:  # the file is kept even when its tags fail
            if is_no_space(exc):
                raise  # un fichier écrit à moitié ne se garde pas
            log.warning("tags failed for download %s: %s", job["id"], exc)

        duration = _read_duration(path, job.get("duration"))
        target = final_path(music_dir, artist, album, title, track_no if album else None)
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(path, target)
        path = target

        size = target.stat().st_size
        with app.db() as conn:
            artist_id = models.upsert_artist(conn, artist)
            # Une vignette de clip (16:9) n’est jamais une pochette d’album : seule une image carrée
            # est retenue. Sinon la fiche album ramènera la vraie pochette du catalogue.
            album_cover = cover_name if cover_bytes and covers.is_square_image(cover_bytes) else None
            album_id = models.upsert_album(conn, album, artist_id, year, album_cover) if album else None
            if album_id and job.get("source") == "album":
                # Télécharger un album entier, c'est le garder : l'album entre dans la bibliothèque.
                # Un titre isolé, lui, n'ajoute rien : son album suivra son propre like.
                dlqueue.like_album(conn, album_id)
            track_id, _created = models.save_track(conn, {
                "title": title,
                "artist_id": artist_id,
                "artist_credit": artist,
                "album_id": album_id,
                "track_no": track_no,
                "disc_no": job.get("disc_no") or None,
                "year": year,
                "duration": duration,
                "path": str(target),
                "size": size,
                "mime": "audio/mp4",
                "cover": cover_name,
                "source": job["source"],
                "managed": 1,
                "yt_id": video_id,
                "isrc": (job.get("isrc") or None),
                "mtime": target.stat().st_mtime,
            })
            # Le like du job arrive avec le morceau : une écoute de passage reste hors de la
            # bibliothèque, un album l'intègre. Il ne fait que passer 0 → 1 sur un morceau déjà là.
            dlqueue.apply_liked(conn, track_id, dlqueue.job_liked(job))
            if job.get("playlist_id"):
                playlists.add_tracks(conn, int(job["playlist_id"]), [track_id], internal=True)
        return track_id
    finally:
        if path is not None and path.exists() and str(path).startswith(str(tmp_dir) + os.sep):
            path.unlink(missing_ok=True)
        _cleanup(stem)


# ---------------------------------------------------------------- process

def _merge_guest_album(app, job: dict) -> None:
    """Un titre d’invité vient peut-être d’ouvrir un second album à côté du disque (C-50) : on le
    rattache tout de suite. Ne coûte rien quand le titre de l’album n’existe qu’une fois."""
    album = (job.get("album") or "").strip()
    if not album:
        return
    try:
        from . import album_merge
        album_merge.merge_split(app, title_key=models.name_key(album))
    except Exception as exc:  # noqa: BLE001 - le titre est rangé : un rattachement raté attend la passe du jour
        log.info("album merge after download %s failed: %s", job.get("id"), exc)


MAX_AGE_ALTERNATIVES = 2


def _fetch_with_alternatives(app, job: dict, video_id: str, thumbnail: str | None) -> int:
    """Une vidéo réservée aux adultes n’arrête pas le titre : la version suivante de la recherche est
    essayée, à condition d’être prouvable (même morceau, bonne durée). Deux essais de plus au plus."""
    refused: list[str] = []
    while True:
        try:
            return _fetch_and_store(app, job, video_id, thumbnail)
        except Exception as exc:
            if not is_age_gate(exc) or len(refused) >= MAX_AGE_ALTERNATIVES:
                raise
            refused.append(video_id)
            alternative = _next_version(app, job, refused)
            if alternative is None:
                raise
            log.info("download %s: %s is age-restricted, trying %s", job.get("id"), video_id,
                     alternative["video_id"])
            video_id = alternative["video_id"]
            thumbnail = job.get("thumbnail") or alternative.get("thumbnail_raw") or alternative.get("thumbnail")
            _update(app, job["id"], video_id=video_id, status="downloading", progress=0.0)


def _next_version(app, job: dict, refused: list[str]) -> dict | None:
    title = (job.get("title") or job.get("query") or "").strip()
    artist = job.get("artist")
    if not title:
        return None
    try:
        result = search.resolve_track(app, title, artist, job.get("album"), job.get("ref_duration"),
                                      job.get("isrc"))
    except Exception as exc:  # noqa: BLE001 - pas d’alternative si la recherche se tait
        log.info("alternative search failed for download %s: %s", job.get("id"), exc)
        return None
    reference = (result or {}).get("reference_duration") or job.get("ref_duration")
    for candidate in (result or {}).get("candidates") or []:
        vid = (candidate.get("video_id") or "").strip()
        if not vid or vid in refused:
            continue
        if scoring.verified([candidate], title, artist, reference):
            return {**candidate, "video_id": vid}
    return None


def process(app, job_id: int) -> None:
    """Run one job synchronously, from 'queued' to 'done' or 'error'."""
    job = _load(app, job_id)
    if job is None or job.get("status") in ("done", "cancelled"):
        return
    try:
        video_id = (job.get("video_id") or "").strip()
        thumbnail = job.get("thumbnail")
        if not video_id:
            resolved = _resolve(app, job)
            if resolved is None:
                return
            job = resolved
            video_id = (job.get("video_id") or "").strip()
            thumbnail = job.get("thumbnail")

        with app.db() as conn:
            existing = dlqueue.find_existing_track(conn, video_id=video_id, isrc=job.get("isrc"),
                                                   title=job.get("title"), artist=job.get("artist"))
        if existing:
            _complete_with_existing(app, job, existing)
            return

        track_id = _fetch_with_alternatives(app, job, video_id, thumbnail)
        _update(app, job_id, status="done", progress=1.0, track_id=track_id, error=None)
        _merge_guest_album(app, job)
    except Exception as exc:
        log.info("download %s failed: %s", job_id, exc)
        if is_bot_block(exc) and job:
            # Le titre n’y est pour rien : il reste en attente, et toute la file s’arrête (C-52).
            try:
                _update(app, job_id, status="queued", error=None, progress=0.0)
                pause_queue(app)
                return
            except Exception:
                log.exception("could not pause the queue after download %s", job_id)
        message = disk_full_message(app.music_dir()) if is_no_space(exc) else user_message(exc)
        attempts = int(job.get("attempts") or 0) + 1 if job else 1
        try:
            _update(app, job_id, status="error", error=message, progress=0.0, attempts=attempts)
        except Exception:
            log.exception("could not record the failure of download %s", job_id)


# ---------------------------------------------------------------- worker

class DownloadWorker(threading.Thread):
    """The background thread. Kept out of server.py so the whole queue stays in this module."""

    def __init__(self, app):
        super().__init__(name="melos-downloader", daemon=True)
        self.app = app
        self._wake = threading.Event()
        self._halt = threading.Event()

    def wake(self) -> None:
        self._wake.set()

    def stop(self) -> None:
        self._halt.set()
        self._wake.set()

    def run(self) -> None:
        try:
            state = prepare_startup(self.app)
            if state["removed"] or state["requeued"]:
                log.info("startup: %s partial file(s) removed, %s job(s) back in the queue",
                         state["removed"], state["requeued"])
        except Exception:
            log.exception("could not reset in-flight downloads")
        while not self._halt.is_set():
            try:
                paused = queue_paused_until(self.app)
            except Exception:
                log.exception("could not read the queue pause")
                paused = None
            if paused:
                # « Reprendre » réveille le fil ; sinon il revérifie toutes les trente secondes.
                self._wake.wait(min(30.0, max(1.0, paused - _now())))
                self._wake.clear()
                continue
            job = None
            try:
                with self.app.db() as conn:
                    job = next_job(conn)
            except Exception:
                log.exception("could not read the download queue")
            if job is None:
                self._wake.wait(5)
                self._wake.clear()
                continue
            try:
                process(self.app, job["id"])
            except Exception:  # process() already records its errors; never kill the thread
                log.exception("download job %s crashed", job.get("id"))
            if job.get("source") != "search":
                self._halt.wait(BATCH_PAUSE)
