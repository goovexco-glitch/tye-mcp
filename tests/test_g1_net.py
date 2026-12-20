"""0.2.0 network tests (G1_NET_*, G1_TLS_*): proxy, extra CA file and failures before anything is sent.
Offline: every connection goes to tests/fake_proxy.py or tests/fake_tye_tls.py on loopback, behind the
socket guard. Names other than loopback are only ever handled as strings (the fake proxy maps the
CONNECT authority without resolving it) or by an injected connect. The S11 connect strategy moved to
0.2.1 (AC4 size budget), so its cases skip."""

S11_MOVED = "S11 (connect strategy) moved to 0.2.1 under the AC4 size budget"

import ast
import base64
import binascii
import errno
import json
import os
import re
import socket
import ssl
import time
import unittest

import certgen
import common
import fake_proxy
import fake_tye
import fake_tye_tls
import guard
from stdio_client import ServerProcess, result_text

BOX = [{"op": "box", "params": {"dx": 10, "dy": 20, "dz": 5}, "label": "b"}]
PROXY_ENV = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy", "NO_PROXY",
             "no_proxy", "SSL_CERT_FILE", "SSL_CERT_DIR")


def certs():
    return certgen.ensure()


def builder(base, extra=None, hooks=None, scale=common.BUILD_SCALE):
    """A Builder in this process. extra: env changes (None removes a variable)."""
    m = common.server_module()
    env = {"TYE_BASE_URL": base, "TYE_API_KEY": common.FAKE_KEY, "TYE_OUTPUT_DIR": common.fresh_dir("out"),
           "TYE_STATE_DIR": common.fresh_dir("state"), "TYE_MCP_TEST_TIMESCALE": scale,
           "TYE_BUILD_TIMEOUT_S": "120"}
    for k, v in (extra or {}).items():
        if v is None:
            env.pop(k, None)
        else:
            env[k] = v
    cfg = m.Config(env, hooks)
    return m, cfg, m.Builder(cfg, m.Limiter(cfg))


def run(m, b, n=1):
    return b.run({"features": BOX}, m.Call(n, common.MODERN))


def state_files(cfg):
    """The ledger and long-run files as bytes (limits.json also keeps the local pacing times)."""
    out = {}
    for f in ("ledger.json", "longrun.json"):
        p = os.path.join(cfg.state_dir, f)
        if os.path.isfile(p):
            with open(p, "rb") as fh:
                out[f] = fh.read()
    return out


COUNTERS = ("outcomes", "consecutiveFailures", "trips", "tripReason", "sent", "pausedUntil", "pauseReason",
            "keyRefusals", "day", "dayBytes")


def state_of(b):
    """Breaker, ledger and pause state (not the local pacing times of limits.json)."""
    st = b.limiter.update(lambda st, now: json.loads(json.dumps(st)))
    return dict((k, st.get(k)) for k in COUNTERS)


def closed_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def no_proxy_env(extra=None):
    env = dict((k, None) for k in PROXY_ENV)
    env.update(extra or {})
    return env


class TlsCase(unittest.TestCase):
    cert = "localhost"

    def setUp(self):
        self.fake = fake_tye_tls.FakeTyeTLS(self.cert)
        self.addCleanup(self.fake.stop)
        self.ca = certs()["ca"]


# ---------------------------------------------------------------------------------------------
# Proxy
# ---------------------------------------------------------------------------------------------

