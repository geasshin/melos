"""Bilan d'écoute : chiffres écrits à la main, puis vérifiés.

Le jeu d'écoutes est construit pour que chaque total se calcule de tête :

- 6 titres, 3 artistes, 2 albums ;
- artiste A : « Aube » (t1) et « Brume » (t2) ; artiste B : « Cime » (t3) ; artiste C : « Delta » (t4) ;
- une écoute antérieure (2025) sur un cinquième titre, qui ne doit pas compter dans 2026.

Écoutes de 2026 :
    1er mars  t1 x2 à 120 s (terminées), t2 x1 à 90 s
    2 mars    t1 x5 à 60 s                       → obsession (5 le même jour)
    4 mars    t3 x1 à 200 s (terminée)
    5 mars    t4 x1 à 30 s

Totaux attendus : 960 s = 16 min ; 11 écoutes ; 5 jours ; série en cours 2 (4 et 5 mars),
plus longue série 3 (4, 5 et 6 mars) ; artiste A en tête avec 8 écoutes, 4 artistes joués ; « Aube » en tête des titres
avec 7 écoutes ; 4 titres découverts seulement, parce que t5 existait déjà en 2025 ; 1 obsession.
"""
from __future__ import annotations

from datetime import date

import pytest

from conftest import add_track
from melos import stats

TODAY = date(2026, 3, 6)


@pytest.fixture()
def library(app, tmp_path):
    track = {}
    for name, title, artist, album in (
            ("t1", "Aube", "Alpha", "Premier"),
            ("t2", "Brume", "Alpha", "Premier"),
            ("t3", "Cime", "Beta", None),
            ("t4", "Delta", "Gamma", None),
            ("t5", "Ancien", "Delta", None)):
        # un chemin distinct par titre : la colonne path est unique, sinon les six titres
        # se confondent en une seule ligne
        extra = {"cover": "abc123.jpg"} if name == "t1" else {}
        track[name] = add_track(app, tmp_path / f"{name}.m4a", title, artist, album, **extra)

    rows = [
        (track["t1"], "2026-03-01T09:00:00", 120, 1),
        (track["t1"], "2026-03-01T09:05:00", 120, 1),
        (track["t2"], "2026-03-01T18:00:00", 90, 1),
        *[(track["t1"], f"2026-03-02T{h:02d}:00:00", 60, 0) for h in (8, 9, 10, 11, 12)],
        (track["t3"], "2026-03-04T12:00:00", 200, 1),
        (track["t4"], "2026-03-05T07:00:00", 30, 1),
        (track["t5"], "2025-12-31T22:00:00", 100, 1),
        # le même titre revient en 2026 : ce n'est pas une découverte, il existait déjà
        (track["t5"], "2026-03-06T21:00:00", 100, 1),
    ]
    with app.db() as conn:
        conn.executemany(
            "INSERT INTO plays (track_id, played_at, seconds, completed) VALUES (?, ?, ?, ?)", rows)
    return track


def test_totals(library, app):
    data = stats.summary(app, 2026, today=TODAY)
    totals = data["totals"]
    assert totals["plays"] == 11
    assert totals["minutes"] == 16.0
    assert totals["days"] == 5
    assert totals["artists"] == 4
    assert totals["tracks"] == 5
    assert totals["albums"] == 1
    assert totals["streak"] == 2          # 4 et 5 mars, en remontant depuis hier
    assert totals["longest_streak"] == 3  # 4, 5 et 6 mars


def test_rankings(library, app):
    data = stats.summary(app, 2026, today=TODAY)
    assert data["top"]["artists"][0]["name"] == "Alpha"
    assert data["top"]["artists"][0]["plays"] == 8
    assert data["top"]["tracks"][0]["title"] == "Aube"
    assert data["top"]["tracks"][0]["plays"] == 7
    # une pochette est servie par /media/covers, jamais par son nom de fichier nu
    assert data["top"]["tracks"][0]["cover"] == "/media/covers/abc123.jpg"
    assert data["top"]["albums"][0]["title"] == "Premier"
    assert [a["name"] for a in data["top"]["artists"]] == ["Alpha", "Beta", "Delta", "Gamma"]


