"""Settings: music folder, disk usage, yt-dlp version and updates, restart, addresses.
OWNER: lot « Spotify et réglages ».

Contract (see docs/contrat.md § Réglages):

    get_settings(app) -> Settings
    update_settings(app, data: dict) -> Settings
        music_dir: absolute path (expanduser), created if missing, must be writable (else HttpError
        422 code 'music_dir_invalid'); app.set_music_dir(). Existing tracks are NOT moved.
        radar_days: int 7..365. spotify_client_id / spotify_client_secret: strings ('' clears).
        lan_access / auto_update_check / auto_backup: booleans (LAN closed, version check on,
        weekly backup on, by default). normalize_volume: boolean (volume levelled at playback,
        on by default, decision A10).
    disk_usage(app) -> {"library_bytes", "managed_bytes", "track_count", "free_bytes", "total_bytes",
                        "low_space"}
    low_disk_warning(free_bytes) -> bool            # True sous 5 Go libres ; pure, testable à l'octet
    ytdlp_version() -> str | None                    # version of the yt_dlp module that is loaded
    installed_ytdlp_version(app) -> str | None       # version present in app.config.pylib_dir, if any
    start_ytdlp_update(app) -> dict                  # thread + JobBoard 'ytdlp'
    auto_update_ytdlp(app) -> None                   # weekly, from the scheduler; same, silent
    request_restart(app) -> None                     # asks the server to stop and re-exec itself
    addresses(app) -> [{"label", "url"}]             # Ce Mac, Wi-Fi/LAN IPv4, Tailscale

yt-dlp updates do not use pip: the macOS app may run a Python without it. Instead the PyPI JSON
API gives the latest version and the wheel URL, the wheel's sha256 is checked against `digests`,
the zip is extracted in a staging folder inside pylib/ and its `yt_dlp` package and
`yt_dlp-*.dist-info` replace the old ones (same for `yt_dlp_ejs`). The job state lives in
app.jobs['ytdlp'] as {status, from_version, to_version, message, finished_at}; the date of the last
successful install is kept in the setting `ytdlp_last_update_at`.

    Settings = {"version", "music_dir", "data_dir", "radar_days", "disk": disk_usage(),
                "ytdlp": {"version", "installed", "restart_required", "job": JobBoard 'ytdlp'|None,
                          "last_update_at"},
                "tools": {"ffmpeg": path|None, "avconvert": path|None, "js_runtime": name|None},
                "spotify": {"configured": bool, "client_id": str|None},  # never return the secret
                "lan_access": bool, "auto_update_check": bool, "auto_backup": bool,
                "normalize_volume": bool, "addresses": addresses(app)}

`auto_update_check` (on by default) gates the scheduler's daily version check; turning it off
stops the check itself, not the manual button in Réglages › Version. Installing is always a
click, never a scheduled task.
"""
from __future__ import annotations

import hashlib
import io
import ipaddress
import json
import logging
import os
import re
import shutil
import subprocess
import time
import tempfile
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import db
from .http import HttpError

log = logging.getLogger("melos.settings")

DEFAULT_RADAR_DAYS = 30
RADAR_DAYS_MIN = 7
RADAR_DAYS_MAX = 365
LAST_UPDATE_SETTING = "ytdlp_last_update_at"
AUTO_CHECK_SETTING = "auto_update_check"
AUTO_BACKUP_SETTING = "auto_backup"
NORMALIZE_SETTING = "normalize_volume"
LOW_DISK_THRESHOLD_BYTES = 5_000_000_000

PYPI_BASE = "https://pypi.org/pypi"
USER_AGENT = "Melos (personal music library)"
MAX_WHEEL_BYTES = 40 * 1024 * 1024
TAILSCALE_NETWORK = ipaddress.ip_network("100.64.0.0/10")

# PyPI package name → top-level import directory, for the dist-info to replace.
PACKAGES = {"yt-dlp": "yt_dlp", "yt-dlp-ejs": "yt_dlp_ejs"}