class TestProxy(TlsCase):
    def proxy(self, mode="200", routes=None, slow_s=5.0):
        px = fake_proxy.FakeProxy(routes if routes is not None else {self.fake.authority: self.fake.port}, mode,
                                  slow_s)
        self.addCleanup(px.stop)
        return px

    def test_G1_NET_01_explicit_proxy_headers(self):
        px = self.proxy()
        m, cfg, b = builder(self.fake.url, {"TYE_CA_FILE": self.ca, "TYE_PROXY": px.url})
        res = run(m, b)
        self.assertFalse(res.is_error, res.text)
        self.assertEqual(px.count, 1)
        self.assertEqual(px.tunnels, 1)
        lines = px.head_lines()
        # Python 3.10 and 3.11 send CONNECT with HTTP/1.0, 3.12 and later with HTTP/1.1
        self.assertRegex(lines[0], r"^CONNECT %s HTTP/1\.[01]$" % re.escape(self.fake.authority))
        names = [x.split(":", 1)[0] for x in lines[1:]]
        self.assertIn("Host", names)
        self.assertLessEqual(set(names), {"Host", "User-Agent", "Proxy-Authorization"})
        self.assertNotIn("Proxy-Authorization", names)                  # no userinfo, no credentials header
        head = b"".join(px.heads)
        self.assertNotIn(b"Authorization:", head.replace(b"Proxy-Authorization:", b""))
        self.assertNotIn(b"gx_", head)
        key = common.FAKE_KEY.encode("ascii")
        for x in lines[1:]:                                              # nor the key in base64
            for word in x.split(":", 1)[1].strip().encode("latin-1").split():
                try:
                    self.assertNotIn(key, base64.b64decode(word + b"=" * (-len(word) % 4)))
                except (binascii.Error, ValueError):
                    pass
        self.assertIn("User-Agent: tye-mcp/%s" % m.SERVER_VERSION, lines)
        # the key went inside the tunnel, to the fake
        self.assertEqual(self.fake.count, 1)
        self.assertEqual(self.fake.requests[0]["headers"]["Authorization"], "Bearer " + common.FAKE_KEY)
        self.assertIn("proxy %s (setting)" % px.url, m.ready_line(cfg, cfg.env))

    def test_G1_NET_01_tls_checks_run_through_the_proxy(self):
        """The certificate and the host-name check run end to end inside the tunnel: a self-signed leaf
        and a leaf for another name behind the proxy are refused after CONNECT, before any request."""
        for cert, want in (("selfsigned", "is intercepting secure connections"),
                           ("wronghost", "The certificate does not match localhost.")):
            fake = fake_tye_tls.FakeTyeTLS(cert)
            self.addCleanup(fake.stop)
            px = self.proxy(routes={fake.authority: fake.port})
            m, cfg, b = builder(fake.url, {"TYE_CA_FILE": self.ca, "TYE_PROXY": px.url})
            res = run(m, b)
            self.assertTrue(res.text.startswith("[UNREACHABLE] Could not reach ty\\e at %s." % fake.url), res.text)
            self.assertIn(want, res.text, cert)
            self.assertIn("The key was not sent.", res.text)
            self.assertEqual(px.tunnels, 1, cert)            # the tunnel was made: the TLS check refused
            self.assertEqual(fake.count, 0, cert)            # no request, so no key, reached the far end

    def test_G1_NET_01_connect_header_guard(self):
        m = common.server_module()
        self.assertEqual(m.tunnel_headers("tylellm.com", 443, {"auth": None}),
                         {"Host": "tylellm.com:443", "User-Agent": "tye-mcp/%s" % m.SERVER_VERSION})
        ok = "Basic " + base64.b64encode(b"user:pass").decode("ascii")
        self.assertEqual(m.tunnel_headers("tylellm.com", 443, {"auth": ok})["Proxy-Authorization"], ok)
        for auth in ("Basic " + common.FAKE_KEY,                                     # plain
                     "Basic " + base64.b64encode((common.FAKE_KEY + ":x").encode()).decode(),   # the user name
                     "Basic " + base64.b64encode(("u:" + common.FAKE_KEY).encode()).decode()):  # the password
            with self.assertRaises(ValueError):
                m.tunnel_headers("tylellm.com", 443, {"auth": auth})

    def test_G1_NET_03_proxy_failures_are_unreachable(self):
        cases = {"407": "The proxy asks for a sign-in.",
                 "403": "The proxy refused the connection to localhost (HTTP 403).",
                 "502": "The proxy refused the connection to localhost (HTTP 502).",
                 "close": "The proxy closed the connection.",
                 "slow": "did not answer within 15 seconds."}
        for mode, want in cases.items():
            px = self.proxy(mode, slow_s=3.0)
            m, cfg, b = builder(self.fake.url, {"TYE_CA_FILE": self.ca, "TYE_PROXY": px.url})
            before_state, before_files = state_of(b), state_files(cfg)
            res = run(m, b)
            self.assertTrue(res.is_error, mode)
            self.assertTrue(res.text.startswith("[UNREACHABLE] Could not reach ty\\e at %s." % self.fake.url), res.text)
            self.assertIn(want, res.text, mode)
            self.assertIn("The key was not sent.", res.text)
            self.assertNotIn("blocks a network address", res.text)
            self.assertEqual(state_of(b), before_state, mode)
            self.assertEqual(state_files(cfg), before_files, mode)
            self.assertEqual(px.count, 1, mode)
        self.assertEqual(self.fake.count, 0)

    def test_G1_NET_04_invalid_proxy_values(self):
        for value, want in (("https://proxy.example:3128", "An https:// proxy address is not supported."),
                            ("socks5://127.0.0.1:1080", "A SOCKS proxy is not supported."),
                            ("http://127.0.0.1", "The proxy address needs a port"),
                            ("proxy please", "TYE_PROXY must be off, env, system or an address"),
                            ("http://127.0.0.1:3128/path", "Use a proxy address of the form http://host:port.")):
            m, cfg, b = builder(self.fake.url, {"TYE_PROXY": value})
            self.assertIn(", proxy invalid,", m.ready_line(cfg, cfg.env), value)
            res = run(m, b)
            self.assertTrue(res.text.startswith("[CONFIG_INVALID] "), res.text)
            self.assertIn("TYE_PROXY", res.text)
            self.assertIn(want, res.text, value)
        m, cfg, b = builder(self.fake.url, {"TYE_PROXY": "env"},
                            {"getproxies": lambda: {"https": "socks5://127.0.0.1:1080"}, "proxy_bypass": lambda h: False})
        res = run(m, b)
        self.assertTrue(res.text.startswith("[CONFIG_INVALID] TYE_PROXY is env, but the https proxy in the "
                                            "environment (HTTPS_PROXY) is not valid."), res.text)
        m, cfg, b = builder(self.fake.url, {"TYE_PROXY": "system"},
                            {"getproxies": lambda: {"https": "https://proxy.example:3128"}, "proxy_bypass": lambda h: False})
        self.assertIn("this computer's https proxy setting is not valid", run(m, b).text)
        # a key as the proxy user name or password would reach the proxy in base64: refused at startup
        px = self.proxy()
        tail = common.FAKE_KEY[3:]                                     # percent-encoded "_": checked decoded
        for value in ("http://%s@127.0.0.1:%d" % (common.FAKE_KEY, px.port),
                      "http://user:%s@127.0.0.1:%d" % (common.FAKE_KEY, px.port),
                      "http://u:gx%%5F%s@127.0.0.1:%d" % (tail, px.port),
                      "http://gx%%5f%s:p@127.0.0.1:%d" % (tail, px.port)):
            m, cfg, b = builder(self.fake.url, {"TYE_PROXY": value, "TYE_CA_FILE": self.ca})
            line_ = m.ready_line(cfg, cfg.env)
            self.assertIn(", proxy invalid,", line_)
            res = run(m, b)
            # then the host's hint on where to change TYE_PROXY
            self.assertTrue(res.text.startswith("[CONFIG_INVALID] The proxy setting (TYE_PROXY) is not valid. The "
                                                "proxy user name or password looks like a ty\\e API key. "), res.text)
            for t in (line_, res.text):
                self.assertNotIn("gx_", t)
                self.assertNotIn(tail, t)
        m, cfg, b = builder(self.fake.url, {"TYE_PROXY": "env", "TYE_CA_FILE": self.ca},
                            {"getproxies": lambda: {"https": "http://u:%s@127.0.0.1:%d" % (common.FAKE_KEY, px.port)},
                             "proxy_bypass": lambda h: False})
        self.assertIn("looks like a ty\\e API key", run(m, b).text)
        self.assertEqual(px.count, 0)
        self.assertEqual(self.fake.count, 0)

    def test_G1_NET_04_recipe_tools_still_work(self):
        s = ServerProcess(self.fake.url, key=None, name="g1-net-04",
                          env_extra=no_proxy_env({"TYE_PROXY": "socks5://127.0.0.1:1080"}))
        self.addCleanup(s.stop)
        s.init()
        r = s.call("tye_recipe_guide", {})
        self.assertFalse(r["result"]["isError"])
        r = s.call("tye_check_recipe", {"features": BOX})
        self.assertFalse(r["result"]["isError"], result_text(r))
        self.assertIn(", proxy invalid,", s.stderr_text())

    def test_G1_NET_05_proxy_credentials(self):
        px = self.proxy()
        url = "http://us%%40er:p%%3Ass%%20w@127.0.0.1:%d" % px.port
        s = ServerProcess(self.fake.url, key="file", name="g1-net-05", timescale=common.BUILD_SCALE,
                          env_extra=no_proxy_env({"TYE_PROXY": url, "TYE_CA_FILE": self.ca}))
        self.addCleanup(s.stop)
        s.init()
        r = s.call("tye_build_step", {"features": BOX}, timeout=30)
        self.assertFalse(r["result"]["isError"], result_text(r))
        want = "Basic " + base64.b64encode(b"us@er:p:ss w").decode("ascii")
        self.assertIn("Proxy-Authorization: " + want, px.head_lines())
        px.mode = "407"
        r = s.call("tye_build_step", {"features": BOX}, timeout=30)
        text = result_text(r)
        self.assertIn("The proxy asks for a sign-in.", text)
        err = s.stderr_text()
        self.assertIn("proxy http://127.0.0.1:%d (setting)" % px.port, err)
        for secret in ("us%40er", "us@er", "p%3Ass", "p:ss", "ss w", want.split()[1]):
            self.assertNotIn(secret, err)
            self.assertNotIn(secret, text)
            self.assertNotIn(secret, json.dumps(s.all_messages()))

    def test_G1_NET_06_env_mode(self):
        cases = ((no_proxy_env({"HTTPS_PROXY": "PX", "NO_PROXY": "localhost"}), 0),
                 (no_proxy_env({"HTTPS_PROXY": "PX"}), 1),
                 (no_proxy_env({"https_proxy": "PX", "no_proxy": "example.invalid"}), 1))
        for env, proxied in cases:
            px = self.proxy()
            extra = dict((k, px.url if v == "PX" else v) for k, v in env.items())
            extra.update({"TYE_PROXY": "env", "TYE_CA_FILE": self.ca})
            s = ServerProcess(self.fake.url, key="file", name="g1-net-06", timescale=common.BUILD_SCALE, env_extra=extra)
            self.addCleanup(s.stop)
            s.init()
            r = s.call("tye_build_step", {"features": BOX}, timeout=30)
            self.assertFalse(r["result"]["isError"], result_text(r))
            self.assertEqual(px.count, proxied, env)
            want = "proxy %s (env)" % px.url if proxied else "proxy off"
            self.assertIn(want, s.stderr_text())
            s.stop()

    def test_G1_NET_07_system_mode_injected(self):
        px = self.proxy()
        hooks = {"getproxies": lambda: {"https": px.url}, "proxy_bypass": lambda h: False}
        m, cfg, b = builder(self.fake.url, {"TYE_PROXY": "system", "TYE_CA_FILE": self.ca}, hooks)
        self.assertIn("proxy %s (system)" % px.url, m.ready_line(cfg, cfg.env))
        self.assertFalse(run(m, b).is_error)
        self.assertEqual(px.count, 1)
        seen = []
        hooks = {"getproxies": lambda: {"https": px.url}, "proxy_bypass": lambda h: seen.append(h) or True}
        m, cfg, b = builder(self.fake.url, {"TYE_PROXY": "system", "TYE_CA_FILE": self.ca}, hooks)
        self.assertFalse(run(m, b).is_error)
        self.assertEqual(px.count, 1)               # bypassed: direct
        self.assertEqual(seen, ["localhost"])       # the bypass list is asked at build time

    def test_G1_NET_08_http_loopback_never_proxied(self):
        plain = fake_tye.FakeTye()
        self.addCleanup(plain.stop)
        px = self.proxy(routes={})
        m, cfg, b = builder(plain.url, {"TYE_PROXY": px.url})
        res = run(m, b)
        self.assertFalse(res.is_error, res.text)
        self.assertEqual(px.count, 0)
        self.assertEqual(plain.count, 1)

    def test_G1_NET_09_off_mode_hint(self):
        hooks = {"getproxies": lambda: {"https": "http://someone:secret@proxy.example:3128"}}
        m, cfg, b = builder("https://127.0.0.1:%d" % closed_port(), {"TYE_CA_FILE": self.ca}, hooks)
        self.assertIn("proxy off", m.ready_line(cfg, cfg.env))
        res = run(m, b)
        self.assertTrue(res.text.startswith("[UNREACHABLE] Could not reach ty\\e"), res.text)
        self.assertIn("This computer has a proxy setting (proxy.example:3128). tye-mcp connects directly unless "
                      "TYE_PROXY is set to system.", res.text)
        self.assertNotIn("someone", res.text)
        self.assertNotIn("secret", res.text)
        # with TYE_PROXY set, no hint
        px = self.proxy(mode="502")
        m, cfg, b = builder(self.fake.url, {"TYE_PROXY": px.url, "TYE_CA_FILE": self.ca}, hooks)
        self.assertNotIn("This computer has a proxy setting", run(m, b).text)


