"""Local library: folder import, tags, covers, queries, likes, deletion. OWNER: lot « bibliothèque ».

Contract (see docs/contrat.md § Bibliothèque):

    start_import(app, path=None, paths=None) -> dict   # starts a thread, returns the job state
        {path} is one folder OR one audio file; {paths: [...]} mixes several folders and files.
        Both forms run the same job, with the same progress shape (plus `paths`, the sources).
    import_folder(app, path: str, progress=None) -> dict      # one folder, kept for callers
    import_sources(app, sources: list[Path], progress=None) -> dict
        Synchronous scan used by the thread and by tests. Returns
        {status, path, paths, scanned, imported, updated, unchanged, skipped_unsupported, matched,
         errors: [{path, message}]}.
        A folder is walked recursively; a lone file is treated exactly like a file found in a
        folder. Hidden entries are ignored, audio.PLAYABLE_EXTS are accepted, audio.UNSUPPORTED_EXTS
        are counted as skipped. Tags come from tags.read_tags (fallback "Artiste - Titre" from the
        file name), cover = embedded (tags.extract_cover) else covers.find_folder_cover.
        Album grouping key: album artist (or track artist) + album title. No album tag, no album
        row: a loose folder imports as tracks, and the folder name never becomes an album.
        A known path with the same size and mtime is "unchanged" (no tag read). A changed file is
        re-linked: resolve artist and album BEFORE the "already exists" branch.
        Imported files are never moved, renamed or modified: source='import', managed=0.

    Album phase (J2), after the rows are written, only when app.config.network is true and only
    from the tags read by this import (an unchanged file is not re-read): the files are grouped by
    (album artist, album). A group of at least MIN_ALBUM_TRACKS tracks with one non-empty album
    title and one album artist is an album. If its album row carries no deezer_id, the catalogue is
    searched once (artist by name_key, title by name_key or by containment once edition mentions
    are dropped, and only if the candidate's tracklist is the same album or one of its editions,
    see album_title_matches). A hit writes albums.deezer_id, takes the catalogue cover
    when the album had none or only a file's one, fills a missing year, numbers the tracks that had
    no track number from the catalogue tracklist, and attaches the imported tracks to a row that
    already carries that deezer_id instead of keeping a second one (the emptied album is pruned).
    No SQLite connection is held during the network call, a network failure leaves the album as it
    was, and no audio file is ever written. `matched` counts the albums linked to the catalogue.

    adopt_files(app, paths: list[str]) -> {"added": [int], "skipped": [{path, reason}]}
        Imports exactly these files, never moving, renaming or modifying them. A missing path, an
        unsupported format, a file already in the library (same real-path rule as the folder
        import) or an unreadable file is skipped with a French reason, not an error. Each adopted
        file enters like a folder import: liked, source 'import', same tag reading.

    list_tracks(app, sort='title'|'artist'|'album'|'added'|'plays', order='asc'|'desc', q=None,
                limit=None, offset=0, artist_id=None) -> {"items": [Track], "total": int}
        A q of two characters or more goes through search_local (relevance order, sort ignored);
        a one-character q keeps the LIKE filter so a single letter stays usable. `artist_id`
        filters on the track artist and combines with sort, q, limit and offset; an unknown id
        returns an empty list, never an error.

    search_local(app, query, limit=50, offset=0) -> [Track]
        Full-text search over title, artist and album (tracks_fts, FTS5, accent- and
        case-insensitive), best match first then title order. Empty list for an empty library,
        an empty query or a query without a letter or digit.
    list_albums(app, sort='title'|'artist'|'year'|'added') -> {"items": [Album]}
    list_artists(app, sort='name'|'tracks'|'added') -> {"items": [Artist]}

    The library is the liked tracks: list_tracks, search_local, list_albums, list_artists and
    local_search only render `liked = 1` rows. An album appears when it is liked itself; an artist
    when it holds at least one liked track or when it is liked itself (even without any track,
    schema 16), and its counters count the liked tracks only. album_detail and artist_detail keep
    showing every track present, liked or not: each one carries its own `liked` flag.
    album_detail(app, album_id) -> {"album": Album, "tracks": [Track]}       # disc, track_no, title order
    artist_detail(app, artist_id) -> {"artist": Artist, "top_tracks": [Track] (≤10, plays then likes then recent),
                                      "albums": [Album] (year desc), "singles": [Track] (no album),
                                      "track_count"}
        `artist.liked` is the heart of the fiche: a liked artist is in the library and under the
        Radar (follows.set_artist_like).
        Answers 200 for an artist with no track at all (track_count 0, top_tracks []): a fiche opened
        from the catalogue exists before its first download.
    open_artist(app, deezer_id=None, name=None, picture=None) -> {"artist_id": int}
        The local artist with that deezer_id, else the one with that normalized name (completing
        deezer_id and image_url when they were missing), else a new row. No track is created.
    artist_top_tracks(app, artist_id, limit=10) -> {"items": [{title, artist, album, duration, cover,
                                                                deezer_id, in_library}]}
        Deezer's popular tracks of that artist, `in_library` = the id of the row already present.
        {"items": []} when the artist has no deezer_id or when Deezer fails.
    liked_tracks(app) -> {"items": [Track]}                                   # liked_at desc
    set_like(app, track_id, liked: bool) -> {"track": Track, "can_delete_file": bool}
        like: liked=1, liked_at=now. unlike: liked=0, liked_at KEPT (last positive signal, used by
        radar retention); can_delete_file tells the client to propose deletion.
    remove_track(app, track_id, delete_file: bool) -> {"deleted", "file_deleted"}  (models.delete_track)
    local_search(app, q) -> {"tracks": [Track] (≤20), "albums": [Album] (≤8), "artists": [Artist] (≤8),
                             "playlists": [Playlist] (≤8)}   # accent/case-insensitive via name_key
    fs_list(path: str | None) -> {"path", "parent", "home",
                                  "entries": [{"name", "path", "kind", "audio_files": int}]}
        Import browser: the folders and the playable audio files of one folder, hidden entries
        excluded, defaults to ~. `kind` is "folder" or "file"; folders come first.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import threading
from pathlib import Path
from typing import Any, Callable

from . import audio, availability, covers, credits, models, tags, trash
from .db import now_iso
from .http import HttpError
from .playlists import playlist_json

log = logging.getLogger("melos.library")

IMPORT_JOB = "import"
BATCH_SIZE = 50
MAX_ERRORS = 50
MAX_PATHS = 500
# Un album se reconnaît à ses tags : au moins trois pistes du même album, du même artiste d'album.
MIN_ALBUM_TRACKS = 3

# Mentions qui ne changent pas l'album : « (Deluxe) », « Remastered 2011 », « Édition collector ».
# name_key a déjà retiré accents et ponctuation, la comparaison porte donc sur ces mots-là.
_EDITION_WORDS = re.compile(
    r"\b(?:deluxe|remaster|remastered|remasterise|remasterisee|remasterises|remasterisees|edition|"
    r"expanded|anniversary|collector|collectors|special|limited|bonus|reissue|reedition|explicit|"
    r"version|mono|stereo|remix)\b"
)

# "01 - ", "02. ", "3 " at the start of a file name.
_TRACK_NO_RE = re.compile(r"^\s*\d{1,3}(?:\s*[-._)\]]+\s*|\s+)")
# "feat.", "ft.", "featuring" and ";" separate the main artist. Never "&" or ",".
_FEAT_RE = re.compile(r"\s*;\s*|\s+(?:feat\.?|ft\.?|featuring)\s*", re.IGNORECASE)


# ---------------------------------------------------------------- import

def _validated_folder(path: Any) -> Path:
    if not isinstance(path, (str, os.PathLike)) or not str(path).strip():
        raise HttpError(422, "Choisis un dossier à importer.", "path_invalid")
    folder = Path(os.path.expanduser(str(path)))
    if not folder.is_dir():
        raise HttpError(422, f"Dossier introuvable : {path}.", "path_invalid")
    return folder


def _validated_source(raw: Any) -> Path:
    """Un dossier, ou un fichier audio seul : les deux entrent par le même import.

    Un dossier peut contenir un Opus, compté « format non lu » ; un fichier choisi tout seul n'a
    pas de sens s'il ne se lit pas, il est donc refusé avant tout travail avec son nom.
    """
    if not isinstance(raw, (str, os.PathLike)) or not str(raw).strip():
        raise HttpError(422, "Choisis un dossier ou des fichiers à importer.", "path_invalid")
    target = Path(os.path.expanduser(str(raw)))
    if target.is_dir():
        return target
    if target.is_file():
        ext = target.suffix.lower()
        if ext in audio.PLAYABLE_EXTS:
            return target
        if ext in audio.UNSUPPORTED_EXTS:
            raise HttpError(422, f"Format non pris en charge : {target.name}.", "path_invalid")
        raise HttpError(422, f"Ce n’est pas un fichier audio : {target.name}.", "path_invalid")
    raise HttpError(422, f"Chemin introuvable : {raw}.", "path_invalid")


def _validated_sources(path: Any, paths: Any) -> list[Path]:
    """Les sources d'un import : `path` (dossier ou fichier) ou `paths` (plusieurs, mêlés)."""
    if paths is not None:
        if not isinstance(paths, list) or not paths:
            raise HttpError(422, "Choisis un dossier ou des fichiers à importer.", "path_invalid")
        raws = paths[:MAX_PATHS]
    elif path is not None:
        raws = [path]
    else:
        raise HttpError(422, "Choisis un dossier ou des fichiers à importer.", "path_invalid")
    sources: list[Path] = []
    seen: set[str] = set()
    for raw in raws:
        source = _validated_source(raw)
        key = _real_path(source) or str(source)
        if key in seen:  # le même dossier et un de ses fichiers, ou un lien symbolique
            continue
        seen.add(key)
        sources.append(source)
    return sources


