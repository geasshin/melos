"""Downloads: queue order, crash recovery, resolution, yt-dlp fake, remux, tags, storage, errors, routes.

No test touches the network: yt-dlp is replaced by a copy of tests/fixtures/tone-a.m4a (or
tone-frag.m4a, which exercises the real avconvert remux), covers.save_remote_cover returns
(None, None), and search.resolve_track is a fake.
"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

import pytest
from mutagen.mp4 import MP4

from conftest import FIXTURES, add_track
from melos import audio, dlqueue, downloader, playlists

VIDEO = "NPdgPZ0u3zQ"
TITLE = "Monkeys Spinning Monkeys"
ARTIST = "Kevin MacLeod"
ALBUM = "Monkeys Spinning Monkeys"


# ---------------------------------------------------------------- fixtures

@pytest.fixture
def no_cover(monkeypatch):
    """Covers must never hit the network in tests."""
    monkeypatch.setattr("melos.covers.save_remote_cover", lambda covers_dir, url: (None, None))


@pytest.fixture
def fake_download(monkeypatch):
    """Replace the yt-dlp call: copy a fixture next to target_stem and report half progress."""
    calls: list[str] = []

    def fake(app, video_id, target_stem, progress):
        calls.append(video_id)
        progress(0.5)
        path = str(target_stem) + ".m4a"
        shutil.copy(FIXTURES / "tone-a.m4a", path)
        return path

    monkeypatch.setattr(downloader, "download_audio", fake)
    return calls


@pytest.fixture
def fragmented_download(monkeypatch):
    """Same fake, but hands back yt-dlp's fragmented DASH m4a."""

    def fake(app, video_id, target_stem, progress):
        progress(0.2)
        path = str(target_stem) + ".m4a"
        shutil.copy(FIXTURES / "tone-frag.m4a", path)
        return path

    monkeypatch.setattr(downloader, "download_audio", fake)


def make_job(app, **fields) -> int:
    values = {"source": "search", "title": TITLE, "artist": ARTIST, "album": ALBUM, "duration": 3.0,
              "video_id": VIDEO, "thumbnail": "https://i.ytimg.com/vi/NPdgPZ0u3zQ/hqdefault.jpg"}
    values.update(fields)
    with app.db() as conn:
        return dlqueue.create_download(conn, **values)


def job_row(app, job_id: int) -> dict:
    with app.db() as conn:
        return dict(conn.execute("SELECT * FROM downloads WHERE id = ?", (job_id,)).fetchone())


def track_row(app, track_id: int) -> dict:
    with app.db() as conn:
        return dict(conn.execute("SELECT * FROM tracks WHERE id = ?", (track_id,)).fetchone())


# ---------------------------------------------------------------- one complete job

def test_process_complete_job(app, fake_download, no_cover):
    with app.db() as conn:
        pid = playlists.create(conn, "Route")
    job = make_job(app, playlist_id=pid)

    downloader.process(app, job)

    row = job_row(app, job)
    assert row["status"] == "done" and row["progress"] == 1 and row["error"] is None
    assert row["track_id"] and row["attempts"] == 0
    assert fake_download == [VIDEO]

    track = track_row(app, row["track_id"])
    path = Path(track["path"])
    assert path == app.music_dir() / ARTIST / ALBUM / f"{TITLE}.m4a"
    assert path.exists() and not audio.is_fragmented_mp4(path)
    assert track["managed"] == 1 and track["source"] == "search" and track["yt_id"] == VIDEO
    assert track["mime"] == "audio/mp4" and track["size"] == path.stat().st_size
    assert track["duration"] == pytest.approx(3.02, abs=0.1)
    assert track["cover"] is None

    media = MP4(path)
    assert media.info.codec.startswith("mp4a")
    assert media.tags["\xa9nam"] == [TITLE] and media.tags["\xa9ART"] == [ARTIST]
    assert media.tags["\xa9alb"] == [ALBUM]

    with app.db() as conn:
        assert playlists.track_ids(conn, pid) == [row["track_id"]]
        payload = dlqueue.get_download(conn, job, app.music_dir())
    assert payload["track"]["title"] == TITLE and payload["status"] == "done"

    tmp_dir = app.music_dir() / downloader.TEMP_DIR_NAME
    assert not list(tmp_dir.iterdir())  # nothing left behind


def test_process_remuxes_the_fragmented_download(app, fragmented_download, no_cover):
    job = make_job(app)
    downloader.process(app, job)
    row = job_row(app, job)
    assert row["status"] == "done"
    path = Path(track_row(app, row["track_id"])["path"])
    assert path.exists() and not audio.is_fragmented_mp4(path)
    assert MP4(path).info.codec.startswith("mp4a")
    assert MP4(path).info.length == pytest.approx(3.02, abs=0.1)


