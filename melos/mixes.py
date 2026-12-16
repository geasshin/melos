"""Daily mixes: one blended « Mix quotidien », « Nouveautés » and « En boucle », renewed every day.

Contract (see docs/contrat.md § Mix):

    ensure_today(app) -> list[dict]       # generates today's mixes once (local date), returns summaries
    generate(app, day: str, force=False) -> list[dict]
    list_mixes(app) -> {"day", "items": [MixSummary]}
    mix_detail(app, mix_id) -> {"mix": MixSummary, "tracks": [Track], "catalog": [CatalogEntry]}
    affinity_artists(app, limit=5) -> [{id, name, name_key, deezer_id, affinity}]  # découvertes

    MixSummary = {id, slot, kind, name, subtitle, day, track_count, duration, covers: [≤4 cover urls],
                  seed_artist_id, hue (0-359, for the client's colour)}
    CatalogEntry = catalogue track of /api/discoveries + {"position"}: its index in the whole mix
                   (library tracks and catalogue entries together, in playing order). In `mix_detail`,
                   `in_library`, `liked` and `muted` say whether the library holds it now (ISRC, else title and
                   artist), so a discovery listened to or kept since plays from the Mac.

Rules (décision D9 du 9 décembre 2026, docs/ROADMAP.md):
- Four mixes in all: « Mix quotidien » (slot 1), « Nouveautés » (slot 4), « En boucle » (slot 6), and
  the weekly « Découverte » mix (slot 7, décision D11).
- Slot 7 « Découverte » (kind 'discovery'): the week's selection of discoveries.py (the affinity
  artists themselves and their related artists, catalogue tracks the library does not hold, plus
  library tracks heard a few times but never liked; nothing proposed in the last twelve months),
  every entry a catalogue entry. Its order is drawn by the ISO week, random.Random(f"{week}:7"), with
  no artist twice in a row when avoidable: the mix is the same all week and changes the next. No
  selection (network off and nothing stored, empty catalogue): no slot. A day already drawn without
  it gets it on the next read as soon as the week's selection is stored, without touching the network.
- Slot 1 « Mix quotidien » (kind 'daily'), a single blend of the library, by shares of its size:
    1/3 rotation   tracks played these last 14 days; « En boucle » shares them, by nature;
    1/4 neglected  liked tracks played three times or more, not played for 60 days;
    1/4 explore    tracks started once or twice, and never-played tracks of a liked artist (an artist
                   with a liked track already played) of whom less than half the tracks were played;
    1/6 discovery  catalogue tracks from discoveries.daily_candidates (the affinity artists and
                   their related artists), never one of the week's « Découverte » selection; none
                   without network. A library too small to fill its share keeps the discoveries to
                   a sixth of the mix actually drawn (20 library tracks: 4 discoveries, not 8).
  Size: two and a half hours at the library's average duration, between 40 and 60 entries. A short
  share is filled by the fallback ladder: first what the other pools did not take, then the best
  remaining library tracks (liked, played, artist affinity). « En boucle » and the daily mix share
  tracks freely (decision of 9 December: what turns these days is in both); the tracks of
  "Nouveautés" are left aside only when the library has enough to fill both (a brand-new library sits
  entirely in "Nouveautés"). Fewer than 6 library tracks
  left: no daily mix. The two first entries are familiar (played these two weeks, or three times
  or more), two catalogue entries never follow each other, no artist twice in a row when avoidable.
- Deterministic for a given (library, day): random.Random(f"{day}:{slot}").
- Artist affinity = Σ plays exp(-age_days/14) + 2·likes + 0.5·tracks added in the last 30 days
  (+ a small base per track so a fresh library still ranks artists).
- Slot 4 "Nouveautés" (kind 'recent'): the liked tracks (the library, décision D4) added in the last
  30 days or the 30 latest liked additions, whichever set is larger, newest first, if ≥ 5 (so it stays
  while the library has 5 tracks, even when nothing was added for a month). A passing listen or a
  Radar release not liked is not an addition. Distinct from the Radar, which follows artists, not
  the library.
- Slot 6 "En boucle" (kind 'loop'): the most played tracks of the last 14 days, counting a play
  only when it completed or lasted more than 30 s (the rows `plays` already implies, see stats.py),
  ordered by play count, 30 at most, if ≥ 8.
- An empty library yields []. Mixes of previous days are deleted when today's are generated.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import random
import sqlite3
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote

from . import models
from .db import now_iso
from .http import HttpError
from .scheduler import local_day

log = logging.getLogger("melos.mixes")

HALF_LIFE_DAYS = 14.0
LIKE_WEIGHT = 2.0
ADDED_WEIGHT = 0.5
BASE_PER_TRACK = 0.05
AFFINITY_DAYS = 30

RECENT_DAYS = 30
RECENT_LATEST = 30
RECENT_MIN = 5
RECENT_SLOT = 4
RECENT_HUE = 35

LOOP_DAYS = 14
LOOP_MIN = 8
LOOP_MAX = 30
LOOP_SLOT = 6
LOOP_HUE = 300

DISCOVERY_SLOT = 7
DISCOVERY_KIND = "discovery"
DISCOVERY_NAME = "Découverte"
DISCOVERY_HUE = 140

DAILY_SLOT = 1
DAILY_NAME = "Mix quotidien"
# Trente titres, toujours (décision d'Aurélien, 10 décembre 2026) : la taille ne dépend plus de la
# durée moyenne de la bibliothèque, un mix qu'on connaît vaut mieux qu'un mix qui change de longueur.
DAILY_SIZE = 30
DAILY_MIN_LIBRARY = 6         # en dessous, pas de mix quotidien plutôt qu'un mix qui n'en est pas un
ROTATION_DAYS = 14
NEGLECTED_DAYS = 60
NEGLECTED_MIN_PLAYS = 3
STARTED_MAX_PLAYS = 2
FAMILIAR_MIN_PLAYS = 3
EXPLORED_MAX_SHARE = 0.5
# Trois titres au plus par artiste dans le mix quotidien, tant que la bibliothèque le permet (C-51,
# 16 décembre 2026) : sans plafond, l’artiste le plus écouté prenait un tiers du mix tous les jours.
DAILY_ARTIST_MAX = 3
LIBRARY_POOLS = ("rotation", "neglected", "explore")
# Les créneaux d'avant D9 (« Mix quotidien 2 » et 3, « Redécouvertes ») : un jour qui en porte encore
# un a été tiré par l'ancien code, on le refait plutôt que de garder trois mix jusqu'à minuit.
LEGACY_SLOTS = (2, 3, 5)


# ---------------------------------------------------------------- helpers

def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.strptime(str(value), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _artist_hue(name_key: str | None) -> int:
    digest = hashlib.sha1((name_key or "").encode("utf-8")).hexdigest()
    return int(digest[:12], 16) % 360


def _entries(row: sqlite3.Row | dict) -> list:
    """Les entrées d'un mix dans l'ordre : identifiants de titres et `{"catalog": titre}`."""
    raw = row["track_ids"]
    try:
        entries = json.loads(raw) if isinstance(raw, str) else list(raw)
    except (TypeError, ValueError):
        return []
    return entries if isinstance(entries, list) else []


def _is_catalog(entry) -> bool:
    return isinstance(entry, dict) and isinstance(entry.get("catalog"), dict)


def _track_ids(row: sqlite3.Row | dict) -> list[int]:
    """Les titres de la bibliothèque d'un mix ; les découvertes du catalogue n'y sont pas."""
    ids: list[int] = []
    for entry in _entries(row):
        if isinstance(entry, bool) or not isinstance(entry, (int, str)):
            continue
        try:
            ids.append(int(entry))
        except ValueError:
            continue
    return ids


def _contents(conn: sqlite3.Connection, row: sqlite3.Row | dict, music_dir) -> tuple[list[dict], list[dict]]:
    """(titres de la bibliothèque, découvertes avec leur `position`), dans l'ordre du mix.

    La position compte toutes les entrées montrées : un titre supprimé depuis ne laisse pas de trou.
    """
    by_id = {t["id"]: t for t in models.get_tracks(conn, _track_ids(row), music_dir)}
    tracks: list[dict] = []
    catalog: list[dict] = []
    for entry in _entries(row):
        if _is_catalog(entry):
            catalog.append({**entry["catalog"], "position": len(tracks) + len(catalog)})
            continue
        if isinstance(entry, bool) or not isinstance(entry, (int, str)):
            continue
        try:
            track = by_id.get(int(entry))
        except ValueError:
            continue
        if track is not None:
            tracks.append(track)
    return tracks, catalog


# ---------------------------------------------------------------- snapshot

def _snapshot(app, day: str) -> dict:
    """Read everything the mixes need in one short connection, then close it."""
    now = datetime.now(timezone.utc)
    since_added = _iso(now - timedelta(days=AFFINITY_DAYS))
    with app.db() as conn:
        # Un titre masqué ne compte nulle part : ni dans les réserves, ni dans la taille du mix, ni
        # dans « Nouveautés » et « En boucle », qui lisent la même photographie.
        tracks = [t for t in models.query_tracks(conn, order="t.id") if not t.get("muted")]
        liked_at = {r["id"]: r["liked_at"] for r in conn.execute("SELECT id, liked_at FROM tracks").fetchall()}
        artists = {r["id"]: dict(r) for r in conn.execute(
            "SELECT id, name, name_key, deezer_id FROM artists").fetchall()}
        play_rows = conn.execute(
            "SELECT t.artist_id AS artist_id, p.played_at AS played_at FROM plays p JOIN tracks t ON t.id = p.track_id"
        ).fetchall()
        like_counts = {r[0]: r[1] for r in conn.execute(
            "SELECT artist_id, COUNT(*) FROM tracks WHERE liked = 1 GROUP BY artist_id").fetchall()}
        add_counts = {r[0]: r[1] for r in conn.execute(
            "SELECT artist_id, COUNT(*) FROM tracks WHERE added_at >= ? GROUP BY artist_id", (since_added,)).fetchall()}
        # « En boucle » : ce qui tourne ces deux dernières semaines. Une ligne de `plays` n'existe
        # qu'au-delà de 30 s ou à la moitié du titre (voir stats.py) ; `completed` et `seconds` le
        # redonnent sans supposer que le client a toujours respecté la règle.
        # Le mix quotidien lit la même fenêtre (sa part « ce qui tourne ») : la requête n'est donc pas
        # bornée à trente, et « En boucle » prend la tête de la même liste.
        loop_cut = _iso(now - timedelta(days=LOOP_DAYS))
        loop_rows = conn.execute(
            """SELECT p.track_id AS track_id, COUNT(*) AS plays, COALESCE(SUM(p.seconds), 0) AS seconds
               FROM plays p JOIN tracks t ON t.id = p.track_id
               WHERE p.played_at >= ? AND (p.completed = 1 OR COALESCE(p.seconds, 0) > 30)
               GROUP BY p.track_id ORDER BY plays DESC, seconds DESC, p.track_id""",
            (loop_cut,)).fetchall()

    for track in tracks:
        track["liked_at"] = liked_at.get(track["id"])

    per_artist: dict[int, int] = {}
    for track in tracks:
        per_artist[track["artist_id"]] = per_artist.get(track["artist_id"], 0) + 1

    affinity = {
        artist_id: BASE_PER_TRACK * count
        + LIKE_WEIGHT * like_counts.get(artist_id, 0)
        + ADDED_WEIGHT * add_counts.get(artist_id, 0)
        for artist_id, count in per_artist.items()
    }
    for row in play_rows:
        played = _parse_iso(row["played_at"])
        artist_id = row["artist_id"]
        if played is None or artist_id not in per_artist:
            continue
        age_days = max(0.0, (now - played).total_seconds() / 86400.0)
        affinity[artist_id] = affinity.get(artist_id, 0.0) + math.exp(-age_days / HALF_LIFE_DAYS)

    ranked = [artists[i] for i in per_artist if i in artists]
    for artist in ranked:
        artist["affinity"] = round(affinity.get(artist["id"], 0.0), 6)
    ranked.sort(key=lambda a: (-a["affinity"], a["name_key"]))

    # « Nouveautés » : ajoutés depuis un mois, ou les trente derniers ajouts, le plus grand des deux.
    # La liste triée du plus récent rend les deux ensembles sous forme de préfixes : l'union est donc
    # le plus long des deux préfixes. La bibliothèque est la liste des titres aimés (D4) : une écoute
    # de passage ou une sortie du Radar non aimée n'en est pas un ajout.
    # « Nouveautés » : les trente derniers titres aimés, dans l'ordre du like (décision du
    # 10 décembre 2026). Plus de fenêtre de date ni de tri par date d'ajout : un titre retrouvé et
    # aimé aujourd'hui est une nouveauté pour Aurélien, un titre importé il y a deux mois n'en est
    # plus une.
    newest = sorted((t for t in tracks if t.get("liked")),
                    key=lambda t: (t.get("liked_at") or "", t["id"]), reverse=True)
    recent = newest[:RECENT_LATEST]

    # « En boucle » : l'ordre est celui des écoutes, la fenêtre de quatorze jours est déjà posée.
    by_id = {t["id"]: t for t in tracks}
    # « En boucle » ne garde que des titres aimés : un titre écouté puis retiré ne s'y invite pas.
    loop = [by_id[row["track_id"]] for row in loop_rows
            if row["track_id"] in by_id and by_id[row["track_id"]].get("liked")][:LOOP_MAX]
    recent_plays = {row["track_id"]: int(row["plays"]) for row in loop_rows if row["track_id"] in by_id}

    return {
        "day": day,
        "now": now,
        "tracks": tracks,
        "ranked": ranked,
        "affinity": {a["id"]: a["affinity"] for a in ranked},
        "recent": recent,
        "loop": loop,
        "recent_plays": recent_plays,
    }


# ---------------------------------------------------------------- selection

def _subtitle(tracks: list[dict]) -> str:
    names: list[str] = []
    for track in tracks:
        name = (track.get("artist") or "").strip()
        if name and name not in names:
            names.append(name)
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} et {names[1]}"
    return f"{names[0]}, {names[1]} et plus"


def _interleave(tracks: list[dict], rng: random.Random, first_artist: int | None = None,
                artist=lambda t: t["artist_id"]) -> list[dict]:
    """Round-robin by artist, most remaining first, so no artist repeats back to back."""
    groups: dict = {}
    order: list = []
    for track in tracks:
        key = artist(track)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(track)
    out: list[dict] = []
    last: int | None = None
    first = True
    while any(groups.values()):
        keys = [k for k in order if groups[k] and k != last]
        if not keys:
            keys = [k for k in order if groups[k]]
        if first and first_artist in keys:
            key = first_artist
        else:
            most = max(len(groups[k]) for k in keys)
            best = [k for k in keys if len(groups[k]) == most]
            key = best[0] if len(best) == 1 else best[rng.randrange(len(best))]
        out.append(groups[key].pop(0))
        last = key
        first = False
    return _spread_adjacent(out, key=artist)


def _spread_adjacent(tracks: list[dict], start: int = 1, key=lambda t: t["artist_id"]) -> list[dict]:
    """Déplace un titre quand deux morceaux du même artiste se suivent.

    Le tourniquet laisse parfois deux restes du même artiste côte à côte en fin de liste, quand un
    artiste pèse plus lourd que les autres. On échange avec le premier titre suivant qui ne crée pas
    de nouveau doublon ; si aucun ne convient, on laisse tel quel plutôt que de tourner en boucle.
    `start` protège la tête de liste : rien avant cet indice ne bouge. `key` dit qui est l'artiste
    (l'identifiant de la bibliothèque, ou le nom normalisé d'un titre du catalogue).
    """
    for i in range(max(1, start), len(tracks)):
        if key(tracks[i]) != key(tracks[i - 1]):
            continue
        for j in range(i + 1, len(tracks)):
            before = key(tracks[i - 1])
            after = key(tracks[j + 1]) if j + 1 < len(tracks) else None
            if key(tracks[j]) != before and key(tracks[j]) != after:
                tracks[i], tracks[j] = tracks[j], tracks[i]
                break
    return tracks


def _weighted_sample(pool: list[dict], count: int, weight, rng: random.Random) -> list[dict]:
    """Tirage sans remise pondéré (Efraimidis et Spirakis), figé par le générateur du jour.

    Un titre de poids double a deux fois plus de chances de sortir, et tous les titres gardent leur
    chance : le mix change chaque jour sans perdre ses meilleurs candidats.
    """
    if count <= 0 or not pool:
        return []
    keyed = [(rng.random() ** (1.0 / max(float(weight(t)), 1e-6)), t) for t in pool]
    keyed.sort(key=lambda pair: (-pair[0], pair[1]["id"]))
    return [t for _, t in keyed[:count]]


def _daily_quotas(size: int) -> dict[str, int]:
    """Un tiers, un quart, le reste en exploration : la découverte a son propre mix (10 décembre)."""
    rotation = round(size / 3)
    neglected = round(size / 4)
    return {"rotation": rotation, "neglected": neglected, "explore": size - rotation - neglected}


def _daily_pools(snap: dict, excluded: set[int]) -> dict[str, list[dict]]:
    """Range chaque titre libre dans une seule réserve, dans l'ordre des parts.

    `excluded` porte les titres des autres mix du jour : aucun n'entre dans une réserve, donc aucun
    ne peut sortir au tirage, ni par l'échelle de repli.
    """
    now = snap["now"]
    neglect_cut = _iso(now - timedelta(days=NEGLECTED_DAYS))
    recent_plays = snap["recent_plays"]
    tracks = snap["tracks"]

    # « Discographies d’artistes aimés peu parcourues » (D9) : tout artiste de la bibliothèque compte,
    # puisque la bibliothèque, ce sont les titres aimés (C-51, 16 décembre 2026). La règle d’avant
    # exigeait qu’un de ses titres ait déjà été écouté : sur la vraie bibliothèque, 65 artistes sur 75
    # et 860 titres sur 955 n’entraient jamais dans le mix, qui tournait sur les mêmes huit artistes.
    owned: dict[int, int] = {}
    played: dict[int, int] = {}
    for t in tracks:
        owned[t["artist_id"]] = owned.get(t["artist_id"], 0) + 1
        if (t.get("play_count") or 0) > 0 or t["id"] in recent_plays:
            played[t["artist_id"]] = played.get(t["artist_id"], 0) + 1

    pools: dict[str, list[dict]] = {name: [] for name in LIBRARY_POOLS}
    for t in tracks:
        if t["id"] in excluded:
            continue
        # Un titre qu'on n'aime pas ne s'invite dans aucun mix (décision d'Aurélien, 10 décembre) :
        # c'est le like qui met un titre dans la bibliothèque, et les mix lisent la bibliothèque.
        if not t.get("liked"):
            continue
        plays = t.get("play_count") or 0
        if recent_plays.get(t["id"]):
            pools["rotation"].append(t)
        elif t.get("liked") and plays >= NEGLECTED_MIN_PLAYS and (t.get("last_played_at") or "") < neglect_cut:
            pools["neglected"].append(t)
        elif 1 <= plays <= STARTED_MAX_PLAYS:
            pools["explore"].append(t)
        elif plays == 0 and played.get(t["artist_id"], 0) / owned[t["artist_id"]] < EXPLORED_MAX_SHARE:
            pools["explore"].append(t)
    return pools


def _familiar(track: dict, recent_plays: dict[int, int]) -> bool:
    return bool(recent_plays.get(track["id"])) or (track.get("play_count") or 0) >= FAMILIAR_MIN_PLAYS


def _daily_order(library: list[dict], catalog: list[dict], recent_plays: dict[int, int],
                 rng: random.Random) -> list[dict]:
    """L'ordre d'écoute : deux titres familiers d'abord, jamais deux découvertes de suite.

    Les titres de la bibliothèque sont mêlés puis alternés par artiste ; les découvertes se glissent
    ensuite à intervalles réguliers, une au plus entre deux titres connus, jamais dans les deux
    premières places.
    """
    shuffled = list(library)
    rng.shuffle(shuffled)
    ordered = _interleave(shuffled, rng)
    familiar = [t for t in ordered if _familiar(t, recent_plays)]
    head: list[dict] = []
    if familiar:
        head.append(familiar[0])
        others = [t for t in familiar[1:] if t["artist_id"] != familiar[0]["artist_id"]] or familiar[1:]
        if others:
            head.append(others[0])
    head_ids = {t["id"] for t in head}
    ordered = _spread_adjacent(head + [t for t in ordered if t["id"] not in head_ids], start=len(head))

    count = min(len(catalog), max(0, len(ordered) - 1))
    gaps = [1 + int((j + 0.5) * (len(ordered) - 1) / count) for j in range(count)] if count else []
    out: list[dict] = []
    pending = list(zip(gaps, catalog[:count]))
    for index, track in enumerate(ordered):
        out.append(track)
        while pending and pending[0][0] == index:
            out.append({"catalog": pending.pop(0)[1]})
    return out


def _daily_tracks(snap: dict, excluded: set[int], catalog_pool: list[dict] | None = None) -> list[dict]:
    """Le mix quotidien, par parts. Rend une liste d'entrées : titres de la bibliothèque (dict de
    Track) et découvertes (`{"catalog": titre de catalogue}`), dans l'ordre d'écoute."""
    rng = random.Random(f"{snap['day']}:{DAILY_SLOT}")
    recent_plays = snap["recent_plays"]
    affinity = snap["affinity"]
    top_affinity = max(affinity.values(), default=0.0) or 1.0

    size = DAILY_SIZE
    quotas = _daily_quotas(size)
    pools = _daily_pools(snap, excluded)

    weights = {
        "rotation": lambda t: recent_plays.get(t["id"], 1),
        "neglected": lambda t: 1.0 + math.log1p(t.get("play_count") or 0),
        "explore": lambda t: 1.0 + affinity.get(t["artist_id"], 0.0) / top_affinity,
    }

    def best(t: dict) -> float:
        return (1.0 + (1.0 if t.get("liked") else 0.0) + math.log1p(t.get("play_count") or 0)
                + affinity.get(t["artist_id"], 0.0) / top_affinity)

    # Aucune découverte dans le quotidien : les quatre mix ne jouent que des titres aimés, seule
    # Découverte propose des inconnus (décision d'Aurélien, 10 décembre 2026).
    catalog: list[dict] = []
    library_target = size

    picked: list[dict] = []
    taken: set[int] = set()
    per_artist: dict = {}

    def take(pool: list[dict], count: int, weight, cap: int | None) -> None:
        for track in _weighted_sample(pool, len(pool), weight, rng):
            if count <= 0:
                return
            if track["id"] in taken:
                continue
            if cap is not None and per_artist.get(track["artist_id"], 0) >= cap:
                continue
            picked.append(track)
            taken.add(track["id"])
            per_artist[track["artist_id"]] = per_artist.get(track["artist_id"], 0) + 1
            count -= 1

    for name in LIBRARY_POOLS:
        take(pools[name], quotas[name], weights[name], DAILY_ARTIST_MAX)

    # Échelle de repli : ce que les autres réserves n'ont pas pris, puis les meilleurs titres libres.
    leftovers = [t for name in LIBRARY_POOLS for t in pools[name] if t["id"] not in taken]
    take(leftovers, library_target - len(picked), best, DAILY_ARTIST_MAX)
    # L'échelle de repli ne puise que dans les titres aimés, comme les réserves : sans ce filtre,
    # une écoute de passage écoutée hier entrait dans le mix par la porte de derrière.
    rest = [t for t in snap["tracks"]
            if t.get("liked") and t["id"] not in taken and t["id"] not in excluded]
    take(rest, library_target - len(picked), best, DAILY_ARTIST_MAX)
    # Une bibliothèque de deux ou trois artistes ne remplirait pas le mix sous le plafond : il monte
    # d’un cran à la fois, en dernier recours, pour que le mix reste plein et réparti entre eux.
    cap = DAILY_ARTIST_MAX
    while len(picked) < library_target and cap < library_target:
        cap += 1
        take(rest, library_target - len(picked), best, cap)

    if len(picked) < DAILY_MIN_LIBRARY:
        return []
    return _daily_order(picked, catalog, recent_plays, rng)


def _plan_row(slot: int, kind: str, name: str, subtitle: str, seed_artist_id: int | None,
              tracks: list[dict]) -> dict:
    return {
        "slot": slot,
        "kind": kind,
        "name": name,
        "subtitle": subtitle,
        "seed_artist_id": seed_artist_id,
        "track_ids": [t if _is_catalog(t) else t["id"] for t in tracks],
    }


def _plan(snap: dict, catalog_pool: list[dict] | None = None) -> list[dict]:
    """Les mix du jour. Le quotidien se tire en dernier, hors des titres que les autres ont pris."""
    if not snap["tracks"]:
        return []
    others: list[dict] = []
    if len(snap["recent"]) >= RECENT_MIN:
        others.append(_plan_row(RECENT_SLOT, "recent", "Nouveautés",
                                "Les derniers ajouts à la bibliothèque", None, snap["recent"]))
    if len(snap["loop"]) >= LOOP_MIN:
        others.append(_plan_row(LOOP_SLOT, "loop", "En boucle",
                                "Les plus écoutés des quatorze derniers jours", None, snap["loop"]))

    # « En boucle » et le quotidien partagent librement leurs titres : le tiers « ce qui tourne » est par
    # nature dans les deux (décision d'Aurélien, 9 décembre). « Nouveautés » ne prive le quotidien de ses
    # titres que si la bibliothèque a de quoi remplir les deux : une bibliothèque toute neuve est entière
    # dans « Nouveautés » (ses 68 titres réels, le 9 décembre).
    recent_ids = {i for plan in others if plan["kind"] == "recent" for i in plan["track_ids"] if isinstance(i, int)}
    free = sum(1 for t in snap["tracks"] if t["id"] not in recent_ids)
    excluded = recent_ids if free >= DAILY_SIZE else set()
    daily = _daily_tracks(snap, excluded, catalog_pool or [])
    if not daily:
        return others
    library = [t for t in daily if not _is_catalog(t)]
    return [_plan_row(DAILY_SLOT, "daily", DAILY_NAME, _subtitle(library), None, daily)] + others


def _week_of(day: str) -> str:
    """La semaine ISO d'un jour « AAAA-MM-JJ » : la graine du mix Découverte."""
    from . import discoveries
    try:
        return discoveries.week(date.fromisoformat(day))
    except ValueError:
        return discoveries.week()


