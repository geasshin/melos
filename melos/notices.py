"""Notices: short messages the server owes the user, shown once, then forgotten.

A migration that removes something visible (les playlists à règles, par exemple) writes a notice;
the client reads them once the API answers, shows each message, then deletes it. Storage is the
`notices` setting, a JSON list of {id, message}: no table, one short connection per call.

    push(conn, notice_id, message) -> None      # the same id never stacks
    list_notices(conn) -> [{"id", "message"}]
    ack(conn, notice_id) -> None                # an unknown id is not an error
"""
from __future__ import annotations

from . import db

SETTING = "notices"


def _entries(conn) -> list[dict[str, str]]:
    stored = db.get_setting(conn, SETTING, [])
    if not isinstance(stored, list):
        return []
    entries: list[dict[str, str]] = []
    for item in stored:
        if isinstance(item, dict) and isinstance(item.get("id"), str) \
                and isinstance(item.get("message"), str):
            entries.append({"id": item["id"], "message": item["message"]})
    return entries


def push(conn, notice_id: str, message: str) -> None:
    """Record a notice; the same id replaces its message instead of stacking."""
    entries = _entries(conn)
    for entry in entries:
        if entry["id"] == notice_id:
            entry["message"] = message
            break
    else:
        entries.append({"id": notice_id, "message": message})
    db.set_setting(conn, SETTING, entries)


def list_notices(conn) -> list[dict[str, str]]:
    return _entries(conn)


def ack(conn, notice_id: str) -> None:
    """Forget one notice. Acknowledging an unknown id changes nothing."""
    entries = _entries(conn)
    kept = [entry for entry in entries if entry["id"] != notice_id]
    if len(kept) != len(entries):
        db.set_setting(conn, SETTING, kept)