def test_cover_is_stored_on_the_track_album_and_file(app, fake_download, monkeypatch):
    jpeg = (FIXTURES / "cover.jpg").read_bytes()
    seen = {}

    def save(covers_dir, url):
        seen["url"] = url
        return "0123456789abcdef0123.jpg", jpeg

    monkeypatch.setattr("melos.covers.save_remote_cover", save)
    job = make_job(app, thumbnail="https://lh3.googleusercontent.com/abc=w120-h120-l90-rj")

    downloader.process(app, job)

    assert seen["url"] == "https://lh3.googleusercontent.com/abc=w544-h544-l90-rj"  # bigger_thumbnail
    track = track_row(app, job_row(app, job)["track_id"])
    assert track["cover"] == "0123456789abcdef0123.jpg"
    with app.db() as conn:
        album = conn.execute("SELECT cover FROM albums WHERE id = ?", (track["album_id"],)).fetchone()
    assert album["cover"] == track["cover"]
    media = MP4(track["path"])
    assert len(media.tags["covr"][0]) == len(jpeg)


def test_existing_track_skips_the_download(app, no_cover, monkeypatch, tmp_path):
    f = tmp_path / "deja.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", f)
    track_id = add_track(app, f, TITLE, ARTIST, ALBUM, yt_id=VIDEO)

    def boom(*args, **kwargs):
        raise AssertionError("download_audio must not run for a track already in the library")

    monkeypatch.setattr(downloader, "download_audio", boom)
    job = make_job(app)
    downloader.process(app, job)

    row = job_row(app, job)
    assert row["status"] == "done" and row["track_id"] == track_id and row["progress"] == 1
    assert track_row(app, track_id)["path"] == str(f)  # the imported file is untouched


def test_collision_never_overwrites(app, fake_download, no_cover):
    folder = app.music_dir() / ARTIST / ALBUM
    folder.mkdir(parents=True)
    original = folder / f"{TITLE}.m4a"
    original.write_bytes(b"not audio at all")

    job = make_job(app)
    downloader.process(app, job)

    other = folder / f"{TITLE} (2).m4a"
    assert original.read_bytes() == b"not audio at all"
    assert other.exists()
    assert Path(track_row(app, job_row(app, job)["track_id"])["path"]) == other


# ---------------------------------------------------------------- like of a job

def test_download_jobs_carry_the_like_of_their_source(app):
    """Recherche et radar sont des écoutes de passage ; album et Spotify entrent dans la bibliothèque."""
    with app.db() as conn:
        search = dlqueue.create_download(conn, source="search", title="A")
        radar = dlqueue.create_download(conn, source="radar", title="B")
        album = dlqueue.create_download(conn, source="album", title="C")
        spotify = dlqueue.create_download(conn, source="spotify", title="D")
        explicit = dlqueue.create_download(conn, source="search", title="E", liked=True)
        rows = {row[0]: dict(row) for row in conn.execute(
            "SELECT id, liked FROM downloads WHERE id IN (?, ?, ?, ?, ?)",
            (search, radar, album, spotify, explicit)).fetchall()}
    assert rows[search]["liked"] == 0 and rows[radar]["liked"] == 0
    assert rows[album]["liked"] == 1 and rows[spotify]["liked"] == 1
    assert rows[explicit]["liked"] == 1


def test_a_search_job_leaves_the_track_out_of_the_library(app, fake_download, no_cover):
    job = make_job(app)
    downloader.process(app, job)

    track = track_row(app, job_row(app, job)["track_id"])
    assert track["liked"] == 0 and track["liked_at"] is None


def test_a_search_job_with_like_enters_the_library(app, client, fake_download, no_cover):
    status, out = client.post("/api/downloads", {"video_id": VIDEO, "title": TITLE, "artist": ARTIST,
                                                 "album": ALBUM, "duration": 3.0, "like": True})
    assert status == 200 and out["download"]["status"] == "queued"

    downloader.process(app, out["download"]["id"])

    track = track_row(app, job_row(app, out["download"]["id"])["track_id"])
    assert track["liked"] == 1 and track["liked_at"]


def test_an_album_job_likes_the_track(app, fake_download, no_cover):
    job = make_job(app, source="album")
    downloader.process(app, job)

    track = track_row(app, job_row(app, job)["track_id"])
    assert track["liked"] == 1 and track["liked_at"]


