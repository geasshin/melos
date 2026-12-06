"""OWNER: lot « téléchargement ».

POST   /api/downloads                 {video_id, title, artist, album, duration, thumbnail, playlist_id?}
                                      or {query} → {"download": Download}; already in library → status 'done'
POST   /api/downloads/batch           {source: 'spotify'|'album', items: [{title, artist, album, duration, isrc}],
                                       playlist_name?: str, playlist_id?: int}
                                      → {"playlist_id", "queued", "already_in_library", "download_ids"}
                                      Tracks already in the library are added to the playlist right away.
GET    /api/downloads?scope=active|recent   → {"items": [Download], "active": int, "choice": int, "errors": int}
GET    /api/downloads/<id>            → {"download": Download}
POST   /api/downloads/<id>/choose     {video_id} → resolves a 'choice' job → queued
POST   /api/downloads/<id>/retry      → error|cancelled → queued
DELETE /api/downloads/<id>            → cancels a queued/choice job, or forgets a finished one
POST   /api/downloads/clear           → forgets done/error/cancelled rows
POST   /api/albums/download           {deezer_album_id, playlist_name?} → batch of the Deezer album tracks (source 'album')
"""
from __future__ import annotations