def _catalog_artist(track: dict) -> str:
    return models.name_key(track.get("artist")) or str(track.get("id"))


def discovery_order(items: list[dict], week: str) -> list[dict]:
    """L'ordre du mix Découverte : tiré par la semaine, jamais deux titres du même artiste de suite.

    La graine est la semaine ISO, pas le jour : le mix, refait chaque jour avec les autres, reste
    le même du lundi au dimanche.
    """
    ordered = [dict(item) for item in items if isinstance(item, dict) and item.get("title")]
    rng = random.Random(f"{week}:{DISCOVERY_SLOT}")
    rng.shuffle(ordered)
    return _interleave(ordered, rng, artist=_catalog_artist)


def _discovery_plan(items: list[dict], week: str) -> dict | None:
    ordered = discovery_order(items, week)
    if not ordered:
        return None
    return _plan_row(DISCOVERY_SLOT, DISCOVERY_KIND, DISCOVERY_NAME, _subtitle(ordered), None,
                     [{"catalog": item} for item in ordered])


def _discovery_selection(app, day: str, build: bool) -> list[dict]:
    """La sélection de la semaine du jour. `build` permet de la construire (réseau) si elle manque ;
    sans lui, seule la sélection déjà gardée compte. Jamais d'exception : le catalogue ne casse pas
    les mix."""
    from . import discoveries
    value = _week_of(day)
    try:
        if build:
            return discoveries.get(app, value)["items"]
        return discoveries.stored(app, value)
    except Exception as exc:
        log.warning("weekly discoveries unavailable (%s): %s", type(exc).__name__, exc)
        return []


