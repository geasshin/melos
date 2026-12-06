"""Spotify playlist import: public link, API with credentials, CSV export. OWNER: lot « Spotify et réglages ».

Measured on 6 December 2026: the public embed page https://open.spotify.com/embed/playlist/<id>
carries a __NEXT_DATA__ JSON with the first 100 tracks (title, "subtitle" = artists, duration in ms,
uri), without any account. The Web API needs a free developer app (client id + secret, client
credentials flow) and gives every track with album and ISRC; new apps are regularly refused some
endpoints. The CSV path (Exportify and similar exports) never depends on an account.

Contract (see docs/contrat.md § Import Spotify):

    parse_link(url: str) -> tuple[str, str]       # ("playlist"|"album", id); raises HttpError(422, code="invalid_link")
    fetch_playlist(app, url: str) -> ImportPreview
        1. API when credentials are configured (settings 'spotify_client_id'/'spotify_client_secret');
           on 401/403/404 from the API, fall back to the embed page and say so in `notes`.
           A 400 from the token endpoint also counts as a refusal (Spotify's answer to bad credentials).
        2. Embed page otherwise. A private or deleted playlist answers 200 with a Next.js
           "Page not found" payload (pageProps.status 404): HttpError(404, code="spotify_not_found"),
           message says private or deleted and points to Exportify. A 200 login page with no usable
           entity → HttpError(422, code="spotify_login_required"). An empty playlist or album →
           HttpError(422, code="spotify_empty"). `truncated` = True when the embed gave exactly
           100 tracks (the real total is unknown): the UI suggests the CSV path for the rest.
        Network failure or timeout → HttpError(502, code="spotify_unreachable"), French message.
        `app.config.network` false → HttpError(503, code="offline"), no I/O.
    parse_csv(app, text: str, name: str | None = None) -> ImportPreview
        Header aliases (case/accents/brackets-insensitive, FR and EN): title ← "Track Name", "Titre",
        "Name", "title", "Song"; artist ← "Artist Name(s)", "Artiste", "Artist", "artists";
        album ← "Album Name", "Album"; isrc ← "ISRC"; uri ← "Track URI";
        duration ← "Track Duration (ms)"/"Duration (ms)" (ms) or "Duration"/"Durée" ("m:ss" or seconds);
        playlist name ← "Playlist name". Separator sniffed (comma or semicolon), BOM tolerated.
        Multiple artists "A, B" or "A;B": first is primary. Rows without title or artist are skipped.
        Missing title or artist column → HttpError(422, code="csv_columns") naming what is missing.

    ImportPreview = {"source": "api"|"embed"|"csv", "name", "owner", "cover" (proxied url|None),
                     "total" (int|None), "truncated": bool, "notes": [str],
                     "items": [{"index" (1-based position), "title", "artist", "artists": [str],
                                "album", "duration" (s|None), "isrc", "uri", "in_library": track_id|None}]}
    `in_library` uses dlqueue.find_existing_track(isrc=..., title=..., artist=...) on a connection opened
    after every network call. The client then posts the chosen items to POST /api/downloads/batch
    with source 'spotify'.
"""
from __future__ import annotations

import base64
import csv
import io
import json
import re
import unicodedata
import urllib.error
import urllib.request
from typing import Any
from urllib.parse import urlsplit

from . import db
from .dlqueue import find_existing_track
from .http import HttpError
from .models import image_proxy_url

TOKEN_URL = "https://accounts.spotify.com/api/token"
API_BASE = "https://api.spotify.com/v1"
EMBED_BASE = "https://open.spotify.com/embed"
USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
              "(KHTML, like Gecko) Version/18.1 Safari/605.1.15")
MAX_BODY = 8 * 1024 * 1024
REFUSED_STATUSES = (401, 403, 404)
UNREACHABLE_MESSAGE = ("Impossible de joindre Spotify : le réseau est coupé ou le délai est dépassé. "
                       "Vérifie la connexion, réessaie, ou importe un fichier CSV (Exportify).")
UNEXPECTED_MESSAGE = ("Spotify a renvoyé une réponse inattendue. Réessaie dans un instant, "
                      "ou importe un fichier CSV (Exportify).")
TRUNCATED_NOTE = ("La page publique de Spotify s’arrête à 100 titres. Un export CSV (Exportify) "
                  "ou des identifiants API récupèrent la suite.")

