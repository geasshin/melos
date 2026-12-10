"""Liked artists under the Radar, Deezer radar, retention and discography (fake Deezer, no network).

Schema 16: aimer un artiste le met dans la bibliothèque et sous le Radar ; un seul état
(`artists.liked`) que les deux lisent.
"""
from __future__ import annotations

import itertools
import time
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from conftest import add_track
from melos import db, follows, playlists
from melos.http import HttpError
from melos.models import name_key

_COUNTER = itertools.count()


class FakeDeezer:
    """Same methods as melos.deezer.DeezerClient, fed by plain dicts in the normalized shapes."""

    def __init__(self) -> None:
        self.artists: list[dict] = []
        self.albums: dict[int, list[dict]] = {}
        self.tracks: dict[int, list[dict]] = {}
        self.related: dict[int, list[dict]] = {}
        self.calls: list[tuple] = []
        self.album_ceilings: list[int | None] = []  # max_albums reçu par chaque artist_albums

    def search_artist(self, name: str, limit: int = 5) -> list[dict]:
        self.calls.append(("search_artist", name))
        key = name_key(name)
        found = [a for a in self.artists if key and key in name_key(a["name"])]
        found.sort(key=lambda a: a["nb_fan"], reverse=True)
        return [dict(a) for a in found][:limit]

    def artist(self, deezer_id: int) -> dict | None:
        self.calls.append(("artist", deezer_id))
        for artist in self.artists:
            if artist["id"] == deezer_id:
                return dict(artist)
        return None

    def artist_albums(self, deezer_id: int, limit: int = 100, max_albums: int | None = None) -> list[dict]:
        self.calls.append(("artist_albums", deezer_id))
        self.album_ceilings.append(max_albums)
        rows = [dict(a) for a in self.albums.get(deezer_id, [])]
        return rows[:max_albums] if max_albums else rows

    def album_tracks(self, album_id: int) -> list[dict]:
        self.calls.append(("album_tracks", album_id))
        return [dict(t) for t in self.tracks.get(album_id, [])]

    def related_artists(self, deezer_id: int, limit: int = 10) -> list[dict]:
        return [dict(a) for a in self.related.get(deezer_id, [])][:limit]


def _album(album_id: int, title: str, release: str, *, artist: str = "Daft Punk",
           record_type: str = "album", nb_tracks: int = 1) -> dict:
    return {"id": album_id, "title": title, "artist": artist, "artist_id": 27,
            "release_date": release, "record_type": record_type,
            "cover": f"https://cdn-images.deezer.com/{album_id}.jpg", "nb_tracks": nb_tracks}


def _track(track_id: int, title: str, *, artist: str = "Daft Punk", album: str = "",
           duration: int = 201, isrc: str | None = None) -> dict:
    return {"id": track_id, "title": title, "artist": artist, "artist_id": 27, "album": album,
            "album_id": 0, "duration": duration, "isrc": isrc or f"FR{track_id:09d}",
            "track_position": 1, "disk_number": 1, "cover": None, "release_date": None}