def _insert_plan(conn: sqlite3.Connection, day: str, plan: dict, created: str) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO mixes (day, slot, kind, name, subtitle, seed_artist_id, track_ids, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (day, plan["slot"], plan["kind"], plan["name"], plan["subtitle"], plan["seed_artist_id"],
         json.dumps(plan["track_ids"]), created),
    )


def _library_keys(conn: sqlite3.Connection) -> tuple[dict, dict]:
    """(ISRC → titre, (titre, artiste) normalisés → titre) de la bibliothèque, pour reconnaître une
    découverte écoutée ou gardée depuis, comme `dlqueue.find_existing_track`."""
    by_isrc: dict[str, dict] = {}
    by_pair: dict[tuple[str, str], dict] = {}
    for row in conn.execute("SELECT t.id, t.title, t.isrc, t.liked, t.muted, ar.name AS artist FROM tracks t "
                            "JOIN artists ar ON ar.id = t.artist_id ORDER BY t.id").fetchall():
        found = {"id": row["id"], "liked": bool(row["liked"]), "muted": bool(row["muted"])}
        if row["isrc"]:
            by_isrc.setdefault(str(row["isrc"]).upper(), found)
        by_pair.setdefault((models.name_key(row["title"]), models.name_key(row["artist"])), found)
    return by_isrc, by_pair


