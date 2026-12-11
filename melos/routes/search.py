"""OWNER: lot « recherche ».

GET /api/search/catalog?q=<text>&limit=10  → search.search_catalog(app, q)  (q of 2+ chars, else 422)
GET    /api/search/history                 → {artists: [Artist], queries: [{q, at}]}
POST   /api/search/history {q} | {artist_id} → same shape (422 query_empty, artist_id_invalid,
                                              404 artist_not_found)
DELETE /api/search/history?q=<text>        → same shape, idempotent (422 query_empty)
"""
from __future__ import annotations

from .. import search_history
from ..http import HttpError, route
from ..search import CATALOG_ERROR, search_catalog as _search_catalog
from ..ytmusic import CatalogUnavailable

MIN_QUERY_LENGTH = 2
MIN_LIMIT = 1
MAX_LIMIT = 20


@route("GET", "/api/search/catalog")
def search_catalog(req):
    query = (req.q("q") or "").strip()
    if len(query) < MIN_QUERY_LENGTH:
        raise HttpError(422, "La recherche doit contenir au moins deux caractères.", "query_too_short")
    limit = req.q("limit", 10, int)
    limit = max(MIN_LIMIT, min(MAX_LIMIT, limit))
    try:
        return _search_catalog(req.app, query, limit)
    except CatalogUnavailable as exc:
        raise HttpError(503, CATALOG_ERROR, "catalog_unavailable") from exc


@route("GET", "/api/search/history")
def get_history(req):
    return search_history.recent(req.app)


@route("POST", "/api/search/history")
def add_history(req):
    data = req.json()
    if data.get("artist_id") is not None:
        return search_history.remember_artist(req.app, data.get("artist_id"))
    return search_history.remember_query(req.app, data.get("q"))


@route("DELETE", "/api/search/history")
def forget_history(req):
    # Sans `q`, la croix de l'en-tête efface tout l'historique ; avec `q`, la croix d'une ligne
    # ne retire que cette requête.
    query = (req.q("q") or "").strip()
    if not query:
        return search_history.clear(req.app)
    return search_history.forget_query(req.app, query)
