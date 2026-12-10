"""Corbeille routes: les titres retirés de la bibliothèque, et leur sort.

GET  /api/trash             → {"items": [Track + days_left], "count", "days"}
POST /api/trash/purge       → {"deleted", "file_trashed"}      vide la corbeille tout de suite

Récupérer un titre ne passe pas par ici : c'est `POST /api/tracks/<id>/like {"liked": true}`, le même
geste que le cœur, puisque la Corbeille ne fait que rendre ce que le like avait pris.
"""
from __future__ import annotations

from .. import retired
from ..http import route


@route("GET", "/api/trash")
def list_(req):
    return retired.list_retired(req.app)


@route("POST", "/api/trash/purge")
def purge(req):
    # Body optionnel : `{"days": 0}` vide tout, sans attendre les trente jours.
    body = req.json() or {}
    days = body.get("days")
    return retired.purge(req.app, None if days is None else int(days))
