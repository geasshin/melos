"""Library backup: a dated zip holding a consistent copy of the database and covers.

The archive never contains audio files: tracks live in the music folder and stay there.
`export` copies SQLite through its online backup API, so a running server can keep writing
while the copy is taken; `inspect` only reads the manifest, it restores nothing.

Restoring is deliberately manual, outside the app: stop Melos, then replace `melos.db` and
`covers/` with the archive's contents. An archive without a manifest, or written in a
manifest format this version does not know, is refused.
"""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__

FORMAT = "melos-backup"
MANIFEST_VERSION = 1
MANIFEST_NAME = "manifest.json"
DATABASE_NAME = "melos.db"
DEFAULT_KEEP = 5
MAX_MANIFEST_BYTES = 1_000_000


class BackupError(Exception):
    """A refusal carrying a French message ready to show the user."""


def backups_dir(app) -> Path:
    return Path(app.config.data_dir) / "backups"


# ---------------------------------------------------------------- export

def export(app) -> Path:
    """Write one dated archive into <data_dir>/backups and return its path.

    The database is copied with the SQLite online backup API, then checked before it goes
    into the zip: a half-copied or corrupted database never leaves the machine as a backup.
    """
    folder = backups_dir(app)
    folder.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc)
    created_at = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    stamp = now.strftime("%Y%m%d-%H%M%S")

    temp_db: Path | None = None
    temp_zip: Path | None = None
    target: Path | None = None
    try:
        temp_db = _temp_file(folder, ".db")
        temp_zip = _temp_file(folder, ".zip.part")
        _copy_database(app, temp_db)
        tracks, schema_version = _database_summary(temp_db)
        covers = _cover_files(app)
        manifest = {
            "format": FORMAT,
            "format_version": MANIFEST_VERSION,
            "app_version": __version__,
            "created_at": created_at,
            "tracks": tracks,
            "covers": len(covers),
            "database": DATABASE_NAME,
            "schema_version": schema_version,
        }
        with zipfile.ZipFile(temp_zip, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(temp_db, DATABASE_NAME)
            for source, name in covers:
                archive.write(source, name)
            archive.writestr(MANIFEST_NAME, json.dumps(manifest, ensure_ascii=False, indent=2))
        target = _reserve(folder, stamp)
        os.replace(temp_zip, target)
    except BaseException:
        if target is not None:
            target.unlink(missing_ok=True)
        raise
    finally:
        for leftover in (temp_zip, temp_db):
            if leftover is not None:
                leftover.unlink(missing_ok=True)
    assert target is not None
    return target


def _copy_database(app, target: Path) -> None:
    """Copy the live database with SQLite's online backup API (WAL included, writers allowed)."""
    with app.db() as source, closing(sqlite3.connect(str(target))) as destination:
        source.backup(destination)


def _database_summary(path: Path) -> tuple[int, int]:
    """Check the copy and read what the manifest needs: track count and schema version."""
    with closing(sqlite3.connect(str(path))) as conn:
        check = conn.execute("PRAGMA quick_check").fetchone()[0]
        if check != "ok":
            raise BackupError("La copie de la base est abîmée : sauvegarde annulée.")
        tracks = int(conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0])
        schema_version = int(conn.execute("PRAGMA user_version").fetchone()[0])
    return tracks, schema_version


def _cover_files(app) -> list[tuple[Path, str]]:
    root = Path(app.config.covers_dir)
    if not root.is_dir():
        return []
    files: list[tuple[Path, str]] = []
    for path in sorted(root.rglob("*")):
        if path.is_file() and not path.name.startswith("."):
            files.append((path, f"covers/{path.relative_to(root).as_posix()}"))
    return files


def _temp_file(folder: Path, suffix: str) -> Path:
    """An empty hidden file with a unique name, so concurrent exports never collide."""
    handle, name = tempfile.mkstemp(prefix=".melos-", suffix=suffix, dir=str(folder))
    os.close(handle)
    return Path(name)


def _reserve(folder: Path, stamp: str) -> Path:
    """Claim an unused name atomically; two exports in the same second get distinct archives."""
    for index in range(1, 1000):
        name = f"melos-{stamp}.zip" if index == 1 else f"melos-{stamp}-{index:02d}.zip"
        path = folder / name
        try:
            handle = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            continue
        os.close(handle)
        return path
    raise BackupError("Trop de sauvegardes dans la même seconde : réessayez dans un instant.")


# ---------------------------------------------------------------- retention

def prune(app, keep: int = DEFAULT_KEEP) -> list[Path]:
    """Keep the `keep` newest archives in <data_dir>/backups and return the removed ones."""
    if keep < 1:
        raise ValueError("keep must be at least 1")
    removed: list[Path] = []
    for path in _archives(app)[keep:]:
        path.unlink()
        removed.append(path)
    return removed


def _archives(app) -> list[Path]:
    """Archives written by Melos, newest first."""
    folder = backups_dir(app)
    if not folder.is_dir():
        return []
    found = [path for path in folder.glob("melos-*.zip") if path.is_file()]
    found.sort(key=lambda path: (path.stat().st_mtime_ns, path.name), reverse=True)
    return found


def listing(app) -> list[dict[str, Any]]:
    """Archives present on disk, newest first, as {archive, size, created_at}."""
    items: list[dict[str, Any]] = []
    for path in _archives(app):
        try:
            created_at = inspect(path)["created_at"]
        except BackupError:
            created_at = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ")
        items.append({"archive": str(path), "size": path.stat().st_size, "created_at": created_at})
    return items


# ---------------------------------------------------------------- inspection

def inspect(archive: str | Path) -> dict[str, Any]:
    """Read and validate an archive's manifest without restoring anything."""
    path = Path(archive).expanduser()
    if not path.is_file():
        raise BackupError("Archive introuvable : ce fichier n’existe pas.")
    try:
        with zipfile.ZipFile(path) as zf:
            manifest = _read_manifest(zf)
            try:
                zf.getinfo(manifest["database"])
            except KeyError as exc:
                raise BackupError("Le manifeste annonce une base absente de l’archive.") from exc
    except zipfile.BadZipFile as exc:
        raise BackupError("Ce fichier n’est pas une archive zip lisible.") from exc
    except OSError as exc:
        raise BackupError("Cette archive ne peut pas être lue.") from exc
    return manifest


def _read_manifest(zf: zipfile.ZipFile) -> dict[str, Any]:
    try:
        info = zf.getinfo(MANIFEST_NAME)
    except KeyError as exc:
        raise BackupError(
            "Cette archive ne contient pas de manifeste Melos : elle n’a pas été produite par Melos."
        ) from exc
    with zf.open(info) as handle:
        raw = handle.read(MAX_MANIFEST_BYTES + 1)
    if len(raw) > MAX_MANIFEST_BYTES:
        raise BackupError("Le manifeste de cette archive est trop volumineux pour être lu.")
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise BackupError("Le manifeste de cette archive est illisible.") from exc
    return _validate_manifest(data)


def _validate_manifest(data: Any) -> dict[str, Any]:
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise BackupError("Cette archive n’est pas une sauvegarde Melos.")
    version = data.get("format_version")
    if not isinstance(version, int) or version != MANIFEST_VERSION:
        raise BackupError(
            f"Le format de cette archive ({version}) n’est pas reconnu ; "
            f"cette version de Melos lit le format {MANIFEST_VERSION}.")
    if (not isinstance(data.get("created_at"), str) or not isinstance(data.get("tracks"), int)
            or not isinstance(data.get("database"), str) or not data["database"]):
        raise BackupError("Le manifeste de cette archive est incomplet.")
    return data
