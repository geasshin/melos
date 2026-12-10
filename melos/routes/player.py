"""Player state (resume where you left off) and listening history."""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

from ..db import now_iso
from ..http import HttpError, route
from ..models import get_tracks
from ..recent import play_context

REPEAT_MODES = ("off", "all", "one")
MAX_QUEUE = 2000
# The dedicated queue endpoint stays small enough to be restored in one request.
QUEUE_MAX = 500


def _clean_state(data: dict) -> dict:
    queue = [int(t) for t in (data.get("queue") or []) if str(t).isdigit()][:MAX_QUEUE]
    original = [int(t) for t in (data.get("original_queue") or []) if str(t).isdigit()][:MAX_QUEUE]
    index = int(data.get("index") or 0)
    index = max(0, min(index, len(queue) - 1)) if queue else 0
    repeat = data.get("repeat") if data.get("repeat") in REPEAT_MODES else "off"
    try:
        position = max(0.0, float(data.get("position") or 0))
    except (TypeError, ValueError):
        position = 0.0
    try:
        volume = min(1.0, max(0.0, float(data.get("volume", 1.0))))
    except (TypeError, ValueError):
        volume = 1.0
    context = data.get("context") if isinstance(data.get("context"), dict) else None
    if context:
        context = {k: context.get(k) for k in ("type", "id", "name") if k in context}
    return {"queue": queue, "original_queue": original or None, "index": index, "position": position,
            "shuffle": bool(data.get("shuffle")), "repeat": repeat, "volume": volume, "context": context}


# ---------------------------------------------------------------- queue snapshot