def _sources_label(sources: list[Path]) -> str:
    """Ce que le job affiche quand il porte plusieurs sources : la première, et combien d'autres."""
    if len(sources) == 1:
        return str(sources[0])
    others = len(sources) - 1
    return f"{sources[0]} et {others} autre" + ("s" if others > 1 else "")


def _walk_audio(folder: Path) -> tuple[list[Path], int]:
    """Supported audio files (recursive) and how many unsupported ones were skipped."""
    supported: list[Path] = []
    unsupported = 0
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(files):
            if name.startswith("."):
                continue
            ext = os.path.splitext(name)[1].lower()
            if ext in audio.PLAYABLE_EXTS:
                supported.append(Path(root) / name)
            elif ext in audio.UNSUPPORTED_EXTS:
                unsupported += 1
    return supported, unsupported


def _known_tracks(app) -> dict[str, tuple[Any, Any]]:
    with app.db() as conn:
        return {r["path"]: (r["size"], r["mtime"]) for r in conn.execute("SELECT path, size, mtime FROM tracks")}


def _real_path(path: str | os.PathLike | None) -> str | None:
    """Chemin réel d'un fichier : les liens symboliques sont résolus, le reste est normalisé."""
    if not path:
        return None
    try:
        return os.path.normpath(os.path.realpath(str(path)))
    except (OSError, ValueError):
        return None


def _known_real_paths(known: dict[str, tuple[Any, Any]]) -> dict[str, str]:
    """realpath -> chemin stocké, pour reconnaître le même fichier atteint par un autre chemin.

    Un fichier importé ne se déplace ni ne se renomme : deux entrées de dossier qui se recoupent
    par un lien symbolique désignent le même fichier sur le disque, et ne doivent pas produire
    deux lignes. Le chemin stocké reste celui de la première rencontre.
    """
    real: dict[str, str] = {}
    for path in known:
        resolved = _real_path(path)
        if resolved is not None and resolved not in real:
            real[resolved] = path
    return real


def _filename_parts(stem: str) -> tuple[str | None, str]:
    """('Artiste', 'Titre') for "01 Artiste - Titre.ext", (None, name) otherwise."""
    name = _TRACK_NO_RE.sub("", stem, count=1).strip() or stem.strip()
    if " - " in name:
        left, right = name.split(" - ", 1)
        left, right = left.strip(), right.strip()
        if left and right:
            return left, right
    return None, name


def _main_artist(credit: str) -> str:
    name = _FEAT_RE.split(credit, maxsplit=1)[0].strip()
    return name or models.UNKNOWN_ARTIST


def _add_error(errors: list[dict], path: Path | str, message: str) -> None:
    if len(errors) < MAX_ERRORS:
        errors.append({"path": str(path), "message": message})


def _folder_cover(app, folder: Path, cache: dict[str, str | None]) -> str | None:
    key = str(folder)
    if key not in cache:
        cover_path = covers.find_folder_cover(folder)
        name = None
        if cover_path is not None:
            try:
                name = covers.save_cover(app.config.covers_dir, cover_path.read_bytes())
            except OSError as exc:
                log.info("folder cover unreadable for %s: %s", folder, exc)
        cache[key] = name
    return cache[key]


def _read_record(app, file: Path, stat: os.stat_result, cover_cache: dict[str, str | None]) -> dict:
    """Read the tags and the cover of one file; no SQLite connection is open here."""
    data = tags.read_tags(file)
    file_artist, file_title = _filename_parts(file.stem)
    title = (data.get("title") or "").strip() or file_title or file.stem
    credit = (data.get("artist") or "").strip() or file_artist or models.UNKNOWN_ARTIST
    album = (data.get("album") or "").strip() or None
    album_artist = (data.get("album_artist") or "").strip() or _main_artist(credit)
    cover = None
    embedded = tags.extract_cover(file)
    if embedded:
        cover = covers.save_cover(app.config.covers_dir, embedded[0], embedded[1])
    else:
        cover = _folder_cover(app, file.parent, cover_cache)
    return {
        "title": title,
        "artist": _main_artist(credit),
        "artist_credit": credit,
        "album": album,
        "album_artist": album_artist,
        "track_no": data.get("track_no"),
        "disc_no": data.get("disc_no"),
        "year": data.get("year"),
        "duration": data.get("duration"),
        "isrc": data.get("isrc"),
        "path": str(file),
        "size": stat.st_size,
        "mtime": stat.st_mtime,
        "mime": audio.PLAYABLE_EXTS[file.suffix.lower()],
        "cover": cover,
    }


def _edited_fields(value: Any) -> set[str]:
    """Champs corrigés à la main d’une ligne `tracks.edited`, sans jamais lever sur un JSON abîmé."""
    try:
        names = json.loads(value) if value else []
    except (TypeError, ValueError):
        return set()
    return {str(name) for name in names} if isinstance(names, list) else set()


def _album_marked(conn, album_id: int | None, field: str) -> bool:
    """Vrai si au moins un titre de cet album porte `field` dans ses corrections à la main.

    Une correction d’album (titre, année), faite depuis la fiche d’un titre, vaut pour l’album
    entier : le réimport d’un autre de ses titres ne doit pas ramener le titre du fichier (V7).
    """
    if album_id is None:
        return False
    for row in conn.execute("SELECT edited FROM tracks WHERE album_id = ?", (int(album_id),)):
        if field in _edited_fields(row[0]):
            return True
    return False


def _write_batch(app, records: list[dict]) -> tuple[int, int]:
    """One short transaction for a batch of already-read records.

    Un champ marqué dans `tracks.edited` garde la valeur en base : les tags du fichier ne
    remplissent que le vide (décision V7). Un album créé par cet import entre aimé ; un album
    qui existait déjà garde son like, ou son unlike.
    """
    imported = updated = 0
    with app.db() as conn:
        for rec in records:
            existing = conn.execute(
                "SELECT id, title, artist_id, artist_credit, album_id, track_no, disc_no, year, edited "
                "FROM tracks WHERE path = ?", (rec["path"],)).fetchone()
            edited = _edited_fields(existing["edited"]) if existing is not None else set()

            if existing is not None and "artist" in edited:
                artist_id = int(existing["artist_id"])
                artist_credit = existing["artist_credit"]
            else:
                artist_id = models.upsert_artist(conn, rec["artist"])
                artist_credit = rec["artist_credit"]

            album_id = int(existing["album_id"]) if existing is not None and existing["album_id"] else None
            protected = existing is not None and (
                "album" in edited or _album_marked(conn, album_id, "album"))
            album_was_new = False
            if not protected:
                album_id = None
                if rec["album"]:
                    # Un artiste corrigé garde son album sous lui : le fichier ne le rend pas à
                    # l'artiste de ses tags.
                    album_artist_id = artist_id if "artist" in edited else models.upsert_artist(
                        conn, rec["album_artist"])
                    album_year = rec["year"]
                    if _album_marked(conn, existing["album_id"] if existing is not None else None,
                                     "year"):
                        album_year = None
                    album_was_new = conn.execute(
                        "SELECT 1 FROM albums WHERE artist_id = ? AND title_key = ?",
                        (int(album_artist_id), models.name_key(rec["album"]))).fetchone() is None
                    album_id = models.upsert_album(conn, rec["album"], album_artist_id,
                                                   album_year, rec["cover"])
            fields = {
                "title": rec["title"],
                "artist_id": artist_id,
                "artist_credit": artist_credit,
                "album_id": album_id,
                "track_no": rec["track_no"],
                "disc_no": rec["disc_no"],
                "year": rec["year"],
                "duration": rec["duration"],
                "isrc": rec["isrc"],
                "path": rec["path"],
                "size": rec["size"],
                "mtime": rec["mtime"],
                "mime": rec["mime"],
                "cover": rec["cover"],
            }
            if existing is not None:
                for field in ("title", "year", "track_no", "disc_no"):
                    if field in edited:
                        fields[field] = existing[field]
            if rec["new"]:
                fields["source"] = "import"
                fields["managed"] = 0
            _, created = models.save_track(conn, fields)
            if created:
                imported += 1
            else:
                updated += 1
            if album_id and album_was_new:
                # Importer un dossier, c'est vouloir ces albums : ceux qu'il crée entrent dans la
                # bibliothèque. Un album qui existait déjà garde son like ou son unlike (V7).
                conn.execute("UPDATE albums SET liked = 1, liked_at = COALESCE(liked_at, ?) "
                             "WHERE id = ?", (now_iso(), int(album_id)))
    return imported, updated


def _source_files(sources: list[Path]) -> tuple[list[Path], int]:
    """Les fichiers à lire, dans l'ordre, et le nombre de formats que l'iPhone ne lit pas.

    Un fichier désigné seul passe exactement par le même chemin qu'un fichier trouvé dans un
    dossier. Deux sources qui se recoupent ne sont pas écartées ici : la boucle d'import reconnaît
    le même fichier par son chemin réel et le compte « inchangé », comme avant.
    """
    files: list[Path] = []
    unsupported = 0
    for source in sources:
        if source.is_dir():
            found, skipped = _walk_audio(source)
            files.extend(found)
            unsupported += skipped
        else:
            files.append(source)
    return files, unsupported


