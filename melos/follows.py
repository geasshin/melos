"""Liked artists under the Radar, Deezer new releases, the Radar playlist and its 30-day retention.
OWNER: lot « mix et suivi ».

Schema 16 (decision of 9 December 2026): there is no subscription of its own any more. Liking an
artist (`artists.liked`) puts it in the library AND under the Radar; the Radar reads that state and
keeps only its bookmarks on the artist row (`radar_release_date`, `radar_checked_at`).

Contract (see docs/contrat.md § Suivi et radar):

    resolve_deezer_artist(app, artist_id: int | None = None, name: str | None = None) -> dict | None
        Best Deezer artist for a library artist (exact name_key match first, then most fans).
        Stores artists.deezer_id and artists.image_url when found.
    set_artist_like(app, artist_id, liked: bool) -> {"artist": Artist}
        like: liked = 1, liked_at = now (kept when already liked), then, outside any connection,
        the Radar bookmark: radar_release_date = the newest EXISTING release, so the back catalogue
        is never treated as new. A silent catalogue leaves it NULL and check_all sets it first.
        unlike: liked = 0, the bookmarks are cleared and the artist's radar_releases rows go.
        Never fails on the network: the heart works offline.
    liked_artists(app) -> [Artist + {"last_release_date"}]   # name order
    check_all(app) -> {"checked", "new_releases": [Release], "queued": int}
        Runs under JobBoard 'radar'. For each liked artist: resolve its Deezer id when missing,
        artist_albums(); a first pass only sets the bookmark; then fresh = release_date >
        radar_release_date (and ≤ today); cap 6 releases per check overall, 12 tracks per release;
        record radar_releases rows (never queue the same deezer album twice); queue each track
        with dlqueue.create_download(source='radar', playlist_id=db.radar_playlist_id(conn),
        title, artist, album, ref_duration=Deezer duration, isrc); then app.wake_downloader();
        advance radar_release_date and radar_checked_at. An artist unliked during the check
        gets nothing queued.
    start_check(app) -> dict          # same in a thread, returns JobBoard 'radar' state
    apply_retention(app, days: int | None = None) -> {"deleted": int, "kept_liked": int}
        For every passing listen older than `days` (setting 'radar_days', default 30): liked = 0,
        source <> 'import', in no playlist of kind 'user', and a freshness
        MAX(liked_at, added_at, last_played_at) older than the delay. The file goes to the Mac's
        Trash and the row is deleted via models.delete_track(delete_file=True).
        A like, an import, a place in a user playlist or a liked album keeps the track; a recent
        listen restarts the delay. kept_liked counts the liked radar tracks the rule spares. The file
        guard of models.can_delete_file still decides whether the file goes with the row.
    radar_view(app) -> {"playlist_id", "retention_days", "last_check_at", "job": JobBoard state|None,
                        "tracks": [Track + {"days_left": int|None}], "releases": [Release] (latest 30),
                        "artists": liked_artists(app)}
        days_left reads the retention's own rule (EXPIRING_SQL, FRESHNESS_SQL): the delay minus the
        whole days since the freshness, None for a track the retention will never take.
    discography(app, artist_id) -> {"artist_id", "deezer_id", "items": [Album + {"in_library": bool,
                                    "album_id": int|None, "cover": proxied url}]}

    Release = {deezer_album_id, artist, title, release_date, record_type, cover (proxied url), track_count, queued_at}
"""
from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone

from . import db, dlqueue, models, playlists, retired, trash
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
# Ce que la rétention finira par prendre si rien ne le rafraîchit : une écoute de passage, ni aimée,
# ni importée, ni rangée dans une playlist à soi, ni dans un album aimé (ce n'est plus une écoute de
# passage). La rétention et le délai affiché par le Radar lisent cette seule règle.
# Un titre retiré n'en fait pas partie : il attend dans la Corbeille, qui a sa propre horloge de
# trente jours (`retired.purge`). Sans cette clause, un titre téléchargé aimé de longue date puis
# retiré serait effacé au balayage suivant, le jour même du retrait.
EXPIRING_SQL = ("COALESCE(t.liked, 0) = 0 AND t.removed_at IS NULL AND t.source <> 'import' "
                f"AND t.id NOT IN ({USER_PLAYLIST_SQL}) "
                "AND COALESCE((SELECT liked FROM albums WHERE id = t.album_id), 0) = 0")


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