def test_shapes(library, app):
    data = stats.summary(app, 2026, today=TODAY)
    shapes = data["shapes"]
    assert shapes["months"][2] == 16.0          # mars
    assert shapes["months"][0] == 0.0
    assert shapes["hours"][9] == 5.0            # 2 x 120 s + 1 x 60 s = 5 min
    assert shapes["monthly_artists"][2]["name"] == "Alpha"
    assert shapes["monthly_artists"][0] is None
    assert shapes["weekday_share"] + shapes["weekend_share"] == pytest.approx(1.0)
    par_jour = {"2026-03-01": 3, "2026-03-02": 5, "2026-03-04": 1, "2026-03-05": 1, "2026-03-06": 1}
    weekend = sum(n for d, n in par_jour.items() if date.fromisoformat(d).weekday() >= 5)
    assert shapes["weekend_share"] == pytest.approx(weekend / 11, abs=1e-3)


def test_discoveries(library, app):
    data = stats.summary(app, 2026, today=TODAY)
    discoveries = data["discoveries"]
    assert discoveries["tracks"] == 4
    assert discoveries["artists"] == 3
    assert discoveries["revelation"]["name"] == "Alpha"


def test_obsessions(library, app):
    data = stats.summary(app, 2026, today=TODAY)
    assert len(data["obsessions"]) == 1
    assert data["obsessions"][0]["title"] == "Aube"
    assert data["obsessions"][0]["plays"] == 5
    assert data["obsessions"][0]["day"] == "2026-03-02"


def test_period_is_announced(app, library):
    data = stats.summary(app, 2026, today=TODAY)
    assert data["period"]["partial"] is True
    assert data["period"]["days_covered"] == 65      # 6 mars
    other = stats.summary(app, 2025, today=TODAY)
    assert other["period"]["partial"] is False
    assert other["totals"]["plays"] == 1             # l'écoute de 2025


def test_empty_library_is_valid(app):
    data = stats.summary(app, 2026, today=TODAY)
    assert data["totals"]["plays"] == 0
    assert data["totals"]["minutes"] == 0
    assert data["top"]["artists"] == []
    assert data["discoveries"]["revelation"] is None
    assert data["obsessions"] == []
    assert len(data["shapes"]["months"]) == 12


def test_month_summary(app, library):
    data = stats.month_summary(app, "2026-03", today=TODAY)
    assert data["period"]["kind"] == "month"
    assert data["totals"]["plays"] == 11
    with pytest.raises(ValueError):
        stats.month_summary(app, "2026-13")


def test_month_bounds_leave_neighbouring_months_out(app, library):
    """Le mois est borné des deux côtés : la veille et le lendemain ne comptent pas."""
    with app.db() as conn:
        conn.execute("INSERT INTO plays (track_id, played_at, seconds, completed) VALUES (?, ?, 120, 1)",
                     (library["t1"], "2026-02-28T23:59:00"))
        conn.execute("INSERT INTO plays (track_id, played_at, seconds, completed) VALUES (?, ?, 120, 1)",
                     (library["t1"], "2026-04-01T00:01:00"))
    data = stats.month_summary(app, "2026-03", today=TODAY)
    assert data["period"]["from"] == "2026-03-01"
    assert data["period"]["to"] == "2026-04-01"
    assert data["totals"]["plays"] == 11
    assert data["totals"]["minutes"] == 16.0

    december = stats.month_summary(app, "2025-12", today=TODAY)
    assert december["period"]["from"] == "2025-12-01"
    assert december["period"]["to"] == "2026-01-01"
    assert december["totals"]["plays"] == 1          # l'écoute de 2025 seulement


def test_month_bounds_roll_over_december():
    assert stats._month_bounds("2026-12") == ("2026-12-01", "2027-01-01")
    assert stats._month_bounds("2026-01") == ("2026-01-01", "2026-02-01")


def test_month_refuses_a_bad_month_in_french():
    for value in ("2026-13", "2026-00", "2026-1", "mars", "2026-1x"):
        with pytest.raises(ValueError) as caught:
            stats._month_bounds(value)
        assert str(caught.value) == "Mois attendu au format AAAA-MM."


