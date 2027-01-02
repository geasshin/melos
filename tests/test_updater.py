"""Tests unitaires de melos/updater.py (mises à jour Melos.app et yt-dlp, sans réseau)."""
from __future__ import annotations

import hashlib
import io
import json
import os
import time
import zipfile
from pathlib import Path

import pytest

from melos import updater


def test_parse_version_handles_v_prefix_and_prerelease():
    assert updater.parse_version("v0.5.8") == (0, 5, 8)
    assert updater.parse_version("0.5.9-beta.1") == (0, 5, 9)
    assert updater.parse_version("0.5.10") > updater.parse_version("0.5.9")
    assert updater.parse_version("") == ()


def test_same_release_ignores_zero_padding():
    assert updater._same_release("2026.12.06", "2026.12.6") is True
    assert updater._same_release("v2026.12.6", "2026.12.06") is True
    assert updater._same_release("2026.12.06", "2026.12.07") is False
    assert updater._same_release(None, "2026.12.6") is False


def test_check_app_update_caches_and_preserves_cache_on_error(tmp_path: Path, monkeypatch):
    calls = {"n": 0}

    def fake_fetch():
        calls["n"] += 1
        return {
            "tag_name": "v9.9.9",
            "html_url": "https://github.com/geasshin/melos/releases/tag/v9.9.9",
            "body": "Notes de test",
            "published_at": "2027-01-01T10:00:00Z",
            "assets": [{"name": "Melos-9.9.9-macos.zip", "browser_download_url": "https://example.invalid/a.zip"}],
        }

    monkeypatch.setattr(updater, "_fetch_release", fake_fetch)
    first = updater.check_app_update(tmp_path, force=True)
    assert first["available"] is True
    assert first["latest"] == "v9.9.9"
    assert first["error"] is None
    assert calls["n"] == 1

    # Fresh cache avoids second network call
    second = updater.check_app_update(tmp_path, force=False)
    assert second["latest"] == "v9.9.9"
    assert calls["n"] == 1

    # Network error preserves previously known latest tag
    def fail_fetch():
        raise updater.UpdateError("GitHub indisponible.")

    monkeypatch.setattr(updater, "_fetch_release", fail_fetch)
    errored = updater.check_app_update(tmp_path, force=True)
    assert errored["latest"] == "v9.9.9"
    assert errored["available"] is True
    assert errored["error"] == "GitHub indisponible."


def test_install_app_update_refuses_outside_bundle(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("MELOS_BUNDLE", raising=False)
    with pytest.raises(updater.UpdateError, match="Melos.app"):
        updater.install_app_update(tmp_path)


def test_cleanup_workdirs_removes_readonly_trees(tmp_path: Path):
    work = tmp_path / "cache" / "melos-update-old"
    nested = work / "bundle"
    nested.mkdir(parents=True)
    (nested / "file.txt").write_text("x", encoding="utf-8")
    os.chmod(nested, 0o500)
    os.chmod(work, 0o500)
    old_ts = time.time() - 7200
    os.utime(work, (old_ts, old_ts))

    updater.cleanup_workdirs(tmp_path)
    assert not work.exists()


def _make_wheel(pkg_dir: str, version: str, filename: str = "version.py", content: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr(f"{pkg_dir}/{filename}", content or f'__version__ = "{version}"\n')
        zf.writestr(f"{pkg_dir}-{version}.dist-info/METADATA", f"Metadata-Version: 2.1\nName: {pkg_dir}\nVersion: {version}\n")
    return buf.getvalue()


def test_install_wheel_extracts_and_rejects_path_traversal(tmp_path: Path):
    pylib = tmp_path / "pylib"
    wheel = _make_wheel("yt_dlp", "2027.01.01")
    updater._install_wheel(pylib, "yt-dlp", wheel)
    assert updater._installed_version(pylib, "yt_dlp") == "2027.01.01"

    bad = io.BytesIO()
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("../escape.txt", "boom")
    with pytest.raises(updater.UpdateError, match="invalide"):
        updater._install_wheel(pylib, "yt-dlp", bad.getvalue())


def test_update_ytdlp_installs_and_records_timestamp(tmp_path: Path, monkeypatch):
    wheel = _make_wheel("yt_dlp", "2099.01.01")
    digest = hashlib.sha256(wheel).hexdigest()
    ejs = _make_wheel("yt_dlp_ejs", "1.0.0")
    ejs_digest = hashlib.sha256(ejs).hexdigest()

    def fake_pypi(pkg: str):
        if pkg == "yt-dlp":
            return "2099.01.01", "https://example.invalid/yt_dlp.whl", digest
        return "1.0.0", "https://example.invalid/ejs.whl", ejs_digest

    def fake_bytes(url: str, sha: str):
        return wheel if "yt_dlp.whl" in url else ejs

    monkeypatch.setattr(updater, "_pypi_release", fake_pypi)
    monkeypatch.setattr(updater, "_wheel_bytes", fake_bytes)

    res = updater.update_ytdlp(tmp_path)
    assert res["ok"] is True
    assert res["updated"] is True
    assert res["status"]["installed"] == "2099.01.01"
    assert res["status"]["updated_at"] is not None
    state = json.loads((tmp_path / "update.json").read_text(encoding="utf-8"))
    assert "ytdlp_updated_at" in state


def test_macos_shell_never_deadlocks_terminate_on_dispatch_main():
    """Garde-fou contre le deadlock AppKit/GCD lors de la mise à jour (0.5.9-0.5.11).

    Appeler NSApp.terminate(nil) depuis DispatchQueue.main tandis que
    applicationShouldTerminate répond .terminateLater bloque la file principale
    GCD (et donc NSApp.reply(toApplicationShouldTerminate:), resolveJSON, ⌘Q).
    """
    import re

    swift = (Path(__file__).resolve().parent.parent / "desktop" / "MelosApp.swift").read_text(encoding="utf-8")
    assert not re.search(
        r"DispatchQueue\.main\.[^{]*\{[^}]*NSApp\.terminate\(", swift, re.DOTALL
    ), "NSApp.terminate ne doit jamais être appelé depuis DispatchQueue.main"
    assert not re.search(
        r"DispatchQueue\.main\.[^{]*\{[^}]*reply\(toApplicationShouldTerminate:", swift, re.DOTALL
    ), "NSApp.reply(toApplicationShouldTerminate:) ne doit pas dépendre de DispatchQueue.main"
    assert "CFRunLoopPerformBlock" in swift
    assert "RunLoop.main.add(" in swift

