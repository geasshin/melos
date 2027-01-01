"""yt-dlp audio download engine for the Melos Cloud Mac agent.

Pure ingestion helpers (zero SQLite, zero local queue):
- `download_audio(cache_dir_or_ctx, video_id, target_stem, progress, js_runtime=None) -> str`
  First attempt without a JS runtime (fast path), then one retry with `js_runtime` if present.
- `is_bot_block`, `is_age_gate`, `is_no_space`, `user_message`, `disk_full_message`, `ensure_free_space`.
"""
from __future__ import annotations

import errno
import glob
import logging
import os
import re
import shutil
import socket
import unicodedata
import urllib.error
from pathlib import Path

from .text import UNKNOWN_ARTIST

log = logging.getLogger("melos.downloads")

TEMP_DIR_NAME = ".melos-tmp"
SINGLES = "Singles"
MAX_COMPONENT = 120
MAX_FILE_TRIES = 999
MIN_FREE_BYTES = 200 * 1000 * 1000
MO = 1_000_000
MIN_AUDIO_SECONDS = 1.0

FORBIDDEN_CHARS = re.compile(r'[/\\:*?"<>|\x00-\x1f\x7f]')

USER_ERRORS = {
    "verify": "Le téléchargement demande une vérification. Réessaie plus tard ou mets à jour yt-dlp.",
    "restricted": "Cette version est réservée aux adultes, et aucune autre version sûre n’a été trouvée.",
    "unavailable": "Cette vidéo n’est plus disponible.",
    "refused": "Le téléchargement a été refusé. Mettre à jour yt-dlp règle souvent le problème.",
    "network": "Connexion perdue pendant le téléchargement.",
    "no_aac": "Aucune piste AAC disponible pour ce titre.",
    "not_found": "Introuvable.",
    "unreadable": "Le fichier reçu est illisible. Rien n’a été gardé.",
}


class ProcessError(RuntimeError):
    """A failure whose message is already the French sentence shown to the user."""


# ---------------------------------------------------------------- platform refusals

def is_bot_block(exc: BaseException | str | None) -> bool:
    """True when the platform refuses the address (« confirm you're not a bot »)."""
    low = str(exc or "").casefold().replace("’", "'")
    return "not a bot" in low or (bool(re.search(r"\bbot\b", low)) and "sign in" in low)


def is_age_gate(exc: BaseException | str | None) -> bool:
    """True when a single video requires an adult account."""
    low = str(exc or "").casefold()
    return "confirm your age" in low or "age-restricted" in low or "inappropriate for some users" in low


def is_unavailable(exc: BaseException | str | None) -> bool:
    """True when a video is permanently gone or private."""
    low = str(exc or "").casefold()
    return (
        "video unavailable" in low
        or "private video" in low
        or "this video is not available" in low
        or "video has been removed" in low
    )


def user_message(exc: BaseException | str) -> str:
    """Map a yt-dlp / audio / network failure to a concise French message."""
    if isinstance(exc, ProcessError):
        return str(exc)
    text = str(exc or "").strip()
    low = text.casefold()
    if is_age_gate(exc):
        return USER_ERRORS["restricted"]
    if is_bot_block(exc) or "sign in to confirm" in low or re.search(r"\bbot\b", low):
        return USER_ERRORS["verify"]
    if is_unavailable(exc):
        return USER_ERRORS["unavailable"]
    if "http error 403" in low or "403: forbidden" in low:
        return USER_ERRORS["refused"]
    if isinstance(exc, (urllib.error.URLError, TimeoutError, socket.timeout)) or any(
        hint in low
        for hint in (
            "timed out",
            "timeout",
            "connection reset",
            "connection aborted",
            "temporary failure in name resolution",
            "getaddrinfo",
            "network is unreachable",
            "connection refused",
        )
    ):
        return USER_ERRORS["network"]
    short = text.splitlines()[0].strip() if text else ""
    short = re.sub(r"^ERROR:\s*", "", short)[:180].strip()
    return f"Le téléchargement a échoué : {short}" if short else "Le téléchargement a échoué."


