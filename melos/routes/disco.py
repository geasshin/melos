"""Un album Deezer, même absent de la bibliothèque : il faut pouvoir en voir la tracklist avant d'en
télécharger un seul titre."""
from ..http import HttpError, Request, Response, route


@route("GET", "/api/deezer/albums/<int:deezer_id>")
def deezer_album(req: Request) -> Response:
    app = req.app
    data = app.deezer.album(req.params["deezer_id"])
    if not data:
        raise HttpError(404, "Deezer ne connaît pas cet album.", "album_not_found")
    with app.db() as conn:
        row = conn.execute("SELECT id FROM albums WHERE deezer_id = ?", (data["id"],)).fetchone()
        present: set[int] = set()
        if row is not None:
            present = {int(r[0]) for r in conn.execute(
                "SELECT deezer_id FROM tracks WHERE album_id = ? AND deezer_id IS NOT NULL",
                (row["id"],)).fetchall() if r[0] is not None}
    tracks = []
    for track in data.get("tracks") or []:
        tracks.append({**track, "in_library": bool(row is not None and track.get("id") in present)})
    return {
        "album": {**data, "tracks": None, "in_library": row is not None,
                  "library_album_id": int(row["id"]) if row is not None else None},
        "tracks": tracks,
        "missing": sum(1 for t in tracks if not t["in_library"]),
    }
