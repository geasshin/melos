"""Historique de la recherche (C-03) : dix artistes, dix requêtes, ni vide ni doublon, retrait d'un geste."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from urllib.parse import quote

from melos import db, models, search_history


def _artist(app, name: str) -> int:
    with app.db() as conn:
        return models.upsert_artist(conn, name)


def _play(app, client, artist: str, title: str, at: str | None = None) -> int:
    with app.db() as conn:
        artist_id = models.upsert_artist(conn, artist)
        track_id, _ = models.save_track(conn, {"title": title, "artist_id": artist_id, "path": f"/tmp/{title}.m4a",
                                               "managed": 0, "duration": 180})
    status, _ = client.post("/api/plays", {"track_id": track_id, "seconds": 40, "completed": True})
    assert status == 200
    if at:
        with app.db() as conn:
            conn.execute("UPDATE plays SET played_at = ? WHERE track_id = ?", (at, track_id))
    return artist_id


def test_empty_history_answers_two_empty_lists(client):
    status, body = client.get("/api/search/history")
    assert status == 200
    assert body == {"artists": [], "queries": []}


def test_a_query_is_remembered_most_recent_first(client):
    client.post("/api/search/history", {"q": "pnl"})
    status, body = client.post("/api/search/history", {"q": "Jul"})
    assert status == 200
    assert [item["q"] for item in body["queries"]] == ["Jul", "pnl"]
    assert all(item["at"] for item in body["queries"])
    _, again = client.get("/api/search/history")
    assert again["queries"] == body["queries"], "l’historique vit sur le Mac : relu, il est le même"


def test_queries_are_bounded_to_ten(app, client):
    for i in range(14):
        client.post("/api/search/history", {"q": f"requête {i}"})
    _, body = client.get("/api/search/history")
    assert len(body["queries"]) == search_history.MAX_QUERIES == 10
    assert body["queries"][0]["q"] == "requête 13"
    assert body["queries"][-1]["q"] == "requête 4"
    with app.db() as conn:
        stored = db.get_setting(conn, search_history.SETTING_KEY)
    assert len(stored["queries"]) == 10, "la borne vaut pour ce qui est écrit, pas seulement pour ce qui est lu"


def test_opened_artists_are_bounded_where_they_are_written(app, client):
    for i in range(13):
        client.post("/api/search/history", {"artist_id": _artist(app, f"Ouvert {i}")})
    with app.db() as conn:
        stored = db.get_setting(conn, search_history.SETTING_KEY)
    assert len(stored["artists"]) == search_history.MAX_ARTISTS


def test_the_same_query_moves_up_instead_of_doubling(client):
    for q in ("Angèle", "pnl", "  angele  "):
        client.post("/api/search/history", {"q": q})
    _, body = client.get("/api/search/history")
    assert [item["q"] for item in body["queries"]] == ["angele", "pnl"], \
        "accents, casse et espaces ignorés : une seule ligne, la dernière graphie en tête"


def test_a_blank_query_is_refused_and_nothing_is_written(app, client):
    for body in ({"q": ""}, {"q": "   "}, {}, {"q": 7}):
        status, err = client.post("/api/search/history", body)
        assert status == 422 and err["error"]["code"] == "query_empty"
    with app.db() as conn:
        assert db.get_setting(conn, search_history.SETTING_KEY) is None


def test_a_long_query_is_cut_and_spaces_collapse(client):
    _, body = client.post("/api/search/history", {"q": "a   b " + "x" * 300})
    stored = body["queries"][0]["q"]
    assert stored.startswith("a b x") and len(stored) == search_history.MAX_QUERY_LENGTH


def test_a_query_is_removed_by_its_text_and_removal_is_idempotent(client):
    for q in ("pnl", "jul", "Aya Nakamura"):
        client.post("/api/search/history", {"q": q})
    status, body = client.delete("/api/search/history?q=" + quote("aya nakamura"))
    assert status == 200
    assert [item["q"] for item in body["queries"]] == ["jul", "pnl"]
    status, body = client.delete("/api/search/history?q=absente")
    assert status == 200 and [item["q"] for item in body["queries"]] == ["jul", "pnl"]


def test_the_header_cross_clears_the_whole_history(app, client):
    """La croix de l’en-tête efface les requêtes et les artistes, y compris ceux venus des écoutes."""
    _play(app, client, "Écouté avant", "Un", "2026-12-07T10:00:00Z")
    client.post("/api/search/history", {"q": "pnl"})
    client.post("/api/search/history", {"artist_id": _artist(app, "Ouvert")})

    status, body = client.delete("/api/search/history")
    assert status == 200
    assert body == {"artists": [], "queries": []}
    _, again = client.get("/api/search/history")
    assert again == {"artists": [], "queries": []}, "l’écoute d’avant l’effacement ne le ramène pas"

    status, body = client.delete("/api/search/history")
    assert status == 200 and body == {"artists": [], "queries": []}, "idempotent"

    # Une écoute d’après l’effacement, elle, revient normalement.
    with app.db() as conn:
        cleared = db.get_setting(conn, search_history.SETTING_KEY)["cleared_at"]
    later = (datetime.fromisoformat(cleared.replace("Z", "+00:00"))
             + timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    _play(app, client, "Écouté après", "Deux", later)
    _, after = client.get("/api/search/history")
    assert [a["name"] for a in after["artists"]] == ["Écouté après"]
    with app.db() as conn:
        stored = db.get_setting(conn, search_history.SETTING_KEY)
    assert stored["cleared_at"], "la borne reste écrite pour les lectures suivantes"


def test_an_opened_artist_comes_back_as_a_round(app, client):
    first = _artist(app, "PNL")
    second = _artist(app, "Jul")
    client.post("/api/search/history", {"artist_id": first})
    status, body = client.post("/api/search/history", {"artist_id": second})
    assert status == 200
    assert [a["name"] for a in body["artists"]] == ["Jul", "PNL"]
    assert {"id", "name", "image"} <= set(body["artists"][0])
    _, body = client.post("/api/search/history", {"artist_id": first})
    assert [a["name"] for a in body["artists"]] == ["PNL", "Jul"], "rouvert, il remonte sans doublon"


def test_an_unknown_or_invalid_artist_is_refused(client):
    status, err = client.post("/api/search/history", {"artist_id": 999})
    assert status == 404 and err["error"]["code"] == "artist_not_found"
    status, err = client.post("/api/search/history", {"artist_id": "abc"})
    assert status == 422 and err["error"]["code"] == "artist_id_invalid"


def test_listened_and_opened_artists_mix_by_date(app, client):
    _play(app, client, "Écouté hier", "Un", "2026-12-07T10:00:00Z")
    _play(app, client, "Écouté ce matin", "Deux", "2026-12-08T08:00:00Z")
    opened = _artist(app, "Ouvert entre-temps")
    with app.db() as conn:
        db.set_setting(conn, search_history.SETTING_KEY,
                       {"queries": [], "artists": [{"id": opened, "at": "2026-12-07T20:00:00Z"}]})
    _, body = client.get("/api/search/history")
    assert [a["name"] for a in body["artists"]] == ["Écouté ce matin", "Ouvert entre-temps", "Écouté hier"]


def test_artists_are_bounded_to_ten(app, client):
    for i in range(13):
        _play(app, client, f"Artiste {i:02d}", f"Titre {i}", f"2026-12-0{1 + i % 7}T{10 + i:02d}:00:00Z")
    _, body = client.get("/api/search/history")
    assert len(body["artists"]) == search_history.MAX_ARTISTS == 10


def test_a_deleted_artist_disappears_from_the_rounds(app, client):
    gone = _artist(app, "Parti")
    kept = _artist(app, "Resté")
    client.post("/api/search/history", {"artist_id": gone})
    client.post("/api/search/history", {"artist_id": kept})
    with app.db() as conn:
        conn.execute("DELETE FROM artists WHERE id = ?", (gone,))
    _, body = client.get("/api/search/history")
    assert [a["name"] for a in body["artists"]] == ["Resté"]


def test_a_corrupt_stored_value_does_not_break_the_page(app, client):
    with app.db() as conn:
        db.set_setting(conn, search_history.SETTING_KEY, {"queries": ["pas un objet", {"q": ""}, {"q": "ok"}],
                                                          "artists": [{"id": "x"}, 3]})
    status, body = client.get("/api/search/history")
    assert status == 200
    assert [item["q"] for item in body["queries"]] == ["ok"] and body["artists"] == []


def test_simultaneous_writes_do_not_erase_each_other(app):
    """Le clic sur une tuile d'artiste retient la requête et l'artiste en même temps : aucune perdue."""
    artists = [_artist(app, f"Artiste {i}") for i in range(search_history.MAX_ARTISTS)]
    calls = [lambda i=i: search_history.remember_query(app, f"requête {i}") for i in range(search_history.MAX_QUERIES)]
    calls += [lambda a=a: search_history.remember_artist(app, a) for a in artists]
    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        for future in [pool.submit(c) for c in calls]:
            future.result()
    body = search_history.recent(app)
    assert len(body["queries"]) == search_history.MAX_QUERIES
    assert len(body["artists"]) == search_history.MAX_ARTISTS