class TestDefaultBaseThroughProxy(TlsCase):
    cert = "tylellm"

    def test_G1_NET_02_default_base_no_dns(self):
        """Test rail 2: the production base, a full build, and not one non-loopback lookup or connect
        (the child runs under guarded_server.py in exit mode; the proxy maps the name as a string)."""
        px = fake_proxy.FakeProxy({"tylellm.com:443": self.fake.port})
        self.addCleanup(px.stop)
        s = ServerProcess("https://tylellm.com", key="file", name="g1-net-02", via_fake_proxy_port=px.port,
                          timescale=common.BUILD_SCALE, env_extra=no_proxy_env({"TYE_PROXY": px.url, "TYE_CA_FILE": self.ca}))
        self.addCleanup(s.stop)
        s.init()
        r = s.call("tye_build_step", {"features": BOX}, timeout=60)
        text = result_text(r)
        self.assertFalse(r["result"]["isError"], text)
        self.assertIn("Saved tye_part_", text)
        self.assertIsNone(s.proc.poll())
        self.assertNotIn(guard.MARKER, s.stderr_text())
        self.assertEqual(px.refused, [])
        self.assertEqual(px.count, 1)
        self.assertRegex(px.head_lines()[0], r"^CONNECT tylellm\.com:443 HTTP/1\.[01]$")
        self.assertIn("Host: tylellm.com:443", px.head_lines())
        self.assertEqual(self.fake.count, 1)
        self.assertEqual(self.fake.requests[0]["headers"]["Host"], "tylellm.com")
        self.assertIn("base https://tylellm.com,", s.stderr_text())

    def test_G1_NET_02_trusted_leaf_for_another_name(self):
        """Test rail 2 with a leaf that the CA file trusts but that names localhost, not tylellm.com:
        the host-name check runs through the proxy and nothing is sent."""
        other = fake_tye_tls.FakeTyeTLS("localhost")
        self.addCleanup(other.stop)
        px = fake_proxy.FakeProxy({"tylellm.com:443": other.port})
        self.addCleanup(px.stop)
        s = ServerProcess("https://tylellm.com", key="file", name="g1-net-02-name", via_fake_proxy_port=px.port,
                          timescale=common.BUILD_SCALE, env_extra=no_proxy_env({"TYE_PROXY": px.url, "TYE_CA_FILE": self.ca}))
        self.addCleanup(s.stop)
        s.init()
        text = result_text(s.call("tye_build_step", {"features": BOX}, timeout=60))
        self.assertTrue(text.startswith("[UNREACHABLE] Could not reach ty\\e at https://tylellm.com."), text)
        self.assertIn("The certificate does not match tylellm.com.", text)
        self.assertIn("The key was not sent.", text)
        self.assertNotIn(guard.MARKER, s.stderr_text())
        self.assertEqual((px.tunnels, px.refused, other.count), (1, [], 0))

    def test_G1_NET_02_rail_refusals(self):
        with self.assertRaises(AssertionError):
            ServerProcess("https://tylellm.com", via_fake_proxy_port=1, env_extra={"TYE_PROXY": "http://127.0.0.1:2"})
        with self.assertRaises(AssertionError):
            ServerProcess("https://tylellm.com", env_extra={"TYE_PROXY": "http://127.0.0.1:2"})
        with self.assertRaises(AssertionError):
            ServerProcess("https://tylellm.com", via_fake_proxy_port=2, env_extra={"TYE_PROXY": "http://127.0.0.1:2"},
                          argv=["python", common.SERVER])