def _iso_days_ago(days: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _local_artist(app, tmp_path, name: str = "Daft Punk", title: str = "Around the World",
                  album: str | None = None) -> int:
    path = tmp_path / f"local-{next(_COUNTER)}.m4a"
    add_track(app, path, title, name, album)
    with app.db() as conn:
        return int(conn.execute("SELECT id FROM artists WHERE name_key = ?", (name_key(name),)).fetchone()[0])


def _setup(app, tmp_path, albums: list[dict] | None = None) -> tuple[FakeDeezer, int]:
    fake = FakeDeezer()
    fake.artists = [{"id": 27, "name": "Daft Punk", "picture": "https://cdn-images.deezer.com/27.jpg",
                     "nb_fan": 5251885}]
    fake.albums[27] = list(albums or [])
    local_id = _local_artist(app, tmp_path)
    app.deezer = fake
    return fake, local_id


def _follow(app, fake: FakeDeezer, local_id: int, albums: list[dict]) -> dict:
    fake.albums[27] = list(albums)
    return follows.set_artist_like(app, local_id, True)["artist"]


def _radar_row(app, artist_id: int) -> dict:
    with app.db() as conn:
        return dict(conn.execute(
            "SELECT liked, liked_at, deezer_id, radar_release_date, radar_checked_at FROM artists "
            "WHERE id = ?", (artist_id,)).fetchone())


def _library_names(app) -> list[str]:
    from melos import library
    return [a["name"] for a in library.list_artists(app)["items"]]


# ---------------------------------------------------------------- resolution

def test_resolve_prefers_the_exact_name_over_fans(app, tmp_path):
    local_id = _local_artist(app, tmp_path)
    fake = FakeDeezer()
    fake.artists = [
        {"id": 27, "name": "Daft Punk", "picture": "https://cdn/27.jpg", "nb_fan": 5251885},
        {"id": 99, "name": "Daft Punk Tribute", "picture": "https://cdn/99.jpg", "nb_fan": 9000000},
    ]
    app.deezer = fake

    found = follows.resolve_deezer_artist(app, artist_id=local_id)
    assert found["id"] == 27 and found["name"] == "Daft Punk"
    with app.db() as conn:
        row = conn.execute("SELECT deezer_id, image_url FROM artists WHERE id = ?", (local_id,)).fetchone()
    assert row["deezer_id"] == 27 and row["image_url"] == "https://cdn/27.jpg"


def test_resolve_falls_back_to_containment_and_most_fans(app, tmp_path):
    local_id = _local_artist(app, tmp_path, name="Daft")
    fake = FakeDeezer()
    fake.artists = [
        {"id": 27, "name": "Daft Punk", "picture": "https://cdn/27.jpg", "nb_fan": 5251885},
        {"id": 99, "name": "Daft Punk Tribute", "picture": "https://cdn/99.jpg", "nb_fan": 9000000},
    ]
    app.deezer = fake
    assert follows.resolve_deezer_artist(app, artist_id=local_id)["id"] == 99


def test_resolve_returns_none_without_match(app, tmp_path):
    local_id = _local_artist(app, tmp_path, name="Personne")
    app.deezer = FakeDeezer()
    assert follows.resolve_deezer_artist(app, artist_id=local_id) is None


# ---------------------------------------------------------------- like = library + radar

def test_like_records_the_latest_existing_release(app, tmp_path):
    fake, local_id = _setup(app, tmp_path)
    future = (date.today() + timedelta(days=365)).isoformat()
    fake.albums[27] = [
        _album(1, "Homework", "1997-01-20", nb_tracks=16),
        _album(2, "Discovery", "2001-03-12", nb_tracks=14),
        _album(3, "Random Access Memories", "2013-05-17", nb_tracks=13),
        _album(4, "Futur", future, nb_tracks=10),
    ]

    artist = follows.set_artist_like(app, local_id, True)["artist"]
    assert artist["id"] == local_id and artist["liked"] is True and artist["liked_at"]
    assert artist["deezer_id"] == 27 and artist["image"].startswith("/api/image?u=")
    row = _radar_row(app, local_id)
    assert row["radar_release_date"] == "2013-05-17", "le catalogue existant n’est jamais une nouveauté"
    assert row["radar_checked_at"] is None


def test_like_twice_keeps_the_first_date(app, tmp_path):
    fake, local_id = _setup(app, tmp_path, [_album(1, "Discovery", "2001-03-12")])
    first = follows.set_artist_like(app, local_id, True)["artist"]
    with app.db() as conn:
        conn.execute("UPDATE artists SET liked_at = '2026-01-01T00:00:00Z' WHERE id = ?", (local_id,))
    second = follows.set_artist_like(app, local_id, True)["artist"]
    assert first["liked"] and second["liked"]
    assert second["liked_at"] == "2026-01-01T00:00:00Z"
    assert [a["id"] for a in follows.liked_artists(app)] == [local_id]


def test_like_and_unlike_do_and_undo_both_effects(app, tmp_path):
    """Un artiste sans aucun titre aimé : le cœur le met dans la bibliothèque ET sous le Radar,
    le retirer l’ôte des deux. C’est la règle C7, un seul état lu par les deux côtés."""
    fake = FakeDeezer()
    fake.artists = [{"id": 27, "name": "Daft Punk", "picture": None, "nb_fan": 1}]
    fake.albums[27] = [_album(1, "Discovery", "2001-03-12")]
    app.deezer = fake
    from melos import library
    artist_id = library.open_artist(app, deezer_id=27, name="Daft Punk")["artist_id"]
    assert "Daft Punk" not in _library_names(app)
    assert follows.check_all(app)["checked"] == 0

    follows.set_artist_like(app, artist_id, True)
    # Bibliothèque : l’artiste y est, sans titre.
    listed = {a["name"]: a for a in library.list_artists(app)["items"]}
    assert listed["Daft Punk"]["liked"] is True and listed["Daft Punk"]["track_count"] == 0
    # Radar : il le surveille, et une nouvelle sortie part en file.
    assert [a["id"] for a in follows.radar_view(app)["artists"]] == [artist_id]
    fake.albums[27].append(_album(2, "Random Access Memories", "2013-05-17", nb_tracks=1))
    fake.tracks[2] = [_track(30, "Get Lucky")]
    result = follows.check_all(app)
    assert result["checked"] == 1 and result["queued"] == 1
    assert len(follows.radar_view(app)["releases"]) == 1

    follows.set_artist_like(app, artist_id, False)
    assert "Daft Punk" not in _library_names(app)
    view = follows.radar_view(app)
    assert view["artists"] == [] and view["releases"] == [], "ne plus l’aimer le retire du Radar"
    fake.albums[27].append(_album(3, "Encore", "2024-05-17", nb_tracks=1))
    fake.tracks[3] = [_track(40, "Encore")]
    assert follows.check_all(app) == {"checked": 0, "new_releases": [], "queued": 0}
    row = _radar_row(app, artist_id)
    assert row["liked"] == 0 and row["radar_release_date"] is None and row["radar_checked_at"] is None


def test_like_without_catalogue_still_likes_and_the_radar_sets_its_bookmark_first(app, tmp_path):
    """Le cœur marche sans réseau. Le Radar résout l’artiste au passage suivant et pose son repère
    avant tout : le catalogue entier ne part jamais en file comme une nouveauté."""
    local_id = _local_artist(app, tmp_path)
    app.deezer = FakeDeezer()  # catalogue muet : aucun artiste
    artist = follows.set_artist_like(app, local_id, True)["artist"]
    assert artist["liked"] is True and artist["deezer_id"] is None
    assert _radar_row(app, local_id)["radar_release_date"] is None
    assert "Daft Punk" in _library_names(app)

    fake = FakeDeezer()
    fake.artists = [{"id": 27, "name": "Daft Punk", "picture": None, "nb_fan": 1}]
    fake.albums[27] = [_album(1, "Homework", "1997-01-20"), _album(2, "Discovery", "2001-03-12")]
    fake.tracks[1] = [_track(10, "Da Funk")]
    fake.tracks[2] = [_track(20, "One More Time")]
    app.deezer = fake
    first = follows.check_all(app)
    assert first == {"checked": 1, "new_releases": [], "queued": 0}
    row = _radar_row(app, local_id)
    assert row["deezer_id"] == 27 and row["radar_release_date"] == "2001-03-12" and row["radar_checked_at"]


def test_like_unknown_artist_is_404(app):
    with pytest.raises(HttpError) as info:
        follows.set_artist_like(app, 999_999, True)
    assert info.value.status == 404 and info.value.code == "artist_not_found"


def test_an_artist_unliked_during_the_check_gets_nothing_queued(app, tmp_path):
    fake, local_id = _setup(app, tmp_path)
    _follow(app, fake, local_id, [_album(1, "Base", "2020-01-01")])
    fake.albums[27] = [_album(1, "Base", "2020-01-01"), _album(2, "Nouveau", "2024-03-03", nb_tracks=1)]
    fake.tracks[2] = [_track(30, "Titre")]
    real_tracks = fake.album_tracks

    def unlike_meanwhile(album_id):
        follows.set_artist_like(app, local_id, False)
        return real_tracks(album_id)

    fake.album_tracks = unlike_meanwhile
    assert follows.check_all(app)["queued"] == 0
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM downloads").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM radar_releases").fetchone()[0] == 0
    assert _radar_row(app, local_id)["radar_release_date"] is None