def test_regles_de_serie():
    """La série en cours s'arrête à hier, et une écoute du jour ne la prolonge pas."""
    jours = ["2026-03-01", "2026-03-02", "2026-03-04", "2026-03-05"]
    assert stats._streaks(jours, date(2026, 3, 6)) == (2, 2)
    assert stats._streaks(jours, date(2026, 3, 7)) == (0, 2)          # hier absent
    # une écoute du jour ne prolonge pas la série en cours, mais compte dans la plus longue
    assert stats._streaks(jours + ["2026-03-06"], date(2026, 3, 6)) == (2, 3)
    assert stats._streaks([], date(2026, 3, 6)) == (0, 0)


def test_route_year_month_and_errors(client, library):
    status, body = client.get("/api/stats?period=year&year=2026")
    assert status == 200
    assert body["period"]["year"] == 2026
    assert body["totals"]["plays"] == 11
    status, body = client.get("/api/stats?period=month&month=2026-03")
    assert status == 200 and body["period"]["kind"] == "month"
    status, body = client.get("/api/stats?month=2026-03")
    assert status == 200 and body["period"]["kind"] == "month" and body["totals"]["plays"] == 11
    status, body = client.get("/api/stats?month=2026-13")
    assert status == 422 and body["error"]["code"] == "month_invalid"
    assert body["error"]["message"] == "Mois attendu au format AAAA-MM."
    status, body = client.get("/api/stats?period=month&month=2026-13")
    assert status == 422 and body["error"]["code"] == "month_invalid"
    status, body = client.get("/api/stats?year=abc")
    assert status == 422 and body["error"]["code"] == "year_invalid"


def test_playlist_from_year_is_frozen(client, library):
    status, body = client.post("/api/stats/playlist", {"year": 2026})
    assert status == 200 and body["created"] is True and body["tracks"] == 5
    first = body["playlist_id"]
    status, body = client.post("/api/stats/playlist", {"year": 2026})
    assert status == 200 and body["created"] is False and body["playlist_id"] == first
    status, detail = client.get(f"/api/playlists/{first}")
    assert status == 200
    assert detail["playlist"]["name"] == "2026"
    assert [t["title"] for t in detail["tracks"]][0] == "Aube"


def test_playlist_refused_without_plays(client):
    status, body = client.post("/api/stats/playlist", {"year": 1999})
    assert status == 422 and body["error"]["code"] == "year_empty"


def test_month_reads_day_by_day(app, library):
    """Un mois porte une valeur par jour, jours vides compris : 31 pour mars."""
    data = stats.month_summary(app, "2026-03", today=TODAY)
    days = data["shapes"]["days"]
    assert len(days) == 31
    # 1er mars : 120 + 120 + 90 s = 5,5 min ; 2 mars : 5 x 60 s ; 3 mars vide ; 4 mars : 200 s
    assert days[:6] == [5.5, 5.0, 0.0, 3.3, 0.5, 1.7]
    assert sum(days[6:]) == 0
    assert len(stats.month_summary(app, "2026-02", today=TODAY)["shapes"]["days"]) == 28
    # l'année garde sa forme : pas de courbe par jour
    assert "days" not in stats.summary(app, 2026, today=TODAY)["shapes"]


def test_month_label():
    assert stats.month_label("2026-12") == "décembre 2026"
    assert stats.month_label("2026-08") == "août 2026"


def test_playlist_from_month_is_named_and_frozen(client, library):
    status, body = client.post("/api/stats/playlist", {"month": "2026-03"})
    assert status == 200 and body["created"] is True and body["tracks"] == 5
    first = body["playlist_id"]
    status, body = client.post("/api/stats/playlist", {"month": "2026-03"})
    assert body["created"] is False and body["playlist_id"] == first
    status, detail = client.get(f"/api/playlists/{first}")
    assert detail["playlist"]["name"] == "Mars 2026"
    assert detail["tracks"][0]["title"] == "Aube"
    # l'écoute du 31 décembre 2025 n'entre pas dans mars
    assert "Ancien" in [t["title"] for t in detail["tracks"]]          # rejoué le 6 mars
    status, body = client.post("/api/stats/playlist", {"month": "2026-04"})
    assert status == 422 and body["error"]["code"] == "month_empty"
    status, body = client.post("/api/stats/playlist", {"month": "2026-4"})
    assert status == 422 and body["error"]["code"] == "month_invalid"