# ---------------------------------------------------------------- disk space

def free_bytes(path: str | Path) -> int:
    return int(shutil.disk_usage(str(path)).free)


def space_message(free: int | None) -> str:
    if free is None:
        return "Le disque du Mac est presque plein. Libère de la place, puis relance le téléchargement."
    return (
        f"Le disque du Mac est presque plein (il reste {round(free / MO)} Mo). "
        "Libère de la place, puis relance le téléchargement."
    )


def disk_full_message(music_dir: str | Path) -> str:
    try:
        free = free_bytes(music_dir)
    except OSError:
        free = None
    return space_message(free)


def ensure_free_space(music_dir: str | Path) -> None:
    try:
        free = free_bytes(music_dir)
    except OSError as exc:
        log.info("disk usage unavailable for %s: %s", music_dir, exc)
        return
    if free < MIN_FREE_BYTES:
        raise ProcessError(space_message(free))


def is_no_space(exc: BaseException | None) -> bool:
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


def final_path(
    music_dir: str | Path,
    artist: str | None,
    album: str | None,
    title: str,
    track_no: int | None = None,
) -> Path:
    folder = Path(music_dir) / sanitize_component(artist, UNKNOWN_ARTIST) / sanitize_component(album, SINGLES)
    base = file_stem(title, track_no)
    target = folder / f"{base}.m4a"
    if not target.exists():
        return target
    for n in range(2, MAX_FILE_TRIES + 1):
        candidate = folder / f"{base} ({n}).m4a"
        if not candidate.exists():
            return candidate
    raise ProcessError("Trop de fichiers portent déjà ce nom dans ce dossier.")


# ---------------------------------------------------------------- yt-dlp

class _SilentLogger:
    def debug(self, msg): pass
    def info(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg): log.debug("yt-dlp: %s", msg)


def _ydl_options(cache_dir: Path, target_stem: str, progress) -> dict:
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
        "cachedir": str(cache_dir / "yt-dlp"),
        "logger": _SilentLogger(),
    }


def _hook(status: dict, progress) -> None:
    if status.get("status") != "downloading":
        return
    total = status.get("total_bytes") or status.get("total_bytes_estimate") or 0
    done = status.get("downloaded_bytes") or 0
    if total and progress:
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


def _resolve_download_env(cache_dir_or_ctx, js_runtime):
    if isinstance(cache_dir_or_ctx, (str, Path)):
        return Path(cache_dir_or_ctx), js_runtime
    cfg = getattr(cache_dir_or_ctx, "config", None)
    cache_dir = Path(cfg.cache_dir) if cfg is not None else Path(cache_dir_or_ctx.cache_dir)
    if js_runtime is None:
        tools = getattr(cache_dir_or_ctx, "tools", None) or {}
        js_runtime = tools.get("js_runtime")
    return cache_dir, js_runtime


def download_audio(cache_dir_or_ctx, video_id: str, target_stem: str, progress, js_runtime=None) -> str:
    """Download the audio track as m4a. Retries once with `js_runtime` when available."""
    import yt_dlp

    cache_dir, runtime_cfg = _resolve_download_env(cache_dir_or_ctx, js_runtime)
    url = f"https://music.youtube.com/watch?v={video_id}"
    attempts: list[tuple[str, str] | None] = [None]
    if runtime_cfg:
        attempts.append(runtime_cfg)

    last_error: BaseException | None = None
    for runtime in attempts:
        options = _ydl_options(cache_dir, target_stem, progress)
        if runtime:
            kind, path = runtime
            options["js_runtimes"] = {kind: {"path": path}}
            log.info("yt-dlp retry with the %s runtime for %s", kind, video_id)
        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                info = ydl.extract_info(url, download=True)
        except Exception as exc:
            last_error = exc
            log.info("yt-dlp failed for %s: %s", video_id, exc)
            if is_bot_block(exc) or is_age_gate(exc) or is_unavailable(exc):
                break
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