# A private or deleted playlist answers 200 with a Next.js "Page not found" payload, so the
# status alone cannot decide: pageProps.status carries the real 404.
NOT_FOUND_MESSAGES = {
    "playlist": ("Spotify ne trouve pas cette playlist : elle est privée ou n’existe plus. "
                 "Rends-la publique, ou exporte-la en CSV, par exemple avec Exportify."),
    "album": ("Spotify ne trouve pas cet album : il est privé ou n’existe plus. "
              "Rends-le public, ou exporte ses titres en CSV, par exemple avec Exportify."),
}
LOGIN_MESSAGES = {
    "playlist": ("Spotify demande une connexion pour cette playlist : elle n’est pas publique. "
                 "Rends-la publique, ou exporte-la en CSV, par exemple avec Exportify."),
    "album": ("Spotify demande une connexion pour cet album : il n’est pas public. "
              "Rends-le public, ou exporte ses titres en CSV, par exemple avec Exportify."),
}
EMPTY_MESSAGES = {
    "playlist": ("Cette playlist Spotify est vide : il n’y a aucun titre à importer. "
                 "Ajoute des titres dans Spotify, ou importe un fichier CSV (Exportify)."),
    "album": "Cet album Spotify est vide : il n’y a aucun titre à importer.",
}
_LOGIN_MARKERS = ("login-username", "accounts.spotify.com", "se connecter",
                  "log in to spotify", "connecte-toi")