_UPDATE_LOCK = threading.Lock()


# ---------------------------------------------------------------- transport

class _UpdateError(Exception):
    """A failed update step; its message is shown to the user, in French."""


def _http(method: str, url: str, headers: dict[str, str] | None = None,
          data: bytes | None = None, timeout: float = 20) -> tuple[int, dict[str, str], bytes]:
    """One HTTP exchange, isolated so tests can replace it. HTTP error statuses are returned."""
    request = urllib.request.Request(url, data=data, headers=dict(headers or {}), method=method.upper())
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(response.status), dict(response.headers.items()), response.read(MAX_WHEEL_BYTES + 1)
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read(MAX_WHEEL_BYTES + 1)
        except Exception:  # noqa: BLE001 - a broken error body must not mask the status
            body = b""
        return int(exc.code), dict((exc.headers or {}).items()), body
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise _UpdateError("PyPI ne répond pas. Réessaie plus tard.") from exc


def _pypi_release(package: str) -> tuple[str, str, str]:
    """(version, wheel url, sha256 hex) for the latest release of this package."""
    status, _headers, body = _http("GET", f"{PYPI_BASE}/{package}/json",
                                   headers={"Accept": "application/json", "User-Agent": USER_AGENT})
    if status == 404:
        raise _UpdateError(f"{package} n’est pas disponible sur PyPI.")
    if status != 200:
        raise _UpdateError(f"PyPI a répondu {status} pour {package}.")
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise _UpdateError("La réponse de PyPI est illisible.") from exc
    if not isinstance(payload, dict):
        raise _UpdateError("La réponse de PyPI est illisible.")
    info = payload.get("info")
    version = info.get("version") if isinstance(info, dict) else None
    urls = payload.get("urls")
    wheel = next((entry for entry in urls or []
                  if isinstance(entry, dict) and entry.get("packagetype") == "bdist_wheel"), None)
    if not version or not wheel or not wheel.get("url"):
        raise _UpdateError(f"PyPI ne fournit pas de wheel pour {package}.")
    digests = wheel.get("digests")
    digest = str(digests.get("sha256") or "").strip().lower() if isinstance(digests, dict) else ""
    if not digest:
        raise _UpdateError(f"PyPI ne donne pas la somme SHA-256 de {package}.")
    return str(version), str(wheel["url"]), digest


def _wheel_bytes(url: str, sha256: str) -> bytes:
    status, _headers, body = _http("GET", url, headers={"User-Agent": USER_AGENT})
    if status != 200:
        raise _UpdateError(f"Le téléchargement du paquet a été refusé ({status}).")
    if len(body) > MAX_WHEEL_BYTES:
        raise _UpdateError("Le paquet téléchargé est trop volumineux.")
    digest = hashlib.sha256(body).hexdigest()
    if digest != sha256:
        raise _UpdateError("La somme SHA-256 du paquet ne correspond pas ; mise à jour annulée.")
    return body


def _remove_path(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, ignore_errors=True)
    else:
        path.unlink(missing_ok=True)


def _replace_tree(source: Path, target: Path) -> None:
    """Swap a file or directory in, keeping the old one aside until the move succeeded."""
    backup = target.with_name(f".{target.name}.old")
    _remove_path(backup)
    if target.exists() or target.is_symlink():
        os.replace(str(target), str(backup))
    try:
        os.replace(str(source), str(target))
    except OSError:
        if backup.exists() or backup.is_symlink():
            os.replace(str(backup), str(target))
        raise
    _remove_path(backup)


