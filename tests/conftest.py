"""Shared test fixtures: repository paths and audio fixture folders (zero SQLite, zero HTTP server)."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def audio_dir(tmp_path):
    """A folder with fixture files: two albums (m4a+mp3, flac) and one unsupported opus."""
    d = tmp_path / "import"
    (d / "Les Fixtures" / "Premier Disque").mkdir(parents=True)
    (d / "Autre Groupe").mkdir(parents=True)
    shutil.copy(FIXTURES / "tone-a.m4a", d / "Les Fixtures" / "Premier Disque" / "01 Aube.m4a")
    shutil.copy(FIXTURES / "tone-b.mp3", d / "Les Fixtures" / "Premier Disque" / "02 Brume.mp3")
    shutil.copy(FIXTURES / "cover.jpg", d / "Les Fixtures" / "Premier Disque" / "cover.jpg")
    shutil.copy(FIXTURES / "tone-c.flac", d / "Autre Groupe" / "Cime.flac")
    shutil.copy(FIXTURES / "tone-d.opus", d / "Autre Groupe" / "Ignore.opus")
    return d
