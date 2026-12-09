"""Découvertes de la semaine : des titres du catalogue que la bibliothèque n'a pas, et des
titres de la bibliothèque que l'on connaît sans les avoir aimés.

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

Règles (décisions D11 et du 9 décembre 2026 au soir) :

- les 5 artistes de plus forte affinité de la bibliothèque partent la sélection, avec le
  calcul de `mixes.affinity_artists` (une seule formule d'affinité dans le projet) ;
- leurs artistes liés viennent du catalogue (Deezer `related_artists`, comme les mixes), et
  leurs propres titres populaires aussi (`top_tracks` de leur `deezer_id`) : les morceaux des
  artistes préférés qui ne sont pas encore dans la bibliothèque. Un artiste déjà présent en
  bibliothèque est écarté des artistes liés, comparé par `name_key` ;
- sur les dix premiers titres d'un artiste, la sélection vise les positions 1, 4 et 7 (une très
  populaire, une moyenne, une plus profonde), avec un décalage déterministe tiré de la semaine
  et de l'artiste, sans jamais sortir des positions 1 à 10 ; un artiste qui a moins de titres
  donne ce qui existe. Deux ou trois titres par artiste, comme avant ;
- pour le catalogue, une sortie des trois dernières années passe devant les autres quand
  l'année est connue ; si la moisson récente donne moins de dix titres, la sélection se
  complète avec les plus anciens, dans l'ordre d'affinité. Une année inconnue reste éligible ;
- un titre de la bibliothèque redevient éligible s'il n'a jamais été aimé (`liked = 0`), a été
  écouté une à trois fois (`plays BETWEEN 1 AND 3`), vient d'un des cinq artistes d'affinité,
  a des métadonnées Melos plus vieilles que quatorze jours (`added_at`, à défaut `played_at`)
  et que son fichier est présent ;
- tout titre proposé entre dans le registre cumulatif `discoveries:proposed` avec sa semaine ;
  un titre déjà proposé ne revient jamais, aimé ou non. Douze mois glissants, les plus anciens
  partent à l'écriture. Un titre proposé la semaine où il est construit ne se bloque pas
  lui-même : la sélection d'une semaine reste stable quand on la recalcule ;
- on écarte tout titre déjà en bibliothèque (ISRC, sinon titre et artiste normalisés), tout
  titre de la sélection de la semaine précédente et tout titre du registre ;
- 25 titres au plus, ordre mêlé mais stable pour une même semaine
  (`random.Random(week)`), donc deux appels rendent la même liste ;
- réseau coupé, client absent ou bibliothèque vide : sélection vide, et rien n'est écrit (ni
  sélection ni registre), pour qu'une demande ultérieure puisse réussir.

La forme d'un titre est exactement celle de la fiche d'album du catalogue
(`/api/deezer/albums/<id>`) : le Track Deezer normalisé par `deezer.py`, plus `in_library`
et `liked` à None. Un titre de la bibliothèque redevient éligible sous la même forme, avec
`id` à None : `mixes.mix_detail` le reconnaît par ISRC ou par titre et artiste et le rend
avec son `in_library`, donc il se joue depuis le Mac. Le client peut donc l'écouter
(télécharger et jouer) ou l'aimer (télécharger et garder) avec les gestes existants.

Seules la semaine courante et la précédente restent en base : les plus anciennes partent à
l'écriture de la suivante. Le registre `discoveries:proposed` vit à part et n'est jamais
balayé par ce ménage.
"""
from __future__ import annotations

import random
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import db, mixes
from .models import TRACK_COVER_SQL, cover_url, name_key

SEED_ARTISTS = 5
RELATED_LIMIT = 10
RELATED_MAX = 12
TRACKS_MIN = 2
TRACKS_MAX = 3
TOP_LIMIT = 10
MAX_ITEMS = 25
SETTING_PREFIX = "discoveries:"
PROPOSED_SETTING = "discoveries:proposed"

# Préférence pour le récent (décision du 9 décembre 2026 au soir) : trois années civiles, et une
# sélection complétée par les plus anciens tant que la moisson récente n'atteint pas dix titres.
RECENT_YEARS = 3
RECENT_MIN_ITEMS = 10

