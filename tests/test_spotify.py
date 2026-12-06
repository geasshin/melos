"""Spotify import: links, embed page, Web API, CSV exports, routes. No network: _http is faked."""
from __future__ import annotations

import base64
import json
import urllib.error
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

from melos import db, spotify
from melos.http import HttpError

from conftest import add_track

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "spotify"
PLAYLIST_ID = "37i9dQZF1DXcBWIGoYBM5M"


def _fixture(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def _next_data_page(payload: dict) -> bytes:
    return ('<script id="__NEXT_DATA__" type="application/json">'
            + json.dumps(payload)
            + "</script>").encode()


def _error(call, status: int, code: str) -> HttpError:
    with pytest.raises(HttpError) as caught:
        call()
    assert caught.value.status == status
    assert caught.value.code == code
    return caught.value


def _set_credentials(app, client_id: str = "ident", secret: str = "secret") -> None:
    with app.db() as conn:
        db.set_setting(conn, "spotify_client_id", client_id)
        db.set_setting(conn, "spotify_client_secret", secret)


# ---------------------------------------------------------------- parse_link

@pytest.mark.parametrize("link,expected", [
    ("https://open.spotify.com/playlist/3cEYpjA9oz9GiPac4AsH4n?si=abcdef123456",
     ("playlist", "3cEYpjA9oz9GiPac4AsH4n")),
    ("https://open.spotify.com/intl-fr/playlist/37i9dQZF1DXcBWIGoYBM5M",
     ("playlist", "37i9dQZF1DXcBWIGoYBM5M")),
    ("https://open.spotify.com/album/1ATL5GLyefJaxhQzSPVrLX", ("album", "1ATL5GLyefJaxhQzSPVrLX")),
    ("spotify:playlist:3cEYpjA9oz9GiPac4AsH4n", ("playlist", "3cEYpjA9oz9GiPac4AsH4n")),
    ("spotify:album:1ATL5GLyefJaxhQzSPVrLX", ("album", "1ATL5GLyefJaxhQzSPVrLX")),
    ("open.spotify.com/playlist/3cEYpjA9oz9GiPac4AsH4n", ("playlist", "3cEYpjA9oz9GiPac4AsH4n")),
    ("https://open.spotify.com/embed/playlist/3cEYpjA9oz9GiPac4AsH4n",
     ("playlist", "3cEYpjA9oz9GiPac4AsH4n")),
])
def test_parse_link_accepts_public_forms(link, expected):
    assert spotify.parse_link(link) == expected


@pytest.mark.parametrize("link", [
    "",
    "pas un lien",
    "https://spotify.link/AbCdEf",
    "https://open.spotify.com/track/4rzfv0JLZfVhOhbSQ8o5jZ",
    "spotify:track:4rzfv0JLZfVhOhbSQ8o5jZ",
    "https://open.spotify.com/playlist/trop-court",
    "https://music.apple.com/fr/playlist/1",
    "https://open.spotify.com/user/aurélien/playlist/3cEYpjA9oz9GiPac4AsH4n",
])
def test_parse_link_rejects_other_links(link):
    err = _error(lambda: spotify.parse_link(link), 422, "invalid_link")
    assert err.message == "Colle le lien complet de la playlist (open.spotify.com/playlist/…)."


# ---------------------------------------------------------------- embed page

def test_embed_playlist_preview(app, monkeypatch):
    app.config.network = True
    monkeypatch.setattr(spotify, "_http", lambda *a, **k: (200, {}, _fixture("embed-playlist.html")))
    preview = spotify.fetch_playlist(app, "https://open.spotify.com/playlist/3cEYpjA9oz9GiPac4AsH4n")
    assert preview["source"] == "embed"
    assert preview["name"] == "Spotify Web API Testing playlist"
    assert preview["owner"] == "JMPerez²"
    assert preview["total"] is None and preview["truncated"] is False and preview["notes"] == []
    assert preview["cover"].startswith("/api/image?u=")
    assert len(preview["items"]) == 5
    first = preview["items"][0]
    assert first["index"] == 1 and first["title"] == "Api" and first["artist"] == "Odiseo"
    assert first["artists"] == ["Odiseo"] and first["duration"] == 376.0
    assert first["uri"] == "spotify:track:4rzfv0JLZfVhOhbSQ8o5jZ"
    assert first["album"] is None and first["isrc"] is None and first["in_library"] is None
    fourth = preview["items"][3]
    assert fourth["artists"] == ["Glenn Horiuchi", "Glenn Horiuchi Trio"]
    assert [item["index"] for item in preview["items"]] == [1, 2, 3, 4, 5]


def test_embed_truncated_at_100(app, monkeypatch):
    app.config.network = True
    monkeypatch.setattr(spotify, "_http", lambda *a, **k: (200, {}, _fixture("embed-100.html")))
    preview = spotify.fetch_playlist(app, "spotify:playlist:0000000000000000000001")
    assert len(preview["items"]) == 100
    assert preview["truncated"] is True
    assert any("100 titres" in note and "CSV" in note for note in preview["notes"])
    assert preview["items"][99]["title"] == "Titre 100"


def test_embed_album_uses_the_same_structure(app, monkeypatch):
    app.config.network = True
    entity = {
        "type": "album", "name": "Un Album", "subtitle": "Un Artiste",
        "coverArt": {"sources": [{"url": "https://i.scdn.co/image/album"}]},
        "trackList": [
            {"uri": "spotify:track:1", "title": "Piste 1", "subtitle": "Un Artiste",
             "duration": 200000},
            {"uri": "spotify:track:2", "title": "Piste 2", "subtitle": "Un Artiste",
             "duration": 210000},
        ],
    }
    html = ('<script id="__NEXT_DATA__" type="application/json">'
            + json.dumps({"props": {"pageProps": {"state": {"data": {"entity": entity}}}}})
            + "</script>").encode()
    monkeypatch.setattr(spotify, "_http", lambda *a, **k: (200, {}, html))
    preview = spotify.fetch_playlist(app, "https://open.spotify.com/album/1ATL5GLyefJaxhQzSPVrLX")
    assert preview["source"] == "embed" and preview["name"] == "Un Album"
    assert preview["owner"] == "Un Artiste" and preview["truncated"] is False
    assert [item["title"] for item in preview["items"]] == ["Piste 1", "Piste 2"]


def test_embed_unexpected_page_is_refused(app, monkeypatch):
    app.config.network = True
    monkeypatch.setattr(spotify, "_http", lambda *a, **k: (200, {}, b"<html>rien</html>"))
    _error(lambda: spotify.fetch_playlist(app, "https://open.spotify.com/playlist/3cEYpjA9oz9GiPac4AsH4n"),
           502, "spotify_error")


def test_embed_404_is_reported(app, monkeypatch):
    app.config.network = True
    monkeypatch.setattr(spotify, "_http", lambda *a, **k: (404, {}, b""))
    err = _error(lambda: spotify.fetch_playlist(app, "https://open.spotify.com/playlist/3cEYpjA9oz9GiPac4AsH4n"),
                 404, "spotify_not_found")
    assert "playlist" in err.message
    assert "privée" in err.message and "Exportify" in err.message


def test_private_playlist_inside_200_page_says_private_or_deleted(app, monkeypatch):
    """Measured: open.spotify.com/embed/playlist/<private id> answers 200 with pageProps.status 404."""
    app.config.network = True
    page = {"props": {"pageProps": {
        "status": 404, "title": "Page not found",
        "description": "We can’t seem to find the page you are looking for."}}}
    monkeypatch.setattr(spotify, "_http", lambda *a, **k: (200, {}, _next_data_page(page)))
    err = _error(lambda: spotify.fetch_playlist(
        app, "https://open.spotify.com/playlist/0yVJPqWDFUbq71AWicfNPM"), 404, "spotify_not_found")
    assert "privée" in err.message and "n’existe plus" in err.message
    assert "Rends-la publique" in err.message and "Exportify" in err.message


@pytest.mark.parametrize("body", [
    b'<html><form action="https://accounts.spotify.com/fr/login/">'
    b'<input id="login-username" name="username"></form></html>',
    ('<script id="__NEXT_DATA__" type="application/json">'
     + json.dumps({"props": {"pageProps": {"status": 401, "title": "Log in"}}})
     + "</script>").encode(),
])
def test_login_wall_is_reported(app, monkeypatch, body):
    app.config.network = True
    monkeypatch.setattr(spotify, "_http", lambda *a, **k: (200, {}, body))
    err = _error(lambda: spotify.fetch_playlist(
        app, "https://open.spotify.com/playlist/3cEYpjA9oz9GiPac4AsH4n"),
        422, "spotify_login_required")
    assert "connexion" in err.message
    assert "Rends-la publique" in err.message and "Exportify" in err.message


def test_empty_playlist_is_reported(app, monkeypatch):
    app.config.network = True
    page = {"props": {"pageProps": {"state": {"data": {"entity": {
        "type": "playlist", "name": "Vide", "subtitle": "Aurélien", "trackList": []}}}}}}
    monkeypatch.setattr(spotify, "_http", lambda *a, **k: (200, {}, _next_data_page(page)))
    err = _error(lambda: spotify.fetch_playlist(
        app, "https://open.spotify.com/playlist/3cEYpjA9oz9GiPac4AsH4n"), 422, "spotify_empty")
    assert "vide" in err.message and "aucun titre" in err.message


def test_http_network_failure_becomes_502(monkeypatch):
    def boom(*args, **kwargs):
        raise urllib.error.URLError("no route to host")

    monkeypatch.setattr(spotify.urllib.request, "urlopen", boom)
    err = _error(lambda: spotify._http("GET", "https://open.spotify.com/embed/playlist/x"),
                 502, "spotify_unreachable")
    assert "réseau" in err.message and "délai" in err.message
    assert "Exportify" in err.message


@pytest.mark.parametrize("failure", [
    urllib.error.URLError("no route to host"),
    TimeoutError("timed out"),
])
def test_network_failure_message_is_actionable(app, monkeypatch, failure):
    app.config.network = True

    def boom(*args, **kwargs):
        raise failure

    monkeypatch.setattr(spotify.urllib.request, "urlopen", boom)
    err = _error(lambda: spotify.fetch_playlist(
        app, "https://open.spotify.com/playlist/3cEYpjA9oz9GiPac4AsH4n"),
        502, "spotify_unreachable")
    assert "réseau" in err.message and "délai" in err.message
    assert "Exportify" in err.message


# ---------------------------------------------------------------- Web API

def _api_track(index: int) -> dict:
    return {"track": {
        "name": f"Morceau {index}",
        "artists": ([{"name": "Artiste A"}, {"name": "Artiste B"}] if index == 0
                    else [{"name": f"Artiste {index}"}]),
        "album": {"name": f"Disque {index // 100 + 1}", "images": []},
        "external_ids": {"isrc": f"FRUM7{index:07d}"},
        "duration_ms": 180000 + index * 1000,
        "uri": f"spotify:track:{index:022d}",
    }}


def _api_fake(calls: list, total: int = 102):
    def fake(method, url, headers=None, data=None, timeout=10):
        calls.append({"method": method, "url": url, "headers": dict(headers or {}), "data": data})
        if url == spotify.TOKEN_URL:
            return 200, {}, b'{"access_token":"jeton","token_type":"Bearer"}'
        if url == f"{spotify.API_BASE}/playlists/{PLAYLIST_ID}":
            return 200, {}, json.dumps({
                "name": "Liste API", "owner": {"display_name": "Aurélien"},
                "images": [{"url": "https://i.scdn.co/image/abcdef"}]}).encode()
        prefix = f"{spotify.API_BASE}/playlists/{PLAYLIST_ID}/tracks?"
        if url.startswith(prefix):
            query = parse_qs(urlsplit(url).query)
            offset, limit = int(query["offset"][0]), int(query["limit"][0])
            items = [_api_track(i) for i in range(offset, min(offset + limit, total))]
            payload = {"items": items, "total": total, "offset": offset, "limit": limit}
            payload["next"] = None if offset + limit >= total else "next"
            return 200, {}, json.dumps(payload).encode()
        raise AssertionError(f"unexpected request: {method} {url}")
    return fake


def test_api_paginates_and_keeps_isrc_and_album(app, monkeypatch):
    app.config.network = True
    _set_credentials(app)
    calls: list = []
    monkeypatch.setattr(spotify, "_http", _api_fake(calls))
    preview = spotify.fetch_playlist(app, f"https://open.spotify.com/playlist/{PLAYLIST_ID}")
    assert preview["source"] == "api" and preview["name"] == "Liste API"
    assert preview["owner"] == "Aurélien" and preview["total"] == 102
    assert preview["truncated"] is False and len(preview["items"]) == 102
    first, last = preview["items"][0], preview["items"][101]
    assert first["title"] == "Morceau 0"
    assert first["artists"] == ["Artiste A", "Artiste B"] and first["artist"] == "Artiste A"
    assert first["album"] == "Disque 1"
    assert first["isrc"] == "FRUM70000000" and first["duration"] == 180.0
    assert last["album"] == "Disque 2" and last["index"] == 102
    assert preview["cover"].startswith("/api/image?u=")

    token_call = calls[0]
    assert token_call["method"] == "POST" and token_call["data"] == b"grant_type=client_credentials"
    expected = base64.b64encode(b"ident:secret").decode()
    assert token_call["headers"]["Authorization"] == f"Basic {expected}"
    track_calls = [c for c in calls if "/tracks?" in c["url"]]
    assert [parse_qs(urlsplit(c["url"]).query)["offset"][0] for c in track_calls] == ["0", "100"]
    assert all(c["headers"]["Authorization"] == "Bearer jeton" for c in track_calls)


def test_api_album_reads_tracks(app, monkeypatch):
    app.config.network = True
    _set_credentials(app)
    album_id = "1ATL5GLyefJaxhQzSPVrLX"

    def fake(method, url, headers=None, data=None, timeout=10):
        if url == spotify.TOKEN_URL:
            return 200, {}, b'{"access_token":"jeton"}'
        if url == f"{spotify.API_BASE}/albums/{album_id}":
            return 200, {}, json.dumps({
                "name": "Album API", "artists": [{"name": "Artiste"}],
                "images": [{"url": "https://i.scdn.co/image/a"}], "total_tracks": 2}).encode()
        if url.startswith(f"{spotify.API_BASE}/albums/{album_id}/tracks?"):
            return 200, {}, json.dumps({"items": [
                {"name": "Piste 1", "artists": [{"name": "Artiste"}],
                 "duration_ms": 200000, "uri": "spotify:track:1"},
                {"name": "Piste 2", "artists": [], "duration_ms": 210000,
                 "uri": "spotify:track:2"},
            ], "total": 2}).encode()
        raise AssertionError(url)

    monkeypatch.setattr(spotify, "_http", fake)
    preview = spotify.fetch_playlist(app, f"https://open.spotify.com/album/{album_id}")
    assert preview["source"] == "api" and preview["name"] == "Album API"
    assert preview["owner"] == "Artiste" and preview["total"] == 2
    assert [item["title"] for item in preview["items"]] == ["Piste 1", "Piste 2"]
    assert preview["items"][0]["album"] == "Album API"
    assert preview["items"][1]["artist"] == "Artiste"  # album artist fallback


def test_api_empty_playlist_is_reported(app, monkeypatch):
    app.config.network = True
    _set_credentials(app)

    def fake(method, url, headers=None, data=None, timeout=10):
        if url == spotify.TOKEN_URL:
            return 200, {}, b'{"access_token":"jeton"}'
        if url == f"{spotify.API_BASE}/playlists/{PLAYLIST_ID}":
            return 200, {}, json.dumps({"name": "Vide", "owner": {"display_name": "Aurélien"},
                                        "images": []}).encode()
        if url.startswith(f"{spotify.API_BASE}/playlists/{PLAYLIST_ID}/tracks?"):
            return 200, {}, json.dumps({"items": [], "total": 0}).encode()
        raise AssertionError(url)

    monkeypatch.setattr(spotify, "_http", fake)
    err = _error(lambda: spotify.fetch_playlist(
        app, f"https://open.spotify.com/playlist/{PLAYLIST_ID}"), 422, "spotify_empty")
    assert "vide" in err.message and "aucun titre" in err.message


def test_api_refusal_falls_back_to_embed(app, monkeypatch):
    app.config.network = True
    _set_credentials(app)
    calls: list = []

    def fake(method, url, headers=None, data=None, timeout=10):
        calls.append(url)
        if url == spotify.TOKEN_URL:
            return 200, {}, b'{"access_token":"jeton"}'
        if url.startswith(spotify.API_BASE):
            return 403, {}, b'{"error":{"status":403}}'
        if url.startswith(spotify.EMBED_BASE):
            return 200, {}, _fixture("embed-playlist.html")
        raise AssertionError(url)

    monkeypatch.setattr(spotify, "_http", fake)
    preview = spotify.fetch_playlist(app, "https://open.spotify.com/playlist/3cEYpjA9oz9GiPac4AsH4n")
    assert preview["source"] == "embed" and len(preview["items"]) == 5
    assert "API Spotify" in preview["notes"][0] and "403" in preview["notes"][0]
    assert any(url.startswith(spotify.EMBED_BASE) for url in calls)


def test_bad_credentials_fall_back_to_embed(app, monkeypatch):
    app.config.network = True
    _set_credentials(app, "faux", "faux")

    def fake(method, url, headers=None, data=None, timeout=10):
        if url == spotify.TOKEN_URL:
            return 400, {}, b'{"error":"invalid_client"}'
        if url.startswith(spotify.EMBED_BASE):
            return 200, {}, _fixture("embed-playlist.html")
        raise AssertionError(url)

    monkeypatch.setattr(spotify, "_http", fake)
    preview = spotify.fetch_playlist(app, "spotify:playlist:3cEYpjA9oz9GiPac4AsH4n")
    assert preview["source"] == "embed"
    assert "HTTP 400" in preview["notes"][0]


def test_offline_refuses_without_network(app):
    app.config.network = False
    _error(lambda: spotify.fetch_playlist(app, "https://open.spotify.com/playlist/3cEYpjA9oz9GiPac4AsH4n"),
           503, "offline")


# ---------------------------------------------------------------- library match

def test_in_library_matches_isrc_and_title_artist(app, tmp_path):
    first = tmp_path / "premier.m4a"
    second = tmp_path / "second.m4a"
    first.write_bytes(b"a")
    second.write_bytes(b"b")
    by_isrc = add_track(app, first, "Nom différent", "Autre artiste", isrc="FRUM71500001")
    by_name = add_track(app, second, "Aube", "Les Fixtures")
    csv_text = (
        "Track Name,Artist Name(s),ISRC\n"
        "Api,Odiseo,FRUM71500001\n"
        "Aube,Les Fixtures,\n"
        "Inconnu,Personne,FRUM79999999\n"
    )
    preview = spotify.parse_csv(app, csv_text)
    assert [item["in_library"] for item in preview["items"]] == [by_isrc, by_name, None]


# ---------------------------------------------------------------- CSV

def test_csv_exportify(app):
    preview = spotify.parse_csv(app, (FIXTURES / "exportify.csv").read_text(encoding="utf-8"))
    assert preview["source"] == "csv" and preview["name"] is None
    assert preview["owner"] is None and preview["cover"] is None
    assert preview["total"] == 3 and preview["truncated"] is False
    first = preview["items"][0]
    assert first["title"] == "Api" and first["artist"] == "Odiseo"
    assert first["album"] == "Le Premier" and first["duration"] == 376.0
    assert first["isrc"] == "FRUM71500001" and first["uri"] == "spotify:track:4rzfv0JLZfVhOhbSQ8o5jZ"
    assert preview["items"][2]["artists"] == ["Glenn Horiuchi", "Glenn Horiuchi Trio"]


def test_csv_semicolon_and_bom(app):
    text = (FIXTURES / "tunemymusic.csv").read_text(encoding="utf-8")
    assert text.startswith("\ufeff")
    preview = spotify.parse_csv(app, text)
    assert preview["name"] == "Mes Raretés" and preview["total"] == 3
    assert preview["items"][0]["title"] == "Api"
    assert preview["items"][1]["artist"] == "Marek Vlasta"
    assert preview["items"][0]["duration"] is None


def test_csv_name_argument_wins(app):
    text = (FIXTURES / "exportify.csv").read_text(encoding="utf-8")
    assert spotify.parse_csv(app, text, "Mon nom")["name"] == "Mon nom"


@pytest.mark.parametrize("text,missing,needle", [
    ("Artist Name(s)\nOdiseo\n", "titre (Track Name)", "titre (Track Name)"),
    ("Track Name\nApi\n", "artiste (Artist Name(s))", "artiste (Artist Name(s))"),
    ("Foo,Bar\n1,2\n", "titre (Track Name)", "artiste (Artist Name(s))"),
])
def test_csv_missing_columns_are_named(app, text, missing, needle):
    err = _error(lambda: spotify.parse_csv(app, text), 422, "csv_columns")
    assert missing in err.message and needle in err.message


def test_csv_empty_is_rejected(app):
    _error(lambda: spotify.parse_csv(app, "  \n "), 422, "csv_empty")


def test_csv_skips_rows_without_title_or_artist(app):
    text = (
        "Track Name,Artist Name(s),Album\n"
        "Api,Odiseo,Le Premier\n"
        ",Triste,Album X\n"
        "Sans Artiste,,Album Y\n"
        "\n"
        "Is,Marek Vlasta,Deuxième\n"
    )
    preview = spotify.parse_csv(app, text)
    assert [item["title"] for item in preview["items"]] == ["Api", "Is"]
    assert preview["notes"] == ["2 morceaux sans titre ou sans artiste ont été ignorés."]


def test_csv_duration_formats(app):
    text = (
        "Titre;Artiste;Durée\n"
        "Api;Odiseo;6:16\n"
        "Is;Marek Vlasta;730\n"
        "Endpoints;Glenn Horiuchi;1:02:03\n"
        "Vide;Personne;\n"
    )
    preview = spotify.parse_csv(app, text)
    assert [item["duration"] for item in preview["items"]] == [376.0, 730.0, 3723.0, None]


# ---------------------------------------------------------------- routes

def test_route_parse_uses_embed(app, client, monkeypatch):
    app.config.network = True
    monkeypatch.setattr(spotify, "_http", lambda *a, **k: (200, {}, _fixture("embed-playlist.html")))
    status, body = client.post("/api/spotify/parse",
                               {"url": "https://open.spotify.com/playlist/3cEYpjA9oz9GiPac4AsH4n"})
    assert status == 200 and body["source"] == "embed" and len(body["items"]) == 5


def test_route_parse_invalid_link(client):
    status, body = client.post("/api/spotify/parse", {"url": "https://spotify.link/abc"})
    assert status == 422 and body["error"]["code"] == "invalid_link"
    status, body = client.post("/api/spotify/parse", {})
    assert status == 422 and body["error"]["code"] == "invalid_link"


def test_route_private_playlist_keeps_error_shape(app, client, monkeypatch):
    app.config.network = True
    page = {"props": {"pageProps": {"status": 404, "title": "Page not found"}}}
    monkeypatch.setattr(spotify, "_http", lambda *a, **k: (200, {}, _next_data_page(page)))
    status, body = client.post(
        "/api/spotify/parse",
        {"url": "https://open.spotify.com/playlist/0yVJPqWDFUbq71AWicfNPM"})
    assert status == 404
    assert set(body) == {"error"} and set(body["error"]) == {"code", "message"}
    assert body["error"]["code"] == "spotify_not_found"
    assert "privée" in body["error"]["message"] and "Exportify" in body["error"]["message"]


def test_route_csv_raw_body(client):
    text = (FIXTURES / "exportify.csv").read_text(encoding="utf-8")
    status, body = client.post("/api/spotify/csv?name=Bureau", text,
                               headers={"Content-Type": "text/csv; charset=utf-8"})
    assert status == 200
    assert body["source"] == "csv" and body["name"] == "Bureau" and body["total"] == 3


def test_route_csv_json_body(client):
    text = (FIXTURES / "tunemymusic.csv").read_text(encoding="utf-8")
    status, body = client.post("/api/spotify/csv", {"csv": text, "name": "Depuis JSON"})
    assert status == 200
    assert body["name"] == "Depuis JSON" and body["total"] == 3


def test_route_csv_errors(client):
    status, body = client.post("/api/spotify/csv", "", headers={"Content-Type": "text/csv"})
    assert status == 422 and body["error"]["code"] == "csv_empty"
    status, body = client.post("/api/spotify/csv", "Artist Name(s)\nOdiseo\n",
                               headers={"Content-Type": "text/csv"})
    assert status == 422 and body["error"]["code"] == "csv_columns"
    assert "titre" in body["error"]["message"]