def import_sources(app, sources: list[Path], progress: Callable[..., None] | None = None) -> dict:
    """Importe des dossiers et des fichiers en un seul travail, puis relie les albums au catalogue.

    Les tags se lisent hors de toute connexion SQLite, les lignes s'écrivent par petits lots, et la
    phase catalogue (J2) vient après l'écriture : elle ne relit aucun tag, ne touche aucun fichier,
    ne tient aucune connexion pendant le réseau, et ne tourne que si `app.config.network`.
    """
    emit = progress or (lambda **_: None)
    label = _sources_label(sources)
    shown = [str(source) for source in sources]
    files, unsupported = _source_files(sources)
    counters = {
        "scanned": len(files) + unsupported,
        "imported": 0,
        "updated": 0,
        "unchanged": 0,
        "skipped_unsupported": unsupported,
        "matched": 0,
    }
    errors: list[dict] = []
    emit(path=label, paths=shown, **counters, errors=list(errors))

    known = _known_tracks(app)
    known_real = _known_real_paths(known)
    cover_cache: dict[str, str | None] = {}
    batch: list[dict] = []
    records: list[dict] = []  # les tags lus par cet import, seuls candidats de la phase catalogue
    for file in files:
        emit(current=file.name)
        try:
            stat = file.stat()
        except OSError as exc:
            _add_error(errors, file, str(exc))
            emit(**counters, errors=list(errors))
            continue
        previous = known.get(str(file))
        if (previous is not None and previous[0] == stat.st_size and previous[1] is not None
                and abs(float(previous[1]) - stat.st_mtime) < 1e-6):
            counters["unchanged"] += 1
            emit(**counters, errors=list(errors))
            continue
        real = _real_path(file)
        if previous is None and real is not None and real in known_real:
            # Le même fichier, atteint par un autre chemin (lien symbolique) : déjà en base.
            counters["unchanged"] += 1
            emit(**counters, errors=list(errors))
            continue
        try:
            record = _read_record(app, file, stat, cover_cache)
        except (ValueError, OSError) as exc:
            _add_error(errors, file, str(exc))
            emit(**counters, errors=list(errors))
            continue
        record["new"] = previous is None
        if real is not None:
            known_real[real] = str(file)
        batch.append(record)
        records.append(record)
        if len(batch) >= BATCH_SIZE:
            imported, updated = _write_batch(app, batch)
            counters["imported"] += imported
            counters["updated"] += updated
            batch = []
            emit(**counters, errors=list(errors))
    if batch:
        imported, updated = _write_batch(app, batch)
        counters["imported"] += imported
        counters["updated"] += updated
        emit(**counters, errors=list(errors))

    if records and getattr(app.config, "network", False):
        counters["matched"] = _match_import_albums(app, records)

    with app.db() as conn:
        models.prune_orphans(conn)

    emit(current=None, path=label, paths=shown, **counters, errors=list(errors))
    return {"status": "done", "path": label, "paths": shown, **counters, "errors": errors}


def import_folder(app, path: str, progress: Callable[..., None] | None = None) -> dict:
    """Scan a folder, read tags outside SQLite, write tracks in short batches."""
    folder = _validated_folder(path)
    return import_sources(app, [folder], progress=progress)



def start_import(app, path: Any = None, paths: Any = None) -> dict:
    """Validate the sources, put the job on the board and scan in a daemon thread."""
    if app.jobs.running(IMPORT_JOB):
        raise HttpError(409, "Un import est déjà en cours.", "import_running")
    sources = _validated_sources(path, paths)
    label = _sources_label(sources)
    shown = [str(source) for source in sources]
    state = {
        "status": "running",
        "path": label,
        "paths": shown,
        "scanned": 0,
        "imported": 0,
        "updated": 0,
        "unchanged": 0,
        "skipped_unsupported": 0,
        "matched": 0,
        "errors": [],
        "current": None,
        "started_at": now_iso(),
        "finished_at": None,
    }
    app.jobs.set(IMPORT_JOB, state)

    def report(**fields: Any) -> None:
        app.jobs.update(IMPORT_JOB, **fields)

    def worker() -> None:
        try:
            result = import_sources(app, sources, progress=report)
        except Exception as exc:  # a broken import must leave the job readable, not crash the app
            log.exception("import failed for %s", label)
            current = app.jobs.get(IMPORT_JOB) or {}
            errors = list(current.get("errors") or [])
            _add_error(errors, label, str(exc))
            app.jobs.update(IMPORT_JOB, status="error", current=None, errors=errors,
                            finished_at=now_iso())
            return
        app.jobs.update(
            IMPORT_JOB,
            status="done",
            current=None,
            scanned=result["scanned"],
            imported=result["imported"],
            updated=result["updated"],
            unchanged=result["unchanged"],
            skipped_unsupported=result["skipped_unsupported"],
            matched=result["matched"],
            errors=result["errors"],
            finished_at=now_iso(),
        )

    threading.Thread(target=worker, name="melos-import", daemon=True).start()
    return app.jobs.get(IMPORT_JOB) or dict(state)


# ---------------------------------------------------------------- catalogue (J2)

def _contains_word_run(longer: str, shorter: str) -> bool:
    """Vrai si les mots de `shorter` forment une suite contiguë de ceux de `longer`."""
    if not shorter:
        return False
    haystack, needle = longer.split(), shorter.split()
    if len(needle) > len(haystack):
        return False
    return any(haystack[i:i + len(needle)] == needle for i in range(len(haystack) - len(needle) + 1))


# Une parenthèse, un crochet, ou une fin après « - », qui porte une mention d'édition : ce morceau du
# titre part en entier, année et ordinal compris (« (Remastered 2011) », « [20th Anniversary Edition] »,
# « - Deluxe Version »). Sans ça, « Discovery (Remastered 2011) » restait « discovery 2011 » et ne
# reconnaissait plus « Discovery ».
_TITLE_GROUP = re.compile(r"\([^()]*\)|\[[^\[\]]*\]|\s[-–—]\s.*$")


def _editionless_key(title: str | None) -> str:
    """Le titre normalisé, mentions d'édition retirées : « Deluxe », « Remastered 2011 », « Édition »."""
    raw = _TITLE_GROUP.sub(lambda m: " " if _EDITION_WORDS.search(models.name_key(m.group(0))) else m.group(0),
                           str(title or ""))
    return " ".join(_EDITION_WORDS.sub(" ", models.name_key(raw)).split())


def album_title_matches(wanted: str | None, found: str | None,
                        wanted_titles: list[str] | None = None,
                        found_titles: list[str] | None = None,
                        wanted_count: int | None = None,
                        found_count: int | None = None) -> bool:
    """La règle de correspondance des titres d'album, écrite une fois et testée.

    Deux titres correspondent quand leur `name_key` est identique, ou quand, mentions d'édition
    retirées de part et d'autre (Deluxe, Remastered, Édition, collector…), l'un contient l'autre mot
    pour mot. « Deux frères » reconnaît donc « Deux frères (Deluxe) » et « Deux frères (Remastered
    2011) ». La contenance demande au moins deux mots du côté contenu : un album nommé « Deux » ne
    se relie pas à « Deux frères ». Un complément qui n'est pas une mention d'édition (« Live à
    Bercy ») passe : la règle ne juge que le titre, et l'artiste doit correspondre exactement.

    Le titre ne suffit pas quand les deux listes de titres sont connues (`wanted_titles`,
    `found_titles`) : il faut encore que l'une contienne l'autre, casse, accents et ponctuation
    ignorés. Une édition avec bonus passe (l'ancienne liste est dans la nouvelle) ; « Greatest
    Hits » ne prend pas la fiche de « Greatest Hits II », dont la liste est autre. Sans liste d'un
    côté, seuls les nombres de pistes (`wanted_count`, `found_count`) restent à comparer, et deux
    éditions d'un même album n'en diffèrent que de quelques bonus (`TRACK_COUNT_TOLERANCE`).
    """
    left, right = models.name_key(wanted), models.name_key(found)
    if not left or not right:
        return False
    if left == right:
        return _tracklists_match(wanted_titles, found_titles, wanted_count, found_count)
    left, right = _editionless_key(wanted), _editionless_key(found)
    if not left or not right:
        return False
    if left == right:
        return _tracklists_match(wanted_titles, found_titles, wanted_count, found_count)
    if not (_contained_in(left, right) or _contained_in(right, left)):
        return False
    return _tracklists_match(wanted_titles, found_titles, wanted_count, found_count)


# Deux éditions d'un même album peuvent différer de quelques pistes (bonus d'une réédition).
TRACK_COUNT_TOLERANCE = 2


def _track_keys(titles: list[str] | None) -> set[str]:
    """Titres normalisés (casse, accents, ponctuation) d'une liste de titres de morceaux."""
    return {key for key in (models.name_key(title) for title in titles or ()) if key}


def _tracklists_match(wanted_titles: list[str] | None, found_titles: list[str] | None,
                      wanted_count: int | None = None, found_count: int | None = None) -> bool:
    """Les deux listes de titres sont-elles celles du même album, ou d'une de ses éditions ?

    Les deux listes connues : l'une doit contenir l'autre, sans quoi c'est un autre album qui porte
    un titre proche. Une seule liste connue : on ne compare plus que les nombres de pistes, avec la
    tolérance des éditions. Aucune liste : le titre seul décide, comme avant.
    """
    left, right = _track_keys(wanted_titles), _track_keys(found_titles)
    if left and right:
        return left <= right or right <= left
    left_count = wanted_count if wanted_count is not None else len(left)
    right_count = found_count if found_count is not None else len(right)
    if not left_count or not right_count:
        return True
    return abs(int(left_count) - int(right_count)) <= TRACK_COUNT_TOLERANCE


def _contained_in(short: str, long: str) -> bool:
    """`short` est une suite de mots de `long`, et pèse au moins deux mots pour valoir correspondance."""
    return len(short.split()) > 1 and _contains_word_run(long, short)


