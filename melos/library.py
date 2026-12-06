"""Local library: folder import, tags, covers, queries, likes, deletion. OWNER: lot « bibliothèque ».

Contract (see docs/contrat.md § Bibliothèque):

    start_import(app, path: str) -> dict          # starts a thread, returns the job state (JobBoard 'import')
    import_folder(app, path: str, progress=None) -> dict
        Synchronous scan used by the thread and by tests. Returns
        {status, path, scanned, imported, updated, unchanged, skipped_unsupported, errors: [{path, message}]}.
        Walks recursively, ignores hidden entries, accepts audio.PLAYABLE_EXTS, counts
        audio.UNSUPPORTED_EXTS as skipped. Reads tags with tags.read_tags (fallback "Artiste - Titre"
        from the file name), cover = embedded (tags.extract_cover) else covers.find_folder_cover.
        Album grouping key: album artist (or track artist) + album title.
        A known path with the same size and mtime is "unchanged" (no tag read). A changed file is
        re-linked: resolve artist and album BEFORE the "already exists" branch.
        Imported files are never moved, renamed or modified: source='import', managed=0.

    list_tracks(app, sort='title'|'artist'|'album'|'added'|'plays', order='asc'|'desc', q=None,
                limit=None, offset=0) -> {"items": [Track], "total": int}
    list_albums(app, sort='title'|'artist'|'year'|'added') -> {"items": [Album]}
    list_artists(app, sort='name'|'tracks'|'added') -> {"items": [Artist]}
    album_detail(app, album_id) -> {"album": Album, "tracks": [Track]}       # disc, track_no, title order
    artist_detail(app, artist_id) -> {"artist": Artist, "top_tracks": [Track] (≤10, plays then likes then recent),
                                      "albums": [Album] (year desc), "singles": [Track] (no album),
                                      "track_count", "follow": Follow-like dict | None}
    liked_tracks(app) -> {"items": [Track]}                                   # liked_at desc
    set_like(app, track_id, liked: bool) -> {"track": Track, "can_delete_file": bool}
        like: liked=1, liked_at=now. unlike: liked=0, liked_at KEPT (last positive signal, used by
        radar retention); can_delete_file tells the client to propose deletion.
    remove_track(app, track_id, delete_file: bool) -> {"deleted", "file_deleted"}  (models.delete_track)
    local_search(app, q) -> {"tracks": [Track] (≤20), "albums": [Album] (≤8), "artists": [Artist] (≤8),
                             "playlists": [Playlist] (≤8)}   # accent/case-insensitive via name_key
    fs_list(path: str | None) -> {"path", "parent", "home", "entries": [{"name", "path", "audio_files": int}]}
        Folder browser for the import dialog: directories only, hidden ones excluded, defaults to ~.
"""
from __future__ import annotations
