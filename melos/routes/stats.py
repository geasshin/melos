"""OWNER: bilan d'écoute.

GET  /api/stats?period=year&year=2026     → stats.summary
GET  /api/stats?period=month&month=2026-11 → stats.month_summary
GET  /api/stats?month=2026-11            → même mois, sans `period` : le paramètre suffit
POST /api/stats/playlist {year|month}     → crée la playlist « 2026 » des cent titres les plus écoutés

Le mois réutilise le calcul de l'année avec des bornes de dates (`stats._aggregate`), jamais une
seconde implémentation. Un mois invalide rend 422 month_invalid, en français.

La playlist est figée une fois créée : un souvenir ne se réécrit pas. Un second appel rend la
playlist existante au lieu d'en créer une deuxième.
"""
from __future__ import annotations

from datetime import date

from .. import playlists, stats
from ..http import HttpError, route
from ..scheduler import local_day


def _year(value) -> int:
    try:
        year = int(value)
    except (TypeError, ValueError) as exc:
        raise HttpError(422, "Année invalide.", "year_invalid") from exc
    if not 1970 <= year <= 2100:
        raise HttpError(422, "Année invalide.", "year_invalid")
    return year


@route("GET", "/api/stats")
def get(req):
    period = (req.q("period") or "").strip()
    month = req.q("month")
    if period == "month" or (not period and month):
        month = month or local_day()[:7]
        try:
            return stats.month_summary(req.app, month)
        except ValueError as exc:
            raise HttpError(422, str(exc), "month_invalid") from exc
    return stats.summary(req.app, _year(req.q("year") or date.today().year))


@route("POST", "/api/stats/playlist")
def make_playlist(req):
    data = req.json()
    if data.get("month"):
        return _month_playlist(req, str(data["month"]))
    year = _year(data.get("year") or date.today().year)
    name = str(year)
    with req.app.db() as conn:
        existing = conn.execute(
            "SELECT id FROM playlists WHERE kind = 'user' AND name = ? ORDER BY id LIMIT 1",
            (name,)).fetchone()
        if existing:
            return {"playlist_id": existing[0], "created": False}
        ids = stats.top_track_ids(req.app, year)
        if not ids:
            raise HttpError(422, "Aucune écoute pour cette année.", "year_empty")
        description = f"Les {len(ids)} titres les plus écoutés en {year}."
        playlist_id = playlists.create(conn, name, ids, description)
    return {"playlist_id": playlist_id, "created": True, "tracks": len(ids)}


def _month_playlist(req, month: str) -> dict:
    """La playlist « Décembre 2026 » : les titres les plus écoutés du mois, figée à sa création."""
    try:
        start, end = stats._month_bounds(month)
    except ValueError as exc:
        raise HttpError(422, str(exc), "month_invalid") from exc
    label = stats.month_label(month)
    name = label[:1].upper() + label[1:]
    with req.app.db() as conn:
        existing = conn.execute(
            "SELECT id FROM playlists WHERE kind = 'user' AND name = ? ORDER BY id LIMIT 1",
            (name,)).fetchone()
        if existing:
            return {"playlist_id": existing[0], "created": False}
        ids = stats.top_track_ids_between(req.app, start, end)
        if not ids:
            raise HttpError(422, "Aucune écoute pour ce mois.", "month_empty")
        description = f"Les {len(ids)} titres les plus écoutés en {label}."
        playlist_id = playlists.create(conn, name, ids, description)
    return {"playlist_id": playlist_id, "created": True, "tracks": len(ids)}
