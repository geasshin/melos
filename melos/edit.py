"""Track, album and artist metadata editing: the database row changes, the audio file never does.

Contract:
    update_track(app, track_id, fields) -> {"track": Track, "edited": [str]}
        Apply a partial edit to one track and return its Track JSON (see melos/models.py) with the
        field names corrected by hand so far (`edited`), for the client to tell it one day.
        Allowed fields: title, artist, album, year, track_no, disc_no. Anything else is a 422.
        An unknown track is a 404 (track_not_found). Every field whose value really changes is
        added to the track's `edited` list; a field sent with its stored value is a no-op.

    update_album(app, album_id, fields) -> Album
        Same idea, one level up. Allowed fields: title, artist, year. An unknown album is a 404
        (album_not_found); a (artist, title) pair already taken by another album is a 409
        (album_exists).

    merge_preview(app, artist_id, into_id) -> {"from": Artist, "into": Artist, "tracks": int,
                                               "albums": int, "conflicts": [str],
                                               "liked": {"kept": bool, "absorbed": bool}}
        What merging `artist_id` into `into_id` would move, the album titles both artists
        already own (those albums merge their tracks), and which of the two is liked (schema 16:
        a liked absorbed artist makes `into` liked; its Radar releases move, none disappears).

    merge_artists(app, artist_id, into_id) -> Artist
        Move every track, album, like, Radar release and custom mix of `artist_id` to `into_id`, merge the
        albums whose normalized title exists on both sides, then delete the emptied artist.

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
  client displays first, and it is not separately editable. An album edit does the same only for
  the tracks that carried the album's old artist: on a compilation, each performer and each
  featured credit stays as it is, and the other tracks follow the album through album_id.
- Only the fields present in the request are compared and written; a value identical to the
  stored one is a no-op. Orphan album and artist rows left by a move are pruned.
- A merge is one transaction: either every row moves or none does. Two artists with the same
  normalized album title share one album afterwards (the tracks keep their own title); the
  absorbed album hands over its like, its hand-picked cover, its year and its catalogue id when
  the kept one has none (models.absorb_album).
- The file behind a track is never opened, moved, renamed, deleted or retagged: an imported
  file keeps its path for life. This module imports no filesystem helper; only SQLite is
  written, and each change is journalled in the "melos.edit" logger.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from . import models
from .http import HttpError

log = logging.getLogger("melos.edit")

EDITABLE_FIELDS = ("title", "artist", "album", "year", "track_no", "disc_no")
MAX_NUMBER = 9999

_TRACK_ROW = """
SELECT t.id, t.title, t.artist_id, ar.name AS artist, t.artist_credit, t.album_id,
       al.title AS album, t.track_no, t.disc_no, COALESCE(t.year, al.year) AS year, t.path,
       t.edited
