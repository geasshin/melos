"""Découvertes de la semaine : des titres du catalogue que la bibliothèque n'a pas.

Elles n'ont plus de page depuis D11 (9 décembre 2026) : la sélection est le mix « Découverte » de la
liste des mix (`mixes.py`, créneau 7), et le mix quotidien tire sa part de découvertes à côté
(`daily_candidates`).

Une sélection par semaine ISO, gardée dans les réglages (`discoveries:<semaine>`) et jamais
dans une table : elle se refait d'elle-même et ne pèse rien.

    week(day=None) -> "2026-W49"
    get(app, week=None) -> {"week": "2026-W49", "items": [titre de catalogue]}
    stored(app, week=None) -> [titre de catalogue], sans construire (lecture seule, pas de réseau)
    build(app, week) -> [titre de catalogue]
    ensure(app, week=None) -> même chose que get, pour le planificateur

Règles :

- les 5 artistes de plus forte affinité de la bibliothèque partent la sélection, avec le
  calcul de `mixes.affinity_artists` (une seule formule d'affinité dans le projet) ;
- leurs artistes liés viennent du catalogue (Deezer `related_artists`, comme les mixes) ;
  un artiste déjà présent en bibliothèque, comparé par `name_key`, est écarté ;
- 2 à 3 titres populaires par artiste lié (`top_tracks`), puis on écarte tout titre déjà en
  bibliothèque (ISRC, sinon titre et artiste normalisés) et tout titre de la sélection de la
  semaine précédente, gardée pour cette exclusion ;
- 25 titres au plus, ordre mêlé mais stable pour une même semaine
  (`random.Random(week)`), donc deux appels rendent la même liste ;
- réseau coupé, client absent ou bibliothèque vide : sélection vide, et rien n'est écrit,
  pour qu'une demande ultérieure puisse réussir.

La forme d'un titre est exactement celle de la fiche d'album du catalogue
(`/api/deezer/albums/<id>`) : le Track Deezer normalisé par `deezer.py`, plus `in_library`
et `liked` à None, puisque le titre n'est pas dans la bibliothèque. Le client peut donc
l'écouter (télécharger et jouer) ou l'aimer (télécharger et garder) avec les gestes
existants.

Seules la semaine courante et la précédente restent en base : les plus anciennes partent à
l'écriture de la suivante.
"""
from __future__ import annotations

import random
import threading
from datetime import date, timedelta

from . import db, mixes
from .models import name_key

SEED_ARTISTS = 5
RELATED_LIMIT = 10
RELATED_MAX = 12
TRACKS_MIN = 2
TRACKS_MAX = 3
TOP_LIMIT = 10
MAX_ITEMS = 25
SETTING_PREFIX = "discoveries:"

_build_lock = threading.Lock()


# ---------------------------------------------------------------- weeks

def week(day: date | None = None) -> str:
    """La semaine ISO d'un jour, « 2026-W49 »."""
    moment = day or date.today()
    iso = moment.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def previous_week(value: str) -> str:
    """La semaine ISO juste avant « 2026-W49 »."""
    year, _, number = str(value).partition("-W")
    try:
        monday = date.fromisocalendar(int(year), int(number), 1)
    except (TypeError, ValueError):
        return ""
    return week(monday - timedelta(days=7))


# ---------------------------------------------------------------- storage

def _stored(app, value: str) -> list[dict]:
    with app.db() as conn:
        saved = db.get_setting(conn, SETTING_PREFIX + value)
    if not isinstance(saved, list):
        return []
    return [item for item in saved if isinstance(item, dict)]


def _store(app, value: str, items: list[dict]) -> None:
    keep = {SETTING_PREFIX + value, SETTING_PREFIX + previous_week(value)}
    with app.db() as conn:
        db.set_setting(conn, SETTING_PREFIX + value, items)
        for row in conn.execute("SELECT key FROM settings WHERE key LIKE ?",
                                (SETTING_PREFIX + "%",)).fetchall():
            if row[0] not in keep:
                conn.execute("DELETE FROM settings WHERE key = ?", (row[0],))


# ---------------------------------------------------------------- library image

def _library_index(app) -> dict:
    """Ce que la bibliothèque possède déjà, lu en une connexion courte puis fermée.

    `pairs` (titre, artiste normalisés) et `isrcs` reconnaissent un titre comme
    `dlqueue.find_existing_track` : ISRC d'abord, puis titre et artiste.
    """
    with app.db() as conn:
        artist_rows = conn.execute("SELECT name_key FROM artists").fetchall()
        track_rows = conn.execute(
            "SELECT t.title, ar.name AS artist, t.isrc FROM tracks t "
            "JOIN artists ar ON ar.id = t.artist_id").fetchall()
    pairs = {(name_key(row["title"]), name_key(row["artist"])) for row in track_rows}
    isrcs = {str(row["isrc"]).upper() for row in track_rows if row["isrc"]}
    return {
        "artist_keys": {row[0] for row in artist_rows if row[0]},
        "pairs": pairs,
        "isrcs": isrcs,
    }


def _track_pair(track: dict) -> tuple[str, str]:
    return name_key(track.get("title")), name_key(track.get("artist"))


def _known(track: dict, pairs: set, isrcs: set) -> bool:
    isrc = track.get("isrc")
    if isrc and str(isrc).upper() in isrcs:
        return True
    pair = _track_pair(track)
    return bool(pair[0]) and pair in pairs


def _previous_keys(app, value: str) -> tuple[set, set]:
    """(titres et artistes, ISRC) de la semaine précédente, pour ne pas se répéter."""
    pairs: set = set()
    isrcs: set = set()
    for item in _stored(app, previous_week(value)):
        pairs.add(_track_pair(item))
        if item.get("isrc"):
            isrcs.add(str(item["isrc"]).upper())
    return pairs, isrcs