def _install_wheel(app, package: str, body: bytes) -> None:
    """Extract the wheel in pylib/ and replace the package directory and its dist-info."""
    prefix = PACKAGES[package]
    pylib = Path(app.config.pylib_dir)
    pylib.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".update-", dir=pylib))
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            for name in archive.namelist():
                member = Path(name)
                if member.is_absolute() or ".." in member.parts:
                    raise _UpdateError("Le paquet téléchargé est invalide.")
            archive.extractall(staging)
        for entry in sorted(staging.iterdir()):
            if entry.name == "__pycache__":
                continue
            target = pylib / entry.name
            if entry.is_dir() and entry.name.endswith(".dist-info"):
                for old in pylib.glob(f"{prefix}-*.dist-info"):
                    _remove_path(old)
            _replace_tree(entry, target)
    except zipfile.BadZipFile as exc:
        raise _UpdateError("Le paquet téléchargé n’est pas une archive valide.") from exc
    finally:
        shutil.rmtree(staging, ignore_errors=True)


# ---------------------------------------------------------------- versions

def ytdlp_version() -> str | None:
    """Version of the yt_dlp module imported by this process."""
    try:
        from yt_dlp.version import __version__  # noqa: PLC0415 - optional runtime dependency
        return str(__version__)
    except Exception:  # noqa: BLE001 - a broken or absent yt-dlp must not break settings
        return None


def installed_ytdlp_version(app) -> str | None:
    """Version installed in pylib/ (the dir that shadows the bundled packages), if any."""
    return _installed_version(Path(app.config.pylib_dir), "yt_dlp")


def _installed_version(pylib: Path, prefix: str) -> str | None:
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


def _release_parts(version: str) -> tuple[int, ...] | None:
    """Les nombres d’une version datée (« 2026.12.06 » → (2026, 12, 6)), ou None si ce n’en est pas une."""
    match = re.fullmatch(r"v?(\d+(?:\.\d+)*)", str(version).strip())
    if not match:
        return None
    return tuple(int(part) for part in match.group(1).split("."))


def _same_release(one: str | None, other: str | None) -> bool:
    """Deux écritures de la même version sont la même version : PyPI écrit « 2026.12.6 » ce que le
    paquet installé appelle « 2026.12.06 ». Comparer les chaînes faisait télécharger deux fois la
    même release et réclamait une relance pour rien."""
    if not one or not other:
        return False
    left, right = _release_parts(one), _release_parts(other)
    if left is not None and right is not None:
        return left == right
    return str(one).strip() == str(other).strip()


def _restart_required(installed: str | None, loaded: str | None) -> bool:
    return bool(installed and loaded and not _same_release(installed, loaded))


# ---------------------------------------------------------------- yt-dlp update

def _initial_state(app) -> dict[str, Any]:
    return {
        "status": "running",
        "from_version": installed_ytdlp_version(app) or ytdlp_version(),
        "to_version": None,
        "message": "Mise à jour de yt-dlp…",
        "finished_at": None,
    }


def _finish(app, state: dict[str, Any], status: str, message: str) -> dict[str, Any]:
    state.update({"status": status, "message": message, "finished_at": db.now_iso()})
    app.jobs.set("ytdlp", state)
    return state


def _remember_update(app) -> None:
    with app.db() as conn:
        db.set_setting(conn, LAST_UPDATE_SETTING, db.now_iso())


def _run_update(app, state: dict[str, Any]) -> dict[str, Any]:
    """Synchronous body of an update; records everything in the 'ytdlp' job. Never raises."""
    try:
        version, url, digest = _pypi_release("yt-dlp")
        state["to_version"] = version
        current = state.get("from_version")
        if _same_release(current, version):
            _update_companion(app)
            return _finish(app, state, "done", f"yt-dlp est à jour ({current}).")
        body = _wheel_bytes(url, digest)
        _install_wheel(app, "yt-dlp", body)
        note = _update_companion(app)
        _remember_update(app)
        message = f"Relance Melos pour utiliser yt-dlp {version}."
        return _finish(app, state, "done", message + note)
    except _UpdateError as exc:
        return _finish(app, state, "error", str(exc))
    except Exception:  # noqa: BLE001 - an update must never take the server down
        log.exception("yt-dlp update failed")
        return _finish(app, state, "error", "La mise à jour de yt-dlp a échoué.")


