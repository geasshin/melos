"""Notices routes: messages the app shows once, then acknowledges.

GET    /api/notices        → {"notices": [{"id", "message"}]}
DELETE /api/notices/<id>   → {"ok": true}, idempotent (an unknown id is fine too)
"""
from __future__ import annotations

from urllib.parse import unquote

from .. import notices
from ..http import route


@route("GET", "/api/notices")
def list_(req):
    with req.app.db() as conn:
        return {"notices": notices.list_notices(conn)}


@route("DELETE", "/api/notices/<notice_id>")
def ack(req):
    # Le routeur rend le segment brut : « job_interrupted:import » arrive « job_interrupted%3Aimport »
    # depuis encodeURIComponent, et sans décodage l’acquittement répondait ok sans rien retirer. Le
    # décodage reste ici : l’identifiant est comparé, jamais ouvert comme un chemin.
    with req.app.db() as conn:
        notices.ack(conn, unquote(req.params["notice_id"]))
    return {"ok": True}
