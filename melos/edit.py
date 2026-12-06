"""Track metadata editing: the database row changes, the audio file never does.

Contract:
    update_track(app, track_id, fields) -> Track
        Apply a partial edit to one track and return its Track JSON (see melos/models.py).
        Allowed fields: title, artist, album, year, track_no, disc_no. Anything else is a 422.
        An unknown track is a 404 (track_not_found).

Rules:
- title and artist must be non-empty text. artist is resolved with models.upsert_artist, so an
  existing artist is reused through name_key and a missing one is created with its sort key.
- album may be null or empty, which removes the album from the track. A non-empty title is
  resolved with models.upsert_album under the track's artist (the new one when artist is edited
  in the same request), so a missing album is created. An artist-only edit keeps the current
  album: the album is relinked only when the request carries an album.
- year, track_no and disc_no accept an integer or a string of digits; null or empty clears them.
  A boolean, a float or any other text is refused with a 422.
- Changing the artist also sets artist_credit to the new name: Track.artist_credit is what the
  client displays first, and it is not separately editable.
- Only the fields present in the request are compared and written; a value identical to the
  stored one is a no-op. Orphan album and artist rows left by a move are pruned.
- The file behind the track is never opened, moved, renamed, deleted or retagged: an imported
  file keeps its path for life. This module imports no filesystem helper; only SQLite is
  written, and each change is journalled in the "melos.edit" logger.
"""
from __future__ import annotations

import logging
from typing import Any

from . import models
from .http import HttpError

log = logging.getLogger("melos.edit")

EDITABLE_FIELDS = ("title", "artist", "album", "year", "track_no", "disc_no")
MAX_NUMBER = 9999

_TRACK_ROW = """
SELECT t.id, t.title, t.artist_id, ar.name AS artist, t.artist_credit, t.album_id,
       al.title AS album, t.track_no, t.disc_no, COALESCE(t.year, al.year) AS year, t.path
FROM tracks t
JOIN artists ar ON ar.id = t.artist_id
LEFT JOIN albums al ON al.id = t.album_id
WHERE t.id = ?
"""


# ---------------------------------------------------------------- validation

def _text(value: Any, message: str, code: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise HttpError(422, message, code)
    return value.strip()


def _title(value: Any) -> str:
    return _text(value, "Le titre doit être un texte non vide.", "title_invalid")


def _artist(value: Any) -> str:
    return _text(value, "L’artiste doit être un texte non vide.", "artist_invalid")


def _album(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise HttpError(422, "L’album doit être un texte (vide pour retirer l’album).", "album_invalid")
    return value.strip() or None


def _number(value: Any, message: str, code: str) -> int | None:
    """An integer, a string of digits, or None/empty to clear the value."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise HttpError(422, message, code)
    if isinstance(value, int):
        number = value
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        if not (text.isascii() and text.isdigit()):
            raise HttpError(422, message, code)
        number = int(text)
    else:
        raise HttpError(422, message, code)
    if number < 0 or number > MAX_NUMBER:
        raise HttpError(422, message, code)
    return number


def validate_fields(fields: Any) -> dict[str, Any]:
    """Return the clean subset of an edit request, or raise 422 with a French message."""
    if not isinstance(fields, dict):
        raise HttpError(422, "Les champs à modifier doivent être un objet JSON.", "fields_invalid")

    unknown = sorted(set(fields) - set(EDITABLE_FIELDS))
    if unknown:
        names = ", ".join(unknown)
        if len(unknown) == 1:
            raise HttpError(422, f"Champ non modifiable : {names}.", "unknown_field")
        raise HttpError(422, f"Champs non modifiables : {names}.", "unknown_field")

    if not fields:
        raise HttpError(422, "Aucun champ à modifier.", "no_fields")

    clean: dict[str, Any] = {}
    if "title" in fields:
        clean["title"] = _title(fields["title"])
    if "artist" in fields:
        clean["artist"] = _artist(fields["artist"])
    if "album" in fields:
        clean["album"] = _album(fields["album"])
    if "year" in fields:
        clean["year"] = _number(fields["year"], "L’année doit être un nombre entier valide.",
                                "year_invalid")
    if "track_no" in fields:
        clean["track_no"] = _number(fields["track_no"], "Le numéro de piste doit être un nombre entier.",
                                    "track_no_invalid")
    if "disc_no" in fields:
        clean["disc_no"] = _number(fields["disc_no"], "Le numéro de disque doit être un nombre entier.",
                                   "disc_no_invalid")
    return clean


# ---------------------------------------------------------------- journal

def _show(value: Any) -> str:
    if value is None:
        return "aucun"
    if isinstance(value, str):
        return f"« {value} »"
    return str(value)


def _entry(change: tuple[str, Any, Any]) -> str:
    label, before, after = change
    return f"{label} {_show(before)} → {_show(after)}"


# ---------------------------------------------------------------- writing

def update_track(app, track_id: int, fields: Any) -> dict:
    """Edit one track's metadata in SQLite and return its Track JSON; never touch its file."""
    track_id = int(track_id)
    clean = validate_fields(fields)
    music_dir = app.music_dir()
    journal: list[tuple[str, Any, Any]] = []
    relinked = False

    with app.db() as conn:
        row = conn.execute(_TRACK_ROW, (track_id,)).fetchone()
        if row is None:
            raise HttpError(404, "Morceau introuvable.", "track_not_found")
        old = dict(row)
        values: dict[str, Any] = {}
        artist_id = int(old["artist_id"])

        if "artist" in clean and models.name_key(clean["artist"]) != models.name_key(old["artist"]):
            artist_id = models.upsert_artist(conn, clean["artist"])
            values["artist_id"] = artist_id
            values["artist_credit"] = clean["artist"]
            journal.append(("artiste", old["artist"], clean["artist"]))
            relinked = True

        if "title" in clean and clean["title"] != old["title"]:
            values["title"] = clean["title"]
            journal.append(("titre", old["title"], clean["title"]))

        if "album" in clean and models.name_key(clean["album"]) != models.name_key(old["album"]):
            album_id = None
            if clean["album"]:
                album_id = models.upsert_album(conn, clean["album"], artist_id,
                                               clean.get("year", old["year"]))
            values["album_id"] = album_id
            journal.append(("album", old["album"], clean["album"]))
            relinked = True

        for field, label in (("year", "année"), ("track_no", "numéro de piste"),
                             ("disc_no", "numéro de disque")):
            if field in clean and clean[field] != old[field]:
                values[field] = clean[field]
                journal.append((label, old[field], clean[field]))

        if values:
            # save_track falls back to the file stem when title is missing; pin the current title
            # so an artist-only or album-only edit can never rewrite it.
            models.save_track(conn, {"path": old["path"], "title": old["title"], **values})
            if relinked:
                models.prune_orphans(conn)

        track = models.get_track(conn, track_id, music_dir)
        if track is None:  # the row was just written; only a concurrent delete explains this
            raise HttpError(404, "Morceau introuvable.", "track_not_found")

    if journal:
        log.info("morceau %s modifié : %s", track_id, ", ".join(_entry(item) for item in journal))
    return track
