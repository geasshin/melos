"""La Corbeille : retirer le like sort le titre de partout, et le garde récupérable trente jours.

Décisions d'Aurélien du 10 décembre 2026. Retirer le like ne supprime rien : la ligne et le fichier
restent, le titre quitte la bibliothèque, les mix, la recherche et les playlists, et il attend dans la
Corbeille. « Récupérer » repose le like et le rend avec ses écoutes et sa place en playlist. Vider la
corbeille, ou laisser passer trente jours, efface la ligne et ses écoutes ; le fichier d'un titre
importé reste où il est, celui que Melos possède part à la corbeille macOS.
"""
from __future__ import annotations

import itertools
from datetime import datetime, timedelta, timezone

import pytest

from conftest import add_track
from melos import models, retired
from melos.models import name_key

_COUNTER = itertools.count()


def _ago(days: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _track(app, tmp_path, title: str = "Aube", artist: str = "Brume") -> int:
    path = tmp_path / f"{name_key(artist).replace(' ', '-')}-{next(_COUNTER)}.m4a"
    path.write_bytes(b"\x00" * 32)
    return add_track(app, path, title, artist, "Atlas", added_at=_ago(3))


def _play(app, track_id: int) -> None:
    with app.db() as conn:
        conn.execute("INSERT INTO plays (track_id, played_at, seconds, completed) VALUES (?, ?, 180, 1)",
                     (track_id, _ago(1)))


def _row(app, track_id: int) -> dict:
    with app.db() as conn:
        row = conn.execute("SELECT * FROM tracks WHERE id = ?", (track_id,)).fetchone()
    return dict(row) if row is not None else {}


def _retire(client, track_id: int) -> None:
    status, _ = client.post(f"/api/tracks/{track_id}/like", {"liked": False})
    assert status == 200


# ---------------------------------------------------------------- le retrait

def test_unlike_sends_the_track_to_the_trash_and_out_of_the_library(client, app, tmp_path):
    track_id = _track(app, tmp_path)

    _retire(client, track_id)

    row = _row(app, track_id)
    assert row["liked"] == 0 and row["removed_at"], "le retrait pose removed_at"
    status, body = client.get("/api/tracks")
    assert status == 200 and all(t["id"] != track_id for t in body["items"]), "toujours dans la bibliothèque"
    status, trash = client.get("/api/trash")
    assert status == 200 and [t["id"] for t in trash["items"]] == [track_id]
    assert trash["days"] == 30 and trash["items"][0]["days_left"] == 30


def test_relike_brings_the_track_back_with_its_plays(client, app, tmp_path):
    track_id = _track(app, tmp_path)
    _play(app, track_id)
    _retire(client, track_id)

    status, body = client.post(f"/api/tracks/{track_id}/like", {"liked": True})

    assert status == 200 and body["track"]["removed_at"] is None and body["track"]["liked"] is True
    assert _row(app, track_id)["removed_at"] is None
    status, tracks = client.get("/api/tracks")
    assert any(t["id"] == track_id for t in tracks["items"]), "pas revenu dans la bibliothèque"
    status, trash = client.get("/api/trash")
    assert trash["items"] == []
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM plays WHERE track_id = ?", (track_id,)).fetchone()[0] == 1


def test_a_passing_listen_never_gets_a_removal_date(client, app, tmp_path):
    """Sans like passé, il n'y a rien à retirer : la rétention s'en occupe, pas la Corbeille."""
    track_id = _track(app, tmp_path)
    with app.db() as conn:
        conn.execute("UPDATE tracks SET liked = 0, liked_at = NULL WHERE id = ?", (track_id,))

    status, _ = client.post(f"/api/tracks/{track_id}/like", {"liked": False})

    assert status == 200 and _row(app, track_id)["removed_at"] is None
    assert client.get("/api/trash")[1]["items"] == []


def test_a_removed_track_leaves_a_playlist_but_keeps_its_rank(client, app, tmp_path):
    first, second = _track(app, tmp_path, "Aube"), _track(app, tmp_path, "Zénith")
    status, body = client.post("/api/playlists", {"name": "Route", "track_ids": [first, second]})
    assert status == 200
    playlist_id = body["playlist"]["id"]

    _retire(client, first)

    status, detail = client.get(f"/api/playlists/{playlist_id}")
    assert [t["id"] for t in detail["tracks"]] == [second], "le titre retiré reste dans la playlist"
    assert detail["playlist"]["track_count"] == 1, "le compte le suit"

    client.post(f"/api/tracks/{first}/like", {"liked": True})

    status, detail = client.get(f"/api/playlists/{playlist_id}")
    assert [t["id"] for t in detail["tracks"]] == [first, second], "il reprend sa place"


def test_the_album_page_shows_a_removed_track_as_absent(app, tmp_path):
    """La piste reste dans la tracklist de l'album, mais elle n'est plus possédée : elle se lit comme
    une piste du catalogue, avec un cœur pour la reprendre."""
    track_id = _track(app, tmp_path)
    album_id = _row(app, track_id)["album_id"]
    assert album_id
    with app.db() as conn:
        conn.execute("UPDATE tracks SET removed_at = ? WHERE id = ?", (_ago(0), track_id))

    with app.db() as conn:
        local = models.query_tracks(conn, "t.album_id = ? AND t.removed_at IS NULL", [album_id])

    assert all(t["id"] != track_id for t in local)


# ---------------------------------------------------------------- la purge

def test_the_sweep_erases_the_row_and_its_plays(app, tmp_path):
    track_id = _track(app, tmp_path)
    _play(app, track_id)
    with app.db() as conn:
        # L'identifiant de l'écoute, pas seulement son track_id : `plays.track_id` passe à NULL quand
        # la ligne du titre part, donc compter par track_id ne dirait rien d'un orphelin.
        play_id = conn.execute("SELECT id FROM plays WHERE track_id = ?", (track_id,)).fetchone()[0]
        conn.execute("UPDATE tracks SET liked = 0, removed_at = ? WHERE id = ?", (_ago(31), track_id))

    result = retired.purge(app)

    assert result == {"deleted": 1, "file_trashed": 0}
    assert _row(app, track_id) == {}
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM plays WHERE id = ?", (play_id,)).fetchone()[0] == 0


def test_an_imported_file_survives_the_sweep(app, tmp_path):
    track_id = _track(app, tmp_path)
    path = _row(app, track_id)["path"]
    with app.db() as conn:
        conn.execute("UPDATE tracks SET liked = 0, removed_at = ? WHERE id = ?", (_ago(31), track_id))

    retired.purge(app)

    from pathlib import Path
    assert Path(path).exists(), "un fichier importé ne part jamais"


def test_a_file_melos_owns_goes_to_the_macs_trash(app, tmp_path, monkeypatch):
    track_id = _track(app, tmp_path)
    path = _row(app, track_id)["path"]
    with app.db() as conn:
        conn.execute("UPDATE tracks SET liked = 0, removed_at = ?, managed = 1 WHERE id = ?", (_ago(31), track_id))
    moved = []
    monkeypatch.setattr("melos.retired.trash.move_to_trash", lambda p: moved.append(p))

    result = retired.purge(app)

    assert result == {"deleted": 1, "file_trashed": 1}
    assert moved == [path]


def test_a_refused_trash_keeps_the_row_for_the_next_sweep(app, tmp_path, monkeypatch):
    from melos.trash import TrashError
    track_id = _track(app, tmp_path)
    with app.db() as conn:
        conn.execute("UPDATE tracks SET liked = 0, removed_at = ?, managed = 1 WHERE id = ?", (_ago(31), track_id))

    def refuse(path):
        raise TrashError("refusée")

    monkeypatch.setattr("melos.retired.trash.move_to_trash", refuse)

    assert retired.purge(app) == {"deleted": 0, "file_trashed": 0}
    assert _row(app, track_id)["removed_at"], "la ligne reste pour un nouvel essai"


def test_the_sweep_leaves_a_track_inside_its_thirty_days(client, app, tmp_path):
    track_id = _track(app, tmp_path)
    _retire(client, track_id)

    assert retired.purge(app) == {"deleted": 0, "file_trashed": 0}
    assert _row(app, track_id)["removed_at"]


def test_the_retention_leaves_a_downloaded_track_its_thirty_days(client, app, tmp_path, monkeypatch):
    """Un titre téléchargé, aimé il y a trois mois puis retiré aujourd'hui, ressemble trait pour trait à
    une écoute de passage expirée (ni aimé, ni importé, rien de récent). La rétention ne doit pas le
    prendre : c'est la Corbeille qui décide, au bout de ses trente jours."""
    from melos import follows
    path = tmp_path / f"dl-{next(_COUNTER)}.m4a"
    path.write_bytes(b"\x00" * 32)
    track_id = add_track(app, path, "Aube", "Brume", "Atlas", source="youtube", managed=1,
                         added_at=_ago(90))
    with app.db() as conn:
        conn.execute("UPDATE tracks SET liked = 1, liked_at = ? WHERE id = ?", (_ago(90), track_id))
    _retire(client, track_id)
    assert _row(app, track_id)["removed_at"], "le retrait a bien eu lieu"
    monkeypatch.setattr("melos.models.trash.move_to_trash", lambda p: None)

    follows.apply_retention(app)

    assert _row(app, track_id).get("removed_at"), "le titre doit rester dans la Corbeille"


def test_a_removed_track_leaves_the_artist_and_album_pages(client, app, tmp_path):
    """« Plus aucune trace » : la fiche de l'artiste (populaires, singles) et le détail de l'album
    (sa liste et son compte de titres) ne montrent plus le titre retiré."""
    kept = _track(app, tmp_path, "Aube")
    gone = _track(app, tmp_path, "Crépuscule")
    path = tmp_path / f"single-{next(_COUNTER)}.m4a"
    path.write_bytes(b"\x00" * 32)
    single = add_track(app, path, "Seul", "Brume", None, added_at=_ago(3))
    with app.db() as conn:
        conn.execute("UPDATE tracks SET liked = 1, liked_at = ?", (_ago(2),))
    _retire(client, gone)
    _retire(client, single)
    artist_id = _row(app, kept)["artist_id"]
    album_id = _row(app, kept)["album_id"]

    _, artist = client.get(f"/api/artists/{artist_id}")
    _, album = client.get(f"/api/albums/{album_id}")

    assert [t["id"] for t in artist["top_tracks"]] == [kept]
    assert artist["singles"] == []
    assert [t["id"] for t in album["tracks"]] == [kept]
    assert album["album"]["track_count"] == 1


def test_empty_the_trash_now(client, app, tmp_path):
    track_id = _track(app, tmp_path)
    _retire(client, track_id)

    status, body = client.post("/api/trash/purge", {"days": 0})

    assert status == 200 and body["deleted"] == 1
    assert _row(app, track_id) == {}


# ---------------------------------------------------------------- le réimport

def test_reimporting_a_removed_file_revives_it(app, tmp_path):
    """Le fichier n'a pas bougé : le réimport retrouve la ligne, efface le retrait et repose le like.
    Les écoutes et les playlists sont restées."""
    track_id = _track(app, tmp_path)
    path = _row(app, track_id)["path"]
    _play(app, track_id)
    with app.db() as conn:
        conn.execute("UPDATE tracks SET liked = 0, removed_at = ? WHERE id = ?", (_ago(5), track_id))
        again, created = models.save_track(conn, {"title": "Aube", "path": path,
                                                  "artist_id": _row(app, track_id)["artist_id"],
                                                  "source": "import"})
    assert created is False and again == track_id
    row = _row(app, track_id)
    assert row["removed_at"] is None and row["liked"] == 1
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM plays WHERE track_id = ?", (track_id,)).fetchone()[0] == 1
