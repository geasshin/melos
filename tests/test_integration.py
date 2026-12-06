"""Integration across lots: album download from the Deezer discography, end to end, without network."""
from __future__ import annotations

import shutil

from conftest import FIXTURES
from melos import downloader


class FakeDeezer:
    def album(self, album_id):
        return {
            "id": album_id, "title": "Courant alternatif", "artist": "Ocelot Club", "release_date": "2025-03-14",
            "cover": "https://cdn-images.dzcdn.net/images/cover/abc/1000x1000.jpg",
            "tracks": [
                {"title": "Pixel", "artist": "Ocelot Club", "duration": 3, "isrc": "FRX0000001", "track_position": 2, "disk_number": 1},
                {"title": "Haute fréquence", "artist": "Ocelot Club", "duration": 3, "isrc": "FRX0000002", "track_position": 1, "disk_number": 1},
            ],
        }


def test_album_download_keeps_track_order_and_year(app, client, monkeypatch):
    app.deezer = FakeDeezer()
    resolved = {}

    def fake_resolve(app_, title, artist, album, duration, isrc):
        resolved[title] = isrc
        return {"best": {"video_id": f"vid-{isrc}", "thumbnail_raw": "https://i.ytimg.com/vi/x/hqdefault.jpg"},
                "needs_choice": False, "candidates": []}

    def fake_audio(app_, video_id, target_stem, progress):
        target = target_stem + ".m4a"
        shutil.copy(FIXTURES / "tone-a.m4a", target)
        return target

    monkeypatch.setattr("melos.search.resolve_track", fake_resolve)
    monkeypatch.setattr("melos.downloader.download_audio", fake_audio)
    monkeypatch.setattr("melos.covers.save_remote_cover", lambda covers_dir, url: (None, None))

    status, body = client.post("/api/albums/download", {"deezer_album_id": 42})
    assert status == 200 and body["queued"] == 2
    for job_id in body["download_ids"]:
        downloader.process(app, job_id)

    status, albums = client.get("/api/albums")
    album = [a for a in albums["items"] if a["title"] == "Courant alternatif"][0]
    assert album["year"] == 2025
    status, detail = client.get(f"/api/albums/{album['id']}")
    assert [t["title"] for t in detail["tracks"]] == ["Haute fréquence", "Pixel"]
    assert [t["track_no"] for t in detail["tracks"]] == [1, 2]
    names = sorted(p.name for p in (app.music_dir() / "Ocelot Club" / "Courant alternatif").iterdir())
    assert names == ["01 - Haute fréquence.m4a", "02 - Pixel.m4a"]
    with app.db() as conn:
        thumbs = {r[0] for r in conn.execute("SELECT thumbnail FROM downloads").fetchall()}
    assert thumbs == {"https://cdn-images.dzcdn.net/images/cover/abc/1000x1000.jpg"}  # one cover for the album


def test_home_aggregate(app, client, tmp_path):
    from conftest import add_track
    f = tmp_path / "a.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", f)
    tid = add_track(app, f, "Aube", "Les Fixtures", "Premier Disque")
    client.post("/api/plays", {"track_id": tid, "seconds": 40})
    status, home = client.get("/api/home")
    assert status == 200
    assert home["track_count"] == 1
    assert [t["id"] for t in home["recent"]] == [tid]
    assert home["radar"]["count"] == 0 and home["downloads"] == {"active": 0, "choice": 0}
