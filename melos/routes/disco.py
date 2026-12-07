"""Un album Deezer, même absent de la bibliothèque : il faut pouvoir en voir la tracklist avant d'en
télécharger un seul titre."""
from .. import dlqueue
from ..http import HttpError, Request, route


@route("GET", "/api/deezer/albums/<int:deezer_id>")
def deezer_album(req: Request) -> dict:
    app = req.app
    # Appel réseau hors de toute connexion SQLite.
    data = app.deezer.album(req.params["deezer_id"])
    if not data:
        raise HttpError(404, "Cet album n’est pas au catalogue.", "album_not_found")
    # Un titre est « présent » selon la même règle que le téléchargement d'album
    # (dlqueue.find_existing_track : ISRC, puis titre et artiste normalisés). Le téléchargement
    # n'enregistre pas l'identifiant Deezer des titres : chercher par lui ne trouvait jamais rien.
    tracks = []
    album_ids: list[int] = []
    with app.db() as conn:
        for track in data.get("tracks") or []:
            found = dlqueue.find_existing_track(conn, isrc=track.get("isrc"), title=track.get("title"),
                                                artist=track.get("artist") or data.get("artist"))
            liked = None
            if found:
                row = conn.execute("SELECT album_id, liked FROM tracks WHERE id = ?", (found,)).fetchone()
                if row is not None:
                    liked = bool(row[1])
                    if row[0] is not None:
                        album_ids.append(int(row[0]))
            # `liked` est la seule chose qui range un titre dans « Titres aimés ». Un titre
            # téléchargé sans like est présent, jouable, et n'a rien à faire dans la bibliothèque.
            tracks.append({**track, "in_library": found, "liked": liked})
    # L'album de la bibliothèque est celui qui porte le plus de ces titres.
    library_album_id = max(sorted(set(album_ids)), key=album_ids.count) if album_ids else None
    album_liked = False
    if library_album_id is not None:
        with app.db() as conn:
            row = conn.execute("SELECT liked FROM albums WHERE id = ?", (library_album_id,)).fetchone()
            album_liked = bool(row[0]) if row else False
    return {
        "album": {**data, "tracks": None, "in_library": library_album_id is not None,
                  "library_album_id": library_album_id, "liked": album_liked},
        "tracks": tracks,
        "missing": sum(1 for t in tracks if not t["in_library"]),
    }
