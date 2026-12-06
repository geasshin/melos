"""Player state (resume where you left off) and listening history."""
from __future__ import annotations

import json

from ..db import now_iso
from ..http import HttpError, route
from ..models import get_tracks

REPEAT_MODES = ("off", "all", "one")
MAX_QUEUE = 2000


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


@route("POST", "/api/plays")
def record_play(req):
    """Called by the player once a track has played 30 s, or to its end."""
    data = req.json()
    try:
        track_id = int(data.get("track_id"))
    except (TypeError, ValueError):
        raise HttpError(422, "track_id manquant.")
    seconds = float(data.get("seconds") or 0)
    completed = 1 if data.get("completed") else 0
    ts = now_iso()
    with req.app.db() as conn:
        if conn.execute("SELECT 1 FROM tracks WHERE id = ?", (track_id,)).fetchone() is None:
            raise HttpError(404, "Morceau introuvable.", "track_not_found")
        conn.execute("INSERT INTO plays (track_id, played_at, seconds, completed) VALUES (?, ?, ?, ?)",
                     (track_id, ts, seconds, completed))
        conn.execute("UPDATE tracks SET play_count = play_count + 1, last_played_at = ? WHERE id = ?", (ts, track_id))
    return {"ok": True}
