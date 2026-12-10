"""Home screen aggregate: one request for the first screen. OWNER: orchestrateur.

GET /api/home → {"track_count", "mixes": [MixSummary], "recent": [ResumeEntry], "albums": [RecentAlbum],
                 "added": [Track], "playlists": [Playlist], "radar": {"count", "playlist_id", "tracks"},
                 "downloads": {"active", "choice"}}
`recent` is the « Reprendre » feed (melos/recent.py): titles, albums, user playlists and personal
mixes, newest first, one card each. `albums` holds the albums listened to lately. `added` holds the
latest liked tracks (the library), never a passing listen; no screen shows it since the home page of
10 December 2026, the key stays for the contract.
"""
from __future__ import annotations

import logging

from .. import db, playlists
from ..dlqueue import ACTIVE
from ..http import route
from ..models import get_tracks, query_tracks
from ..recent import recent_albums, resume_entries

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
        recent = resume_entries(conn, music_dir, contexts_only=True)
        albums = recent_albums(conn)
        # La Bibliothèque est la liste des titres aimés (D4) : une écoute de passage ou une sortie du
        # Radar non aimée n'y entre pas.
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
        "albums": albums,
        "added": added,
        "playlists": user_playlists,
        "radar": {"playlist_id": radar_id, "count": len(radar_ids), "tracks": radar_tracks},
        "downloads": {"active": active, "choice": choice},
    }
