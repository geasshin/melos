"""The Melos process: one HTTP server, one SQLite file, background threads.

The same process serves the macOS app's window (http://127.0.0.1:PORT) and the
iPhone PWA (LAN or Tailscale address). It listens on 0.0.0.0 by default.
"""
from __future__ import annotations

import logging
import logging.handlers
import os
import signal
import sys
import threading
import re
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from . import __version__, access, db
from .config import Config, find_avconvert, find_ffmpeg, find_js_runtime
from .keepawake import KeepAwake
from .http import (CHUNK, HttpError, Request, Response, as_response, error_response, file_response,
                   parse_query, router)

log = logging.getLogger("melos")

WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

# A permanent server logs for months: one file is capped at 5 MB and three backups are
# kept, so the log folder never exceeds 20 MB.
LOG_MAX_BYTES = 5 * 1024 * 1024
LOG_BACKUP_COUNT = 3
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


class JobBoard:
    """Thread-safe in-memory state of long jobs (import, radar check, yt-dlp update)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}

    def get(self, name: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(name)
            return dict(job) if job else None

    def set(self, name: str, state: dict[str, Any]) -> None:
        with self._lock:
            self._jobs[name] = dict(state)

    def update(self, name: str, **fields: Any) -> None:
        with self._lock:
            self._jobs.setdefault(name, {}).update(fields)

    def running(self, name: str) -> bool:
        with self._lock:
            return (self._jobs.get(name) or {}).get("status") == "running"


class MelosApp:
    def __init__(self, config: Config):
        self.config = config
        config.ensure_dirs()
        db.init(config.db_path)
        self.version = __version__
        self.started_at = time.time()
        self.jobs = JobBoard()
        self.keep_awake = KeepAwake()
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
        if getattr(self, "keep_awake", None) is not None:
            self.keep_awake.stop()
        if getattr(self, "version_stop", None) is not None:
            self.version_stop.set()
        for svc in (self.downloader, self.scheduler):
            if svc is not None:
                try:
                    svc.stop()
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
    with app.db() as conn:
        from . import db as _db
        app.keep_awake.ensure(str(_db.get_setting(conn, "keep_awake", "0")) == "1")
    stop = threading.Event()

    def _terminate(signum: int, _frame: Any) -> None:
        stop.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _terminate)
    signal.signal(signal.SIGINT, _terminate)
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
