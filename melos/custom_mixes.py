"""Custom mixes: liked tracks of chosen artists, rebuilt every day, never downloaded or copied.

A custom mix is only a name and a list of artists (custom_mixes / custom_mix_artists). Its tracks are
computed on read from the library, so nothing is duplicated and a like added today appears in the mix
at once.

Contract:
    list_mixes(app) -> {"day", "items": [CustomMixSummary]}
    create(app, name, artist_ids) -> CustomMixSummary
    rename(app, mix_id, name) -> CustomMixSummary
    delete(app, mix_id) -> None
    detail(app, mix_id, day=None) -> {"mix": CustomMixSummary, "tracks": [Track]}
    tracks(app, mix_id, day) -> {"day", "fallback", "tracks": [Track]}

    CustomMixSummary = {id, name, created_at, day, artists: [{id, name}], track_count, duration,
                        covers: [≤4 cover urls], fallback}

Rules:
- Selection = every liked track of the chosen artists, shuffled with random.Random(f"{day}:{mix_id}").
  Same day and mix: same order. Another day: another order as soon as the library has two tracks.
- A mix with fewer than five liked tracks is completed with played tracks of the same artists, up to
  five, and fallback is true. fallback otherwise stays false.
- No track appears twice, and no track ever leaves the library.
"""
from __future__ import annotations

import random
import sqlite3
from typing import Any, Iterable

from . import models
from .db import now_iso
from .http import HttpError
from .scheduler import local_day

MAX_NAME = 60
MIN_LIKED = 5


# ---------------------------------------------------------------- helpers

def _clean_name(name: Any) -> str:
    text = str(name or "").strip()
    if not text:
        raise HttpError(422, "Donne un nom à ce mix.", "name_required")
    return text[:MAX_NAME]


def _clean_artists(conn: sqlite3.Connection, artist_ids: Any) -> list[int]:
    if not isinstance(artist_ids, (list, tuple)):
        raise HttpError(422, "artist_ids doit être une liste.", "artist_ids_invalid")
    ids: list[int] = []
    for raw in artist_ids:
        try:
            artist_id = int(raw)
        except (TypeError, ValueError):
            raise HttpError(422, "Identifiant d’artiste invalide.", "artist_id_invalid")
        if artist_id not in ids:
            ids.append(artist_id)
    if not ids:
        raise HttpError(422, "Choisis au moins un artiste.", "artist_required")
    marks = ",".join("?" for _ in ids)
    found = {int(r[0]) for r in conn.execute(f"SELECT id FROM artists WHERE id IN ({marks})", ids).fetchall()}
    missing = [artist_id for artist_id in ids if artist_id not in found]
    if missing:
        raise HttpError(422, f"Artiste inconnu : {missing[0]}.", "artist_not_found")
    return ids


