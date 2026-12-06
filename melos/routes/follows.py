"""OWNER: lot « mix et suivi ».

GET    /api/follows                      → follows.list_follows
POST   /api/follows   {artist_id} | {name} | {deezer_id}   → {"follow": Follow}
DELETE /api/follows/<id>                 → {"ok": true}
GET    /api/radar                        → follows.radar_view
POST   /api/radar/check                  → {"job": state}   (follows.start_check)
POST   /api/radar/retention              → follows.apply_retention
GET    /api/artists/<id>/discography     → follows.discography
"""
from __future__ import annotations
