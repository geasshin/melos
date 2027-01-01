"""Native macOS updater for Melos.app (GitHub Releases) and yt-dlp (PyPI wheels into pylib/).

Zero SQLite, zero HTTP server. Called by the macOS shell (`desktop/MelosApp.swift`) via:
    python3 -m melos.updater check [--force]
    python3 -m melos.updater install
    python3 -m melos.updater ytdlp-status
    python3 -m melos.updater ytdlp-update

All commands print a single JSON object on stdout.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

from . import __version__
from .config import default_data_dir

log = logging.getLogger("melos.updater")

REPO = "geasshin/melos"
API_BASE = "https://api.github.com"
PYPI_BASE = "https://pypi.org/pypi"
OWNER_AGENT = "Melos (personal music library; mise à jour)"
STATE_FILE = "update.json"
CACHE_SECONDS = 6 * 3600
REFRESH_AFTER = 30 * 60
MAX_ZIP_BYTES = 200 * 1024 * 1024
MAX_WHEEL_BYTES = 40 * 1024 * 1024
PACKAGES = {"yt-dlp": "yt_dlp", "yt-dlp-ejs": "yt_dlp_ejs"}


class UpdateError(RuntimeError):
    """Error whose message is ready to display in French."""


# ---------------------------------------------------------------- helpers

def parse_version(text: str) -> tuple[int, ...]:
    cleaned = str(text or "").strip().lstrip("vV")
    parts: list[int] = []
    for chunk in cleaned.split("-", 1)[0].split("."):
        digits = "".join(ch for ch in chunk if ch.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts)


def current_version() -> str:
    return __version__


def is_bundled() -> bool:
    return os.environ.get("MELOS_BUNDLE") == "1"


def app_bundle_path() -> Path | None:
    raw = os.environ.get("MELOS_APP_PATH", "")
    if raw and Path(raw).is_dir():
        return Path(raw).resolve()
    return None


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _state_path(data_dir: Path) -> Path:
    return Path(data_dir) / STATE_FILE


def _read_state(data_dir: Path) -> dict[str, Any]:
    try:
        raw = _state_path(data_dir).read_text(encoding="utf-8")
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_state(data_dir: Path, data: dict[str, Any]) -> None:
    path = _state_path(data_dir)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, path)
    except OSError as exc:
        log.warning("update state not saved: %s", exc)


def _http_get(url: str, timeout: float = 12, max_bytes: int = MAX_ZIP_BYTES,
              headers: dict[str, str] | None = None) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"User-Agent": OWNER_AGENT, **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status), resp.read(max_bytes + 1)
    except urllib.error.HTTPError as exc:
        return int(exc.code), b""
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise UpdateError("Le serveur de mise à jour ne répond pas. Vérifie la connexion et réessaie.") from exc


def _remove_tree(path: Path) -> None:
    def retry(func, target, _exc):
        try:
            parent = os.path.dirname(target)
            if parent:
                os.chmod(parent, 0o700)
            if os.path.isdir(target) and not os.path.islink(target):
                os.chmod(target, 0o700)
            func(target)
        except OSError:
            pass

    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, onexc=retry)
    else:
        path.unlink(missing_ok=True)


def cleanup_workdirs(data_dir: Path, max_age_seconds: int = 3600) -> None:
    cache_dir = Path(data_dir) / "cache"
    if not cache_dir.is_dir():
        return
    now = time.time()
    try:
        for entry in cache_dir.glob("melos-update-*"):
            try:
                if now - entry.stat().st_mtime > max_age_seconds:
                    _remove_tree(entry)
            except OSError:
                continue
    except OSError as exc:
        log.info("cleanup of update folders failed: %s", exc)


# ---------------------------------------------------------------- Melos.app updates (GitHub Releases)

def _asset(release: dict[str, Any], suffix: str) -> dict[str, Any] | None:
    for item in release.get("assets") or []:
        name = str(item.get("name") or "")
        if name.endswith(suffix):
            return item
    return None


def _clean_notes(body: str) -> str:
    lines = [line.strip() for line in str(body or "").splitlines()]
    kept = [line for line in lines if line and not line.startswith("<!--")]
    return "\n".join(kept)[:1200]


def _fetch_release() -> dict[str, Any]:
    url = f"{API_BASE}/repos/{REPO}/releases/latest"
    status, body = _http_get(url, timeout=10, max_bytes=2 * 1024 * 1024, headers={"Accept": "application/vnd.github+json"})
    if status == 404:
        raise UpdateError("Aucune release trouvée sur GitHub.")
    if status != 200:
        raise UpdateError(f"GitHub a répondu {status}. Réessaie plus tard.")
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise UpdateError("La réponse de GitHub est illisible.") from exc
    if not isinstance(data, dict) or not data.get("tag_name"):
        raise UpdateError("La réponse de GitHub est incomplète.")
    return data


def _format_app_state(cached: dict[str, Any], error: str | None = None) -> dict[str, Any]:
    cur = current_version()
    latest = str(cached.get("latest") or "")
    available = bool(latest and parse_version(latest) > parse_version(cur))
    return {
        "current": cur,
        "latest": latest or cur,
        "available": available,
        "url": cached.get("url"),
        "notes": cached.get("notes") or "",
        "published_at": cached.get("published_at"),
        "checked_at": cached.get("checked_at"),
        "bundled": is_bundled(),
        "error": error if error is not None else cached.get("error"),
    }


def check_app_update(data_dir: Path, force: bool = False) -> dict[str, Any]:
    data_dir = Path(data_dir)
    cached = _read_state(data_dir)
    checked_ts = float(cached.get("checked_at_ts") or 0)
    ttl = REFRESH_AFTER if not force else 0
    if not force and checked_ts and (time.time() - checked_ts) < ttl:
        return _format_app_state(cached)
    try:
        release = _fetch_release()
    except UpdateError as exc:
        fresh = {
            **cached,
            "error": str(exc),
            "checked_at": _now_iso(),
            "checked_at_ts": time.time(),
        }
        _write_state(data_dir, fresh)
        return _format_app_state(fresh)

    tag = str(release.get("tag_name") or "")
    zip_asset = _asset(release, "-macos.zip")
    fresh = {
        **cached,
        "latest": tag,
        "url": release.get("html_url"),
        "notes": _clean_notes(release.get("body") or ""),
        "published_at": release.get("published_at"),
        "checked_at": _now_iso(),
        "checked_at_ts": time.time(),
        "error": None,
        "zip_url": (zip_asset or {}).get("browser_download_url"),
        "zip_name": (zip_asset or {}).get("name"),
    }
    _write_state(data_dir, fresh)
    return _format_app_state(fresh)


def _expected_sum(text: str, filename: str) -> str | None:
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == filename:
            return parts[0].strip().lower()
    return None


def _download_file(url: str, target: Path, max_bytes: int = MAX_ZIP_BYTES) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": OWNER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp, open(target, "wb") as handle:
            done = 0
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                done += len(chunk)
                if done > max_bytes:
                    raise UpdateError("Le fichier téléchargé est trop volumineux ; mise à jour annulée.")
                handle.write(chunk)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise UpdateError("Téléchargement interrompu. Vérifie la connexion et réessaie.") from exc


SWAP_SCRIPT = """#!/bin/sh
# Remplace Melos.app de façon sûre : copie complète et vérifiée à côté, puis deux renommages.
# $1 bundle à remplacer · $2 nouveau bundle · $3 pid de l'app à attendre · $4 journal
APP="$1"; NEW="$2"; PID="$3"; LOG="$4"
exec >>"$LOG" 2>&1
echo "[$(date -u +%FT%TZ)] attente de la fin du processus $PID"
i=0
while [ $i -lt 240 ]; do
  kill -0 "$PID" 2>/dev/null || break
  sleep 0.5
  i=$((i + 1))
