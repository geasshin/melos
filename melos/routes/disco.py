"""Un album Deezer, même absent de la bibliothèque : il faut pouvoir en voir la tracklist avant d'en
télécharger un seul titre."""
from .. import credits, dlqueue, models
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
    local_artist_id = None
    with app.db() as conn:
        if library_album_id is not None:
            row = conn.execute("SELECT liked, title_key FROM albums WHERE id = ?", (library_album_id,)).fetchone()
            album_liked = bool(row[0]) if row else False
            # La fiche lue donne les artistes principaux : l'album local les retient, s'il s'agit
            # bien du même disque (même titre), pas d'un album voisin qui porte un de ses titres.
            if row is not None and row[1] == models.name_key(data.get("title")):
                credits.save(conn, library_album_id, data)
        # L'artiste de l'album, s'il a une fiche : le nom de l'en-tête et « Aller à l'artiste » mènent
        # chez lui, pas chez l'artiste d'où l'on vient (C-49 : REPLICA 2 ouvert depuis Huntrill).
        if isinstance(data.get("artist_id"), int):
            row = conn.execute("SELECT id FROM artists WHERE deezer_id = ? ORDER BY id LIMIT 1",
                               (int(data["artist_id"]),)).fetchone()
            local_artist_id = int(row[0]) if row else None
        artist_name = data.get("artist")
        if isinstance(artist_name, dict):  # une fiche brute garde l'artiste en objet
            artist_name = artist_name.get("name")
        if local_artist_id is None and artist_name:
            row = conn.execute("SELECT id FROM artists WHERE name_key = ?",
                               (models.name_key(str(artist_name)),)).fetchone()
            local_artist_id = int(row[0]) if row else None
    return {
        "album": {**data, "tracks": None, "in_library": library_album_id is not None,
                  "library_album_id": library_album_id, "liked": album_liked,
                  "local_artist_id": local_artist_id},
        "tracks": tracks,
        "missing": sum(1 for t in tracks if not t["in_library"]),
    }
