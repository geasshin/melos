"""Home screen aggregate. OWNER: orchestrateur.

GET /api/home → {"mixes": [MixSummary], "recent": [Track], "added": [Track], "playlists": [Playlist],
                 "radar": {"count", "playlist_id"}, "downloads": {"active", "choice"}}
"""
from __future__ import annotations
