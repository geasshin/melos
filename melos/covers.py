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
from urllib.parse import urlparse

from .tags import sniff_image_mime

log = logging.getLogger("melos.covers")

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
COVER_MAX_PX = 640
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15"
_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
COVER_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}\.(jpg|png|webp)$")


def host_allowed(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ("https", "http"):
        return False
    host = (parsed.hostname or "").lower()
    return host in ALLOWED_IMAGE_HOSTS


def fetch_image(url: str, timeout: float = 8.0) -> tuple[bytes, str]:
    """Download an image from an allowed host. Raises ValueError or OSError."""
    if not host_allowed(url):
        raise ValueError(f"host not allowed: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "image/*"})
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
    if not url:
        return None
    if "googleusercontent.com" in url or "ggpht.com" in url:
        if re.search(r"=w\d+-h\d+", url):
            return re.sub(r"=w\d+-h\d+", f"=w{size}-h{size}", url)
        if re.search(r"=s\d+", url):
            return re.sub(r"=s\d+", f"=s{size}", url)
    return url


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


def save_remote_cover(covers_dir: str | Path, url: str | None) -> tuple[str | None, bytes | None]:
    """Fetch and store a remote cover. Returns (name, bytes) or (None, None) on any failure."""
    if not url:
        return None, None
    try:
        data, mime = fetch_image(url)
    except Exception as exc:
        log.info("cover fetch failed for %s: %s", url, exc)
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
