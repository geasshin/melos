"""La pochette d’une playlist est la mosaïque de ses quatre premiers albums **ajoutés** (G7, décision du
9 décembre 2026) : l’ordre d’entrée fait foi, pas la position, qui bouge quand on réordonne au glisser (H4)."""
from pathlib import Path

from conftest import add_track

from melos import playlists


def _track(app, tmp_path: Path, n: int, album: str, cover: str) -> int:
    path = tmp_path / f"t{n}.m4a"
    path.write_bytes(b"\0")
    return add_track(app, path, f"Titre {n}", "Groupe", album, cover=cover)


def _covers(client, pid: int) -> list[str]:
    status, body = client.get(f"/api/playlists/{pid}")
    assert status == 200
    return [c.rsplit("/", 1)[-1] for c in body["playlist"]["covers"]]


def _added(app, pid: int, track_id: int, when: str) -> None:
    with app.db() as conn:
        conn.execute("UPDATE playlist_tracks SET added_at = ? WHERE playlist_id = ? AND track_id = ?",
                     (when, pid, track_id))


def test_the_mosaic_follows_the_order_albums_entered_the_playlist(app, client, tmp_path):
    ids = [_track(app, tmp_path, i, f"Album {i}", f"c{i}.jpg") for i in range(5)]
    with app.db() as conn:
        pid = playlists.create(conn, "Essai", ids)
    for i, tid in enumerate(ids):
        _added(app, pid, tid, f"2026-12-0{i + 1}T10:00:00Z")

    assert _covers(client, pid) == ["c0.jpg", "c1.jpg", "c2.jpg", "c3.jpg"]


def test_reordering_the_playlist_does_not_reshuffle_its_mosaic(app, client, tmp_path):
    ids = [_track(app, tmp_path, i, f"Album {i}", f"c{i}.jpg") for i in range(5)]
    with app.db() as conn:
        pid = playlists.create(conn, "Essai", ids)
    for i, tid in enumerate(ids):
        _added(app, pid, tid, f"2026-12-0{i + 1}T10:00:00Z")

    # Le dernier ajouté passe en tête, comme au glisser : la mosaïque ne bouge pas.
    status, _ = client.put(f"/api/playlists/{pid}/order", {"track_ids": [ids[4], *ids[:4]]})
    assert status == 200

    assert _covers(client, pid) == ["c0.jpg", "c1.jpg", "c2.jpg", "c3.jpg"]


def test_an_album_counts_from_its_first_track_added_and_shows_once(app, client, tmp_path):
    a1 = _track(app, tmp_path, 1, "Album A", "a.jpg")
    b1 = _track(app, tmp_path, 2, "Album B", "b.jpg")
    a2 = _track(app, tmp_path, 3, "Album A", "a.jpg")
    with app.db() as conn:
        pid = playlists.create(conn, "Essai", [b1, a1, a2])
    _added(app, pid, a1, "2026-12-01T10:00:00Z")
    _added(app, pid, b1, "2026-12-02T10:00:00Z")
    _added(app, pid, a2, "2026-12-03T10:00:00Z")

    assert _covers(client, pid) == ["a.jpg", "b.jpg"]


def test_tracks_added_together_keep_their_playlist_order(app, client, tmp_path):
    ids = [_track(app, tmp_path, i, f"Album {i}", f"c{i}.jpg") for i in range(3)]
    with app.db() as conn:
        pid = playlists.create(conn, "Essai", ids)

    assert _covers(client, pid) == ["c0.jpg", "c1.jpg", "c2.jpg"]
