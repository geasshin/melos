"""Followed artists, Deezer new releases, the Radar playlist and its 30-day retention.
OWNER: lot « mix et suivi ».

Contract (see docs/contrat.md § Suivi et radar):

    resolve_deezer_artist(app, artist_id: int | None = None, name: str | None = None) -> dict | None
        Best Deezer artist for a library artist (exact name_key match first, then most fans).
        Stores artists.deezer_id and artists.image_url when found.
    follow(app, artist_id=None, name=None, deezer_id=None) -> Follow
        last_release_date = the newest EXISTING release at follow time, so the back catalogue
        is never treated as new. Following twice returns the existing follow.
    unfollow(app, follow_id) -> None
    list_follows(app) -> {"items": [Follow]}
    check_all(app) -> {"checked", "new_releases": [Release], "queued": int}
        Runs under JobBoard 'radar'. For each follow: artist_albums(); fresh = release_date >
        last_release_date (and ≤ today); cap 6 releases per check overall, 12 tracks per release;
        record radar_releases rows (never queue the same deezer album twice); queue each track
        with dlqueue.create_download(source='radar', playlist_id=db.radar_playlist_id(conn),
        title, artist, album, ref_duration=Deezer duration, isrc); then app.wake_downloader();
        advance last_release_date and last_checked_at.
    start_check(app) -> dict          # same in a thread, returns JobBoard 'radar' state
    apply_retention(app, days: int | None = None) -> {"deleted": int, "kept_liked": int}
        Deletes (file + row, via models.delete_track with delete_file=True) radar tracks with
        liked = 0 and COALESCE(liked_at, added_at) older than `days` (setting 'radar_days', default 30).
        Only source='radar' tracks; the file guard of models.can_delete_file applies.
    radar_view(app) -> {"playlist_id", "retention_days", "last_check_at", "job": JobBoard state|None,
                        "tracks": [Track + {"days_left": int}], "releases": [Release] (latest 30)}
    discography(app, artist_id) -> {"artist_id", "deezer_id", "items": [Album + {"in_library": bool,
                                    "album_id": int|None, "cover": proxied url}]}

    Follow  = {id, artist_id, name, deezer_id, picture (proxied url), last_release_date, last_checked_at, created_at}
    Release = {deezer_album_id, artist, title, release_date, record_type, cover (proxied url), track_count, queued_at}
"""
from __future__ import annotations


def resolve_deezer_artist(app, artist_id: int | None = None, name: str | None = None) -> dict | None:
    raise NotImplementedError


def follow(app, artist_id: int | None = None, name: str | None = None, deezer_id: int | None = None) -> dict:
    raise NotImplementedError


def unfollow(app, follow_id: int) -> None:
    raise NotImplementedError


def list_follows(app) -> dict:
    raise NotImplementedError


def check_all(app) -> dict:
    return {"checked": 0, "new_releases": [], "queued": 0}


def start_check(app) -> dict:
    raise NotImplementedError


def apply_retention(app, days: int | None = None) -> dict:
    return {"deleted": 0, "kept_liked": 0}


def radar_view(app) -> dict:
    raise NotImplementedError


def discography(app, artist_id: int) -> dict:
    raise NotImplementedError
