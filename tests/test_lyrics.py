"""Lyrics on demand: LRCLIB matching, cache, negative cache, LRC parsing, route (no network)."""
from __future__ import annotations

import json

import pytest

from conftest import add_track
from melos import __version__, lyrics


class FakeClient:
    """Stands in for LrclibClient: counts calls and replays canned rows."""

    def __init__(self, rows=(), status: int = 200, reply=None):
        self.rows = list(rows)
        self.status = status
        self.reply = reply
        self.calls: list[tuple[str, dict]] = []

    def get_json(self, path: str, params: dict | None = None):
        params = dict(params or {})
        self.calls.append((path, params))
        if self.reply is not None:
            return self.reply(path, params)
        return self.status, self.rows


def lrclib_row(**overrides) -> dict:
    row = {
        "id": 11,
        "trackName": "Aube",
        "artistName": "Les Fixtures",
        "albumName": "Premier Disque",
        "duration": 214,
        "instrumental": False,
        "plainLyrics": "Première ligne\nDeuxième ligne",
        "syncedLyrics": "[00:12.50]Première ligne\n[00:17.00]Deuxième ligne",
    }
    row.update(overrides)
    return row


@pytest.fixture
def track() -> dict:
    return {"id": 7, "title": "Aube", "artist": "Les Fixtures", "artist_credit": None,
            "album": "Premier Disque", "duration": 214.0}


def add_sample_track(app, tmp_path, **extra) -> int:
    fields = {"duration": 214.0}
    fields.update(extra)
    return add_track(app, tmp_path / "Aube.m4a", "Aube", "Les Fixtures", "Premier Disque", **fields)


# ---------------------------------------------------------------- cache

def test_cache_avoids_the_network_on_the_second_call(app, track):
    first_client = FakeClient([lrclib_row()])
    first = lyrics.fetch(app, track, client=first_client, now=1_000.0)
    assert first["status"] == "found"
    assert first["cached"] is False
    assert first["synced"] == [{"time": 12.5, "text": "Première ligne"},
                               {"time": 17.0, "text": "Deuxième ligne"}]
    assert first["plain"].startswith("Première ligne")
    assert len(first_client.calls) == 1
    assert first_client.calls[0][0] == "/api/search"
    assert first_client.calls[0][1]["track_name"] == "Aube"
    assert first_client.calls[0][1]["artist_name"] == "Les Fixtures"
    assert first_client.calls[0][1]["album_name"] == "Premier Disque"
    assert first_client.calls[0][1]["duration"] == 214

    second_client = FakeClient([])
    second = lyrics.fetch(app, track, client=second_client, now=1_001.0)
    assert second["status"] == "found"
    assert second["cached"] is True
    assert second["synced"] == first["synced"]
    assert second_client.calls == []  # zero network calls: the cache answered

    path = app.config.data_dir / "lyrics" / "7.json"
    assert path.is_file()
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["version"] == lyrics.CACHE_VERSION
    assert stored["status"] == "found" and stored["track_id"] == 7
    assert "expires_at" not in stored


def test_negative_cache_holds_for_seven_days(app, track):
    client = FakeClient([])
    start = 1_000.0
    first = lyrics.fetch(app, track, client=client, now=start)
    assert first["status"] == "missing"
    assert first["cached"] is False
    assert len(client.calls) == 1

    within = lyrics.fetch(app, track, client=client, now=start + lyrics.NEGATIVE_TTL - 1)
    assert within["status"] == "missing" and within["cached"] is True
    assert len(client.calls) == 1

    expired = lyrics.fetch(app, track, client=client, now=start + lyrics.NEGATIVE_TTL + 1)
    assert expired["status"] == "missing" and expired["cached"] is False
    assert len(client.calls) == 2