# ---------------------------------------------------------------------------------------------
# Failures before sending, connect strategy
# ---------------------------------------------------------------------------------------------

def gai_error():
    return socket.gaierror(getattr(socket, "EAI_NONAME", 8), "localised text that must not matter")


class TestUnreachable(TlsCase):
    def test_G1_NET_10_dns_failures_then_local_wait(self):
        calls = []
        state = {"fail": True}

        def create_connection(address, timeout=None, source_address=None, *rest):
            calls.append(address[0])             # an injected lookup: it fails like DNS while "fail" is set
            if state["fail"]:
                raise gai_error()
            return socket.create_connection(("127.0.0.1", address[1]), timeout)

        m, cfg, b = builder(self.fake.url, {"TYE_CA_FILE": self.ca}, {"create_connection": create_connection},
                            scale="0.01")
        before = state_of(b)
        for i in range(3):
            res = run(m, b, i + 1)
            self.assertTrue(res.text.startswith("[UNREACHABLE] Could not reach ty\\e at %s. This computer could "
                                                "not look up localhost (DNS)." % self.fake.url), res.text)
            self.assertIn("The key was not sent.", res.text)
            self.assertNotIn("localised text", res.text)
        self.assertIn("After 3 such failures in a row, tye_build_step waits until", res.text)
        t = time.monotonic()
        res = run(m, b, 4)
        self.assertLess(time.monotonic() - t, common.wait_s(0.5))
        self.assertTrue(res.text.startswith("[UNREACHABLE] The last 3 builds could not reach ty\\e, so tye-mcp "
                                            "waits before it tries again. The key was not sent. Try again after "),
                        res.text)
        self.assertEqual(len(calls), 3)
        self.assertEqual(state_of(b), before)            # breakers, ledger: untouched
        time.sleep(cfg.s(m.UNREACHABLE_WAIT_S) + 0.1)
        res = run(m, b, 5)                               # allowed again: one more attempt, the same wait
        self.assertEqual(len(calls), 4)
        self.assertIn("waits until", res.text)
        self.assertLess(b.unreach[1] - time.monotonic(), cfg.s(m.UNREACHABLE_WAIT_S) + 0.05)   # no doubling
        time.sleep(cfg.s(m.UNREACHABLE_WAIT_S) + 0.1)
        state["fail"] = False
        res = run(m, b, 6)
        self.assertFalse(res.is_error, res.text)
        self.assertEqual(b.unreach[0], 0)                # a result that reached ty\e resets the count
        self.assertEqual(self.fake.count, 1)

    def test_G1_NET_11_ipv6_only_fake(self):
        try:
            fake6 = fake_tye_tls.FakeTyeTLS(ipv4=False)
        except OSError:
            raise unittest.SkipTest("no IPv6 loopback on this computer")
        self.addCleanup(fake6.stop)
        m, cfg, b = builder(fake6.url, {"TYE_CA_FILE": self.ca})
        res = run(m, b)
        self.assertFalse(res.is_error, res.text)
        self.assertEqual(fake6.count, 1)

    @unittest.skip(S11_MOVED)
    def test_G1_NET_11_black_hole_ipv6_then_ipv4(self):
        port = self.fake.port
        attempts = []

        def resolver(host, p, *a):
            return [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("2001:db8::1", p, 0, 0)),
                    (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", p))]

        def connector(fam, typ, proto, sa, timeout, source_address):
            attempts.append((sa[0], timeout))
            if fam == socket.AF_INET6:
                time.sleep(timeout)                      # a black hole: no answer at all
                raise TimeoutError("timed out")
            return socket.create_connection(sa, timeout)

        m, cfg, b = builder("https://localhost:%d" % port, {"TYE_CA_FILE": self.ca},
                            {"resolver": resolver, "connector": connector})
        t = time.monotonic()
        res = run(m, b)
        took = time.monotonic() - t
        self.assertFalse(res.is_error, res.text)
        self.assertEqual([a[0] for a in attempts], ["2001:db8::1", "127.0.0.1"])
        self.assertLessEqual(attempts[0][1], cfg.s(m.CONNECT_ATTEMPT_S) + 1e-9)
        self.assertLess(took, cfg.s(m.CONNECT_TIMEOUT_S))

    @unittest.skip(S11_MOVED)
    def test_G1_NET_11_connector_units(self):
        m = common.server_module()
        infos = [(socket.AF_INET6, 1, 6, "", ("a6", 1, 0, 0)), (socket.AF_INET6, 1, 6, "", ("b6", 1, 0, 0)),
                 (socket.AF_INET, 1, 6, "", ("a4", 1)), (socket.AF_INET, 1, 6, "", ("b4", 1))]
        seen = []

        def connector(fam, typ, proto, sa, timeout, source_address):
            seen.append((sa[0], round(timeout, 3)))
            raise ConnectionRefusedError(errno.ECONNREFUSED, "refused " + sa[0])

        conn = m.make_connector(lambda *a: infos, connector, cap=5.0)
        with self.assertRaises(ConnectionRefusedError) as cm:
            conn(("host", 1), 15.0)
        self.assertEqual([s[0] for s in seen], ["a6", "a4", "b6", "b4"])     # families interleaved
        self.assertEqual([s[1] for s in seen[:3]], [5.0, 5.0, 5.0])
        self.assertGreater(seen[3][1], 14.0)                                   # the last gets the rest
        self.assertIn("b4", str(cm.exception))                                 # the last error

    def test_G1_I18N_05_localised_strerror(self):
        m = common.server_module()
        a = m.unreachable_core(TimeoutError(errno.ETIMEDOUT, "Zeitueberschreitung"), "tylellm.com")
        b = m.unreachable_core(TimeoutError(errno.ETIMEDOUT, "timed out"), "tylellm.com")
        self.assertEqual(a, b)
        self.assertNotIn("Zeitueberschreitung", a)
        e = OSError(errno.EIO, "Ein-/Ausgabefehler")
        self.assertEqual(m.unreachable_core(e, "tylellm.com"),
                         "The connection to tylellm.com failed before the request was sent (EIO).")
        self.assertNotIn("Ausgabe", m.unwritable_text("/x", e, "Linux"))
        self.assertIn("(EIO)", m.unwritable_text("/x", e, "Linux"))
        r = m.unreachable_core(ConnectionRefusedError(errno.ECONNREFUSED, "Verbindung abgelehnt"), "tylellm.com")
        self.assertEqual(r, "The connection to tylellm.com was refused or has no route. " + m.FIREWALL)


# ---------------------------------------------------------------------------------------------
# TLS
# ---------------------------------------------------------------------------------------------

class TestTlsDefault(TlsCase):
    def test_G1_TLS_01_unknown_ca(self):
        m, cfg, b = builder(self.fake.url)
        before_state, before_files = state_of(b), state_files(cfg)
        res = run(m, b)
        self.assertTrue(res.text.startswith("[UNREACHABLE] Could not reach ty\\e at %s. " % self.fake.url), res.text)
        self.assertIn(m.NO_CA_TEXT[cfg.system], res.text)
        self.assertIn("The key was not sent. On a managed work network, see docs/network.md.", res.text)
        self.assertNotIn("TYE_CA_FILE", res.text)
        self.assertEqual(res.text.count("The key was not sent."), 1)
        self.assertEqual(state_of(b), before_state)
        self.assertEqual(state_files(cfg), before_files)
        self.assertEqual(self.fake.count, 0)
        err = self.handshake_error()
        self.assertEqual(err.verify_code, 20)
        texts = dict((s, m.unreachable_core(err, "tylellm.com", None, s)) for s in ("Darwin", "Linux", "Windows"))
        self.assertIn("Install Certificates.command", texts["Darwin"])
        self.assertIn("ca-certificates", texts["Linux"])
        self.assertIn("Run Windows Update", texts["Windows"])
        for t in texts.values():
            self.assertTrue(t.endswith("The key was not sent. On a managed work network, see docs/network.md."))
            self.assertNotIn("TYE_CA_FILE", t)

    def handshake_error(self):
        ctx = ssl.create_default_context()
        with socket.create_connection(("127.0.0.1", self.fake.port), 5) as raw:
            try:
                ctx.wrap_socket(raw, server_hostname="localhost").close()
            except ssl.SSLCertVerificationError as e:
                return e
        self.fail("the handshake did not fail")


class TestTlsLeaves(unittest.TestCase):
    def build_against(self, cert, extra=None, hooks=None):
        fake = fake_tye_tls.FakeTyeTLS(cert)
        self.addCleanup(fake.stop)
        e = {"TYE_CA_FILE": certs()["lax_ca" if cert == "lax_leaf" else "ca"]}
        e.update(extra or {})
        m, cfg, b = builder(fake.url, e, hooks)
        res = run(m, b)
        return m, res, fake

    def test_G1_TLS_02_self_signed_is_interception(self):
        m, res, fake = self.build_against("selfsigned")
        self.assertTrue(res.text.startswith("[UNREACHABLE]"), res.text)
        self.assertIn("Something between this computer and localhost is intercepting secure connections.", res.text)
        self.assertIn("The key was not sent.", res.text)
        self.assertIn("do not add certificates", res.text)
        self.assertEqual(res.text.count("The key was not sent."), 1)
        self.assertEqual(fake.count, 0)

    def test_G1_TLS_03_wrong_host(self):
        m, res, fake = self.build_against("wronghost")
        self.assertIn("The certificate does not match localhost.", res.text)
        self.assertIn("The key was not sent.", res.text)
        self.assertEqual(fake.count, 0)

    def test_G1_TLS_04_clock(self):
        for cert, code in (("expired", 10), ("notyet", 9)):
            m, res, fake = self.build_against(cert)
            self.assertIn("is not valid at this computer's date and time (code %d). Check this computer's date "
                          "and time." % code, res.text)
            self.assertTrue(res.text.startswith("[UNREACHABLE]"), res.text)
            self.assertEqual(fake.count, 0)

    def test_G1_TLS_07_strict_mode_classified(self):
        m, res, fake = self.build_against("lax_leaf")
        if ssl.create_default_context().verify_flags & ssl.VERIFY_X509_STRICT:      # 3.13 and later
            self.assertTrue(res.text.startswith("[UNREACHABLE] Could not reach ty\\e"), res.text)
            self.assertIn("The key was not sent.", res.text)
            self.assertEqual(fake.count, 0)
        else:
            self.assertFalse(res.is_error, res.text)          # 3.10 to 3.12 default: accepted
        if ssl.OPENSSL_VERSION_INFO < (3, 0, 0):
            raise unittest.SkipTest("OpenSSL %s: the strict flag may not refuse the lax leaf" % ssl.OPENSSL_VERSION)

        def strict():
            ctx = ssl.create_default_context()
            ctx.verify_flags |= ssl.VERIFY_X509_STRICT
            return ctx

        m, res, fake = self.build_against("lax_leaf", hooks={"ssl_context": strict})
        self.assertTrue(res.text.startswith("[UNREACHABLE] Could not reach ty\\e"), res.text)
        self.assertRegex(res.text, r"The secure connection to localhost failed \(code \d+\)\.")
        self.assertIn("The key was not sent.", res.text)
        self.assertEqual(fake.count, 0)


class TestCaFile(TlsCase):
    def test_G1_TLS_05_ca_file_checks(self):
        d = common.fresh_dir("ca", create=True)
        empty = os.path.join(d, "empty.pem")
        open(empty, "wb").close()
        notpem = os.path.join(d, "notpem.pem")
        with open(notpem, "wb") as f:
            f.write(b"hello\n")
        big = os.path.join(d, "big.pem")
        with open(big, "wb") as f:
            f.write(b"-----BEGIN CERTIFICATE-----\n" + b"A" * (2 * 1024 * 1024))
        broken = os.path.join(d, "broken.pem")
        with open(broken, "wb") as f:
            f.write(b"-----BEGIN CERTIFICATE-----\nnot base64 at all\n-----END CERTIFICATE-----\n")
        for value, why in (("ca.pem", "not an absolute path"), (os.path.join(d, "missing.pem"), "not found"),
                           (empty, "no -----BEGIN CERTIFICATE----- block"),
                           (notpem, "no -----BEGIN CERTIFICATE----- block"), (big, "larger than 1 MiB"),
                           (broken, "the certificates could not be loaded")):
            m, cfg, b = builder(self.fake.url, {"TYE_CA_FILE": value})
            self.assertIn("tls: CA file invalid (%s)" % why, m.ready_line(cfg, cfg.env), value)
            res = run(m, b)
            self.assertTrue(res.text.startswith("[CONFIG_INVALID] The CA file (TYE_CA_FILE) is not valid: %s." % why),
                            res.text)
        self.assertEqual(self.fake.count, 0)
        m, cfg, b = builder(self.fake.url, {"TYE_CA_FILE": self.ca})
        self.assertIn("tls: +1 CA", m.ready_line(cfg, cfg.env))
        self.assertFalse(run(m, b).is_error)
        m, cfg, b = builder(self.fake.url)
        self.assertIn("tls: default", m.ready_line(cfg, cfg.env))

    def test_G1_TLS_06_ssl_cert_file_under_isolated_mode(self):
        keylog = os.path.join(common.fresh_dir("keylog", create=True), "keys.log")
        s = ServerProcess(self.fake.url, key="file", name="g1-tls-06", timescale=common.BUILD_SCALE,
                          env_extra=no_proxy_env({"SSL_CERT_FILE": self.ca, "SSLKEYLOGFILE": keylog}))
        self.addCleanup(s.stop)
        s.init()
        r = s.call("tye_build_step", {"features": BOX}, timeout=30)
        self.assertFalse(r["result"]["isError"], result_text(r))
        self.assertIn("tls: default", s.stderr_text())
        self.assertFalse(os.path.exists(keylog))          # G1_TLS_08: SSLKEYLOGFILE creates no file

    def test_G1_TLS_08_context_floor_and_keylog(self):
        m = common.server_module()
        ctx = m.make_ssl_context()
        self.assertEqual(ctx.minimum_version, ssl.TLSVersion.TLSv1_2)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)
        with open(common.SERVER, encoding="ascii") as f:
            tree = ast.parse(f.read())
        fn = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "make_ssl_context"][0]
        top = [ast.unparse(n) for n in fn.body]
        self.assertIn("ctx.minimum_version = ssl.TLSVersion.TLSv1_2", top)     # not inside a try block
        tries = [n for n in fn.body if isinstance(n, ast.Try)]
        self.assertTrue(any("keylog_filename = None" in ast.unparse(t) for t in tries))
        keylog = os.path.join(common.fresh_dir("keylog", create=True), "keys.log")

        def leaky():
            c = ssl.create_default_context()
            c.keylog_filename = keylog          # what SSLKEYLOGFILE does without -I
            return c

        ctx = m.make_ssl_context(self.ca, leaky)
        self.assertIsNone(ctx.keylog_filename)
        m2, cfg, b = builder(self.fake.url, {"TYE_CA_FILE": self.ca}, {"ssl_context": leaky})
        self.assertFalse(run(m2, b).is_error)
        # setting keylog_filename opens the file at once and writes a "#" header; no secret follows
        with open(keylog, "rb") as f:
            lines = [x for x in f.read().splitlines() if x.strip()]
        self.assertEqual([x for x in lines if not x.startswith(b"#")], [])