# Un titre de la bibliothèque redevient éligible après quatorze jours de métadonnées Melos, jamais
# aimé et écouté une à trois fois.
LIBRARY_MAX_PLAYS = 3
LIBRARY_MIN_AGE_DAYS = 14

# L'échelle de popularité : sur les dix premiers titres d'un artiste, viser 1, 4 et 7, décalés par
# la semaine et l'artiste (jamais avant 1, jamais après 10).
SCALE_POSITIONS = (1, 4, 7)
SCALE_SHIFT = 2

# Registre cumulatif des titres déjà proposés : douze mois glissants.
PROPOSED_DAYS = 365

_build_lock = threading.Lock()


# ---------------------------------------------------------------- weeks

def _monday(value: str | date) -> date | None:
    """Le lundi d'une semaine ISO « 2026-W49 », ou None si la valeur est illisible."""
    if isinstance(value, date):
        return value
    year, _, number = str(value).partition("-W")
    try:
        return date.fromisocalendar(int(year), int(number), 1)
    except (TypeError, ValueError):
        return None


def week(day: date | None = None) -> str:
    """La semaine ISO d'un jour, « 2026-W49 »."""
    moment = day or date.today()
    iso = moment.isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def previous_week(value: str) -> str:
    """La semaine ISO juste avant « 2026-W49 »."""
    monday = _monday(value)
    return week(monday - timedelta(days=7)) if monday else ""


def _week_year(value: str) -> int:
    """L'année ISO d'une semaine, pour situer « les trois dernières années »."""
    year, _, _ = str(value).partition("-W")
    return int(year) if year.isdigit() else date.today().isocalendar().year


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
            # Le registre cumulatif partage le préfixe mais ne se purge pas avec les semaines.
            if row[0] not in keep and row[0] != PROPOSED_SETTING:
                conn.execute("DELETE FROM settings WHERE key = ?", (row[0],))


# ---------------------------------------------------------------- registre des propositions

def _proposed(app) -> list[dict]:
    """Le registre cumulatif `discoveries:proposed`, relu en une connexion courte."""
    with app.db() as conn:
        saved = db.get_setting(conn, PROPOSED_SETTING)
    if not isinstance(saved, list):
        return []
    return [entry for entry in saved if isinstance(entry, dict)]


def _proposed_keys(app, value: str) -> tuple[set, set]:
    """(titres et artistes, ISRC) déjà proposés lors d'une semaine antérieure.

    Les entrées de la semaine en cours ne bloquent pas leur propre reconstruction : la sélection
    d'une semaine est stable, et c'est la semaine suivante qui ne doit pas les reprendre.
    """
    pairs: set = set()
    isrcs: set = set()
    for entry in _proposed(app):
        if str(entry.get("week") or "") >= str(value):
            continue
        pairs.add((name_key(entry.get("title")), name_key(entry.get("artist"))))
        if entry.get("isrc"):
            isrcs.add(str(entry["isrc"]).upper())
    return pairs, isrcs


def _proposed_cutoff(value: str) -> str:
    """La semaine d'il y a douze mois : tout ce qui est plus ancien part à l'écriture."""
    monday = _monday(value)
    return week(monday - timedelta(days=PROPOSED_DAYS)) if monday else ""


def _register(app, value: str, items: list[dict]) -> None:
    """Ajoute les titres proposés au registre, puis purge les entrées de plus de douze mois."""
    if not items:
        return
    cutoff = _proposed_cutoff(value)
    with app.db() as conn:
        saved = db.get_setting(conn, PROPOSED_SETTING)
        entries = [entry for entry in saved if isinstance(entry, dict)] if isinstance(saved, list) else []
        kept = [entry for entry in entries if str(entry.get("week") or "") >= cutoff] if cutoff else entries
        pairs = {(name_key(entry.get("title")), name_key(entry.get("artist"))) for entry in kept}
        isrcs = {str(entry["isrc"]).upper() for entry in kept if entry.get("isrc")}
        changed = len(kept) != len(entries)
        for item in items:
            pair = _track_pair(item)
            isrc = str(item.get("isrc") or "").upper()
            if not pair[0] or pair in pairs or (isrc and isrc in isrcs):
                continue
            kept.append({"title": item.get("title"), "artist": item.get("artist"),
                         "isrc": item.get("isrc") or None, "week": value})
            pairs.add(pair)
            if isrc:
                isrcs.add(isrc)
            changed = True
        if changed:
            db.set_setting(conn, PROPOSED_SETTING, kept)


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


