"""Daily mixes: at least three, by artist affinity and recency, renewed every day. OWNER: lot « mix et suivi ».

Contract (see docs/contrat.md § Mix quotidiens):

    ensure_today(app) -> list[dict]       # generates today's mixes once (local date), returns summaries
    generate(app, day: str, force=False) -> list[dict]
    list_mixes(app) -> {"day", "items": [MixSummary]}
    mix_detail(app, mix_id) -> {"mix": MixSummary, "tracks": [Track]}
    affinity_artists(app, limit=5) -> [{id, name, name_key, deezer_id, affinity}]  # découvertes

    MixSummary = {id, slot, kind, name, subtitle, day, track_count, duration, covers: [≤4 cover urls],
                  seed_artist_id, hue (0-359, stable per seed artist, for the client's colour)}

Rules:
- Deterministic for a given (library, day): random.Random(f"{day}:{slot}").
- Artist affinity = Σ plays exp(-age_days/14) + 2·likes + 0.5·tracks added in the last 30 days
  (+ a small base per track so a fresh library still ranks artists).
- Slots 1..3 "Mix quotidien N": seeded by the top affinity artists (one seed per mix, distinct),
  each mixing the seed (~40 %), related artists present in the library (Deezer related_artists when
  the artist has a deezer_id and network is on; otherwise the next affinity artists) and recent likes.
  20 to 40 tracks, no track twice in one mix, no two tracks of the same artist back to back when avoidable.
  Name: "Mix quotidien N", subtitle "Seed, Other et plus".
- Slot 4 "Nouveautés" (kind 'recent'): the tracks added in the last 30 days or the 30 latest additions,
  whichever set is larger, newest first, if ≥ 5 (so it stays while the library has 5 tracks, even when
  nothing was added for a month). Distinct from the Radar, which follows artists, not the library.
- Slot 5 "Redécouvertes" (kind 'rediscover'): tracks already played, not played for 30 days, if ≥ 8.
- Slot 6 "En boucle" (kind 'loop'): the most played tracks of the last 14 days, counting a play
  only when it completed or lasted more than 30 s (the rows `plays` already implies, see stats.py),
  ordered by play count, 30 at most, if ≥ 8.
- A library with fewer than 3 artists still yields three mixes (affinity, recent, random shuffle) as long
  as it has at least 6 tracks. An empty library yields [].
- Mixes of previous days are deleted when today's are generated.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import sqlite3
from datetime import datetime, timedelta, timezone

from . import models
from .db import now_iso
from .http import HttpError
from .scheduler import local_day

MIN_TRACKS = 20
MAX_TRACKS = 40
SEED_SHARE = 0.40
RELATED_SHARE = 0.25
LIKE_SHARE = 0.15

HALF_LIFE_DAYS = 14.0
LIKE_WEIGHT = 2.0
ADDED_WEIGHT = 0.5
BASE_PER_TRACK = 0.05
AFFINITY_DAYS = 30

RECENT_DAYS = 30
RECENT_LATEST = 30
RECENT_MIN = 5
RECENT_SLOT = 4
RECENT_HUE = 35

REDISCOVER_DAYS = 30
REDISCOVER_MIN = 8
REDISCOVER_SLOT = 5
REDISCOVER_HUE = 190

LOOP_DAYS = 14
LOOP_MIN = 8
LOOP_MAX = 30
LOOP_SLOT = 6
LOOP_HUE = 300

DAILY_SLOTS = (1, 2, 3)


# ---------------------------------------------------------------- helpers

def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.strptime(str(value), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _artist_hue(name_key: str | None) -> int:
    digest = hashlib.sha1((name_key or "").encode("utf-8")).hexdigest()
    return int(digest[:12], 16) % 360


def _track_ids(row: sqlite3.Row | dict) -> list[int]:
    raw = row["track_ids"]
    try:
        ids = json.loads(raw) if isinstance(raw, str) else list(raw)
    except (TypeError, ValueError):
        return []
    return [int(i) for i in ids]


# ---------------------------------------------------------------- snapshot

def _snapshot(app, day: str) -> dict:
    """Read everything the mixes need in one short connection, then close it."""
    now = datetime.now(timezone.utc)
    since_added = _iso(now - timedelta(days=AFFINITY_DAYS))
    with app.db() as conn:
        tracks = models.query_tracks(conn, order="t.id")
        liked_at = {r["id"]: r["liked_at"] for r in conn.execute("SELECT id, liked_at FROM tracks").fetchall()}
        artists = {r["id"]: dict(r) for r in conn.execute(
            "SELECT id, name, name_key, deezer_id FROM artists").fetchall()}
        play_rows = conn.execute(
            "SELECT t.artist_id AS artist_id, p.played_at AS played_at FROM plays p JOIN tracks t ON t.id = p.track_id"
        ).fetchall()
        like_counts = {r[0]: r[1] for r in conn.execute(
            "SELECT artist_id, COUNT(*) FROM tracks WHERE liked = 1 GROUP BY artist_id").fetchall()}
        add_counts = {r[0]: r[1] for r in conn.execute(
            "SELECT artist_id, COUNT(*) FROM tracks WHERE added_at >= ? GROUP BY artist_id", (since_added,)).fetchall()}
        # « En boucle » : ce qui tourne ces deux dernières semaines. Une ligne de `plays` n'existe
        # qu'au-delà de 30 s ou à la moitié du titre (voir stats.py) ; `completed` et `seconds` le
        # redonnent sans supposer que le client a toujours respecté la règle.
        loop_cut = _iso(now - timedelta(days=LOOP_DAYS))
        loop_rows = conn.execute(
            """SELECT p.track_id AS track_id, COUNT(*) AS plays, COALESCE(SUM(p.seconds), 0) AS seconds
               FROM plays p JOIN tracks t ON t.id = p.track_id
               WHERE p.played_at >= ? AND (p.completed = 1 OR COALESCE(p.seconds, 0) > 30)
               GROUP BY p.track_id ORDER BY plays DESC, seconds DESC, p.track_id LIMIT ?""",
            (loop_cut, LOOP_MAX)).fetchall()

    for track in tracks:
        track["liked_at"] = liked_at.get(track["id"])

    per_artist: dict[int, int] = {}
    for track in tracks:
        per_artist[track["artist_id"]] = per_artist.get(track["artist_id"], 0) + 1

    affinity = {
        artist_id: BASE_PER_TRACK * count
        + LIKE_WEIGHT * like_counts.get(artist_id, 0)
        + ADDED_WEIGHT * add_counts.get(artist_id, 0)
        for artist_id, count in per_artist.items()
    }
    for row in play_rows:
        played = _parse_iso(row["played_at"])
        artist_id = row["artist_id"]
        if played is None or artist_id not in per_artist:
            continue
        age_days = max(0.0, (now - played).total_seconds() / 86400.0)
        affinity[artist_id] = affinity.get(artist_id, 0.0) + math.exp(-age_days / HALF_LIFE_DAYS)

    ranked = [artists[i] for i in per_artist if i in artists]
    for artist in ranked:
        artist["affinity"] = round(affinity.get(artist["id"], 0.0), 6)
    ranked.sort(key=lambda a: (-a["affinity"], a["name_key"]))

    # « Nouveautés » : ajoutés depuis un mois, ou les trente derniers ajouts, le plus grand des deux.
    # La liste triée du plus récent rend les deux ensembles sous forme de préfixes : l'union est donc
    # le plus long des deux préfixes.
    recent_cut = _iso(now - timedelta(days=RECENT_DAYS))
    newest = sorted(tracks, key=lambda t: (t.get("added_at") or "", t["id"]), reverse=True)
    in_window = sum(1 for t in newest if (t.get("added_at") or "") >= recent_cut)
    recent = newest[:max(in_window, RECENT_LATEST)]

    rediscover_cut = _iso(now - timedelta(days=REDISCOVER_DAYS))
    rediscover = [
        t for t in tracks
        if t.get("last_played_at") and t["last_played_at"] < rediscover_cut
    ]
    rediscover.sort(key=lambda t: (t.get("last_played_at") or "", t["added_at"], t["id"]))

    # « En boucle » : l'ordre est celui des écoutes, la fenêtre de quatorze jours est déjà posée.
    by_id = {t["id"]: t for t in tracks}
    loop = [by_id[row["track_id"]] for row in loop_rows if row["track_id"] in by_id]

    return {
        "day": day,
        "tracks": tracks,
        "ranked": ranked,
        "by_key": {a["name_key"]: a for a in ranked},
        "recent": recent,
        "rediscover": rediscover,
        "loop": loop,
    }


def _related_artists(app, seeds: list[dict], by_key: dict[str, dict]) -> dict[int, set[int]]:
    """Deezer related artists that exist in the library. Called outside any open connection."""
    client = getattr(app, "deezer", None)
    related: dict[int, set[int]] = {}
    if client is None:
        return related
    for seed in seeds:
        deezer_id = seed.get("deezer_id")
        if not deezer_id:
            continue
        try:
            found = client.related_artists(int(deezer_id), limit=10) or []
        except Exception:  # a broken client must never break a mix
            found = []
        ids: set[int] = set()
        for artist in found:
            local = by_key.get(models.name_key(artist.get("name")))
            if local and local["id"] != seed["id"]:
                ids.add(local["id"])
        related[seed["id"]] = ids
    return related


# ---------------------------------------------------------------- selection

def _subtitle(tracks: list[dict]) -> str:
    names: list[str] = []
    for track in tracks:
        name = (track.get("artist") or "").strip()
        if name and name not in names:
            names.append(name)
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} et {names[1]}"
    return f"{names[0]}, {names[1]} et plus"


def _interleave(tracks: list[dict], rng: random.Random, first_artist: int | None = None) -> list[dict]:
    """Round-robin by artist, most remaining first, so no artist repeats back to back."""
    groups: dict[int, list[dict]] = {}
    order: list[int] = []
    for track in tracks:
        key = track["artist_id"]
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(track)
    out: list[dict] = []
    last: int | None = None
    first = True
    while any(groups.values()):
        keys = [k for k in order if groups[k] and k != last]
        if not keys:
            keys = [k for k in order if groups[k]]
        if first and first_artist in keys:
            key = first_artist
        else:
            most = max(len(groups[k]) for k in keys)
            best = [k for k in keys if len(groups[k]) == most]
            key = best[0] if len(best) == 1 else best[rng.randrange(len(best))]
        out.append(groups[key].pop(0))
        last = key
        first = False
    return _spread_adjacent(out)


def _spread_adjacent(tracks: list[dict]) -> list[dict]:
    """Déplace un titre quand deux morceaux du même artiste se suivent.

    Le tourniquet laisse parfois deux restes du même artiste côte à côte en fin de liste, quand un
    artiste pèse plus lourd que les autres. On échange avec le premier titre suivant qui ne crée pas
    de nouveau doublon ; si aucun ne convient, on laisse tel quel plutôt que de tourner en boucle.
    """
    for i in range(1, len(tracks)):
        if tracks[i]["artist_id"] != tracks[i - 1]["artist_id"]:
            continue
        for j in range(i + 1, len(tracks)):
            before = tracks[i - 1]["artist_id"]
            after = tracks[j + 1]["artist_id"] if j + 1 < len(tracks) else None
            if tracks[j]["artist_id"] != before and tracks[j]["artist_id"] != after:
                tracks[i], tracks[j] = tracks[j], tracks[i]
                break
    return tracks


def _seeded_tracks(snap: dict, seed: dict, related_ids: set[int], rng: random.Random) -> list[dict]:
    tracks = snap["tracks"]
    target = min(len(tracks), rng.randint(MIN_TRACKS, MAX_TRACKS))
    picked: list[dict] = []
    seen: set[int] = set()

    def take(pool: list[dict], count: int) -> None:
        added = 0
        for track in pool:
            if added >= count or len(picked) >= target:
                return
            if track["id"] in seen:
                continue
            picked.append(track)
            seen.add(track["id"])
            added += 1

    seed_pool = [t for t in tracks if t["artist_id"] == seed["id"]]
    rng.shuffle(seed_pool)
    take(seed_pool, max(1, round(target * SEED_SHARE)))

    if related_ids:
        related_pool = [t for t in tracks if t["artist_id"] in related_ids]
        rng.shuffle(related_pool)
        take(related_pool, max(1, round(target * RELATED_SHARE)))

    likes = sorted((t for t in tracks if t.get("liked")), key=lambda t: (t.get("liked_at") or "", t["id"]),
                   reverse=True)
    # Un tourniquet par artiste : depuis que la bibliothèque et les likes ne font qu'un, une liste
    # triée par date de like déverserait un seul nom d'affilée et rendrait l'alternance impossible.
    like_queues: dict[int, list[dict]] = {}
    for track in likes:
        if track["artist_id"] != seed["id"]:
            like_queues.setdefault(track["artist_id"], []).append(track)
    while any(like_queues.values()):
        for queue in like_queues.values():
            if queue:
                take([queue[0]], 1)
                queue.pop(0)

    fill: list[dict] = []
    queues: list[list[dict]] = []
    for artist in snap["ranked"]:
        if artist["id"] == seed["id"]:
            continue
        group = [t for t in tracks if t["artist_id"] == artist["id"]]
        rng.shuffle(group)
        if group:
            queues.append(group)
    # Round-robin across the other artists: draining the top-affinity artist first would
    # flood the mix with one name and make the "no artist twice in a row" rule impossible.
    while any(queues):
        for queue in queues:
            if queue:
                fill.append(queue.pop(0))
    take(fill, target)

    if len(picked) < target:
        rest = [t for t in tracks if t["id"] not in seen]
        rng.shuffle(rest)
        take(rest, target)

    return _interleave(picked, rng, seed["id"])


def _recent_tracks(snap: dict, rng: random.Random) -> list[dict]:
    target = min(len(snap["tracks"]), rng.randint(MIN_TRACKS, MAX_TRACKS))
    if snap["recent"]:
        picked = snap["recent"][:target]
    else:
        picked = sorted(snap["tracks"], key=lambda t: (t["added_at"], t["id"]), reverse=True)[:target]
    return _interleave(picked, rng)


def _shuffled_tracks(snap: dict, rng: random.Random) -> list[dict]:
    target = min(len(snap["tracks"]), rng.randint(MIN_TRACKS, MAX_TRACKS))
    pool = list(snap["tracks"])
    rng.shuffle(pool)
    return _interleave(pool[:target], rng)


def _plan_row(slot: int, kind: str, name: str, subtitle: str, seed_artist_id: int | None,
              tracks: list[dict]) -> dict:
    return {
        "slot": slot,
        "kind": kind,
        "name": name,
        "subtitle": subtitle,
        "seed_artist_id": seed_artist_id,
        "track_ids": [t["id"] for t in tracks],
    }


def _plan(snap: dict, related: dict[int, set[int]]) -> list[dict]:
    tracks = snap["tracks"]
    if not tracks:
        return []
    ranked = snap["ranked"]
    plans: list[dict] = []
    for slot in DAILY_SLOTS:
        rng = random.Random(f"{snap['day']}:{slot}")
        seed = None
        if len(ranked) >= 3:
            seed = ranked[slot - 1]
            selected = _seeded_tracks(snap, seed, related.get(seed["id"], set()), rng)
        elif slot == 1 and ranked:
            seed = ranked[0]
            selected = _seeded_tracks(snap, seed, related.get(seed["id"], set()), rng)
        elif slot == 2:
            selected = _recent_tracks(snap, rng)
        else:
            selected = _shuffled_tracks(snap, rng)
        plans.append(_plan_row(slot, "daily", f"Mix quotidien {slot}", _subtitle(selected),
                               seed["id"] if seed else None, selected))

    if len(snap["recent"]) >= RECENT_MIN:
        selected = snap["recent"]
        plans.append(_plan_row(RECENT_SLOT, "recent", "Nouveautés",
                               "Les derniers ajouts à la bibliothèque", None, selected))

    if len(snap["rediscover"]) >= REDISCOVER_MIN:
        selected = snap["rediscover"]
        plans.append(_plan_row(REDISCOVER_SLOT, "rediscover", "Redécouvertes",
                               "Pas écoutés depuis trente jours", None, selected))

    if len(snap["loop"]) >= LOOP_MIN:
        plans.append(_plan_row(LOOP_SLOT, "loop", "En boucle",
                               "Les plus écoutés des quatorze derniers jours", None, snap["loop"]))
    return plans


# ---------------------------------------------------------------- serialisation

def _base_hue(conn: sqlite3.Connection, row: sqlite3.Row | dict) -> int:
    if row["kind"] == "recent":
        return RECENT_HUE
    if row["kind"] == "rediscover":
        return REDISCOVER_HUE
    if row["kind"] == "loop":
        return LOOP_HUE
    if row["seed_artist_id"]:
        found = conn.execute("SELECT name_key FROM artists WHERE id = ?", (row["seed_artist_id"],)).fetchone()
        if found:
            return _artist_hue(found[0])
    return _artist_hue(f"slot:{row['slot']}")


def _day_hues(conn: sqlite3.Connection, day: str) -> dict[int, int]:
    """One ink per mix of the day: the client draws six inks (one per 60° sector); two mixes side by side
    never share one. A mix keeps its artist's hue unless an earlier slot already took that sector."""
    used: set[int] = set()
    out: dict[int, int] = {}
    for r in conn.execute("SELECT * FROM mixes WHERE day = ? ORDER BY slot", (day,)).fetchall():
        hue = _base_hue(conn, r)
        for _ in range(6):
            if hue // 60 not in used:
                break
            hue = (hue + 60) % 360
        used.add(hue // 60)
        out[r["id"]] = hue
    return out


def _row_hue(conn: sqlite3.Connection, row: sqlite3.Row | dict) -> int:
    return _day_hues(conn, row["day"]).get(row["id"], _base_hue(conn, row))


def _summary_from_tracks(conn: sqlite3.Connection, row: sqlite3.Row | dict, tracks: list[dict]) -> dict:
    covers: list[str] = []
    for track in tracks:
        cover = track.get("cover")
        if cover and cover not in covers:
            covers.append(cover)
    return {
        "id": row["id"],
        "slot": row["slot"],
        "kind": row["kind"],
        "name": row["name"],
        "subtitle": row["subtitle"],
        "day": row["day"],
        "track_count": len(tracks),
        "duration": sum(track.get("duration") or 0 for track in tracks),
        "covers": covers[:4],
        "seed_artist_id": row["seed_artist_id"],
        "hue": _row_hue(conn, row),
    }


def _summary(conn: sqlite3.Connection, row: sqlite3.Row | dict, music_dir) -> dict:
    return _summary_from_tracks(conn, row, models.get_tracks(conn, _track_ids(row), music_dir))


def _summaries(app, day: str) -> list[dict]:
    music_dir = app.music_dir()
    with app.db() as conn:
        rows = conn.execute("SELECT * FROM mixes WHERE day = ? ORDER BY slot", (day,)).fetchall()
        return [_summary(conn, row, music_dir) for row in rows]


# ---------------------------------------------------------------- public API

def affinity_artists(app, limit: int = 5) -> list[dict]:
    """Les artistes de plus forte affinité, dans le calcul des mixes (`_snapshot`).

    Les découvertes s'en servent pour choisir leurs artistes de départ : une seule formule
    d'affinité dans le projet, jamais deux qui divergeraient.
    """
    snapshot = _snapshot(app, local_day())
    return [dict(artist) for artist in snapshot["ranked"][:max(1, int(limit))]]


def ensure_today(app) -> list[dict]:
    day = local_day()
    existing = _summaries(app, day)
    if existing:
        return existing
    return generate(app, day)


def generate(app, day: str, force: bool = False) -> list[dict]:
    day = str(day)
    music_dir = app.music_dir()
    if not force:
        with app.db() as conn:
            rows = conn.execute("SELECT * FROM mixes WHERE day = ? ORDER BY slot", (day,)).fetchall()
            if rows:
                return [_summary(conn, row, music_dir) for row in rows]

    snap = _snapshot(app, day)
    related = _related_artists(app, snap["ranked"][:3], snap["by_key"])
    plans = _plan(snap, related)

    with app.db() as conn:
        conn.execute("DELETE FROM mixes WHERE day < ?", (day,))
        conn.execute("DELETE FROM mixes WHERE day = ?", (day,))
        created = now_iso()
        for plan in plans:
            conn.execute(
                "INSERT OR REPLACE INTO mixes (day, slot, kind, name, subtitle, seed_artist_id, track_ids, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (day, plan["slot"], plan["kind"], plan["name"], plan["subtitle"], plan["seed_artist_id"],
                 json.dumps(plan["track_ids"]), created),
            )
        rows = conn.execute("SELECT * FROM mixes WHERE day = ? ORDER BY slot", (day,)).fetchall()
        return [_summary(conn, row, music_dir) for row in rows]


def list_mixes(app) -> dict:
    day = local_day()
    return {"day": day, "items": ensure_today(app)}


def mix_detail(app, mix_id: int) -> dict:
    music_dir = app.music_dir()
    with app.db() as conn:
        row = conn.execute("SELECT * FROM mixes WHERE id = ?", (int(mix_id),)).fetchone()
        if row is None:
            raise HttpError(404, "Mix introuvable.", "mix_not_found")
        tracks = models.get_tracks(conn, _track_ids(row), music_dir)
        return {"mix": _summary_from_tracks(conn, row, tracks), "tracks": tracks}