# ---------------------------------------------------------------- selection

def catalogue_track(track: dict) -> dict:
    """Un titre de catalogue dans la forme exacte de `/api/deezer/albums/<id>`."""
    return {**track, "in_library": None, "liked": None}


def _related(client, seeds: list[dict], artist_keys: set) -> list[dict]:
    """Artistes liés du catalogue qui ne sont pas déjà dans la bibliothèque."""
    found: list[dict] = []
    seen: set[str] = set()
    for seed in seeds:
        deezer_id = seed.get("deezer_id")
        if not deezer_id:
            continue
        try:
            rows = client.related_artists(int(deezer_id), limit=RELATED_LIMIT) or []
        except Exception:  # un client cassé ne doit jamais casser la sélection
            rows = []
        for artist in rows:
            if not isinstance(artist, dict):
                continue
            key = name_key(artist.get("name"))
            if not key or key in artist_keys or key in seen:
                continue
            seen.add(key)
            found.append(artist)
            if len(found) >= RELATED_MAX:
                return found
    return found


def build(app, value: str) -> list[dict]:
    """Construit la sélection d'une semaine. Réseau hors de toute connexion SQLite."""
    value = str(value)
    if not getattr(app.config, "network", True):
        return []
    client = getattr(app, "deezer", None)
    if client is None or not getattr(client, "enabled", True):
        return []
    seeds = mixes.affinity_artists(app, SEED_ARTISTS)
    if not seeds:
        return []
    library = _library_index(app)
    old_pairs, old_isrcs = _previous_keys(app, value)
    pairs = library["pairs"] | old_pairs
    isrcs = library["isrcs"] | old_isrcs

    items: list[dict] = []
    chosen: set[tuple[str, str]] = set()
    for index, artist in enumerate(_related(client, seeds, library["artist_keys"])):
        deezer_id = artist.get("id")
        if not deezer_id:
            continue
        try:
            rows = client.top_tracks(int(deezer_id), limit=TOP_LIMIT) or []
        except Exception:  # même règle : le catalogue ne casse pas la sélection
            rows = []
        wanted = TRACKS_MIN + index % (TRACKS_MAX - TRACKS_MIN + 1)
        kept = 0
        for track in rows:
            if not isinstance(track, dict) or not track.get("title"):
                continue
            pair = _track_pair(track)
            if not pair[0] or pair in chosen or _known(track, pairs, isrcs):
                continue
            chosen.add(pair)
            items.append(catalogue_track(track))
            kept += 1
            if kept >= wanted or len(items) >= MAX_ITEMS:
                break
        if len(items) >= MAX_ITEMS:
            break

    random.Random(value).shuffle(items)
    return items[:MAX_ITEMS]


# ---------------------------------------------------------------- public API

def get(app, value: str | None = None) -> dict:
    """La sélection de la semaine, construite à la demande si elle n'existe pas encore."""
    value = value or week()
    stored = _stored(app, value)
    if stored:
        return {"week": value, "items": stored}
    with _build_lock:
        stored = _stored(app, value)  # une autre demande a pu la remplir entre-temps
        if stored:
            return {"week": value, "items": stored}
        items = build(app, value)
        if items:
            _store(app, value, items)
        return {"week": value, "items": items}


def stored(app, value: str | None = None) -> list[dict]:
    """La sélection déjà gardée pour une semaine, sans rien construire ni appeler le réseau."""
    return _stored(app, value or week())


def ensure(app, value: str | None = None) -> dict:
    """Le planificateur appelle la même construction, une fois par semaine."""
    return get(app, value)


def daily_candidates(app, value: str | None = None) -> list[dict]:
    """Les découvertes que le mix quotidien peut tirer (sa part d'un sixième, décision D9).

    Même source que la sélection de la semaine (artistes liés aux artistes d'affinité, titres
    populaires), mais tout ce qu'elle ne retient pas : la sélection, qui fait le mix « Découverte »,
    est construite d'abord puis écartée, comme la bibliothèque et la semaine précédente. Sans
    sélection (réseau coupé, catalogue muet), rien : le mix quotidien ne doit pas tirer un titre que
    la sélection prendrait plus tard dans la semaine. Les réponses du catalogue sont en cache
    (`deezer.py`), donc ces appels répètent ceux de `build` sans repartir sur le réseau.
    """
    value = str(value or week())
    if not getattr(app.config, "network", True):
        return []
    client = getattr(app, "deezer", None)
    if client is None or not getattr(client, "enabled", True):
        return []
    selection = get(app, value)["items"]
    if not selection:
        return []
    seeds = mixes.affinity_artists(app, SEED_ARTISTS)
    library = _library_index(app)
    old_pairs, old_isrcs = _previous_keys(app, value)
    pairs = library["pairs"] | old_pairs | {_track_pair(item) for item in selection}
    isrcs = library["isrcs"] | old_isrcs | {str(item["isrc"]).upper() for item in selection if item.get("isrc")}

    items: list[dict] = []
    chosen: set[tuple[str, str]] = set()
    for artist in _related(client, seeds, library["artist_keys"]):
        deezer_id = artist.get("id")
        if not deezer_id:
            continue
        try:
            rows = client.top_tracks(int(deezer_id), limit=TOP_LIMIT) or []
        except Exception:  # même règle que la sélection
            rows = []
        for track in rows:
            if not isinstance(track, dict) or not track.get("title"):
                continue
            pair = _track_pair(track)
            if not pair[0] or pair in chosen or _known(track, pairs, isrcs):
                continue
            chosen.add(pair)
            items.append(catalogue_track(track))
    return items