done
if kill -0 "$PID" 2>/dev/null; then
  echo "le processus tourne encore, abandon"
  exit 1
fi
BASE=$(basename "$APP" .app)
STAGE="$(dirname "$APP")/$BASE-nouveau.app"
OLD="$APP.ancienne"
echo "[$(date -u +%FT%TZ)] copie à côté, dans $STAGE"
chmod -R u+w "$STAGE" 2>/dev/null
rm -rf "$STAGE"
if ! ditto "$NEW" "$STAGE"; then
  chmod -R u+w "$STAGE" 2>/dev/null
  rm -rf "$STAGE"
  echo "copie impossible ; l’application n’a pas été touchée"
  exit 1
fi
/usr/bin/xattr -dr com.apple.quarantine "$STAGE" 2>/dev/null
if [ ! -x "$STAGE/Contents/MacOS/Melos" ] || [ ! -f "$STAGE/Contents/Info.plist" ]; then
  echo "copie incomplète ; l’application n’a pas été touchée"
  chmod -R u+w "$STAGE" 2>/dev/null
  rm -rf "$STAGE"
  exit 1
fi
if /usr/bin/codesign --verify --deep "$NEW" 2>/dev/null && ! /usr/bin/codesign --verify --deep "$STAGE" 2>/dev/null; then
  echo "signature perdue ; l’application n’a pas été touchée"
  chmod -R u+w "$STAGE" 2>/dev/null
  rm -rf "$STAGE"
  exit 1
