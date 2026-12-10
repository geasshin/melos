"""Mix quotidien unique (décision D9) : parts, exclusion des autres mix, ordre, tirage figé par la date.

Une bibliothèque fictive de 136 titres et un historique d'écoutes fabriqué, de quoi remplir chaque
part : la mesure porte sur le mix réellement écrit en base, relu par `mix_detail`.
"""
from __future__ import annotations

import itertools
from datetime import datetime, timedelta, timezone

from conftest import add_track
from melos import discoveries, mixes
from melos.deezer import DeezerClient
from melos.models import name_key

DAY = "2026-12-08"          # même semaine ISO que le lendemain : la sélection Découverte ne bouge pas
NEXT_DAY = "2026-12-09"
DURATION = 200
SIZE = 30                  # trente titres, toujours (décision du 10 décembre 2026)

_COUNTER = itertools.count()


def _ago(days: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _add(app, tmp_path, artist: str, title: str, added_days: float = 120) -> int:
    path = tmp_path / f"{name_key(artist).replace(' ', '-')}-{next(_COUNTER)}.m4a"
    return add_track(app, path, title, artist, None, added_at=_ago(added_days), duration=DURATION)


def _history(app, track_id: int, play_count: int, last_days: float) -> None:
    with app.db() as conn:
        conn.execute("UPDATE tracks SET play_count = ?, last_played_at = ? WHERE id = ?",
                     (play_count, _ago(last_days), track_id))


def _plays(app, track_id: int, count: int, days_ago: float = 2) -> None:
    with app.db() as conn:
        for _ in range(count):
            conn.execute("INSERT INTO plays (track_id, played_at, seconds, completed) VALUES (?, ?, 180, 1)",
                         (track_id, _ago(days_ago)))
        conn.execute("UPDATE tracks SET play_count = play_count + ?, last_played_at = ? WHERE id = ?",
                     (count, _ago(days_ago), track_id))


class CatalogFake:
    """Catalogue de test : chaque artiste de la bibliothèque a des artistes liés absents, dix titres chacun."""

    def __init__(self, related: dict[int, list[dict]], top: dict[int, list[dict]]):
        self.related = related
        self.top = top

    def related_artists(self, deezer_id: int, limit: int = 10) -> list[dict]:
        return [dict(a) for a in self.related.get(int(deezer_id), [])][:limit]

    def top_tracks(self, deezer_id: int, limit: int = 10) -> list[dict]:
        return [dict(t) for t in self.top.get(int(deezer_id), [])][:limit]


def _catalog(seed_ids: list[int]) -> CatalogFake:
    related: dict[int, list[dict]] = {}
    top: dict[int, list[dict]] = {}
    for n, seed in enumerate(seed_ids):
        artists = []
        for k in range(2):
            deezer_id = 900 + n * 10 + k
            name = f"Lié {n}-{k}"
            artists.append(DeezerClient._artist({"id": deezer_id, "name": name, "nb_fan": 10}))
            top[deezer_id] = [DeezerClient._track({
                "id": deezer_id * 100 + i, "title": f"{name} titre {i}", "duration": DURATION,
                "artist": {"id": deezer_id, "name": name},
                "album": {"id": deezer_id * 10, "title": f"{name} album"},
            }) for i in range(10)]
        related[seed] = artists
    return CatalogFake(related, top)


def _fixture(app, tmp_path, network: bool = True) -> dict[str, list[int]]:
    """La bibliothèque fictive, rangée par ce que chaque titre est censé nourrir."""
    groups: dict[str, list[int]] = {k: [] for k in ("loop", "rotation", "neglected", "started", "unplayed",
                                                    "recent", "cold")}
    regulars = [f"Artiste {c}" for c in "ABCDEFGH"]

    def add(group: str, count: int, artists: list[str] = regulars, **kw) -> list[int]:
        ids = [_add(app, tmp_path, artists[(len(groups[group]) + i) % len(artists)],
                    f"{group} {len(groups[group]) + i}", **kw) for i in range(count)]
        groups[group].extend(ids)
        return ids

    for track_id in add("loop", 30):            # trois écoutes cette quinzaine : « En boucle » les prend
        _plays(app, track_id, 3)
    for track_id in add("rotation", 20):        # une écoute cette quinzaine : ce qui tourne aussi
        _plays(app, track_id, 1)
    for track_id in add("neglected", 20):       # aimés, souvent écoutés, plus rien depuis trois mois
        _history(app, track_id, 5, 90)
    for i, track_id in enumerate(add("started", 18)):   # entamés une ou deux fois, il y a longtemps
        _history(app, track_id, 1 + i % 2, 70)
    # Deux artistes aimés à peine parcourus : un titre entamé chacun, dix jamais écoutés.
    for track_id in add("started", 2, ["Artiste I", "Artiste J"]):
        _history(app, track_id, 1, 70)
    add("unplayed", 20, ["Artiste I", "Artiste J"])
    add("cold", 20, ["Artiste K"])               # artiste jamais écouté : l'échelle de repli seulement
    add("recent", 6, added_days=1)               # « Nouveautés »

    with app.db() as conn:
        rows = conn.execute("SELECT id, name FROM artists ORDER BY id").fetchall()
        seed_ids = []
        for n, row in enumerate(rows):
            conn.execute("UPDATE artists SET deezer_id = ? WHERE id = ?", (100 + n, row["id"]))
            seed_ids.append(100 + n)
    app.config.network = network
    app.deezer = _catalog(seed_ids)
    return groups


def _mixes(app, day: str = DAY) -> dict[str, dict]:
    return {m["kind"]: m for m in mixes.generate(app, day, force=True)}


def _entries(app, mix: dict) -> list:
    """Les entrées du mix dans l'ordre d'écoute : identifiant de titre, ou titre de catalogue."""
    detail = mixes.mix_detail(app, mix["id"])
    out: list = [t["id"] for t in detail["tracks"]]
    for entry in detail["catalog"]:
        out.insert(entry["position"], entry)
    return out


def _pair(item: dict) -> tuple[str, str]:
    return name_key(item["title"]), name_key(item["artist"])


# ---------------------------------------------------------------- parts

def test_daily_mix_respects_its_shares(app, tmp_path):
    groups = _fixture(app, tmp_path)
    found = _mixes(app)
    assert set(found) == {"daily", "recent", "loop", "discovery"}, "les quatre mix de la décision D9"
    daily = found["daily"]
    assert daily["name"] == "Mix quotidien" and daily["slot"] == 1
    assert daily["track_count"] == SIZE

    entries = _entries(app, daily)
    assert len(entries) == SIZE
    catalog = [e for e in entries if isinstance(e, dict)]
    library = [e for e in entries if not isinstance(e, dict)]
    counts = {
        "rotation": sum(1 for i in library if i in groups["rotation"] or i in groups["loop"]),
        "neglected": sum(1 for i in library if i in groups["neglected"]),
        "explore": sum(1 for i in library if i in groups["started"] or i in groups["unplayed"]),
    }
    # Décision du 10 décembre 2026 : plus de part découverte dans le quotidien, un tiers / un quart /
    # le reste en exploration, sur trente titres.
    assert counts == {"rotation": 10, "neglected": 8, "explore": 12}, counts
    assert sum(counts.values()) == SIZE, "chaque entrée relève d'une part, rien ne vient de l'échelle de repli"


def test_daily_mix_shares_en_boucle_but_not_nouveautes_nor_the_weeks_discoveries(app, tmp_path):
    groups = _fixture(app, tmp_path)
    found = _mixes(app)
    entries = _entries(app, found["daily"])
    library = {e for e in entries if not isinstance(e, dict)}
    catalog = {_pair(e) for e in entries if isinstance(e, dict)}

    loop = set(_entries(app, found["loop"]))
    recent = set(_entries(app, found["recent"]))
    selection = discoveries.get(app, discoveries.week(datetime.fromisoformat(DAY).date()))["items"]
    # D10 : « Nouveautés » prend aussi les trente derniers ajouts, donc au moins le groupe récent du décor.
    assert loop == set(groups["loop"]) and recent >= set(groups["recent"]) and selection

    # Décision du 9 décembre : ce qui tourne ces jours-ci est dans les deux mix, par nature.
    assert library & loop, "aucun titre d'« En boucle » dans le tiers « ce qui tourne »"
    assert not library & recent, "un titre de « Nouveautés » dans le mix quotidien"
    assert not catalog & {_pair(item) for item in selection}, "une découverte de la semaine reprise"


def test_un_liked_track_enters_no_mix(app, tmp_path):
    """Décision d'Aurélien du 10 décembre 2026 : les quatre mix ne jouent que des titres aimés. Une
    écoute de passage écoutée hier, plus récente que tout, n'entre ni dans le quotidien ni dans
    « En boucle »."""
    liked = [_add(app, tmp_path, f"Art {i % 3}", f"Aimé {i}", added_days=60) for i in range(8)]
    for track_id in liked:
        _plays(app, track_id, 2, days_ago=2)
    passant = _add(app, tmp_path, "Passage", "Écouté sans être gardé", added_days=1)
    _plays(app, passant, 5, days_ago=0)
    with app.db() as conn:
        conn.execute("UPDATE tracks SET liked = 0, liked_at = NULL WHERE id = ?", (passant,))

    found = _mixes(app)
    entries = _entries(app, found["daily"])
    assert passant not in entries, "il entre dans le mix quotidien"
    assert passant not in _entries(app, found["loop"]), "il entre dans En boucle"
    # Huit titres aimés : le mix se remplit de ce qu'il a et ne complète pas avec le passage.
    assert len(entries) == len(liked)


def test_daily_mix_starts_with_two_familiar_titles(app, tmp_path):
    groups = _fixture(app, tmp_path)
    familiar = set(groups["loop"]) | set(groups["rotation"]) | set(groups["neglected"])
    # Sept jours : un titre familier en tête par hasard ne suffit pas à passer.
    for day in range(1, 8):
        entries = _entries(app, _mixes(app, f"2026-12-{day:02d}")["daily"])
        assert entries[0] in familiar and entries[1] in familiar, f"le {day} : deux titres familiers d'abord"
        # Et aucune découverte : le catalogue a son propre mix depuis le 10 décembre.
        assert not [e for e in entries if isinstance(e, dict)]


# ---------------------------------------------------------------- tirage figé par la date

def test_daily_mix_is_fixed_for_the_day_and_changes_the_next(app, tmp_path):
    _fixture(app, tmp_path)
    first = _entries(app, _mixes(app, DAY)["daily"])
    again = _entries(app, _mixes(app, DAY)["daily"])
    assert first == again, "deux tirages du même jour diffèrent"

    other = _entries(app, _mixes(app, NEXT_DAY)["daily"])
    assert other != first, "le mix ne change pas d'un jour à l'autre"
    ids = lambda entries: {e for e in entries if not isinstance(e, dict)}
    assert ids(other) != ids(first), "le lendemain ne fait que réordonner les mêmes titres"


# ---------------------------------------------------------------- repli

def test_without_network_the_daily_mix_has_no_catalogue_track(app, tmp_path):
    groups = _fixture(app, tmp_path, network=False)
    found = _mixes(app)
    entries = _entries(app, found["daily"])
    assert len(entries) == SIZE and not [e for e in entries if isinstance(e, dict)]
    assert not set(entries) & set(groups["recent"])


def test_small_library_takes_what_there_is_and_borrows_nothing(app, tmp_path):
    loop = [_add(app, tmp_path, f"Petit {i % 3}", f"Boucle {i}") for i in range(8)]
    for track_id in loop:
        _plays(app, track_id, 2)
    rest = [_add(app, tmp_path, f"Petit {i % 3}", f"Reste {i}") for i in range(12)]
    found = _mixes(app)
    # Les vingt titres sont neufs : « Nouveautés » les tient tous, et la bibliothèque n'a pas de quoi
    # remplir les deux. Le quotidien reprend tout, titres d'« En boucle » compris.
    assert set(found) == {"daily", "loop", "recent"}
    daily = found["daily"]
    assert daily["name"] == "Mix quotidien"
    assert sorted(_entries(app, daily)) == sorted(loop + rest), "le mix prend toute la bibliothèque"


def test_a_small_connected_library_fills_the_daily_mix_without_the_catalogue(app, tmp_path):
    """Décision du 10 décembre 2026 : le quotidien ne prend que des titres aimés. Il se remplit de ce
    qu'il a, s'arrête à vingt quand la bibliothèque en compte vingt, et ne tire rien du catalogue."""
    ids = [_add(app, tmp_path, f"Art {i % 4}", f"Petit {i}", added_days=90) for i in range(20)]
    for i, track_id in enumerate(ids):
        _plays(app, track_id, 1 + i % 3, days_ago=5)
    with app.db() as conn:
        seeds = []
        for n, row in enumerate(conn.execute("SELECT id FROM artists ORDER BY id").fetchall()):
            conn.execute("UPDATE artists SET deezer_id = ? WHERE id = ?", (100 + n, row[0]))
            seeds.append(100 + n)
    app.config.network = True
    app.deezer = _catalog(seeds)

    detail = mixes.mix_detail(app, _mixes(app)["daily"]["id"])
    assert sorted(t["id"] for t in detail["tracks"]) == sorted(ids)
    assert detail["catalog"] == [], "une découverte dans le quotidien"


def test_a_brand_new_library_still_has_a_daily_mix(app, tmp_path):
    # Bibliothèque toute neuve : « Nouveautés » la tient entière. Le quotidien ne s'abstient plus, il
    # reprend ces titres : c'était le cas réel d'Aurélien le 9 décembre (68 titres, tous de moins de
    # trois semaines), qui n'aurait eu aucun mix quotidien pendant un mois.
    ids = [_add(app, tmp_path, f"Neuf {i % 4}", f"Neuf {i}", added_days=2) for i in range(20)]
    found = {m["kind"]: m for m in mixes.generate(app, DAY, force=True)}
    assert set(found) == {"daily", "recent"}
    assert set(_entries(app, found["daily"])) <= set(ids)


def test_nouveautes_stay_out_when_the_library_can_fill_both(app, tmp_path):
    # Six ajouts d'hier, écoutés cette quinzaine : sans la règle, le tiers « ce qui tourne » les
    # prendrait tous. La bibliothèque a soixante-dix titres plus anciens, de quoi remplir le quotidien.
    old = [_add(app, tmp_path, f"Ancien {i % 5}", f"Ancien {i}", added_days=90) for i in range(70)]
    for track_id in old:
        _history(app, track_id, 1, 70)
    new = [_add(app, tmp_path, f"Ancien {i % 5}", f"Neuf {i}", added_days=1) for i in range(6)]
    for track_id in new:
        _plays(app, track_id, 1)
    app.config.network = False
    found = {m["kind"]: m for m in mixes.generate(app, DAY, force=True)}
    assert set(new) <= set(_entries(app, found["recent"]))
    daily = set(_entries(app, found["daily"]))
    assert daily and not daily & set(new), "un titre de « Nouveautés » dans le mix quotidien"


def test_a_daily_mix_even_when_en_boucle_holds_the_whole_library(app, tmp_path):
    # « En boucle » et le quotidien partagent leurs titres : s'il tient tout, le quotidien les reprend.
    ids = [_add(app, tmp_path, f"Vieux {i % 2}", f"Vieux {i}", added_days=90) for i in range(8)]
    for track_id in ids:
        _plays(app, track_id, 3)
    found = {m["kind"]: m for m in mixes.generate(app, DAY, force=True)}
    assert {"daily", "loop"} <= set(found)
    assert set(_entries(app, found["daily"])) == set(ids)


def test_mixes_drawn_by_the_old_code_are_redrawn(app, tmp_path):
    _fixture(app, tmp_path, network=False)
    with app.db() as conn:
        for slot in (1, 2, 3, 5):
            conn.execute("INSERT INTO mixes (day, slot, kind, name, subtitle, seed_artist_id, track_ids, created_at) "
                         "VALUES (?, ?, 'daily', ?, '', NULL, '[1]', ?)", (DAY, slot, f"Mix quotidien {slot}", _ago(0)))
    assert [m["slot"] for m in mixes.generate(app, DAY)] == [1, 4, 6]
