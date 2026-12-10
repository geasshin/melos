"""Integration across lots: album download from the Deezer discography, end to end, without network."""
from __future__ import annotations

import shutil

import pytest

from conftest import FIXTURES
from melos import downloader

COVER = "https://cdn-images.dzcdn.net/images/cover/abc/1000x1000.jpg"


def _album(tracks, album_id=42, title="Courant alternatif"):
    """A canned `/album/{id}` payload, exactly what DeezerClient normalizes."""
    return {
        "id": album_id, "title": title, "artist": {"id": 7, "name": "Ocelot Club"},
        "release_date": "2025-03-14", "record_type": "album", "cover_xl": COVER,
        "nb_tracks": len(tracks), "tracks": {"data": tracks},
    }


def _track(track_id, title, position=None, disc=None):
    row = {"id": track_id, "title": title, "duration": 3, "isrc": f"FRX{track_id:07d}"}
    if position is not None:
        row["track_position"] = position
    if disc is not None:
        row["disk_number"] = disc
    return row


def _use_album_deezer(app, payload):
    app.deezer.enabled = True
    app.deezer._get_json = lambda path, params=None: payload


def _queued_titles(app, download_ids):
    with app.db() as conn:
        return [conn.execute("SELECT title FROM downloads WHERE id = ?", (job_id,)).fetchone()[0]
                for job_id in download_ids]


@pytest.fixture
def fake_download(monkeypatch):
    """Keep the real queue and storage, replace only the network steps."""
    def fake_resolve(app_, title, artist, album, duration, isrc):
        return {"best": {"video_id": f"vid-{isrc}", "thumbnail_raw": "https://i.ytimg.com/vi/x/hqdefault.jpg"},
                "needs_choice": False, "candidates": []}

    def fake_audio(app_, video_id, target_stem, progress):
        target = target_stem + ".m4a"
        shutil.copy(FIXTURES / "tone-a.m4a", target)
        return target

    monkeypatch.setattr("melos.search.resolve_track", fake_resolve)
    monkeypatch.setattr("melos.downloader.download_audio", fake_audio)
    monkeypatch.setattr("melos.covers.save_remote_cover", lambda covers_dir, url: (None, None))


# Deezer order for this album: disc 2 first, then disc 1 backwards. The tracklist is neither.
SHUFFLED = [
    _track(16, "Épilogue", 2, 2),
    _track(13, "Troisième", 3, 1),
    _track(15, "Rappel", 1, 2),
    _track(11, "Première", 1, 1),
    _track(14, "Quatrième", 4, 1),
    _track(12, "Deuxième", 2, 1),
]
TRACKLIST = ["Première", "Deuxième", "Troisième", "Quatrième", "Rappel", "Épilogue"]


def test_album_download_follows_the_deezer_tracklist(app, client, fake_download):
    _use_album_deezer(app, _album(SHUFFLED))

    status, body = client.post("/api/albums/download", {"deezer_album_id": 42})
    assert status == 200 and body["queued"] == 6
    assert _queued_titles(app, body["download_ids"]) == TRACKLIST

    for job_id in body["download_ids"]:
        downloader.process(app, job_id)

    status, albums = client.get("/api/albums")
    album = [a for a in albums["items"] if a["title"] == "Courant alternatif"][0]
    assert album["year"] == 2025
    status, detail = client.get(f"/api/albums/{album['id']}")
    assert [t["title"] for t in detail["tracks"]] == TRACKLIST
    assert [t["track_no"] for t in detail["tracks"]] == [1, 2, 3, 4, 1, 2]
    assert [t["disc_no"] for t in detail["tracks"]] == [1, 1, 1, 1, 2, 2]
    names = {p.name for p in (app.music_dir() / "Ocelot Club" / "Courant alternatif").iterdir()}
    assert names == {"01 - Première.m4a", "02 - Deuxième.m4a", "03 - Troisième.m4a",
                     "04 - Quatrième.m4a", "01 - Rappel.m4a", "02 - Épilogue.m4a"}
    with app.db() as conn:
        thumbs = {r[0] for r in conn.execute("SELECT thumbnail FROM downloads").fetchall()}
    assert thumbs == {COVER}  # one cover for the album


def test_album_download_without_positions_follows_the_deezer_order(app, client, fake_download):
    """No position on any track, which is what /album/{id} actually sends: the order Deezer gives is
    the tracklist, numbers the tracks, and the queue and the album view stay identical."""
    _use_album_deezer(app, _album([
        _track(21, "Zéphyr"),
        _track(20, "Aube"),
        _track(22, "Été"),
    ], album_id=43, title="Sans pistes"))

    status, body = client.post("/api/albums/download", {"deezer_album_id": 43})
    assert status == 200 and body["queued"] == 3
    assert _queued_titles(app, body["download_ids"]) == ["Zéphyr", "Aube", "Été"]

    for job_id in body["download_ids"]:
        downloader.process(app, job_id)

    status, albums = client.get("/api/albums")
    album = [a for a in albums["items"] if a["title"] == "Sans pistes"][0]
    status, detail = client.get(f"/api/albums/{album['id']}")
    assert [t["title"] for t in detail["tracks"]] == ["Zéphyr", "Aube", "Été"]
    assert [t["track_no"] for t in detail["tracks"]] == [1, 2, 3]


