"""OWNER: lot « bibliothèque ».

GET    /api/tracks?sort=&order=&q=&artist=&limit=&offset=
                                                    → library.list_tracks (q ≥ 2: full-text search,
                                                      relevance order; artist: filtre par identifiant)
GET    /api/tracks/<id>                             → {"track": Track}
DELETE /api/tracks/<id>?delete_file=0|1             → library.remove_track
POST   /api/tracks/<id>/like   {liked: bool}        → library.set_like
POST   /api/albums/<id>/like   {liked: bool}        → library.set_album_like
GET    /api/albums?sort=                            → library.list_albums
GET    /api/albums/<id>                             → library.album_detail
GET    /api/albums/<id>/tracklist                   → library.album_tracklist (Deezer, possédées ou non)
GET    /api/artists?sort=                           → library.list_artists
GET    /api/artists/<id>                            → library.artist_detail (200 même sans morceau)
POST   /api/artists/open  {deezer_id, name, picture} → {"artist_id"} (library.open_artist)
GET    /api/artists/<id>/top                        → library.artist_top_tracks (Deezer, 200 [] si rien)
GET    /api/liked                                   → library.liked_tracks
POST   /api/library/import    {path} | {paths: [...]} → {"job": state} (dossier, fichier, ou les deux ;
GET    /api/library/import                          → {"job": state | None}
POST   /api/library/adopt     {paths: [...]}        → {"added": [ids], "skipped": [{path, reason}]}
GET    /api/fs?path=                                → library.fs_list
GET    /api/search/local?q=                         → library.local_search
"""
from __future__ import annotations

from .. import library, models
from ..http import HttpError, route

_TRUTHY = ("1", "true", "yes", "on")


@route("GET", "/api/tracks")
def list_tracks(req):
    artist = req.q("artist")
    if artist is not None:
        try:
            artist = int(artist)
        except (TypeError, ValueError):
            raise HttpError(400, "Identifiant d’artiste invalide.", "artist_invalid")
    return library.list_tracks(
        req.app,
        sort=req.q("sort", "title"),
        order=req.q("order"),
        q=req.q("q"),
        limit=req.q("limit", cast=int),
        offset=req.q("offset", 0, int),
        artist_id=artist,
    )


@route("GET", "/api/tracks/<int:track_id>")
def track_detail(req):
    with req.app.db() as conn:
        track = models.get_track(conn, req.params["track_id"], req.app.music_dir())
    if track is None:
        raise HttpError(404, "Morceau introuvable.", "track_not_found")
    return {"track": track}


@route("DELETE", "/api/tracks/<int:track_id>")
def delete_track(req):
    delete_file = str(req.q("delete_file", "0")).lower() in _TRUTHY
    return library.remove_track(req.app, req.params["track_id"], delete_file=delete_file)


@route("POST", "/api/tracks/<int:track_id>/like")
def like_track(req):
    liked = req.json().get("liked")
    if not isinstance(liked, bool):
        raise HttpError(422, "Indique si le morceau est aimé (liked: true ou false).", "invalid_liked")
    return library.set_like(req.app, req.params["track_id"], liked)


@route("POST", "/api/tracks/<int:track_id>/mute")
def mute_track(req):
    muted = req.json().get("muted")
    if not isinstance(muted, bool):
        raise HttpError(422, "Indique si le morceau est masqué (muted: true ou false).", "invalid_muted")
    return library.set_muted(req.app, req.params["track_id"], muted)


@route("POST", "/api/tracks/delete")
def delete_tracks(req):
    """Suppression groupée : mêmes règles fichier par fichier que la suppression d'un seul titre."""
    body = req.json()
    ids = body.get("ids") or []
    if not isinstance(ids, list) or not ids:
        raise HttpError(422, "Aucun morceau sélectionné.", "no_tracks")
    delete_file = str(body.get("delete_file", "1")).lower() in _TRUTHY
    deleted = files = 0
    for track_id in ids[:500]:
        try:
            result = library.remove_track(req.app, int(track_id), delete_file=delete_file)
        except HttpError as exc:
            if exc.code == "trash_failed" and deleted:
                # La corbeille ne se vide pas par programme : ce qui est parti est parti, on le dit.
                already = ("1 morceau est déjà parti" if deleted == 1
                           else f"{deleted} morceaux sont déjà partis")
                raise HttpError(500, f"{already} dans la corbeille. Le suivant n’a pas pu y aller : "
                                     "la suppression s’est arrêtée là.", "trash_failed",
                                extra={"deleted": deleted, "files": files}) from exc
            if exc.status != 404:
                raise
            continue
        deleted += int(bool(result["deleted"]))
        files += int(bool(result["file_deleted"]))
    return {"deleted": deleted, "files": files}


@route("DELETE", "/api/albums/<int:album_id>")
def delete_album(req):
    delete_file = str(req.q("delete_file", "0")).lower() in _TRUTHY
    return library.remove_album(req.app, req.params["album_id"], delete_file=delete_file)


@route("POST", "/api/albums/<int:album_id>/like")
def album_like(req):
    body = req.json()
    if not isinstance(body.get("liked"), bool):
        raise HttpError(422, "Indique si l’album est aimé.", "liked_invalid")
    return library.set_album_like(req.app, req.params["album_id"], body["liked"])


@route("GET", "/api/albums")
def list_albums(req):
    return library.list_albums(req.app, sort=req.q("sort", "title"))


@route("GET", "/api/albums/<int:album_id>/tracklist")
def album_tracklist(req):
    return library.album_tracklist(req.app, req.params["album_id"])


@route("GET", "/api/albums/<int:album_id>")
def album_detail(req):
    return library.album_detail(req.app, req.params["album_id"])


@route("GET", "/api/artists")
def list_artists(req):
    return library.list_artists(req.app, sort=req.q("sort", "name"))


@route("GET", "/api/artists/<int:artist_id>")
def artist_detail(req):
    return library.artist_detail(req.app, req.params["artist_id"])


@route("POST", "/api/artists/open")
def open_artist(req):
    data = req.json()
    return library.open_artist(req.app, deezer_id=data.get("deezer_id"), name=data.get("name"),
                               picture=data.get("picture"))


@route("GET", "/api/artists/<int:artist_id>/top")
def artist_top_tracks(req):
    return library.artist_top_tracks(req.app, req.params["artist_id"])


@route("GET", "/api/liked")
def liked(req):
    return library.liked_tracks(req.app)


@route("POST", "/api/library/import")
def start_import(req):
    body = req.json()
    return {"job": library.start_import(req.app, path=body.get("path"), paths=body.get("paths"))}


@route("POST", "/api/library/adopt")
def adopt(req):
    return library.adopt_files(req.app, req.json().get("paths"))


@route("GET", "/api/library/import")
def import_state(req):
    return {"job": req.app.jobs.get(library.IMPORT_JOB)}


@route("GET", "/api/fs")
def folders(req):
    return library.fs_list(req.q("path"))


@route("GET", "/api/search/local")
def search_local(req):
    return library.local_search(req.app, req.q("q"))