def _update_companion(app) -> str:
    """Keep yt-dlp-ejs in step. Returns a French warning to append, or '' when fine."""
    try:
        version, url, digest = _pypi_release("yt-dlp-ejs")
        if _installed_version(Path(app.config.pylib_dir), "yt_dlp_ejs") != version:
            _install_wheel(app, "yt-dlp-ejs", _wheel_bytes(url, digest))
            log.info("yt-dlp-ejs %s installed", version)
    except Exception as exc:  # noqa: BLE001 - the companion is optional, yt-dlp still works
        log.info("yt-dlp-ejs not updated: %s", exc)
        return " Le paquet yt-dlp-ejs n’a pas été mis à jour."
    return ""


def _reserve_update(app) -> tuple[dict[str, Any], bool]:
    """Atomically claim the 'ytdlp' job. Returns (state, started); False when already running."""
    with _UPDATE_LOCK:
        current = app.jobs.get("ytdlp")
        if current and current.get("status") == "running":
            return current, False
        state = _initial_state(app)
        app.jobs.set("ytdlp", state)
        return state, True


def start_ytdlp_update(app) -> dict:
    """Start the update thread, or return the running job. The job board carries the outcome."""
    state, started = _reserve_update(app)
    if started:
        threading.Thread(target=_run_update, args=(app, state), name="melos-ytdlp-update",
                         daemon=True).start()
    return state


def auto_update_ytdlp(app) -> None:
    """Weekly check from the scheduler: same work, silent, never raises."""
    if not getattr(app.config, "network", True):
        return
    try:
        state, started = _reserve_update(app)
        if started:
            _run_update(app, state)
    except Exception:  # noqa: BLE001 - scheduled task, never propagate
        log.warning("automatic yt-dlp update failed", exc_info=True)


# ---------------------------------------------------------------- disk & settings

def low_disk_warning(free_bytes: int) -> bool:
    """Faut-il avertir que l’espace libre est faible ? Pur : la décision se teste à l’octet injecté.

    Sous 5 Go (5 × 10^9 octets) ; exactement 5 Go ne déclenche rien, « descendre sous » est strict.
    L’avertissement ne bloque rien : il informe.
    """
    return free_bytes < LOW_DISK_THRESHOLD_BYTES


def disk_usage(app) -> dict[str, int | bool]:
    with app.db() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS n, COALESCE(SUM(size), 0) AS total, "
            "COALESCE(SUM(CASE WHEN managed = 1 THEN size ELSE 0 END), 0) AS managed FROM tracks"
        ).fetchone()
    usage = shutil.disk_usage(app.music_dir())
    return {
        "library_bytes": int(row["total"] or 0),
        "managed_bytes": int(row["managed"] or 0),
        "track_count": int(row["n"] or 0),
        "free_bytes": int(usage.free),
        "total_bytes": int(usage.total),
        "low_space": low_disk_warning(int(usage.free)),
    }


def auto_update_check(conn) -> bool:
    """Daily version check enabled? On unless the setting was explicitly turned off."""
    return str(db.get_setting(conn, AUTO_CHECK_SETTING, "1")) != "0"


def auto_backup(conn) -> bool:
    """Weekly backup kept by the scheduler? On unless the setting was explicitly turned off."""
    return str(db.get_setting(conn, AUTO_BACKUP_SETTING, "1")) != "0"


def normalize_volume(conn) -> bool:
    """Volume nivelé au rendu (décision A10) ? Vrai par défaut.

    Le réglage ne change que le rendu : le serveur rend toujours le gain mesuré, le client
    l’applique ou non. Un titre l’éteint sans rien remesurer.
    """
    return str(db.get_setting(conn, NORMALIZE_SETTING, "1")) != "0"