_SPOTIFY_ID = re.compile(r"^[A-Za-z0-9]{22}$")
_SPOTIFY_URI = re.compile(r"^spotify:(?:user:[^:]+:)?(playlist|album):([A-Za-z0-9]+)$", re.IGNORECASE)
_NEXT_DATA = re.compile(r'<script[^>]*\bid="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


# ---------------------------------------------------------------- transport

def _http(method: str, url: str, headers: dict[str, str] | None = None, data: bytes | None = None,
          timeout: float = 10) -> tuple[int, dict[str, str], bytes]:
    """One HTTP exchange, isolated so tests can replace it. Returns (status, headers, body).

    Network failures raise HttpError(502); HTTP error statuses are returned, not raised.
    """
    request = urllib.request.Request(url, data=data, headers=dict(headers or {}), method=method.upper())
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(response.status), dict(response.headers.items()), response.read(MAX_BODY + 1)
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read(MAX_BODY + 1)
        except Exception:  # noqa: BLE001 - a broken error body must not mask the status
            body = b""
        return int(exc.code), dict((exc.headers or {}).items()), body
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise HttpError(502, UNREACHABLE_MESSAGE, "spotify_unreachable") from exc


def _json_body(body: bytes) -> Any:
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise HttpError(502, UNEXPECTED_MESSAGE, "spotify_error") from exc


def _unexpected() -> HttpError:
    return HttpError(502, UNEXPECTED_MESSAGE, "spotify_error")


def _not_found(kind: str) -> HttpError:
    return HttpError(404, NOT_FOUND_MESSAGES[kind], "spotify_not_found")


def _login_required(kind: str) -> HttpError:
    return HttpError(422, LOGIN_MESSAGES[kind], "spotify_login_required")


def _empty_playlist(kind: str = "playlist") -> HttpError:
    return HttpError(422, EMPTY_MESSAGES[kind], "spotify_empty")


def _upstream_status(status: int) -> HttpError:
    message = (f"Spotify a répondu par une erreur (HTTP {status}). Réessaie dans un instant, "
               "ou importe un fichier CSV (Exportify).")
    return HttpError(502, message, "spotify_unreachable")


def _looks_like_login(text: str) -> bool:
    """A 200 page without a usable entity that shows Spotify's login form is a wall, not garbage."""
    lowered = text.casefold()
    return any(marker in lowered for marker in _LOGIN_MARKERS)


def _page_props(payload: Any) -> dict[str, Any]:
    props = payload.get("props") if isinstance(payload, dict) else None
    page = props.get("pageProps") if isinstance(props, dict) else None
    return page if isinstance(page, dict) else {}


def _page_status(page: dict[str, Any]) -> int | None:
    """pageProps.status is the embed's real status: 404 means private or deleted."""
    status = page.get("status")
    if isinstance(status, bool):
        return None
    if isinstance(status, int):
        return status
    if isinstance(status, str) and status.isdigit():
        return int(status)
    return None


# ---------------------------------------------------------------- links

def _invalid_link() -> HttpError:
    return HttpError(422, "Colle le lien complet de la playlist (open.spotify.com/playlist/…).", "invalid_link")


def parse_link(url: str) -> tuple[str, str]:
    """("playlist"|"album", id) from an open.spotify.com link or a spotify: URI."""
    raw = (url or "").strip()
    if not raw:
        raise _invalid_link()
    if raw.lower().startswith("spotify:"):
        match = _SPOTIFY_URI.match(raw)
        if match and _SPOTIFY_ID.match(match.group(2)):
            return match.group(1).lower(), match.group(2)
        raise _invalid_link()

    candidate = raw if "://" in raw else "https://" + raw
    try:
        parts = urlsplit(candidate)
    except ValueError:
        raise _invalid_link() from None
    if (parts.hostname or "").lower() != "open.spotify.com":
        raise _invalid_link()
    segments = [segment for segment in parts.path.split("/") if segment]
    if segments and segments[0].lower().startswith("intl-"):
        segments = segments[1:]
    if len(segments) >= 3 and segments[0].lower() == "embed":
        segments = segments[1:]
    if (len(segments) >= 2 and segments[0].lower() in ("playlist", "album")
            and _SPOTIFY_ID.match(segments[1])):
        return segments[0].lower(), segments[1]
    raise _invalid_link()


# ---------------------------------------------------------------- helpers

def _clean(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _split_artists(value: Any) -> list[str]:
    """'A, B' or 'A;B' → ['A', 'B']. Commas inside a single name are the known limit."""
    text = _clean(value)
    if not text:
        return []
    return [part.strip() for part in re.split(r"\s*[,;]\s*", text) if part.strip()]


def _seconds(ms: Any) -> float | None:
    try:
        value = float(ms)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    return round(value / 1000.0, 1)


def _first_image(images: Any) -> str | None:
    if isinstance(images, list):
        for image in images:
            if isinstance(image, dict) and image.get("url"):
                return str(image["url"])
    return None


def _item(index: int, title: str, artists: list[str], album: str | None, duration: float | None,
          isrc: str | None, uri: str | None) -> dict[str, Any]:
    return {
        "index": index,
        "title": title,
        "artist": artists[0] if artists else None,
        "artists": artists,
        "album": album or None,
        "duration": duration,
        "isrc": isrc or None,
        "uri": uri or None,
        "in_library": None,
    }


def _preview(source: str, name: str | None, owner: str | None, cover: str | None,
             total: int | None, truncated: bool, notes: list[str],
             items: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "source": source,
        "name": name,
        "owner": owner,
        "cover": image_proxy_url(cover),
        "total": total,
        "truncated": truncated,
        "notes": notes,
        "items": items,
    }


def _skipped_note(skipped: int) -> str:
    if skipped <= 1:
        return "1 morceau sans titre ou sans artiste a été ignoré."
    return f"{skipped} morceaux sans titre ou sans artiste ont été ignorés."


def _credentials(app) -> tuple[str | None, str | None]:
    with app.db() as conn:
        client_id = _clean(db.get_setting(conn, "spotify_client_id"))
        client_secret = _clean(db.get_setting(conn, "spotify_client_secret"))
    if client_id and client_secret:
        return client_id, client_secret
    return None, None


def _mark_library(app, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Fill in_library on one short connection, opened after every network call."""
    if not items:
        return items
    with app.db() as conn:
        for item in items:
            item["in_library"] = find_existing_track(
                conn, isrc=item.get("isrc"), title=item.get("title"), artist=item.get("artist"))
    return items


# ---------------------------------------------------------------- embed page

def _entity_from_embed(kind: str, spotify_id: str) -> dict[str, Any]:
    status, _headers, body = _http(
        "GET", f"{EMBED_BASE}/{kind}/{spotify_id}",
        headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml",
                 "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8"})
    if status == 404:
        raise _not_found(kind)
    if status in (401, 403):
        raise _login_required(kind)
    if status != 200:
        raise _upstream_status(status)
    text = body.decode("utf-8", "replace")
    match = _NEXT_DATA.search(text)
    if not match:
        if _looks_like_login(text):
            raise _login_required(kind)
        raise _unexpected()
    try:
        payload = json.loads(match.group(1))
    except ValueError:
        raise _unexpected() from None
    page = _page_props(payload)
    page_status = _page_status(page)
    if page_status == 404:
        raise _not_found(kind)
    if page_status in (401, 403):
        raise _login_required(kind)
    entity: Any = payload
    for key in ("props", "pageProps", "state", "data", "entity"):
        entity = entity.get(key) if isinstance(entity, dict) else None
    if not isinstance(entity, dict) or not isinstance(entity.get("trackList"), list):
        if _looks_like_login(text):
            raise _login_required(kind)
        raise _unexpected()
    entity_type = _clean(entity.get("type"))
    if entity_type and entity_type.lower() != kind:
        raise _unexpected()
    if not entity["trackList"]:
        raise _empty_playlist(kind)
    return entity


def _embed_preview(kind: str, spotify_id: str) -> dict[str, Any]:
    entity = _entity_from_embed(kind, spotify_id)
    tracks = entity["trackList"]
    items: list[dict[str, Any]] = []
    skipped = 0
    for track in tracks:
        if not isinstance(track, dict):
            skipped += 1
            continue
        title = _clean(track.get("title")) or _clean(track.get("name"))
        artists = _split_artists(track.get("subtitle"))
        if not title or not artists:
            skipped += 1
            continue
        items.append(_item(len(items) + 1, title, artists, None, _seconds(track.get("duration")),
                           None, _clean(track.get("uri"))))
    truncated = kind == "playlist" and len(tracks) >= 100
    notes: list[str] = []
    if truncated:
        notes.append(TRUNCATED_NOTE)
    if skipped:
        notes.append(_skipped_note(skipped))
    return _preview("embed", _clean(entity.get("name")) or _clean(entity.get("title")),
                    _clean(entity.get("subtitle")),
                    _first_image((entity.get("coverArt") or {}).get("sources")),
                    None, truncated, notes, items)


# ---------------------------------------------------------------- Web API

class _ApiRefused(Exception):
    """The API said no (401/403/404, or 400 on the token endpoint)."""

    def __init__(self, status: int):
        super().__init__(f"spotify api refused: {status}")
        self.status = status


def _api_token(client_id: str, client_secret: str) -> str:
    credentials = base64.b64encode(f"{client_id}:{client_secret}".encode("utf-8")).decode("ascii")
    status, _headers, body = _http(
        "POST", TOKEN_URL,
        headers={"Authorization": f"Basic {credentials}",
                 "Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        data=b"grant_type=client_credentials")
    if status in REFUSED_STATUSES or status == 400:
        raise _ApiRefused(status)
    if status != 200:
        raise _unexpected()
    payload = _json_body(body)
    token = payload.get("access_token") if isinstance(payload, dict) else None
    if not token:
        raise _unexpected()
    return str(token)


def _api_get(token: str, url: str) -> dict[str, Any]:
    status, _headers, body = _http("GET", url, headers={"Authorization": f"Bearer {token}",
                                                        "Accept": "application/json"})
    if status in REFUSED_STATUSES:
        raise _ApiRefused(status)
    if status != 200:
        raise _unexpected()
    payload = _json_body(body)
    if not isinstance(payload, dict):
        raise _unexpected()
    return payload


def _api_meta(token: str, kind: str, spotify_id: str) -> dict[str, Any]:
    """Playlist or album header (name, owner, cover). A refusal aborts the API path."""
    return _api_get(token, f"{API_BASE}/{kind}/{spotify_id}")


def _api_track(track: dict[str, Any], album: str | None = None,
               fallback_artists: list[str] | None = None) -> dict[str, Any] | None:
    title = _clean(track.get("name"))
    names = [str(a.get("name")) for a in track.get("artists") or []
             if isinstance(a, dict) and a.get("name")]
    if not names and fallback_artists:
        names = list(fallback_artists)
    names = [name for name in names if name]
    if not title or not names:
        return None
    album_name = album if album is not None else _clean((track.get("album") or {}).get("name"))
    isrc = _clean((track.get("external_ids") or {}).get("isrc"))
    return _item(0, title, names, album_name, _seconds(track.get("duration_ms")),
                 isrc.upper() if isrc else None, _clean(track.get("uri")))


def _api_playlist(token: str, spotify_id: str) -> dict[str, Any]:
    meta = _api_meta(token, "playlists", spotify_id)
    name = _clean(meta.get("name"))
    owner = _clean((meta.get("owner") or {}).get("display_name"))
    cover = _first_image(meta.get("images"))
    total: int | None = None
    items: list[dict[str, Any]] = []
    offset = 0
    for _page in range(200):
        payload = _api_get(token, f"{API_BASE}/playlists/{spotify_id}/tracks?limit=100&offset={offset}")
        chunk = payload.get("items") or []
        if isinstance(payload.get("total"), int):
            total = payload["total"]
        for entry in chunk:
            track = entry.get("track") if isinstance(entry, dict) else None
            if not isinstance(track, dict):
                continue
            item = _api_track(track)
            if item is not None:
                item["index"] = len(items) + 1
                items.append(item)
        offset += len(chunk)
        if not chunk:
            break
        if total is not None and offset >= total:
            break
        if total is None and not payload.get("next"):
            break
    if not items and total in (None, 0):
        raise _empty_playlist("playlist")
    return _preview("api", name, owner, cover, total if total is not None else len(items),
                    False, [], items)


def _api_album(token: str, spotify_id: str) -> dict[str, Any]:
    meta = _api_meta(token, "albums", spotify_id)
    name = _clean(meta.get("name"))
    cover = _first_image(meta.get("images"))
    album_artists = [str(a.get("name")) for a in meta.get("artists") or []
                     if isinstance(a, dict) and a.get("name")]
    owner = ", ".join(album_artists) or None
    total: int | None = meta.get("total_tracks") if isinstance(meta.get("total_tracks"), int) else None
    items: list[dict[str, Any]] = []
    offset = 0
    for _page in range(200):
        payload = _api_get(token, f"{API_BASE}/albums/{spotify_id}/tracks?limit=50&offset={offset}")
        chunk = payload.get("items") or []
        page_total = payload.get("total")
        if total is None and isinstance(page_total, int):
            total = page_total
        for track in chunk:
            if not isinstance(track, dict):
                continue
            item = _api_track(track, album=name, fallback_artists=album_artists[:1])
            if item is not None:
                item["index"] = len(items) + 1
                items.append(item)
        offset += len(chunk)
        if not chunk:
            break
        if total is not None and offset >= total:
            break
        if total is None and not payload.get("next"):
            break
    return _preview("api", name, owner, cover, total if total is not None else len(items),
                    False, [], items)


def _api_preview(kind: str, token: str, spotify_id: str) -> dict[str, Any]:
    return _api_playlist(token, spotify_id) if kind == "playlist" else _api_album(token, spotify_id)


# ---------------------------------------------------------------- public entry

def fetch_playlist(app, url: str) -> dict:
    """Read a playlist or album from the API (when configured) or the public embed page."""
    kind, spotify_id = parse_link(url)
    if not getattr(app.config, "network", True):
        raise HttpError(503, "Réseau désactivé.", "offline")
    client_id, client_secret = _credentials(app)
    if client_id and client_secret:
        try:
            preview = _api_preview(kind, _api_token(client_id, client_secret), spotify_id)
        except _ApiRefused as exc:
            preview = _embed_preview(kind, spotify_id)
            preview["notes"].insert(
                0, f"L’API Spotify a refusé l’accès (HTTP {exc.status}). Lecture depuis la page publique.")
    else:
        preview = _embed_preview(kind, spotify_id)
    _mark_library(app, preview["items"])
    return preview


# ---------------------------------------------------------------- CSV

def _fold(text: str) -> str:
    """Header key: no case, no accents, no punctuation ('Artist Name(s)' → 'artist name s')."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    flattened = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", flattened.casefold())).strip()


_COLUMN_ALIASES = {
    "title": ("Track Name", "Titre", "Title", "Name", "Song", "Track Title"),
    "artist": ("Artist Name(s)", "Artist Name", "Artiste", "Artist", "Artists", "Artiste(s)"),
    "album": ("Album Name", "Album"),
    "isrc": ("ISRC",),
    "uri": ("Track URI", "URI"),
    "duration_ms": ("Track Duration (ms)", "Duration (ms)", "Track Duration ms", "Duration ms"),
    "duration": ("Duration", "Durée", "Track Duration", "Length"),
    "name": ("Playlist Name", "Nom de la playlist"),
}
_HEADER_FIELDS = {_fold(alias): field
                  for field, aliases in _COLUMN_ALIASES.items()
                  for alias in aliases}

_CSV_MISSING = {
    "title": "titre (Track Name)",
    "artist": "artiste (Artist Name(s))",
}


def _sniff_separator(text: str) -> str:
    """Pick the delimiter that recognises the most known headers, then the most columns."""
    first = next((line for line in text.splitlines() if line.strip()), "")
    best, best_score = ",", (-1, 0)
    for delimiter in (",", ";"):
        try:
            fields = next(csv.reader([first], delimiter=delimiter))
        except (csv.Error, StopIteration):
            continue
        known = sum(1 for field in fields if _fold(field) in _HEADER_FIELDS)
        score = (known, len(fields))
        if score > best_score:
            best, best_score = delimiter, score
    if best_score[0] == 0 and first.count(";") > first.count(","):
        return ";"
    return best


def _csv_table(text: str) -> tuple[dict[str, int], list[list[str]]]:
    """Header field → column index, then the data rows. Missing columns are reported by the caller."""
    text = (text or "").lstrip("\ufeff")
    if not text.strip():
        raise HttpError(422, "Le fichier CSV est vide.", "csv_empty")
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=_sniff_separator(text))
    try:
        rows = [row for row in reader]
    except csv.Error as exc:
        raise HttpError(422, "Le fichier CSV est illisible.", "csv_invalid") from exc
    while rows and not any(cell.strip() for cell in rows[0]):
        rows.pop(0)
    if not rows:
        raise HttpError(422, "Le fichier CSV est vide.", "csv_empty")
    columns: dict[str, int] = {}
    for position, header in enumerate(rows[0]):
        field = _HEADER_FIELDS.get(_fold(header))
        if field and field not in columns:
            columns[field] = position
    return columns, rows[1:]