def _stored_state(text: str | None) -> dict:
    """Read the persisted player state; a corrupt value must not break the queue."""
    try:
        state = json.loads(text or "{}")
    except (TypeError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def _stored_ids(raw) -> list[int]:
    out: list[int] = []
    for value in raw or []:
        try:
            out.append(int(value))
        except (TypeError, ValueError):
            continue
    return out


def _stored_index(raw, length: int) -> int:
    try:
        index = int(raw)
    except (TypeError, ValueError):
        index = 0
    return max(0, min(index, length - 1)) if length else 0


def _existing_ids(conn, ids: list[int]) -> set[int]:
    found: set[int] = set()
    unique = list(dict.fromkeys(ids))
    for start in range(0, len(unique), 500):
        chunk = unique[start:start + 500]
        placeholders = ", ".join("?" for _ in chunk)
        rows = conn.execute(f"SELECT id FROM tracks WHERE id IN ({placeholders})", chunk).fetchall()
        found.update(int(r[0]) for r in rows)
    return found


def _resolve_queue(ids: list[int], index: int, known: set[int]) -> tuple[list[int], int]:
    """Drop tracks gone from the library and keep the index on the same track when possible."""
    kept = [i for i in ids if i in known]
    if not kept:
        return kept, 0
    current = ids[index] if ids else None
    if current is not None and current in known:
        return kept, sum(1 for i in ids[:index] if i in known)
    return kept, min(index, len(kept) - 1)


def _queue_ids(data: dict) -> list[int]:
    raw = data.get("track_ids")
    if not isinstance(raw, list):
        raise HttpError(422, "La file d’attente doit être une liste d’identifiants.", "queue_invalid")
    if len(raw) > QUEUE_MAX:
        raise HttpError(422, f"La file d’attente ne peut pas dépasser {QUEUE_MAX} titres.", "queue_too_long")
    ids: list[int] = []
    for value in raw:
        if isinstance(value, bool) or not isinstance(value, (int, str)):
            raise HttpError(422, "Identifiant de morceau invalide dans la file d’attente.", "queue_invalid")
        if isinstance(value, str):
            if not value.isdigit():
                raise HttpError(422, "Identifiant de morceau invalide dans la file d’attente.", "queue_invalid")
            value = int(value)
        if value < 0:
            raise HttpError(422, "Identifiant de morceau invalide dans la file d’attente.", "queue_invalid")
        ids.append(value)
    return ids


def _queue_index(data: dict, length: int) -> int:
    raw = data.get("index", 0)
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise HttpError(422, "L’index de la file d’attente doit être un entier.", "queue_index_invalid")
    if length == 0:
        if raw != 0:
            raise HttpError(422, "L’index de la file d’attente est hors bornes.", "queue_index_invalid")
        return 0
    if not 0 <= raw < length:
        raise HttpError(422, "L’index de la file d’attente est hors bornes.", "queue_index_invalid")
    return raw


@route("GET", "/api/queue")
def get_queue(req):
    with req.app.db() as conn:
        r = conn.execute("SELECT state, updated_at FROM player_state WHERE id = 1").fetchone()
        if r is None:
            return {"track_ids": [], "index": 0, "updated_at": None}
        state = _stored_state(r["state"])
        ids = _stored_ids(state.get("queue"))
        known = _existing_ids(conn, ids)
    track_ids, index = _resolve_queue(ids, _stored_index(state.get("index"), len(ids)), known)
    return {"track_ids": track_ids, "index": index, "updated_at": r["updated_at"]}


@route("PUT", "/api/queue")
def put_queue(req):
    data = req.json()
    ids = _queue_ids(data)
    index = _queue_index(data, len(ids))
    ts = now_iso()
    with req.app.db() as conn:
        r = conn.execute("SELECT state FROM player_state WHERE id = 1").fetchone()
        state = _stored_state(r["state"]) if r else {}
        known = _existing_ids(conn, ids)
        track_ids, index = _resolve_queue(ids, index, known)
        state["queue"] = track_ids
        state["index"] = index
        # Position, shuffle, repeat and volume belong to /api/player: leave them untouched.
        state = _clean_state(state)
        conn.execute(
            "INSERT INTO player_state (id, state, updated_at) VALUES (1, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET state = excluded.state, updated_at = excluded.updated_at",
            (json.dumps(state), ts),
        )
    return {"track_ids": track_ids, "index": index, "updated_at": ts}


@route("GET", "/api/player")
def get_player(req):
    app = req.app
    with app.db() as conn:
        r = conn.execute("SELECT state, updated_at FROM player_state WHERE id = 1").fetchone()
        if r is None:
            return {"state": None, "tracks": []}
        state = json.loads(r["state"])
        ids = list(dict.fromkeys(state.get("queue", []) + (state.get("original_queue") or [])))
        tracks = get_tracks(conn, ids, app.music_dir())
    known = {t["id"] for t in tracks}
    # Drop tracks deleted since the state was saved, keep the current one if possible.
    current = state["queue"][state["index"]] if state.get("queue") else None
    state["queue"] = [t for t in state.get("queue", []) if t in known]
    if state.get("original_queue"):
        state["original_queue"] = [t for t in state["original_queue"] if t in known]
    state["index"] = state["queue"].index(current) if current in state["queue"] else 0
    if current not in known:
        state["position"] = 0
    state["updated_at"] = r["updated_at"]
    return {"state": state, "tracks": tracks}


@route("PUT", "/api/player")
def put_player(req):
    state = _clean_state(req.json())
    with req.app.db() as conn:
        conn.execute(
            "INSERT INTO player_state (id, state, updated_at) VALUES (1, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET state = excluded.state, updated_at = excluded.updated_at",
            (json.dumps(state), now_iso()),
        )
    return {"ok": True}


# Une écoute faite pendant que le Mac ne répond pas arrive plus tard, avec son heure réelle. Trente
# jours couvrent un voyage sans le Mac et laissent au bilan du mois le temps de la compter ; au-delà,
# c’est une file d’appareil oubliée ou une horloge fausse, et elle fausserait un mois déjà vu. Le
# futur est refusé au-delà de dix minutes d’écart entre les horloges de l’appareil et du Mac.
PLAY_MAX_AGE = timedelta(days=30)
PLAY_CLOCK_SKEW = timedelta(minutes=10)
PLAY_ID = re.compile(r"[A-Za-z0-9_-]{8,64}")


def _played_at(value) -> str:
    """The listening time sent by the device, as stored (UTC, second precision), or now."""
    if value in (None, ""):
        return now_iso()
    try:
        when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        raise HttpError(422, "Heure d’écoute illisible.", "invalid_played_at")
    if when.tzinfo is None:
        raise HttpError(422, "Heure d’écoute sans fuseau.", "invalid_played_at")
    now = datetime.now(timezone.utc)
    if when > now + PLAY_CLOCK_SKEW:
        raise HttpError(422, "Heure d’écoute dans le futur.", "invalid_played_at")
    if when < now - PLAY_MAX_AGE:
        raise HttpError(422, "Écoute trop ancienne pour être comptée.", "invalid_played_at")
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@route("POST", "/api/plays")
def record_play(req):
    """Called by the player once a track has played 30 s, or to its end.

    `played_at` (ISO 8601 with a zone) is when the device counted the listening, `play_id` the
    identifier it gave it: a listening already received answers `duplicate: true` and counts
    nothing, so the device can send it again until the Mac confirms. `context` (`{type, id}`) is
    what the track was played in; only an album, a user playlist or a personal mix is kept.
    """
    data = req.json()
    try:
        track_id = int(data.get("track_id"))
    except (TypeError, ValueError):
        raise HttpError(422, "track_id manquant.")
    try:
        seconds = float(data.get("seconds") or 0)
    except (TypeError, ValueError):
        raise HttpError(422, "Durée d’écoute illisible.")
    completed = 1 if data.get("completed") else 0
    play_id = data.get("play_id")
    if play_id is not None and not (isinstance(play_id, str) and PLAY_ID.fullmatch(play_id)):
        raise HttpError(422, "Identifiant d’écoute illisible.")
    ts = _played_at(data.get("played_at"))
    with req.app.db() as conn:
        if conn.execute("SELECT 1 FROM tracks WHERE id = ?", (track_id,)).fetchone() is None:
            raise HttpError(404, "Morceau introuvable.", "track_not_found")
        # Dans quoi on écoutait (album, playlist, mix personnel) : « Reprendre » en fait une carte.
        # Un contexte illisible ou disparu ne fait jamais refuser l’écoute.
        context_kind, context_id = play_context(conn, data.get("context"))
        # OR IGNORE sur l’index unique de client_id : deux envois simultanés de la même écoute
        # (la requête d’avant la coupure et son renvoi) n’en écrivent qu’une, sans course.
        cur = conn.execute("""INSERT OR IGNORE INTO plays
                                  (track_id, played_at, seconds, completed, title, artist, duration, client_id,
                                   context_kind, context_id)
                              SELECT ?, ?, ?, ?, t.title, ar.name, t.duration, ?, ?, ? FROM tracks t
                              LEFT JOIN artists ar ON ar.id = t.artist_id WHERE t.id = ?""",
                           (track_id, ts, seconds, completed, play_id, context_kind, context_id, track_id))
        if cur.rowcount == 0:
            return {"ok": True, "duplicate": True}
        # Une écoute arrivée en retard ne recule pas la dernière écoute du titre.
        conn.execute("""UPDATE tracks SET play_count = play_count + 1,
                               last_played_at = CASE WHEN last_played_at IS NULL OR last_played_at < ?
                                                     THEN ? ELSE last_played_at END
                        WHERE id = ?""", (ts, ts, track_id))
    return {"ok": True, "duplicate": False}
