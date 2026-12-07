"""Le générateur de bibliothèque de démonstration : il écrit exactement les titres demandés.

La mesure d’import de `docs/perf.md` §5 repose sur ce compte : `--tracks 500` doit écrire 500 titres,
dans des albums de quatre pistes comme la bibliothèque des captures, sinon le débit rapporté ne veut
rien dire.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _generator():
    spec = importlib.util.spec_from_file_location("qa_library", ROOT / "scripts" / "qa_library.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_default_library_is_unchanged():
    """Sans `--tracks`, la bibliothèque des captures reste les trente-deux titres d’origine."""
    qa = _generator()
    assert qa.entries(32) == qa.LIBRARY


def test_requested_track_count_is_exactly_written():
    qa = _generator()
    for wanted in (1, 3, 32, 33, 50, 500):
        albums = qa.entries(wanted)
        assert sum(len(album[4]) for album in albums) == wanted, wanted


def test_extra_albums_stay_album_shaped():
    """Au delà des huit albums d’origine, chaque album ajouté a quatre pistes et un titre."""
    qa = _generator()
    extra = qa.entries(500)[len(qa.LIBRARY):]
    assert extra
    assert all(len(album[4]) == 4 for album in extra)
    assert all(album[0] and album[1] for album in extra)
    assert len({album[1] for album in extra}) == len(extra)  # un nom d’album par album