def test_network_failures_are_not_cached(app, track):
    client = FakeClient(status=503)
    first = lyrics.fetch(app, track, client=client, now=1_000.0)
    assert first["status"] == "unavailable" and first["reason"] == "network"
    second = lyrics.fetch(app, track, client=client, now=1_001.0)
    assert second["status"] == "unavailable"
    assert len(client.calls) == 2
    assert not (app.config.data_dir / "lyrics" / "7.json").exists()


def test_rate_limit_is_reported_and_not_cached(app, track):
    client = FakeClient(status=429)
    entry = lyrics.fetch(app, track, client=client, now=1_000.0)
    assert entry["status"] == "unavailable" and entry["reason"] == "rate_limited"
    lyrics.fetch(app, track, client=client, now=1_001.0)
    assert len(client.calls) == 2


def test_offline_without_a_client_does_not_touch_the_cache(app, track):
    assert app.config.network is False
    entry = lyrics.fetch(app, track)
    assert entry["status"] == "unavailable" and entry["reason"] == "offline"
    assert not (app.config.data_dir / "lyrics" / "7.json").exists()


def test_search_retries_without_duration_when_the_parameter_is_rejected(app, track):
    seen: list[dict] = []

    def reply(path, params):
        seen.append(dict(params))
        return (400, None) if "duration" in params else (200, [lrclib_row()])

    entry = lyrics.fetch(app, track, client=FakeClient(reply=reply), now=1_000.0)
    assert entry["status"] == "found"
    assert "duration" in seen[0]
    assert "duration" not in seen[1]
    assert len(seen) == 2


def test_audio_file_is_never_touched(app, audio_dir):
    path = audio_dir / "Les Fixtures" / "Premier Disque" / "01 Aube.m4a"
    track_id = add_track(app, path, "Aube", "Les Fixtures", "Premier Disque", duration=3.0)
    before = (path.read_bytes(), path.stat().st_mtime_ns)
    entry = lyrics.fetch(app, {"id": track_id, "title": "Aube", "artist": "Les Fixtures",
                               "album": "Premier Disque", "duration": 3.0},
                         client=FakeClient([lrclib_row(duration=3)]), now=1_000.0)
    assert entry["status"] == "found"
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before


# ---------------------------------------------------------------- LRC

def test_malformed_lrc_never_raises():
    assert lyrics.parse_lrc(None) == []
    assert lyrics.parse_lrc("") == []
    assert lyrics.parse_lrc(12345) == []

    text = ("\ufeff[ti:Aube]\n[ar:Les Fixtures]\n[oops]\n[99:99]hors limites\n"
            "[00:07.00]valide\n[00:03.500]intro <00:04.000>mot\ninconnu\n[00:07.00]valide\n")
    lines = lyrics.parse_lrc(text)
    assert [line["text"] for line in lines] == ["intro mot", "valide"]
    assert [line["time"] for line in lines] == [3.5, 7.0]


def test_lrc_offset_and_multiple_timestamps():
    text = "[offset:500]\n[00:10.00]Après\n[00:20.00][00:30.00]Refrain"
    assert lyrics.parse_lrc(text) == [
        {"time": 10.5, "text": "Après"},
        {"time": 20.5, "text": "Refrain"},
        {"time": 30.5, "text": "Refrain"},
    ]
    clamped = lyrics.parse_lrc("[offset:-2000]\n[00:01.00]Début")
    assert clamped == [{"time": 0.0, "text": "Début"}]


def test_fetch_survives_an_unparseable_synced_blob(app, track):
    entry = lyrics.fetch(app, track, client=FakeClient([lrclib_row(syncedLyrics="pas du LRC du tout",
                                                                  plainLyrics=None)]),
                         now=1_000.0)
    assert entry["status"] == "found"
    assert entry["synced"] == []
    assert entry["plain"] is None


# ---------------------------------------------------------------- matching