def test_a_job_never_unlikes_a_track_but_can_like_it(app, no_cover, monkeypatch, tmp_path):
    def boom(*args, **kwargs):
        raise AssertionError("download_audio must not run for a track already in the library")

    monkeypatch.setattr(downloader, "download_audio", boom)

    liked_file = tmp_path / "aime.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", liked_file)
    liked_id = add_track(app, liked_file, TITLE, ARTIST, ALBUM, yt_id=VIDEO)  # importé : aimé

    downloader.process(app, make_job(app, liked=False))
    assert track_row(app, liked_id)["liked"] == 1

    passing_file = tmp_path / "passage.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", passing_file)
    passing_id = add_track(app, passing_file, "Autre", ARTIST, ALBUM, yt_id="VIDEO2", source="search")
    assert track_row(app, passing_id)["liked"] == 0

    downloader.process(app, make_job(app, video_id="VIDEO2", title="Autre", liked=True))
    row = track_row(app, passing_id)
    assert row["liked"] == 1 and row["liked_at"]


def test_like_must_be_a_boolean(app, client):
    status, body = client.post("/api/downloads", {"video_id": VIDEO, "title": TITLE, "like": "yes"})
    assert status == 422 and body["error"]["code"] == "invalid_like"
    assert body["error"]["message"] == "like doit valoir true ou false."


def test_a_waiting_job_takes_the_like_that_comes_later(app, client):
    body = {"video_id": VIDEO, "title": TITLE, "artist": ARTIST}
    _, out = client.post("/api/downloads", body)
    job_id = out["download"]["id"]
    assert job_row(app, job_id)["liked"] == 0

    _, out = client.post("/api/downloads", {**body, "like": True})
    assert out["download"]["id"] == job_id
    assert job_row(app, job_id)["liked"] == 1

    _, out = client.post("/api/downloads", body)     # sans like : le job garde le sien
    assert job_row(app, job_id)["liked"] == 1


def test_a_database_from_an_older_schema_gets_the_liked_column(app):
    from melos import db

    with app.db() as conn:
        conn.execute("ALTER TABLE downloads DROP COLUMN liked")
    db.init(app.config.db_path)
    with app.db() as conn:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(downloads)").fetchall()}
    assert "liked" in columns


def test_a_job_from_before_the_column_falls_back_on_its_source(app, fake_download, no_cover):
    album_job = make_job(app, source="album", video_id="OLDALBUM", title="Titre d'album", artist="A")
    search_job = make_job(app, video_id="OLDSEARCH", title="Titre de passage", artist="B")
    with app.db() as conn:
        conn.execute("UPDATE downloads SET liked = NULL")

    downloader.process(app, album_job)
    downloader.process(app, search_job)

    assert track_row(app, job_row(app, album_job)["track_id"])["liked"] == 1
    assert track_row(app, job_row(app, search_job)["track_id"])["liked"] == 0


def test_sanitize_component():
    assert downloader.sanitize_component('AC/DC: "Live" ?') == "AC DC Live"
    assert downloader.sanitize_component("  .Points et espaces.  ") == "Points et espaces"
    assert downloader.sanitize_component("a" * 300) == "a" * 120
    assert downloader.sanitize_component("") == "Sans titre"
    assert downloader.sanitize_component("   ", "Artiste inconnu") == "Artiste inconnu"


# ---------------------------------------------------------------- resolution

def test_resolution_finds_nothing(app, monkeypatch, no_cover):
    monkeypatch.setattr("melos.search.resolve_track", lambda *a, **k: {"best": None, "needs_choice": False,
                                                                     "candidates": []})
    job = make_job(app, video_id=None)
    downloader.process(app, job)
    row = job_row(app, job)
    assert row["status"] == "error" and row["error"] == "Introuvable."
    assert row["attempts"] == 1


def test_choice_flow_then_choose(app, client, monkeypatch, no_cover, fake_download):
    candidates = [{"video_id": VIDEO, "title": TITLE, "artist": ARTIST, "album": ALBUM, "duration": 3.0,
                   "thumbnail": "/api/image?u=small", "thumbnail_raw": "https://i.ytimg.com/vi/big.jpg",
                   "score": 91, "reasons": [], "flags": []}]
    monkeypatch.setattr("melos.search.resolve_track",
                        lambda *a, **k: {"best": None, "needs_choice": True, "candidates": candidates})

    job = make_job(app, video_id=None)
    downloader.process(app, job)

    row = job_row(app, job)
    assert row["status"] == "choice" and row["video_id"] is None
    status, body = client.get(f"/api/downloads/{job}")
    assert status == 200 and body["download"]["status"] == "choice"
    assert body["download"]["candidates"][0]["video_id"] == VIDEO

    status, body = client.post(f"/api/downloads/{job}/choose", {"video_id": VIDEO})
    assert status == 200
    assert body["download"]["status"] == "queued" and body["download"]["video_id"] == VIDEO
    assert body["download"]["thumbnail"] == "https://i.ytimg.com/vi/big.jpg"
    assert body["download"]["candidates"] is None

    status, body = client.post(f"/api/downloads/{job}/choose", {"video_id": VIDEO})
    assert status == 409  # no longer waiting for a choice

    downloader.process(app, job)
    row = job_row(app, job)
    assert row["status"] == "done" and row["track_id"]