def _album_artist_name(row: dict) -> str:
    """Le nom d'artiste d'une ligne d'album du catalogue (chaîne, ou objet `{name}` d'un faux client)."""
    artist = row.get("artist")
    if isinstance(artist, dict):
        return str(artist.get("name") or "")
    return str(artist or "")


def _album_row_matches(artist: str | None, title: str | None, row: dict) -> bool:
    """Un résultat du catalogue ne vaut que si l'artiste et le titre correspondent."""
    if models.name_key(_album_artist_name(row)) != models.name_key(artist):
        return False
    return album_title_matches(title, row.get("title"))


def _catalogue_track_titles(data: dict) -> list[str]:
    """Les titres de la tracklist d'une fiche du catalogue, vides retirés."""
    return [str(item["title"]) for item in data.get("tracks") or []
            if isinstance(item, dict) and item.get("title")]


def _catalogue_album(client, artist: str, title: str, titles: list[str] | None = None) -> dict | None:
    """La fiche complète du catalogue pour cet album, ou None. Réseau : aucune connexion ouverte.

    `titles` sont les titres des morceaux que la bibliothèque possède pour cet album : le titre de
    l'album ne suffit pas à reconnaître le bon disque, et une fiche dont la liste de titres ne
    contient pas la nôtre (ni l'inverse) est un autre album qui porte un titre proche.
    """
    # Le catalogue ne trouve rien pour « Moby Play (Deluxe Edition) » et trouve « Play » pour
    # « Moby play » (mesuré le 8 décembre) : quand le titre porte une mention d'édition, une seconde
    # recherche part sans elle. Les réponses passent par la même règle dans les deux cas.
    queries = [f"{artist} {title}".strip()]
    bare = _editionless_key(title)
    if bare and bare != models.name_key(title):
        queries.append(f"{artist} {bare}".strip())
    for query in queries:
        try:
            rows = client.search_album(query, limit=8) or []
        except Exception as exc:
            log.info("album search failed for %s: %s", query, exc)
            return None
        found = _first_matching_album(client, artist, title, titles, rows)
        if found:
            return found
    return None


def _first_matching_album(client, artist: str, title: str, titles: list[str] | None, rows: list) -> dict | None:
    """La première fiche des résultats dont l'artiste, le titre et la liste de titres correspondent."""
    for row in rows:
        if not isinstance(row, dict) or not row.get("id") or not _album_row_matches(artist, title, row):
            continue
        try:
            data = client.album(int(row["id"]))
        except Exception as exc:
            log.info("catalogue album %s unreadable: %s", row.get("id"), exc)
            continue
        if not isinstance(data, dict) or not data.get("id"):
            continue
        if not album_title_matches(title, data.get("title") or row.get("title"), titles,
                                   _catalogue_track_titles(data),
                                   found_count=data.get("nb_tracks") or row.get("nb_tracks")):
            log.info("catalogue album %s refused for %s: another tracklist", row.get("id"), title)
            continue
        return data
    return None


def _album_groups(records: list[dict]) -> list[dict]:
    """Regroupe les tags lus par cet import par (artiste d'album, titre d'album)."""
    groups: dict[tuple[str, str], dict] = {}
    for record in records:
        title = (record.get("album") or "").strip()
        artist = (record.get("album_artist") or "").strip()
        artist_key, title_key = models.name_key(artist), models.name_key(title)
        if not artist_key or not title_key:
            continue
        group = groups.setdefault((artist_key, title_key),
                                  {"artist": artist, "title": title, "records": []})
        group["records"].append(record)
    return list(groups.values())


def _is_album_group(group: dict) -> bool:
    """Un album : au moins MIN_ALBUM_TRACKS pistes, un titre non vide, un seul artiste d'album.

    C'est ce qui distingue un dossier-album d'un dossier en vrac. Le nom du dossier n'entre jamais
    dans la décision : seuls les tags comptent, et un dossier en vrac reste des titres sans album.
    """
    records = group["records"]
    if len(records) < MIN_ALBUM_TRACKS:
        return False
    title_keys = {models.name_key(record.get("album")) for record in records}
    artist_keys = {models.name_key(record.get("album_artist")) for record in records}
    return len(title_keys) == 1 and len(artist_keys) == 1 and "" not in title_keys and "" not in artist_keys


def _match_import_albums(app, records: list[dict]) -> int:
    """Relie au catalogue les albums que ces fichiers dessinent. Rend le nombre d'albums reliés.

    Un album déjà pourvu d'un `deezer_id`, un groupe de moins de trois pistes ou un dossier en vrac
    ne déclenchent aucune recherche. Une panne du catalogue laisse l'album tel quel : l'import est
    déjà écrit, et rien de ce qui suit ne peut le défaire.
    """
    client = getattr(app, "deezer", None)
    if client is None or not getattr(client, "enabled", True):
        return 0
    matched = 0
    for group in _album_groups(records):
        if not _is_album_group(group):
            continue
        try:
            if _link_album(app, client, group):
                matched += 1
        except Exception as exc:  # un catalogue muet n'annule jamais un import
            log.info("album match failed for %s: %s", group["title"], exc)
    return matched


def _link_album(app, client, group: dict) -> bool:
    """Cherche l'album au catalogue et le pose sur la ligne locale. Rend True s'il a été relié."""
    artist_key = models.name_key(group["artist"])
    title_key = models.name_key(group["title"])
    with app.db() as conn:
        row = conn.execute(
            "SELECT al.id, al.deezer_id, al.cover FROM albums al JOIN artists ar ON ar.id = al.artist_id "
            "WHERE ar.name_key = ? AND al.title_key = ? ORDER BY al.id LIMIT 1",
            (artist_key, title_key)).fetchone()
        if row is None or row["deezer_id"]:
            return False  # déjà relié : aucun appel au catalogue
        album_id = int(row["id"])
        # Les titres que la bibliothèque possède pour cet album : la fiche du catalogue ne vaut
        # que si sa tracklist les contient, ou en est contenue (édition avec bonus).
        titles = [r["title"] for r in conn.execute(
            "SELECT title FROM tracks WHERE album_id = ? ORDER BY id", (album_id,)).fetchall()]
    data = _catalogue_album(client, group["artist"], group["title"], titles)
    if data is None:
        return False
    file_covers = {record.get("cover") for record in group["records"] if record.get("cover")}
    cover_name = _catalogue_cover(app, data, row["cover"], file_covers)
    _apply_catalogue_album(app, album_id, data, cover_name, group["records"])
    return True


def _catalogue_cover(app, data: dict, stored_cover: str | None, file_covers: set) -> str | None:
    """La pochette du catalogue, quand celle de l'album vient d'un fichier ou n'existe pas.

    Une pochette ramenée du catalogue est carrée et la bonne ; une pochette lue dans un fichier
    (tag intégré, `cover.jpg` du dossier) ne l'est pas forcément. On ne remplace donc que ce qui
    vient des fichiers de cet import, ce qui manque, ou une vignette non carrée.
    """
    replace = (not stored_cover or stored_cover in file_covers
               or not covers.cover_is_square(app.config.covers_dir, stored_cover))
    if not replace:
        return None
    try:
        name, _ = covers.save_remote_cover(app.config.covers_dir,
                                           covers.bigger_thumbnail(data.get("cover")))
    except Exception as exc:  # une pochette manquante ne bloque pas l'import
        log.info("catalogue cover download failed: %s", exc)
        return None
    return name


def _catalogue_year(value: Any) -> int | None:
    text = str(value or "")[:4]
    return int(text) if text.isdigit() else None


def _catalogue_positions(data: dict) -> dict[str, tuple[int, int | None]]:
    """Numéro de piste et de disque du catalogue, par titre normalisé."""
    positions: dict[str, tuple[int, int | None]] = {}
    for item in data.get("tracks") or []:
        if not isinstance(item, dict):
            continue
        key = models.name_key(item.get("title"))
        if not key or key in positions:
            continue
        position = item.get("track_position")
        if not position:
            continue
        disc = item.get("disk_number")
        positions[key] = (int(position), int(disc) if disc else None)
    return positions


def _apply_catalogue_album(app, album_id: int, data: dict, cover_name: str | None,
                           records: list[dict]) -> None:
    """Écrit la fiche du catalogue sur l'album local : identifiant, pochette, année, numéros, rattachement."""
    deezer_id = int(data["id"])
    year = _catalogue_year(data.get("release_date"))
    positions = _catalogue_positions(data)
    with app.db() as conn:
        target = conn.execute(
            "SELECT id FROM albums WHERE deezer_id = ? AND id <> ? ORDER BY id LIMIT 1",
            (deezer_id, int(album_id))).fetchone()
        if target is not None:
            # Une fiche du même album existe déjà (créée par un téléchargement, sous un titre un peu
            # différent) : les pistes importées la rejoignent, et la ligne de l'import s'efface vide,
            # après avoir passé à l'autre son like et sa pochette choisie. Le like d'un album qui
            # existait déjà n'est pas repris : un album désaimé reste désaimé (V7).
            target_id = int(target["id"])
            before = conn.execute("SELECT liked, liked_at FROM albums WHERE id = ?",
                                  (target_id,)).fetchone()
            models.absorb_album(conn, int(album_id), target_id)
            if not before["liked"]:
                conn.execute("UPDATE albums SET liked = 0, liked_at = ? WHERE id = ?",
                             (before["liked_at"], target_id))
            conn.execute("UPDATE tracks SET album_id = ? WHERE album_id = ?", (target_id, int(album_id)))
            album_id = target_id
        # Une pochette choisie à la main (`cover_locked`) ne se remplace jamais, même non carrée :
        # la condition est lue dans la même écriture, après l'appel réseau. Le like n'est pas
        # reposé ici : un album désaimé le reste (V7).
        conn.execute(
            "UPDATE albums SET deezer_id = COALESCE(deezer_id, ?), "
            "cover = CASE WHEN cover_locked = 1 THEN cover ELSE COALESCE(?, cover) END, "
            "year = COALESCE(year, ?) WHERE id = ?",
            (deezer_id, cover_name, year, int(album_id)))
        for record in records:
            found = positions.get(models.name_key(record.get("title")))
            if not found:
                continue
            # Un numéro déjà écrit par les tags reste : le catalogue ne remplit que les trous.
            conn.execute(
                "UPDATE tracks SET track_no = COALESCE(track_no, ?), disc_no = COALESCE(disc_no, ?) "
                "WHERE path = ?", (found[0], found[1], record["path"]))
        models.prune_orphans(conn)


