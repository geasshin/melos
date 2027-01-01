"""Covers: stored once under data/covers, named by content hash, served by /media/covers.

Remote images (YouTube Music thumbnails, Deezer, Spotify) are fetched by the Mac
only, through an allow-list of hosts. The client never calls those hosts.
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from .tags import sniff_image_mime

log = logging.getLogger("melos.covers")


class CoverError(RuntimeError):
    """Explicit image validation or storage failure."""

ALLOWED_IMAGE_HOSTS = (
    "lh3.googleusercontent.com",
    "yt3.googleusercontent.com",
    "yt3.ggpht.com",
    "i.ytimg.com",
    "img.youtube.com",
    "i1.ytimg.com",
    "i9.ytimg.com",
    "e-cdns-images.dzcdn.net",
    "cdn-images.dzcdn.net",
    "cdns-images.dzcdn.net",
    "api.deezer.com",
    "i.scdn.co",
    "mosaic.scdn.co",
    "image-cdn-ak.spotifycdn.com",
    "image-cdn-fa.spotifycdn.com",
)
MAX_IMAGE_BYTES = 6 * 1024 * 1024
# Une image téléversée depuis le client (pochette choisie, image de playlist) : 8 Mo suffisent
# pour une photo de 4000 px, et le serveur refuse au-delà sans lire la suite.
MAX_UPLOAD_BYTES = 8 * 1024 * 1024
COVER_MAX_PX = 640
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15"
_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
COVER_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}\.(jpg|png|webp)$")

# A cover is stored once per content hash, but remote artwork changes over time and the
# folder would grow forever. The cap applies to the stored cover files only (never to the
# music library), can be overridden by the setting below, and never removes a cover that
# a track or an album still references.
COVER_CACHE_LIMIT_BYTES = 500 * 1024 * 1024
COVERS_LIMIT_SETTING = "covers_limit_bytes"


def unwrap_proxy_url(url: str | None) -> str | None:
    """Extract the target URL from a proxied `/api/image?u=...` URL (relative or absolute)."""
    value = str(url or "").strip()
    if not value:
        return None
    try:
        parsed = urlparse(value)
    except ValueError:
        return value
    if parsed.path == "/api/image":
        raw = (parse_qs(parsed.query).get("u") or [""])[0]
        inner = unquote(raw).strip()
        if inner:
            return inner
    return value


def host_allowed(url: str) -> bool:
    unwrapped = unwrap_proxy_url(url)
    if not unwrapped:
        return False
    try:
        parsed = urlparse(unwrapped)
    except ValueError:
        return False
    if parsed.scheme not in ("https", "http"):
        return False
    host = (parsed.hostname or "").lower()
    return host in ALLOWED_IMAGE_HOSTS


def fetch_image(url: str, timeout: float = 8.0) -> tuple[bytes, str]:
    """Download an image from an allowed host. Raises ValueError or OSError."""
    unwrapped = unwrap_proxy_url(url)
    if not unwrapped or not host_allowed(unwrapped):
        raise ValueError(f"host not allowed: {url}")
    req = urllib.request.Request(unwrapped, headers={"User-Agent": USER_AGENT, "Accept": "image/*"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("image too large")
    mime = sniff_image_mime(data)
    if not mime:
        raise ValueError("not an image")
    return data, mime


def bigger_thumbnail(url: str | None, size: int = 544) -> str | None:
    """YouTube Music thumbnails carry their size in the URL (=w120-h120-l90-rj): ask for a big one."""
    unwrapped = unwrap_proxy_url(url)
    if not unwrapped:
        return None
    if "googleusercontent.com" in unwrapped or "ggpht.com" in unwrapped:
        if re.search(r"=w\d+-h\d+", unwrapped):
            return re.sub(r"=w\d+-h\d+", f"=w{size}-h{size}", unwrapped)
        if re.search(r"=s\d+", unwrapped):
            return re.sub(r"=s\d+", f"=s{size}", unwrapped)
    return unwrapped


def _downscale(data: bytes, mime: str) -> tuple[bytes, str]:
    """Shrink a big cover with macOS sips (no Python imaging dependency). Best effort."""
    sips = shutil.which("sips") or ("/usr/bin/sips" if os.path.exists("/usr/bin/sips") else None)
    if not sips or len(data) < 180 * 1024:
        return data, mime
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "in" + _EXT.get(mime, ".jpg"))
        dst = os.path.join(tmp, "out.jpg")
        with open(src, "wb") as f:
            f.write(data)
        try:
            res = subprocess.run(
                [sips, "-Z", str(COVER_MAX_PX), "-s", "format", "jpeg", "-s", "formatOptions", "82", src, "--out", dst],
                capture_output=True, timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired):
            return data, mime
        if res.returncode == 0 and os.path.exists(dst):
            with open(dst, "rb") as f:
                small = f.read()
            if small and len(small) < len(data):
                return small, "image/jpeg"
    return data, mime


def image_size(data: bytes) -> tuple[int, int] | None:
    """Largeur et hauteur d’un JPEG ou d’un PNG, sans dépendance : le serveur n’a pas d’imageur.

    Sert à refuser une vignette de clip 16:9 comme pochette d’album : une vraie pochette est carrée.
    """
    if not data or len(data) < 24:
        return None
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if data[:2] != b"\xff\xd8":
        return None
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        length = int.from_bytes(data[i + 2:i + 4], "big")
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height = int.from_bytes(data[i + 5:i + 7], "big")
            width = int.from_bytes(data[i + 7:i + 9], "big")
            return width, height
        i += 2 + length
    return None


def is_square_image(data: bytes, tolerance: float = 0.06) -> bool:
    """Vrai si l’image est carrée à la tolérance près (une pochette, pas une vignette de clip)."""
    size = image_size(data)
    if not size or not size[0] or not size[1]:
        return False
    short, long = sorted(size)
    return (short / long) >= 1.0 - tolerance


def cover_is_square(covers_dir: str | Path, name: str | None) -> bool:
    """Vérifie une pochette déjà stockée à partir de son nom de fichier."""
    if not name:
        return False
    path = Path(covers_dir) / name
    try:
        with open(path, "rb") as f:
            return is_square_image(f.read(200_000))
    except OSError:
        return False


def save_cover(covers_dir: str | Path, data: bytes, mime: str | None = None) -> str | None:
    """Store cover bytes, return the file name (content hash). Same bytes, same name."""
    if not data:
        return None
    mime = mime if mime in _EXT else sniff_image_mime(data)
    if mime not in _EXT:
        return None
    data, mime = _downscale(data, mime)
    digest = hashlib.sha1(data).hexdigest()[:20]
    name = digest + _EXT[mime]
    covers_dir = Path(covers_dir)
    covers_dir.mkdir(parents=True, exist_ok=True)
    target = covers_dir / name
    if not target.exists():
        tmp = target.with_suffix(target.suffix + ".tmp")
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, target)
    return name


def save_upload(covers_dir: str | Path, data: bytes | None) -> str:
    """Enregistre une image téléversée, validée par ses premiers octets, et rend son nom de fichier.

    Le nom vient de l’empreinte du contenu (`save_cover`), comme toute pochette : les mêmes octets
    n’écrivent jamais deux fichiers. Une image vide, d’un autre format ou trop lourde est refusée
    par une erreur française, avant que quoi que ce soit n’atteigne le dossier des pochettes.
    """
    if not data:
        raise CoverError("Aucune image reçue.")
    if len(data) > MAX_UPLOAD_BYTES:
        limit = MAX_UPLOAD_BYTES // (1024 * 1024)
        raise CoverError(f"L’image est trop lourde ({limit} Mo au maximum).")
    if not sniff_image_mime(data):
        raise CoverError("Ce fichier n’est pas une image (JPEG, PNG ou WebP).")
    name = save_cover(covers_dir, data)
    if not name:  # save_cover ne rend rien pour un format qu’il ne sait pas écrire
        raise CoverError("Ce fichier n’est pas une image (JPEG, PNG ou WebP).")
    return name


def save_remote_cover(covers_dir: str | Path, url: str | None) -> tuple[str | None, bytes | None]:
    """Fetch and store a remote cover. Returns (name, bytes) or (None, None) on any failure."""
    unwrapped = unwrap_proxy_url(url)
    if not unwrapped:
        return None, None
    try:
        data, mime = fetch_image(unwrapped)
    except Exception as exc:
        log.info("cover fetch failed for %s: %s", unwrapped, exc)
        return None, None
    name = save_cover(covers_dir, data, mime)
    if not name:
        return None, None
    with open(Path(covers_dir) / name, "rb") as f:
        stored = f.read()
    return name, stored


def find_folder_cover(directory: str | Path) -> Path | None:
    """cover.jpg, folder.jpg, front.png... next to the audio files."""
    names = ("cover", "folder", "front", "album", "artwork")
    try:
        entries = os.listdir(directory)
    except OSError:
        return None
    lower = {e.lower(): e for e in entries}
    for base in names:
        for ext in (".jpg", ".jpeg", ".png", ".webp"):
            if base + ext in lower:
                return Path(directory) / lower[base + ext]
    return None


def _cover_entries(covers_dir: Path) -> list[tuple[float, int, str]]:
    """(mtime, size, name) of every stored cover; other files are left alone."""
    try:
        entries = list(os.scandir(covers_dir))
    except OSError:
        return []
    found: list[tuple[float, int, str]] = []
    for entry in entries:
        if not COVER_NAME_RE.match(entry.name):
            continue
        try:
            if not entry.is_file(follow_symlinks=False):
                continue
            info = entry.stat(follow_symlinks=False)
        except OSError:
            continue
        found.append((info.st_mtime, info.st_size, entry.name))
    return found


def prune_covers(covers_dir: str | Path, referenced=(), limit_bytes: int = COVER_CACHE_LIMIT_BYTES) -> list[str]:
    """Evict the oldest covers beyond the cap, never one a track or album references.

    Returns the deleted file names, oldest first. Files that no track or album references
    are the only candidates; a referenced cover is skipped even when it is the oldest.
    """
    covers_dir = Path(covers_dir)
    try:
        limit_bytes = max(0, int(limit_bytes))
    except (TypeError, ValueError):
        limit_bytes = COVER_CACHE_LIMIT_BYTES
    referenced = set(referenced)
    entries = _cover_entries(covers_dir)
    total = sum(size for _mtime, size, _name in entries)
    if total <= limit_bytes:
        return []
    deleted: list[str] = []
    for _mtime, size, name in sorted(entries):
        if total <= limit_bytes:
            break
        if name in referenced:
            continue
        try:
            (covers_dir / name).unlink()
        except OSError as exc:
            log.info("cover eviction failed for %s: %s", name, exc)
            continue
        total -= size
        deleted.append(name)
    if deleted:
        log.info("pochettes : %d fichiers évincés, %.1f Mo conservés", len(deleted),
                 total / (1024 * 1024))
    if total > limit_bytes:
        log.warning("pochettes : plafond de %.1f Mo dépassé (%.1f Mo), aucun autre fichier évincable",
                    limit_bytes / (1024 * 1024), total / (1024 * 1024))
    return deleted
