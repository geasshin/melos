"""Custom mix routes: liked tracks of chosen artists, rebuilt every day.

GET    /api/custom-mixes          → {"day", "items": [CustomMixSummary]}
POST   /api/custom-mixes          {name, artist_ids} → {"mix": CustomMixSummary}
GET    /api/custom-mixes/<id>     → {"mix": CustomMixSummary, "tracks": [Track]}
PATCH  /api/custom-mixes/<id>     {name} → {"mix": CustomMixSummary}
DELETE /api/custom-mixes/<id>     → {"ok": true}
POST   /api/custom-mixes/<id>/image   corps image brut → {"mix": CustomMixSummary}
DELETE /api/custom-mixes/<id>/image   → {"mix": CustomMixSummary} (mosaïque par défaut)
"""
from __future__ import annotations

from .. import custom_mixes
from ..http import route


@route("GET", "/api/custom-mixes")
def list_(req):
    return custom_mixes.list_mixes(req.app)


@route("POST", "/api/custom-mixes")
def create(req):
    data = req.json()
    return {"mix": custom_mixes.create(req.app, data.get("name"), data.get("artist_ids"))}


@route("GET", "/api/custom-mixes/<int:mix_id>")
def detail(req):
    return custom_mixes.detail(req.app, req.params["mix_id"])


@route("PATCH", "/api/custom-mixes/<int:mix_id>")
def rename(req):
    data = req.json()
    return {"mix": custom_mixes.rename(req.app, req.params["mix_id"], data.get("name"))}


@route("DELETE", "/api/custom-mixes/<int:mix_id>")
def delete(req):
    custom_mixes.delete(req.app, req.params["mix_id"])
    return {"ok": True}


@route("POST", "/api/custom-mixes/<int:mix_id>/image")
def set_image(req):
    """Corps brut d’une image (JPEG, PNG ou WebP, 8 Mo au plus)."""
    return custom_mixes.set_image(req.app, req.params["mix_id"], req.body)


@route("DELETE", "/api/custom-mixes/<int:mix_id>/image")
def clear_image(req):
    return custom_mixes.clear_image(req.app, req.params["mix_id"])
