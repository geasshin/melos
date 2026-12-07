"""Library backup: a dated zip holding a consistent copy of the database and covers.

The archive never contains audio files: tracks live in the music folder and stay there.
`export` copies SQLite through its online backup API, so a running server can keep writing
while the copy is taken; `inspect` only reads the manifest, it restores nothing.

`verify` goes further and checks that an archive can actually be put back: manifest, database,
`PRAGMA integrity_check`, schema version, covers. `restore` puts one archive back in place
from the app: it verifies first, writes a safety archive of the current state, copies the
archived database over the live one with SQLite's backup API then migrates it, and puts the
archive's covers back. An archive without a manifest, or written in a manifest format this
version does not know, is refused.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__, db

FORMAT = "melos-backup"
MANIFEST_VERSION = 1
MANIFEST_NAME = "manifest.json"
DATABASE_NAME = "melos.db"
DEFAULT_KEEP = 5
MAX_MANIFEST_BYTES = 1_000_000


class BackupError(Exception):
    """A refusal carrying a French message ready to show the user.

    `status` and `code` let the HTTP route answer with the right status (404 unknown archive,
    400 refused archive, 409 download running) without guessing from the message.
    """

    def __init__(self, message: str, status: int = 400, code: str = "backup_invalid"):
        super().__init__(message)
        self.status = status
        self.code = code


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


# ---------------------------------------------------------------- verification

def verify(archive: str | Path) -> dict[str, Any]:
    """Check that an archive can be restored, and describe what it holds.

    Refuses, with a French BackupError: a missing manifest or an unknown manifest format, a
    database absent from the zip, a database whose `PRAGMA integrity_check` is not "ok", a
    database written by a newer Melos (its `user_version` above `db.SCHEMA_VERSION`), and
    covers announced by the manifest but missing from the zip. Returns
    {created_at, version, tracks, albums, playlists}; `version` is the Melos that wrote it.
    """
    path = Path(archive).expanduser()
    manifest = inspect(path)
    if manifest["database"] != DATABASE_NAME:
        raise BackupError("Le manifeste de cette archive annonce une base inconnue.")
    try:
        with zipfile.ZipFile(path) as archive_file:
            announced = manifest.get("covers")
            present = sum(1 for name in archive_file.namelist()
                          if name.startswith("covers/") and not name.endswith("/"))
            if isinstance(announced, int) and present < announced:
                raise BackupError("Des pochettes annoncées par le manifeste manquent dans cette archive.")
            # Un chemin de pochette refusé au moment d’écrire les pochettes arriverait trop tard :
            # la base serait déjà remplacée. Il se refuse ici, avant toute écriture.
            for name in archive_file.namelist():
                if name.startswith("covers/") and not name.endswith("/"):
                    _cover_relative(name)
            with tempfile.TemporaryDirectory(prefix="melos-verify-") as folder:
                database = _extract_database(archive_file, Path(folder))
                tracks, albums, playlists = _archived_counts(database)
    except zipfile.BadZipFile as exc:
        raise BackupError("Ce fichier n’est pas une archive zip lisible.") from exc
    except OSError as exc:
        raise BackupError("Cette archive ne peut pas être lue.") from exc
    return {"created_at": manifest["created_at"], "version": manifest.get("app_version") or "",
            "tracks": tracks, "albums": albums, "playlists": playlists}


def _extract_database(archive: zipfile.ZipFile, folder: Path) -> Path:
    """Write the archived database into `folder`, byte for byte."""
    target = folder / DATABASE_NAME
    with archive.open(DATABASE_NAME) as source, open(target, "wb") as destination:
        shutil.copyfileobj(source, destination)
    return target


def _archived_counts(database: Path) -> tuple[int, int, int]:
    """Check an extracted database and count what a restore would bring back."""
    try:
        with closing(sqlite3.connect(str(database))) as conn:
            check = conn.execute("PRAGMA integrity_check").fetchone()[0]
            if check != "ok":
                raise BackupError("La base de cette archive est abîmée : restauration refusée.")
            version = int(conn.execute("PRAGMA user_version").fetchone()[0])
            if version > db.SCHEMA_VERSION:
                raise BackupError("Cette sauvegarde vient d’une version plus récente de Melos. "
                                  "Mets Melos à jour avant de la restaurer.")
            tracks = int(conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0])
            albums = int(conn.execute("SELECT COUNT(*) FROM albums").fetchone()[0])
            playlists = int(conn.execute("SELECT COUNT(*) FROM playlists").fetchone()[0])
    except sqlite3.Error as exc:
        raise BackupError("La base de cette archive est abîmée : restauration refusée.") from exc
    return tracks, albums, playlists


# ---------------------------------------------------------------- restore

def restore(app, name: str) -> dict[str, Any]:
    """Put the library back to the state of one archive.

    verify first; refuse while a download runs; write a safety archive of the current state
    before touching anything; copy the archived database over the live one with SQLite's
    backup API, migrate it with `db.init`, then put the archive's covers back. Covers with the
    same name are overwritten, the others stay. Returns {restored, safety}, `safety` being the
    archive taken just before.
    """
    path = _archive_path(app, name)
    summary = verify(path)
    if _download_in_progress(app):
        raise BackupError("Un téléchargement est en cours : attends qu’il finisse avant de restaurer.",
                          status=409, code="download_in_progress")
    safety = export(app)
    with zipfile.ZipFile(path) as archive_file, \
            tempfile.TemporaryDirectory(prefix="melos-restore-") as folder:
        database = _extract_database(archive_file, Path(folder))
        _replace_database(app, database)
        db.init(app.config.db_path)
        _restore_covers(app, archive_file)
    return {"restored": summary, "safety": safety.name}


def _archive_path(app, name: str) -> Path:
    """The archive called `name` inside <data_dir>/backups, never outside it."""
    raw = str(name or "").strip()
    if not raw:
        raise BackupError("Nom de sauvegarde manquant.", status=422, code="name_missing")
    candidate = Path(raw)
    folder = backups_dir(app).resolve()
    path = (folder / candidate).resolve()
    if candidate.is_absolute() or ".." in candidate.parts or path.parent != folder:
        raise BackupError("Nom de sauvegarde invalide.", status=400, code="backup_name_invalid")
    if not path.is_file():
        raise BackupError("Sauvegarde introuvable : ce fichier n’existe pas.", status=404,
                          code="backup_not_found")
    return path


def _download_in_progress(app) -> bool:
    """True while the queue holds a job the downloader may still write with."""
    from . import dlqueue
    marks = ", ".join("?" for _ in dlqueue.ACTIVE)
    try:
        with app.db() as conn:
            row = conn.execute(f"SELECT 1 FROM downloads WHERE status IN ({marks}) LIMIT 1",
                               dlqueue.ACTIVE).fetchone()
    except sqlite3.Error:
        return False  # a database too old to have a queue cannot hold a running download
    return row is not None


def _replace_database(app, source: Path) -> None:
    """Copy an archived database over the live one, then let SQLite flush its WAL."""
    target = Path(app.config.db_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with db.connect(target) as conn:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    with closing(sqlite3.connect(str(source))) as origin, closing(sqlite3.connect(str(target))) as live:
        origin.backup(live)


def _cover_relative(name: str) -> Path:
    """Le chemin d’une pochette sous `covers/`, ou un refus s’il sortirait du dossier des pochettes."""
    relative = Path(name[len("covers/"):])
    if relative.is_absolute() or not relative.parts or ".." in relative.parts:
        raise BackupError("Cette archive contient un chemin de pochette invalide : "
                          "restauration refusée.")
    return relative


def _restore_covers(app, archive: zipfile.ZipFile) -> None:
    """Write the archive's covers back, overwriting homonyms and keeping the others."""
    root = Path(app.config.covers_dir)
    root.mkdir(parents=True, exist_ok=True)
    for info in archive.infolist():
        name = info.filename
        if not name.startswith("covers/") or name.endswith("/") or info.is_dir():
            continue
        target = root / _cover_relative(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(info) as source, open(target, "wb") as destination:
            shutil.copyfileobj(source, destination)