# ---------------------------------------------------------------- liked artists

def _artist_payload(conn, artist_id: int) -> dict:
    row = conn.execute(models.ARTIST_SELECT_WITHOUT_TRACKS + " WHERE ar.id = ? GROUP BY ar.id",
                       (int(artist_id),)).fetchone()
    return models.artist_json(row)


def _newest_release(albums: list[dict], today: str) -> str:
    """Le repère du Radar : la sortie la plus récente déjà parue, sinon aujourd’hui."""
    dates = [a["release_date"] for a in albums
             if isinstance(a.get("release_date"), str) and a["release_date"] and a["release_date"] <= today]
    return max(dates) if dates else today


def _set_bookmark(app, artist_id: int, release_date: str) -> None:
    """Pose le premier repère, seulement si l’artiste est toujours aimé et n’en a pas encore."""
    with app.db() as conn:
        conn.execute(
            "UPDATE artists SET radar_release_date = ? "
            "WHERE id = ? AND liked = 1 AND radar_release_date IS NULL",
            (release_date, int(artist_id)))


def _watch(app, artist_id: int) -> None:
    """Le Radar commence à surveiller un artiste qu’on vient d’aimer : son identifiant de catalogue
    et son repère. Tout se fait hors connexion SQLite, et rien n’échoue : un catalogue muet laisse
    le repère vide, et le premier passage du Radar le posera avant de chercher des nouveautés.
    """
    with app.db() as conn:
        row = db.row(conn.execute(
            "SELECT deezer_id, radar_release_date FROM artists WHERE id = ?", (int(artist_id),)))
    if row is None or row["radar_release_date"]:
        return
    deezer_id = row["deezer_id"]
    if deezer_id is None:
        found = resolve_deezer_artist(app, artist_id=artist_id)
        deezer_id = found["id"] if found else None
    client = _client(app)
    if deezer_id is None or client is None:
        return
    try:
        albums = client.artist_albums(int(deezer_id), max_albums=RADAR_ALBUMS) or []
    except Exception:
        return
    _set_bookmark(app, artist_id, _newest_release(albums, _today()))


def set_artist_like(app, artist_id: int, liked: bool) -> dict:
    artist_id = int(artist_id)
    with app.db() as conn:
        row = conn.execute("SELECT liked FROM artists WHERE id = ?", (artist_id,)).fetchone()
        if row is None:
            raise HttpError(404, "Artiste introuvable.", "artist_not_found")
        if liked:
            # Aimer deux fois garde la date du premier cœur : c’est la date de suivi.
            conn.execute("UPDATE artists SET liked = 1, liked_at = CASE WHEN liked = 1 AND liked_at "
                         "IS NOT NULL THEN liked_at ELSE ? END WHERE id = ?", (db.now_iso(), artist_id))
        else:
            # Ne plus l’aimer le retire aussi du Radar : repères effacés, sorties repérées oubliées.
            # Un nouveau cœur reposera un repère neuf, donc rien d’ancien ne repassera pour neuf.
            conn.execute("UPDATE artists SET liked = 0, radar_release_date = NULL, "
                         "radar_checked_at = NULL WHERE id = ?", (artist_id,))
            conn.execute("DELETE FROM radar_releases WHERE artist_id = ?", (artist_id,))
    if liked:
        _watch(app, artist_id)
    with app.db() as conn:
        return {"artist": _artist_payload(conn, artist_id)}


def liked_artists(app) -> list[dict]:
    with app.db() as conn:
        rows = conn.execute(
            models.ARTIST_SELECT_WITHOUT_TRACKS.replace(
                "ar.liked, ar.liked_at,", "ar.liked, ar.liked_at, ar.radar_release_date,")
            + " WHERE ar.liked = 1 GROUP BY ar.id ORDER BY ar.name_key, ar.id").fetchall()
    return [{**models.artist_json(row), "last_release_date": row["radar_release_date"]} for row in rows]


# ---------------------------------------------------------------- radar