def test_a_liked_artist_without_tracks_survives_the_orphan_prune(app, tmp_path):
    from melos import library, models
    keep = library.open_artist(app, name="Gardé")["artist_id"]
    gone = library.open_artist(app, name="Oublié")["artist_id"]
    app.deezer = FakeDeezer()
    follows.set_artist_like(app, keep, True)
    with app.db() as conn:
        models.prune_orphans(conn)
        left = {row[0] for row in conn.execute("SELECT id FROM artists")}
    assert keep in left and gone not in left


# ---------------------------------------------------------------- radar check

def test_check_all_queues_only_new_releases(app, tmp_path):
    fake, local_id = _setup(app, tmp_path)
    _follow(app, fake, local_id, [
        _album(1, "Discovery", "2001-03-12", nb_tracks=14),
        _album(9, "Homework", "1997-01-20", nb_tracks=16),
    ])
    assert follows.liked_artists(app)[0]["last_release_date"] == "2001-03-12"

    fake.albums[27] = [
        _album(1, "Discovery", "2001-03-12", nb_tracks=14),
        _album(9, "Homework", "1997-01-20", nb_tracks=16),
        _album(3, "Random Access Memories", "2013-05-17", nb_tracks=3),
    ]
    fake.tracks[3] = [
        _track(30, "Get Lucky", album="Random Access Memories", duration=369, isrc="usug11300123"),
        _track(31, "Instant Crush", album="Random Access Memories"),
        _track(32, "Lose Yourself to Dance", album="Random Access Memories"),
    ]

    result = follows.check_all(app)
    assert result["checked"] == 1 and result["queued"] == 3
    assert [r["deezer_album_id"] for r in result["new_releases"]] == [3]
    release = result["new_releases"][0]
    assert release["title"] == "Random Access Memories" and release["release_date"] == "2013-05-17"
    assert release["record_type"] == "album" and release["track_count"] == 3
    assert release["cover"].startswith("/api/image?u=")

    with app.db() as conn:
        radar_id = db.radar_playlist_id(conn)
        rows = db.rows(conn.execute("SELECT * FROM downloads ORDER BY id"))
    assert len(rows) == 3
    assert {r["source"] for r in rows} == {"radar"}
    assert {r["playlist_id"] for r in rows} == {radar_id}
    first = rows[0]
    assert first["title"] == "Get Lucky" and first["artist"] == "Daft Punk"
    assert first["album"] == "Random Access Memories"
    assert first["ref_duration"] == 369 and first["isrc"] == "USUG11300123"

    followed = _radar_row(app, local_id)
    assert followed["radar_release_date"] == "2013-05-17" and followed["radar_checked_at"]

    assert follows.check_all(app) == {"checked": 1, "new_releases": [], "queued": 0}

    view = follows.radar_view(app)
    assert len(view["releases"]) == 1 and view["last_check_at"]


