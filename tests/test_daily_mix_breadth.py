"""C-51 : le mix quotidien puise dans toute la bibliothèque, et aucun artiste ne le prend en entier.

Mesuré le 16 décembre 2026 sur la vraie bibliothèque (955 titres aimés, 75 artistes, 860 titres
jamais écoutés) : le quotidien tournait sur huit artistes, onze en quatorze jours, et l’artiste le
plus écouté en prenait un tiers chaque jour. La part « discographies peu parcourues » n’admettait
qu’un artiste dont un titre avait déjà été écouté, ce qui écartait tout ce qui avait été ajouté
sans encore être joué.
"""
from __future__ import annotations

from collections import Counter

from melos import mixes
from test_mixes import _iso_days_ago, _library, _play


def _daily(app, day="2026-12-16") -> list[dict]:
    items = mixes.generate(app, day, force=True)
    daily = [m for m in items if m["kind"] == "daily"]
    assert daily, "un mix quotidien"
    return mixes.mix_detail(app, daily[0]["id"])["tracks"]


def test_an_artist_never_played_enters_the_daily_mix(app, tmp_path):
    ids = _library(app, tmp_path, {"Habitué": 20, "Jamais Joué": 40, "Autre": 20},
                   added_at=_iso_days_ago(90))
    for track_id in ids["Habitué"][:6]:
        _play(app, track_id, 1)
    artists = Counter(t["artist"] for t in _daily(app))
    assert artists["Jamais Joué"] > 0, artists
    # Et pas seulement par l’échelle de repli : ses titres sont dans la part « discographies peu
    # parcourues », celle qui a son quota.
    pools = mixes._daily_pools(mixes._snapshot(app, "2026-12-16"), set())
    explored = Counter(t["artist"] for t in pools["explore"])
    assert explored["Jamais Joué"] == 40, explored


def test_no_artist_takes_more_than_three_titles_when_the_library_allows(app, tmp_path):
    counts = {f"Artiste {n}": 12 for n in range(15)}
    ids = _library(app, tmp_path, counts, added_at=_iso_days_ago(90))
    # Un artiste écouté en boucle : avant, il prenait le tiers « ce qui tourne » à lui seul.
    for track_id in ids["Artiste 0"]:
        for _ in range(4):
            _play(app, track_id, 2)
    for day in ("2026-12-16", "2026-12-17", "2026-12-18"):
        tracks = _daily(app, day)
        assert len(tracks) == 30
        per_artist = Counter(t["artist"] for t in tracks)
        assert max(per_artist.values()) <= mixes.DAILY_ARTIST_MAX, per_artist
        assert per_artist["Artiste 0"] == mixes.DAILY_ARTIST_MAX  # ce qu’il écoute reste là, à sa part


def test_a_two_artist_library_still_fills_the_mix(app, tmp_path):
    """Le plafond monte d’un cran à la fois quand la bibliothèque est étroite : le mix reste plein, et
    l’artiste le mieux fourni ne prend que ce qui manque. « Nouveautés » garde ses trente derniers
    ajouts (tous de « Deux ») : il reste dix titres de « Deux » et quarante de « Un »."""
    _library(app, tmp_path, {"Un": 40, "Deux": 40}, added_at=_iso_days_ago(90))
    tracks = _daily(app)
    assert Counter(t["artist"] for t in tracks) == {"Un": 20, "Deux": 10}