def test_album_download_mixed_positions_matches_the_album_view(app, client, fake_download):
    """One track without any position: the queue and the view must not drift apart."""
    _use_album_deezer(app, _album([
        _track(33, "Troisième", 3, 1),
        _track(30, "Bonus"),
        _track(31, "Première", 1, 1),
        _track(32, "Deuxième", 2, 1),
    ], album_id=44, title="Avec bonus"))

    status, body = client.post("/api/albums/download", {"deezer_album_id": 44})
    assert status == 200 and body["queued"] == 4
    queued = _queued_titles(app, body["download_ids"])

    for job_id in body["download_ids"]:
        downloader.process(app, job_id)

    status, albums = client.get("/api/albums")
    album = [a for a in albums["items"] if a["title"] == "Avec bonus"][0]
    status, detail = client.get(f"/api/albums/{album['id']}")
    viewed = [t["title"] for t in detail["tracks"]]
    assert queued == viewed
    assert [title for title in viewed if title != "Bonus"] == ["Première", "Deuxième", "Troisième"]


def test_album_download_queues_only_the_missing_titles(app, client, tmp_path):
    """One title already in the library must never block the album: the rest is queued, and
    the answer counts both sides exactly."""
    from conftest import add_track
    add_track(app, tmp_path / "deuxieme.m4a", "Deuxième", "Ocelot Club", "Courant alternatif")
    add_track(app, tmp_path / "rappel.m4a", "Rappel", "Ocelot Club", "Courant alternatif")
    _use_album_deezer(app, _album(SHUFFLED))

    status, body = client.post("/api/albums/download", {"deezer_album_id": 42})
    assert status == 200
    assert body["queued"] == 4 and body["already_in_library"] == 2 and body["already_queued"] == 0
    assert _queued_titles(app, body["download_ids"]) == ["Première", "Troisième", "Quatrième", "Épilogue"]


def test_album_download_twice_does_not_queue_the_same_titles_again(app, client):
    """A second tap while the first jobs still wait: nothing new is queued, and the answer says
    the titles are already on their way rather than announcing them as new downloads."""
    _use_album_deezer(app, _album(SHUFFLED))
    status, first = client.post("/api/albums/download", {"deezer_album_id": 42})
    assert status == 200 and first["queued"] == 6

    status, again = client.post("/api/albums/download", {"deezer_album_id": 42})
    assert status == 200
    assert again["queued"] == 0 and again["already_queued"] == 6 and again["download_ids"] == []
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM downloads").fetchone()[0] == 6

    # A finished or cancelled job no longer holds its title: it can be queued again.
    client.delete(f"/api/downloads/{first['download_ids'][0]}")
    status, third = client.post("/api/albums/download", {"deezer_album_id": 42})
    assert third["queued"] == 1 and third["already_queued"] == 5
    assert _queued_titles(app, third["download_ids"]) == ["Première"]


def test_single_title_of_an_album_goes_through_the_batch(app, client):
    """The Deezer album sheet downloads one title as a one-item album batch: same numbering and
    year as a whole album, and the title is not queued twice."""
    item = {"title": "Troisième", "artist": "Ocelot Club", "album": "Courant alternatif", "duration": 3,
            "track_no": 3, "disc_no": 1, "year": 2025, "thumbnail": COVER}
    status, body = client.post("/api/downloads/batch", {"source": "album", "items": [item]})
    assert status == 200 and body["queued"] == 1
    with app.db() as conn:
        row = conn.execute("SELECT source, track_no, disc_no, year FROM downloads WHERE id = ?",
                           (body["download_ids"][0],)).fetchone()
    assert tuple(row) == ("album", 3, 1, 2025)
    status, again = client.post("/api/downloads/batch", {"source": "album", "items": [item]})
    assert again["queued"] == 0 and again["already_queued"] == 1


def test_home_aggregate(app, client, tmp_path):
    from conftest import add_track
    f = tmp_path / "a.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", f)
    tid = add_track(app, f, "Aube", "Les Fixtures", "Premier Disque")
    client.post("/api/plays", {"track_id": tid, "seconds": 40})
    status, home = client.get("/api/home")
    assert status == 200
    assert home["track_count"] == 1
    # Reprendre ne porte que des contextes (album, playlist, mix perso) : une écoute de titre n’y
    # figure plus, elle se retrouve dans la Bibliothèque et dans « Ajouts récents » de l’API.
    assert home["recent"] == []
    assert [t["id"] for t in home["added"]] == [tid]
    assert home["radar"]["count"] == 0 and home["downloads"] == {"active": 0, "choice": 0}


