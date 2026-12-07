"""Followed artists, Deezer new releases, the Radar playlist and its 30-day retention.
OWNER: lot « mix et suivi ».

Contract (see docs/contrat.md § Suivi et radar):

    resolve_deezer_artist(app, artist_id: int | None = None, name: str | None = None) -> dict | None
        Best Deezer artist for a library artist (exact name_key match first, then most fans).
        Stores artists.deezer_id and artists.image_url when found.
    follow(app, artist_id=None, name=None, deezer_id=None) -> Follow
        last_release_date = the newest EXISTING release at follow time, so the back catalogue
        is never treated as new. Following twice returns the existing follow.
    unfollow(app, follow_id) -> None
    list_follows(app) -> {"items": [Follow]}
    check_all(app) -> {"checked", "new_releases": [Release], "queued": int}
        Runs under JobBoard 'radar'. For each follow: artist_albums(); fresh = release_date >
        last_release_date (and ≤ today); cap 6 releases per check overall, 12 tracks per release;
        record radar_releases rows (never queue the same deezer album twice); queue each track
        with dlqueue.create_download(source='radar', playlist_id=db.radar_playlist_id(conn),
        title, artist, album, ref_duration=Deezer duration, isrc); then app.wake_downloader();
        advance last_release_date and last_checked_at.
    start_check(app) -> dict          # same in a thread, returns JobBoard 'radar' state
    apply_retention(app, days: int | None = None) -> {"deleted": int, "kept_liked": int}
        For every passing listen older than `days` (setting 'radar_days', default 30): liked = 0,
        source <> 'import', in no playlist of kind 'user', and a freshness
        MAX(liked_at, added_at, last_played_at) older than the delay. The file goes to the Mac's
        Trash and the row is deleted via models.delete_track(delete_file=True).
        A like, an import or a place in a user playlist keeps the track; a recent listen restarts the
        delay. kept_liked counts the liked radar tracks the rule spares. The file guard of
        models.can_delete_file still decides whether the file goes with the row.
    radar_view(app) -> {"playlist_id", "retention_days", "last_check_at", "job": JobBoard state|None,
                        "tracks": [Track + {"days_left": int}], "releases": [Release] (latest 30)}
    discography(app, artist_id) -> {"artist_id", "deezer_id", "items": [Album + {"in_library": bool,
                                    "album_id": int|None, "cover": proxied url}]}

    Follow  = {id, artist_id, name, deezer_id, picture (proxied url), last_release_date, last_checked_at, created_at}
    Release = {deezer_album_id, artist, title, release_date, record_type, cover (proxied url), track_count, queued_at}
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone

from . import db, dlqueue, models, playlists, trash
from .http import HttpError
from .scheduler import local_day

log = logging.getLogger("melos.follows")

MAX_RELEASES_PER_CHECK = 6
# Le Radar cherche des sorties récentes : une page de discographie (la plus récente) suffit.
# La fiche artiste, elle, lit toutes les pages (deezer.ALBUMS_MAX_PAGES).
RADAR_ALBUMS = 100
MAX_TRACKS_PER_RELEASE = 12
DEFAULT_RETENTION_DAYS = 30
RADAR_JOB = "radar"
RADAR_RELEASES_SHOWN = 30

# Fraîcheur d'un morceau : le plus récent de son like, de son ajout et de sa dernière écoute.
FRESHNESS_SQL = "MAX(COALESCE(t.liked_at, ''), t.added_at, COALESCE(t.last_played_at, ''))"
# Une place dans une playlist à soi garde un morceau, même très vieux et jamais aimé.
USER_PLAYLIST_SQL = ("SELECT pt.track_id FROM playlist_tracks pt "
                     "JOIN playlists p ON p.id = pt.playlist_id WHERE p.kind = 'user'")


# ---------------------------------------------------------------- helpers

def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.strptime(str(value), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _today() -> str:
    return local_day()


def _retention_days(conn, days: int | None = None) -> int:
    if days is None:
        days = db.get_setting(conn, "radar_days", DEFAULT_RETENTION_DAYS)
    try:
        return max(0, int(days))
    except (TypeError, ValueError):
        return DEFAULT_RETENTION_DAYS


def _client(app):
    return getattr(app, "deezer", None)


def _follow_json(row) -> dict:
    data = dict(row)
    return {
        "id": data["id"],
        "artist_id": data.get("artist_id"),
        "name": data["name"],
        "deezer_id": data["deezer_id"],
        "picture": models.image_proxy_url(data.get("picture")),
        "last_release_date": data.get("last_release_date"),
        "last_checked_at": data.get("last_checked_at"),
        "created_at": data.get("created_at"),
    }


def _release_json(row) -> dict:
    data = dict(row)
    return {
        "deezer_album_id": data["deezer_album_id"],
        "artist": data.get("artist"),
        "title": data.get("title"),
        "release_date": data.get("release_date"),
        "record_type": data.get("record_type"),
        "cover": models.image_proxy_url(data.get("cover_url")),
        "track_count": data.get("track_count") or 0,
        "queued_at": data.get("queued_at"),
    }


def _local_artist(conn, artist_id: int) -> dict | None:
    return db.row(conn.execute(
        "SELECT id, name, name_key, deezer_id, image_url FROM artists WHERE id = ?", (int(artist_id),)))


def _local_artist_by_name(conn, name: str | None) -> dict | None:
    key = models.name_key(name)
    if not key:
        return None
    return db.row(conn.execute(
        "SELECT id, name, name_key, deezer_id, image_url FROM artists WHERE name_key = ?", (key,)))


def _store_deezer_artist(app, artist_id: int, deezer_id: int, picture: str | None) -> None:
    with app.db() as conn:
        conn.execute(
            "UPDATE artists SET deezer_id = ?, image_url = COALESCE(?, image_url) WHERE id = ?",
            (int(deezer_id), picture, int(artist_id)),
        )


# ---------------------------------------------------------------- resolution

def resolve_deezer_artist(app, artist_id: int | None = None, name: str | None = None) -> dict | None:
    local = None
    if artist_id is not None:
        with app.db() as conn:
            local = _local_artist(conn, artist_id)
        if local is None:
            return None
    query = (local["name"] if local else name) or ""
    query = str(query).strip()
    if not query:
        return None
    client = _client(app)
    if client is None:
        return None
    try:
        candidates = client.search_artist(query, limit=5) or []
    except Exception:
        return None
    candidates = [c for c in candidates[:5] if c.get("id")]
    if not candidates:
        return None

    key = models.name_key(query)
    exact = [c for c in candidates if models.name_key(c.get("name")) == key]
    if exact:
        best = max(exact, key=lambda c: c.get("nb_fan") or 0)
    else:
        near = [c for c in candidates if key and key in models.name_key(c.get("name"))]
        if not near:
            return None
        best = max(near, key=lambda c: c.get("nb_fan") or 0)

    found = dict(best)
    if local is not None:
        _store_deezer_artist(app, local["id"], int(found["id"]), found.get("picture"))
    return found


# ---------------------------------------------------------------- follows

def follow(app, artist_id: int | None = None, name: str | None = None, deezer_id: int | None = None) -> dict:
    local = None
    if artist_id is not None:
        with app.db() as conn:
            local = _local_artist(conn, artist_id)
        if local is None:
            raise HttpError(404, "Artiste introuvable.", "artist_not_found")

    client = _client(app)
    target: dict | None = None
    if deezer_id is not None:
        if client is not None:
            try:
                info = client.artist(int(deezer_id))
            except Exception:
                info = None
            if info:
                target = {"id": int(deezer_id), "name": info.get("name"), "picture": info.get("picture")}
        if target is None or not target.get("name"):
            raise HttpError(404, "Artiste introuvable au catalogue.", "deezer_artist_not_found")
    else:
        query = (local or {}).get("name") or name
        if not str(query or "").strip():
            raise HttpError(422, "Indique un artiste à suivre.", "artist_required")
        target = resolve_deezer_artist(app, artist_id=artist_id, name=query)
        if target is None:
            raise HttpError(404, "Artiste introuvable au catalogue.", "deezer_artist_not_found")

    deezer_key = int(target["id"])

    if local is None:
        with app.db() as conn:
            local = db.row(conn.execute(
                "SELECT id, name, name_key, deezer_id, image_url FROM artists WHERE deezer_id = ?",
                (deezer_key,)))
            if local is None:
                local = _local_artist_by_name(conn, target.get("name"))
    if local is not None:
        _store_deezer_artist(app, local["id"], deezer_key, target.get("picture"))

    with app.db() as conn:
        existing = db.row(conn.execute("SELECT * FROM follows WHERE deezer_id = ?", (deezer_key,)))
        if existing is not None:
            if existing["artist_id"] is None and local is not None:
                conn.execute("UPDATE follows SET artist_id = ? WHERE id = ?", (local["id"], existing["id"]))
                existing["artist_id"] = local["id"]
            return _follow_json(existing)

    albums = []
    if client is not None:
        try:
            albums = client.artist_albums(deezer_key, max_albums=RADAR_ALBUMS) or []
        except Exception:
            albums = []
    today = _today()
    dates = [a["release_date"] for a in albums
             if isinstance(a.get("release_date"), str) and a["release_date"] and a["release_date"] <= today]
    last_release = max(dates) if dates else today

    with app.db() as conn:
        existing = db.row(conn.execute("SELECT * FROM follows WHERE deezer_id = ?", (deezer_key,)))
        if existing is not None:
            return _follow_json(existing)
        cursor = conn.execute(
            "INSERT INTO follows (artist_id, name, deezer_id, picture, last_release_date, last_checked_at, created_at) "
            "VALUES (?, ?, ?, ?, ?, NULL, ?)",
            (local["id"] if local else None, target.get("name") or name, deezer_key, target.get("picture"),
             last_release, db.now_iso()),
        )
        row = db.row(conn.execute("SELECT * FROM follows WHERE id = ?", (int(cursor.lastrowid),)))
    return _follow_json(row)


def unfollow(app, follow_id: int) -> None:
    with app.db() as conn:
        cursor = conn.execute("DELETE FROM follows WHERE id = ?", (int(follow_id),))
        if not cursor.rowcount:
            raise HttpError(404, "Abonnement introuvable.", "follow_not_found")


def list_follows(app) -> dict:
    with app.db() as conn:
        rows = conn.execute("SELECT * FROM follows ORDER BY name COLLATE NOCASE, id").fetchall()
        return {"items": [_follow_json(row) for row in rows]}


# ---------------------------------------------------------------- radar

def check_all(app) -> dict:
    today = _today()
    with app.db() as conn:
        follows = db.rows(conn.execute(
            "SELECT * FROM follows ORDER BY COALESCE(last_checked_at, '') ASC, id ASC"))
        known = {int(r[0]) for r in conn.execute("SELECT deezer_album_id FROM radar_releases").fetchall()}

    client = _client(app)
    new_releases: list[dict] = []
    queued = 0
    checked = 0
    budget = MAX_RELEASES_PER_CHECK

    for followed in follows:
        checked += 1
        albums = []
        if client is not None:
            try:
                albums = client.artist_albums(int(followed["deezer_id"]), max_albums=RADAR_ALBUMS) or []
            except Exception:
                albums = []
        baseline = followed.get("last_release_date") or ""
        fresh = [a for a in albums
                 if a.get("id") and isinstance(a.get("release_date"), str)
                 and baseline < a["release_date"] <= today]
        # Oldest first: with a 6-release cap, processing the newest first would push the
        # leftovers behind last_release_date and lose them for good.
        fresh.sort(key=lambda a: (a["release_date"], a.get("title") or "", int(a["id"])))

        advanced: str | None = None
        for album in fresh:
            if budget <= 0:
                break
            album_id = int(album["id"])
            if album_id in known:
                continue
            tracks = []
            if client is not None:
                try:
                    tracks = client.album_tracks(album_id) or []
                except Exception:
                    tracks = []
            tracks = tracks[:MAX_TRACKS_PER_RELEASE]
            release_artist = album.get("artist") or followed["name"]
            release_title = album.get("title") or ""
            queued_at = db.now_iso()
            with app.db() as conn:
                radar_playlist = db.radar_playlist_id(conn)
                cursor = conn.execute(
                    "INSERT OR IGNORE INTO radar_releases (deezer_album_id, follow_id, artist, title, release_date, "
                    "record_type, cover_url, track_count, queued_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (album_id, followed["id"], release_artist, release_title, album["release_date"],
                     album.get("record_type"), album.get("cover"),
                     album.get("nb_tracks") or len(tracks), queued_at),
                )
                if not cursor.rowcount:  # already recorded by a concurrent check
                    continue
                for track in tracks:
                    dlqueue.create_download(
                        conn,
                        source="radar",
                        title=track.get("title"),
                        artist=track.get("artist") or release_artist,
                        album=release_title or track.get("album"),
                        ref_duration=track.get("duration"),
                        isrc=track.get("isrc"),
                        playlist_id=radar_playlist,
                        track_no=track.get("track_position"),
                        disc_no=track.get("disk_number"),
                        year=(album.get("release_date") or "")[:4] or None,
                        thumbnail=album.get("cover"),
                    )
            known.add(album_id)
            budget -= 1
            queued += len(tracks)
            advanced = max(advanced or "", album["release_date"])
            new_releases.append({
                "deezer_album_id": album_id,
                "artist": release_artist,
                "title": release_title,
                "release_date": album["release_date"],
                "record_type": album.get("record_type"),
                "cover": models.image_proxy_url(album.get("cover")),
                "track_count": album.get("nb_tracks") or len(tracks),
                "queued_at": queued_at,
            })

        with app.db() as conn:
            if advanced:
                conn.execute(
                    "UPDATE follows SET last_release_date = ?, last_checked_at = ? WHERE id = ?",
                    (max(followed.get("last_release_date") or "", advanced), db.now_iso(), followed["id"]),
                )
            else:
                conn.execute("UPDATE follows SET last_checked_at = ? WHERE id = ?",
                             (db.now_iso(), followed["id"]))

    if queued:
        app.wake_downloader()
    return {"checked": checked, "new_releases": new_releases, "queued": queued}


def start_check(app) -> dict:
    jobs = app.jobs
    current = jobs.get(RADAR_JOB)
    if current and current.get("status") == "running":
        return current

    state = {"status": "running", "checked": 0, "new_releases": [], "queued": 0,
             "started_at": db.now_iso(), "finished_at": None, "error": None}
    jobs.set(RADAR_JOB, state)

    def run() -> None:
        try:
            result = check_all(app)
            jobs.set(RADAR_JOB, {
                "status": "done",
                "checked": result["checked"],
                "new_releases": result["new_releases"],
                "queued": result["queued"],
                "started_at": state["started_at"],
                "finished_at": db.now_iso(),
                "error": None,
            })
        except Exception as exc:  # the thread must never die silently
            jobs.set(RADAR_JOB, {
                "status": "error",
                "checked": 0,
                "new_releases": [],
                "queued": 0,
                "started_at": state["started_at"],
                "finished_at": db.now_iso(),
                "error": str(exc),
            })

    threading.Thread(target=run, name="melos-radar-check", daemon=True).start()
    return jobs.get(RADAR_JOB) or state


# ---------------------------------------------------------------- retention and views

def apply_retention(app, days: int | None = None) -> dict:
    music_dir = app.music_dir()
    with app.db() as conn:
        retention = _retention_days(conn, days)
        cutoff = (datetime.now(timezone.utc) - timedelta(days=retention)).strftime("%Y-%m-%dT%H:%M:%SZ")
        # Une écoute de passage n'a rien à faire dans la bibliothèque au bout du délai : elle n'est
        # ni aimée, ni importée, ni rangée dans une playlist, et rien ne l'a rafraîchie.
        rows = db.rows(conn.execute(
            f"SELECT t.id FROM tracks t "
            f"WHERE COALESCE(t.liked, 0) = 0 AND t.source <> 'import' "
            f"AND {FRESHNESS_SQL} < ? AND t.id NOT IN ({USER_PLAYLIST_SQL}) "
            # Un titre qui appartient à un album aimé n'est pas une écoute de passage : il reste.
            f"AND COALESCE((SELECT liked FROM albums WHERE id = t.album_id), 0) = 0",
            (cutoff,)))
        liked_rows = db.rows(conn.execute(
            f"SELECT t.id FROM tracks t WHERE t.source = 'radar' AND t.liked = 1 "
            f"AND {FRESHNESS_SQL} < ?",
            (cutoff,)))
        deleted = 0
        for track in rows:
            try:
                result = models.delete_track(conn, int(track["id"]), music_dir, delete_file=True)
            except trash.TrashError as exc:
                # Une corbeille qui refuse n'efface rien : la ligne reste et repassera demain.
                # Le nettoyage continue pour les autres, un fichier bloqué n'arrête pas la rétention.
                log.warning("retention: %s", exc)
                continue
            if result.get("deleted"):
                deleted += 1
    return {"deleted": deleted, "kept_liked": len(liked_rows)}


def radar_view(app) -> dict:
    music_dir = app.music_dir()
    with app.db() as conn:
        playlist_id = db.radar_playlist_id(conn)
        retention = _retention_days(conn)
        ids = playlists.track_ids(conn, playlist_id)
        meta: dict[int, dict] = {}
        if ids:
            for row in conn.execute(
                    f"SELECT id, liked, liked_at, added_at FROM tracks WHERE id IN ({', '.join('?' for _ in ids)})",
                    ids).fetchall():
                meta[row["id"]] = dict(row)
        tracks = models.get_tracks(conn, ids, music_dir)
        last_check = conn.execute("SELECT MAX(last_checked_at) FROM follows").fetchone()[0]
        releases = db.rows(conn.execute(
            "SELECT * FROM radar_releases ORDER BY queued_at DESC, deezer_album_id DESC LIMIT ?",
            (RADAR_RELEASES_SHOWN,)))

    now = datetime.now(timezone.utc)
    enriched: list[dict] = []
    for track in tracks:
        row = meta.get(track["id"], {})
        if row.get("liked"):
            days_left = None
        else:
            stamp = _parse_iso(row.get("liked_at") or row.get("added_at"))
            days_left = retention if stamp is None else retention - (now - stamp).days
        enriched.append({**track, "days_left": days_left})

    jobs = getattr(app, "jobs", None)
    return {
        "playlist_id": playlist_id,
        "retention_days": retention,
        "last_check_at": last_check,
        "job": jobs.get(RADAR_JOB) if jobs is not None else None,
        "tracks": enriched,
        "releases": [_release_json(row) for row in releases],
    }


def discography(app, artist_id: int) -> dict:
    artist_id = int(artist_id)
    with app.db() as conn:
        local = _local_artist(conn, artist_id)
        if local is None:
            raise HttpError(404, "Artiste introuvable.", "artist_not_found")
        local_albums = {row["title_key"]: int(row["id"]) for row in conn.execute(
            "SELECT id, title_key FROM albums WHERE artist_id = ?", (artist_id,)).fetchall()}

    resolved = resolve_deezer_artist(app, artist_id=artist_id)
    if resolved is None:
        return {"artist_id": artist_id, "deezer_id": None, "items": []}
    deezer_id = int(resolved["id"])
    client = _client(app)
    albums = []
    if client is not None:
        try:
            albums = client.artist_albums(deezer_id) or []
        except Exception:
            albums = []

    items = []
    for album in albums:
        title = album.get("title") or ""
        release_date = album.get("release_date") or ""
        key = models.name_key(title)
        album_id = local_albums.get(key) if key else None
        year = int(release_date[:4]) if len(release_date) >= 4 and release_date[:4].isdigit() else None
        items.append({
            "id": album.get("id"),
            "title": title,
            "artist": album.get("artist") or local["name"],
            "artist_id": artist_id,
            "year": year,
            "cover": models.image_proxy_url(album.get("cover")),
            "track_count": album.get("nb_tracks") or 0,
            "duration": 0,
            "added_at": None,
            "release_date": release_date or None,
            "record_type": album.get("record_type"),
            "in_library": album_id is not None,
            "album_id": album_id,
        })
    return {"artist_id": artist_id, "deezer_id": deezer_id, "items": items}
