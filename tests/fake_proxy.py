"""A fake HTTP CONNECT proxy on 127.0.0.1 (port 0) for the proxy tests.

- Only CONNECT is accepted; any other method gets 405.
- The raw head bytes of every request are kept in `heads`.
- The CONNECT authority is mapped BY STRING to a local port (`routes`, for example
  {"tylellm.com:443": 51234}); it is never resolved. An authority that is not in the map is refused
  with 403 and kept in `refused`.
- Modes: "200" (tunnel and relay both ways), "407", "403", "502", "close" (closed before any answer)
  and "slow" (no answer for slow_s seconds, then closed).
"""

import select
import socket
import socketserver
import threading

ANSWERS = {
    "407": b"HTTP/1.1 407 Proxy Authentication Required\r\nProxy-Authenticate: Basic realm=\"test\"\r\n"
           b"Content-Length: 0\r\nConnection: close\r\n\r\n",
    "403": b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
    "502": b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
    "405": b"HTTP/1.1 405 Method Not Allowed\r\nAllow: CONNECT\r\nContent-Length: 0\r\nConnection: close\r\n\r\n",
}


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = False

    def handle_error(self, request, client_address):
        pass


class FakeProxy(object):
    def __init__(self, routes=None, mode="200", slow_s=5.0):
        self.routes = dict(routes or {})
        self.mode = mode
        self.slow_s = slow_s
        self.heads = []
        self.refused = []
        self.tunnels = 0
        self.lock = threading.Lock()
        self.stopping = threading.Event()
        proxy = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                proxy._handle(self.request)

        self.server = _Server(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.url = "http://127.0.0.1:%d" % self.port
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()

    # -- one client --------------------------------------------------------------------------------
    def _handle(self, sock):
        sock.settimeout(10)
        buf = b""
        while b"\r\n\r\n" not in buf and len(buf) < 65536:
            try:
                b = sock.recv(4096)
            except OSError:
                return
            if not b:
                break
            buf += b
        head, _, rest = buf.partition(b"\r\n\r\n")
        with self.lock:
            self.heads.append(head + b"\r\n\r\n")
        words = head.split(b"\r\n", 1)[0].split()
        if len(words) != 3 or words[0] != b"CONNECT":
            sock.sendall(ANSWERS["405"])
            return
        if self.mode == "close":
            return
        if self.mode == "slow":
            self.stopping.wait(self.slow_s)
            return
        if self.mode in ANSWERS:
            sock.sendall(ANSWERS[self.mode])
            return
        authority = words[1].decode("ascii", "replace")
        port = self.routes.get(authority)
        if port is None:
            with self.lock:
                self.refused.append(authority)
            sock.sendall(ANSWERS["403"])
            return
        try:
            up = socket.create_connection(("127.0.0.1", port), 5)
        except OSError:
            sock.sendall(ANSWERS["502"])
            return
        with self.lock:
            self.tunnels += 1
        sock.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
        try:
            if rest:
                up.sendall(rest)
            self._relay(sock, up)
        finally:
            up.close()

    def _relay(self, a, b):
        peers = {a: b, b: a}
        a.setblocking(True)
        b.setblocking(True)
        while not self.stopping.is_set():
            ready, _, _ = select.select([a, b], [], [], 0.1)
            for s in ready:
                try:
                    data = s.recv(65536)
                except OSError:
                    data = b""
                if not data:
                    return
                try:
                    peers[s].sendall(data)
                except OSError:
                    return

    # -- for the tests ---------------------------------------------------------------------------------
    @property
    def count(self):
        """CONNECT requests seen (any answer)."""
        with self.lock:
            return sum(1 for h in self.heads if h.startswith(b"CONNECT "))

    def head_lines(self, i=-1):
        """The request line and header lines of request i, as text."""
        with self.lock:
            head = self.heads[i]
        return [x for x in head.decode("latin-1").split("\r\n") if x]

    def stop(self):
        self.stopping.set()
        self.server.shutdown()
        self.server.server_close()
