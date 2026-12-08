"""Lyrics on demand: GET /api/tracks/<id>/lyrics and GET /api/search/lyrics. OWNER: lot « paroles ».

Serves the local cache when it exists, otherwise asks LRCLIB once. The response is
{track_id, synced: [{time, text}], plain, instrumental, source, cached}; a miss is a
404 with a French message, a transport problem a 502/503.

The search reads the full-text index (schema 12) and never touches the network:
{items: [{track: Track, line, parts: [{text, match}]}]}, liked tracks only, 30 at most. A query shorter than
three characters is an empty list, not an error.
"""
from __future__ import annotations

from .. import lyrics
from ..http import HttpError, json_response, route


@route("GET", "/api/tracks/<int:track_id>/lyrics")
def track_lyrics(req):
    track_id = req.params["track_id"]
    with req.app.db() as conn:
        row = conn.execute(
            "SELECT t.id, t.title, t.artist_credit, ar.name AS artist, al.title AS album, t.duration "
            "FROM tracks t JOIN artists ar ON ar.id = t.artist_id "
            "LEFT JOIN albums al ON al.id = t.album_id WHERE t.id = ?",
            (track_id,),
        ).fetchone()
    if row is None:
        raise HttpError(404, "Morceau introuvable.", "track_not_found")
    track = dict(row)
    entry = lyrics.fetch(req.app, track, client=getattr(req.app, "lyrics_client", None))
    status = entry.get("status")
    if status == "missing":
        raise HttpError(404, "Aucune parole trouvée pour ce morceau.", "lyrics_not_found")
    if status == "unavailable":
        reason = entry.get("reason")
        if reason == "offline":
            raise HttpError(503, "Le réseau est désactivé : les paroles ne peuvent pas être récupérées.",
                            "offline")
        if reason == "rate_limited":
            raise HttpError(503, "LRCLIB limite les demandes : réessaie dans un moment.",
                            "lyrics_rate_limited")
        raise HttpError(502, "Les paroles n’ont pas pu être récupérées.", "lyrics_unavailable")
    body = {
        "track_id": track_id,
        "synced": entry.get("synced") or [],
        "plain": entry.get("plain"),
        "instrumental": bool(entry.get("instrumental")),
        "source": entry.get("source"),
        "cached": bool(entry.get("cached")),
    }
    return json_response(body, headers={"Cache-Control": "private, max-age=3600"})


@route("GET", "/api/search/lyrics")
def search_lyrics(req):
    query = (req.q("q") or "").strip()
    return {"items": lyrics.search(req.app, query)}
