"""Mises à jour de Melos depuis les releases GitHub.

OWNER: ce module (riel : `melos/updates.py`), route `melos/routes/updates.py`.

    REPO                      "geasshin/melos" (dépôt public, releases publiées par GitHub Actions)
    current_version()         "0.1.0", lue dans melos.__version__
    is_bundled()              True quand le serveur tourne dans Melos.app (MELOS_BUNDLE=1)
    state(app)                dernier état connu, sans réseau
    check(app, force=False)   interroge GitHub, cache de 6 h dans data_dir/update.json
    install(app)              télécharge, vérifie, remplace le bundle et relance l’app

Un état (State) ressemble à :

    {"current": "0.1.0", "latest": "0.2.0", "available": True,
     "url": "https://github.com/…/releases/tag/v0.2.0", "notes": "…", "published_at": "…",
     "checked_at": "…", "bundled": True, "error": None|"…",
     "job": {"status": "idle|downloading|verifying|unpacking|installing|error|done",
             "progress": 0.0..1.0, "message": "…"} | None}

La mise à jour ne s’installe que dans l’application macOS : le serveur télécharge
`Melos-<version>-macos.zip` et `SHA256SUMS`, vérifie la somme, décompresse, écrit un script de
remplacement puis demande à l’app de quitter. Le script attend la fin du processus, déplace
l’ancien bundle en `.old`, copie le nouveau, le déquarantaine, relance l’app et supprime
l’ancien. Si la copie échoue, il restaure l’ancien bundle et le relance.

En ligne de commande (pas de bundle à remplacer), `install` refuse et renvoie la marche à suivre.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from . import __version__

log = logging.getLogger(__name__)

REPO = "geasshin/melos"
API_BASE = "https://api.github.com"
OWNER_AGENT = "Melos (personal music library; mise à jour)"
STATE_FILE = "update.json"
CACHE_SECONDS = 6 * 3600
# Le cache de `check` vaut six heures ; l'avis, lui, se rafraîchit dès que le dernier contrôle a
# trente minutes, sinon une version publiée en journée resterait inconnue jusqu'au lendemain.
REFRESH_AFTER = 30 * 60
MAX_ZIP_BYTES = 200 * 1024 * 1024
JOB = "update"
BUNDLE_ID = "fr.aurelientrouble.melos"
LOCK = threading.Lock()
_refresh_lock = threading.Lock()


class UpdateError(Exception):
    """Une étape a échoué ; son message est montré tel quel à l’utilisateur."""


# ---------------------------------------------------------------- versions

def parse_version(text: str) -> tuple[int, ...]:
    """« v0.2.0 » ou « 0.2.0-beta.1 » → (0, 2, 0). Tolérant, jamais d’exception."""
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
    """Vrai quand la coque macOS a lancé ce processus (elle pose MELOS_BUNDLE=1)."""
    return os.environ.get("MELOS_BUNDLE") == "1"


def app_bundle_path() -> Path | None:
    raw = os.environ.get("MELOS_APP_PATH", "")
    if raw and Path(raw).is_dir():
        return Path(raw).resolve()
    return None


# ---------------------------------------------------------------- transport

def _http(url: str, timeout: float = 8, headers: dict[str, str] | None = None) -> tuple[int, bytes]:
    request = urllib.request.Request(url, headers={"User-Agent": OWNER_AGENT, **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return int(response.status), response.read(MAX_ZIP_BYTES + 1)
    except urllib.error.HTTPError as exc:
        return int(exc.code), b""
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise UpdateError("GitHub ne répond pas. Vérifie la connexion et réessaie.") from exc


def _state_path(app) -> Path:
    return Path(app.config.data_dir) / STATE_FILE


def _read_state(app) -> dict[str, Any]:
    try:
        raw = _state_path(app).read_text(encoding="utf-8")
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_state(app, data: dict[str, Any]) -> None:
    path = _state_path(app)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
    except OSError as exc:  # noqa: BLE001 - un cache non écrit ne casse rien
        log.debug("update state not written: %s", exc)


def _asset(release: dict[str, Any], suffix: str) -> dict[str, Any] | None:
    for asset in release.get("assets") or []:
        name = str(asset.get("name") or "")
        if name.endswith(suffix):
            return asset
    return None


def _clean_notes(body: str, limit: int = 1200) -> str:
    text = str(body or "").strip()
    # GitHub renvoie du Markdown ; l’écran affiche du texte simple.
    for mark in ("### ", "## ", "# ", "**", "`"):
        text = text.replace(mark, "")
    if len(text) > limit:
        text = text[:limit].rstrip() + "…"
    return text


def _fetch_release() -> dict[str, Any]:
    status, body = _http(f"{API_BASE}/repos/{REPO}/releases/latest",
                         headers={"Accept": "application/vnd.github+json"})
    if status == 404:
        raise UpdateError("Aucune release publiée pour Melos.")
    if status == 403:
        raise UpdateError("GitHub limite les vérifications pour le moment ; réessaie dans une heure.")
    if status != 200:
        raise UpdateError(f"GitHub a répondu {status}.")
    try:
        release = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise UpdateError("La réponse de GitHub est illisible.") from exc
    if not isinstance(release, dict) or not release.get("tag_name"):
        raise UpdateError("La réponse de GitHub est incomplète.")
    return release


# ---------------------------------------------------------------- état et vérification

def state(app) -> dict[str, Any]:
    """État affichable sans réseau : version courante, dernier contrôle, job en cours."""
    cached = _read_state(app)
    latest = str(cached.get("latest") or "")
    return {
        "current": current_version(),
        "latest": latest or None,
        "available": bool(latest) and parse_version(latest) > parse_version(current_version()),
        "url": cached.get("url"),
        "notes": cached.get("notes"),
        "published_at": cached.get("published_at"),
        "checked_at": cached.get("checked_at"),
        "error": cached.get("error"),
        "bundled": is_bundled(),
        "repo": REPO,
        "job": app.jobs.get(JOB),
    }


def cache_is_stale(app) -> bool:
    """Vrai quand le dernier contrôle a plus de trente minutes, ou n'a jamais eu lieu."""
    cached = _read_state(app)
    try:
        checked = float(cached.get("checked_at_ts") or 0)
    except (TypeError, ValueError):
        checked = 0
    return not checked or time.time() - checked >= REFRESH_AFTER


