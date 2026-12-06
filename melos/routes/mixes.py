"""OWNER: lot « mix et suivi ».

GET  /api/mixes               → mixes.list_mixes (generates today's mixes when missing)
GET  /api/mixes/<id>          → mixes.mix_detail
POST /api/mixes/regenerate    → mixes.generate(app, today, force=True) → {"items": [...]}
"""
from __future__ import annotations

from .. import mixes
from ..http import route
from ..scheduler import local_day


@route("GET", "/api/mixes")
def list_(req):
    return mixes.list_mixes(req.app)


@route("GET", "/api/mixes/<int:mix_id>")
def detail(req):
    return mixes.mix_detail(req.app, req.params["mix_id"])


@route("POST", "/api/mixes/regenerate")
def regenerate(req):
    return {"items": mixes.generate(req.app, local_day(), force=True)}