def _radar_days(conn) -> int:
    value = db.get_setting(conn, "radar_days", DEFAULT_RADAR_DAYS)
    try:
        number = int(value)
    except (TypeError, ValueError):
        return DEFAULT_RADAR_DAYS
    return number if RADAR_DAYS_MIN <= number <= RADAR_DAYS_MAX else DEFAULT_RADAR_DAYS


def _valid_radar_days(value: Any) -> int:
    if isinstance(value, bool):
        raise HttpError(422, "radar_days doit être un nombre entier.", "radar_days_invalid")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise HttpError(422, "radar_days doit être un nombre entier.", "radar_days_invalid") from None
    if not RADAR_DAYS_MIN <= number <= RADAR_DAYS_MAX:
        raise HttpError(422, "radar_days doit être compris entre 7 et 365 jours.", "radar_days_invalid")
    return number


def _valid_music_dir(value: Any) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise HttpError(422, "Indique un dossier musique.", "music_dir_invalid")
    raw = value.strip()
    path = Path(raw).expanduser()
    if not path.is_absolute():
        raise HttpError(422, "Le dossier musique doit être un chemin absolu.", "music_dir_invalid")
    if path.exists() and not path.is_dir():
        raise HttpError(422, "Le chemin indiqué pour le dossier musique n’est pas un dossier.",
                        "music_dir_invalid")
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise HttpError(422, f"Impossible de créer le dossier musique : {raw}.",
                        "music_dir_invalid") from exc
    if not path.is_dir():
        raise HttpError(422, "Le chemin indiqué pour le dossier musique n’est pas un dossier.",
                        "music_dir_invalid")
    try:
        path = path.resolve()
        handle, probe = tempfile.mkstemp(prefix=".melos-write-", dir=path)
        os.close(handle)
        os.unlink(probe)
    except OSError as exc:
        raise HttpError(422, "Le dossier musique n’est pas accessible en écriture.",
                        "music_dir_invalid") from exc
    return path


def _valid_credential(value: Any) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        raise HttpError(422, "Les identifiants Spotify doivent être du texte.", "spotify_invalid")
    return value.strip()


def get_settings(app) -> dict:
    with app.db() as conn:
        radar_days = _radar_days(conn)
        client_id = db.get_setting(conn, "spotify_client_id") or ""
        client_secret = db.get_setting(conn, "spotify_client_secret") or ""
        last_update = db.get_setting(conn, LAST_UPDATE_SETTING)
        lan_open = str(db.get_setting(conn, "lan_access", "0")) == "1"
        auto_check = auto_update_check(conn)
        auto_save = auto_backup(conn)
        normalize = normalize_volume(conn)
    loaded = ytdlp_version()
    installed = installed_ytdlp_version(app)
    runtime = app.tools.get("js_runtime")
    return {
        "version": app.version,
        "music_dir": str(app.music_dir()),
        "data_dir": str(app.config.data_dir),
        "radar_days": radar_days,
        "disk": disk_usage(app),
        "ytdlp": {
            "version": loaded,
            "installed": installed,
            "restart_required": _restart_required(installed, loaded),
            "job": app.jobs.get("ytdlp"),
            "last_update_at": last_update,
        },
        "tools": {
            "ffmpeg": app.tools.get("ffmpeg"),
            "avconvert": app.tools.get("avconvert"),
            "js_runtime": runtime[0] if isinstance(runtime, (tuple, list)) and runtime else None,
        },
        "spotify": {"configured": bool(client_id and client_secret), "client_id": client_id or None},
        "lan_access": lan_open,
        "auto_update_check": auto_check,
        "auto_backup": auto_save,
        "normalize_volume": normalize,
        "addresses": addresses(app, lan_open=lan_open),
    }


