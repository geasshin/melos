"""Export d’une playlist ou d’un album, en pièce jointe, sans rien écrire sur le disque.

GET /api/playlists/<id>/export.m3u   → M3U8 de la playlist, dans son ordre
GET /api/playlists/<id>/export.csv   → CSV de la playlist, une ligne par morceau
GET /api/albums/<id>/export.m3u      → M3U8 de l’album, ordre disque puis piste

Le corps est construit en mémoire (melos.export) et servi en `attachment` : le navigateur
enregistre un fichier au lieu d’afficher le texte, avec un nom propre tiré de la playlist
ou de l’album.
"""
from __future__ import annotations

from .. import export
from ..http import Response, route


def _attachment(req, kind: str, ident: int, fmt: str) -> Response:
    name, content_type, body = export.document(req.app, kind, ident, fmt)
    return Response(status=200, headers={
        "Content-Type": content_type,
        "Content-Disposition": export.content_disposition(name),
        "Cache-Control": "no-store",
    }, body=body.encode("utf-8"))


@route("GET", "/api/playlists/<int:playlist_id>/export.m3u")
def playlist_m3u(req):
    return _attachment(req, "playlist", req.params["playlist_id"], "m3u")


@route("GET", "/api/playlists/<int:playlist_id>/export.csv")
def playlist_csv(req):
    return _attachment(req, "playlist", req.params["playlist_id"], "csv")


@route("GET", "/api/albums/<int:album_id>/export.m3u")
def album_m3u(req):
    return _attachment(req, "album", req.params["album_id"], "m3u")
