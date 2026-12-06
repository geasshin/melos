"""OWNER: lot « recherche ».

GET /api/search/catalog?q=<text>&limit=10  → search.search_catalog(app, q)  (q of 2+ chars, else 422)
"""
from __future__ import annotations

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
