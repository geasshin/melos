"""Home screen aggregate: one request for the first screen. OWNER: orchestrateur.

GET /api/home → {"track_count", "mixes": [MixSummary], "recent": [Track], "added": [Track], "playlists": [Playlist],
                 "radar": {"count", "playlist_id", "tracks"}, "downloads": {"active", "choice"}}
`added` holds the latest liked tracks (the library), never a passing listen.
"""
from __future__ import annotations

import logging

from .. import db, playlists
from ..dlqueue import ACTIVE
from ..http import route
from ..models import get_tracks, query_tracks

log = logging.getLogger("melos.home")


@route("GET", "/api/home")
def home(req):
    app = req.app
    music_dir = app.music_dir()
    try:
        from .. import mixes
        mix_items = (mixes.list_mixes(app) or {}).get("items", [])
    except Exception as exc:  # mixes must never break the first screen
        log.warning("mixes unavailable on home (%s): %s", type(exc).__name__, exc)
        mix_items = []
    with app.db() as conn:
        track_count = conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
        recent_ids = [r[0] for r in conn.execute(
            "SELECT track_id FROM plays WHERE track_id IS NOT NULL GROUP BY track_id ORDER BY MAX(played_at) DESC LIMIT 8").fetchall()]
        recent = get_tracks(conn, recent_ids, music_dir)
        # « Ajouts récents » mène à la Bibliothèque, qui est la liste des titres aimés (D4) : une
        # écoute de passage ou une sortie du Radar non aimée n'y entre pas.
        added = query_tracks(conn, where="t.liked = 1", order="t.added_at DESC, t.id DESC", limit=12,
                             music_dir=music_dir)
        user_playlists = [p for p in playlists.list_playlists(conn) if p["kind"] == "user"][:12]
        radar_id = db.radar_playlist_id(conn)
        radar_ids = playlists.track_ids(conn, radar_id)
        radar_tracks = get_tracks(conn, list(reversed(radar_ids))[:10], music_dir)
        active = conn.execute(
            f"SELECT COUNT(*) FROM downloads WHERE status IN ({', '.join('?' for _ in ACTIVE)})", ACTIVE).fetchone()[0]
        choice = conn.execute("SELECT COUNT(*) FROM downloads WHERE status = 'choice'").fetchone()[0]
    return {
        "track_count": track_count,
        "mixes": mix_items,
        "recent": recent,
        "added": added,
        "playlists": user_playlists,
        "radar": {"playlist_id": radar_id, "count": len(radar_ids), "tracks": radar_tracks},
        "downloads": {"active": active, "choice": choice},
    }