def _row(conn: sqlite3.Connection, mix_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM custom_mixes WHERE id = ?", (int(mix_id),)).fetchone()
    if row is None:
        raise HttpError(404, "Mix personnalisé introuvable.", "custom_mix_not_found")
    return row


def _artist_ids(conn: sqlite3.Connection, mix_id: int) -> list[int]:
    return [int(r[0]) for r in conn.execute(
        "SELECT artist_id FROM custom_mix_artists WHERE mix_id = ? ORDER BY artist_id", (mix_id,)).fetchall()]


def _artists(conn: sqlite3.Connection, mix_id: int) -> list[dict]:
    rows = conn.execute(
        """SELECT ar.id, ar.name FROM custom_mix_artists cma
           JOIN artists ar ON ar.id = cma.artist_id
           WHERE cma.mix_id = ? ORDER BY ar.name_key""", (mix_id,)).fetchall()
    return [{"id": r["id"], "name": r["name"]} for r in rows]


def _selection(conn: sqlite3.Connection, mix_id: int, day: str) -> tuple[list[int], bool]:
    """Ids of the mix for this day, in a deterministic order, and whether played tracks completed it."""
    artist_ids = _artist_ids(conn, mix_id)
    if not artist_ids:
        return [], False
    marks = ",".join("?" for _ in artist_ids)
    liked = [int(r[0]) for r in conn.execute(
        f"SELECT id FROM tracks WHERE liked = 1 AND artist_id IN ({marks}) ORDER BY id", artist_ids).fetchall()]
    fallback = len(liked) < MIN_LIKED
    picked = list(liked)
    rng = random.Random(f"{day}:{mix_id}")
    if fallback:
        chosen = set(picked)
        played = [int(r[0]) for r in conn.execute(
            f"SELECT id FROM tracks WHERE play_count > 0 AND artist_id IN ({marks}) ORDER BY id",
            artist_ids).fetchall() if r[0] not in chosen]
        rng.shuffle(played)
        picked.extend(played[:max(0, MIN_LIKED - len(picked))])
    rng.shuffle(picked)
    return list(dict.fromkeys(picked)), fallback


# ---------------------------------------------------------------- serialisation

def _summary(conn: sqlite3.Connection, row: sqlite3.Row, day: str, tracks: list[dict], fallback: bool) -> dict:
    covers: list[str] = []
    for track in tracks:
        cover = track.get("cover")
        if cover and cover not in covers:
            covers.append(cover)
    return {
        "id": row["id"],
        "name": row["name"],
        "created_at": row["created_at"],
        "day": day,
        "artists": _artists(conn, row["id"]),
        "track_count": len(tracks),
        "duration": sum(track.get("duration") or 0 for track in tracks),
        "covers": covers[:4],
        "fallback": fallback,
    }


def _summary_for(app, conn: sqlite3.Connection, row: sqlite3.Row, day: str) -> dict:
    ids, fallback = _selection(conn, row["id"], day)
    return _summary(conn, row, day, models.get_tracks(conn, ids, app.music_dir()), fallback)


# ---------------------------------------------------------------- public API

def list_mixes(app) -> dict:
    day = local_day()
    with app.db() as conn:
        rows = conn.execute("SELECT * FROM custom_mixes ORDER BY created_at, id").fetchall()
        return {"day": day, "items": [_summary_for(app, conn, row, day) for row in rows]}


def create(app, name: Any, artist_ids: Any) -> dict:
    day = local_day()
    with app.db() as conn:
        clean_name = _clean_name(name)
        ids = _clean_artists(conn, artist_ids)
        cur = conn.execute("INSERT INTO custom_mixes (name, created_at) VALUES (?, ?)", (clean_name, now_iso()))
        mix_id = int(cur.lastrowid)
        conn.executemany("INSERT INTO custom_mix_artists (mix_id, artist_id) VALUES (?, ?)",
                         [(mix_id, artist_id) for artist_id in ids])
        row = conn.execute("SELECT * FROM custom_mixes WHERE id = ?", (mix_id,)).fetchone()
        return _summary_for(app, conn, row, day)


def rename(app, mix_id: int, name: Any) -> dict:
    day = local_day()
    with app.db() as conn:
        _row(conn, mix_id)
        conn.execute("UPDATE custom_mixes SET name = ? WHERE id = ?", (_clean_name(name), int(mix_id)))
        row = _row(conn, mix_id)
        return _summary_for(app, conn, row, day)


def delete(app, mix_id: int) -> None:
    with app.db() as conn:
        _row(conn, mix_id)
        # custom_mix_artists rows follow through ON DELETE CASCADE.
        conn.execute("DELETE FROM custom_mixes WHERE id = ?", (int(mix_id),))


def tracks(app, mix_id: int, day: str | None = None) -> dict:
    day = str(day or local_day())
    music_dir = app.music_dir()
    with app.db() as conn:
        row = _row(conn, mix_id)
        ids, fallback = _selection(conn, row["id"], day)
        return {"day": day, "fallback": fallback, "tracks": models.get_tracks(conn, ids, music_dir)}


def detail(app, mix_id: int, day: str | None = None) -> dict:
    day = str(day or local_day())
    music_dir = app.music_dir()
    with app.db() as conn:
        row = _row(conn, mix_id)
        ids, fallback = _selection(conn, row["id"], day)
        found = models.get_tracks(conn, ids, music_dir)
        return {"mix": _summary(conn, row, day, found, fallback), "tracks": found}