def adopt_files(app, paths: Any) -> dict:
    """Adopte des fichiers déjà sur le disque, sans jamais les déplacer, renommer ni modifier.

    Chaque fichier entre comme un import de dossier : aimé, `source = 'import'`, mêmes métadonnées
    lues par `_read_record`, et la même règle de doublon (chemin réel : un lien symbolique vers un
    fichier déjà en bibliothèque n'entre pas). Les refus sont rendus, pas levés, pour que la page
    « Fichiers sans fiche » puisse en ajouter plusieurs d'un coup et dire lequel a été écarté.
    """
    if not isinstance(paths, list) or not paths:
        raise HttpError(422, "Indique les fichiers à ajouter.", "paths_required")
    added: list[int] = []
    skipped: list[dict] = []
    known = _known_tracks(app)
    known_real = _known_real_paths(known)
    cover_cache: dict[str, str | None] = {}
    records: list[dict] = []
    for raw in paths[:500]:
        if not isinstance(raw, (str, os.PathLike)) or not str(raw).strip():
            skipped.append({"path": str(raw), "reason": "Chemin invalide."})
            continue
        path = Path(os.path.expanduser(str(raw)))
        shown = str(path)
        real = _real_path(path)
        if not path.exists():
            skipped.append({"path": shown, "reason": "Fichier introuvable."})
            continue
        if not path.is_file():
            skipped.append({"path": shown, "reason": "Ce n’est pas un fichier."})
            continue
        if path.suffix.lower() not in audio.PLAYABLE_EXTS:
            skipped.append({"path": shown, "reason": "Format non pris en charge."})
            continue
        if shown in known or (real is not None and real in known_real):
            skipped.append({"path": shown, "reason": "Déjà dans la bibliothèque."})
            continue
        try:
            stat = path.stat()
            record = _read_record(app, path, stat, cover_cache)
        except (ValueError, OSError) as exc:
            log.info("adopt failed for %s: %s", path, exc)
            skipped.append({"path": shown, "reason": "Fichier illisible."})
            continue
        record["new"] = True
        if real is not None:
            known_real[real] = shown
        records.append(record)

    if records:
        _write_batch(app, records)
        with app.db() as conn:  # `_write_batch` rend des compteurs, la route rend les identifiants
            for record in records:
                row = conn.execute("SELECT id FROM tracks WHERE path = ?",
                                   (record["path"],)).fetchone()
                if row is not None:
                    added.append(int(row["id"]))
    return {"added": added, "skipped": skipped}


# ---------------------------------------------------------------- queries

# Below this length a query stays on the LIKE path: one letter matches most of the
# library, and ranking it through FTS5 brings nothing.
FTS_MIN_LENGTH = 2
# title outranks artist, artist outranks album (bm25 column weights).
FTS_RANK = "bm25(tracks_fts, 8.0, 3.0, 2.0)"


def _register_keys(conn) -> None:
    conn.create_function("melos_key", 1, models.name_key, deterministic=True)


def search_local(app, query: str | None, limit: int | None = 50, offset: int = 0,
                 artist_id: int | None = None) -> list[dict]:
    """Full-text search over titles, artists and albums, best match first.

    The index lives in SQLite (tracks_fts, FTS5, unicode61 remove_diacritics 2), so
    "angele" finds "Angèle" and "bruxelles" finds "Bruxelles" without scanning the
    library in memory. Results are complete Track dicts, ranked by relevance then
    title. An empty library or a query with no letter or digit returns [].

    `artist_id` restreint la recherche à un artiste, comme le filtre de `/api/tracks`.
    """
    expression = _fts_expression(query)
    if expression is None:
        return []
    with app.db() as conn:
        _register_keys(conn)
        ids = _fts_ids(conn, expression, limit=limit, offset=offset, artist_id=artist_id)
        return models.get_tracks(conn, ids, app.music_dir())


def _fts_expression(query: str | None) -> str | None:
    """FTS5 MATCH expression for a user query: every word as a quoted prefix.

    Quoting keeps the caller's punctuation, and words like OR or NEAR, out of the
    FTS5 query syntax. None means there is nothing to search for.
    """
    tokens = models.name_key(query).split()
    if not tokens:
        return None
    return " AND ".join(f'"{token}"*' for token in tokens)


def _fts_ids(conn, expression: str, limit: int | None = None, offset: int = 0,
             artist_id: int | None = None) -> list[int]:
    """Track ids matching the expression, best match first, then title, then id.

    Seuls les titres aimés sortent : la bibliothèque, ce sont les likes, une écoute de passage
    n'y apparaît pas même quand son fichier est là. `artist_id` ajoute le filtre par artiste."""
    where = "tracks_fts MATCH ? AND t.liked = 1"
    params: list[Any] = [expression]
    if artist_id is not None:
        where += " AND " + models.TRACK_OF_ARTIST
        params.append(int(artist_id))
    sql = ("SELECT tracks_fts.rowid AS id FROM tracks_fts "
           "JOIN tracks t ON t.id = tracks_fts.rowid "
           f"WHERE {where} ORDER BY {FTS_RANK}, melos_key(t.title), t.id")
    offset = max(0, int(offset or 0))
    if limit is not None or offset:
        sql += " LIMIT ? OFFSET ?"
        params += [-1 if limit is None else max(0, int(limit)), offset]
    return [int(r[0]) for r in conn.execute(sql, params).fetchall()]


def _fts_total(conn, expression: str, artist_id: int | None = None) -> int:
    sql = ("SELECT COUNT(*) FROM tracks_fts JOIN tracks t ON t.id = tracks_fts.rowid "
           "WHERE tracks_fts MATCH ? AND t.liked = 1")
    params: list[Any] = [expression]
    if artist_id is not None:
        sql += " AND " + models.TRACK_OF_ARTIST
        params.append(int(artist_id))
    return int(conn.execute(sql, params).fetchone()[0])


def _direction(order: str | None, sort: str) -> str:
    if str(order or "").lower() == "desc":
        return "DESC"
    if str(order or "").lower() == "asc":
        return "ASC"
    return "DESC" if sort in ("added", "plays") else "ASC"


def list_tracks(app, sort: str = "title", order: str | None = None, q: str | None = None,
                limit: int | None = None, offset: int = 0, artist_id: int | None = None) -> dict:
    sort = sort if sort in ("title", "artist", "album", "added", "plays") else "title"
    direction = _direction(order, sort)
    # La bibliothèque, ce sont les titres aimés : une écoute de passage n'y figure pas.
    filters = ["t.liked = 1"]
    params: list[Any] = []
    if q is not None and str(q).strip():
        text = str(q).strip()
        if len(text) >= FTS_MIN_LENGTH:
            expression = _fts_expression(text)
            if expression is None:
                return {"items": [], "total": 0}
            items = search_local(app, text, limit=limit, offset=offset, artist_id=artist_id)
            if limit is None and not offset:
                return {"items": items, "total": len(items)}
            with app.db() as conn:
                total = _fts_total(conn, expression, artist_id)
            return {"items": items, "total": total}
        key = models.name_key(text)
        if not key:
            return {"items": [], "total": 0}
        like = f"%{key}%"
        filters.append("(melos_key(t.title) LIKE ? OR ar.name_key LIKE ? OR COALESCE(al.title_key, '') LIKE ?)")
        params += [like, like, like]
    if artist_id is not None:
        # Un artiste inconnu n'est pas une erreur : le filtre ne rend simplement aucun titre.
        # Les titres d'un album dont il est un artiste principal comptent pour lui (C-49).
        filters.append(models.TRACK_OF_ARTIST)
        params.append(int(artist_id))
    where = " AND ".join(filters)
    orders = {
        "title": f"melos_key(t.title) {direction}, ar.name_key {direction}, t.id {direction}",
        "artist": (f"ar.name_key {direction}, COALESCE(al.title_key, '') {direction}, "
                   f"COALESCE(t.disc_no, 0) {direction}, COALESCE(t.track_no, 0) {direction}, "
                   f"melos_key(t.title) {direction}, t.id {direction}"),
        "album": (f"COALESCE(al.title_key, '') {direction}, COALESCE(t.disc_no, 0) {direction}, "
                  f"COALESCE(t.track_no, 0) {direction}, melos_key(t.title) {direction}, t.id {direction}"),
        "added": f"t.added_at {direction}, t.id {direction}",
        "plays": f"t.play_count {direction}, t.id {direction}",
    }
    limit = max(0, int(limit)) if limit is not None else None
    offset = max(0, int(offset or 0))
    with app.db() as conn:
        _register_keys(conn)
        base = ("FROM tracks t JOIN artists ar ON ar.id = t.artist_id "
                "LEFT JOIN albums al ON al.id = t.album_id")
        total = conn.execute("SELECT COUNT(*) " + base + (f" WHERE {where}" if where else ""),
                             params).fetchone()[0]
        items = models.query_tracks(conn, where, params, orders[sort], limit=limit, offset=offset,
                                    music_dir=app.music_dir())
    return {"items": items, "total": int(total)}


