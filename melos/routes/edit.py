"""Track metadata route (database only: the audio file is never touched). OWNER: lot « métadonnées ».

PATCH /api/tracks/<id>  {title?, artist?, album?, year?, track_no?, disc_no?} → {"track": Track}
    422 unknown_field | no_fields | title_invalid | artist_invalid | album_invalid |
        year_invalid | track_no_invalid | disc_no_invalid
    404 track_not_found
"""
from __future__ import annotations

from .. import edit
from ..http import route


@route("PATCH", "/api/tracks/<int:track_id>")
def patch_track(req):
    return {"track": edit.update_track(req.app, req.params["track_id"], req.json())}