def test_check_caps_six_releases_per_pass_without_losing_the_rest(app, tmp_path):
    fake, local_id = _setup(app, tmp_path)
    _follow(app, fake, local_id, [_album(1, "Base", "2020-01-01")])
    fake.albums[27] = [_album(1, "Base", "2020-01-01")] + [
        _album(100 + i, f"Sortie {i}", f"2024-01-0{i}") for i in range(1, 9)
    ]
    for i in range(1, 9):
        fake.tracks[100 + i] = [_track(1000 + i, f"Titre {i}", album=f"Sortie {i}")]

    first = follows.check_all(app)
    assert len(first["new_releases"]) == 6 and first["queued"] == 6
    second = follows.check_all(app)
    assert len(second["new_releases"]) == 2 and second["queued"] == 2
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM radar_releases").fetchone()[0] == 8


def test_check_caps_twelve_tracks_per_release(app, tmp_path):
    fake, local_id = _setup(app, tmp_path)
    _follow(app, fake, local_id, [_album(1, "Base", "2020-01-01")])
    fake.albums[27] = [_album(1, "Base", "2020-01-01"), _album(50, "Gros album", "2024-02-02", nb_tracks=15)]
    fake.tracks[50] = [_track(500 + i, f"Piste {i}", album="Gros album") for i in range(15)]

    result = follows.check_all(app)
    assert result["queued"] == 12
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM downloads").fetchone()[0] == 12
        stored = conn.execute("SELECT track_count FROM radar_releases WHERE deezer_album_id = 50").fetchone()[0]
    assert stored == 15