def check_all(app) -> dict:
    today = _today()
    with app.db() as conn:
        # Le Radar surveille les artistes aimés, et seulement eux : il n’a pas de liste à lui.
        watched = db.rows(conn.execute(
            "SELECT id, name, deezer_id, radar_release_date, radar_checked_at FROM artists "
            "WHERE liked = 1 ORDER BY COALESCE(radar_checked_at, '') ASC, id ASC"))
        known = {int(r[0]) for r in conn.execute("SELECT deezer_album_id FROM radar_releases").fetchall()}

    client = _client(app)
    new_releases: list[dict] = []
    queued = 0
    checked = 0
    budget = MAX_RELEASES_PER_CHECK

    for followed in watched:
        checked += 1
        deezer_id = followed["deezer_id"]
        if deezer_id is None:
            found = resolve_deezer_artist(app, artist_id=followed["id"])
            deezer_id = found["id"] if found else None
        albums: list[dict] | None = None  # None : le catalogue n’a pas répondu
        if client is not None and deezer_id is not None:
            try:
                albums = client.artist_albums(int(deezer_id), max_albums=RADAR_ALBUMS) or []
            except Exception:
                albums = None
        baseline = followed.get("radar_release_date") or ""
        if not baseline:
            # Premier passage (cœur posé sans catalogue joignable) : le repère d’abord, jamais
            # le catalogue entier en file. Sans réponse du catalogue, le repère attend le suivant.
            if albums is not None:
                _set_bookmark(app, followed["id"], _newest_release(albums, today))
            with app.db() as conn:
                conn.execute("UPDATE artists SET radar_checked_at = ? WHERE id = ? AND liked = 1",
                             (db.now_iso(), followed["id"]))
            continue
        fresh = [a for a in albums or []
                 if a.get("id") and isinstance(a.get("release_date"), str)
                 and baseline < a["release_date"] <= today]
        # Oldest first: with a 6-release cap, processing the newest first would push the
        # leftovers behind radar_release_date and lose them for good.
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
                still = conn.execute("SELECT liked FROM artists WHERE id = ?", (followed["id"],)).fetchone()
                if still is None or not still["liked"]:
                    break  # plus aimé pendant la vérification : rien en file pour lui
                radar_playlist = db.radar_playlist_id(conn)
                cursor = conn.execute(
                    "INSERT OR IGNORE INTO radar_releases (deezer_album_id, artist_id, artist, title, release_date, "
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
                    "UPDATE artists SET radar_release_date = ?, radar_checked_at = ? "
                    "WHERE id = ? AND liked = 1",
                    (max(baseline, advanced), db.now_iso(), followed["id"]),
                )
            else:
                conn.execute("UPDATE artists SET radar_checked_at = ? WHERE id = ? AND liked = 1",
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
            f"SELECT t.id FROM tracks t WHERE {EXPIRING_SQL} AND {FRESHNESS_SQL} < ?", (cutoff,)))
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
    # La Corbeille trente jours se vide dans le même passage, une fois la première connexion fermée :
    # une seule horloge pour tout ce qui expire, plutôt qu'un second planificateur à tenir à jour.
    swept = retired.purge(app)
    return {"deleted": deleted, "kept_liked": len(liked_rows), "trash_deleted": swept["deleted"]}


def radar_view(app) -> dict:
    music_dir = app.music_dir()
    with app.db() as conn:
        playlist_id = db.radar_playlist_id(conn)
        retention = _retention_days(conn)
        ids = playlists.track_ids(conn, playlist_id)
        meta: dict[int, dict] = {}
        if ids:
            for row in conn.execute(
                    f"SELECT t.id, {FRESHNESS_SQL} AS fresh, ({EXPIRING_SQL}) AS expiring FROM tracks t "
                    f"WHERE t.id IN ({', '.join('?' for _ in ids)})", ids).fetchall():
                meta[row["id"]] = dict(row)
        tracks = sorted(models.get_tracks(conn, ids, music_dir),
                        key=lambda t: (t.get("added_at") or "", t["id"]), reverse=True)
        last_check = conn.execute(
            "SELECT MAX(radar_checked_at) FROM artists WHERE liked = 1").fetchone()[0]
        releases = db.rows(conn.execute(
            "SELECT * FROM radar_releases ORDER BY queued_at DESC, deezer_album_id DESC LIMIT ?",
            (RADAR_RELEASES_SHOWN,)))

    now = datetime.now(timezone.utc)
    enriched: list[dict] = []
    for track in tracks:
        row = meta.get(track["id"], {})
        if not row.get("expiring"):
            days_left = None  # la rétention ne le prendra pas : aimé, rangé dans une playlist, album aimé
        else:
            # Même fraîcheur que la rétention : un like, un ajout ou une écoute relancent le délai.
            stamp = _parse_iso(row.get("fresh"))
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
        "artists": liked_artists(app),
    }