def test_resolution_uses_the_best_candidate(app, monkeypatch, no_cover, fake_download):
    seen = {}

    def fake_resolve(app_, title, artist, album, duration, isrc):
        seen.update(title=title, artist=artist, album=album, duration=duration, isrc=isrc)
        return {"best": {"video_id": VIDEO, "thumbnail_raw": "https://i.ytimg.com/vi/big.jpg"},
                "needs_choice": False, "candidates": []}

    monkeypatch.setattr("melos.search.resolve_track", fake_resolve)
    job = make_job(app, video_id=None, title="Monkeys", artist="Kevin", album=None, isrc="FRX001",
                   ref_duration=3.0, thumbnail=None)
    downloader.process(app, job)
    assert seen == {"title": "Monkeys", "artist": "Kevin", "album": None, "duration": 3.0, "isrc": "FRX001"}
    row = job_row(app, job)
    assert row["video_id"] == VIDEO and row["status"] == "done"
    assert row["thumbnail"] == "https://i.ytimg.com/vi/big.jpg"


def test_resolution_keeps_the_cover_the_job_already_has(app, monkeypatch, no_cover, fake_download):
    # Album and radar jobs carry the Deezer album art: every track of the album gets the same cover.
    monkeypatch.setattr("melos.search.resolve_track", lambda *a: {
        "best": {"video_id": VIDEO, "thumbnail_raw": "https://i.ytimg.com/vi/other.jpg"}, "needs_choice": False, "candidates": []})
    job = make_job(app, video_id=None, source="album", thumbnail="https://cdn-images.dzcdn.net/images/cover/x/1000x1000.jpg")
    downloader.process(app, job)
    assert job_row(app, job)["thumbnail"] == "https://cdn-images.dzcdn.net/images/cover/x/1000x1000.jpg"


# ---------------------------------------------------------------- errors

@pytest.mark.parametrize("message,expected", [
    ("ERROR: [youtube] X: Video unavailable", "Cette vidéo n’est plus disponible."),
    ("ERROR: [youtube] X: Private video. Sign in if you've been granted access",
     "Cette vidéo n’est plus disponible."),
    ("ERROR: unable to download video data: HTTP Error 403: Forbidden",
     "Le téléchargement a été refusé. Mettre à jour yt-dlp dans les réglages règle souvent le problème."),
    ("ERROR: <urlopen error [Errno 54] Connection reset by peer>", "Connexion perdue pendant le téléchargement."),
])
def test_error_messages(app, monkeypatch, no_cover, message, expected):
    def boom(app_, video_id, target_stem, progress):
        raise RuntimeError(message)

    monkeypatch.setattr(downloader, "download_audio", boom)
    job = make_job(app)
    downloader.process(app, job)
    row = job_row(app, job)
    assert row["status"] == "error" and row["error"] == expected
    assert row["attempts"] == 1 and row["progress"] == 0


def test_generic_error_keeps_the_cause_short(app, monkeypatch, no_cover):
    def boom(app_, video_id, target_stem, progress):
        raise RuntimeError("ERROR: something odd\nsecond line")

    monkeypatch.setattr(downloader, "download_audio", boom)
    job = make_job(app)
    downloader.process(app, job)
    assert job_row(app, job)["error"] == "Le téléchargement a échoué : something odd"


def test_non_aac_without_ffmpeg_is_a_readable_error(app, monkeypatch, no_cover):
    monkeypatch.setitem(app.tools, "ffmpeg", None)

    def fake(app_, video_id, target_stem, progress):
        path = str(target_stem) + ".webm"
        Path(path).write_bytes(b"opus-ish")
        return path

    monkeypatch.setattr(downloader, "download_audio", fake)
    job = make_job(app)
    downloader.process(app, job)
    row = job_row(app, job)
    assert row["status"] == "error" and row["error"] == "Aucune piste AAC disponible pour ce titre."
    assert not list((app.music_dir() / downloader.TEMP_DIR_NAME).iterdir())


# ---------------------------------------------------------------- progress

def test_progress_is_written_at_most_once_a_second(app, monkeypatch):
    written: list[float] = []
    monkeypatch.setattr(dlqueue, "update_download", lambda conn, did, **fields: written.append(fields["progress"]))
    clock = [100.0]
    monkeypatch.setattr(downloader.time, "monotonic", lambda: clock[0])

    progress = downloader.Progress(app, 1)
    for step in range(10):
        progress(step / 10)
    assert written == [0.0]

    clock[0] = 101.5
    progress(0.5)
    assert written == [0.0, 0.45]

    clock[0] = 103.0
    progress(1.0)
    assert written[-1] == downloader.PROGRESS_DOWNLOAD_MAX


# ---------------------------------------------------------------- yt-dlp call

