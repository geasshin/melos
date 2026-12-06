"""OWNER: lot « bibliothèque ».

GET    /api/tracks?sort=&order=&q=&limit=&offset=   → library.list_tracks
GET    /api/tracks/<id>                             → {"track": Track}
DELETE /api/tracks/<id>?delete_file=0|1             → library.remove_track
POST   /api/tracks/<id>/like   {liked: bool}        → library.set_like
GET    /api/albums?sort=                            → library.list_albums
GET    /api/albums/<id>                             → library.album_detail
GET    /api/artists?sort=                           → library.list_artists
GET    /api/artists/<id>                            → library.artist_detail
GET    /api/liked                                   → library.liked_tracks
POST   /api/library/import    {path}                → {"job": state}
GET    /api/library/import                          → {"job": state | None}
GET    /api/fs?path=                                → library.fs_list
GET    /api/search/local?q=                         → library.local_search
"""
from __future__ import annotations
