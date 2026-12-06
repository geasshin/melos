"""Radio routes. OWNER: lot « radio ».

GET /api/radio?track_id=N&exclude=1,2,3&limit=20
    → {"seed": Track, "tracks": [Track], "source": "deezer"|"library"}   (radio.tracks_for)
    `exclude` is the list the client already played, `limit` caps the answer (20 by default).
"""
from __future__ import annotations

from .. import radio
from ..http import HttpError, route

MAX_EXCLUDE = 200


def _exclude(raw: str | None) -> list[int]:
    """Comma-separated ids; blanks, junk, repeats and non-positive values are dropped."""
    ids: list[int] = []
    for token in (raw or "").split(","):
        token = token.strip()
        if not token:
            continue
        try:
            value = int(token)
        except ValueError:
            continue
        if value > 0 and value not in ids:
            ids.append(value)
        if len(ids) >= MAX_EXCLUDE:
            break
    return ids


@route("GET", "/api/radio")
def for_track(req):
    track_id = req.q("track_id", cast=int)
    if track_id is None:
        raise HttpError(400, "Paramètre track_id manquant.", "track_id_missing")
    limit = req.q("limit", radio.DEFAULT_LIMIT, int)
    return radio.tracks_for(req.app, track_id, limit=limit, exclude=_exclude(req.q("exclude")))