# ---------------------------------------------------------------- titres de la bibliothèque

def _library_item(row) -> dict:
    """Un titre de la bibliothèque dans la forme du catalogue, sans identifiant Deezer."""
    return {
        "id": None,
        "title": row["title"],
        "artist": row["artist"],
        "artist_id": row["artist_id"],
        "album": row["album"],
        "album_id": row["album_id"],
        "duration": row["duration"],
        "isrc": row["isrc"],
        "track_position": row["track_no"],
        "disk_number": row["disc_no"],
        "cover": cover_url(row["cover"]),
        "release_date": str(row["year"]) if row["year"] is not None else None,
    }


def _rediscoveries(app, seeds: list[dict], blocked_pairs: set, blocked_isrcs: set) -> list[dict]:
    """Les titres des artistes d'affinité que la bibliothèque a entendus sans jamais les aimer.

    Conditions (décision du 9 décembre 2026 au soir) : jamais aimé, écouté une à trois fois, des
    métadonnées Melos plus vieilles que quatorze jours (`added_at`, à défaut `last_played_at`), et
    le fichier présent. Le registre et la semaine précédente écartent ceux déjà proposés.
    """
    artist_ids = [int(seed["id"]) for seed in seeds if seed.get("id") is not None]
    if not artist_ids:
        return []
    cutoff = (datetime.now(timezone.utc) - timedelta(days=LIBRARY_MIN_AGE_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    marks = ",".join("?" for _ in artist_ids)
    with app.db() as conn:
        rows = conn.execute(
            "SELECT t.id, t.artist_id, t.title, ar.name AS artist, t.album_id, al.title AS album, "
            "t.track_no, t.disc_no, COALESCE(t.year, al.year) AS year, t.duration, t.isrc, "
            + TRACK_COVER_SQL + " AS cover, t.path "
            "FROM tracks t JOIN artists ar ON ar.id = t.artist_id "
            "LEFT JOIN albums al ON al.id = t.album_id "
            f"WHERE t.artist_id IN ({marks}) AND COALESCE(t.liked, 0) = 0 "
            "AND t.play_count BETWEEN 1 AND ? "
            "AND COALESCE(t.added_at, t.last_played_at) < ? ORDER BY t.id",
            (*artist_ids, LIBRARY_MAX_PLAYS, cutoff)).fetchall()
    by_artist: dict[int, list] = {}
    for row in rows:
        by_artist.setdefault(int(row["artist_id"]), []).append(row)
    items: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for seed in seeds:  # dans l'ordre d'affinité
        artist_id = seed.get("id")
        if artist_id is None:
            continue
        for row in by_artist.get(int(artist_id), []):
            path = row["path"]
            if not path or not Path(path).exists():
                continue
            item = _library_item(row)
            pair = _track_pair(item)
            isrc = str(item.get("isrc") or "").upper()
            if not pair[0] or pair in seen or pair in blocked_pairs:
                continue
            if isrc and isrc in blocked_isrcs:
                continue
            seen.add(pair)
            items.append(item)
    return items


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


def _sources(client, seeds: list[dict], artist_keys: set) -> list[dict]:
    """Les artistes moissonnés : les cinq d'affinité eux-mêmes, puis leurs artistes liés.

    Les artistes d'affinité sont déjà dans la bibliothèque ; leurs `top_tracks` apportent les
    morceaux d'eux que l'on n'a pas encore aimés (décision du 9 décembre 2026 au soir).
    """
    sources: list[dict] = []
    for seed in seeds:
        deezer_id = seed.get("deezer_id")
        if deezer_id:
            sources.append({"id": deezer_id, "name": seed.get("name")})
    sources.extend(_related(client, seeds, artist_keys))
    return sources


def _scale_positions(wanted: int, value: str, deezer_id) -> list[int]:
    """Les positions visées dans le top d'un artiste : 1, 4 et 7, décalées par semaine et artiste."""
    shift = random.Random(f"{value}:{deezer_id}").randrange(-SCALE_SHIFT, SCALE_SHIFT + 1)
    positions: list[int] = []
    for base in SCALE_POSITIONS[:max(0, int(wanted))]:
        position = min(TOP_LIMIT, max(1, base + shift))
        if position not in positions:
            positions.append(position)
    return positions


def _pick_ranked(rows: list[dict], wanted: int, value: str, deezer_id,
                 pairs: set, isrcs: set, chosen: set) -> list[dict]:
    """Prend 2 ou 3 titres d'un artiste aux positions de l'échelle, au plus près du disponible.

    La position dans `top_tracks` est le seul signal de popularité. Un rang visé déjà connu ou
    déjà pris se rabat sur le titre éligible le plus proche ; un artiste court donne ce qu'il a.
    """
    eligible: list[tuple[int, dict]] = []
    for position, track in enumerate(rows, start=1):
        if not isinstance(track, dict) or not track.get("title"):
            continue
        pair = _track_pair(track)
        if not pair[0] or pair in chosen or _known(track, pairs, isrcs):
            continue
        eligible.append((position, track))
    picked: list[dict] = []
    used: set[int] = set()
    for target in _scale_positions(wanted, value, deezer_id):
        left = [(position, track) for position, track in eligible if position not in used]
        if not left:
            break
        position, track = min(left, key=lambda item: (abs(item[0] - target), item[0]))
        used.add(position)
        picked.append(track)
        chosen.add(_track_pair(track))
    return picked


def _release_year(track: dict) -> int | None:
    raw = track.get("release_date")
    if not isinstance(raw, str) or len(raw) < 4 or not raw[:4].isdigit():
        return None
    return int(raw[:4])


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
    proposed_pairs, proposed_isrcs = _proposed_keys(app, value)
    blocked_pairs = old_pairs | proposed_pairs
    blocked_isrcs = old_isrcs | proposed_isrcs
    pairs = library["pairs"] | blocked_pairs
    isrcs = library["isrcs"] | blocked_isrcs
    rediscoveries = _rediscoveries(app, seeds, blocked_pairs, blocked_isrcs)

    recent: list[dict] = []
    unknown: list[dict] = []
    old: list[dict] = []
    chosen: set[tuple[str, str]] = set()
    year = _week_year(value)
    for index, artist in enumerate(_sources(client, seeds, library["artist_keys"])):
        deezer_id = artist.get("id")
        if not deezer_id:
            continue
        try:
            rows = client.top_tracks(int(deezer_id), limit=TOP_LIMIT) or []
        except Exception:  # même règle : le catalogue ne casse pas la sélection
            rows = []
        wanted = TRACKS_MIN + index % (TRACKS_MAX - TRACKS_MIN + 1)
        for track in _pick_ranked(rows, wanted, value, deezer_id, pairs, isrcs, chosen):
            release = _release_year(track)
            if release is None:
                unknown.append(track)        # année inconnue : éligible comme avant
            elif release >= year - (RECENT_YEARS - 1):
                recent.append(track)
            else:
                old.append(track)

    selected = recent + unknown + rediscoveries
    if len(recent) < RECENT_MIN_ITEMS:
        selected += old                      # moisson récente courte : on complète, affinité d'abord
    selected = selected[:MAX_ITEMS]
    if not selected:
        return []
    random.Random(value).shuffle(selected)
    _register(app, value, selected)
    return [catalogue_track(track) for track in selected]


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

    Même source que la sélection de la semaine (artistes d'affinité, leurs artistes liés, titres
    populaires), mais tout ce qu'elle ne retient pas : la sélection, qui fait le mix « Découverte »,
    est construite d'abord puis écartée, comme la bibliothèque, la semaine précédente et le registre
    des propositions. Sans sélection (réseau coupé, catalogue muet), rien : le mix quotidien ne doit
    pas tirer un titre que la sélection prendrait plus tard dans la semaine. Les réponses du
    catalogue sont en cache (`deezer.py`), donc ces appels répètent ceux de `build` sans repartir
    sur le réseau.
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
    proposed_pairs, proposed_isrcs = _proposed_keys(app, value)
    pairs = (library["pairs"] | old_pairs | proposed_pairs
             | {_track_pair(item) for item in selection})
    isrcs = (library["isrcs"] | old_isrcs | proposed_isrcs
             | {str(item["isrc"]).upper() for item in selection if item.get("isrc")})

    items: list[dict] = []
    chosen: set[tuple[str, str]] = set()
    for artist in _sources(client, seeds, library["artist_keys"]):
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
