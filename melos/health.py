"""Library health: track rows whose file vanished, audio files without a row, and relinking.

Nothing here deletes, moves or renames a file. `forget_missing` removes database
rows only, and only for tracks whose file is already gone, so the file deletion
guard (`models.can_delete_file`) keeps governing every file operation.

Relinking (A6) is the counterpart of forgetting: the row keeps its id, its likes, its plays and
its playlists, and only `path`, `size`, `mtime` and `managed` change to follow the file that
moved. The file itself is never opened for writing.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from . import audio, library, models, tags
from .http import HttpError

log = logging.getLogger("melos.health")

# Une durée lue à plus de cinq secondes de celle de la fiche n'est pas le même morceau.
RELINK_TOLERANCE = 5.0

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


# ---------------------------------------------------------------- relink (A6)

def _clean_relink_path(value: Any, message: str) -> str:
    """Chemin fourni par le client, développé et normalisé ; un vide est un 422."""
    if not isinstance(value, (str, os.PathLike)) or not str(value).strip():
        raise HttpError(422, message, "path_invalid")
    return os.path.normpath(os.path.expanduser(str(value)))


def _linkable_file(path: str) -> str:
    """Vérifie qu’un chemin est un fichier audio lisible ; rend son chemin réel."""
    if not os.path.exists(path):
        raise HttpError(422, f"Fichier introuvable : {path}.", "path_invalid")
    if not os.path.isfile(path):
        raise HttpError(422, "Ce n’est pas un fichier.", "path_invalid")
    if os.path.splitext(path)[1].lower() not in audio.PLAYABLE_EXTS:
        raise HttpError(422, "Format non pris en charge.", "format_unsupported")
    real = library._real_path(path)
    if real is None:
        raise HttpError(422, f"Fichier introuvable : {path}.", "path_invalid")
    return real


def _path_owners(app, exclude_id: int) -> tuple[dict[str, int], dict[str, int]]:
    """Chemins déjà pris par un autre titre : (normalisés, réels) vers leur identifiant."""
    with app.db() as conn:
        rows = conn.execute("SELECT id, path FROM tracks WHERE id <> ?",
                            (int(exclude_id),)).fetchall()
    norms: dict[str, int] = {}
    reals: dict[str, int] = {}
    for row in rows:
        stored = row["path"]
        if not stored:
            continue
        norms.setdefault(os.path.normpath(stored), int(row["id"]))
        resolved = library._real_path(stored)
        if resolved is not None:
            reals.setdefault(resolved, int(row["id"]))
    return norms, reals


def _path_owner(app, track_id: int, path: str, real: str) -> int | None:
    """L’autre titre qui possède déjà ce fichier (même chemin ou même chemin réel), sinon None."""
    norms, reals = _path_owners(app, track_id)
    return norms.get(path) or reals.get(real)


def _read_duration(path: str) -> float | None:
    """Durée lue dans le fichier, ou None si ses tags sont illisibles (le fichier reste lié)."""
    try:
        value = tags.read_tags(path).get("duration")
    except (ValueError, OSError) as exc:
        log.info("relink: durée illisible pour %s : %s", path, exc)
        return None
    try:
        value = float(value) if value is not None else None
    except (TypeError, ValueError):
        return None
    return value if value and value > 0 else None


def _check_duration(known: Any, read: float | None) -> None:
    """Une durée connue et une durée lue qui divergent de plus de 5 s : ce n’est pas le morceau."""
    if not known or not read:
        return
    try:
        known = float(known)
    except (TypeError, ValueError):
        return
    if abs(known - read) > RELINK_TOLERANCE:
        raise HttpError(422, "Ce fichier ne semble pas être le même morceau (durée différente).",
                        "duration_mismatch")


def _write_relink(conn, track_id: int, path: str, music_dir) -> None:
    """Écrit le nouveau chemin et la taille ; `managed = 0` hors du dossier musique.

    Un autre fichier (taille ou date différentes, comme pour l’import) n’a pas le niveau sonore de
    l’ancien : la mesure repart, sinon le gain resterait celui d’un fichier qui n’est plus lu.
    """
    stat = os.stat(path)
    managed_sql = "" if models.is_inside(path, music_dir) else ", managed = 0"
    existing = conn.execute("SELECT size, mtime FROM tracks WHERE id = ?", (int(track_id),)).fetchone()
    if existing is not None and models._file_changed(existing, {"size": stat.st_size,
                                                                "mtime": stat.st_mtime}):
        managed_sql += ", loudness = NULL, loudness_at = NULL"
    conn.execute(
        f"UPDATE tracks SET path = ?, size = ?, mtime = ?{managed_sql} WHERE id = ?",
        (path, stat.st_size, stat.st_mtime, int(track_id)))


def relink_track(app, track_id: int, path: Any) -> dict:
    """Relie un morceau à son fichier déplacé et rend son Track JSON ; le fichier n’est pas touché.

    Le nouveau fichier doit exister, être d’un format lisible, ne pas être déjà celui d’un autre
    titre (même règle de chemin réel que l’import) et durer à ±5 s de la durée connue quand les
    deux existent. Un fichier hors du dossier musique rend le titre non supprimable (`managed` 0),
    ce que `models.can_delete_file` refusera ensuite, exactement comme pour un import.
    """
    track_id = int(track_id)
    music_dir = app.music_dir()
    with app.db() as conn:
        row = conn.execute("SELECT id, duration FROM tracks WHERE id = ?", (track_id,)).fetchone()
        if row is None:
            raise HttpError(404, "Morceau introuvable.", "track_not_found")
        known_duration = row["duration"]

    path = _clean_relink_path(path, "Choisis le fichier à relier.")
    real = _linkable_file(path)
    owner = _path_owner(app, track_id, path, real)
    if owner is not None:
        raise HttpError(409, "Ce fichier est déjà celui d’un autre morceau.", "path_in_use")
    _check_duration(known_duration, _read_duration(path))

    with app.db() as conn:
        _write_relink(conn, track_id, path, music_dir)
        track = models.get_track(conn, track_id, music_dir)
        if track is None:  # la ligne a disparu entre la lecture et l’écriture
            raise HttpError(404, "Morceau introuvable.", "track_not_found")
    log.info("morceau %s relié à %s", track_id, path)
    return track


def relink_folder(app, from_path: Any, to_path: Any) -> dict:
    """Répare d’un coup un dossier renommé : `from` + reste du chemin devient `to` + reste.

    Seuls les titres introuvables dont le chemin commence par `from` sont essayés ; un fichier
    absent, d’une durée qui ne correspond pas ou déjà pris par un autre titre reste introuvable.
    Rend `{"relinked": n, "missing": n}`, la somme des deux étant le nombre de titres visés.
    """
    source = _clean_relink_path(from_path, "Indique le dossier renommé (from).")
    target = _clean_relink_path(to_path, "Indique le nouveau chemin du dossier (to).")
    music_dir = app.music_dir()
    with app.db() as conn:
        rows = conn.execute("SELECT id, path, duration FROM tracks").fetchall()
    missing = [dict(r) for r in rows if not _file_present(r["path"])]
    # Les chemins des titres déjà présents : un fichier ne se relie pas deux fois.
    norms = {os.path.normpath(r["path"]): int(r["id"]) for r in rows if r["path"]}
    reals: dict[str, int] = {}
    for r in rows:
        if r["path"]:
            resolved = library._real_path(r["path"])
            if resolved is not None:
                reals.setdefault(resolved, int(r["id"]))

    relinked = still_missing = 0
    for row in missing:
        track_id = int(row["id"])
        stored = os.path.normpath(row["path"])
        if stored != source and not stored.startswith(source + os.sep):
            continue
        candidate = os.path.normpath(target + stored[len(source):])
        if (not os.path.isfile(candidate)
                or os.path.splitext(candidate)[1].lower() not in audio.PLAYABLE_EXTS):
            still_missing += 1
            continue
        real = library._real_path(candidate)
        taken = norms.get(candidate) or (reals.get(real) if real else None)
        if real is None or (taken is not None and taken != track_id):
            still_missing += 1
            continue
        try:
            _check_duration(row["duration"], _read_duration(candidate))
        except HttpError:
            still_missing += 1
            continue
        try:
            with app.db() as conn:
                _write_relink(conn, track_id, candidate, music_dir)
        except OSError as exc:  # le fichier a disparu entre la vérification et l’écriture
            log.info("relink-folder: %s illisible : %s", candidate, exc)
            still_missing += 1
            continue
        norms[candidate] = track_id
        reals[real] = track_id
        relinked += 1
    if relinked:
        log.info("relink-folder : %s titres reliés de %s vers %s, %s restants",
                 relinked, source, target, still_missing)
    return {"relinked": relinked, "missing": still_missing}