def test_download_audio_options_and_js_retry(app, monkeypatch, tmp_path):
    import yt_dlp

    seen = []

    class FakeYDL:
        def __init__(self, options):
            self.options = options

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download=True):
            seen.append(self.options)
            if len(seen) == 1:
                raise yt_dlp.utils.DownloadError("ERROR: [youtube] nope")
            path = str(tmp_path / "out.m4a")
            Path(path).write_bytes(b"audio")
            return {"requested_downloads": [{"filepath": path}]}

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    app.tools["js_runtime"] = ("node", "/usr/local/bin/node")

    path = downloader.download_audio(app, VIDEO, str(tmp_path / "stem"), lambda fraction: None)

    assert path == str(tmp_path / "out.m4a")
    assert len(seen) == 2 and "js_runtimes" not in seen[0]
    assert seen[1]["js_runtimes"] == {"node": {"path": "/usr/local/bin/node"}}
    options = seen[0]
    assert options["format"] == "bestaudio[ext=m4a]/bestaudio[acodec^=mp4a]/bestaudio"
    assert options["outtmpl"].endswith(".%(ext)s") and options["noplaylist"] is True
    assert options["fixup"] == "never" and options["overwrites"] is True
    assert options["cachedir"].endswith("cache/yt-dlp") and options["progress_hooks"]


def test_download_audio_fails_without_a_js_runtime(app, monkeypatch, tmp_path):
    import yt_dlp

    seen = []

    class FakeYDL:
        def __init__(self, options):
            self.options = options

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download=True):
            seen.append(self.options)
            raise yt_dlp.utils.DownloadError("ERROR: [youtube] nope")

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    monkeypatch.setitem(app.tools, "js_runtime", None)

    with pytest.raises(yt_dlp.utils.DownloadError):
        downloader.download_audio(app, VIDEO, str(tmp_path / "stem"), lambda fraction: None)
    assert len(seen) == 1


# ---------------------------------------------------------------- queue

def test_search_jobs_go_before_batch_jobs(app):
    with app.db() as conn:
        batch = dlqueue.create_download(conn, source="spotify", title="Batch", artist="X")
        human = dlqueue.create_download(conn, source="search", title="Humain", artist="Y")
        other = dlqueue.create_download(conn, source="album", title="Album", artist="Z")
        assert downloader.next_job(conn)["id"] == human
        dlqueue.update_download(conn, human, status="downloading")
        assert downloader.next_job(conn)["id"] == batch

    with app.db() as conn:
        dlqueue.update_download(conn, batch, status="done")
        assert downloader.next_job(conn)["id"] == other
        dlqueue.update_download(conn, other, status="done")
        assert downloader.next_job(conn) is None


def test_crash_recovery_puts_inflight_jobs_back_in_the_queue(app):
    with app.db() as conn:
        searching = dlqueue.create_download(conn, source="search", title="A", status="searching")
        downloading = dlqueue.create_download(conn, source="spotify", title="B", status="downloading")
        processing = dlqueue.create_download(conn, source="album", title="C", status="processing")
        done = dlqueue.create_download(conn, source="album", title="D", status="done")

    assert downloader.reset_inflight(app) == 3
    for job_id in (searching, downloading, processing):
        row = job_row(app, job_id)
        assert row["status"] == "queued" and row["progress"] == 0
    assert job_row(app, done)["status"] == "done"


def test_worker_requeues_on_start_and_picks_the_job(app, monkeypatch):
    with app.db() as conn:
        job = dlqueue.create_download(conn, source="search", title="A", status="downloading")

    picked: list[tuple[int, str]] = []

    def fake_process(app_, job_id):
        picked.append((job_id, job_row(app_, job_id)["status"]))
        with app_.db() as conn:
            dlqueue.update_download(conn, job_id, status="done")

    monkeypatch.setattr(downloader, "process", fake_process)
    worker = downloader.DownloadWorker(app)
    worker.start()
    try:
        deadline = time.time() + 5
        while time.time() < deadline and not picked:
            time.sleep(0.02)
    finally:
        worker.stop()
        worker.join(3)
    assert not worker.is_alive()
    assert picked == [(job, "queued")]  # requeued before it was picked
    assert job_row(app, job)["status"] == "done"


# ---------------------------------------------------------------- routes

def test_create_download_route(app, client):
    body = {"video_id": VIDEO, "title": TITLE, "artist": ARTIST, "album": ALBUM, "duration": 180.5,
            "thumbnail": "https://i.ytimg.com/vi/x/hq.jpg"}
    status, out = client.post("/api/downloads", body)
    assert status == 200
    download = out["download"]
    assert download["status"] == "queued" and download["source"] == "search"
    assert download["video_id"] == VIDEO and download["progress"] == 0

    # The same video while its job is still queued: the same job comes back.
    status, again = client.post("/api/downloads", body)
    assert again["download"]["id"] == download["id"]

    with app.db() as conn:
        row = conn.execute("SELECT * FROM downloads WHERE id = ?", (download["id"],)).fetchone()
    assert row["ref_duration"] == 180.5


