"""Niveau sonore mesuré (A10) : lecture d’ebur128, gain borné, mesure en tâche de fond.

Aucun test ne lance un vrai ffmpeg pour mesurer un lot : `loudness.measure` est remplacé, sauf
le test qui lit réellement la fixture quand ffmpeg est installé (sauté sinon). La sortie
d’ebur128 collée ici a été capturée sur `tests/fixtures/tone-a.m4a` avec ffmpeg 9.0.1.
"""
from __future__ import annotations

import os
import shutil

import pytest

from conftest import FIXTURES, add_track
from melos import library, loudness, models, scheduler, settings

# Sortie réelle : ffmpeg -nostats -hide_banner -i tone-a.m4a -af ebur128=framelog=quiet -f null -
EBUR128_TONE_A = """
[Parsed_ebur128_0 @ 0x600003068000] Summary:

  Integrated loudness:
    I:         -21.8 LUFS
    Threshold: -31.8 LUFS

  Loudness range:
    LRA:        20.0 LU
    Threshold: -41.8 LUFS
    LRA low:   -41.8 LUFS
    LRA high:  -21.8 LUFS
[out#0/null @ 0x600003260840] video:0KiB audio:258KiB subtitle:0KiB other streams:0KiB global headers:0KiB muxing overhead: unknown
"""

# Un silence (anullsrc de 3 s) : ffmpeg y mesure -70.0 LUFS, c’est-à-dire aucun niveau.
EBUR128_SILENCE = """
  Integrated loudness:
    I:         -70.0 LUFS
    Threshold:   0.0 LUFS
"""


def _set_loudness(app, track_id: int, value: float | None) -> None:
    with app.db() as conn:
        conn.execute("UPDATE tracks SET loudness = ?, loudness_at = ? WHERE id = ?",
                     (value, "2026-12-07T10:00:00Z", track_id))


def _stored(app, track_id: int) -> dict:
    with app.db() as conn:
        return dict(conn.execute("SELECT * FROM tracks WHERE id = ?", (track_id,)).fetchone())


def _tracks(app, tmp_path, count: int) -> list[int]:
    ids = []
    for index in range(count):
        path = tmp_path / f"tone-{index}.m4a"
        shutil.copy(FIXTURES / "tone-a.m4a", path)
        ids.append(add_track(app, path, f"Titre {index}", "Les Fixtures"))
    return ids


def _fake_measure(monkeypatch, value: float | None = -18.0) -> list[str]:
    """Remplace la mesure par une valeur fixe et rend la liste des chemins mesurés."""
    seen: list[str] = []

    def fake(path, ffmpeg=None):
        seen.append(str(path))
        return value

    monkeypatch.setattr(loudness, "measure", fake)
    return seen


# ---------------------------------------------------------------- lecture d’ebur128

def test_parse_lufs_reads_the_integrated_level():
    assert loudness.parse_lufs(EBUR128_TONE_A) == -21.8


def test_parse_lufs_treats_silence_and_unreadable_output_as_none():
    assert loudness.parse_lufs(EBUR128_SILENCE) is None            # -70 LUFS : du silence
    assert loudness.parse_lufs("    I:          -inf LUFS") is None  # -inf n’est pas un nombre
    assert loudness.parse_lufs("ffmpeg: No such file or directory") is None
    assert loudness.parse_lufs("") is None
    assert loudness.parse_lufs(None) is None


def test_measure_returns_none_when_ffmpeg_is_missing():
    assert loudness.measure(FIXTURES / "tone-a.m4a", "/nonexistent/ffmpeg") is None


@pytest.mark.skipif(loudness.find_ffmpeg() is None, reason="ffmpeg absent de ce Mac")
def test_measure_reads_a_real_file():
    assert loudness.measure(FIXTURES / "tone-a.m4a") == pytest.approx(-21.8, abs=0.2)


# ---------------------------------------------------------------- gain

def test_gain_attenuates_loud_tracks_and_never_amplifies():
    # -10 LUFS est 6 dB au-dessus de la cible : moitié de volume.
    assert loudness.gain(-10.0) == pytest.approx(10 ** (-6 / 20), abs=1e-6)
    # Plus doux que la cible : aucun gain, jamais d’amplification.
    assert loudness.gain(-21.8) == 1.0
    assert loudness.gain(-40.0) == 1.0


def test_gain_is_one_for_silence_and_unmeasured_tracks():
    assert loudness.gain(None) == 1.0
    assert loudness.gain(-70.0) == 1.0
    assert loudness.gain(float("nan")) == 1.0
    assert loudness.gain(float("-inf")) == 1.0


