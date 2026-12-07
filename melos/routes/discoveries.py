"""Découvertes de la semaine : des titres du catalogue que la bibliothèque n'a pas.

GET /api/discoveries → discoveries.get : {week: "2026-W49", items: [titre de catalogue]}

La sélection est construite à la demande quand la semaine n'existe pas encore, ou par le
planificateur le lundi. Aucune connexion SQLite n'est tenue pendant les appels au catalogue.
"""
from __future__ import annotations

from .. import discoveries
from ..http import route


@route("GET", "/api/discoveries")
def list_(req):
    return discoveries.get(req.app)
