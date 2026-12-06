"""Library health: track rows whose file vanished, audio files without a row.

Nothing here deletes, moves or renames a file. `forget_missing` removes database
rows only, and only for tracks whose file is already gone, so the file deletion
guard (`models.can_delete_file`) keeps governing every file operation.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from . import audio, models
from .http import HttpError

MISSING_SELECT = """
SELECT t.id, t.title, ar.name AS artist, al.title AS album, t.path, t.added_at, t.size
FROM tracks t
JOIN artists ar ON ar.id = t.artist_id
LEFT JOIN albums al ON al.id = t.album_id
ORDER BY ar.name COLLATE NOCASE, al.title COLLATE NOCASE, t.track_no, t.title
"""


def _file_present(path: Any) -> bool:
    """True only when `path` is still a regular file (a directory is not a track)."""
    if not path:
        return False
    try:
        return os.path.isfile(path)
    except (OSError, ValueError):
        return False


def _missing_json(r) -> dict[str, Any]:
    return {
        "id": r["id"],
        "title": r["title"],
        "artist": r["artist"],
        "album": r["album"],
        "path": r["path"],
        "added_at": r["added_at"],
        "size": r["size"],
    }


def missing_files(app, limit: int | None = None) -> list[dict[str, Any]]:
    """Tracks whose path no longer points at a file, in artist/album/track order.

    The database is read once and closed before the disk is probed, so a slow or
    unplugged drive never holds a SQLite connection.
    """
    with app.db() as conn:
        rows = conn.execute(MISSING_SELECT).fetchall()
    found: list[dict[str, Any]] = []
    for r in rows:
        if limit is not None and len(found) >= limit:
            break
        if _file_present(r["path"]):
            continue
        found.append(_missing_json(r))
    return found


def _known_paths(app) -> set[str]:
    """Every path the library knows, plus its resolved form (symlinked roots)."""
    with app.db() as conn:
        rows = conn.execute("SELECT path FROM tracks").fetchall()
    known: set[str] = set()
    for r in rows:
        path = r["path"]
        if not path:
            continue
        known.add(os.path.normpath(path))
        try:
            known.add(os.path.normpath(os.path.realpath(path)))
        except (OSError, ValueError):
            continue
    return known


def orphan_files(app, root: str | os.PathLike | None = None) -> list[dict[str, Any]]:
    """Playable audio files under `root` (default: the music folder) with no track row.

    Hidden entries and formats iOS cannot play are ignored, matching the import
    rules. A missing root (unplugged disk) simply yields an empty list.
    """
    folder = Path(root).expanduser() if root is not None else app.music_dir()
    if not folder.is_dir():
        return []
    known = _known_paths(app)
    orphans: list[dict[str, Any]] = []
    for current, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(files):
            if name.startswith("."):
                continue
            if os.path.splitext(name)[1].lower() not in audio.PLAYABLE_EXTS:
                continue
            path = Path(current) / name
            try:
                resolved = os.path.normpath(os.path.realpath(path))
            except (OSError, ValueError):
                continue
            if os.path.normpath(str(path)) in known or resolved in known:
                continue
            try:
                st = path.stat()
            except OSError:
                continue
            orphans.append({"path": str(path), "name": name, "size": st.st_size, "mtime": st.st_mtime})
    return orphans


def report(app) -> dict[str, Any]:
    """Both lists and their counts, ready for GET /api/health/files."""
    missing = missing_files(app)
    orphans = orphan_files(app)
    return {
        "missing": missing,
        "orphans": orphans,
        "counts": {"missing": len(missing), "orphans": len(orphans)},
    }


def _clean_ids(values: Any) -> list[int]:
    """Deduplicated integer ids, in order; anything unusable is skipped silently."""
    if not isinstance(values, list):
        raise HttpError(422, "Indique les morceaux à oublier (track_ids).", "invalid_track_ids")
    ids: list[int] = []
    seen: set[int] = set()
    for value in values:
        if isinstance(value, bool):
            continue
        try:
            track_id = int(value)
        except (TypeError, ValueError):
            continue
        if track_id not in seen:
            seen.add(track_id)
            ids.append(track_id)
    return ids


def forget_missing(app, track_ids: Any) -> dict[str, Any]:
    """Drop the rows of the requested tracks that are missing on disk, and only those.

    A track whose file still exists is kept even when its id is requested: forgetting
    is an explanation for a vanished file, not a backdoor around deletion. Unknown,
    duplicate or malformed ids are ignored without an error. No file is touched.
    """
    ids = _clean_ids(track_ids)
    music_dir = app.music_dir()
    forgotten: list[int] = []
    ignored: list[int] = []
    with app.db() as conn:
        for track_id in ids:
            r = conn.execute("SELECT id, path FROM tracks WHERE id = ?", (track_id,)).fetchone()
            if r is None or _file_present(r["path"]):
                ignored.append(track_id)
                continue
            # delete_file=False: the shared deletion path runs, its file guard
            # (models.can_delete_file) is never bypassed, and no file is touched.
            models.delete_track(conn, track_id, music_dir, delete_file=False)
            forgotten.append(track_id)
    return {
        "forgotten": forgotten,
        "ignored": ignored,
        "counts": {"forgotten": len(forgotten), "ignored": len(ignored)},
    }