def test_gain_has_a_floor():
    # Très fort : 16 dB au-dessus de la cible donnerait 0.16, le plancher le retient à 0.25.
    assert loudness.gain(0.0) == loudness.MIN_GAIN == 0.25
    assert loudness.gain(-8.0) > loudness.MIN_GAIN


# ---------------------------------------------------------------- mesure en tâche de fond

def test_scheduler_measures_a_batch_then_nothing(app, tmp_path, monkeypatch):
    ids = _tracks(app, tmp_path, 3)
    app.tools["ffmpeg"] = "/fake/ffmpeg"
    seen = _fake_measure(monkeypatch)

    scheduler.Scheduler(app)._loudness()

    assert sorted(seen) == sorted(str(tmp_path / f"tone-{i}.m4a") for i in range(3))
    for track_id in ids:
        row = _stored(app, track_id)
        assert row["loudness"] == -18.0
        assert row["loudness_at"]

    seen.clear()
    scheduler.Scheduler(app)._loudness()
    assert seen == []          # tout est mesuré : aucun appel à ffmpeg


def test_a_batch_is_bounded(app, tmp_path, monkeypatch):
    _tracks(app, tmp_path, loudness.BATCH + 2)
    app.tools["ffmpeg"] = "/fake/ffmpeg"
    seen = _fake_measure(monkeypatch)
    assert loudness.measure_pending(app) == loudness.BATCH
    assert len(seen) == loudness.BATCH


def test_a_failed_measure_is_stamped_and_not_retried(app, tmp_path, monkeypatch):
    track_id = _tracks(app, tmp_path, 1)[0]
    app.tools["ffmpeg"] = "/fake/ffmpeg"
    seen = _fake_measure(monkeypatch, value=None)

    assert loudness.measure_pending(app) == 1
    row = _stored(app, track_id)
    assert row["loudness"] is None and row["loudness_at"]

    seen.clear()
    assert loudness.measure_pending(app) == 0
    assert seen == []


def test_nothing_is_measured_without_ffmpeg(app, tmp_path, monkeypatch):
    _tracks(app, tmp_path, 2)
    app.tools["ffmpeg"] = None
    seen = _fake_measure(monkeypatch)
    assert loudness.measure_pending(app) == 0
    assert seen == []


def test_a_missing_file_is_skipped_and_left_for_later(app, tmp_path, monkeypatch):
    track_id = add_track(app, tmp_path / "absent.m4a", "Absent", "Les Fixtures")
    app.tools["ffmpeg"] = "/fake/ffmpeg"
    seen = _fake_measure(monkeypatch)
    assert loudness.measure_pending(app) == 0
    assert seen == []
    assert _stored(app, track_id)["loudness_at"] is None


def test_a_changed_file_is_measured_again(app, tmp_path, monkeypatch):
    folder = tmp_path / "import"
    folder.mkdir()
    path = folder / "Aube.m4a"
    shutil.copy(FIXTURES / "tone-a.m4a", path)
    library.import_folder(app, str(folder))
    app.tools["ffmpeg"] = "/fake/ffmpeg"
    _fake_measure(monkeypatch)
    assert loudness.measure_pending(app) == 1
    with app.db() as conn:
        track_id = int(conn.execute("SELECT id FROM tracks").fetchone()[0])
    assert _stored(app, track_id)["loudness"] == -18.0

    # Le fichier est remplacé (re-téléchargé, ré-encodé) : sa mesure ne vaut plus rien.
    stat = path.stat()
    os.utime(path, (stat.st_atime + 30, stat.st_mtime + 30))
    library.import_folder(app, str(folder))

    row = _stored(app, track_id)
    assert row["loudness"] is None and row["loudness_at"] is None
    assert loudness.measure_pending(app) == 1


# ---------------------------------------------------------------- contrat

def test_track_carries_its_gain(app, tmp_path):
    track_id = add_track(app, tmp_path / "tone.m4a", "Aube", "Les Fixtures")
    with app.db() as conn:
        assert models.get_track(conn, track_id)["gain"] == 1.0
    _set_loudness(app, track_id, -10.0)
    with app.db() as conn:
        assert models.get_track(conn, track_id)["gain"] == pytest.approx(10 ** (-6 / 20), abs=1e-6)


def test_normalize_volume_is_on_by_default_and_can_be_turned_off(app, client):
    assert settings.get_settings(app)["normalize_volume"] is True
    status, body = client.patch("/api/settings", {"normalize_volume": False})
    assert status == 200
    assert body["normalize_volume"] is False
    with app.db() as conn:
        assert settings.normalize_volume(conn) is False
    status, body = client.patch("/api/settings", {"normalize_volume": True})
    assert status == 200 and body["normalize_volume"] is True