def _parse_duration(raw: str) -> float | None:
    """'m:ss', 'h:mm:ss' or plain seconds → seconds, one decimal."""
    raw = (raw or "").strip()
    if not raw:
        return None
    if ":" in raw:
        parts = raw.split(":")
        try:
            numbers = [float(part) for part in parts]
        except ValueError:
            return None
        if len(numbers) == 2:
            seconds = numbers[0] * 60 + numbers[1]
        elif len(numbers) == 3:
            seconds = numbers[0] * 3600 + numbers[1] * 60 + numbers[2]
        else:
            return None
    else:
        try:
            seconds = float(raw.replace(",", "."))
        except ValueError:
            return None
    return round(seconds, 1) if seconds > 0 else None


def _row_duration(values: dict[str, str]) -> float | None:
    raw_ms = (values.get("duration_ms") or "").strip()
    if raw_ms:
        try:
            milliseconds = float(raw_ms.replace(",", "."))
            if milliseconds > 0:
                return round(milliseconds / 1000.0, 1)
        except ValueError:
            pass
    return _parse_duration(values.get("duration") or "")


def _missing_columns_message(missing: list[str]) -> str:
    if len(missing) == 2:
        return ("Le CSV n’a pas de colonne de titre (Track Name) ni de colonne d’artiste "
                "(Artist Name(s)).")
    label = _CSV_MISSING[missing[0]]
    article = "d’" if missing[0] == "artist" else "de "
    return f"Le CSV n’a pas de colonne {article}{label}."