class TestCertgen(unittest.TestCase):
    def test_certgen_and_certdata_cross_check(self):
        c = certs()
        dec = getattr(getattr(ssl, "_ssl", None), "_test_decode_cert", None)
        if dec is None:
            raise unittest.SkipTest("ssl._ssl._test_decode_cert is not available")
        leaf = dec(c["localhost"])
        self.assertEqual(leaf["subjectAltName"], (("DNS", "localhost"), ("IP Address", "127.0.0.1"),
                                                  ("IP Address", "0:0:0:0:0:0:0:1")))
        self.assertEqual(leaf["notAfter"], "Dec 31 23:59:59 2049 GMT")
        self.assertEqual(dec(c["tylellm"])["subjectAltName"], (("DNS", "tylellm.com"),))
        self.assertEqual(dec(c["expired"])["notAfter"], "Jan  1 00:00:00 2021 GMT")
        self.assertEqual(dec(c["notyet"])["notBefore"], "Jan  1 00:00:00 2048 GMT")
        self.assertEqual(dict(x[0] for x in dec(c["ca"])["subject"])["commonName"], "tye-mcp test CA")
        try:
            import test as test_pkg        # CPython's own test certificates, when installed
            data = os.path.join(os.path.dirname(test_pkg.__file__), "certdata")
        except ImportError:
            data = ""
        if not os.path.isfile(os.path.join(data, "keycert.pem")):
            raise unittest.SkipTest("CPython Lib/test/certdata is not installed")
        theirs = dec(os.path.join(data, "keycert.pem"))
        for k in ("subject", "issuer", "notBefore", "notAfter", "serialNumber"):
            self.assertEqual(type(theirs[k]), type(leaf[k]), k)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)              # our CA loads like theirs
        ctx.load_verify_locations(cafile=c["ca"])
        ctx.load_verify_locations(cafile=os.path.join(data, "pycacert.pem"))
        self.assertEqual(ctx.cert_store_stats()["x509_ca"], 2)

    def test_miller_rabin(self):
        self.assertTrue(certgen.is_probable_prime(2 ** 127 - 1))
        self.assertFalse(certgen.is_probable_prime(561))              # a Carmichael number
        self.assertFalse(certgen.is_probable_prime((2 ** 61 - 1) * (2 ** 89 - 1)))


if __name__ == "__main__":
    unittest.main()
