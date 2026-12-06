"""Listening history: recent plays and the playlist of a period.

`listens(app, limit=50, before=None)` returns plays newest first, each enriched with its track.
Two consecutive plays of the same track collapse into one entry (the newest). `before` is the
opaque `next_before` cursor of the previous page, so pages never overlap and no duplicate track
sits across a page boundary.

`as_playlist(app, days=30, name=None)` creates, or finds by name, the playlist of the tracks
played over the last `days` days: one entry per track, in order of first listen.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from . import playlists
from .http import HttpError
from .models import get_tracks

DEFAULT_LIMIT = 50
MAX_LIMIT = 200
MAX_DAYS = 3650


def _clean_limit(value: Any) -> int:
    try:
        limit = int(value)
    except (TypeError, ValueError) as exc:
        raise HttpError(422, "Limite invalide.", "limit_invalid") from exc
    if limit < 1:
        raise HttpError(422, "La limite doit être un nombre positif.", "limit_invalid")
    return min(limit, MAX_LIMIT)


def _clean_days(value: Any) -> int:
    try:
        days = int(value)
    except (TypeError, ValueError) as exc:
        raise HttpError(422, "Période invalide.", "days_invalid") from exc
    if not 1 <= days <= MAX_DAYS:
        raise HttpError(422, "La période doit être comprise entre 1 et 3650 jours.", "days_invalid")
    return days


def _parse_cursor(before: Any) -> tuple[str, int]:
    """`<played_at>|<play id>`; the timestamp is kept verbatim so any stored format round-trips."""
    text = str(before).strip()
    played_at, sep, raw_id = text.rpartition("|")
    try:
        play_id = int(raw_id)
    except (TypeError, ValueError):
        play_id = 0
    if not sep or not played_at or play_id < 1:
        raise HttpError(422, "Curseur d’historique invalide.", "before_invalid")
    return played_at, play_id


def _cursor(row: dict) -> str:
    return f"{row['played_at']}|{row['id']}"


def listens(app, limit: int = DEFAULT_LIMIT, before: str | None = None) -> dict[str, Any]:
    limit = _clean_limit(limit)
    cursor = _parse_cursor(before) if before else None
    # The window ranks every play, then consecutive duplicates are dropped before LIMIT, so the
    # same track can be the last item of a page and the first of a cursor-filtered query only if
    # the duplicate would have been shown twice: it never is.
    sql = """
        WITH ordered AS (
            SELECT p.id, p.track_id, p.played_at, p.seconds, p.completed,
                   LAG(p.track_id) OVER (ORDER BY p.played_at DESC, p.id DESC) AS previous_track_id
            FROM plays p
        )
        SELECT id, track_id, played_at, seconds, completed
        FROM ordered
        WHERE (previous_track_id IS NULL OR previous_track_id <> track_id)"""
    params: list[Any] = []
    if cursor:
        sql += " AND (played_at < ? OR (played_at = ? AND id < ?))"
        params.extend((cursor[0], cursor[0], cursor[1]))
    sql += " ORDER BY played_at DESC, id DESC LIMIT ?"
    params.append(limit + 1)
    with app.db() as conn:
        rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
        has_more = len(rows) > limit
        rows = rows[:limit]
        next_before = _cursor(rows[-1]) if has_more and rows else None
        # Un titre supprimé laisse sa trace d'écoute détachée (track_id NULL) : elle ne doit ni
        # casser l'écran ni disparaître du bilan annuel, elle n'a simplement plus de morceau à jouer.
        ids = [r["track_id"] for r in rows if r["track_id"] is not None]
        found = {t["id"]: t for t in get_tracks(conn, ids, app.music_dir())}
    items = [{
        "id": row["id"],
        "played_at": row["played_at"],
        "seconds": float(row["seconds"] or 0),
        "completed": bool(row["completed"]),
        "track": found[row["track_id"]],
    } for row in rows if row["track_id"] in found]
    return {"items": items, "next_before": next_before}


def _period_start(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _default_name(days: int) -> str:
    return "Écoutes du jour" if days == 1 else f"Écoutes des {days} derniers jours"


def _description(days: int, count: int) -> str:
    when = "aujourd’hui" if days == 1 else f"ces {days} derniers jours"
    return f"Les {count} morceaux écoutés {when}, dans l’ordre de première écoute."


def as_playlist(app, days: int = 30, name: str | None = None) -> dict[str, Any]:
    days = _clean_days(days)
    start = _period_start(days)
    with app.db() as conn:
        ids = [int(r[0]) for r in conn.execute(
            """SELECT p.track_id FROM plays p JOIN tracks t ON t.id = p.track_id
               WHERE p.played_at >= ?
               GROUP BY p.track_id ORDER BY MIN(p.played_at), p.track_id""", (start,)).fetchall()]
        if not ids:
            raise HttpError(422, "Aucune écoute sur la période.", "period_empty")
        name = (str(name).strip() if name else "") or _default_name(days)
        name = name[:playlists.MAX_NAME]
        existing = conn.execute(
            "SELECT id FROM playlists WHERE kind = 'user' AND name = ? ORDER BY id LIMIT 1",
            (name,)).fetchone()
        if existing:
            playlist_id = int(existing[0])
            count = conn.execute("SELECT COUNT(*) FROM playlist_tracks WHERE playlist_id = ?",
                                 (playlist_id,)).fetchone()[0]
            return {"playlist_id": playlist_id, "created": False, "tracks": count}
        playlist_id = playlists.create(conn, name, ids, _description(days, len(ids)))
    return {"playlist_id": playlist_id, "created": True, "tracks": len(ids)}
