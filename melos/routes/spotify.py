"""OWNER: lot « Spotify et réglages ».

POST /api/spotify/parse   {url}                      → spotify.fetch_playlist
POST /api/spotify/csv     text/csv body, or {csv, name}  → spotify.parse_csv
"""
from __future__ import annotations
