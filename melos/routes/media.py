"""Audio streaming (Range), stored covers and the remote image proxy."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from ..covers import COVER_NAME_RE, fetch_image, host_allowed
from ..http import HttpError, file_response, json_response, route
from ..tags import sniff_image_mime
from .. import __version__


@route("GET", "/api/health")
def health(req):
    app = req.app
    return {"ok": True, "app": "Melos", "version": __version__, "data_dir": str(app.config.data_dir),
            "music_dir": str(app.music_dir()), "port": app.config.port}


@route("GET", "/api/stream/<int:track_id>")
def stream(req):
    with req.app.db() as conn:
        r = conn.execute("SELECT path, mime FROM tracks WHERE id = ?", (req.params["track_id"],)).fetchone()
    if r is None:
        raise HttpError(404, "Morceau introuvable.", "track_not_found")
    if not os.path.isfile(r["path"]):
        raise HttpError(404, "Le fichier de ce morceau a disparu du disque.", "file_missing")
    # Files never change once in the library: let the client revalidate cheaply.
    return file_response(req, r["path"], content_type=r["mime"] or None, cache_control="private, max-age=86400")


@route("GET", "/media/covers/<str:name>")
def cover(req):
    name = req.params["name"]
    if not COVER_NAME_RE.match(name):
        raise HttpError(404, "Pochette introuvable.")
    path = req.app.config.covers_dir / name
    return file_response(req, path, cache_control="public, max-age=31536000, immutable")


@route("GET", "/api/image")
def image_proxy(req):
    url = req.q("u")
    if not url or not host_allowed(url):
        raise HttpError(400, "Image refusée.", "image_host_refused")
    cache_dir: Path = req.app.config.cache_dir / "img"
    cache_dir.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha1(url.encode("utf-8")).hexdigest()
    cached = cache_dir / key
    if not cached.exists():
        if not req.app.config.network:
            raise HttpError(503, "Réseau désactivé.", "offline")
        try:
            data, _mime = fetch_image(url)
        except Exception:
            raise HttpError(502, "Image indisponible.", "image_unavailable")
        tmp = cached.with_suffix(".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, cached)
    else:
        # L’image sert encore : sa date avance, et le ménage quotidien (cache_prune) garde les
        # images utilisées et retire celles que plus rien n’affiche.
        try:
            os.utime(cached)
        except OSError:
            pass
    with open(cached, "rb") as f:
        head = f.read(16)
    mime = sniff_image_mime(head) or "image/jpeg"
    return file_response(req, cached, content_type=mime, cache_control="public, max-age=604800")


@route("GET", "/api/version")
def version(req):
    return json_response({"version": __version__})