def _annotate(conn: sqlite3.Connection, catalog: list[dict]) -> list[dict]:
    if not catalog:
        return catalog
    by_isrc, by_pair = _library_keys(conn)
    out = []
    for entry in catalog:
        isrc = str(entry.get("isrc") or "").upper()
        found = (by_isrc.get(isrc) if isrc else None) or by_pair.get(
            (models.name_key(entry.get("title")), models.name_key(entry.get("artist"))))
        out.append({**entry, "in_library": found["id"] if found else None,
                    "liked": found["liked"] if found else None,
                    "muted": found["muted"] if found else None})
    return out


# ---------------------------------------------------------------- serialisation

def _proxied(url) -> str | None:
    """L'adresse d'une pochette distante par `/api/image`, comme `proxied()` côté client."""
    if not url or not isinstance(url, str):
        return None
    if url.startswith("/"):
        return url
    if not url.startswith(("http://", "https://")):
        return None
    return "/api/image?u=" + quote(url, safe="-_.!~*'()")


def _base_hue(conn: sqlite3.Connection, row: sqlite3.Row | dict) -> int:
    if row["kind"] == DISCOVERY_KIND:
        return DISCOVERY_HUE
    if row["kind"] == "recent":
        return RECENT_HUE
    if row["kind"] == "loop":
        return LOOP_HUE
    if row["seed_artist_id"]:
        found = conn.execute("SELECT name_key FROM artists WHERE id = ?", (row["seed_artist_id"],)).fetchone()
        if found:
            return _artist_hue(found[0])
    return _artist_hue(f"slot:{row['slot']}")


