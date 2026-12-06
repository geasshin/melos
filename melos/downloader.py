"""The download worker: one job at a time, in a background thread of the server. OWNER: lot « téléchargement ».

Contract (see docs/contrat.md § Téléchargement):

    class DownloadWorker(threading.Thread):
        __init__(app); start(); wake(); stop()
        On start, jobs left in searching/downloading/processing by a crash go back to queued.
        Picks the next `queued` job: source 'search' first (a human is waiting), then oldest id.
        Batch jobs (spotify, radar, album) are spaced by BATCH_PAUSE seconds.

    process(app, job_id) -> None
        Runs one job synchronously (the thread calls it; tests call it directly):
        1. no video_id → search.resolve_track(); needs_choice → status 'choice' + candidates; stop.
        2. already in library (dlqueue.find_existing_track) → status 'done' with that track_id.
        3. yt-dlp → m4a in a temp file inside the music dir (progress written ~1/s).
        4. audio.ensure_standard_m4a(); the codec must be AAC (mutagen MP4 info.codec 'mp4a…'),
           otherwise audio.transcode_to_aac() when ffmpeg exists, else a readable error.
        5. cover: covers.save_remote_cover(covers.bigger_thumbnail(thumbnail)) (failure is not fatal).
        6. tags.write_m4a_tags() (failure is not fatal), move to the final path:
           <music>/<Artist>/<Album or "Singles">/<NN - >Title.m4a (sanitized, (2), (3) on collision).
        7. models.upsert_artist/upsert_album/save_track with managed=1, source=job source, yt_id, isrc.
        8. job.playlist_id → playlists.add_tracks(); status 'done', progress 1, track_id.
        Errors end in status 'error' with a French message (see USER_ERRORS).

    download_audio(app, video_id, target_stem, progress) -> str
        The yt-dlp call, isolated so tests can monkeypatch it. First attempt without a JS runtime
        (measured 2 s), then one retry with app.tools["js_runtime"] when present (measured 8 s).
"""
from __future__ import annotations

import threading

BATCH_PAUSE = 1.5


class DownloadWorker(threading.Thread):
    def __init__(self, app):
        super().__init__(name="melos-downloader", daemon=True)
        self.app = app
        self._wake = threading.Event()
        self._halt = threading.Event()

    def wake(self) -> None:
        self._wake.set()

    def stop(self) -> None:
        self._halt.set()
        self._wake.set()

    def run(self) -> None:
        while not self._halt.is_set():
            self._wake.wait(5)
            self._wake.clear()


def process(app, job_id: int) -> None:
    raise NotImplementedError


def download_audio(app, video_id: str, target_stem: str, progress) -> str:
    raise NotImplementedError
