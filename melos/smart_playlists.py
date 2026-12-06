"""Smart playlists: a stored rule, translated to SQL on every read.

Nothing is materialised. The rule is a small JSON object, so a track imported
later matches at once and a deleted track disappears without a rescan.

Supported rules (all optional, combined with AND):

    artists           list of artist ids
    decade            1990 matches 1990-1999
    year_min          first year, inclusive
    year_max          last year, inclusive
    liked             true keeps liked tracks only
    min_plays         minimum play count
    not_played_days   keep tracks not played during the last N days (never played included)
    max_duration      maximum duration in seconds
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from .db import now_iso
from .http import HttpError
from .models import query_tracks

MAX_NAME = 120

RULE_KEYS = (
    "artists", "decade", "year_min", "year_max", "liked", "min_plays",
    "not_played_days", "max_duration",
)

TRACK_ORDER = (
    "ar.name COLLATE NOCASE, al.title COLLATE NOCASE, t.disc_no, t.track_no, "
    "t.title COLLATE NOCASE"
)


def _invalid(message: str, code: str = "invalid_rule") -> HttpError:
    return HttpError(422, message, code)


def _clean_name(name: Any) -> str:
    name = str(name or "").strip()
    if not name:
        raise HttpError(422, "Donne un nom à la playlist.", "name_required")
    return name[:MAX_NAME]


def _int_rule(value: Any, message: str,
              minimum: int | None = None, maximum: int | None = None) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise _invalid(message)
    if minimum is not None and value < minimum:
        raise _invalid(message)
    if maximum is not None and value > maximum:
        raise _invalid(message)
    return value


def validate_rules(rules: Any) -> dict[str, Any]:
    """Return a normalised rule object, or raise 422 with a French message."""
    if rules is None:
        rules = {}
    if not isinstance(rules, dict):
        raise _invalid("Les règles doivent être un objet JSON.", "rules_required")

    unknown = sorted(set(rules) - set(RULE_KEYS))
    if unknown:
        names = ", ".join(unknown)
        raise _invalid(f"Règle inconnue : {names}.", "unknown_rule")

    clean: dict[str, Any] = {}

    if "artists" in rules:
        artists = rules["artists"]
        if not isinstance(artists, list) or not artists:
            raise _invalid("La règle « artists » attend une liste d’identifiants d’artistes.")
        ids: list[int] = []
        for artist_id in artists:
            if isinstance(artist_id, bool) or not isinstance(artist_id, int) or artist_id < 1:
                raise _invalid("Chaque artiste doit être un identifiant entier positif.")
            if artist_id not in ids:
                ids.append(artist_id)
        clean["artists"] = ids

    if "decade" in rules:
        decade = _int_rule(rules["decade"],
                           "La règle « decade » attend une décennie, par exemple 1990.")
        if decade % 10 or not 1900 <= decade <= 2090:
            raise _invalid("La règle « decade » attend une décennie, par exemple 1990.")
        clean["decade"] = decade

    for key in ("year_min", "year_max"):
        if key in rules:
            clean[key] = _int_rule(rules[key],
                                   f"La règle « {key} » attend une année entière.",
                                   minimum=0, maximum=9999)

    if clean.get("year_min") is not None and clean.get("year_max") is not None \
            and clean["year_min"] > clean["year_max"]:
        raise _invalid("L’année de début doit précéder l’année de fin.", "year_range")

    if "liked" in rules:
        liked = rules["liked"]
        if isinstance(liked, int) and not isinstance(liked, bool) and liked in (0, 1):
            liked = bool(liked)
        if not isinstance(liked, bool):
            raise _invalid("La règle « liked » attend true ou false.")
        clean["liked"] = liked

    if "min_plays" in rules:
        clean["min_plays"] = _int_rule(
            rules["min_plays"],
            "La règle « min_plays » attend un nombre d’écoutes entier positif ou nul.",
            minimum=0)

    if "not_played_days" in rules:
        clean["not_played_days"] = _int_rule(
            rules["not_played_days"],
            "La règle « not_played_days » attend un nombre de jours entier positif ou nul.",
            minimum=0)

    if "max_duration" in rules:
        value = rules["max_duration"]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
            raise _invalid("La règle « max_duration » attend une durée en secondes, supérieure à zéro.")
        clean["max_duration"] = value

    return clean


def _rules_of(row: sqlite3.Row | dict) -> dict[str, Any]:
    try:
        rules = json.loads(row["rules"])
    except (KeyError, TypeError, ValueError):
        return {}
    return rules if isinstance(rules, dict) else {}


def _where(rules: dict[str, Any]) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []

    if rules.get("artists"):
        marks = ", ".join("?" for _ in rules["artists"])
        clauses.append(f"t.artist_id IN ({marks})")
        params.extend(rules["artists"])

    if "decade" in rules:
        start = int(rules["decade"])
        clauses.append("COALESCE(t.year, al.year) BETWEEN ? AND ?")
        params.extend([start, start + 9])

    if "year_min" in rules:
        clauses.append("COALESCE(t.year, al.year) >= ?")
        params.append(rules["year_min"])

    if "year_max" in rules:
        clauses.append("COALESCE(t.year, al.year) <= ?")
        params.append(rules["year_max"])

    if rules.get("liked"):
        clauses.append("t.liked = 1")

    if "min_plays" in rules:
        clauses.append("t.play_count >= ?")
        params.append(rules["min_plays"])

    if "not_played_days" in rules:
        cutoff = (datetime.now(timezone.utc)
                  - timedelta(days=int(rules["not_played_days"]))).strftime("%Y-%m-%dT%H:%M:%SZ")
        clauses.append("(t.last_played_at IS NULL OR t.last_played_at < ?)")
        params.append(cutoff)

    if "max_duration" in rules:
        clauses.append("t.duration IS NOT NULL AND t.duration <= ?")
        params.append(rules["max_duration"])

    return " AND ".join(clauses), params


def _count(conn: sqlite3.Connection, rules: dict[str, Any]) -> int:
    where, params = _where(rules)
    sql = "SELECT COUNT(*) FROM tracks t LEFT JOIN albums al ON al.id = t.album_id"
    if where:
        sql += f" WHERE {where}"
    return int(conn.execute(sql, params).fetchone()[0])


def tracks_for_rules(conn: sqlite3.Connection, rules: dict[str, Any], music_dir) -> list[dict]:
    where, params = _where(rules)
    return query_tracks(conn, where, params, order=TRACK_ORDER, music_dir=music_dir)


def playlist_json(conn: sqlite3.Connection, row: sqlite3.Row | dict) -> dict[str, Any]:
    d = dict(row)
    rules = _rules_of(d)
    return {
        "id": d["id"],
        "name": d["name"],
        "rules": rules,
        "track_count": _count(conn, rules),
        "created_at": d["created_at"],
    }


def get_row(conn: sqlite3.Connection, playlist_id: int) -> dict:
    r = conn.execute("SELECT * FROM smart_playlists WHERE id = ?", (playlist_id,)).fetchone()
    if r is None:
        raise HttpError(404, "Playlist à règles introuvable.", "smart_playlist_not_found")
    return dict(r)


def get(conn: sqlite3.Connection, playlist_id: int) -> dict:
    return playlist_json(conn, get_row(conn, playlist_id))


def list_playlists(conn: sqlite3.Connection) -> list[dict]:
    return [playlist_json(conn, r) for r in conn.execute(
        "SELECT * FROM smart_playlists ORDER BY created_at DESC, id DESC").fetchall()]


def create(conn: sqlite3.Connection, name: Any, rules: Any) -> dict:
    clean_rules = validate_rules(rules)
    cur = conn.execute(
        "INSERT INTO smart_playlists (name, rules, created_at) VALUES (?, ?, ?)",
        (_clean_name(name), json.dumps(clean_rules, ensure_ascii=False), now_iso()),
    )
    return get(conn, int(cur.lastrowid))


def rename(conn: sqlite3.Connection, playlist_id: int, name: Any) -> dict:
    get_row(conn, playlist_id)
    conn.execute("UPDATE smart_playlists SET name = ? WHERE id = ?",
                 (_clean_name(name), playlist_id))
    return get(conn, playlist_id)


def set_rules(conn: sqlite3.Connection, playlist_id: int, rules: Any) -> dict:
    get_row(conn, playlist_id)
    clean_rules = validate_rules(rules)
    conn.execute("UPDATE smart_playlists SET rules = ? WHERE id = ?",
                 (json.dumps(clean_rules, ensure_ascii=False), playlist_id))
    return get(conn, playlist_id)


def delete(conn: sqlite3.Connection, playlist_id: int) -> None:
    get_row(conn, playlist_id)
    conn.execute("DELETE FROM smart_playlists WHERE id = ?", (playlist_id,))


def tracks(app, playlist_id: int) -> list[dict]:
    """Matching tracks, computed now, so the playlist is always current."""
    music_dir = app.music_dir()
    with app.db() as conn:
        rules = _rules_of(get_row(conn, playlist_id))
        return tracks_for_rules(conn, rules, music_dir)
