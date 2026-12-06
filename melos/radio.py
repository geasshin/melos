"""Radio from a track: close tracks that keep coming, with a library fallback. OWNER: lot « radio ».

Contract (see docs/contrat.md § Radio):

    tracks_for(app, seed_track_id, limit=20, exclude=()) -> {"seed": Track | None,
                                                              "tracks": [Track],
                                                              "source": "deezer" | "library"}

Rules:
- The radio belongs to the artist of the seed track. Its neighbours come from Deezer
  (`related_artists`; an artist without `deezer_id` is resolved with `search_artist` first),
  matched to the library by `models.name_key`. Only library tracks are ever returned.
- The seed track itself never comes back, and neither does any id in `exclude`.
- Deterministic for a given (day, seed track, exclude): `random.Random(f"{day}:radio:{id}:…")`.
  The order moves with the local day and never within one; a larger `limit` extends the same
  order instead of reshuffling it.
- Deezer off, unreachable, empty, or answering names absent from the library: the radio is
  built from the library's most played artists and `source` is "library". A broken client is
  swallowed, never raised.
- An empty library answers `{"seed": None, "tracks": [], "source": "library"}` rather than an
  error, since there is nothing to seed from. An unknown seed in a non-empty library is a 404
  `track_not_found`.
"""
from __future__ import annotations

import random
from typing import Any, Iterable

from . import models
from .http import HttpError
from .scheduler import local_day

DEFAULT_LIMIT = 20
MAX_LIMIT = 100
RELATED_LIMIT = 20

# Library tracks grouped per artist, most played first; ties settle on likes, then recency.
_RANKED_SQL = """
SELECT t.artist_id, SUM(COALESCE(t.play_count, 0)) AS plays,
       SUM(CASE WHEN t.liked = 1 THEN 1 ELSE 0 END) AS likes,
       MAX(t.added_at) AS last_added
FROM tracks t
GROUP BY t.artist_id
ORDER BY plays DESC, likes DESC, last_added DESC, t.artist_id ASC
"""


# ---------------------------------------------------------------- reading

def _snapshot(app, track_id: int) -> dict:
    """Everything the radio needs in one short connection, closed before any network call."""
    music_dir = app.music_dir()
    with app.db() as conn:
        total = int(conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0])
        seed = models.get_track(conn, track_id, music_dir) if total else None
        deezer_id = None
        if seed is not None:
            row = conn.execute("SELECT deezer_id FROM artists WHERE id = ?",
                               (seed["artist_id"],)).fetchone()
            deezer_id = row[0] if row is not None else None
        tracks = models.query_tracks(conn, order="t.id", music_dir=music_dir)
        keys = {r["name_key"]: int(r["id"])
                for r in conn.execute("SELECT id, name_key FROM artists").fetchall()}
        ranked = [int(r["artist_id"]) for r in conn.execute(_RANKED_SQL).fetchall()]
    return {"total": total, "seed": seed, "deezer_id": deezer_id, "tracks": tracks,
            "keys": keys, "ranked": ranked}


def _excluded(value: Any) -> set[int]:
    """Ids from an iterable, a comma-separated string, or anything else: junk is ignored."""
    if value is None:
        return set()
    if isinstance(value, (str, bytes)):
        value = str(value).split(",")
    ids: set[int] = set()
    try:
        items: Iterable[Any] = iter(value)
    except TypeError:
        return ids
    for item in items:
        try:
            number = int(item)
        except (TypeError, ValueError):
            continue
        if number > 0:
            ids.add(number)
    return ids


# ---------------------------------------------------------------- neighbours

