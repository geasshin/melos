"""Relais d’essai qui endort le Mac sur commande, pour le parcours scripts/qa_flow_sleep.js (A4).

    python scripts/qa_sleep.py <port d’écoute> <port du serveur> <pid du serveur> [octets par seconde]

Un Mac qui dort ne refuse pas la connexion : il ne répond plus, les requêtes restent pendantes, puis
tout revient d’un coup au réveil. Le relais le reproduit sur le vrai processus du serveur, par
`SIGSTOP` puis `SIGCONT`, jamais en l’arrêtant (un serveur arrêté refuse tout de suite : c’est le cas
d’A1, déjà prouvé). Le relais lui-même reste éveillé : il attend le serveur sans délai, comme un
client attend un Mac endormi.

Il bride aussi l’audio (/api/stream/), pour qu’un titre qui n’est pas sur l’appareil soit encore en
train de descendre quand le Mac s’endort. Commandes (GET, réponse JSON, horloge en millisecondes) :

    /__qa/sleep?s=30     SIGSTOP au serveur, SIGCONT tout seul après s secondes (même si le parcours meurt)
    /__qa/wake           SIGCONT tout de suite ; au réveil, l’audio repasse à plein débit
    /__qa/rate?bps=N     débit de l’audio, en octets par seconde (0 : sans bride)
    /__qa/state          {"asleep", "slept_at", "woke_at", "rate", "stream": {...}}

Outil de QA : il n’est jamais lancé par Melos, et il ne sert que le dossier d’essai qu’on lui donne.
"""
import http.client
import json
import os
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

LISTEN, TARGET, PID = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])
state = {"asleep": False, "slept_at": 0, "woke_at": 0, "rate": int(sys.argv[4]) if len(sys.argv) > 4 else 0}
streams: dict[str, int] = {}
lock = threading.Lock()
timer: threading.Timer | None = None


def now_ms() -> int:
    return int(time.time() * 1000)


def wake() -> None:
    with lock:
        if state["asleep"]:
            # La bride ne sert qu’à ce que le titre ne soit pas entier quand le Mac s’endort ; au
            # réveil, le Mac sert à plein débit, sinon le délai jusqu’au son mesurerait la bride.
            state["rate"] = 0
            os.kill(PID, signal.SIGCONT)
            state["asleep"] = False
            state["woke_at"] = now_ms()


def sleep(seconds: float) -> None:
    global timer
    with lock:
        if timer:
            timer.cancel()
        if not state["asleep"]:
            os.kill(PID, signal.SIGSTOP)
            state["asleep"] = True
            state["slept_at"] = now_ms()
        timer = threading.Timer(seconds, wake)
        timer.daemon = True
        timer.start()


class Relay(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _json(self, data):
        body = json.dumps(data).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def _control(self):
        parts = urlsplit(self.path)
        q = parse_qs(parts.query)
        if parts.path == "/__qa/sleep":
            sleep(float((q.get("s") or ["30"])[0]))
        elif parts.path == "/__qa/wake":
            wake()
        elif parts.path == "/__qa/rate":
            state["rate"] = int((q.get("bps") or ["0"])[0])
        elif parts.path == "/__qa/reset":
            streams.clear()
        self._json({**state, "now": now_ms(), "stream": dict(streams)})

    def _relay(self):
        if self.path.startswith("/__qa/"):
            self._control()
            return
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        # Aucun délai : un client qui parle à un Mac endormi attend, c’est lui qui abandonne.
        conn = http.client.HTTPConnection("127.0.0.1", TARGET, timeout=None)
        headers = {k: v for k, v in self.headers.items() if k.lower() not in ("connection", "keep-alive")}
        try:
            conn.request(self.command, self.path, body=body, headers=headers)
            res = conn.getresponse()
        except OSError:
            self.send_error(502)
            return
        slow = self.path.startswith("/api/stream/") and self.command == "GET"
        if slow:
            with lock:
                path = urlsplit(self.path).path
                streams[path] = streams.get(path, 0) + 1
        self.send_response(res.status, res.reason)
        for k, v in res.getheaders():
            if k.lower() in ("connection", "transfer-encoding", "keep-alive"):
                continue
            self.send_header(k, v)
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            while True:
                data = res.read(16384)
                if not data:
                    break
                self.wfile.write(data)
                rate = state["rate"]
                if slow and rate:
                    time.sleep(len(data) / rate)
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        self.close_connection = True

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = _relay


signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
try:
    ThreadingHTTPServer(("127.0.0.1", LISTEN), Relay).serve_forever()
finally:
    # Le relais ne laisse jamais un serveur endormi derrière lui.
    wake()