def test_create_download_route_already_in_library(app, client, tmp_path):
    f = tmp_path / "a.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", f)
    track_id = add_track(app, f, TITLE, ARTIST, ALBUM, yt_id=VIDEO)

    status, out = client.post("/api/downloads", {"video_id": VIDEO, "title": TITLE, "artist": ARTIST})
    assert status == 200
    assert out["download"]["status"] == "done"
    assert out["download"]["track_id"] == track_id
    assert out["download"]["track"]["id"] == track_id


def test_create_download_route_by_query(app, client):
    status, out = client.post("/api/downloads", {"query": "monkeys spinning monkeys"})
    assert status == 200
    assert out["download"]["status"] == "queued" and out["download"]["title"] == "monkeys spinning monkeys"
    assert out["download"]["video_id"] is None


def test_create_download_route_needs_a_target(client):
    status, body = client.post("/api/downloads", {})
    assert status == 422 and body["error"]["code"] == "video_required"


def test_download_scope_and_counters(app, client):
    with app.db() as conn:
        queued = dlqueue.create_download(conn, source="search", title="Q", video_id="v1")
        choosing = dlqueue.create_download(conn, source="search", title="C", video_id="v2", status="choice")
        dlqueue.update_download(conn, choosing, candidates=[{"video_id": "v2"}])
        failed = dlqueue.create_download(conn, source="spotify", title="E", status="error")
        dlqueue.create_download(conn, source="album", title="D", status="done")

    status, body = client.get("/api/downloads?scope=active")
    assert status == 200
    assert [d["id"] for d in body["items"]] == [queued, choosing]
    assert body["active"] == 1 and body["choice"] == 1 and body["errors"] == 1
    assert body["items"][1]["candidates"] == [{"video_id": "v2"}]
    assert "failed" not in body, "le badge ne transporte pas les listes de la page"

    status, body = client.get("/api/downloads?scope=recent")
    assert len(body["items"]) == 4 and body["items"][0]["title"] == "D"
    assert [d["id"] for d in body["failed"]] == [failed]
    assert body["failed_total"] == 1
    assert [d["id"] for d in body["choices"]] == [choosing]


def test_an_old_failure_stays_visible_beyond_fifty_recent_jobs(app, client):
    """Un échec ancien ne doit pas sortir de la page parce que cinquante jobs ont suivi."""
    with app.db() as conn:
        old = dlqueue.create_download(conn, source="album", title="Échec ancien", status="error")
        for i in range(60):
            dlqueue.create_download(conn, source="album", title=f"Déjà là {i}", status="done")

    _, body = client.get("/api/downloads?scope=recent")
    assert old not in [d["id"] for d in body["items"]], "hors des cinquante derniers"
    assert old in [d["id"] for d in body["failed"]], "mais toujours dans les échecs"


def test_download_detail_and_404(client):
    status, body = client.get("/api/downloads/9999")
    assert status == 404 and body["error"]["code"] == "download_not_found"


def test_retry_route(app, client):
    with app.db() as conn:
        job = dlqueue.create_download(conn, source="search", title="Q", video_id="v1", status="error")
        dlqueue.update_download(conn, job, error="Le téléchargement a échoué : boum", attempts=2)

    status, body = client.post(f"/api/downloads/{job}/retry")
    assert status == 200 and body["download"]["status"] == "queued" and body["download"]["error"] is None
    status, body = client.post(f"/api/downloads/{job}/retry")
    assert status == 409


def test_delete_route_cancels_then_forgets(app, client):
    with app.db() as conn:
        queued = dlqueue.create_download(conn, source="search", title="Q", video_id="v1")
        running = dlqueue.create_download(conn, source="search", title="R", video_id="v2", status="downloading")

    status, body = client.delete(f"/api/downloads/{queued}")
    assert status == 200 and body["cancelled"] is True
    assert job_row(app, queued)["status"] == "cancelled"

    status, body = client.delete(f"/api/downloads/{queued}")
    assert body["deleted"] is True
    assert client.get(f"/api/downloads/{queued}")[0] == 404

    status, body = client.delete(f"/api/downloads/{running}")
    assert status == 409 and job_row(app, running)["status"] == "downloading"