def test_check_never_queues_the_same_album_twice(app, tmp_path):
    fake, local_id = _setup(app, tmp_path)
    _follow(app, fake, local_id, [_album(1, "Discovery", "2001-03-12")])
    fake.albums[27] = [
        _album(1, "Discovery", "2001-03-12"),
        _album(2, "Random Access Memories", "2013-05-17", nb_tracks=2),
    ]
    fake.tracks[2] = [_track(30, "Get Lucky"), _track(31, "Instant Crush")]
    assert follows.check_all(app)["queued"] == 2

    with app.db() as conn:
        conn.execute("UPDATE artists SET radar_release_date = '2001-03-12'")

    again = follows.check_all(app)
    assert again == {"checked": 1, "new_releases": [], "queued": 0}
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM downloads").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM radar_releases").fetchone()[0] == 1


def test_start_check_reports_the_radar_job(app, tmp_path):
    fake, local_id = _setup(app, tmp_path)
    _follow(app, fake, local_id, [_album(1, "Base", "2020-01-01")])
    fake.albums[27] = [_album(1, "Base", "2020-01-01"), _album(2, "Nouveau", "2024-03-03", nb_tracks=1)]
    fake.tracks[2] = [_track(30, "Titre")]

    state = follows.start_check(app)
    assert state["status"] in ("running", "done")
    deadline = time.time() + 5
    while time.time() < deadline:
        job = app.jobs.get("radar")
        if job and job["status"] != "running":
            break
        time.sleep(0.02)
    job = app.jobs.get("radar")
    assert job["status"] == "done" and job["queued"] == 1
    assert follows.start_check(app)["status"] in ("running", "done")


def test_check_all_calls_deezer_without_an_open_database(app, tmp_path):
    fake, local_id = _setup(app, tmp_path, [_album(1, "Base", "2020-01-01")])
    _follow(app, fake, local_id, [_album(1, "Base", "2020-01-01")])
    fake.albums[27] = [_album(1, "Base", "2020-01-01"), _album(2, "Nouveau", "2024-03-03", nb_tracks=1)]
    fake.tracks[2] = [_track(30, "Titre")]

    active = {"count": 0}
    real_db = app.db

    @contextmanager
    def tracked_db():
        with real_db() as conn:
            active["count"] += 1
            try:
                yield conn
            finally:
                active["count"] -= 1

    class StrictFake:
        def artist_albums(self, deezer_id: int, limit: int = 100, max_albums: int | None = None) -> list[dict]:
            assert active["count"] == 0, "a SQLite connection is open during artist_albums"
            return fake.artist_albums(deezer_id, limit, max_albums=max_albums)

        def album_tracks(self, album_id: int) -> list[dict]:
            assert active["count"] == 0, "a SQLite connection is open during album_tracks"
            return fake.album_tracks(album_id)

    app.db = tracked_db
    app.deezer = StrictFake()
    assert follows.check_all(app)["queued"] == 1


# ---------------------------------------------------------------- retention

