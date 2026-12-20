"""tests/fake_tye.py behind TLS: ssl.SSLContext(PROTOCOL_TLS_SERVER) with a tests/certgen.py leaf.
The handshake runs in the request thread. Besides 127.0.0.1 it listens on ::1 at the same port when
the PC has IPv6 loopback, so https://localhost:<port> connects at once on either address family
(Windows takes about 2 s to give up on a refused loopback address)."""

import socket
import ssl

import certgen
import fake_tye


class _Server6(fake_tye._Server):
    address_family = socket.AF_INET6


class FakeTyeTLS(fake_tye.FakeTye):
    def __init__(self, cert="localhost", ipv4=True, ipv6=True):
        """cert: a certgen name (localhost, tylellm, wronghost, expired, notyet, selfsigned, lax_leaf).
        ipv4=False keeps only the ::1 listener (raises OSError when there is none)."""
        super().__init__()
        self.certs = certgen.ensure()
        self.ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.ctx.load_cert_chain(self.certs[cert], self.certs["leaf_key"])
        self.handshake_errors = []
        self._wrap(self.httpd)
        self.httpd6 = None
        if ipv6 and socket.has_ipv6:
            try:
                self.httpd6 = _Server6(("::1", self.port), self.httpd.RequestHandlerClass)
            except OSError:
                self.httpd6 = None
        if self.httpd6 is not None:
            self._wrap(self.httpd6)
            fake_tye.threading.Thread(target=self.httpd6.serve_forever, kwargs={"poll_interval": 0.05},
                                      daemon=True).start()
        if not ipv4:
            self.httpd.shutdown()
            self.httpd.server_close()
            if self.httpd6 is None:
                raise OSError("no IPv6 loopback listener")
        self.url = "https://localhost:%d" % self.port if ipv4 else "https://[::1]:%d" % self.port
        self.authority = "localhost:%d" % self.port

    def _wrap(self, httpd):
        plain = httpd.finish_request

        def finish_request(request, client_address):
            try:
                request.settimeout(10)
                tls = self.ctx.wrap_socket(request, server_side=True)
            except (OSError, ValueError) as e:
                with self.lock:
                    self.handshake_errors.append(repr(e))
                return
            try:
                plain(tls, client_address)
            finally:
                try:
                    tls.close()
                except OSError:
                    pass

        httpd.finish_request = finish_request

    def stop(self):
        super().stop()
        if self.httpd6 is not None:
            self.httpd6.shutdown()
            self.httpd6.server_close()