def test_clear_route(app, client):
    with app.db() as conn:
        dlqueue.create_download(conn, source="search", title="D", status="done")
        dlqueue.create_download(conn, source="search", title="E", status="error")
        dlqueue.create_download(conn, source="search", title="A", status="cancelled")
        dlqueue.create_download(conn, source="search", title="Q", video_id="v9")

    # « Effacer les réussis » n'emporte plus les échecs : c'est la correction demandée.
    status, body = client.post("/api/downloads/clear")
    assert status == 200 and body["cleared"] == 1
    _, recent = client.get("/api/downloads?scope=recent")
    assert len(recent["failed"]) == 2 and len(recent["items"]) == 3

    status, body = client.post("/api/downloads/clear?status=failed")
    assert status == 200 and body["cleared"] == 2
    _, recent = client.get("/api/downloads?scope=recent")
    assert recent["failed"] == [] and len(recent["items"]) == 1

    status, body = client.post("/api/downloads/clear?status=all")
    assert status == 200 and body["cleared"] == 0
    status, body = client.post("/api/downloads/clear?status=inconnu")
    assert status == 422 and body["error"]["code"] == "clear_status_invalid"


def test_batch_adds_existing_tracks_to_the_playlist(app, client, tmp_path):
    f = tmp_path / "a.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", f)
    track_id = add_track(app, f, "Aube", "Les Fixtures", "Premier Disque")

    body = {"source": "spotify", "playlist_name": "Import Spotify", "items": [
        {"title": "Aube", "artist": "Les Fixtures", "album": "Premier Disque", "duration": 3},
        {"title": "Brume", "artist": "Les Fixtures", "album": "Premier Disque", "duration": 4, "isrc": "frx001"},
    ]}
    status, out = client.post("/api/downloads/batch", body)
    assert status == 200
    assert out["queued"] == 1 and out["already_in_library"] == 1 and len(out["download_ids"]) == 1
    assert out["playlist_id"]

    with app.db() as conn:
        assert playlists.track_ids(conn, out["playlist_id"]) == [track_id]
        download = dlqueue.get_download(conn, out["download_ids"][0])
    assert download["source"] == "spotify" and download["status"] == "queued"
    assert download["playlist_id"] == out["playlist_id"]
    with app.db() as conn:
        row = conn.execute("SELECT * FROM downloads WHERE id = ?", (out["download_ids"][0],)).fetchone()
    assert row["isrc"] == "FRX001" and row["ref_duration"] == 4.0


def test_batch_uses_an_existing_playlist(app, client):
    with app.db() as conn:
        pid = playlists.create(conn, "Déjà là")
    status, out = client.post("/api/downloads/batch", {"source": "spotify", "playlist_id": pid,
                                                       "items": [{"title": "X", "artist": "Y"}]})
    assert status == 200 and out["playlist_id"] == pid
    status, body = client.post("/api/downloads/batch", {"source": "spotify", "playlist_id": 424242,
                                                        "items": [{"title": "X"}]})
    assert status == 404


def test_batch_limits(client):
    status, body = client.post("/api/downloads/batch", {"source": "nope", "items": [{"title": "X"}]})
    assert status == 422 and body["error"]["code"] == "source_invalid"
    status, body = client.post("/api/downloads/batch", {"source": "spotify", "items": []})
    assert status == 422 and body["error"]["code"] == "items_empty"
    status, body = client.post("/api/downloads/batch", {"source": "spotify", "items": "nope"})
    assert status == 422 and body["error"]["code"] == "items_invalid"
    too_many = [{"title": f"T{i}"} for i in range(2001)]
    status, body = client.post("/api/downloads/batch", {"source": "spotify", "items": too_many})
    assert status == 422 and body["error"]["code"] == "batch_too_large"


def test_album_download_route(app, client):
    album = {"id": 42, "title": "Premier Disque", "artist": "Les Fixtures", "year": 2019, "tracks": [
        {"title": "Aube", "artist": "Les Fixtures", "album": "Premier Disque", "duration": 3, "isrc": "A1"},
        {"title": "Brume", "artist": "Les Fixtures", "album": "Premier Disque", "duration": 4, "isrc": "A2"},
    ]}

    class FakeDeezer:
        def album(self, album_id):
            return album if album_id == 42 else None

    app.deezer = FakeDeezer()
    status, out = client.post("/api/albums/download", {"deezer_album_id": 42})
    assert status == 200 and out["queued"] == 2 and out["playlist_id"] is None
    with app.db() as conn:
        rows = [dict(conn.execute("SELECT * FROM downloads WHERE id = ?", (i,)).fetchone())
                for i in out["download_ids"]]
    assert {r["source"] for r in rows} == {"album"}
    assert [r["title"] for r in rows] == ["Aube", "Brume"]

    status, body = client.post("/api/albums/download", {"deezer_album_id": 7})
    assert status == 502 and body["error"]["code"] == "deezer_unavailable"

    status, body = client.post("/api/albums/download", {"deezer_album_id": "x"})
    assert status == 422 and body["error"]["code"] == "album_id_invalid"


