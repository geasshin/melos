"""OWNER: lot « recherche ».

GET /api/search/catalog?q=<text>&limit=10  → search.search_catalog(app, q)  (q of 2+ chars, else 422)
"""
from __future__ import annotations