def _neighbour_names(client, artist: str | None, deezer_id: int | None) -> list[str]:
    """Artist names Deezer considers close, in Deezer's order. [] on any failure, never raises."""
    try:
        if not deezer_id:
            search = getattr(client, "search_artist", None)
            found = search(artist, limit=1) if (search and artist) else []
            first = found[0] if found and isinstance(found[0], dict) else None
            deezer_id = first.get("id") if first else None
        if not deezer_id:
            return []
        rows = client.related_artists(int(deezer_id), limit=RELATED_LIMIT) or []
    except Exception:  # a broken client must never break a radio
        return []
    names: list[str] = []
    for row in rows:
        name = row.get("name") if isinstance(row, dict) else None
        if isinstance(name, str) and name.strip():
            names.append(name)
    return names


def _local_ids(names: list[str], keys: dict[str, int], seed_artist_id: int) -> list[int]:
    """Local artist ids behind those names, without the seed artist and without repeats."""
    ids: list[int] = []
    for name in names:
        local_id = keys.get(models.name_key(name))
        if local_id and local_id != seed_artist_id and local_id not in ids:
            ids.append(local_id)
    return ids


# ---------------------------------------------------------------- selection

def _groups(tracks: list[dict], seed_id: int, excluded: set[int]) -> dict[int, list[dict]]:
    groups: dict[int, list[dict]] = {}
    for track in tracks:
        if track["id"] == seed_id or track["id"] in excluded:
            continue
        groups.setdefault(track["artist_id"], []).append(track)
    return groups


def _artist_order(groups: dict[int, list[dict]], seed_artist_id: int, neighbours: list[int],
                  ranked: list[int]) -> list[int]:
    """Neighbours first, then the seed artist, then the library's most played artists."""
    order: list[int] = []
    for artist_id in [*neighbours, seed_artist_id, *ranked]:
        if artist_id in groups and artist_id not in order:
            order.append(artist_id)
    return order


def _mix(groups: dict[int, list[dict]], order: list[int], limit: int,
         rng: random.Random) -> list[dict]:
    """Round-robin by artist on a shuffled pool: the radio opens on the closest names."""
    for artist_id in order:
        rng.shuffle(groups[artist_id])
    picked: list[dict] = []
    while len(picked) < limit:
        progressed = False
        for artist_id in order:
            if len(picked) >= limit:
                break
            group = groups[artist_id]
            if group:
                picked.append(group.pop())
                progressed = True
        if not progressed:
            break
    return picked


# ---------------------------------------------------------------- public API

def tracks_for(app, seed_track_id: int, limit: int = DEFAULT_LIMIT,
               exclude: Iterable[int] = ()) -> dict:
    try:
        seed_id = int(seed_track_id)
    except (TypeError, ValueError):
        raise HttpError(400, "Identifiant de morceau invalide.", "track_id_invalid")

    snap = _snapshot(app, seed_id)
    if snap["seed"] is None:
        if snap["total"] == 0:
            return {"seed": None, "tracks": [], "source": "library"}
        raise HttpError(404, "Morceau introuvable.", "track_not_found")

    try:
        wanted = int(limit)
    except (TypeError, ValueError):
        wanted = DEFAULT_LIMIT
    wanted = max(0, min(wanted, MAX_LIMIT))

    seed = snap["seed"]
    excluded = _excluded(exclude)
    groups = _groups(snap["tracks"], seed_id, excluded)
    if not groups:
        return {"seed": seed, "tracks": [], "source": "library"}

    client = getattr(app, "deezer", None)
    names: list[str] = []
    if client is not None and getattr(client, "enabled", True):
        names = _neighbour_names(client, seed.get("artist"), snap["deezer_id"])
    neighbours = [i for i in _local_ids(names, snap["keys"], seed["artist_id"]) if i in groups]

    order = _artist_order(groups, seed["artist_id"], neighbours, snap["ranked"])
    if not order:
        return {"seed": seed, "tracks": [], "source": "library"}

    excluded_key = ",".join(str(i) for i in sorted(excluded))
    rng = random.Random(f"{local_day()}:radio:{seed_id}:{excluded_key}")
    return {
        "seed": seed,
        "tracks": _mix(groups, order, wanted, rng),
        "source": "deezer" if neighbours else "library",
    }