def test_retention_deletes_only_old_unliked_radar_tracks(app):
    music = app.music_dir()

    def radar_track(name: str, days: float, *, liked: bool = False, liked_at: float | None = None,
                    source: str = "radar") -> tuple[int, object]:
        path = music / f"{name}.m4a"
        path.write_bytes(b"fake audio")
        track_id = add_track(app, path, name, "Artiste Radar", source=source, added_at=_iso_days_ago(days))
        if liked or liked_at is not None:
            with app.db() as conn:
                conn.execute("UPDATE tracks SET liked = ?, liked_at = ? WHERE id = ?",
                             (1 if liked else 0, _iso_days_ago(liked_at) if liked_at is not None else None, track_id))
        return track_id, path

    old_id, old_path = radar_track("vieux", 31)
    liked_id, liked_path = radar_track("aime", 40, liked=True, liked_at=40)
    unliked_id, unliked_path = radar_track("aime puis retire", 40, liked=False, liked_at=10)
    imported_id, imported_path = radar_track("importe", 90, source="import")

    result = follows.apply_retention(app)
    assert result == {"deleted": 1, "kept_liked": 1, "trash_deleted": 0}
    with app.db() as conn:
        remaining = {row[0] for row in conn.execute("SELECT id FROM tracks").fetchall()}
    assert old_id not in remaining
    assert {liked_id, unliked_id, imported_id} <= remaining
    assert not old_path.exists()
    assert liked_path.exists() and unliked_path.exists() and imported_path.exists()


def test_retention_respects_the_radar_days_setting(app):
    path = app.music_dir() / "dix.m4a"
    path.write_bytes(b"fake audio")
    add_track(app, path, "Dix jours", "Artiste Radar", source="radar", added_at=_iso_days_ago(10))

    assert follows.apply_retention(app) == {"deleted": 0, "kept_liked": 0, "trash_deleted": 0}
    with app.db() as conn:
        db.set_setting(conn, "radar_days", 7)
    assert follows.apply_retention(app)["deleted"] == 1
    assert not path.exists()


def test_retention_covers_every_passing_listen(app):
    """Le délai vaut pour toute écoute de passage, pas seulement pour le radar."""
    music = app.music_dir()

    def passing(name: str, days: float, *, source: str = "search", liked: bool = False,
                liked_at: float | None = None, played_at: float | None = None,
                album: str | None = None) -> tuple[int, Path]:
        path = music / f"{name}.m4a"
        path.write_bytes(b"fake audio")
        track_id = add_track(app, path, name, "Passage", album, source=source,
                             added_at=_iso_days_ago(days))
        with app.db() as conn:
            conn.execute("UPDATE tracks SET liked = ?, liked_at = ?, last_played_at = ? WHERE id = ?",
                         (1 if liked else 0,
                          _iso_days_ago(liked_at) if liked_at is not None else None,
                          _iso_days_ago(played_at) if played_at is not None else None,
                          track_id))
        return track_id, path

    old_id, old_path = passing("vieux passage", 31)
    liked_id, liked_path = passing("aime", 31, liked=True, liked_at=31)
    imported_id, imported_path = passing("importe", 60, source="import")
    played_id, played_path = passing("ecoute hier", 60, played_at=1)
    queued_id, queued_path = passing("dans une playlist", 45)
    in_album_id, in_album_path = passing("dans un album aime", 45, album="Disque")
    with app.db() as conn:
        pid = playlists.create(conn, "À garder")
        playlists.add_tracks(conn, pid, [queued_id])
        # Un titre non aimé d'un album aimé n'est pas une écoute de passage : il reste.
        album_id = conn.execute("SELECT album_id FROM tracks WHERE id = ?", (in_album_id,)).fetchone()[0]
        conn.execute("UPDATE albums SET liked = 1 WHERE id = ?", (album_id,))

    result = follows.apply_retention(app)
    assert result == {"deleted": 1, "kept_liked": 0, "trash_deleted": 0}
    with app.db() as conn:
        remaining = {row[0] for row in conn.execute("SELECT id FROM tracks").fetchall()}
    assert remaining == {liked_id, imported_id, played_id, queued_id, in_album_id}
    assert old_id not in remaining
    assert not old_path.exists()
    assert liked_path.exists() and imported_path.exists()
    assert played_path.exists() and queued_path.exists()


