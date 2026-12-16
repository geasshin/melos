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
    tracks(app, mix_id, day) -> {"day", "tracks": [Track]}
    set_image(app, mix_id, data) -> {"mix": CustomMixSummary}
    clear_image(app, mix_id) -> {"mix": CustomMixSummary}

    CustomMixSummary = {id, name, created_at, day, artists: [{id, name}], track_count, duration,
                        covers: [≤4 cover urls], image: url|null, pictures: [≤4 artist photo urls]}

Rules:
- Selection = every liked track of the chosen artists, shuffled with random.Random(f"{day}:{mix_id}").
  Same day and mix: same order. Another day: another order as soon as the library has two tracks.
- A mix holds only liked tracks of the chosen artists, never played-but-unliked ones: a mix with two
  likes has two tracks. The order is deterministic for a given day and reshuffles the next day.
- No track appears twice, and no track ever leaves the library.
- `pictures` are the photos of the mix's artists, proxied by the Mac like every remote image; the
  client assembles the mosaic. `image` is the picture chosen by hand, if any, and wins over it.
"""
from __future__ import annotations

import logging
import random
import sqlite3
from typing import Any, Iterable

from . import covers, models
from .db import now_iso
from .http import HttpError
from .scheduler import local_day

log = logging.getLogger("melos.custom_mixes")

MAX_NAME = 60
MAX_PICTURES = 4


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


def _selection(conn: sqlite3.Connection, mix_id: int, day: str) -> list[int]:
    """Ids of the liked tracks of the chosen artists, in a deterministic order for that day.

    Only likes count: a track merely played is not part of the mix. A mix with two likes has two
    tracks, even if the artist has many more. A muted track is left out (it is not proposed
    anywhere), and comes back when unmuted.
    """
    artist_ids = _artist_ids(conn, mix_id)
    if not artist_ids:
        return []
    marks = ",".join("?" for _ in artist_ids)
    # Les titres d’un album dont l’artiste est un artiste principal comptent pour lui (C-49).
    picked = [int(r[0]) for r in conn.execute(
        f"SELECT id FROM tracks WHERE liked = 1 AND muted = 0 AND id IN "
        f"(SELECT track_id FROM track_artists WHERE artist_id IN ({marks})) ORDER BY id",
        artist_ids).fetchall()]
    random.Random(f"{day}:{mix_id}").shuffle(picked)
    return list(dict.fromkeys(picked))


# ---------------------------------------------------------------- serialisation

def _pictures(conn: sqlite3.Connection, mix_id: int) -> list[str]:
    """Photos des artistes du mix, proxifiées comme toute image distante, quatre au plus."""
    rows = conn.execute(
        """SELECT ar.image_url FROM custom_mix_artists cma
           JOIN artists ar ON ar.id = cma.artist_id
           WHERE cma.mix_id = ? AND ar.image_url IS NOT NULL AND ar.image_url <> ''
           ORDER BY ar.name_key, ar.id LIMIT ?""", (mix_id, MAX_PICTURES)).fetchall()
    return [url for r in rows if (url := models.image_proxy_url(r["image_url"]))]


def _summary(conn: sqlite3.Connection, row: sqlite3.Row, day: str, tracks: list[dict]) -> dict:
    covers_list: list[str] = []
    for track in tracks:
        cover = track.get("cover")
        if cover and cover not in covers_list:
            covers_list.append(cover)
    return {
        "id": row["id"],
        "name": row["name"],
        "created_at": row["created_at"],
        "day": day,
        "artists": _artists(conn, row["id"]),
        "track_count": len(tracks),
        "duration": sum(track.get("duration") or 0 for track in tracks),
        "covers": covers_list[:4],
        "image": models.cover_url(row["image"]),
        "pictures": _pictures(conn, row["id"]),
    }


def _summary_for(app, conn: sqlite3.Connection, row: sqlite3.Row, day: str) -> dict:
    ids = _selection(conn, row["id"], day)
    return _summary(conn, row, day, models.get_tracks(conn, ids, app.music_dir()))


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
        ids = _selection(conn, row["id"], day)
        return {"day": day, "tracks": models.get_tracks(conn, ids, music_dir)}


def detail(app, mix_id: int, day: str | None = None) -> dict:
    day = str(day or local_day())
    music_dir = app.music_dir()
    with app.db() as conn:
        row = _row(conn, mix_id)
        ids = _selection(conn, row["id"], day)
        found = models.get_tracks(conn, ids, music_dir)
        return {"mix": _summary(conn, row, day, found), "tracks": found}


# ---------------------------------------------------------------- image

def set_image(app, mix_id: int, data: bytes | None) -> dict:
    """Image choisie pour un mix d’artistes (corps brut), sous un nom d’empreinte."""
    mix_id = int(mix_id)
    with app.db() as conn:
        _row(conn, mix_id)
    name = covers.save_upload(app.config.covers_dir, data)
    with app.db() as conn:
        conn.execute("UPDATE custom_mixes SET image = ? WHERE id = ?", (name, mix_id))
        result = {"mix": _summary_for(app, conn, _row(conn, mix_id), local_day())}
    log.info("image du mix %s : %s", mix_id, name)
    return result


def clear_image(app, mix_id: int) -> dict:
    """Retire l’image choisie : le client retombe sur la mosaïque des photos d’artistes."""
    mix_id = int(mix_id)
    with app.db() as conn:
        _row(conn, mix_id)
        conn.execute("UPDATE custom_mixes SET image = NULL WHERE id = ?", (mix_id,))
        return {"mix": _summary_for(app, conn, _row(conn, mix_id), local_day())}