def discography(app, artist_id: int) -> dict:
    artist_id = int(artist_id)
    with app.db() as conn:
        local = _local_artist(conn, artist_id)
        if local is None:
            raise HttpError(404, "Artiste introuvable.", "artist_not_found")
        # Les albums de la bibliothèque qui sont à lui : rangés sous son nom, ou dont il est un artiste
        # principal (C-49). À titre égal, celui qui est rangé sous lui passe devant.
        local_albums: dict[str, int] = {}
        for row in conn.execute(
                "SELECT al.id, al.title_key, al.artist_id FROM albums al WHERE "
                + models.ALBUM_OF_ARTIST + " ORDER BY (al.artist_id = ?) DESC, al.id",
                (artist_id, artist_id, artist_id)).fetchall():
            local_albums.setdefault(row["title_key"], int(row["id"]))
        # Les albums d’autres artistes qui portent un titre de sa discographie : candidats à vérifier
        # par la fiche du catalogue, plus bas, hors de toute connexion.
        others: dict[str, list[dict]] = {}
        for row in conn.execute(
                "SELECT al.id, al.title_key, ar.name_key, ar.deezer_id FROM albums al "
                "JOIN artists ar ON ar.id = al.artist_id WHERE al.artist_id <> ?", (artist_id,)).fetchall():
            others.setdefault(row["title_key"], []).append(dict(row))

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

    matched = _match_by_credits(app, client, albums, local_albums, others)

    items = []
    for album in albums:
        title = album.get("title") or ""
        release_date = album.get("release_date") or ""
        key = models.name_key(title)
        album_id = local_albums.get(key) if key else None
        if album_id is None and album.get("id") is not None:
            album_id = matched.get(int(album["id"]))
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


# Vérifications par fiche au plus, par discographie : chacune est une requête au catalogue (en cache
# ensuite). Au-delà, l’album sera reconnu quand la tâche de fond aura lu ses crédits.
CREDIT_CHECKS = 8


def _match_by_credits(app, client, albums: list[dict], local_albums: dict[str, int],
                      others: dict[str, list[dict]]) -> dict[int, int]:
    """Les albums de la discographie rangés en bibliothèque sous un autre de leurs artistes.

    REPLICA 2 figure dans la discographie de Huntrill, mais la bibliothèque le range sous Hologram
    Lo’, l’artiste de ses titres. Un titre égal ne suffit pas (deux artistes peuvent sortir un
    « Greatest Hits ») : la fiche du catalogue doit nommer l’artiste de l’album local parmi ses
    artistes principaux. Les crédits lus sont retenus, la visite suivante n’a plus rien à vérifier.
    Rend {identifiant Deezer de l’album: album local}."""
    from . import credits

    if client is None:
        return {}
    found: dict[int, int] = {}
    checks = 0
    for album in albums:
        key = models.name_key(album.get("title") or "")
        deezer_album_id = album.get("id")
        if not key or deezer_album_id is None or key in local_albums or key not in others:
            continue
        if checks >= CREDIT_CHECKS:
            break
        checks += 1
        try:
            data = client.album(int(deezer_album_id))
        except Exception as exc:  # noqa: BLE001 - un catalogue muet laisse la tuile telle quelle
            log.info("discography: album %s unreadable: %s", deezer_album_id, exc)
            continue
        people = credits.main_artists(data)
        keys = {p["name_key"] for p in people}
        ids = {p["deezer_id"] for p in people if p["deezer_id"]}
        for candidate in others[key]:
            if candidate["name_key"] in keys or (candidate["deezer_id"] and candidate["deezer_id"] in ids):
                found[int(deezer_album_id)] = int(candidate["id"])
                credits.record(app, candidate["id"], data)
                break
    return found