def test_retention_spares_a_liked_radar_track_and_counts_it(app):
    music = app.music_dir()
    path = music / "radar aime.m4a"
    path.write_bytes(b"fake audio")
    track_id = add_track(app, path, "Radar aimé", "Artiste Radar", source="radar", added_at=_iso_days_ago(40))
    with app.db() as conn:
        conn.execute("UPDATE tracks SET liked = 1, liked_at = ? WHERE id = ?", (_iso_days_ago(40), track_id))

    assert follows.apply_retention(app) == {"deleted": 0, "kept_liked": 1, "trash_deleted": 0}
    assert path.exists()


def test_radar_view_days_left(app):
    music = app.music_dir()
    ids = []
    for name, days in (("dix", 10), ("vieux", 31)):
        path = music / f"{name}.m4a"
        path.write_bytes(b"fake audio")
        ids.append(add_track(app, path, name, "Artiste Radar", source="radar", added_at=_iso_days_ago(days)))
    path = music / "aime.m4a"
    path.write_bytes(b"fake audio")
    liked = add_track(app, path, "aime", "Artiste Radar", source="radar", added_at=_iso_days_ago(40))
    with app.db() as conn:
        conn.execute("UPDATE tracks SET liked = 1, liked_at = ? WHERE id = ?", (_iso_days_ago(40), liked))
        radar_id = db.radar_playlist_id(conn)
        playlists.add_tracks(conn, radar_id, ids + [liked], internal=True)

    view = follows.radar_view(app)
    assert view["playlist_id"] == radar_id and view["retention_days"] == 30
    assert [t["id"] for t in view["tracks"]] == ids + [liked]
    assert [t["days_left"] for t in view["tracks"]] == [20, -1, None]
    assert view["job"] is None and view["releases"] == []


def test_radar_days_left_follows_the_retention_rule(app, moved_to_trash):
    """Audit du 9 décembre, constat 10 : le délai du Radar lit la règle de la rétention. Un titre écouté
    hier repart pour trente jours ; un titre rangé dans une playlist à soi ou dans un album aimé n'a
    pas de délai (la rétention ne le prendra pas) ; un titre à 0 jour est bien celui qu'elle efface."""
    music = app.music_dir()

    def radar_track(name, album=None):
        path = music / f"{name}.m4a"
        path.write_bytes(b"fake audio")
        return add_track(app, path, name, "Artiste Radar", album, source="radar", liked=0,
                         added_at=_iso_days_ago(40), managed=1)

    heard = radar_track("ecoute hier")
    in_playlist = radar_track("dans une playlist")
    in_album = radar_track("album aime", album="Album aimé")
    expired = radar_track("oublie")
    with app.db() as conn:
        conn.execute("UPDATE tracks SET last_played_at = ?, play_count = 1 WHERE id = ?",
                     (_iso_days_ago(1.2), heard))
        conn.execute("UPDATE albums SET liked = 1, liked_at = ? WHERE title = 'Album aimé'", (_iso_days_ago(40),))
        mine = playlists.create(conn, "La mienne")
        playlists.add_tracks(conn, mine, [in_playlist])
        playlists.add_tracks(conn, db.radar_playlist_id(conn), [heard, in_playlist, in_album, expired],
                             internal=True)

    days = {t["id"]: t["days_left"] for t in follows.radar_view(app)["tracks"]}
    assert days == {heard: 29, in_playlist: None, in_album: None, expired: -10}

    assert follows.apply_retention(app)["deleted"] == 1
    with app.db() as conn:
        left = {r[0] for r in conn.execute("SELECT id FROM tracks").fetchall()}
    assert left == {heard, in_playlist, in_album}


# ---------------------------------------------------------------- discography

def test_discography_marks_albums_in_the_library(app, tmp_path):
    fake, local_id = _setup(app, tmp_path)
    add_track(app, tmp_path / "discovery.m4a", "One More Time", "Daft Punk", "Discovery")
    fake.albums[27] = [
        _album(1, "Discovery", "2001-03-12", nb_tracks=14),
        _album(2, "Homework", "1997-01-20", nb_tracks=16),
    ]

    result = follows.discography(app, local_id)
    assert result["artist_id"] == local_id and result["deezer_id"] == 27
    discovery, homework = result["items"]
    assert discovery["in_library"] is True and discovery["album_id"] is not None
    assert discovery["cover"].startswith("/api/image?u=")
    assert discovery["year"] == 2001 and discovery["release_date"] == "2001-03-12"
    assert homework["in_library"] is False and homework["album_id"] is None