def _day_hues(conn: sqlite3.Connection, day: str) -> dict[int, int]:
    """One ink per mix of the day: the client draws six inks (one per 60° sector); two mixes side by side
    never share one. A mix keeps its artist's hue unless an earlier slot already took that sector."""
    used: set[int] = set()
    out: dict[int, int] = {}
    for r in conn.execute("SELECT * FROM mixes WHERE day = ? ORDER BY slot", (day,)).fetchall():
        hue = _base_hue(conn, r)
        for _ in range(6):
            if hue // 60 not in used:
                break
            hue = (hue + 60) % 360
        used.add(hue // 60)
        out[r["id"]] = hue
    return out


def _row_hue(conn: sqlite3.Connection, row: sqlite3.Row | dict) -> int:
    return _day_hues(conn, row["day"]).get(row["id"], _base_hue(conn, row))


def _summary_from_tracks(conn: sqlite3.Connection, row: sqlite3.Row | dict, tracks: list[dict],
                         catalog: list[dict] | tuple = ()) -> dict:
    covers: list[str] = []
    for track in tracks:
        cover = track.get("cover")
        if cover and cover not in covers:
            covers.append(cover)
    # Une découverte n'a qu'une pochette distante : le client ne parle qu'au Mac, donc le proxy.
    for entry in catalog:
        cover = _proxied(entry.get("cover"))
        if len(covers) >= 4:
            break
        if cover and cover not in covers:
            covers.append(cover)
    return {
        "id": row["id"],
        "slot": row["slot"],
        "kind": row["kind"],
        "name": row["name"],
        "subtitle": row["subtitle"],
        "day": row["day"],
        "track_count": len(tracks) + len(catalog),
        "duration": sum(track.get("duration") or 0 for track in [*tracks, *catalog]),
        "covers": covers[:4],
        "seed_artist_id": row["seed_artist_id"],
        "hue": _row_hue(conn, row),
    }


def _summary(conn: sqlite3.Connection, row: sqlite3.Row | dict, music_dir) -> dict:
    tracks, catalog = _contents(conn, row, music_dir)
    return _summary_from_tracks(conn, row, tracks, catalog)


# ---------------------------------------------------------------- public API

def affinity_artists(app, limit: int = 5) -> list[dict]:
    """Les artistes de plus forte affinité, dans le calcul des mixes (`_snapshot`).

    Les découvertes s'en servent pour choisir leurs artistes de départ : une seule formule
    d'affinité dans le projet, jamais deux qui divergeraient.
    """
    snapshot = _snapshot(app, local_day())
    return [dict(artist) for artist in snapshot["ranked"][:max(1, int(limit))]]


def ensure_today(app) -> list[dict]:
    return generate(app, local_day())


def generate(app, day: str, force: bool = False) -> list[dict]:
    day = str(day)
    music_dir = app.music_dir()
    if not force:
        with app.db() as conn:
            rows = conn.execute("SELECT * FROM mixes WHERE day = ? ORDER BY slot", (day,)).fetchall()
            fresh = rows and not any(row["slot"] in LEGACY_SLOTS for row in rows)
            has_discovery = any(row["slot"] == DISCOVERY_SLOT for row in rows)
            if fresh and has_discovery:
                return [_summary(conn, row, music_dir) for row in rows]
        if fresh:
            # Le jour est tiré mais sans mix Découverte (réseau coupé au tirage, ou tiré avant D11) :
            # la sélection gardée depuis le rejoint, sans réseau et sans retirer les autres.
            plan = _discovery_plan(_discovery_selection(app, day, build=False), _week_of(day))
            with app.db() as conn:
                if plan is not None:
                    _insert_plan(conn, day, plan, now_iso())
                rows = conn.execute("SELECT * FROM mixes WHERE day = ? ORDER BY slot", (day,)).fetchall()
                return [_summary(conn, row, music_dir) for row in rows]

    snap = _snapshot(app, day)
    plans = _plan(snap)
    if snap["tracks"]:
        plan = _discovery_plan(_discovery_selection(app, day, build=True), _week_of(day))
        if plan is not None:
            plans.append(plan)

    with app.db() as conn:
        conn.execute("DELETE FROM mixes WHERE day < ?", (day,))
        conn.execute("DELETE FROM mixes WHERE day = ?", (day,))
        created = now_iso()
        for plan in plans:
            _insert_plan(conn, day, plan, created)
        rows = conn.execute("SELECT * FROM mixes WHERE day = ? ORDER BY slot", (day,)).fetchall()
        return [_summary(conn, row, music_dir) for row in rows]


def list_mixes(app) -> dict:
    day = local_day()
    return {"day": day, "items": ensure_today(app)}


def mix_detail(app, mix_id: int) -> dict:
    music_dir = app.music_dir()
    with app.db() as conn:
        row = conn.execute("SELECT * FROM mixes WHERE id = ?", (int(mix_id),)).fetchone()
        if row is None:
            raise HttpError(404, "Mix introuvable.", "mix_not_found")
        tracks, catalog = _contents(conn, row, music_dir)
        catalog = _annotate(conn, catalog)
        return {"mix": _summary_from_tracks(conn, row, tracks, catalog), "tracks": tracks, "catalog": catalog}
