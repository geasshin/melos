"""Relais d’essai devant un serveur Melos, pour les parcours hors ligne (scripts/qa_flow_offline.js).

    python scripts/qa_throttle.py <port d’écoute> <port du serveur> <octets par seconde>

Il bride le débit de l’audio (/api/stream/) : un transfert dure assez longtemps pour qu’on le mette en
pause ou qu’on recharge l’app au milieu. Il sait aussi abîmer un flux, à la demande, et compter les
requêtes audio qui lui parviennent. Commandes (GET, réponse JSON) :

    /__qa/stats          {"stream": {"/api/stream/3": 2, …}}  requêtes audio reçues depuis le dernier reset
    /__qa/reset          remet les compteurs et les coupures à zéro
    /__qa/tear?n=1       les n prochains flux audio s’arrêtent à mi-chemin, proprement, sans taille annoncée
                         (le fichier semble fini : c’est le cas qu’une garde de taille doit refuser)
    /__qa/break?n=1      les n prochains flux audio se rompent à mi-chemin (connexion fermée avant la fin)
    /__qa/stall?n=1      les n prochains flux audio se taisent à mi-chemin sans se fermer, jusqu’au reset :
                         une connexion morte que le client ne voit pas (l’app suspendue par iOS)

Outil de QA : il n’est jamais lancé par Melos.
"""
import http.client
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

LISTEN, TARGET, RATE = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])  # octets par seconde

lock = threading.Lock()
streams: dict[str, int] = {}
cuts = {"tear": 0, "break": 0, "stall": 0}
released = threading.Event()


def take(kind):
    with lock:
        if cuts[kind] > 0:
            cuts[kind] -= 1
            return True
        return False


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
        n = int((parse_qs(parts.query).get("n") or ["1"])[0])
        with lock:
            if parts.path == "/__qa/reset":
                streams.clear()
                cuts["tear"] = cuts["break"] = cuts["stall"] = 0
                released.set()
            elif parts.path == "/__qa/tear":
                cuts["tear"] = n
            elif parts.path == "/__qa/break":
                cuts["break"] = n
            elif parts.path == "/__qa/stall":
                cuts["stall"] = n
                released.clear()
            snap = {"stream": dict(streams), **cuts}
        self._json(snap)

    def _relay(self):
        if self.path.startswith("/__qa/"):
            self._control()
            return
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        conn = http.client.HTTPConnection("127.0.0.1", TARGET, timeout=60)
        headers = {k: v for k, v in self.headers.items() if k.lower() not in ("connection", "keep-alive")}
        try:
            conn.request(self.command, self.path, body=body, headers=headers)
            res = conn.getresponse()
        except OSError:
            self.send_error(502)
            return
        slow = self.path.startswith("/api/stream/") and self.command == "GET"
        tear = brk = stall = False
        if slow:
            with lock:
                path = urlsplit(self.path).path
                streams[path] = streams.get(path, 0) + 1
            if res.status == 200:
                tear = take("tear")
                brk = not tear and take("break")
                stall = not tear and not brk and take("stall")
        total = int(res.getheader("Content-Length") or 0)
        self.send_response(res.status, res.reason)
        for k, v in res.getheaders():
            low = k.lower()
            if low in ("connection", "transfer-encoding", "keep-alive"):
                continue
            if tear and low == "content-length":
                continue          # fin de flux sans taille : la fermeture fait foi
            self.send_header(k, v)
        self.send_header("Connection", "close")
        self.end_headers()
        limit = total // 2 if (tear or brk or stall) and total else None
        sent = 0
        chunk = 16384
        try:
            while True:
                want = chunk if limit is None else min(chunk, limit - sent)
                if want <= 0:
                    break
                data = res.read(want)
                if not data:
                    break
                self.wfile.write(data)
                sent += len(data)
                if slow:
                    time.sleep(len(data) / RATE)
        except (BrokenPipeError, ConnectionResetError):
            pass
        if stall:
            # Silence : la connexion reste ouverte, plus un octet ne passe, jusqu’au reset.
            released.wait(300)
        self.close_connection = True
        if brk:
            # Rupture : la connexion se ferme sous le client, qui attendait encore des octets.
            try:
                self.connection.shutdown(2)
            except OSError:
                pass

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = _relay

ThreadingHTTPServer(("127.0.0.1", LISTEN), Relay).serve_forever()
