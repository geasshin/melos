"""L’accueil par type (décision du 10 décembre 2026) : « Reprendre » mêle titres, albums, playlists et
mix personnels, du plus récent au plus ancien ; « Albums écoutés récemment » se déduit des écoutes.

Le journal d’écoute retient dans quoi on écoutait (`plays.context_kind`, `plays.context_id`, schéma 19).
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from melos import db, models, recent

T0 = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%dT10:00:")


def _resume(app, **kw):
    """Le flux mêlé, lu directement : les titres y restent, l’accueil les écarte."""
    with app.db() as conn:
        return recent.resume_entries(conn, app.music_dir(), **kw)


def _track(app, title, artist="Artiste", album=None, **extra) -> int:
    with app.db() as conn:
        artist_id = models.upsert_artist(conn, artist)
        album_id = models.upsert_album(conn, album, artist_id) if album else None
        track_id, _ = models.save_track(conn, {"title": title, "artist_id": artist_id, "album_id": album_id,
                                               "path": f"/tmp/accueil/{artist}-{album}-{title}.m4a",
                                               "duration": 180, "source": "import", **extra})
    return track_id


def _play(client, track_id, context=None, second=0):
    body = {"track_id": track_id, "seconds": 40, "played_at": f"{T0}{second:02d}Z"}
    if context is not None:
        body["context"] = context
    status, res = client.post("/api/plays", body)
    assert status == 200, res
    return res


def _context_rows(app):
    with app.db() as conn:
        return [tuple(r) for r in conn.execute(
            "SELECT track_id, context_kind, context_id FROM plays ORDER BY id").fetchall()]


def _album_id(app, track_id):
    with app.db() as conn:
        return conn.execute("SELECT album_id FROM tracks WHERE id = ?", (track_id,)).fetchone()[0]


def _playlist(client, name, track_ids):
    status, body = client.post("/api/playlists", {"name": name, "track_ids": track_ids})
    assert status in (200, 201), body
    return body["playlist"]["id"]


def _custom_mix(client, name, artist_id):
    status, body = client.post("/api/custom-mixes", {"name": name, "artist_ids": [artist_id]})
    assert status in (200, 201), body
    return body["mix"]["id"]


def _artist_id(app, track_id):
    with app.db() as conn:
        return conn.execute("SELECT artist_id FROM tracks WHERE id = ?", (track_id,)).fetchone()[0]


def _home(client):
    status, body = client.get("/api/home")
    assert status == 200, body
    return body


# ------------------------------------------------------------------ le journal retient le contexte

def test_a_play_keeps_the_album_playlist_or_personal_mix_it_was_played_in(app, client):
    a = _track(app, "Aube", album="Premier")
    b = _track(app, "Brume")
    pid = _playlist(client, "Soir", [a, b])
    mid = _custom_mix(client, "Nuit", _artist_id(app, a))
    album = _album_id(app, a)
    _play(client, a, {"type": "album", "id": album, "name": "Premier"}, 1)
    _play(client, b, {"type": "playlist", "id": pid, "name": "Soir"}, 2)
    _play(client, a, {"type": "custom-mix", "id": mid, "name": "Nuit"}, 3)
    assert _context_rows(app) == [(a, "album", album), (b, "playlist", pid), (a, "custom-mix", mid)]


def test_other_contexts_are_not_kept_and_never_refuse_the_play(app, client):
    """Mix du jour, Radar, recherche, contexte disparu ou illisible : l’écoute s’écrit sans contexte."""
    a = _track(app, "Aube")
    with app.db() as conn:
        radar = db.radar_playlist_id(conn)
    contexts = [
        {"type": "mix", "id": 1, "name": "Mix quotidien"},     # un mix du jour n’est pas retenu
        {"type": "playlist", "id": radar, "name": "Radar"},    # le Radar n’est pas une playlist à soi
        {"type": "radar", "id": radar},
        {"type": "search", "name": "Recherche"},
        {"type": "playlist", "id": 999},                       # disparue
        {"type": "album", "id": "abc"},
        "playlist",
    ]
    for i, ctx in enumerate(contexts):
        _play(client, a, ctx, i)
    assert _context_rows(app) == [(a, None, None)] * len(contexts)


# ------------------------------------------------------------------ Reprendre : un seul flux, mêlé

def test_home_resume_carries_the_contexts_and_the_full_feed_keeps_titles(app, client):
    single = _track(app, "Seul", artist="Solo")
    t1 = _track(app, "Un", artist="Groupe", album="Disque")
    t2 = _track(app, "Deux", artist="Groupe", album="Disque")
    t3 = _track(app, "Trois", artist="Groupe", album="Disque")
    album = _album_id(app, t1)
    pid = _playlist(client, "Route", [single, t1])
    mid = _custom_mix(client, "Groupe seul", _artist_id(app, t1))

    _play(client, single, None, 1)
    for i, t in enumerate((t1, t2, t3)):
        _play(client, t, {"type": "album", "id": album}, 10 + i)
    _play(client, single, {"type": "playlist", "id": pid}, 20)
    _play(client, t1, {"type": "playlist", "id": pid}, 21)
    _play(client, t2, {"type": "custom-mix", "id": mid}, 30)

    recent = _home(client)["recent"]
    # L’accueil ne porte aucun titre (décision du 10 décembre au soir) : le flux y perd sa carte
    # de titre, les trois contextes restent, dans le même ordre.
    assert [(e["kind"], e["id"]) for e in recent] == [
        ("mix", mid), ("playlist", pid), ("album", album)]
    assert [e["at"] for e in recent] == [f"{T0}30Z", f"{T0}21Z", f"{T0}12Z"]
    for entry in recent:
        assert {"kind", "id", "name", "subtitle", "cover", "href", "at"} <= set(entry), entry
    by_kind = {e["kind"]: e for e in recent}
    assert by_kind["album"]["name"] == "Disque" and by_kind["album"]["subtitle"] == "Groupe"
    assert by_kind["album"]["href"] == f"/album/{album}"
    assert by_kind["playlist"]["name"] == "Route" and by_kind["playlist"]["href"] == f"/playlist/{pid}"
    assert by_kind["mix"]["name"] == "Groupe seul" and by_kind["mix"]["href"] == f"/mes-mix/{mid}"

    # Le flux complet, lui, garde les titres : une autre surface peut le demander.
    mixed = _resume(app)
    assert [(e["kind"], e["id"]) for e in mixed] == [
        ("mix", mid), ("playlist", pid), ("album", album), ("track", single)]
    assert mixed[-1]["name"] == "Seul" and mixed[-1]["subtitle"] == "Solo"
    assert mixed[-1]["track"]["id"] == single, "la carte d’un titre porte de quoi le lancer"


def test_home_recent_keeps_contexts_when_plain_titles_flood_the_log(app, client):
    """Un album écouté ne disparaît plus de « Reprendre » derrière douze titres lancés ensuite."""
    a = _track(app, "Aube", album="Disque")
    album = _album_id(app, a)
    _play(client, a, {"type": "album", "id": album}, 0)
    for i in range(15):
        _play(client, _track(app, f"Solo {i}", artist=f"Voix {i}"), None, 10 + i)
    assert [(e["kind"], e["id"]) for e in _home(client)["recent"]] == [("album", album)]
    assert len(_resume(app)) == 12, "le flux complet reste borné à douze cartes"


def test_resume_holds_twelve_cards_at_most(app, client):
    ids = [_track(app, f"Titre {i}", artist=f"Artiste {i}") for i in range(15)]
    for i, t in enumerate(ids):
        _play(client, t, None, i)
    mixed = _resume(app)
    assert len(mixed) == 12
    assert [e["id"] for e in mixed] == list(reversed(ids))[:12]


def test_resume_skips_a_title_removed_from_the_library(app, client):
    kept = _track(app, "Gardé")
    gone = _track(app, "Retiré")
    _play(client, kept, None, 1)
    _play(client, gone, None, 2)
    with app.db() as conn:
        conn.execute("UPDATE tracks SET removed_at = ? WHERE id = ?", (db.now_iso(), gone))
    assert [(e["kind"], e["id"]) for e in _resume(app)] == [("track", kept)]
    assert _home(client)["recent"] == [], "un titre ne figure pas sur l’accueil"


def test_a_deleted_playlist_gives_its_plays_back_to_their_titles(app, client):
    """La rétention : la playlist supprimée perd ses écoutes, et une playlist neuve qui reprend son
    identifiant (SQLite le réutilise) n’hérite pas d’une écoute qu’elle n’a jamais eue."""
    a = _track(app, "Aube")
    pid = _playlist(client, "Éphémère", [a])
    _play(client, a, {"type": "playlist", "id": pid}, 1)
    assert [(e["kind"], e["id"]) for e in _home(client)["recent"]] == [("playlist", pid)]

    assert client.delete(f"/api/playlists/{pid}")[0] == 200
    assert _context_rows(app) == [(a, None, None)]
    again = _playlist(client, "Neuve", [a])
    assert again == pid, "le test exige un identifiant réutilisé, sinon il ne prouve rien"
    assert [(e["kind"], e["id"]) for e in _resume(app)] == [("track", a)]
    assert _home(client)["recent"] == [], "la playlist neuve n’hérite pas de l’écoute perdue"


def test_a_deleted_personal_mix_and_a_deleted_album_lose_their_plays_too(app, client):
    a = _track(app, "Aube", album="Disque")
    b = _track(app, "Brume", artist="Autre")
    album = _album_id(app, a)
    mid = _custom_mix(client, "Nuit", _artist_id(app, b))
    _play(client, a, {"type": "album", "id": album}, 1)
    _play(client, b, {"type": "custom-mix", "id": mid}, 2)
    assert client.delete(f"/api/custom-mixes/{mid}")[0] == 200
    with app.db() as conn:
        conn.execute("UPDATE tracks SET album_id = NULL WHERE id = ?", (a,))
        conn.execute("DELETE FROM albums WHERE id = ?", (album,))
    assert _context_rows(app) == [(a, None, None), (b, None, None)]
    assert [(e["kind"], e["id"]) for e in _resume(app)] == [("track", b), ("track", a)]


def test_merging_an_album_keeps_its_plays_on_the_album_that_stays(app):
    a = _track(app, "Aube", album="Disque")
    b = _track(app, "Brume", album="Disque (édition)")
    source, target = _album_id(app, a), _album_id(app, b)
    with app.db() as conn:
        conn.execute("INSERT INTO plays (track_id, played_at, context_kind, context_id) VALUES (?, ?, 'album', ?)",
                     (a, f"{T0}01Z", source))
        models.absorb_album(conn, source, target)
        conn.execute("UPDATE tracks SET album_id = ? WHERE album_id = ?", (target, source))
        conn.execute("DELETE FROM albums WHERE id = ?", (source,))
    assert _context_rows(app) == [(a, "album", target)]


# ------------------------------------------------------------------ albums écoutés récemment

def test_recent_albums_follow_the_last_play_of_any_of_their_titles(app, client):
    old = _track(app, "Ancien", artist="Vieux", album="Archive", added_at="2020-01-01T00:00:00Z")
    new = _track(app, "Neuf", artist="Jeune", album="Fraîcheur")
    loose = _track(app, "Sans album", artist="Libre")
    _play(client, new, {"type": "album", "id": _album_id(app, new)}, 1)
    _play(client, loose, None, 2)
    _play(client, old, {"type": "search", "name": "Recherche"}, 3)   # joué hors de son album
    albums = _home(client)["albums"]
    assert [a["name"] for a in albums] == ["Archive", "Fraîcheur"]
    assert albums[0] == {"id": _album_id(app, old), "name": "Archive", "artist": "Vieux",
                         "artist_id": _artist_id(app, old), "cover": None, "at": f"{T0}03Z"}


def test_recent_albums_hold_eight_at_most(app, client):
    ids = [_track(app, "Titre", artist=f"Artiste {i}", album=f"Album {i}") for i in range(10)]
    for i, t in enumerate(ids):
        _play(client, t, None, i)
    names = [a["name"] for a in _home(client)["albums"]]
    assert names == [f"Album {i}" for i in range(9, 1, -1)]


# ------------------------------------------------------------------ migration du schéma 18

def test_schema_18_base_keeps_every_play_when_it_gains_the_context(tmp_path: Path):
    path = tmp_path / "melos.db"
    conn = sqlite3.connect(path)
    conn.executescript((Path(__file__).parent / "fixtures" / "schemas" / "v18.sql").read_text(encoding="utf-8"))
    conn.execute("PRAGMA user_version = 18")
    conn.execute("INSERT INTO artists (id, name, name_key, created_at) VALUES (1, 'A', 'a', 'x')")
    conn.execute("INSERT INTO tracks (id, title, artist_id, path, source, added_at) VALUES (1, 'T', 1, '/t', 'import', 'x')")
    conn.executemany("INSERT INTO plays (track_id, played_at, seconds, completed, title, artist, client_id) "
                     "VALUES (?, ?, 40, 1, 'T', 'A', ?)",
                     [(1 if i % 3 else None, f"2026-11-{1 + i % 28:02d}T10:00:00Z", f"id{i:08d}") for i in range(50)])
    conn.commit()
    before = conn.execute("SELECT * FROM plays ORDER BY id").fetchall()
    conn.close()

    db.init(path)

    conn = sqlite3.connect(path)
    try:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
        after = conn.execute("SELECT id, track_id, played_at, seconds, completed, title, artist, duration, "
                             "client_id, context_kind, context_id FROM plays ORDER BY id").fetchall()
        assert len(after) == len(before) == 50
        assert [row[:9] for row in after] == [tuple(row) for row in before]
        assert {row[9:] for row in after} == {(None, None)}
        triggers = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")}
        assert set(db.PLAY_CONTEXT_TRIGGERS) <= triggers
    finally:
        conn.close()