def test_best_match_ignores_wrong_title_artist_and_duration():
    track = {"title": "Aube", "artist": "Les Fixtures", "duration": 214.0}
    rows = [
        lrclib_row(id=1, artistName="Autre Groupe"),
        lrclib_row(id=2, duration=300),
        lrclib_row(id=3, duration=216, syncedLyrics=None),
        lrclib_row(id=4, duration=218),
        lrclib_row(id=5, trackName="Brume"),
        lrclib_row(id=6, instrumental=True),
        lrclib_row(id=7, syncedLyrics=None),
        lrclib_row(id=8, artistName="Les Fixtures Tribute Band", duration=214),
    ]
    chosen = lyrics.best_match(rows, track)
    assert chosen is not None
    assert chosen["id"] == 4  # right artist, within ±5 s, synced beats plain at 214
    assert chosen["duration"] == 218


def test_best_match_falls_back_to_plain_lyrics():
    track = {"title": "Aube", "artist": "Les Fixtures", "duration": 214.0}
    chosen = lyrics.best_match([lrclib_row(id=3, duration=216, syncedLyrics=None)], track)
    assert chosen is not None and chosen["id"] == 3


def test_best_match_without_duration_accepts_a_close_title():
    track = {"title": "Aube", "artist": "Les Fixtures"}
    chosen = lyrics.best_match([lrclib_row(id=9)], track)
    assert chosen is not None and chosen["id"] == 9


def test_user_agent_identifies_melos():
    assert lyrics.USER_AGENT == f"Melos/{__version__} (https://github.com/geasshin/melos)"


# ---------------------------------------------------------------- route

def test_route_serves_lyrics_and_then_the_cache(app, client, tmp_path):
    track_id = add_sample_track(app, tmp_path)
    fake = FakeClient([lrclib_row()])
    app.lyrics_client = fake

    status, body = client.get(f"/api/tracks/{track_id}/lyrics")
    assert status == 200
    assert body["track_id"] == track_id
    assert body["synced"][0] == {"time": 12.5, "text": "Première ligne"}
    assert body["plain"].startswith("Première ligne")
    assert body["instrumental"] is False
    assert body["source"]["title"] == "Aube"
    assert body["cached"] is False
    assert len(fake.calls) == 1

    status, body = client.get(f"/api/tracks/{track_id}/lyrics")
    assert status == 200 and body["cached"] is True
    assert len(fake.calls) == 1


def test_route_track_without_lyrics_is_404_in_french(app, client, tmp_path):
    track_id = add_sample_track(app, tmp_path)
    fake = FakeClient([])
    app.lyrics_client = fake

    status, body = client.get(f"/api/tracks/{track_id}/lyrics")
    assert status == 404
    assert body["error"]["code"] == "lyrics_not_found"
    assert body["error"]["message"] == "Aucune parole trouvée pour ce morceau."

    status, body = client.get(f"/api/tracks/{track_id}/lyrics")
    assert status == 404
    assert len(fake.calls) == 1  # negative cache answered the second request


def test_route_unknown_track_is_404_in_french(client):
    status, body = client.get("/api/tracks/9999/lyrics")
    assert status == 404
    assert body["error"]["code"] == "track_not_found"
    assert body["error"]["message"] == "Morceau introuvable."


def test_route_offline_is_503_in_french(app, client, tmp_path):
    track_id = add_sample_track(app, tmp_path)
    status, body = client.get(f"/api/tracks/{track_id}/lyrics")
    assert status == 503
    assert body["error"]["code"] == "offline"
    assert "réseau est désactivé" in body["error"]["message"]


def test_route_upstream_failure_is_502_in_french(app, client, tmp_path):
    track_id = add_sample_track(app, tmp_path)
    app.lyrics_client = FakeClient(status=500)
    status, body = client.get(f"/api/tracks/{track_id}/lyrics")
    assert status == 502
    assert body["error"]["code"] == "lyrics_unavailable"
    assert body["error"]["message"] == "Les paroles n’ont pas pu être récupérées."