def update_settings(app, data: dict) -> dict:
    if not isinstance(data, dict):
        raise HttpError(422, "Réglages invalides.", "invalid_settings")
    changes: dict[str, Any] = {}
    if "radar_days" in data:
        changes["radar_days"] = _valid_radar_days(data["radar_days"])
    for key in ("spotify_client_id", "spotify_client_secret"):
        if key in data:
            changes[key] = _valid_credential(data[key])
    if "lan_access" in data:
        changes["lan_access"] = "1" if data["lan_access"] in (True, 1, "1", "true") else "0"
    if "auto_update_check" in data:
        changes[AUTO_CHECK_SETTING] = ("1" if data["auto_update_check"] in (True, 1, "1", "true")
                                       else "0")
    if "auto_backup" in data:
        changes[AUTO_BACKUP_SETTING] = ("1" if data["auto_backup"] in (True, 1, "1", "true")
                                        else "0")
    if "normalize_volume" in data:
        changes[NORMALIZE_SETTING] = ("1" if data["normalize_volume"] in (True, 1, "1", "true")
                                      else "0")
    music_dir = None
    if data.get("music_dir") is not None:
        music_dir = _valid_music_dir(data["music_dir"])
    if music_dir is not None:
        app.set_music_dir(music_dir)
    if changes:
        with app.db() as conn:
            for key, value in changes.items():
                db.set_setting(conn, key, value)
    return get_settings(app)


def request_restart(app) -> None:
    """Ask the server to stop and re-exec itself (see MelosApp.request_restart)."""
    app.request_restart()


# ---------------------------------------------------------------- addresses

def _ifconfig() -> str:
    result = subprocess.run(["/sbin/ifconfig"], capture_output=True, text=True, timeout=5)
    if result.returncode != 0:
        return ""
    return result.stdout or ""


def _ipv4_addresses(output: str) -> list[tuple[str, str]]:
    """[(interface, ipv4)] from ifconfig's output; loopback and link-local stay out."""
    pairs: list[tuple[str, str]] = []
    interface: str | None = None
    for line in (output or "").splitlines():
        if not line.strip():
            continue
        if not line[0].isspace():
            match = re.match(r"^([A-Za-z0-9_.\-]+):", line)
            interface = match.group(1) if match else None
            continue
        parts = line.split()
        if interface and len(parts) >= 2 and parts[0] == "inet":
            pairs.append((interface, parts[1].split("/")[0]))
    return pairs


def _address_label(interface: str, address: ipaddress.IPv4Address) -> str:
    if address in TAILSCALE_NETWORK:
        return "Tailscale"
    if interface == "en0":
        return "Wi-Fi"
    return f"Réseau local ({interface})"


# L'adresse HTTPS du tailnet, seule adresse qui permet à l'iPhone de garder de la musique hors ligne.
# Tailscale la publie lui-même (`tailscale serve`) : on la lit, on ne l'invente pas. Une panne ou une
# absence de Tailscale rend None, et l'écran le dit. Le résultat est gardé une minute, par port
# publié, pour que l'ouverture des réglages ne lance pas deux commandes à chaque fois.
_TAILSCALE_CACHE: dict[int, dict[str, Any]] = {}
TAILSCALE_TTL = 60.0


def _tailscale_json(*args: str) -> dict:
    result = subprocess.run(["tailscale", *args], capture_output=True, text=True, timeout=3)
    if result.returncode != 0:
        return {}
    try:
        return json.loads(result.stdout or "{}")
    except ValueError:
        return {}