def test_home_recent_additions_hold_liked_tracks_only(app, client, tmp_path):
    """Audit du 9 décembre, constat 8 : « Ajouts récents » mène à la Bibliothèque, liste des titres
    aimés (D4). Une écoute de passage plus récente n'y entre pas ; aimée, elle y entre en tête."""
    from conftest import add_track
    kept = add_track(app, tmp_path / "garde.m4a", "Gardé", "Les Fixtures", added_at="2026-12-01T10:00:00Z")
    passing = add_track(app, tmp_path / "passage.m4a", "Passage", "Les Fixtures", source="search",
                        liked=0, added_at="2026-12-08T10:00:00Z")
    status, home = client.get("/api/home")
    assert status == 200 and [t["id"] for t in home["added"]] == [kept]
    library = [t["id"] for t in client.get("/api/tracks?limit=100")[1]["items"]]
    assert library == [kept]

    assert client.post(f"/api/tracks/{passing}/like", {"liked": True})[0] == 200
    assert [t["id"] for t in client.get("/api/home")[1]["added"]] == [passing, kept]


def test_deleting_an_album_removes_rows_and_only_managed_files(app, tmp_path):
    """Supprimer un album part avec ses fichiers gérés, mais épargne un fichier importé ailleurs."""
    from melos import library, models

    music = tmp_path / "music"
    outside = tmp_path / "ailleurs"
    music.mkdir(); outside.mkdir()
    (music / "dedans.m4a").write_bytes(b"x")
    (outside / "dehors.m4a").write_bytes(b"y")
    with app.db() as conn:
        artist = models.upsert_artist(conn, "Groupe")
        album_id = models.upsert_album(conn, "Disque", artist, 2001)
        models.save_track(conn, {"title": "Dedans", "artist_id": artist, "album_id": album_id,
                                 "path": str(music / "dedans.m4a"), "managed": 1, "duration": 100})
        models.save_track(conn, {"title": "Dehors", "artist_id": artist, "album_id": album_id,
                                 "path": str(outside / "dehors.m4a"), "managed": 0, "duration": 100})

    result = library.remove_album(app, album_id, delete_file=True)
    assert result["deleted"] == 2 and result["files"] == 1
    assert not (music / "dedans.m4a").exists()
    assert (outside / "dehors.m4a").exists(), "un fichier importé hors du dossier musique ne doit jamais partir"
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM albums WHERE id = ?", (album_id,)).fetchone()[0] == 0


def _days_ago(days):
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_album_download_keeps_the_passing_listens_it_already_holds(app, client, moved_to_trash):
    """Audit du 9 décembre, constat 1 : deux titres de l’album écoutés depuis la recherche il y a
    quarante jours. « Télécharger l’album » ne met rien en file, mais les deux titres et leur fiche
    d’album entrent dans la bibliothèque : la rétention du lendemain ne jette plus rien."""
    from conftest import add_track
    from melos import follows
    music = app.music_dir()
    ids = []
    for name in ("Deuxième", "Rappel"):
        path = music / f"{name}.m4a"
        path.write_bytes(b"fake audio")
        ids.append(add_track(app, path, name, "Ocelot Club", "Courant alternatif", source="search",
                             managed=1, added_at=_days_ago(40)))
    with app.db() as conn:
        assert [r[0] for r in conn.execute("SELECT liked FROM tracks ORDER BY id")] == [0, 0]
    _use_album_deezer(app, _album([_track(12, "Deuxième", 2, 1), _track(15, "Rappel", 1, 2)]))

    status, body = client.post("/api/albums/download", {"deezer_album_id": 42})
    assert status == 200 and body["queued"] == 0 and body["already_in_library"] == 2

    with app.db() as conn:
        assert [r[0] for r in conn.execute("SELECT liked FROM tracks ORDER BY id")] == [1, 1]
        assert conn.execute("SELECT liked FROM albums WHERE title = 'Courant alternatif'").fetchone()[0] == 1
    titles = {t["title"] for t in client.get("/api/tracks?limit=100")[1]["items"]}
    assert titles == {"Deuxième", "Rappel"}
    assert follows.apply_retention(app)["deleted"] == 0 and moved_to_trash == []


def test_spotify_batch_likes_a_title_it_already_holds_without_touching_its_album(app, client, tmp_path):
    """L’import Spotify passe par le même lot : un titre déjà là entre dans la bibliothèque, comme un
    titre téléchargé de la même playlist (source aimée par défaut), mais son album n’est pas aimé :
    une playlist n’est pas un album."""
    from conftest import add_track
    path = tmp_path / "passage.m4a"
    path.write_bytes(b"fake audio")
    tid = add_track(app, path, "Deuxième", "Ocelot Club", "Courant alternatif", source="search")
    status, body = client.post("/api/downloads/batch", {
        "source": "spotify", "playlist_name": "Ma playlist",
        "items": [{"title": "Deuxième", "artist": "Ocelot Club", "album": "Courant alternatif"}]})
    assert status == 200 and body["already_in_library"] == 1
    with app.db() as conn:
        assert conn.execute("SELECT liked FROM tracks WHERE id = ?", (tid,)).fetchone()[0] == 1
        assert conn.execute("SELECT liked FROM albums WHERE title = 'Courant alternatif'").fetchone()[0] == 0
