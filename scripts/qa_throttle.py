"""Relais d’essai qui bride le débit de l’audio (/api/stream/) : un transfert dure assez longtemps pour
qu’on le mette en pause ou qu’on recharge l’app en plein milieu. Outil de QA, hors du dépôt."""
import http.client
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LISTEN, TARGET, RATE = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3])  # octets par seconde


class Relay(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _relay(self):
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
        self.send_response(res.status, res.reason)
        for k, v in res.getheaders():
            if k.lower() not in ("connection", "transfer-encoding", "keep-alive"):
                self.send_header(k, v)
        self.send_header("Connection", "close")
        self.end_headers()
        slow = self.path.startswith("/api/stream/")
        chunk = 16384
        try:
            while True:
                data = res.read(chunk)
                if not data:
                    break
                self.wfile.write(data)
                if slow:
                    time.sleep(len(data) / RATE)
        except (BrokenPipeError, ConnectionResetError):
            pass
        self.close_connection = True

    do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = _relay


ThreadingHTTPServer(("127.0.0.1", LISTEN), Relay).serve_forever()
