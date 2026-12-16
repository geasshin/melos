"""The Melos process: one HTTP server, one SQLite file, background threads.

The same process serves the macOS app's window (http://127.0.0.1:PORT) and the
iPhone PWA (LAN or Tailscale address). It listens on 0.0.0.0 by default.
"""
from __future__ import annotations

import json
import logging
import logging.handlers
import os
import signal
import sqlite3
import sys
import threading
import re
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlsplit

from . import __version__, access, db
from .config import Config, find_avconvert, find_ffmpeg, find_js_runtime
from .http import (CHUNK, HttpError, Request, Response, as_response, error_response, file_response,
                   parse_query, router)

log = logging.getLogger("melos")

WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

# A job writes its whole state to the `jobs` table, progress included. The import reports every
# batch, so progress is written at most once per second per job; a status change always is.
JOB_WRITE_INTERVAL = 1.0

# A thread was working when the process died: the job is interrupted, not finished. The statuses of
# the yt-dlp update are the steps of its download and install, which no restart resumes either.
IN_FLIGHT_STATUSES = frozenset({"running", "downloading", "verifying", "unpacking", "installing"})

# A permanent server logs for months: one file is capped at 5 MB and three backups are
# kept, so the log folder never exceeds 20 MB.
LOG_MAX_BYTES = 5 * 1024 * 1024
LOG_BACKUP_COUNT = 3
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"

# La coque macOS pose MELOS_PARENT_PID en lançant le serveur. Si elle meurt sans avoir pu
# l’arrêter (SIGKILL, panique, mise à jour du bundle), le serveur voit ce pid disparaître et sort
# seul au lieu de garder le port 8642. Lancé par launchd (serveur permanent) ou à la main, la
# variable est absente : rien n’est surveillé et le processus vit normalement.
PARENT_ENV = "MELOS_PARENT_PID"
PARENT_CHECK_INTERVAL = 2.0


def parent_pid(raw: str | None = None) -> int | None:
    """Le pid de la coque macOS, ou None quand Melos tourne seul (launchd, ligne de commande).

    Sans la variable, aucune surveillance : le serveur permanent doit vivre sans application.
    Une valeur illisible ou absurde est ignorée de la même façon, avec une ligne au journal.
    """
    value = os.environ.get(PARENT_ENV) if raw is None else raw
    if not value:
        return None
    try:
        pid = int(str(value).strip())
    except (TypeError, ValueError):
        log.warning("%s illisible (%r) : le parent n’est pas surveillé", PARENT_ENV, value)
        return None
    # 0 et les négatifs visent un groupe de processus, 1 est launchd : aucun n’est une coque.
    if pid <= 1:
        log.warning("%s hors domaine (%r) : le parent n’est pas surveillé", PARENT_ENV, value)
        return None
    return pid


def parent_alive(pid: int) -> bool:
    """Le processus `pid` existe-t-il encore ? C’est le test qui décide de l’arrêt du serveur."""
    if pid <= 1:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # il existe, on n’a seulement pas le droit de le signaler
    except OSError:
        return False
    return True


def watch_parent(pid: int, stop: Callable[[], None],
                 interval: float = PARENT_CHECK_INTERVAL) -> threading.Thread:
    """Arrête le serveur dès que la coque a disparu, sans jamais toucher au fil qui sert.

    `stop` est appelé depuis ce fil de surveillance (jamais depuis un gestionnaire de signal) :
    `httpd.shutdown` remplit ce contrat, il rend la main dès que `serve_forever` s’arrête.
    """
    def loop() -> None:
        while True:
            time.sleep(interval)
            if parent_alive(pid):
                continue
            # Avertissement, pas information : c’est un arrêt que personne n’a demandé, et il doit
            # rester dans la sortie d’erreur, qui ne garde que les avertissements.
            log.warning("La coque Melos (pid %s) a disparu : arrêt du serveur.", pid)
            stop()
            return

    thread = threading.Thread(target=loop, name="melos-parent-watch", daemon=True)
    thread.start()
    return thread


