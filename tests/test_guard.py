"""G01-G03: the socket guard itself. Only reserved addresses are used as targets
(192.0.2.1 is TEST-NET-1 and *.invalid never resolves), so even a broken guard sends nothing
anywhere that matters; a working guard stops every attempt before a packet or DNS query leaves."""

import json
import os
import socket
import subprocess
import sys
import unittest

import common
import fake_tye
import guard

TARGET = ("192.0.2.1", 443)
BAD_NAME = "guard-selftest.invalid"


class TestInProcess(unittest.TestCase):
    def test_G01_non_loopback_raises(self):
        before = len(guard.EXPECTED)
        # every function below must be the guard's wrapper before it is called, so even a guard that was
        # not installed sends nothing (no reverse DNS query either)
        wrapped = [socket.create_connection, socket.getaddrinfo, socket.gethostbyname, socket.gethostbyname_ex,
                   socket.gethostbyaddr, socket.getnameinfo, socket.socket.connect, socket.socket.connect_ex,
                   socket.socket.sendto] + ([socket.socket.sendmsg] if hasattr(socket.socket, "sendmsg") else [])
        for f in wrapped:
            self.assertEqual(getattr(f, "__module__", None), guard.__name__, f)
        n = 0
        with guard.expected_violation():
            with self.assertRaises(guard.GuardViolation):
                socket.create_connection(TARGET, timeout=1)
            with self.assertRaises(guard.GuardViolation):
                socket.getaddrinfo(BAD_NAME, 443)
            with self.assertRaises(guard.GuardViolation):
                socket.gethostbyname(BAD_NAME)
            with self.assertRaises(guard.GuardViolation):
                socket.gethostbyname_ex(BAD_NAME)
            with self.assertRaises(guard.GuardViolation):          # reverse lookups
                socket.gethostbyaddr(TARGET[0])
            with self.assertRaises(guard.GuardViolation):
                socket.getfqdn(TARGET[0])
            with self.assertRaises(guard.GuardViolation):
                socket.getnameinfo(TARGET, 0)
            n += 7
            s = socket.socket()
            try:
                with self.assertRaises(guard.GuardViolation):
                    s.connect(TARGET)
                with self.assertRaises(guard.GuardViolation):
                    s.connect_ex(TARGET)
            finally:
                s.close()
            u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                with self.assertRaises(guard.GuardViolation):
                    u.sendto(b"x", ("192.0.2.1", 53))
                n += 3
                if hasattr(u, "sendmsg"):
                    with self.assertRaises(guard.GuardViolation):
                        u.sendmsg([b"x"], [], 0, ("192.0.2.1", 53))
                    n += 1
            finally:
                u.close()
        self.assertEqual(len(guard.EXPECTED), before + n)
        self.assertTrue(issubclass(guard.GuardViolation, BaseException))
        self.assertFalse(issubclass(guard.GuardViolation, Exception))   # no "except Exception" swallows it

    def test_G01b_loopback_allowed(self):
        fake = fake_tye.FakeTye()
        try:
            c = socket.create_connection(("127.0.0.1", fake.port), timeout=5)
            c.close()
            self.assertTrue(socket.getaddrinfo("localhost", fake.port))
        finally:
            fake.stop()

    def test_G01c_is_loopback_host(self):
        yes = ["127.0.0.1", "127.8.9.10", "::1", "[::1]", "::ffff:127.0.0.1", "localhost", "LOCALHOST", None, ""]
        no = ["192.0.2.1", "10.0.0.1", "0.0.0.0", "::", "tylellm.com", BAD_NAME, "127.0.0.1.example", "localhost.x"]
        for h in yes:
            self.assertTrue(guard.is_loopback_host(h), h)
        for h in no:
            self.assertFalse(guard.is_loopback_host(h), h)


def run_child(args, env=None, stdin=b"", timeout=30):
    return subprocess.run([sys.executable, "-I", common.GUARDED] + args, input=stdin, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, env=env, cwd=common.TMP_ROOT, timeout=timeout)


class TestChild(unittest.TestCase):
    def script(self, body):
        path = os.path.join(common.fresh_dir("guard", create=True), "child.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write(body)
        return path

    def test_G02_child_exits_97(self):
        p = self.script("import socket\nsocket.create_connection(('192.0.2.1', 443), timeout=1)\n"
                        "print('NOT BLOCKED')\n")
        r = run_child([p])
        self.assertEqual(r.returncode, 97)
        self.assertIn(guard.MARKER.encode(), r.stderr)
        self.assertNotIn(b"NOT BLOCKED", r.stdout)
        # a URL fetch is stopped at create_connection, before any DNS query
        p = self.script("import urllib.request\nurllib.request.urlopen('https://%s/', timeout=1)\n"
                        "print('NOT BLOCKED')\n" % BAD_NAME)
        r = run_child([p])
        self.assertEqual(r.returncode, 97)
        self.assertIn(("%s %s" % (guard.MARKER, BAD_NAME)).encode(), r.stderr)

    def test_G03_real_server_with_non_loopback_base_is_stopped(self):
        """The real server, pointed at a name that cannot exist, is killed by the guard on its first
        connection attempt: proof that any non-loopback attempt by the server fails the run."""
        env = dict((k, v) for k, v in os.environ.items() if not k.upper().startswith("TYE_"))
        env.update({"TYE_BASE_URL": "https://" + BAD_NAME, "TYE_ALLOW_OTHER_BASE_URL": "1",
                    "TYE_API_KEY_FILE": common.write_key_file(),
                    "TYE_OUTPUT_DIR": common.fresh_dir("out"), "TYE_STATE_DIR": common.fresh_dir("state")})
        call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": "tye_build_step", "arguments": {"features": [{"op": "box", "params":
                           {"dx": 1, "dy": 1, "dz": 1}}]}, "_meta": common.MODERN_META}}
        # stdin stays open, so the server is not shutting down when its build thread makes the
        # first connection attempt; the guard then ends the process with exit code 97
        proc = subprocess.Popen([sys.executable, "-I", common.GUARDED, common.SERVER], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=common.TMP_ROOT)
        try:
            proc.stdin.write(json.dumps(call).encode() + b"\n")
            proc.stdin.flush()
            code = proc.wait(30)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(5)
            err = proc.stderr.read()
            out = proc.stdout.read()
            for f in (proc.stdin, proc.stdout, proc.stderr):
                try:
                    f.close()
                except OSError:
                    pass
        self.assertEqual(code, 97, err.decode("utf-8", "replace")[-400:])
        # 0.2.0 looks the name up itself before it connects (S11): either marker means it was stopped
        self.assertTrue(("%s %s:443" % (guard.MARKER, BAD_NAME)).encode() in err
                        or ("%s getaddrinfo(%s)" % (guard.MARKER, BAD_NAME)).encode() in err, err[-400:])
        self.assertEqual(out, b"")
        self.assertNotIn(common.FAKE_KEY.encode(), out + err)


if __name__ == "__main__":
    unittest.main()