def _refresh_check(app) -> None:
    """Fil de fond : un contrôle complet, puis le verrou de rafraîchissement est rendu."""
    try:
        check(app, force=True)
    except Exception:  # noqa: BLE001 - un fil de fond ne lève jamais dans le serveur
        log.exception("background update check failed")
    finally:
        _refresh_lock.release()


def refresh_if_stale(app) -> bool:
    """Déclenche un contrôle en tâche de fond quand le cache est périmé ; ne bloque jamais.

    `check` garde son verrou et son cache : ce n'est qu'un démarreur. Un seul contrôle de fond
    à la fois (`_refresh_lock`), et rien si `check` en tient déjà un (le planificateur ou un
    `POST /api/update/check`). La requête lit l'état connu et rend la main tout de suite ;
    GitHub est joint par un fil démon, jamais dans le fil de la requête.
    """
    if not getattr(app.config, "network", True):
        return False
    if not _refresh_lock.acquire(blocking=False):
        return False
    try:
        if LOCK.locked() or not cache_is_stale(app):
            _refresh_lock.release()
            return False
        threading.Thread(target=_refresh_check, args=(app,), name="melos-update-refresh",
                         daemon=True).start()
        return True
    except Exception:  # noqa: BLE001 - un avis ne casse jamais la lecture de l'état
        _refresh_lock.release()
        log.exception("background update check not started")
        return False