class JobBoard:
    """Thread-safe state of long jobs (import, radar check, updates), mirrored in the `jobs` table.

    A job lives in memory and on disk: every `set`/`update` writes the whole state to the database
    through a short connection (never held), so a restart can read it back instead of showing a
    job that no longer exists. Progress arrives in bursts (the import reports every batch): the
    write is capped at one per second per job, but a status change is always written at once.
    """

    def __init__(self, db_path: Path | str | None = None,
                 clock: Callable[[], float] | None = None) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._db_path = Path(db_path) if db_path is not None else None
        self._clock = clock or time.monotonic
        self._written: dict[str, float] = {}
        # Writes are serialised apart from the state lock: a slow database must not freeze `get`,
        # which every HTTP request calls, and the last write must be the freshest state.
        self._write_lock = threading.Lock()

    def get(self, name: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(name)
            return dict(job) if job else None

    def states(self) -> dict[str, dict[str, Any]]:
        """Every known job, copied: what GET /api/jobs renders."""
        with self._lock:
            return {name: dict(state) for name, state in self._jobs.items()}

    def set(self, name: str, state: dict[str, Any]) -> None:
        with self._lock:
            changed = state.get("status") != (self._jobs.get(name) or {}).get("status")
            self._jobs[name] = dict(state)
        self._persist(name, changed)

    def update(self, name: str, **fields: Any) -> None:
        with self._lock:
            job = self._jobs.setdefault(name, {})
            changed = "status" in fields and fields["status"] != job.get("status")
            job.update(fields)
        self._persist(name, changed)

    def running(self, name: str) -> bool:
        with self._lock:
            return (self._jobs.get(name) or {}).get("status") == "running"

    # -------------------------------------------------------------- persistence
    def recover(self) -> None:
        """Read the stored states back, then mark interrupted what a restart left in flight.

        Called once when the server starts: a thread killed by a restart could not write its final
        state, and a screen showing "running" would lie until the next job. The state is kept (the
        folder of an import) so the job can be relaunched, and a notice tells the user what died.
        """
        path = self._db_path
        if path is None:
            return
        interrupted: list[tuple[str, dict[str, Any]]] = []
        with db.connect(path) as conn:
            stored: dict[str, dict[str, Any]] = {}
            for row in conn.execute("SELECT name, state FROM jobs").fetchall():
                try:
                    state = json.loads(row["state"])
                except (TypeError, ValueError):
                    continue
                if isinstance(state, dict):
                    stored[str(row["name"])] = state
            stamp = db.now_iso()
            for name, state in stored.items():
                if state.get("status") not in IN_FLIGHT_STATUSES:
                    continue
                state = {**state, "status": "interrupted"}
                stored[name] = state
                conn.execute("UPDATE jobs SET status = 'interrupted', state = ?, updated_at = ? "
                             "WHERE name = ?", (json.dumps(state, ensure_ascii=False), stamp, name))
                interrupted.append((name, state))
            for name, state in interrupted:
                message = _interrupted_message(name, state)
                if message:
                    # Import local : notices lit db, l’importer en tête de module bouclerait.
                    from .notices import push
                    push(conn, f"job_interrupted:{name}", message)
        with self._lock:
            for name, state in stored.items():
                self._jobs.setdefault(name, state)

    def _persist(self, name: str, status_changed: bool) -> None:
        path = self._db_path
        if path is None:
            return
        with self._write_lock:
            now = self._clock()
            last = self._written.get(name)
            if not status_changed and last is not None and now - last < JOB_WRITE_INTERVAL:
                return
            with self._lock:
                job = self._jobs.get(name)
                if not job:
                    return
                snapshot = dict(job)
            # Recorded before the write: a database that refuses the write must not be hammered
            # on every progress report of the same second.
            self._written[name] = now
            try:
                with db.connect(path) as conn:
                    conn.execute(
                        "INSERT INTO jobs (name, status, state, updated_at) VALUES (?, ?, ?, ?) "
                        "ON CONFLICT(name) DO UPDATE SET status = excluded.status, "
                        "state = excluded.state, updated_at = excluded.updated_at",
                        (name, str(snapshot.get("status") or ""),
                         json.dumps(snapshot, ensure_ascii=False), db.now_iso()))
            except (sqlite3.Error, TypeError, ValueError) as exc:
                # A job must keep running even when its state cannot be kept (a value JSON refuses,
                # a database gone with the test).
                log.warning("état du travail %s non écrit : %s", name, exc)


def _interrupted_message(name: str, state: dict[str, Any]) -> str | None:
    """The notice of an interrupted job, or None when Melos has nothing useful to say about it.

    The client shows it with a « Relancer » button (static/js/jobs.js): the sentence says what
    died, the button is the way back, so the message never names a screen to go to.
    """
    from .follows import RADAR_JOB
    from .library import IMPORT_JOB
    if name == IMPORT_JOB:
        folder = Path(str(state.get("path") or "")).name
        subject = f"L’import du dossier {folder}" if folder else "L’import de dossier"
        return f"{subject} a été interrompu par un redémarrage."
    if name == RADAR_JOB:
        return "La vérification des nouveautés a été interrompue par un redémarrage."
    return None


class MelosApp:
    def __init__(self, config: Config):
        self.config = config
        config.ensure_dirs()
        db.init(config.db_path)
        self.version = __version__
        self.started_at = time.time()
        self.jobs = JobBoard(config.db_path)
        self.jobs.recover()
        self.tools = {
            "ffmpeg": find_ffmpeg(),
            "avconvert": find_avconvert(),
            "js_runtime": find_js_runtime(),
        }
        from .deezer import DeezerClient
        from .ytmusic import YTMusicClient
        self.deezer = DeezerClient(cache_dir=config.cache_dir / "deezer", enabled=config.network)
        self.ytm = YTMusicClient(enabled=config.network)
        self.downloader = None
        self.scheduler = None
        self._music_dir_cache: Path | None = None
        self._lock = threading.RLock()
        self.restart_requested = False
        self.http_server = None

    # -------------------------------------------------------------- data
    def db(self):
        return db.connect(self.config.db_path)

    def music_dir(self) -> Path:
        with self._lock:
            if self._music_dir_cache is None:
                with self.db() as conn:
                    value = db.get_setting(conn, "music_dir")
                path = Path(value).expanduser() if value else self.config.music_dir
                path.mkdir(parents=True, exist_ok=True)
                self._music_dir_cache = path
            return self._music_dir_cache

    def set_music_dir(self, path: Path) -> None:
        with self._lock:
            path.mkdir(parents=True, exist_ok=True)
            with self.db() as conn:
                db.set_setting(conn, "music_dir", str(path))
            self._music_dir_cache = path

    # -------------------------------------------------------------- background
    def start_background(self) -> None:
        if not self.config.background:
            return
        from .downloader import DownloadWorker
        from .scheduler import Scheduler
        # Un dossier de mise à jour laissé par un échec ou par un arrêt en plein travail ne sert plus :
        # il part au démarrage. Sans cet appel, `cleanup_workdirs` n’était jamais lancée et le cache
        # gardait chaque tentative, une centaine de Mo par mise à jour (mesuré : 13 dossiers, 2,9 Go).
        threading.Thread(target=_clean_update_dirs, args=(self,), name="melos-update-cleanup",
                         daemon=True).start()
        self.downloader = DownloadWorker(self)
        self.downloader.start()
        self.scheduler = Scheduler(self)
        self.scheduler.start()
        self.version_stop = threading.Event()
        self.version_watch = threading.Thread(target=_watch_bundle_version, args=(self.version_stop,),
                                              name="melos-version", daemon=True)
        self.version_watch.start()

    def wake_downloader(self) -> None:
        if self.downloader is not None:
            self.downloader.wake()

    def request_restart(self) -> None:
        """Stop serving, then serve() re-executes the same command (new yt-dlp, new settings)."""
        self.restart_requested = True
        server = getattr(self, "http_server", None)
        if server is not None:
            threading.Timer(0.3, server.shutdown).start()

    def stop(self) -> None:
        if getattr(self, "version_stop", None) is not None:
            self.version_stop.set()
        for svc in (self.downloader, self.scheduler):
            if svc is not None:
                try:
                    svc.stop()
                except Exception:
                    pass


def _clean_update_dirs(app: "MelosApp") -> None:
    """Efface les dossiers de mise à jour abandonnés, en tâche de fond, jamais au prix du démarrage."""
    from . import updates
    try:
        updates.cleanup_workdirs(app)
    except Exception:
        pass


def _watch_bundle_version(stop: threading.Event) -> None:
    """Relance le serveur quand le bundle sur disque ne porte plus la version chargée en mémoire.

    Une mise à jour remplace Melos.app pendant que le serveur tourne (l’ancien code reste en
    mémoire). Sans cette surveillance, il faudrait redémarrer le Mac pour voir la nouvelle version.
    """
    source = Path(__file__).resolve().parent / "__init__.py"
    while not stop.wait(20):
        try:
            text = source.read_text(encoding="utf-8")
        except OSError:
            continue
        match = re.search(r'__version__\s*=\s*"([^"]+)"', text)
        if not match or match.group(1) == __version__:
            continue
        log.info("bundle version %s differs from loaded %s; restarting", match.group(1), __version__)
        time.sleep(1.0)
        os.execv(sys.executable, [sys.executable, "-m", "melos", *sys.argv[1:]])


def _host_only(value: str | None) -> str:
    if not value:
        return ""
    value = value.strip().lower()
    if "://" in value:
        value = urlsplit(value).netloc
    return value


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Melos/" + __version__
    app: MelosApp = None  # type: ignore[assignment]

    def do_GET(self) -> None: self._dispatch("GET")
    def do_HEAD(self) -> None: self._dispatch("HEAD")
    def do_POST(self) -> None: self._dispatch("POST")
    def do_PUT(self) -> None: self._dispatch("PUT")
    def do_PATCH(self) -> None: self._dispatch("PATCH")
    def do_DELETE(self) -> None: self._dispatch("DELETE")

    def do_OPTIONS(self) -> None:
        self._write(Response(status=204, headers={"Allow": "GET, HEAD, POST, PUT, PATCH, DELETE"}), "OPTIONS")

    def log_message(self, fmt: str, *args: Any) -> None:  # quiet by default
        if os.environ.get("MELOS_DEBUG"):
            log.debug("%s - %s", self.address_string(), fmt % args)

    # -------------------------------------------------------------- core
    def _origin_ok(self) -> bool:
        """Refuse writes coming from another site. Same-origin pages and curl pass."""
        if (self.headers.get("Sec-Fetch-Site") or "").lower() == "cross-site":
            return False
        origin = self.headers.get("Origin")
        if not origin or origin == "null":
            return origin is None
        origin_host = _host_only(origin)
        allowed = {_host_only(self.headers.get("Host")), _host_only(self.headers.get("X-Forwarded-Host"))}
        if origin_host in allowed:
            return True
        return origin_host.split(":")[0].endswith(".ts.net")

    def _dispatch(self, method: str) -> None:
        parts = urlsplit(self.path)
        path = parts.path or "/"
        length = int(self.headers.get("Content-Length") or 0)
        if length > 32 * 1024 * 1024:
            self._write(error_response(HttpError(413, "Requête trop volumineuse.", "too_large")), method)
            return
        body = self.rfile.read(length) if length else b""
        if not access.client_allowed(self.app, self.client_address[0]):
            self._write(error_response(HttpError(403, access.MESSAGE, "network_denied")), method)
            return
        req = Request(method=method, path=path, query=parse_query(parts.query), headers=self.headers,
                      body=body, app=self.app)
        try:
            if method in WRITE_METHODS and not self._origin_ok():
                raise HttpError(403, "Requête refusée : origine différente.", "bad_origin")
            if path.startswith("/api/") or path.startswith("/media/"):
                handler, params = router.resolve(method, path)
                req.params = params
                resp = as_response(handler(req))
            else:
                resp = self._static(req)
        except HttpError as err:
            resp = error_response(err)
        except Exception as exc:  # never crash the server on a handler bug
            log.error("handler error %s %s: %s\n%s", method, path, exc, traceback.format_exc())
            resp = error_response(HttpError(500, "Erreur interne du serveur.", "internal"))
        self._write(resp, method)

    def _static(self, req: Request) -> Response:
        if req.method not in ("GET", "HEAD"):
            raise HttpError(405, "Méthode non autorisée.")
        static_dir = self.app.config.static_dir
        rel = req.path.lstrip("/") or "index.html"
        if rel.endswith("/"):
            rel += "index.html"
        target = (static_dir / rel).resolve()
        if not str(target).startswith(str(static_dir) + os.sep) or not target.is_file():
            raise HttpError(404, "Fichier introuvable.")
        cache = "no-cache"
        if "/vendor/" in req.path or "/fonts/" in req.path:
            cache = "public, max-age=604800"
        return file_response(req, target, cache_control=cache)

    def _write(self, resp: Response, method: str) -> None:
        try:
            self.send_response(resp.status)
            headers = dict(resp.headers)
            if resp.file is None and "Content-Length" not in headers:
                headers["Content-Length"] = str(len(resp.body))
            headers.setdefault("X-Content-Type-Options", "nosniff")
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            if method == "HEAD" or resp.status in (204, 304):
                return
            if resp.file is not None:
                path, start, length = resp.file
                with open(path, "rb") as f:
                    f.seek(start)
                    remaining = length
                    while remaining > 0:
                        chunk = f.read(min(CHUNK, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
            elif resp.body:
                self.wfile.write(resp.body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, TimeoutError):
            # Safari cancels audio range requests all the time while seeking.
            self.close_connection = True


class MelosServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    request_queue_size = 64

    def handle_error(self, request, client_address) -> None:
        """Clients drop keep-alive and range connections all the time (Safari seeking, iPhone sleeping)."""
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, BrokenPipeError, ConnectionAbortedError, TimeoutError)):
            return
        log.error("connection error from %s: %s", client_address[0], exc, exc_info=True)


def make_server(app: MelosApp, host: str, port: int) -> MelosServer:
    from . import routes  # noqa: F401  (registers every route on the global router)
    handler = type("MelosHandler", (Handler,), {"app": app})
    return MelosServer((host, port), handler)


def make_file_handler(path: str | Path, max_bytes: int = LOG_MAX_BYTES,
                      backup_count: int = LOG_BACKUP_COUNT) -> logging.handlers.RotatingFileHandler:
    """A rotating log file; the arguments exist so tests can force rollovers cheaply."""
    handler = logging.handlers.RotatingFileHandler(
        path, maxBytes=max_bytes, backupCount=backup_count, encoding="utf-8")
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    return handler


def setup_logging(config: Config) -> None:
    root = logging.getLogger("melos")
    if root.handlers:
        return
    root.setLevel(logging.DEBUG if os.environ.get("MELOS_DEBUG") else logging.INFO)
    stream = logging.StreamHandler(sys.stderr)
    stream.setFormatter(logging.Formatter(LOG_FORMAT))
    root.addHandler(stream)
    try:
        fileh = make_file_handler(config.logs_dir / "melos.log")
        root.addHandler(fileh)
    except OSError:
        pass
    else:
        # Le journal tournant garde tout ; la sortie d’erreur, que l’app macOS et le LaunchAgent
        # copient dans un fichier qui ne tourne pas, ne garde que les avertissements et les erreurs
        # (mesuré : 1,4 Mo en dix jours, le même volume que melos.log, écrit deux fois).
        stream.setLevel(logging.WARNING)


def serve(config: Config) -> int:
    config.ensure_dirs()
    setup_logging(config)
    app = MelosApp(config)
    try:
        server = make_server(app, config.host, config.port)
    except OSError as exc:
        log.error("Port %s indisponible : %s", config.port, exc)
        return 2
    app.http_server = server
    app.start_background()
    stop = threading.Event()

    def _terminate(signum: int, _frame: Any) -> None:
        stop.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _terminate)
    signal.signal(signal.SIGINT, _terminate)
    parent = parent_pid()
    if parent is not None:
        # Lancé par la coque : s’il ne reste plus personne pour arrêter ce processus, il s’arrête.
        log.info("Surveillance de la coque Melos (pid %s).", parent)
        watch_parent(parent, server.shutdown)
    log.info("Melos %s sur http://127.0.0.1:%s (écoute %s), données %s", __version__, config.port,
             config.host, config.data_dir)
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        app.stop()
        server.server_close()
    if app.restart_requested:
        log.info("Relance de Melos…")
        os.execv(sys.executable, [sys.executable, "-m", "melos", *sys.argv[1:]])
    return 0