def test_the_radar_reads_one_page_while_the_discography_reads_them_all(app, tmp_path):
    """Le Radar cherche des sorties récentes : une page suffit, dix par artiste et par jour non."""
    fake, local_id = _setup(app, tmp_path)
    _follow(app, fake, local_id, [_album(1, "Discovery", "2001-03-12")])
    fake.album_ceilings.clear()

    follows.check_all(app)
    assert fake.album_ceilings == [follows.RADAR_ALBUMS]

    fake.album_ceilings.clear()
    follows.discography(app, local_id)
    assert fake.album_ceilings == [None]


def test_discography_without_deezer_artist(app, tmp_path):
    local_id = _local_artist(app, tmp_path, name="Inconnu")
    app.deezer = FakeDeezer()
    assert follows.discography(app, local_id) == {"artist_id": local_id, "deezer_id": None, "items": []}


def test_discography_unknown_local_artist_is_404(app):
    with pytest.raises(HttpError) as info:
        follows.discography(app, 999999)
    assert info.value.status == 404 and info.value.code == "artist_not_found"


# ---------------------------------------------------------------- routes

def _wait_radar_job(app, timeout: float = 5.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = app.jobs.get("radar")
        if job and job.get("status") != "running":
            return job
        time.sleep(0.02)
    raise AssertionError("radar job did not finish")


def test_artist_like_and_radar_routes(app, client, tmp_path):
    fake, local_id = _setup(app, tmp_path, [_album(1, "Discovery", "2001-03-12", nb_tracks=14)])

    status, body = client.post(f"/api/artists/{local_id}/like", {})
    assert status == 422 and body["error"]["code"] == "liked_invalid"
    status, body = client.post("/api/artists/999999/like", {"liked": True})
    assert status == 404 and body["error"]["code"] == "artist_not_found"

    status, body = client.get("/api/radar")
    assert status == 200 and body["artists"] == []

    status, body = client.post(f"/api/artists/{local_id}/like", {"liked": True})
    assert status == 200 and body["artist"]["liked"] is True and body["artist"]["deezer_id"] == 27
    status, body = client.get(f"/api/artists/{local_id}")
    assert body["artist"]["liked"] is True and "follow" not in body

    status, body = client.get("/api/radar")
    assert status == 200 and body["retention_days"] == 30 and body["tracks"] == []
    assert [a["id"] for a in body["artists"]] == [local_id]
    assert body["artists"][0]["last_release_date"] == "2001-03-12"

    fake.albums[27].append(_album(2, "Random Access Memories", "2013-05-17", nb_tracks=2))
    fake.tracks[2] = [_track(30, "Get Lucky", album="Random Access Memories"),
                      _track(31, "Instant Crush", album="Random Access Memories")]

    status, body = client.post("/api/radar/check")
    assert status == 200 and body["job"]["status"] in ("running", "done")
    job = _wait_radar_job(app)
    assert job["status"] == "done" and job["queued"] == 2

    status, body = client.get("/api/radar")
    assert status == 200 and len(body["releases"]) == 1 and body["tracks"] == []

    status, body = client.post("/api/radar/retention")
    assert status == 200 and body == {"deleted": 0, "kept_liked": 0, "trash_deleted": 0}

    status, body = client.get(f"/api/artists/{local_id}/discography")
    assert status == 200 and [item["title"] for item in body["items"]] == ["Discovery", "Random Access Memories"]

    status, body = client.get("/api/artists/999999/discography")
    assert status == 404 and body["error"]["code"] == "artist_not_found"

    status, body = client.post(f"/api/artists/{local_id}/like", {"liked": False})
    assert status == 200 and body["artist"]["liked"] is False
    status, body = client.get("/api/radar")
    assert body["artists"] == [] and body["releases"] == []
    for route in ("/api/follows", "/api/follows/1"):
        status, _ = client.get(route)
        assert status == 404, f"{route} a disparu avec le schéma 16"
