"""OWNER: lot « Spotify et réglages ».

GET   /api/settings                      → settings.get_settings
PATCH /api/settings   {music_dir?, radar_days?, spotify_client_id?, spotify_client_secret?}
POST  /api/settings/ytdlp/update         → {"job": state}
POST  /api/settings/restart              → {"ok": true}, then the server re-execs itself
"""
from __future__ import annotations