def list_albums(app, sort: str = "title") -> dict:
    orders = {
        "title": "al.title_key ASC, ar.name_key ASC",
        "artist": "ar.name_key ASC, al.title_key ASC",
        "year": "(al.year IS NULL) ASC, al.year DESC, al.title_key ASC",
        "added": "last_added_at DESC, al.title_key ASC",
    }
    order = orders.get(sort, orders["title"])
    with app.db() as conn:
        # Un album apparaît quand l'album est aimé, jamais parce qu'un de ses titres l'est.
        rows = conn.execute(models.ALBUM_SELECT + f" WHERE al.liked = 1 GROUP BY al.id ORDER BY {order}").fetchall()
        return {"items": [models.album_json(r) for r in rows]}


def list_artists(app, sort: str = "name") -> dict:
    orders = {
        "name": "ar.name_key ASC",
        "tracks": "track_count DESC, ar.name_key ASC",
        # Un artiste aimé sans titre se range à la date où on l’a aimé.
        "added": "COALESCE(last_added_at, ar.liked_at) DESC, ar.name_key ASC",
    }
    order = orders.get(sort, orders["name"])
    with app.db() as conn:
        rows = conn.execute(models.ARTIST_SELECT_LIBRARY + f" GROUP BY ar.id "
                            f"HAVING {models.LIBRARY_ARTIST_HAVING} ORDER BY {order}").fetchall()
        return {"items": [models.artist_json(r) for r in rows]}


def album_detail(app, album_id: int) -> dict:
    with app.db() as conn:
        _register_keys(conn)
        row = conn.execute(models.ALBUM_SELECT + " WHERE al.id = ? GROUP BY al.id",
                           (int(album_id),)).fetchone()
        if row is None:
            raise HttpError(404, "Album introuvable.", "album_not_found")
        tracks = models.query_tracks(
            conn, "t.album_id = ? AND t.removed_at IS NULL", [int(album_id)],
            "COALESCE(t.disc_no, 0) ASC, COALESCE(t.track_no, 0) ASC, melos_key(t.title) ASC, t.id ASC",
            music_dir=app.music_dir())
        return {"album": models.album_json(row), "tracks": tracks}


def album_tracklist(app, album_id: int) -> dict[str, Any]:
    """La tracklist entière de l’album : les pistes Deezer dans l’ordre, possédées ou non.

    Un album local réduit à un seul titre téléchargé depuis une fiche d’artiste ne doit pas faire
    disparaître les autres : quand Deezer connaît l’album, sa tracklist fait foi. Les pistes
    possédées gardent leur objet Track, pour être lues et aimées depuis la même liste.
    """
    with app.db() as conn:
        _register_keys(conn)
        row = conn.execute(models.ALBUM_SELECT + " WHERE al.id = ? GROUP BY al.id",
                           (int(album_id),)).fetchone()
        if row is None:
            raise HttpError(404, "Album introuvable.", "album_not_found")
        album = models.album_json(row)
        known = conn.execute("SELECT deezer_id FROM albums WHERE id = ?", (int(album_id),)).fetchone()
        deezer_id = known["deezer_id"] if known else None
        # Un titre retiré ne compte plus comme possédé : la piste reste dans la tracklist (elle est
        # publiée), mais elle s'affiche « absente de ta bibliothèque » avec un cœur pour la reprendre.
        local = models.query_tracks(
            conn, "t.album_id = ? AND t.removed_at IS NULL", [int(album_id)],
            "COALESCE(t.disc_no, 0) ASC, COALESCE(t.track_no, 0) ASC, melos_key(t.title) ASC, t.id ASC",
            music_dir=app.music_dir())
        # Les pistes retirées de cet album : sans la fiche publiée, c'est tout ce qui reste pour les
        # montrer « absentes de ta bibliothèque » plutôt que de faire rétrécir l'album en silence.
        removed = models.query_tracks(
            conn, "t.album_id = ? AND t.removed_at IS NOT NULL", [int(album_id)],
            "COALESCE(t.disc_no, 0) ASC, COALESCE(t.track_no, 0) ASC, melos_key(t.title) ASC, t.id ASC",
            music_dir=app.music_dir())

    data = None
    client = getattr(app, "deezer", None)
    if client is not None and getattr(client, "enabled", True):
        try:
            if deezer_id:
                data = client.album(int(deezer_id))
                if data:
                    name = _remember_album(app, int(album_id), int(deezer_id), data)
                    if name:
                        album["cover"] = models.cover_url(name)
                    album["cover_raw"] = data.get("cover")
                    album["deezer_id"] = int(deezer_id)
            else:
                found_id, data = _match_deezer_album(client, album)
                if found_id:
                    deezer_id = found_id
                    name = _remember_album(app, int(album_id), found_id, data)
                    album["cover"] = models.cover_url(name)
                    album["cover_raw"] = data.get("cover")
                    album["deezer_id"] = found_id
        except Exception as exc:  # une panne Deezer laisse la page de la bibliothèque intacte
            log.info("deezer album failed for album %s: %s", album_id, exc)
            data = None
    if data:
        # La fiche lue donne aussi les artistes principaux de l’album (C-49).
        credits.record(app, int(album_id), data)

    rows: list[dict[str, Any]] = []
    seen: set[int] = set()
    if data and data.get("tracks"):
        by_isrc: dict[str, dict] = {}
        by_key: dict[str, dict] = {}
        for track in local:
            if track.get("isrc"):
                by_isrc[str(track["isrc"]).upper()] = track
            by_key.setdefault(models.name_key(track.get("title")), track)
        for index, item in enumerate(data["tracks"], 1):
            isrc = str(item.get("isrc") or "").upper()
            hit = by_isrc.get(isrc) if isrc else None
            if hit is None:
                hit = by_key.get(models.name_key(item.get("title")))
            if hit is not None and hit["id"] in seen:
                hit = None
            if hit is not None:
                seen.add(hit["id"])
            rows.append({
                "position": item.get("track_position") or index,
                "disc": item.get("disk_number") or 1,
                "title": hit["title"] if hit else item.get("title"),
                # La durée affichée est celle de la tracklist publiée : un fichier possédé plus court
                # (envoi tronqué) ne réécrit pas la longueur officielle du morceau.
                "duration": item.get("duration") or (hit["duration"] if hit else None),
                "deezer_id": item.get("id"),
                "isrc": item.get("isrc"),
                "track": hit,
                "liked": bool(hit and hit.get("liked")),
            })
        for track in local:  # une piste du disque absent de la fiche Deezer garde sa place
            if track["id"] in seen:
                continue
            rows.append({"position": track.get("track_no"), "disc": track.get("disc_no") or 1,
                         "title": track["title"], "duration": track.get("duration"),
                         "deezer_id": None, "isrc": track.get("isrc"), "track": track,
                         "liked": bool(track.get("liked"))})
    else:
        for index, track in enumerate(local, 1):
            rows.append({"position": track.get("track_no") or index, "disc": track.get("disc_no") or 1,
                         "title": track["title"], "duration": track.get("duration"),
                         "deezer_id": track.get("deezer_id"), "isrc": track.get("isrc"),
                         "track": track, "liked": bool(track.get("liked"))})
        for track in removed:
            rows.append({"position": track.get("track_no") or (len(rows) + 1),
                         "disc": track.get("disc_no") or 1,
                         "title": track["title"], "duration": track.get("duration"),
                         "deezer_id": track.get("deezer_id"), "isrc": track.get("isrc"),
                         "track": None, "liked": False, "removed": True,
                         "artist": track.get("artist"), "cover": track.get("cover")})
        rows.sort(key=lambda r: (r["disc"] or 1, r["position"] or 0))

    with app.db() as conn:
        for row in rows:
            if row["track"] is None:
                row["available"] = availability.known(conn, row["title"], album.get("artist"))
    missing = sum(1 for r in rows if r["track"] is None)
    return {
        "album": album,
        "rows": rows,
        # La durée de la fiche est celle de la tracklist entière, pas celle des seuls titres possédés.
        "duration": sum(int(r.get("duration") or 0) for r in rows),
        "missing": missing,
        "present": len(rows) - missing,
        "source": "deezer" if data else "library",
        "deezer_id": deezer_id,
    }


def _match_deezer_album(client, album: dict) -> tuple[int | None, dict | None]:
    """L’album Deezer qui porte le même titre et le même artiste, sinon rien."""
    results = client.search_album(f"{album.get('artist') or ''} {album.get('title') or ''}".strip(), limit=8)
    wanted_title = models.name_key(album.get("title"))
    wanted_artist = models.name_key(album.get("artist"))
    for row in results:
        if models.name_key(row.get("title")) != wanted_title:
            continue
        artist = models.name_key(((row.get("artist") or {}).get("name")) if isinstance(row.get("artist"), dict) else row.get("artist"))
        if wanted_artist and artist and wanted_artist not in artist and artist not in wanted_artist:
            continue
        try:
            return int(row["id"]), client.album(int(row["id"]))
        except Exception as exc:
            log.info("deezer album %s unreadable: %s", row.get("id"), exc)
            continue
    return None, None