def parse_csv(app, text: str, name: str | None = None) -> dict:
    """Read an Exportify/TuneMyMusic style CSV export into an ImportPreview."""
    columns, rows = _csv_table(text)
    missing = [field for field in ("title", "artist") if field not in columns]
    if missing:
        raise HttpError(422, _missing_columns_message(missing), "csv_columns", extra={"missing": missing})

    items: list[dict[str, Any]] = []
    skipped = 0
    csv_name: str | None = None
    for row in rows:
        if not any(cell.strip() for cell in row):
            continue
        values = {field: (row[position].strip() if position < len(row) else "")
                  for field, position in columns.items()}
        title = values.get("title") or ""
        artists = _split_artists(values.get("artist"))
        if not title or not artists:
            skipped += 1
            continue
        if csv_name is None and values.get("name"):
            csv_name = values["name"]
        isrc = re.sub(r"\s+", "", values.get("isrc") or "").upper() or None
        items.append(_item(len(items) + 1, title, artists, values.get("album") or None,
                           _row_duration(values), isrc, values.get("uri") or None))

    notes: list[str] = []
    if skipped:
        notes.append(_skipped_note(skipped))
    preview = _preview("csv", _clean(name) or csv_name, None, None, len(items), False, notes, items)
    _mark_library(app, preview["items"])
    return preview