def _tailscale_published_port(serve: dict, port: int) -> int | None:
    """Port HTTPS publié par `tailscale serve` vers ce port local, ou None.

    Pur : prend le JSON de `serve status` tel que Tailscale l'écrit. Les clés de `Web` portent
    `<hôte>:<port>` et chaque gestionnaire dit où le relais renvoie (`Proxy`). Le 16 décembre 2026,
    le port 443 publie Hermes et Melos vit sur 8443 : le port de la clé fait foi, jamais 443 par
    défaut, sinon les réglages annoncent l'adresse d'une autre application.
    """
    web = serve.get("Web") if isinstance(serve, dict) else None
    if not isinstance(web, dict):
        return None
    for key, entry in web.items():
        handlers = entry.get("Handlers") if isinstance(entry, dict) else None
        if not isinstance(handlers, dict):
            continue
        for handler in handlers.values():
            if not isinstance(handler, dict):
                continue
            try:
                target = urlsplit(str(handler.get("Proxy") or ""))
                hostname, target_port = target.hostname, target.port
            except ValueError:
                continue
            if hostname not in ("127.0.0.1", "localhost", "::1") or target_port != port:
                continue
            try:
                return int(str(key).rsplit(":", 1)[1])
            except (IndexError, ValueError):
                continue
    return None


def _tailscale_https(port: int) -> str | None:
    """`https://<machine>.<tailnet>.ts.net[:<port>]` quand Tailscale publie ce port, sinon None.

    Le port n'est écrit que s'il diffère de 443 : `https://…:8443` quand 443 sert autre chose,
    `https://…` quand Melos est publié sur 443.
    """
    now = time.monotonic()
    cached = _TAILSCALE_CACHE.get(port)
    if cached and cached.get("url") is not None and now - float(cached.get("at", 0.0)) < TAILSCALE_TTL:
        return str(cached["url"])
    url: str | None = None
    try:
        name = str(((_tailscale_json("status", "--json").get("Self") or {})).get("DNSName") or "").rstrip(".")
        serve = _tailscale_json("serve", "status", "--json")
        https_port = _tailscale_published_port(serve, port)
        if name and https_port:
            url = f"https://{name}" + ("" if https_port == 443 else f":{https_port}")
    except Exception:  # noqa: BLE001 - pas de tailscale, pas d'adresse : ce n'est pas une erreur
        url = None
    _TAILSCALE_CACHE[port] = {"at": now, "url": url}
    return url


def addresses(app, lan_open: bool = True) -> list[dict[str, Any]]:
    """Les adresses à ouvrir, celle du téléphone en tête quand elle existe.

    Chacune dit ce qu'elle permet : l'adresse HTTPS du tailnet est la seule qui installe l'application
    sur le téléphone et qui garde sa musique hors ligne ; celle du Wi-Fi local ouvre Melos quand
    Tailscale est coupé, sans rien garder ; 127.0.0.1 ne quitte pas ce Mac.
    """
    port = app.config.port
    result: list[dict[str, Any]] = []
    tailnet = _tailscale_https(port)
    if tailnet:
        result.append({"label": "Tailscale, en HTTPS", "url": tailnet, "secure": True,
                       "note": "Avec Tailscale allumé, chez toi comme dehors. C'est celle-ci qui installe "
                               "l'app sur le téléphone et qui garde sa musique."})
    result.append({"label": "Ce Mac", "url": f"http://127.0.0.1:{port}", "secure": False,
                   "note": "Sur ce Mac seulement."})
    try:
        output = _ifconfig()
    except Exception:  # noqa: BLE001 - no ifconfig means no LAN address to show
        return result
    seen = {"127.0.0.1"}
    for interface, raw in _ipv4_addresses(output):
        try:
            address = ipaddress.ip_address(raw)
        except ValueError:
            continue
        if not isinstance(address, ipaddress.IPv4Address):
            continue
        if address.is_loopback or address.is_link_local or raw in seen:
            continue
        seen.add(raw)
        label = _address_label(interface, address)
        if label.startswith("Tailscale"):
            # Tailscale est joignable sans le Wi-Fi de la maison : sa forme utile est l'adresse HTTPS
            # ci-dessus. Celle en clair ne sert à rien qu'on ne sache déjà, on ne la montre pas.
            continue
        if not lan_open:
            continue
        result.append({"label": label, "url": f"http://{raw}:{port}", "secure": False,
                       "note": "Même Wi-Fi, Tailscale coupé. Ouvre Melos, mais ne garde pas la musique."})
    return result
