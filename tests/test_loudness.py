"""Niveau sonore mesuré : lecture d’ebur128, gain borné et mesure sur fixture réelle."""
from __future__ import annotations

import shutil

import pytest

from conftest import FIXTURES
from melos import loudness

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

EBUR128_SILENCE = """
  Integrated loudness:
    I:         -70.0 LUFS
    Threshold:   0.0 LUFS
"""


def test_parse_lufs_reads_the_integrated_level():
    assert loudness.parse_lufs(EBUR128_TONE_A) == -21.8
    assert loudness.parse_lufs(EBUR128_TONE_A.encode("utf-8")) == -21.8


def test_parse_lufs_treats_silence_and_unreadable_output_as_none():
    assert loudness.parse_lufs(EBUR128_SILENCE) is None
    assert loudness.parse_lufs("") is None
    assert loudness.parse_lufs(None) is None
    assert loudness.parse_lufs("pas un résumé du tout") is None
    assert loudness.parse_lufs("    I: -inf LUFS\n") is None


def test_measure_returns_none_when_ffmpeg_is_missing(monkeypatch):
    monkeypatch.setattr(loudness, "find_ffmpeg", lambda: None)
    assert loudness.measure(FIXTURES / "tone-a.m4a", ffmpeg=None) is None


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg absent")
def test_measure_reads_a_real_file():
    value = loudness.measure(FIXTURES / "tone-a.m4a", ffmpeg=shutil.which("ffmpeg"))
    assert value is not None
    assert -60.0 < value < 0.0


def test_gain_attenuates_loud_tracks_and_never_amplifies():
    assert loudness.gain(-16.0) == 1.0
    assert loudness.gain(-22.0) == 1.0
    assert round(loudness.gain(-10.0), 3) == round(10 ** (-6 / 20), 3)
    assert loudness.gain(-10.0) < 1.0


def test_gain_is_one_for_silence_and_unmeasured_tracks():
    assert loudness.gain(None) == 1.0
    assert loudness.gain(-70.0) == 1.0
    assert loudness.gain(float("nan")) == 1.0
    assert loudness.gain("oops") == 1.0


def test_gain_has_a_floor():
    assert loudness.gain(20.0) == loudness.MIN_GAIN
    assert loudness.gain(100.0) == loudness.MIN_GAIN