def test_no_provable_version_opens_a_listened_choice_without_storing_anything(app, monkeypatch, no_cover):
    """Mesuré sur « Menace » (PNL, 3 min 08) : le seul envoi de YouTube Music dure 2 min 51.
    L'app ne garde rien toute seule, mais propose la version à l'écoute et laisse trancher."""
    wrong = [{"video_id": "bad", "title": "Menace", "artist": "PNL", "album": "Deux frères",
              "duration": 171, "score": 55, "reasons": [], "flags": []}]
    monkeypatch.setattr("melos.search.resolve_track",
                        lambda *a, **k: {"best": wrong[0], "needs_choice": True, "candidates": wrong,
                                         "verifiable": False, "reference_duration": 188})
    job = make_job(app, video_id=None)
    downloader.process(app, job)

    row = job_row(app, job)
    assert row["status"] == "choice"
    assert row["video_id"] is None and row["track_id"] is None
    assert row["error"] is None
    candidates = json.loads(row["candidates"])
    assert len(candidates) == 1
    assert candidates[0]["unverified"] is True and candidates[0]["video_id"] == "bad"
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0] == 0


def test_an_unverifiable_refusal_proposes_three_versions_at_most(app, monkeypatch, no_cover):
    """La page montre les trois versions les plus proches, pas les cinq classées."""
    five = [{"video_id": f"v{i}", "title": "Menace", "artist": "PNL", "duration": 170 + i,
             "score": 55 - i, "reasons": [], "flags": []} for i in range(5)]
    monkeypatch.setattr("melos.search.resolve_track",
                        lambda *a, **k: {"best": five[0], "needs_choice": True, "candidates": five,
                                         "verifiable": False, "reference_duration": 188})
    job = make_job(app, video_id=None)
    downloader.process(app, job)
    candidates = json.loads(job_row(app, job)["candidates"])
    assert [c["video_id"] for c in candidates] == ["v0", "v1", "v2"]
    assert all(c["unverified"] for c in candidates)


def test_a_verifiable_candidate_still_opens_the_choice(app, monkeypatch, no_cover):
    right = [{"video_id": "good", "title": "Menace", "artist": "PNL", "duration": 188, "score": 70,
              "reasons": [], "flags": []}]
    monkeypatch.setattr("melos.search.resolve_track",
                        lambda *a, **k: {"best": right[0], "needs_choice": True, "candidates": right,
                                         "verifiable": True, "reference_duration": 188})
    job = make_job(app, video_id=None)
    downloader.process(app, job)
    assert job_row(app, job)["status"] == "choice"


def test_a_refusal_with_candidates_is_not_remembered_as_unavailable(app, monkeypatch, no_cover):
    """Des versions existent mais aucune n’est encore prouvable : la ligne reste réessayable.

    Mesuré le 7 décembre 2026 : quinze titres de « Deux frères » se sont retrouvés grisés parce que
    leur clip officiel dure une minute de plus que la piste d’album. Un morceau présent sur la
    plateforme ne doit pas être retenu comme introuvable pour une semaine.
    """
    weak = [{"video_id": "clip", "title": "Autre monde (Clip Vidéo)", "artist": "PNL",
             "duration": 333, "score": 61, "reasons": [], "flags": []}]
    monkeypatch.setattr("melos.search.resolve_track",
                        lambda *a, **k: {"best": weak[0], "needs_choice": True, "candidates": weak,
                                         "verifiable": False, "absent": False,
                                         "reference_duration": 281})
    job = make_job(app, video_id=None)
    downloader.process(app, job)

    row = job_row(app, job)
    assert row["status"] == "choice"
    assert json.loads(row["candidates"])[0]["unverified"] is True
    with app.db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM unavailable_tracks").fetchone()[0] == 0


def test_a_search_that_finds_nobody_is_remembered(app, monkeypatch, no_cover):
    """Là, la recherche n’a ramené personne : le constat se retient, la ligne se grisera."""
    monkeypatch.setattr("melos.search.resolve_track",
                        lambda *a, **k: {"best": None, "needs_choice": True, "candidates": [],
                                         "verifiable": False, "absent": True,
                                         "reference_duration": 188})
    job = make_job(app, video_id=None, title="Menace", artist="PNL")
    downloader.process(app, job)

    assert job_row(app, job)["status"] == "error"
    with app.db() as conn:
        rows = conn.execute("SELECT title_key, artist_key FROM unavailable_tracks").fetchall()
    assert [(r["title_key"], r["artist_key"]) for r in rows] == [("menace", "pnl")]


def test_the_bot_refusal_keeps_its_sentence():
    """Le refus de l’adresse garde sa phrase, même si la file ne l’écrit plus sur le titre (C-52)."""
    assert downloader.user_message("ERROR: [youtube] X: Sign in to confirm you’re not a bot. Use --cookies") == (
        "Le téléchargement demande une vérification. Réessaie plus tard ou mets à jour yt-dlp dans les réglages.")
