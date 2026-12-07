"""Notices routes: messages the app shows once, then acknowledges.

GET    /api/notices        → {"notices": [{"id", "message"}]}
DELETE /api/notices/<id>   → {"ok": true}, idempotent (an unknown id is fine too)
"""
from __future__ import annotations

from .. import notices
from ..http import route


@route("GET", "/api/notices")
def list_(req):
    with req.app.db() as conn:
        return {"notices": notices.list_notices(conn)}


@route("DELETE", "/api/notices/<notice_id>")
def ack(req):
    with req.app.db() as conn:
        notices.ack(conn, req.params["notice_id"])
    return {"ok": True}