def check(app, force: bool = False) -> dict[str, Any]:
    """Interroge GitHub, au plus une fois toutes les six heures sans `force`."""
    if not getattr(app.config, "network", True):
        return {**state(app), "error": "Réseau coupé (mode hors ligne)."}
    with LOCK:
        cached = _read_state(app)
        checked = float(cached.get("checked_at_ts") or 0)
        if not force and checked and time.time() - checked < CACHE_SECONDS:
            return state(app)
        try:
            release = _fetch_release()
        except UpdateError as exc:
            fresh = {**cached, "error": str(exc), "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                     "checked_at_ts": time.time()}
            _write_state(app, fresh)
            return state(app)
        tag = str(release.get("tag_name") or "")
        zip_asset = _asset(release, "-macos.zip")
        fresh = {
            "latest": tag,
            "url": release.get("html_url"),
            "notes": _clean_notes(release.get("body") or ""),
            "published_at": release.get("published_at"),
            "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "checked_at_ts": time.time(),
            "error": None,
            "zip_url": (zip_asset or {}).get("browser_download_url"),
            "zip_name": (zip_asset or {}).get("name"),
        }
        _write_state(app, fresh)
        log.info("update check: current %s, latest %s", current_version(), tag)
        return state(app)


# ---------------------------------------------------------------- installation

def _download(url: str, target: Path, label: str, on_progress) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": OWNER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=30) as response, open(target, "wb") as handle:
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            while True:
                chunk = response.read(256 * 1024)
                if not chunk:
                    break
                handle.write(chunk)
                done += len(chunk)
                if total:
                    on_progress(min(0.99, done / total), f"{label} {done // (1024 * 1024)} Mo sur {total // (1024 * 1024)} Mo")
                if done > MAX_ZIP_BYTES:
                    raise UpdateError("Le fichier téléchargé est trop volumineux ; mise à jour annulée.")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise UpdateError(f"Téléchargement interrompu ({label}).") from exc


def _expected_sum(text: str, filename: str) -> str | None:
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == filename:
            return parts[0].strip().lower()
    return None


SWAP_SCRIPT = """#!/bin/sh
# Remplace Melos.app par la version téléchargée, puis relance.
# $1 bundle à remplacer · $2 nouveau bundle · $3 pid de l'app à attendre · $4 journal
#
# Règle absolue : l’application en place n’est touchée qu’une fois la nouvelle copiée, complète et
# signée, à côté d’elle. Une copie qui échoue laisse l’ancienne intacte ; un échec de mise en place
# la remet. Le 7 décembre, la version précédente de ce script a supprimé l’application d’Aurélien
# parce qu’elle la déplaçait avant de copier et que sa restauration ne pouvait plus aboutir.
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
  echo "Melos n’a pas pu quitter ; mets à jour depuis le DMG." > "$LOG.message"
  exit 1
fi
# La copie en attente garde l’extension `.app`, sinon `codesign --verify` ne voit plus un paquet
# et répond « not signed at all » : le contrôle de signature deviendrait un refus systématique.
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
  echo "Melos n’a pas pu se remplacer. Ton application n’a pas été modifiée ; mets à jour depuis le DMG." > "$LOG.message"
  exit 1
fi
/usr/bin/xattr -dr com.apple.quarantine "$STAGE" 2>/dev/null
# Contrôle de la copie : elle doit avoir la même tête que la source, et si la source porte une
# signature valide, la copie doit la porter aussi. (La signature a déjà été vérifiée côté Python
# avant l’appel ; ce second regard attrape une copie tronquée.)
if [ ! -x "$STAGE/Contents/MacOS/Melos" ] || [ ! -f "$STAGE/Contents/Info.plist" ]; then
  echo "copie incomplète ; l’application n’a pas été touchée"
  chmod -R u+w "$STAGE" 2>/dev/null
  rm -rf "$STAGE"
  echo "La copie s’est mal passée. Ton application n’a pas été modifiée." > "$LOG.message"
  exit 1
fi
if /usr/bin/codesign --verify --deep "$NEW" 2>/dev/null && ! /usr/bin/codesign --verify --deep "$STAGE" 2>/dev/null; then
  echo "la copie a perdu la signature de la source ; l’application n’a pas été touchée"
  chmod -R u+w "$STAGE" 2>/dev/null
  rm -rf "$STAGE"
  echo "La copie s’est mal passée. Ton application n’a pas été modifiée." > "$LOG.message"
  exit 1
fi
echo "[$(date -u +%FT%TZ)] deux renommages dans $(dirname "$APP")"
chmod -R u+w "$OLD" 2>/dev/null
rm -rf "$OLD"
if ! mv "$APP" "$OLD"; then
  rm -rf "$STAGE"
  echo "déplacement impossible (droits ?)"
  echo "Le dossier Applications n’est pas modifiable ; mets à jour depuis le DMG." > "$LOG.message"
  exit 1
fi
if ! mv "$STAGE" "$APP"; then
  mv "$OLD" "$APP"
  echo "mise en place impossible, ancienne version remise"
  echo "La mise à jour a échoué ; ton ancienne version est toujours là." > "$LOG.message"
  exit 1
fi
chmod -R u+w "$OLD" 2>/dev/null
rm -rf "$OLD"
echo "mise à jour posée"
open "$APP"
"""


def _run_install(app) -> None:
    """Fil de fond : télécharge, vérifie, prépare, quitte l’app. Le script fait le reste."""
    try:
        cached = _read_state(app)
        latest = str(cached.get("latest") or "")
        if not latest or parse_version(latest) <= parse_version(current_version()):
            raise UpdateError("Aucune version plus récente à installer.")
        zip_url = cached.get("zip_url")
        if not zip_url:
            raise UpdateError("La release ne contient pas d’archive macOS.")
        app.jobs.set(JOB, {"status": "downloading", "progress": 0.02,
                           "message": f"Téléchargement de Melos {latest}…", "version": latest})

        work = Path(tempfile.mkdtemp(prefix="melos-update-", dir=str(app.config.data_dir / "cache")))
        zip_path = work / str(cached.get("zip_name") or "Melos-macos.zip")
        _download(zip_url, zip_path, "Téléchargement", lambda p, m: app.jobs.update(JOB, progress=p, message=m))

        app.jobs.update(JOB, status="verifying", progress=0.5, message="Vérification de la mise à jour…")
        sums_url = f"https://github.com/{REPO}/releases/download/{latest}/SHA256SUMS"
        sums_status, sums_body = _http(sums_url)
        expected = _expected_sum(sums_body.decode("utf-8", "replace"), zip_path.name) if sums_status == 200 else None
        if expected:
            digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
            if digest != expected:
                raise UpdateError("La somme SHA-256 ne correspond pas ; mise à jour annulée.")
        else:
            log.warning("SHA256SUMS absent ou illisible pour %s ; poursuite sans vérification", latest)

        app.jobs.update(JOB, status="unpacking", progress=0.65, message="Décompression…")
        unpack = work / "unpacked"
        unpack.mkdir()
        # ditto, pas zipfile : le bundle embarque des liens symboliques (bin/python), que
        # zipfile transforme en fichiers texte et qui casseraient le Python embarqué.
        try:
            done = subprocess.run(["/usr/bin/ditto", "-x", "-k", str(zip_path), str(unpack)],
                                  capture_output=True, timeout=300)
        except (OSError, subprocess.SubprocessError) as exc:
            raise UpdateError("L’archive téléchargée est illisible.") from exc
        if done.returncode != 0:
            raise UpdateError("L’archive téléchargée est illisible.")
        new_app = unpack / "Melos.app"
        if not (new_app / "Contents" / "MacOS" / "Melos").is_file():
            raise UpdateError("L’archive ne contient pas Melos.app.")
        signature = subprocess.run(["/usr/bin/codesign", "--verify", "--deep", str(new_app)],
                                   capture_output=True, timeout=120)
        if signature.returncode != 0:
            raise UpdateError("La nouvelle version est mal signée ; mise à jour annulée.")

        app_path = app_bundle_path()
        if app_path is None:
            raise UpdateError("Chemin de l’application introuvable ; mets à jour depuis le DMG.")
        app.jobs.update(JOB, status="installing", progress=0.85,
                        message="Fermeture de Melos, remplacement puis réouverture…")
        script = work / "install.sh"
        script.write_text(SWAP_SCRIPT, encoding="utf-8")
        script.chmod(0o755)
        log_path = work / "install.log"
        pid = str(os.getppid())
        subprocess.Popen(["/bin/sh", str(script), str(app_path), str(new_app), pid, str(log_path)],
                         start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        app.jobs.update(JOB, status="done", progress=1.0,
                        message="Melos se ferme pour se remplacer, puis se rouvre tout seul.")
        time.sleep(0.6)
        # La coque écoute SIGTERM dans 3 s ; on passe par le Quit propre d’AppKit.
        subprocess.run(["/usr/bin/osascript", "-e",
                        f'tell application id "{BUNDLE_ID}" to quit'], timeout=10, check=False)
    except UpdateError as exc:
        log.warning("update failed: %s", exc)
        app.jobs.set(JOB, {"status": "error", "progress": 0.0, "message": str(exc)})
    except Exception as exc:  # noqa: BLE001 - un fil ne doit jamais mourir en silence
        log.exception("update crashed")
        app.jobs.set(JOB, {"status": "error", "progress": 0.0, "message": f"Échec inattendu : {exc}"})


def install(app) -> dict[str, Any]:
    """Démarre l’installation en tâche de fond. Refuse hors de l’application macOS."""
    if app.jobs.running(JOB):
        return {"started": False, "job": app.jobs.get(JOB)}
    if not is_bundled() or app_bundle_path() is None:
        raise UpdateError("La mise à jour automatique ne concerne que l’application macOS. "
                          "Ici, récupère la nouvelle version sur la page des releases.")
    if not getattr(app.config, "network", True):
        raise UpdateError("Réseau coupé (mode hors ligne).")
    cached = _read_state(app)
    latest = str(cached.get("latest") or "")
    if not latest or parse_version(latest) <= parse_version(current_version()):
        raise UpdateError("Aucune version plus récente à installer.")
    app.jobs.set(JOB, {"status": "downloading", "progress": 0.0,
                       "message": f"Préparation de Melos {latest}…", "version": latest})
    thread = threading.Thread(target=_run_install, args=(app,), name="melos-update", daemon=True)
    thread.start()
    return {"started": True, "job": app.jobs.get(JOB)}


def cleanup_workdirs(app) -> None:
    """Supprime les dossiers de mise à jour restants (après un échec ou un redémarrage)."""
    cache = Path(app.config.cache_dir)
    try:
        for entry in cache.glob("melos-update-*"):
            if entry.is_dir() and time.time() - entry.stat().st_mtime > 3600:
                _remove_tree(entry)
    except OSError as exc:
        log.info("cleanup of update folders failed: %s", exc)


def _remove_tree(path: Path) -> None:
    """Efface un dossier de mise à jour, y compris le bundle décompressé dont les dossiers sont en
    lecture seule : `rmtree(ignore_errors=True)` y échouait en silence (mesuré : 22 dossiers, 1,8 Go
    restés dans le cache). Le droit d’écriture est rendu au dossier parent avant de réessayer."""
    def retry(func, target, _exc):
        try:
            os.chmod(os.path.dirname(target), 0o700)
            if os.path.isdir(target) and not os.path.islink(target):
                os.chmod(target, 0o700)
            func(target)
        except OSError:
            pass

    shutil.rmtree(path, onexc=retry)
    if path.exists():
        log.info("update folder %s could not be fully removed", path.name)
