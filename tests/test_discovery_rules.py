"""Les règles du mix Découverte (D11 et décisions du 9 décembre 2026 au soir).

Cinq familles, une par règle : un titre de la bibliothèque jamais aimé redevient éligible ; le
registre `discoveries:proposed` ne rend jamais un titre déjà proposé ; une sortie récente passe
devant une ancienne ; les artistes d'affinité sont une source de leurs propres titres ; l'échelle
de popularité ne prend pas toujours les mêmes rangs. Chaque test porte une mutation dans le
compte rendu du lot : retirer la règle du code doit le faire échouer.
"""
from __future__ import annotations

import itertools
from datetime import datetime, timedelta, timezone

from conftest import add_track
from melos import db, discoveries
from melos.deezer import DeezerClient
from melos.models import name_key

WEEK = "2026-W50"           # lundi 7 décembre 2026
NEXT_WEEK = "2026-W51"
PREVIOUS = "2026-W49"

_COUNTER = itertools.count()


def _ago(days: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


class CatalogFake:
    """Un catalogue de test qui note chaque appel, pour prouver qui est moissonné."""

    def __init__(self, related: dict[int, list[dict]] | None = None,
                 top: dict[int, list[dict]] | None = None):
        self.related = related or {}
        self.top = top or {}
        self.calls: list[tuple[str, int]] = []

    def related_artists(self, deezer_id: int, limit: int = 10) -> list[dict]:
        self.calls.append(("related", int(deezer_id)))
        return [dict(a) for a in self.related.get(int(deezer_id), [])][:limit]

    def top_tracks(self, deezer_id: int, limit: int = 10) -> list[dict]:
        self.calls.append(("top", int(deezer_id)))
        return [dict(t) for t in self.top.get(int(deezer_id), [])][:limit]


def artist(deezer_id: int, name: str) -> dict:
    return DeezerClient._artist({"id": deezer_id, "name": name, "nb_fan": 10})


def track(deezer_id: int, title: str, artist_id: int, artist_name: str,
          release_date: str | None = "2026-01-01") -> dict:
    return DeezerClient._track({
        "id": deezer_id, "title": title, "duration": 200,
        "artist": {"id": artist_id, "name": artist_name},
        "album": {"id": 7000 + deezer_id, "title": "Un album",
                  "cover_big": "https://cdn.example/c.jpg", "release_date": release_date},
    })


def top_tracks(deezer_id: int, count: int, prefix: str,
               release_date: str = "2026-01-01") -> list[dict]:
    return [track(deezer_id * 100 + position, f"{prefix} {position}", deezer_id, prefix,
                  release_date=release_date) for position in range(1, count + 1)]


def library(app, tmp_path, artists: dict[str, int]) -> dict[str, int]:
    """Un titre aimé par artiste (import), avec son identifiant catalogue."""
    ids = {}
    for name, deezer_id in artists.items():
        ids[name] = add_track(app, tmp_path / f"{name_key(name)}-lib.m4a", f"Titre {name}", name)
        with app.db() as conn:
            conn.execute("UPDATE artists SET deezer_id = ? WHERE name = ?", (deezer_id, name))
    return ids


def rediscovery(app, tmp_path, title: str, artist_name: str = "Alpha", plays: int = 2,
                added_days: float = 20, liked: int = 0, present: bool = True,
                isrc: str | None = None) -> int:
    """Un titre de la bibliothèque non aimé, avec son historique et son fichier."""
    path = tmp_path / f"redis-{next(_COUNTER)}.m4a"
    if present:
        path.write_bytes(b"x")
    track_id = add_track(app, path, title, artist_name, None, source="search",
                         added_at=_ago(added_days), duration=200, isrc=isrc)
    with app.db() as conn:
        conn.execute("UPDATE tracks SET liked = ?, play_count = ? WHERE id = ?",
                     (liked, plays, track_id))
    return track_id


def titles(items: list[dict]) -> list[str]:
    return [item["title"] for item in items]


def registry(app) -> list[dict]:
    with app.db() as conn:
        saved = db.get_setting(conn, discoveries.PROPOSED_SETTING)
    return saved if isinstance(saved, list) else []


def _one_related(app) -> CatalogFake:
    """Un catalogue minimal : Alpha (l'artiste d'affinité) est lié à Echo, qui a un titre neuf."""
    fake = CatalogFake(related={100: [artist(500, "Echo")]},
                       top={500: [track(5001, "Nouveau", 500, "Echo")]})
    app.deezer = fake
    app.config.network = True
    return fake


# ---------------------------------------------------------------- règle 1 : un titre entendu revient

def test_a_library_track_heard_twice_comes_back(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    rediscovery(app, tmp_path, "Rappel", plays=2, added_days=20)
    _one_related(app)

    items = discoveries.build(app, WEEK)
    assert "Rappel" in titles(items), "un titre jamais aimé, écouté deux fois, devrait revenir"
    item = next(entry for entry in items if entry["title"] == "Rappel")
    assert item["id"] is None and item["artist"] == "Alpha" and item["in_library"] is None, \
        "il garde la forme du catalogue et sera reconnu par titre et artiste"


def test_the_same_library_track_liked_stays_out(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    rediscovery(app, tmp_path, "Rappel", plays=2, added_days=20, liked=1)
    _one_related(app)
    assert "Rappel" not in titles(discoveries.build(app, WEEK))


def test_the_same_library_track_heard_four_times_stays_out(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    rediscovery(app, tmp_path, "Rappel", plays=4, added_days=20)
    _one_related(app)
    assert "Rappel" not in titles(discoveries.build(app, WEEK))


def test_the_same_library_track_added_yesterday_stays_out(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    rediscovery(app, tmp_path, "Rappel", plays=2, added_days=0.5)
    _one_related(app)
    assert "Rappel" not in titles(discoveries.build(app, WEEK))


def test_a_library_track_without_its_file_stays_out(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    rediscovery(app, tmp_path, "Rappel", plays=2, added_days=20, present=False)
    _one_related(app)
    assert "Rappel" not in titles(discoveries.build(app, WEEK))


def test_a_library_track_of_an_artist_outside_the_five_stays_out(app, tmp_path):
    names = {"Alpha": 100, "Bravo": 101, "Charlie": 102, "Delta": 103, "Echo": 104, "Zulu": 105}
    library(app, tmp_path, names)
    # Deux titres aimés chez les cinq premiers : Zulu reste sixième malgré son titre entendu.
    for name in ("Alpha", "Bravo", "Charlie", "Delta", "Echo"):
        add_track(app, tmp_path / f"{name_key(name)}-2.m4a", f"Autre {name}", name)
    rediscovery(app, tmp_path, "Rappel", artist_name="Zulu", plays=2, added_days=20)
    fake = CatalogFake(related={100: [artist(500, "Lié")]},
                       top={500: [track(5001, "Nouveau", 500, "Lié")]})
    app.deezer = fake
    app.config.network = True

    assert "Rappel" not in titles(discoveries.build(app, WEEK)), \
        "seuls les cinq artistes d'affinité peuvent rendre un titre de la bibliothèque éligible"


def test_a_rediscovery_plays_from_the_mac_in_the_mix(app, tmp_path):
    from melos import mixes

    library(app, tmp_path, {"Alpha": 100})
    kept = rediscovery(app, tmp_path, "Rappel", plays=2, added_days=20)
    _one_related(app)

    found = {mix["kind"]: mix for mix in mixes.generate(app, "2026-12-07", force=True)}
    detail = mixes.mix_detail(app, found["discovery"]["id"])
    entry = next(item for item in detail["catalog"] if item["title"] == "Rappel")
    assert entry["in_library"] == kept and entry["liked"] is False, \
        "le titre est reconnu dans la bibliothèque, donc il se joue depuis le Mac"
    assert detail["tracks"] == [], "il garde la forme d'une ligne de catalogue"


# ---------------------------------------------------------------- règle 2 : registre cumulatif

def test_an_empty_registry_blocks_nothing(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    _one_related(app)
    assert registry(app) == []
    assert "Nouveau" in titles(discoveries.build(app, WEEK))


def test_a_track_already_proposed_never_returns(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    _one_related(app)
    with app.db() as conn:
        db.set_setting(conn, discoveries.PROPOSED_SETTING,
                       [{"title": "Nouveau", "artist": "Echo", "isrc": None, "week": PREVIOUS}])

    assert "Nouveau" not in titles(discoveries.build(app, WEEK)), \
        "un titre déjà proposé ne revient jamais, même neuf"


def test_a_rediscovery_already_proposed_stays_out(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    rediscovery(app, tmp_path, "Rappel", plays=2, added_days=20)
    _one_related(app)
    with app.db() as conn:
        db.set_setting(conn, discoveries.PROPOSED_SETTING,
                       [{"title": "Rappel", "artist": "Alpha", "isrc": None, "week": PREVIOUS}])

    assert "Rappel" not in titles(discoveries.build(app, WEEK))


def test_the_registry_keeps_every_proposal_with_its_week(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    _one_related(app)
    items = discoveries.build(app, WEEK)
    entries = {(entry["title"], entry["artist"]): entry for entry in registry(app)}
    for item in items:
        assert (item["title"], item["artist"]) in entries, f"{item['title']} absent du registre"
        assert entries[(item["title"], item["artist"])]["week"] == WEEK


def test_the_registry_never_forgets_a_proposal(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    _one_related(app)
    with app.db() as conn:
        db.set_setting(conn, discoveries.PROPOSED_SETTING, [
            {"title": "Vieux", "artist": "Echo", "isrc": None, "week": "2025-W48"},
            {"title": "Limite", "artist": "Echo", "isrc": None, "week": "2025-W49"},
            {"title": "Garde", "artist": "Echo", "isrc": None, "week": "2026-W01"},
        ])

    discoveries.build(app, WEEK)
    kept = {entry["title"] for entry in registry(app)}
    assert {"Vieux", "Limite", "Garde"} <= kept, "une découverte proposée ne revient jamais"
    assert "Nouveau" in kept, "la proposition de la semaine entre dans le registre"


def test_the_week_cleanup_does_not_erase_the_registry(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    _one_related(app)
    findings = discoveries.get(app, WEEK)            # construit, garde la semaine et fait le ménage
    assert findings["items"]
    entries = registry(app)
    assert entries, "le ménage des semaines ne doit pas emporter discoveries:proposed"
    assert all(entry["week"] == WEEK for entry in entries)


def test_the_registry_stays_put_when_the_selection_is_empty(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    rediscovery(app, tmp_path, "Rappel", plays=2, added_days=20)
    app.config.network = False
    app.deezer = CatalogFake()
    assert discoveries.build(app, WEEK) == []
    assert registry(app) == []


# ---------------------------------------------------------------- règle 3 : le récent devant

def test_a_short_recent_harvest_is_completed_with_older_releases(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    fake = CatalogFake(
        related={100: [artist(500, "Echo"), artist(600, "Foxtrot"), artist(700, "Golf")]},
        top={500: top_tracks(500, 2, "Echo"),
             600: top_tracks(600, 2, "Foxtrot"),
             700: top_tracks(700, 3, "Golf", release_date="2020-01-01")},
    )
    app.deezer = fake
    app.config.network = True

    items = discoveries.build(app, WEEK)
    found = titles(items)
    recent = ["Echo 1", "Echo 2", "Foxtrot 1", "Foxtrot 2"]
    assert all(title in found for title in recent), "les quatre sorties récentes sont gardées"
    assert any(title.startswith("Golf") for title in found), \
        "quatre titres récents ne suffisent pas : la sélection se complète avec les anciens"


def test_a_full_recent_harvest_leaves_the_older_ones_out(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    fake = CatalogFake(
        related={100: [artist(500, "Echo"), artist(600, "Foxtrot"), artist(700, "Golf"),
                       artist(800, "Hotel"), artist(900, "India"), artist(950, "Juliet")]},
        top={500: top_tracks(500, 10, "Echo"),
             600: top_tracks(600, 10, "Foxtrot"),
             700: top_tracks(700, 10, "Golf"),
             800: top_tracks(800, 10, "Hotel"),
             900: top_tracks(900, 2, "India"),
             950: top_tracks(950, 3, "Juliet", release_date="2020-01-01")},
    )
    app.deezer = fake
    app.config.network = True

    items = discoveries.build(app, WEEK)
    found = titles(items)
    recent = [title for title in found if not title.startswith("Juliet")]
    assert len(recent) == 10, "dix titres récents, deux par artiste inconnu (D11c)"
    assert not any(title.startswith("Juliet") for title in found), \
        "dix titres récents : aucun ancien n'est appelé"


def test_a_track_without_a_known_year_stays_eligible(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    unknown = track(5001, "Sans année", 500, "Echo", release_date=None)
    fake = CatalogFake(related={100: [artist(500, "Echo")]}, top={500: [unknown]})
    app.deezer = fake
    app.config.network = True

    assert "Sans année" in titles(discoveries.build(app, WEEK))


# ---------------------------------------------------------------- règle 4 : l'artiste d'affinité est une source

def test_an_affinity_artist_is_a_source_of_its_own_tracks(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    fake = CatalogFake(
        related={100: [artist(500, "Echo")]},
        top={100: [track(7001, "Titre Alpha", 100, "Alpha"),      # déjà en bibliothèque : écarté
                   track(7002, "Tube Alpha", 100, "Alpha"),
                   track(7003, "Autre Alpha", 100, "Alpha")],
             500: [track(5001, "Nouveau Echo", 500, "Echo")]},
    )
    app.deezer = fake
    app.config.network = True

    found = titles(discoveries.build(app, WEEK))
    assert "Tube Alpha" in found and "Autre Alpha" in found, \
        "les titres de l'artiste d'affinité lui-même sont moissonnés"
    assert "Titre Alpha" not in found, "un titre déjà en bibliothèque reste écarté"
    assert "Nouveau Echo" in found, "les artistes liés restent une source"


def test_an_artist_he_loves_outside_the_five_is_a_known_source_never_an_unknown_one(app, tmp_path):
    # D11c : ses cinq artistes préférés, il les connaît par cœur ; la source des artistes connus est
    # tout artiste dont un titre est aimé. Foxtrot est hors des cinq : il donne trois à cinq titres à
    # lui, et ne passe jamais pour un inconnu même quand un artiste d'affinité le cite comme lié.
    names = {"Alpha": 100, "Bravo": 101, "Charlie": 102, "Delta": 103, "Echo": 104, "Foxtrot": 105}
    library(app, tmp_path, names)
    with app.db() as conn:
        conn.execute("UPDATE tracks SET liked = 1")
    fake = CatalogFake(
        related={100: [artist(105, "Foxtrot"), artist(500, "Lié")]},
        top={105: top_tracks(105, 10, "Foxtrot"), 500: top_tracks(500, 10, "Lié")},
    )
    app.deezer = fake
    app.config.network = True

    found = titles(discoveries.build(app, WEEK))
    foxtrot = [t for t in found if t.startswith("Foxtrot")]
    assert 3 <= len(foxtrot) <= 5, f"un artiste aimé hors des cinq donne trois à cinq titres ({foxtrot})"
    assert len([t for t in found if t.startswith("Lié")]) == 2, "l'inconnu donne deux titres, pas plus"


# ---------------------------------------------------------------- règle 5 : l'échelle de popularité

def _ranks_by_artist(items: list[dict]) -> dict[str, set[int]]:
    """Les positions de popularité prises chez chaque artiste (id = artiste * 100 + rang)."""
    ranks: dict[str, set[int]] = {}
    for item in items:
        if item.get("id") is None:
            continue
        ranks.setdefault(item["artist"], set()).add(int(item["id"]) % 100)
    return ranks


def test_the_popularity_scale_does_not_always_take_the_first_rows(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    names = ["Echo", "Foxtrot", "Golf", "Hotel", "India"]
    related = [artist(500 + 100 * index, name) for index, name in enumerate(names)]
    top = {500 + 100 * index: top_tracks(500 + 100 * index, 10, name)
           for index, name in enumerate(names)}
    app.deezer = CatalogFake(related={100: related}, top=top)
    app.config.network = True

    items = discoveries.build(app, WEEK)
    ranks = _ranks_by_artist(items)
    assert set(ranks) == set(names), "chaque artiste lié donne deux ou trois titres"
    assert all(1 <= rank <= 10 for found in ranks.values() for rank in found), \
        "aucun rang sous la première place ni au-delà de la dixième"
    assert any(max(found) >= 5 for found in ranks.values()), \
        "l'échelle va chercher plus profond que les deux ou trois premiers"
    groups: dict[int, set[frozenset]] = {}
    for found in ranks.values():
        groups.setdefault(len(found), set()).add(frozenset(found))
    assert all(len(patterns) >= 2 for patterns in groups.values()), \
        "à nombre de titres égal, deux artistes ne prennent pas les mêmes rangs"

    # La graine de la semaine et de l'artiste fige les rangs : deux tirages rendent les mêmes.
    again = discoveries.build(app, WEEK)
    assert _ranks_by_artist(again) == ranks

    # Une autre semaine change les rangs visés (les titres déjà proposés sont écartés).
    other = _ranks_by_artist(discoveries.build(app, NEXT_WEEK))
    assert other != ranks


def test_the_scale_never_leaves_the_top_ten():
    for artist_id in range(500, 560):
        for value in ("2026-W49", "2026-W50", "2026-W51", "2027-W01"):
            positions = discoveries._scale_positions(3, value, artist_id)
            assert positions and all(1 <= position <= 10 for position in positions), \
                "l'échelle ne descend jamais sous la première place ni au-delà de la dixième"


def test_a_short_top_list_gives_what_exists(app, tmp_path):
    library(app, tmp_path, {"Alpha": 100})
    app.deezer = CatalogFake(related={100: [artist(500, "Echo")]},
                             top={500: top_tracks(500, 2, "Echo")})
    app.config.network = True

    found = [item for item in discoveries.build(app, WEEK) if item["artist"] == "Echo"]
    assert len(found) == 2, "moins de dix titres : on prend ce qui existe, sans erreur"


# ---------------------------------------------------------------- D11c : deux familles, 30 % / 70 %

def _two_families(app, tmp_path, known: int = 6, unknown: int = 14, depth: int = 10) -> CatalogFake:
    """Alpha (affinité) et `known` autres artistes aimés ; Alpha est lié à `unknown` inconnus."""
    names = {"Alpha": 100, **{f"Connu{i}": 200 + i for i in range(known)}}
    library(app, tmp_path, names)
    with app.db() as conn:
        conn.execute("UPDATE tracks SET liked = 1")
    related = [artist(1000 + i, f"Inconnu{i}") for i in range(unknown)]
    top = {deezer_id: top_tracks(deezer_id, depth, name) for name, deezer_id in names.items()}
    top.update({1000 + i: top_tracks(1000 + i, depth, f"Inconnu{i}") for i in range(unknown)})
    fake = CatalogFake(related={100: related}, top=top)
    app.deezer = fake
    app.config.network = True
    return fake


def _by_artist(items: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for item in items:
        out[item["artist"]] = out.get(item["artist"], 0) + 1
    return out


def test_seventy_percent_of_the_mix_comes_from_artists_he_does_not_know(app, tmp_path):
    _two_families(app, tmp_path)
    items = discoveries.build(app, WEEK)
    counts = _by_artist(items)
    known = sum(n for name, n in counts.items() if not name.startswith("Inconnu"))
    unknown = sum(n for name, n in counts.items() if name.startswith("Inconnu"))
    assert len(items) == discoveries.MAX_ITEMS
    assert known == round(discoveries.MAX_ITEMS * discoveries.KNOWN_SHARE), (known, unknown)
    assert unknown == discoveries.MAX_ITEMS - known, (known, unknown)


def test_an_unknown_artist_never_gives_more_than_two_tracks(app, tmp_path):
    # Peu d'inconnus et beaucoup de titres chacun : le plafond tient, les connus complètent.
    _two_families(app, tmp_path, known=8, unknown=3)
    counts = _by_artist(discoveries.build(app, WEEK))
    assert all(n <= 2 for name, n in counts.items() if name.startswith("Inconnu")), counts
    assert sum(counts.values()) == discoveries.MAX_ITEMS, "les artistes connus remplissent ce qui manque"


def test_a_known_artist_gives_two_to_five_tracks(app, tmp_path):
    """Un artiste connu donne au plus cinq titres. Son plancher de trois ne tient plus quand la part
    connue est petite : sur vingt titres elle vaut six, et deux artistes ne peuvent pas y prendre
    trois chacun sans déborder."""
    _two_families(app, tmp_path)
    counts = _by_artist(discoveries.build(app, WEEK))
    known = {name: n for name, n in counts.items() if not name.startswith("Inconnu")}
    assert known and all(2 <= n <= 5 for n in known.values()), known
    assert sum(known.values()) == round(discoveries.MAX_ITEMS * discoveries.KNOWN_SHARE), known


def test_without_unknown_artists_the_known_ones_fill_the_mix(app, tmp_path):
    _two_families(app, tmp_path, known=10, unknown=0)
    assert len(discoveries.build(app, WEEK)) == discoveries.MAX_ITEMS


def test_a_known_artist_served_last_week_waits_for_the_others(app, tmp_path):
    _two_families(app, tmp_path, known=9)
    served = {name for name in _by_artist(discoveries.build(app, PREVIOUS)) if not name.startswith("Inconnu")}
    this_week = {name for name in _by_artist(discoveries.build(app, WEEK)) if not name.startswith("Inconnu")}
    assert served and this_week and not served & this_week, (served, this_week)


def test_the_rotation_puts_last_week_artists_at_the_back_every_week(app, tmp_path):
    # Trois artistes connus, dont Bravo servi la semaine précédente : quel que soit le mélange de la
    # semaine, Bravo passe en dernier.
    library(app, tmp_path, {"Alpha": 100, "Bravo": 101, "Charlie": 102})
    with app.db() as conn:
        conn.execute("UPDATE tracks SET liked = 1")
    for number in range(2, 40):
        value = f"2026-W{number:02d}"
        previous = discoveries.previous_week(value)
        with app.db() as conn:
            db.set_setting(conn, discoveries.SETTING_PREFIX + previous,
                           [{"title": "Déjà servi", "artist": "Bravo", "id": 1}])
        order = [a["name"] for a in discoveries._known_artists(app, [], value)]
        assert order[-1] == "Bravo", (value, order)


def test_the_known_artists_are_asked_only_until_their_share_is_covered(app, tmp_path):
    fake = _two_families(app, tmp_path, known=40)
    discoveries.build(app, WEEK)
    asked = {deezer_id for kind, deezer_id in fake.calls if kind == "top" and 100 <= deezer_id < 300}
    assert len(asked) <= 4, f"{len(asked)} artistes connus interrogés pour huit titres"


def test_the_ranks_are_drawn_not_fixed():
    draws = {tuple(discoveries._scale_positions(4, value, 777)) for value in
             ("2026-W48", "2026-W49", "2026-W50", "2026-W51", "2026-W52", "2027-W01")}
    assert len(draws) >= 4, "d'une semaine à l'autre, les rangs tirés changent"
    assert all(1 <= rank <= 10 for draw in draws for rank in draw)
    unknown = discoveries._scale_positions(2, "2026-W50", 777, discoveries.UNKNOWN_DEPTH)
    assert all(rank <= discoveries.UNKNOWN_DEPTH for rank in unknown), "un inconnu : parmi ses six plus populaires"