FROM tracks t
JOIN artists ar ON ar.id = t.artist_id
LEFT JOIN albums al ON al.id = t.album_id
WHERE t.id = ?
"""

_FIELD_LABELS = {"title": "titre", "artist": "artiste", "album": "album", "year": "année",
                 "track_no": "numéro de piste", "disc_no": "numéro de disque"}


def _edited_names(value: Any) -> list[str]:
    """Champs marqués dans `tracks.edited`, dans l’ordre de EDITABLE_FIELDS, sans jamais lever."""
    try:
        names = json.loads(value) if value else []
    except (TypeError, ValueError):
        return []
    if not isinstance(names, list):
        return []
    kept = {str(name) for name in names}
    return [field for field in EDITABLE_FIELDS if field in kept]


def _edited_json(names: list[str]) -> str:
    return json.dumps(names, ensure_ascii=False)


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
    marked: list[str] = []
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
            marked.append("artist")
            relinked = True

        if "title" in clean and clean["title"] != old["title"]:
            values["title"] = clean["title"]
            journal.append(("titre", old["title"], clean["title"]))
            marked.append("title")

        if "album" in clean and models.name_key(clean["album"]) != models.name_key(old["album"]):
            album_id = None
            if clean["album"]:
                album_id = models.upsert_album(conn, clean["album"], artist_id,
                                               clean.get("year", old["year"]))
            values["album_id"] = album_id
            journal.append(("album", old["album"], clean["album"]))
            marked.append("album")
            relinked = True

        for field, label in (("year", "année"), ("track_no", "numéro de piste"),
                             ("disc_no", "numéro de disque")):
            if field in clean and clean[field] != old[field]:
                values[field] = clean[field]
                journal.append((label, old[field], clean[field]))
                marked.append(field)

        edited = _edited_names(old.get("edited"))
        if marked:
            # Ce que l'utilisateur a réellement changé : un réimport ne le remplace plus (V7).
            edited = [field for field in EDITABLE_FIELDS if field in set(edited) | set(marked)]

        if values:
            # save_track falls back to the file stem when title is missing; pin the current title
            # so an artist-only or album-only edit can never rewrite it.
            models.save_track(conn, {"path": old["path"], "title": old["title"], **values})
            if marked:
                # `edited` n'est pas une colonne de TRACK_FIELDS : elle s'écrit à part.
                conn.execute("UPDATE tracks SET edited = ? WHERE id = ?",
                             (_edited_json(edited), track_id))
            if relinked:
                models.prune_orphans(conn)

        track = models.get_track(conn, track_id, music_dir)
        if track is None:  # the row was just written; only a concurrent delete explains this
            raise HttpError(404, "Morceau introuvable.", "track_not_found")

    if journal:
        log.info("morceau %s modifié : %s ; marqués : %s", track_id,
                 ", ".join(_entry(item) for item in journal),
                 ", ".join(_FIELD_LABELS[field] for field in EDITABLE_FIELDS
                           if field in marked) or "aucun")
    return {"track": track, "edited": edited}


# ---------------------------------------------------------------- albums

ALBUM_EDITABLE_FIELDS = ("title", "artist", "year")


def validate_album_fields(fields: Any) -> dict[str, Any]:
    """Clean subset of an album edit, or a 422 with a French message."""
    if not isinstance(fields, dict):
        raise HttpError(422, "Les champs à modifier doivent être un objet JSON.", "fields_invalid")
    unknown = sorted(set(fields) - set(ALBUM_EDITABLE_FIELDS))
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
    if "year" in fields:
        clean["year"] = _number(fields["year"], "L’année doit être un nombre entier valide.",
                                "year_invalid")
    return clean


def _album_row(conn, album_id: int):
    return conn.execute(models.ALBUM_SELECT + " WHERE al.id = ? GROUP BY al.id",
                        (int(album_id),)).fetchone()


def update_album(app, album_id: int, fields: Any) -> dict:
    """Corrige le titre, l’artiste ou l’année d’un album en base, et rend l’Album JSON.

    Seuls les titres qui portaient l’artiste de l’album prennent le nouveau (`artist_id` et
    `artist_credit`, comme pour un titre seul) : sur une compilation, chaque interprète et chaque
    « feat. » garde son crédit, sans quoi la fiche album mentirait sur ses morceaux. Aucun fichier
    audio n’est ouvert : seule la base bouge.
    """
    album_id = int(album_id)
    clean = validate_album_fields(fields)
    journal: list[tuple[str, Any, Any]] = []
    relinked = False

    with app.db() as conn:
        row = conn.execute("SELECT id, title, artist_id, year FROM albums WHERE id = ?",
                           (album_id,)).fetchone()
        if row is None:
            raise HttpError(404, "Album introuvable.", "album_not_found")
        old = dict(row)
        new_title = clean.get("title", old["title"])
        artist_id = int(old["artist_id"])
        old_artist = conn.execute("SELECT name FROM artists WHERE id = ?",
                                  (artist_id,)).fetchone()["name"]
        if "artist" in clean and models.name_key(clean["artist"]) != models.name_key(old_artist):
            artist_id = models.upsert_artist(conn, clean["artist"])
        if artist_id != int(old["artist_id"]):
            relinked = True
        title_key = models.name_key(new_title)
        taken = conn.execute(
            "SELECT id FROM albums WHERE artist_id = ? AND title_key = ? AND id <> ?",
            (artist_id, title_key, album_id)).fetchone()
        if taken is not None:
            raise HttpError(409, "Un album de ce nom existe déjà pour cet artiste.", "album_exists")

        values: dict[str, Any] = {}
        if new_title != old["title"]:
            values["title"] = new_title
            values["title_key"] = title_key
            journal.append(("titre de l’album", old["title"], new_title))
        if "year" in clean and clean["year"] != old["year"]:
            values["year"] = clean["year"]
            journal.append(("année de l’album", old["year"], clean["year"]))
        new_artist_name = None
        if relinked:
            new_artist_name = conn.execute("SELECT name FROM artists WHERE id = ?",
                                           (artist_id,)).fetchone()["name"]
            values["artist_id"] = artist_id
            journal.append(("artiste de l’album", old_artist, new_artist_name))

        if values:
            conn.execute(
                f"UPDATE albums SET {', '.join(f'{col} = ?' for col in values)} WHERE id = ?",
                [*values.values(), album_id])
        if relinked:
            # Seuls les titres qui portaient l’artiste de l’album le suivent : sur une compilation,
            # chaque interprète et chaque « feat. » garde son crédit, et les autres titres suivent
            # l’album par leur `album_id` sans changer d’artiste.
            carried = conn.execute(
                "SELECT id, artist_credit FROM tracks WHERE album_id = ? AND artist_id = ?",
                (album_id, int(old["artist_id"]))).fetchall()
            old_key = models.name_key(old_artist)
            for track in carried:
                credit = track["artist_credit"]
                if credit and models.name_key(credit) != old_key:
                    # Un « Artiste A feat. D » nomme quelqu’un d’autre : seul l’artiste change.
                    conn.execute("UPDATE tracks SET artist_id = ? WHERE id = ?",
                                 (artist_id, int(track["id"])))
                else:
                    conn.execute(
                        "UPDATE tracks SET artist_id = ?, artist_credit = ? WHERE id = ?",
                        (artist_id, new_artist_name, int(track["id"])))
            models.prune_orphans(conn)
        # Une correction d’album vaut pour ses titres : le réimport ne la défait pas (V7).
        marked = []
        if "title" in values:
            marked.append("album")
        if "year" in values:
            marked.append("year")
        if relinked:
            marked.append("artist")
        if marked:
            for track_row in conn.execute("SELECT id, edited FROM tracks WHERE album_id = ?",
                                          (album_id,)).fetchall():
                names = _edited_names(track_row["edited"])
                merged = [field for field in EDITABLE_FIELDS
                          if field in set(names) | set(marked)]
                if merged != names:
                    conn.execute("UPDATE tracks SET edited = ? WHERE id = ?",
                                 (_edited_json(merged), int(track_row["id"])))
        album = _album_row(conn, album_id)
        if album is None:
            raise HttpError(404, "Album introuvable.", "album_not_found")

    if journal:
        log.info("album %s modifié : %s", album_id, ", ".join(_entry(item) for item in journal))
    return models.album_json(album)


# ---------------------------------------------------------------- artist merge

def _artist_json(conn, artist_id: int) -> dict:
    row = conn.execute(models.ARTIST_SELECT_WITHOUT_TRACKS + " WHERE ar.id = ? GROUP BY ar.id",
                       (int(artist_id),)).fetchone()
    if row is None:
        raise HttpError(404, "Artiste introuvable.", "artist_not_found")
    return models.artist_json(row)


def _artist_row(conn, artist_id: Any) -> tuple[int, Any]:
    try:
        value = int(artist_id)
    except (TypeError, ValueError):
        raise HttpError(422, "Identifiant d’artiste invalide.", "artist_invalid")
    row = conn.execute("SELECT id, name, deezer_id, image_url, liked, liked_at, radar_release_date, "
                       "radar_checked_at FROM artists WHERE id = ?", (value,)).fetchone()
    if row is None:
        raise HttpError(404, "Artiste introuvable.", "artist_not_found")
    return value, row


def _merge_ids(artist_id: Any, into_id: Any) -> tuple[int, int]:
    try:
        source, target = int(artist_id), int(into_id)
    except (TypeError, ValueError):
        raise HttpError(422, "Indique l’artiste qui garde les morceaux (into).", "artist_invalid")
    if source == target:
        raise HttpError(422, "Choisis un artiste différent pour la fusion.", "same_artist")
    return source, target


def _conflict_titles(conn, source_id: int, target_id: int) -> list[str]:
    """Titres d’albums que les deux artistes possèdent déjà, dans l’ordre des titres."""
    target = {r["title_key"]: r["title"] for r in conn.execute(
        "SELECT title, title_key FROM albums WHERE artist_id = ?", (target_id,)).fetchall()}
    found = [target[r["title_key"]] for r in conn.execute(
        "SELECT title, title_key FROM albums WHERE artist_id = ? ORDER BY title_key",
        (source_id,)).fetchall() if r["title_key"] in target]
    return found


def _is_liked(conn, artist_id: int) -> bool:
    row = conn.execute("SELECT liked FROM artists WHERE id = ?", (int(artist_id),)).fetchone()
    return bool(row and row["liked"])


def merge_preview(app, artist_id: Any, into_id: Any) -> dict:
    """Ce que la fusion déplacerait : les deux fiches, les compteurs, les albums en conflit.

    L’aperçu dit aussi lequel des deux artistes est aimé (`liked`) : un absorbé aimé rend l’artiste
    gardé aimé, et ses sorties du Radar passent à lui. Depuis le schéma 16, la fusion n’efface
    plus aucun suivi.
    """
    source_id, target_id = _merge_ids(artist_id, into_id)
    with app.db() as conn:
        source = _artist_json(conn, source_id)
        target = _artist_json(conn, target_id)
        tracks = conn.execute("SELECT COUNT(*) FROM tracks WHERE artist_id = ?",
                              (source_id,)).fetchone()[0]
        albums = conn.execute("SELECT COUNT(*) FROM albums WHERE artist_id = ?",
                              (source_id,)).fetchone()[0]
        conflicts = _conflict_titles(conn, source_id, target_id)
        liked = {"kept": _is_liked(conn, target_id), "absorbed": _is_liked(conn, source_id)}
        return {"from": source, "into": target, "tracks": int(tracks), "albums": int(albums),
                "conflicts": conflicts, "liked": liked}


def merge_artists(app, artist_id: Any, into_id: Any) -> dict:
    """Fusionne deux artistes en une transaction : tout passe à `into_id`, puis l’ancien s’efface.

    Un album dont le titre normalisé existe chez les deux fusionne ses titres dans celui de
    `into_id` (les deux lignes portent le même nom, le client n’en verrait qu’une). Le cœur, les
    sorties du Radar et les mix qui pointaient l’ancien passent à `into_id` sans doublon, et `deezer_id` et
    `image_url` de `into_id` sont gardés, complétés par ceux de l’ancien s’ils manquaient.
    """
    source_id, target_id = _merge_ids(artist_id, into_id)
    with app.db() as conn:
        _artist, source = _artist_row(conn, source_id)
        _target, target = _artist_row(conn, target_id)

        target_albums = {r["title_key"]: int(r["id"]) for r in conn.execute(
            "SELECT id, title_key FROM albums WHERE artist_id = ?", (target_id,)).fetchall()}
        moved_albums = merged_albums = 0
        for album in conn.execute("SELECT id, title_key FROM albums WHERE artist_id = ?",
                                  (source_id,)).fetchall():
            other = target_albums.get(album["title_key"])
            if other is None:
                conn.execute("UPDATE albums SET artist_id = ? WHERE id = ?",
                             (target_id, int(album["id"])))
                target_albums[album["title_key"]] = int(album["id"])
                moved_albums += 1
            else:
                # La fiche qui s’efface emportait son like, sa pochette choisie et son année.
                models.absorb_album(conn, int(album["id"]), other)
                conn.execute("UPDATE tracks SET album_id = ? WHERE album_id = ?",
                             (other, int(album["id"])))
                conn.execute("DELETE FROM albums WHERE id = ?", (int(album["id"]),))
                merged_albums += 1
        _prune_albums(conn, source_id)

        moved_ids = [int(row["id"]) for row in conn.execute(
            "SELECT id FROM tracks WHERE artist_id = ?", (source_id,)).fetchall()]
        moved_tracks = conn.execute("UPDATE tracks SET artist_id = ? WHERE artist_id = ?",
                                    (target_id, source_id)).rowcount
        # Le crédit affiché était le nom de l’ancien artiste : il prend le nom de celui qui reste.
        source_key = models.name_key(source["name"])
        credits = conn.execute(
            "SELECT id, artist_credit FROM tracks WHERE artist_id = ? AND artist_credit IS NOT NULL",
            (target_id,)).fetchall()
        for row in credits:
            if models.name_key(row["artist_credit"]) == source_key:
                conn.execute("UPDATE tracks SET artist_credit = ? WHERE id = ?",
                             (target["name"], int(row["id"])))

        # Une fusion est une correction : un réimport ne rend pas ces titres à leur ancien artiste (V7).
        for track_id in moved_ids:
            row = conn.execute("SELECT edited FROM tracks WHERE id = ?", (track_id,)).fetchone()
            names = _edited_names(row["edited"])
            merged = [field for field in EDITABLE_FIELDS if field in set(names) | {"artist"}]
            if merged != names:
                conn.execute("UPDATE tracks SET edited = ? WHERE id = ?",
                             (_edited_json(merged), track_id))

        # Le cœur : un absorbé aimé rend `into` aimé, avec la date du premier cœur. Le repère du
        # Radar ne suit que s’il vise le même artiste du catalogue ; sinon il se repose au
        # prochain passage, sans quoi un vieux repère ferait passer le catalogue pour du neuf.
        # Les sorties déjà repérées passent à `into` (avant que l’ancien parte avec elles).
        if source["liked"]:
            if target["liked"] and source["liked_at"]:
                conn.execute("UPDATE artists SET liked_at = MIN(COALESCE(liked_at, ?), ?) WHERE id = ?",
                             (source["liked_at"], source["liked_at"], target_id))
            elif not target["liked"]:
                same = target["deezer_id"] is None or target["deezer_id"] == source["deezer_id"]
                conn.execute(
                    "UPDATE artists SET liked = 1, liked_at = ?, radar_release_date = ?, "
                    "radar_checked_at = ? WHERE id = ?",
                    (source["liked_at"], source["radar_release_date"] if same else None,
                     source["radar_checked_at"] if same else None, target_id))
        conn.execute("UPDATE radar_releases SET artist_id = ? WHERE artist_id = ?",
                     (target_id, source_id))
        # Mix d’artistes : l’ancien devient `into` sans doublon (clé primaire mix_id, artist_id).
        conn.execute(
            "INSERT OR IGNORE INTO custom_mix_artists (mix_id, artist_id) "
            "SELECT mix_id, ? FROM custom_mix_artists WHERE artist_id = ?",
            (target_id, source_id))
        conn.execute("DELETE FROM custom_mix_artists WHERE artist_id = ?", (source_id,))

        conn.execute(
            "UPDATE artists SET deezer_id = COALESCE(deezer_id, ?), image_url = COALESCE(image_url, ?) "
            "WHERE id = ?", (source["deezer_id"], source["image_url"], target_id))
        conn.execute("DELETE FROM artists WHERE id = ?", (source_id,))
        artist = _artist_json(conn, target_id)

    log.info("artiste %s fusionné dans %s : %s titres, %s albums déplacés, %s albums fusionnés",
             source_id, target_id, moved_tracks, moved_albums, merged_albums)
    return artist


def _prune_albums(conn, artist_id: int) -> None:
    """Un album de cet artiste sans aucun titre ne doit pas rester dans la fiche."""
    conn.execute("DELETE FROM albums WHERE artist_id = ? AND id NOT IN "
                 "(SELECT DISTINCT album_id FROM tracks WHERE album_id IS NOT NULL)", (artist_id,))