def _remember_album(app, album_id: int, deezer_id: int, data: dict) -> str | None:
    """Retient la fiche Deezer de l’album et sa pochette, pour ne plus la rechercher à chaque visite.

    La pochette est ramenée sur le Mac : `albums.cover` contient un nom de fichier local, comme
    pour un album téléchargé, jamais une adresse distante (le client demanderait /media/covers/https…).
    """
    with app.db() as conn:
        known = conn.execute("SELECT cover, cover_locked FROM albums WHERE id = ?",
                             (int(album_id),)).fetchone()
    stored_cover = known["cover"] if known else None
    locked = bool(known["cover_locked"]) if known else False
    # Une pochette absente se ramène ; une pochette qui n’est pas carrée est une vignette de clip
    # arrivée par un téléchargement, elle aussi remplacée par la vraie pochette du catalogue.
    # Une pochette choisie à la main (`cover_locked`, schéma 13) ne se remplace jamais.
    name = None
    if not locked and (not stored_cover or not covers.cover_is_square(app.config.covers_dir, stored_cover)):
        try:
            name, _ = covers.save_remote_cover(app.config.covers_dir,
                                               covers.bigger_thumbnail(data.get("cover")))
        except Exception as exc:  # une pochette manquante ne bloque pas la tracklist
            log.info("album cover download failed for %s: %s", album_id, exc)
    with app.db() as conn:
        conn.execute("UPDATE albums SET deezer_id = ?, cover = COALESCE(?, cover) WHERE id = ?",
                     (int(deezer_id), name, int(album_id)))
        conn.commit()
        stored = conn.execute("SELECT cover FROM albums WHERE id = ?", (int(album_id),)).fetchone()
        return stored["cover"] if stored else name


def open_artist(app, deezer_id: int | str | None = None, name: str | None = None,
                picture: str | None = None) -> dict:
    """Ouvre la fiche d'un artiste venu du catalogue : la ligne locale existante, sinon une nouvelle.

    Retrouvé par son deezer_id puis par son nom normalisé, l'artiste complète au passage le
    deezer_id et l'image qui lui manquaient. L'artiste créé n'a aucun morceau : la fiche répond
    quand même, et la bibliothèque ne le montre pas tant qu'un titre n'est pas aimé.
    """
    clean_name = str(name or "").strip()
    key = models.name_key(clean_name)
    if not key:
        raise HttpError(422, "Indique le nom de l’artiste.", "artist_required")
    if deezer_id is not None:
        try:
            deezer_id = int(deezer_id)
        except (TypeError, ValueError):
            raise HttpError(422, "Identifiant d’artiste invalide.", "deezer_id_invalid")
    image = models.image_raw_url(picture)

    with app.db() as conn:
        row = None
        if deezer_id is not None:
            row = conn.execute("SELECT id FROM artists WHERE deezer_id = ? ORDER BY id LIMIT 1",
                               (deezer_id,)).fetchone()
        if row is None:
            row = conn.execute("SELECT id FROM artists WHERE name_key = ?", (key,)).fetchone()
        if row is not None:
            artist_id = int(row["id"])
            conn.execute(
                "UPDATE artists SET deezer_id = COALESCE(deezer_id, ?), image_url = COALESCE(image_url, ?) "
                "WHERE id = ?", (deezer_id, image, artist_id))
            return {"artist_id": artist_id}
        try:
            cursor = conn.execute(
                "INSERT INTO artists (name, name_key, deezer_id, image_url, created_at) VALUES (?, ?, ?, ?, ?)",
                (clean_name, key, deezer_id, image, now_iso()))
        except sqlite3.IntegrityError:  # le nom a été créé entre la lecture et l'écriture
            row = conn.execute("SELECT id FROM artists WHERE name_key = ?", (key,)).fetchone()
            if row is None:
                raise
            return {"artist_id": int(row["id"])}
        return {"artist_id": int(cursor.lastrowid)}


def artist_detail(app, artist_id: int) -> dict:
    artist_id = int(artist_id)
    with app.db() as conn:
        _register_keys(conn)
        # Jointure externe : la fiche d'un artiste ouvert depuis le catalogue existe avant son
        # premier morceau (track_count 0, top_tracks vide), et garde sinon tous les titres présents.
        row = conn.execute(models.ARTIST_SELECT_WITHOUT_TRACKS + " WHERE ar.id = ? GROUP BY ar.id",
                           (artist_id,)).fetchone()
        if row is None:
            raise HttpError(404, "Artiste introuvable.", "artist_not_found")
        track_count = int(row["track_count"] or 0)
        top_tracks = models.query_tracks(
            conn, models.TRACK_OF_ARTIST + " AND t.removed_at IS NULL", [artist_id],
            "t.play_count DESC, t.liked DESC, t.added_at DESC, t.id DESC", limit=10,
            music_dir=app.music_dir())
        album_rows = conn.execute(
            models.ALBUM_SELECT + " WHERE " + models.ALBUM_OF_ARTIST + " GROUP BY al.id "
            "ORDER BY (al.year IS NULL) ASC, al.year DESC, al.title_key ASC",
            (artist_id, artist_id)).fetchall()
        singles = models.query_tracks(
            conn, "t.artist_id = ? AND t.album_id IS NULL AND t.removed_at IS NULL", [artist_id],
            "t.added_at DESC, t.id DESC", music_dir=app.music_dir())
        return {
            "artist": models.artist_json(row),
            "top_tracks": top_tracks,
            "albums": [models.album_json(r) for r in album_rows],
            "singles": singles,
            "track_count": track_count,
        }


def artist_top_tracks(app, artist_id: int, limit: int = 10) -> dict:
    """Les titres populaires d'un artiste selon Deezer, chacun marqué présent ou non dans la base.

    Un artiste sans deezer_id, ou un Deezer muet, rend {"items": []} : la fiche reste utilisable.
    L'appel réseau se fait hors de toute connexion SQLite ; `in_library` se résout ensuite, par
    deezer_id du morceau puis par titre et artiste normalisés.
    """
    artist_id = int(artist_id)
    with app.db() as conn:
        row = conn.execute("SELECT id, name, deezer_id FROM artists WHERE id = ?", (artist_id,)).fetchone()
    if row is None:
        raise HttpError(404, "Artiste introuvable.", "artist_not_found")
    deezer_id = row["deezer_id"]
    client = getattr(app, "deezer", None)
    tracks: list[dict] = []
    if deezer_id is not None and client is not None:
        try:
            tracks = client.top_tracks(int(deezer_id), limit=limit) or []
        except Exception as exc:  # une panne Deezer ne casse jamais une fiche
            log.info("deezer top tracks failed for artist %s: %s", artist_id, exc)
            tracks = []
    items: list[dict] = []
    if tracks:
        with app.db() as conn:
            _register_keys(conn)
            for track in tracks:
                if not isinstance(track, dict):
                    continue
                items.append({
                    "title": track.get("title"),
                    "artist": track.get("artist") or row["name"],
                    "album": track.get("album"),
                    "duration": track.get("duration"),
                    "cover": models.image_proxy_url(track.get("cover")),
                    "cover_raw": str(track.get("cover") or "") or None,
                    "isrc": track.get("isrc"),
                    "deezer_id": track.get("id"),
                    "in_library": _library_track_id(conn, track, row["name"]),
                    "available": availability.known(conn, track.get("title"),
                                                    track.get("artist") or row["name"]),
                })
    return {"items": items}


def _library_track_id(conn, track: dict, artist_fallback: str | None) -> int | None:
    """L'id du morceau déjà présent : par deezer_id, sinon par titre et artiste normalisés."""
    deezer_id = track.get("id")
    if deezer_id is not None:
        found = conn.execute("SELECT id FROM tracks WHERE deezer_id = ? ORDER BY id LIMIT 1",
                             (int(deezer_id),)).fetchone()
        if found is not None:
            return int(found[0])
    title_key = models.name_key(track.get("title"))
    artist_key = models.name_key(track.get("artist") or artist_fallback)
    if not title_key or not artist_key:
        return None
    found = conn.execute(
        "SELECT t.id FROM tracks t JOIN artists ar ON ar.id = t.artist_id "
        "WHERE ar.name_key = ? AND melos_key(t.title) = ? ORDER BY t.liked DESC, t.id LIMIT 1",
        (artist_key, title_key)).fetchone()
    return int(found[0]) if found is not None else None


def liked_tracks(app) -> dict:
    with app.db() as conn:
        items = models.query_tracks(conn, "t.liked = 1", [], "t.liked_at DESC, t.id DESC",
                                    music_dir=app.music_dir())
    return {"items": items}


def set_like(app, track_id: int, liked: bool) -> dict:
    music_dir = app.music_dir()
    with app.db() as conn:
        row = conn.execute("SELECT id, path, managed FROM tracks WHERE id = ?",
                           (int(track_id),)).fetchone()
        if row is None:
            raise HttpError(404, "Morceau introuvable.", "track_not_found")
        if liked:
            # Récupérer un titre le rallume : il revient avec ses écoutes et ses places en playlist.
            conn.execute("UPDATE tracks SET liked = 1, liked_at = ?, removed_at = NULL WHERE id = ?",
                         (now_iso(), int(track_id)))
        else:
            # liked_at is kept: the radar uses the last positive signal for retention.
            # Un titre qui était dans la bibliothèque part dans la Corbeille (trente jours). Une
            # écoute de passage n'a rien à retirer : sans like passé, elle expire par la rétention.
            conn.execute(
                "UPDATE tracks SET liked = 0, "
                "removed_at = CASE WHEN liked = 1 OR liked_at IS NOT NULL THEN ? ELSE removed_at END "
                "WHERE id = ?", (now_iso(), int(track_id)))
        track = models.get_track(conn, int(track_id), music_dir)
        return {"track": track, "can_delete_file": models.can_delete_file(dict(row), music_dir)}


