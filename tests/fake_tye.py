"""A fake ty\\e /cad/step on 127.0.0.1 (port 0). Tests queue scripted responses; every request is
recorded (monotonic time, method, path, headers, raw body, parsed JSON)."""

import collections
import http.server
import json
import socketserver
import threading
import time

STEP_BODY = (b"ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('fake part'),'2;1');\n"
             b"FILE_NAME('fake.step','2026-12-03T00:00:00',(''),(''),'','','');\n"
             b"FILE_SCHEMA(('AUTOMOTIVE_DESIGN'));\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n")


class Resp(object):
    def __init__(self, status=200, headers=None, body=b"", delay_s=0.0, close_without_reply=False):
        self.status = status
        self.headers = list((headers or {}).items())
        self.body = body
        self.delay_s = delay_s
        self.close_without_reply = close_without_reply


def _json(status, obj, headers=None):
    h = {"Content-Type": "application/json"}
    h.update(headers or {})
    return Resp(status, h, json.dumps(obj).encode("utf-8"))


# Behaviours of spec 15.2
def F200(delay_s=0.0):
    return Resp(200, {"Content-Type": "application/step", "X-Tye-Faces": "6", "X-Tye-Bodies": "1",
                      "X-Tye-Build-Ms": "1234"}, STEP_BODY, delay_s=delay_s)


def F200_HTML():
    return Resp(200, {"Content-Type": "text/html"}, b"<html><body>hello</body></html>")


def F400():
    return _json(400, {"detail": "no recipe/features"})


def F401():
    return _json(401, {"detail": "Invalid API key"})


def F403():
    return _json(403, {"detail": "Plan downgraded to Free"})


def F422():
    return _json(422, {"detail": "build failed"})


def F422_LIST():
    return _json(422, {"detail": [{"loc": ["body", "vars"], "msg": "value is not a valid dict"}]})


def F429_RA(seconds):
    return _json(429, {"detail": "Too many requests"}, {"Retry-After": str(seconds)})


def F429_NORA():
    return _json(429, {"detail": "Too many requests"})


BAN_ADDRESS = "Your IP is temporarily blocked due to abuse. Try again in %d seconds."
BAN_KEY = "This API key is temporarily blocked due to abuse. Try again in %d seconds."


def F429_BAN():
    """The block answer before the server change of 2026-12-08: the address text, no Retry-After."""
    return _json(429, {"detail": BAN_ADDRESS % 1234, "reason": "test-only internal reason"})


def F429_BLOCK(kind, seconds=1234, retry_after=None):
    """The block answer since 2026-12-08: kind "address" or "key", the detail with `seconds` and, unless
    retry_after is False, a Retry-After header (default: the same seconds; any other value is sent as
    given). "reason" is an internal string of the server; tye-mcp must not depend on it."""
    headers = {} if retry_after is False else {"Retry-After": str(seconds if retry_after is None else retry_after)}
    detail = (BAN_KEY if kind == "key" else BAN_ADDRESS) % seconds
    return _json(429, {"detail": detail, "reason": "test-only internal reason"}, headers)


def F429_DAILY():
    return _json(429, {"detail": "Daily message limit reached (1000/1000 on PRO)"})


def F500():
    return _json(500, {"detail": "internal error"})


def F502_HTML():
    return Resp(502, {"Content-Type": "text/html"},
                b"<html>\r\n<head><title>502 Bad Gateway</title></head>\r\n<body>nginx</body></html>\r\n")


def F503():
    return _json(503, {"detail": "builder busy"})


def FSLOW(delay_s):
    return F200(delay_s=delay_s)


def FBIG():
    return Resp(200, {"Content-Type": "application/step", "Content-Length": "70000000"}, b"")


def F302(location):
    return Resp(302, {"Location": location, "Content-Type": "text/plain"}, b"moved")


def FKEYECHO(key):
    return _json(401, {"detail": "Invalid API key " + key})


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self):
        # skip HTTPServer.server_bind, which calls socket.getfqdn (a name lookup)
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = host
        self.server_port = port

    def handle_error(self, request, client_address):
        pass


class FakeTye(object):
    def __init__(self):
        self.queue = collections.deque()
        self.requests = []
        self.lock = threading.Lock()
        self.stopping = threading.Event()
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def _serve(self):
                t = time.monotonic()
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n) if n else b""
                try:
                    parsed = json.loads(raw.decode("utf-8"))
                except ValueError:
                    parsed = None
                rec = {"t": t, "method": self.command, "path": self.path, "headers": dict(self.headers.items()),
                       "raw": raw, "json": parsed}
                with fake.lock:
                    fake.requests.append(rec)
                    resp = fake.queue.popleft() if fake.queue else F200()
                if resp.delay_s:
                    fake.stopping.wait(resp.delay_s)
                self.close_connection = True
                if resp.close_without_reply:
                    return
                try:
                    self.send_response(resp.status)
                    names = [k.lower() for k, _ in resp.headers]
                    for k, v in resp.headers:
                        self.send_header(k, v)
                    if "content-length" not in names:
                        self.send_header("Content-Length", str(len(resp.body)))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    if resp.body:
                        self.wfile.write(resp.body)
                    self.wfile.flush()
                except OSError:
                    pass

            do_POST = _serve
            do_GET = _serve
            do_PUT = _serve

        self.httpd = _Server(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.url = "http://127.0.0.1:%d" % self.port
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()

    def push(self, *resps):
        with self.lock:
            self.queue.extend(resps)

    @property
    def count(self):
        with self.lock:
            return len(self.requests)

    def stop(self):
        self.stopping.set()
        self.httpd.shutdown()
        self.httpd.server_close()
