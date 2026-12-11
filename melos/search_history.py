"""Historique de la recherche (C-03) : les artistes récents, puis les dernières requêtes.

L'historique vit sur le Mac, dans la table clé-valeur `settings` (clé `search_history`), comme les
listes de Découvertes : aucun schéma nouveau, et une recherche tapée sur l'iPhone se retrouve sur le
Mac, à l'image de la file commune (décision A13).

    recent(app) -> {"artists": [Artist], "queries": [{"q", "at"}]}
    remember_query(app, q) -> recent(app)        # q vide : 422 query_empty
    remember_artist(app, artist_id) -> recent(app)  # artiste inconnu : 404 artist_not_found
    forget_query(app, q) -> recent(app)          # idempotent

Règles, toutes bornées :

- dix requêtes et dix artistes au plus (`MAX_QUERIES`, `MAX_ARTISTS`) ;
- une requête vide ou faite d'espaces est refusée ; les espaces se réduisent, et une requête trop
  longue est coupée à `MAX_QUERY_LENGTH` caractères ;
- pas de doublon : la même requête aux accents et à la casse près (`models.name_key`) remonte en
  tête et garde la dernière graphie tapée ;
- les artistes récents sont l'union des artistes ouverts depuis la recherche (retenus ici) et des
  artistes écoutés (table `plays`), le plus récent d'abord ; un artiste supprimé disparaît.
"""
from __future__ import annotations

import re
import threading
from typing import Any

from . import db, models
from .http import HttpError

SETTING_KEY = "search_history"
MAX_QUERIES = 10
MAX_ARTISTS = 10
MAX_QUERY_LENGTH = 120
# Les écoutes lues pour trouver les artistes récents : assez pour dix artistes distincts, sans
# parcourir tout l'historique d'une année.
RECENT_PLAYS_SCAN = 500
# Lire, modifier, réécrire la même valeur : deux écritures simultanées (le clic sur une tuile
# d'artiste retient la requête et l'artiste dans le même geste) s'écraseraient sans ce verrou.
_write_lock = threading.Lock()


def _clean_query(q: Any) -> str:
    text = re.sub(r"\s+", " ", q if isinstance(q, str) else "").strip()
    return text[:MAX_QUERY_LENGTH].strip()


def _stored(conn) -> dict:
    raw = db.get_setting(conn, SETTING_KEY)
    raw = raw if isinstance(raw, dict) else {}
    queries = [item for item in raw.get("queries") or []
               if isinstance(item, dict) and isinstance(item.get("q"), str) and item["q"].strip()]
    artists = []
    for item in raw.get("artists") or []:
        if not isinstance(item, dict):
            continue
        try:
            artists.append({"id": int(item.get("id")), "at": str(item.get("at") or "")})
        except (TypeError, ValueError):
            continue
    return {"queries": queries[:MAX_QUERIES], "artists": artists[:MAX_ARTISTS],
            "cleared_at": str(raw.get("cleared_at") or "")}


def _listened(conn, cleared_at: str) -> list[dict]:
    rows = conn.execute(
        """SELECT t.artist_id AS id, MAX(p.played_at) AS at
             FROM (SELECT track_id, played_at FROM plays WHERE track_id IS NOT NULL
                   ORDER BY played_at DESC LIMIT ?) p
             JOIN tracks t ON t.id = p.track_id
            WHERE t.artist_id IS NOT NULL AND p.played_at > ?
            GROUP BY t.artist_id ORDER BY at DESC LIMIT ?""",
        (RECENT_PLAYS_SCAN, cleared_at or "", MAX_ARTISTS)).fetchall()
    return [{"id": int(r["id"]), "at": r["at"] or ""} for r in rows]


def _artists(conn, opened: list[dict], cleared_at: str = "") -> list[dict]:
    latest: dict[int, str] = {}
    for item in opened + _listened(conn, cleared_at):
        if item["at"] > latest.get(item["id"], ""):
            latest[item["id"]] = item["at"]
        else:
            latest.setdefault(item["id"], item["at"])
    # Tri stable : à égalité de date, l'artiste ouvert passe avant l'artiste écouté.
    order = sorted(latest, key=lambda i: latest[i], reverse=True)[:MAX_ARTISTS]
    if not order:
        return []
    marks = ",".join("?" * len(order))
    rows = conn.execute(models.ARTIST_SELECT_WITHOUT_TRACKS + f" WHERE ar.id IN ({marks}) GROUP BY ar.id",
                        order).fetchall()
    by_id = {r["id"]: models.artist_json(r) for r in rows}
    return [by_id[i] for i in order if i in by_id]


def _payload(conn, stored: dict) -> dict:
    return {"artists": _artists(conn, stored["artists"], stored.get("cleared_at", "")),
            "queries": [{"q": item["q"], "at": item.get("at")} for item in stored["queries"]]}


def recent(app) -> dict:
    with app.db() as conn:
        return _payload(conn, _stored(conn))


def remember_query(app, q: Any) -> dict:
    text = _clean_query(q)
    if not text:
        raise HttpError(422, "La recherche est vide.", "query_empty")
    key = models.name_key(text) or text.casefold()
    with _write_lock, app.db() as conn:
        stored = _stored(conn)
        kept = [item for item in stored["queries"]
                if (models.name_key(item["q"]) or item["q"].casefold()) != key]
        stored["queries"] = ([{"q": text, "at": db.now_iso()}] + kept)[:MAX_QUERIES]
        db.set_setting(conn, SETTING_KEY, stored)
        return _payload(conn, stored)


def remember_artist(app, artist_id: Any) -> dict:
    try:
        artist_id = int(artist_id)
    except (TypeError, ValueError):
        raise HttpError(422, "Identifiant d’artiste invalide.", "artist_id_invalid") from None
    with _write_lock, app.db() as conn:
        if conn.execute("SELECT 1 FROM artists WHERE id = ?", (artist_id,)).fetchone() is None:
            raise HttpError(404, "Artiste introuvable.", "artist_not_found")
        stored = _stored(conn)
        kept = [item for item in stored["artists"] if item["id"] != artist_id]
        stored["artists"] = ([{"id": artist_id, "at": db.now_iso()}] + kept)[:MAX_ARTISTS]
        db.set_setting(conn, SETTING_KEY, stored)
        return _payload(conn, stored)


def forget_query(app, q: Any) -> dict:
    text = _clean_query(q)
    if not text:
        raise HttpError(422, "La recherche est vide.", "query_empty")
    key = models.name_key(text) or text.casefold()
    with _write_lock, app.db() as conn:
        stored = _stored(conn)
        stored["queries"] = [item for item in stored["queries"]
                             if (models.name_key(item["q"]) or item["q"].casefold()) != key]
        db.set_setting(conn, SETTING_KEY, stored)
        return _payload(conn, stored)


def clear(app) -> dict:
    """Efface tout l'historique : les requêtes, les artistes ouverts, et jusqu'aux artistes écoutés.

    Un artiste écouté revient par la table `plays`, qui garde les écoutes pour les statistiques :
    `cleared_at` est donc la borne qui empêche les écoutes d'avant l'effacement de tout ramener."""
    with _write_lock, app.db() as conn:
        stored = {"queries": [], "artists": [], "cleared_at": db.now_iso()}
        db.set_setting(conn, SETTING_KEY, stored)
        return _payload(conn, stored)