def set_muted(app, track_id: int, muted: bool) -> dict:
    """Masque un titre ou le remet dans les propositions.

    Masqué, un titre quitte les mix, la découverte et la lecture au hasard, et l’album le saute
    quand on le lance. Il reste dans la bibliothèque, garde son fichier et se joue si on clique sa
    ligne : masquer dit « ne me le propose plus », pas « supprime-le ».
    """
    music_dir = app.music_dir()
    with app.db() as conn:
        row = conn.execute("SELECT id FROM tracks WHERE id = ?", (int(track_id),)).fetchone()
        if row is None:
            raise HttpError(404, "Morceau introuvable.", "track_not_found")
        conn.execute("UPDATE tracks SET muted = ? WHERE id = ?",
                     (1 if muted else 0, int(track_id)))
        return {"track": models.get_track(conn, int(track_id), music_dir)}


def set_album_like(app, album_id: int, liked: bool) -> dict:
    """Aime un album, indépendamment de ses morceaux.

    Aimer un morceau ne fait pas entrer son album dans la bibliothèque, et aimer un album n'aime
    aucun morceau : la tracklist reste lisible et jouable, et la bibliothèque ne montre que les
    titres aimés d'eux-mêmes (il n'y a plus de vue « Titres likés », retirée le 6 décembre).
    """
    with app.db() as conn:
        row = conn.execute("SELECT id FROM albums WHERE id = ?", (int(album_id),)).fetchone()
        if row is None:
            raise HttpError(404, "Album introuvable.", "album_not_found")
        if liked:
            conn.execute("UPDATE albums SET liked = 1, liked_at = ? WHERE id = ?",
                         (now_iso(), int(album_id)))
        else:
            conn.execute("UPDATE albums SET liked = 0 WHERE id = ?", (int(album_id),))
        album = conn.execute(models.ALBUM_SELECT + " WHERE al.id = ? GROUP BY al.id",
                             (int(album_id),)).fetchone()
    return {"album": models.album_json(album)}


def remove_track(app, track_id: int, delete_file: bool = False) -> dict:
    """Retire un morceau ; son fichier part à la corbeille du Mac quand c’est permis et demandé.

    Une corbeille qui refuse laisse tout en place : la ligne reste et la route répond
    `trash_failed`, plutôt que de retirer une ligne dont le fichier est toujours là.
    """
    try:
        with app.db() as conn:
            result = models.delete_track(conn, int(track_id), app.music_dir(), bool(delete_file))
    except trash.TrashError as exc:
        raise HttpError(500, str(exc), "trash_failed") from exc
    if not result["deleted"]:
        raise HttpError(404, "Morceau introuvable.", "track_not_found")
    return result


def remove_album(app, album_id: int, delete_file: bool = False) -> dict:
    """Supprime un album entier : ses morceaux partent, puis l'album s'il est vide.

    Les fichiers ne sont supprimés que là où `models.can_delete_file` l'autorise : un fichier importé
    hors du dossier musique survit toujours, seule sa ligne disparaît. Une corbeille qui refuse un
    fichier garde sa ligne, et l'album n'est pas supprimé tant qu'un morceau reste.
    """
    deleted = files = refused_count = 0
    refused: trash.TrashError | None = None
    with app.db() as conn:
        row = conn.execute("SELECT id, title FROM albums WHERE id = ?", (int(album_id),)).fetchone()
        if row is None:
            raise HttpError(404, "Album introuvable.", "album_not_found")
        ids = [int(r[0]) for r in conn.execute(
            "SELECT id FROM tracks WHERE album_id = ?", (int(album_id),)).fetchall()]
        for track_id in ids:
            try:
                result = models.delete_track(conn, track_id, app.music_dir(), bool(delete_file))
            except trash.TrashError as exc:
                refused = exc  # la ligne reste, les autres morceaux continuent leur chemin
                refused_count += 1
                continue
            deleted += int(bool(result["deleted"]))
            files += int(bool(result["file_deleted"]))
        if refused is None:
            conn.execute("DELETE FROM albums WHERE id = ?", (int(album_id),))
    if refused is not None:
        if deleted:
            # Les autres morceaux sont déjà partis : « rien n’a été supprimé » serait faux.
            gone = ("1 morceau a été supprimé" if deleted == 1
                    else f"{deleted} morceaux ont été supprimés")
            kept = ("1 fichier n’a pas pu aller à la corbeille : son morceau reste dans l’album."
                    if refused_count == 1 else
                    f"{refused_count} fichiers n’ont pas pu aller à la corbeille : "
                    "leurs morceaux restent dans l’album.")
            raise HttpError(500, f"{gone}. {kept}", "trash_failed",
                            extra={"deleted": deleted, "files": files}) from refused
        raise HttpError(500, str(refused), "trash_failed")
    return {"deleted": deleted, "files": files, "album": row["title"]}


def local_search(app, q: str | None) -> dict:
    empty = {"tracks": [], "albums": [], "artists": [], "playlists": []}
    key = models.name_key(q)
    if not key:
        return empty
    like = f"%{key}%"
    prefix = f"{key}%"
    with app.db() as conn:
        _register_keys(conn)
        # Params follow the SQL text order: where clause first, then ORDER BY (LIMIT/OFFSET are appended).
        # Un artiste principal d'un album compte comme son artiste (C-49) : « Huntrill » trouve les
        # titres de REPLICA 2, rangé sous Hologram Lo’.
        credited = "SELECT album_id FROM album_credits WHERE name_key LIKE ?"
        tracks = models.query_tracks(
            conn,
            "t.liked = 1 AND (melos_key(t.title) LIKE ? OR ar.name_key LIKE ? OR COALESCE(al.title_key, '') LIKE ? "
            f"OR t.album_id IN ({credited}))",
            [like, like, like, like, prefix, prefix, prefix],
            "CASE WHEN melos_key(t.title) LIKE ? THEN 0 WHEN ar.name_key LIKE ? THEN 1 "
            f"WHEN t.album_id IN ({credited}) THEN 1 ELSE 2 END ASC, "
            "melos_key(t.title) ASC, t.id ASC",
            limit=20, music_dir=app.music_dir())
        album_rows = conn.execute(
            models.ALBUM_SELECT + " WHERE al.liked = 1 AND (al.title_key LIKE ? OR ar.name_key LIKE ? "
            f"OR al.id IN ({credited})) GROUP BY al.id "
            "ORDER BY CASE WHEN al.title_key LIKE ? THEN 0 ELSE 1 END ASC, al.title_key ASC LIMIT 8",
            [like, like, like, prefix]).fetchall()
        artist_rows = conn.execute(
            models.ARTIST_SELECT_LIBRARY + " WHERE ar.name_key LIKE ? GROUP BY ar.id "
            f"HAVING {models.LIBRARY_ARTIST_HAVING} ORDER BY CASE WHEN ar.name_key LIKE ? THEN 0 ELSE 1 END ASC, ar.name_key ASC LIMIT 8",
            [like, prefix]).fetchall()
        playlist_rows = conn.execute(
            "SELECT * FROM playlists WHERE melos_key(name) LIKE ? "
            "ORDER BY CASE WHEN melos_key(name) LIKE ? THEN 0 ELSE 1 END ASC, melos_key(name) ASC LIMIT 8",
            [like, prefix]).fetchall()
        return {
            "tracks": tracks,
            "albums": [models.album_json(r) for r in album_rows],
            "artists": [models.artist_json(r) for r in artist_rows],
            "playlists": [playlist_json(conn, r) for r in playlist_rows],
        }


# ---------------------------------------------------------------- folders

def _count_audio(folder: str) -> int:
    count = 0
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                try:
                    if not entry.is_file():
                        continue
                except OSError:
                    continue
                if os.path.splitext(entry.name)[1].lower() in audio.PLAYABLE_EXTS:
                    count += 1
                    if count >= 999:
                        break
    except OSError:
        return 0
    return count


def fs_list(path: str | None = None) -> dict:
    """Le navigateur d'import : dossiers et fichiers audio du même dossier.

    `kind` dit ce qu'on peut choisir : `"folder"` s'ouvre, `"file"` s'importe seul. Les fichiers
    d'un format que l'iPhone ne lit pas ne sont pas proposés ; `audio_files` ne compte que les
    formats jouables, comme avant.
    """
    home = Path.home()
    if path is None or not str(path).strip():
        target = home
    else:
        target = Path(os.path.expanduser(str(path)))
        if not target.is_absolute():
            target = Path.cwd() / target
    target = Path(os.path.normpath(str(target)))
    if not target.is_dir():
        raise HttpError(422, f"Dossier introuvable : {target}.", "path_invalid")
    entries: list[dict] = []
    try:
        with os.scandir(target) as listing:
            for entry in listing:
                if entry.name.startswith("."):
                    continue
                try:
                    if entry.is_dir():
                        entries.append({"name": entry.name, "path": entry.path, "kind": "folder",
                                        "audio_files": _count_audio(entry.path)})
                    elif (entry.is_file()
                          and os.path.splitext(entry.name)[1].lower() in audio.PLAYABLE_EXTS):
                        entries.append({"name": entry.name, "path": entry.path, "kind": "file",
                                        "audio_files": 0})
                except OSError:
                    continue
    except OSError:
        raise HttpError(422, f"Dossier illisible : {target}.", "path_invalid")
    # Les dossiers d'abord : on descend, puis on choisit un fichier.
    entries.sort(key=lambda e: (e["kind"] != "folder", e["name"].casefold()))
    parent = target.parent
    return {
        "path": str(target),
        "parent": None if parent == target else str(parent),
        "home": str(home),
        "entries": entries,
    }