fi
chmod -R u+w "$OLD" 2>/dev/null
rm -rf "$OLD"
if ! mv "$APP" "$OLD"; then
  chmod -R u+w "$STAGE" 2>/dev/null
  rm -rf "$STAGE"
  echo "déplacement impossible (droits ?)"
  exit 1
fi
if ! mv "$STAGE" "$APP"; then
  mv "$OLD" "$APP"
  echo "mise en place impossible, ancienne version remise"
  exit 1
fi
chmod -R u+w "$OLD" 2>/dev/null
rm -rf "$OLD"
echo "mise à jour posée"
open "$APP"
"""


def install_app_update(data_dir: Path, app_path: Path | None = None, parent_pid: int | None = None) -> dict[str, Any]:
    if not is_bundled():
        raise UpdateError("La mise à jour automatique ne fonctionne que depuis Melos.app.")
    target_app = (app_path or app_bundle_path())
    if target_app is None or not target_app.is_dir():
        raise UpdateError("Emplacement de Melos.app introuvable.")

    data_dir = Path(data_dir)
    cleanup_workdirs(data_dir)
    cached = _read_state(data_dir)
    latest = str(cached.get("latest") or "")
    if not latest or parse_version(latest) <= parse_version(current_version()):
        state = check_app_update(data_dir, force=True)
        cached = _read_state(data_dir)
        latest = str(state.get("latest") or "")
        if not state.get("available"):
            raise UpdateError("Aucune version plus récente à installer.")

    zip_url = cached.get("zip_url")
    if not zip_url:
        raise UpdateError("La release ne contient pas d’archive macOS.")

    cache_dir = data_dir / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="melos-update-", dir=str(cache_dir)))
    zip_name = str(cached.get("zip_name") or f"Melos-{latest.lstrip('v')}-macos.zip")
    zip_path = work / zip_name

    _download_file(str(zip_url), zip_path)

    sums_url = f"https://github.com/{REPO}/releases/download/{latest}/SHA256SUMS"
    sums_status, sums_body = _http_get(sums_url, timeout=15, max_bytes=128 * 1024)
    if sums_status != 200:
        _remove_tree(work)
        raise UpdateError("Somme de contrôle SHA-256 introuvable ; mise à jour annulée.")
    expected = _expected_sum(sums_body.decode("utf-8", "replace"), zip_path.name)
    if not expected:
        _remove_tree(work)
        raise UpdateError("Somme de contrôle SHA-256 absente pour cette archive ; mise à jour annulée.")
    actual = hashlib.sha256(zip_path.read_bytes()).hexdigest().lower()
    if actual != expected:
        _remove_tree(work)
        raise UpdateError("La somme SHA-256 ne correspond pas ; mise à jour annulée.")

    unpack = work / "unpacked"
    unpack.mkdir()
    done = subprocess.run(["/usr/bin/ditto", "-x", "-k", str(zip_path), str(unpack)], capture_output=True, timeout=300)
    if done.returncode != 0:
        _remove_tree(work)
        raise UpdateError("Décompression impossible ; mise à jour annulée.")

    new_bundle = unpack / "Melos.app"
    if not (new_bundle / "Contents" / "MacOS" / "Melos").is_file():
        _remove_tree(work)
        raise UpdateError("Archive invalide : Melos.app est incomplet.")
    sig = subprocess.run(["/usr/bin/codesign", "--verify", "--deep", str(new_bundle)], capture_output=True, timeout=60)
    if sig.returncode != 0:
        _remove_tree(work)
        raise UpdateError("Signature de la nouvelle version invalide ; mise à jour annulée.")

    script_path = work / "swap.sh"
    script_path.write_text(SWAP_SCRIPT, encoding="utf-8")
    os.chmod(script_path, 0o700)
    log_path = data_dir / "logs" / "update.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    wait_pid = parent_pid if parent_pid and parent_pid > 1 else os.getppid()
    subprocess.Popen(
        ["/bin/sh", str(script_path), str(target_app), str(new_bundle), str(wait_pid), str(log_path)],
        start_new_session=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return {"ok": True, "version": latest, "message": f"Installation de Melos {latest}…"}


# ---------------------------------------------------------------- yt-dlp updates (PyPI wheels -> pylib/)

def _release_parts(version: str) -> tuple[int, ...] | None:
    match = re.fullmatch(r"v?(\d+(?:\.\d+)*)", str(version or "").strip())
    if not match:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def _same_release(one: str | None, other: str | None) -> bool:
    if not one or not other:
        return False
    left, right = _release_parts(one), _release_parts(other)
    if left is not None and right is not None:
        return left == right
    return str(one).strip() == str(other).strip()


def _metadata_version(path: Path) -> str | None:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if not line.strip():
                    break
                if line.lower().startswith("version:"):
                    return line.split(":", 1)[1].strip() or None
    except OSError:
        return None
    return None


def _installed_version(pylib: Path, prefix: str) -> str | None:
    if not pylib.is_dir():
        return None
    for metadata in sorted(pylib.glob(f"{prefix}-*.dist-info/METADATA")):
        version = _metadata_version(metadata)
        if version:
            return version
    version_file = pylib / prefix / "version.py"
    try:
        text = version_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    match = re.search(r"__version__\s*=\s*['\"]([^'\"]+)['\"]", text)
    return match.group(1) if match else None


def _loaded_ytdlp_version() -> str | None:
    try:
        from yt_dlp.version import __version__ as v
        return str(v)
    except Exception:
        return None


def _pypi_release(package: str) -> tuple[str, str, str]:
    status, body = _http_get(f"{PYPI_BASE}/{package}/json", timeout=12, max_bytes=4 * 1024 * 1024,
                             headers={"Accept": "application/json"})
    if status == 404:
        raise UpdateError(f"{package} n’est pas disponible sur PyPI.")
    if status != 200:
        raise UpdateError(f"PyPI a répondu {status} pour {package}.")
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise UpdateError("La réponse de PyPI est illisible.") from exc
    info = payload.get("info") if isinstance(payload, dict) else None
    version = info.get("version") if isinstance(info, dict) else None
    urls = payload.get("urls") if isinstance(payload, dict) else None
    wheel = next((e for e in urls or [] if isinstance(e, dict) and e.get("packagetype") == "bdist_wheel"), None)
    if not version or not wheel or not wheel.get("url"):
        raise UpdateError(f"PyPI ne fournit pas de paquet pour {package}.")
    digest = str((wheel.get("digests") or {}).get("sha256") or "").strip().lower()
    if not digest:
        raise UpdateError(f"Somme SHA-256 absente pour {package}.")
    return str(version), str(wheel["url"]), digest


def _wheel_bytes(url: str, sha256: str) -> bytes:
    status, body = _http_get(url, timeout=30, max_bytes=MAX_WHEEL_BYTES)
    if status != 200:
        raise UpdateError(f"Le téléchargement du paquet a été refusé ({status}).")
    if len(body) > MAX_WHEEL_BYTES:
        raise UpdateError("Le paquet téléchargé est trop volumineux.")
    if hashlib.sha256(body).hexdigest().lower() != sha256.lower():
        raise UpdateError("La somme SHA-256 du paquet ne correspond pas ; mise à jour annulée.")
    return body


def _replace_tree(source: Path, target: Path) -> None:
    backup = target.with_name(f".{target.name}.old")
    _remove_tree(backup)
    if target.exists() or target.is_symlink():
        os.replace(str(target), str(backup))
    try:
        os.replace(str(source), str(target))
    except OSError:
        if backup.exists() or backup.is_symlink():
            os.replace(str(backup), str(target))
        raise
    _remove_tree(backup)


def _install_wheel(pylib: Path, package: str, body: bytes) -> None:
    prefix = PACKAGES[package]
    pylib = Path(pylib)
    pylib.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".update-", dir=pylib))
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            for name in archive.namelist():
                member = Path(name)
                if member.is_absolute() or ".." in member.parts:
                    raise UpdateError("Le paquet téléchargé est invalide.")
            archive.extractall(staging)
        for entry in sorted(staging.iterdir()):
            if entry.name == "__pycache__":
                continue
            target = pylib / entry.name
            if entry.is_dir() and entry.name.endswith(".dist-info"):
                for old in pylib.glob(f"{prefix}-*.dist-info"):
                    _remove_tree(old)
            _replace_tree(entry, target)
    except zipfile.BadZipFile as exc:
        raise UpdateError("Le paquet téléchargé n’est pas une archive valide.") from exc
    finally:
        _remove_tree(staging)


def ytdlp_status(data_dir: Path) -> dict[str, Any]:
    data_dir = Path(data_dir)
    pylib = data_dir / "pylib"
    installed = _installed_version(pylib, "yt_dlp")
    loaded = _loaded_ytdlp_version()
    cached = _read_state(data_dir)
    return {
        "installed": installed,
        "loaded": loaded,
        "checked_at": cached.get("ytdlp_checked_at"),
        "updated_at": cached.get("ytdlp_updated_at"),
        "restart_required": bool(installed and loaded and not _same_release(installed, loaded)),
    }


def _update_companion(pylib: Path) -> str:
    try:
        version, url, digest = _pypi_release("yt-dlp-ejs")
        if not _same_release(_installed_version(pylib, "yt_dlp_ejs"), version):
            _install_wheel(pylib, "yt-dlp-ejs", _wheel_bytes(url, digest))
    except Exception as exc:
        log.info("yt-dlp-ejs not updated: %s", exc)
        return " Le composant secondaire n’a pas été mis à jour."
    return ""


def update_ytdlp(data_dir: Path) -> dict[str, Any]:
    data_dir = Path(data_dir)
    pylib = data_dir / "pylib"
    current = _installed_version(pylib, "yt_dlp") or _loaded_ytdlp_version()
    version, url, digest = _pypi_release("yt-dlp")
    stamp = _now_iso()
    cached = _read_state(data_dir)
    if _same_release(current, version):
        note = _update_companion(pylib)
        cached["ytdlp_checked_at"] = stamp
        _write_state(data_dir, cached)
        return {
            "ok": True,
            "updated": False,
            "status": ytdlp_status(data_dir),
            "message": f"Le moteur de téléchargement est déjà à jour.{note}",
        }
    body = _wheel_bytes(url, digest)
    _install_wheel(pylib, "yt-dlp", body)
    note = _update_companion(pylib)
    cached["ytdlp_checked_at"] = stamp
    cached["ytdlp_updated_at"] = stamp
    _write_state(data_dir, cached)
    return {
        "ok": True,
        "updated": True,
        "status": ytdlp_status(data_dir),
        "message": f"Moteur de téléchargement mis à jour.{note}",
    }


# ---------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="melos.updater", description="Mises à jour natives de Melos.app et yt-dlp")
    parser.add_argument("--data-dir", type=Path, default=None)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_check = sub.add_parser("check")
    p_check.add_argument("--force", action="store_true")
    sub.add_parser("install")
    sub.add_parser("ytdlp-status")
    sub.add_parser("ytdlp-update")
    args = parser.parse_args(argv)

    data_dir = (args.data_dir or default_data_dir()).expanduser()
    try:
        if args.cmd == "check":
            res = check_app_update(data_dir, force=args.force)
        elif args.cmd == "install":
            raw_pid = os.environ.get("MELOS_PARENT_PID", "").strip()
            pid = int(raw_pid) if raw_pid.isdigit() else None
            res = install_app_update(data_dir, parent_pid=pid)
        elif args.cmd == "ytdlp-status":
            res = ytdlp_status(data_dir)
        elif args.cmd == "ytdlp-update":
            res = update_ytdlp(data_dir)
        else:
            res = {"ok": False, "error": "Commande inconnue."}
        print(json.dumps(res, ensure_ascii=False))
        return 0
    except UpdateError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1
    except Exception as exc:
        log.exception("updater failed")
        print(json.dumps({"ok": False, "error": f"Erreur inattendue : {str(exc)[:180]}"}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
