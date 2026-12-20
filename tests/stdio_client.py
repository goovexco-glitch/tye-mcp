"""Spawns the real server process (with the socket guard) and drives it over stdio.

Every stdout line of every server is checked: it must be one JSON-RPC 2.0 message (stdout purity).
All stdout and stderr bytes are kept in CAPTURED for the end-of-run secret and guard scans."""

import json
import os
import subprocess
import sys
import threading
import time
import urllib.parse

import common

CAPTURED = []          # one dict per spawned server: name, stdout (bytearray), stderr (bytearray)
PURITY_ERRORS = []     # (name, line) for any stdout line that is not a JSON-RPC message
LIVE = []


def is_jsonrpc_message(obj):
    if isinstance(obj, list):   # a 2025-03-26 batch answer: a non-empty array of responses
        return bool(obj) and all(isinstance(m, dict) and "method" not in m and is_jsonrpc_message(m)
                                 for m in obj)
    if not isinstance(obj, dict) or obj.get("jsonrpc") != "2.0":
        return False
    if "method" in obj:
        return isinstance(obj["method"], str)
    return "id" in obj and (("result" in obj) != ("error" in obj))


class ServerProcess(object):
    def __init__(self, base_url, state_dir=None, output_dir=None, timescale=common.BUILD_SCALE, key="file",
                 env_extra=None, name="server", creationflags=0, argv=None, via_fake_proxy_port=None):
        """timescale: TYE_MCP_TEST_TIMESCALE (None: not set, real time). The default, common.BUILD_SCALE
        (0.05 times TYE_TEST_SLOW), gives a 6 s build budget; a test that measures a pause, a gap or the
        budget sets its own.
        argv: the full command line to run instead of the default
        [python, -I, guarded_server.py, tye_mcp_server.py] (the .mcpb test runs the unpacked bundle
        through the manifest's command; it must still pass through guarded_server.py).
        via_fake_proxy_port: G1_NET_02 only (test rail 2). The default base https://tylellm.com is
        allowed only with TYE_PROXY http://127.0.0.1:<that port> (tests/fake_proxy.py, which maps the
        CONNECT authority by string and never resolves a name) and the default guarded argv (exit mode:
        any non-loopback lookup or connect ends the server)."""
        host = urllib.parse.urlsplit(base_url).hostname
        rail2 = (via_fake_proxy_port is not None and base_url == "https://tylellm.com" and argv is None
                 and (env_extra or {}).get("TYE_PROXY") == "http://127.0.0.1:%d" % via_fake_proxy_port)
        if host not in ("127.0.0.1", "::1", "localhost") and not rail2:
            raise AssertionError("refusing to start a server whose TYE_BASE_URL is not loopback: %r" % base_url)
        env = dict((k, v) for k, v in os.environ.items() if not k.upper().startswith("TYE_"))
        self.state_dir = state_dir or common.fresh_dir("state")
        self.output_dir = output_dir or common.fresh_dir("out")
        env["TYE_BASE_URL"] = base_url
        env["TYE_STATE_DIR"] = self.state_dir
        env["TYE_OUTPUT_DIR"] = self.output_dir
        if timescale is not None:
            env["TYE_MCP_TEST_TIMESCALE"] = str(timescale)
        self.key_file = None
        if key == "file":
            self.key_file = common.write_key_file()
            env["TYE_API_KEY_FILE"] = self.key_file
        elif key == "env":
            env["TYE_API_KEY"] = common.FAKE_KEY
        # The real default build budget is 55 s; 120 s is 6 s at the default timescale 0.05 (it was 1.2 s
        # at 0.01, and builds timed out on a loaded computer). Tests about the budget itself override it
        # (a value of None removes the variable).
        env["TYE_BUILD_TIMEOUT_S"] = "120"
        for k, v in (env_extra or {}).items():
            if v is None:
                env.pop(k, None)
            else:
                env[k] = v
        self.env = env
        self.name = name
        self.cap = {"name": name, "stdout": bytearray(), "stderr": bytearray()}
        CAPTURED.append(self.cap)
        self.messages = []
        self.cursor = 0
        self.cond = threading.Condition()
        self.next_id = 1000
        self.t_spawn = time.monotonic()
        self.t_ready = None
        if argv is None:
            argv = [sys.executable, "-I", common.GUARDED, common.SERVER]
        elif common.GUARDED not in argv:
            raise AssertionError("refusing to start a server without the socket guard: %r" % (argv,))
        self.argv = list(argv)
        self.proc = subprocess.Popen(self.argv,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     env=env, cwd=common.TMP_ROOT, bufsize=0, creationflags=creationflags)
        LIVE.append(self)
        self.readers = [threading.Thread(target=self._read_stdout, daemon=True),
                        threading.Thread(target=self._read_stderr, daemon=True)]
        for t in self.readers:
            t.start()

    # -- readers ------------------------------------------------------------------------------
    def _read_stdout(self):
        for line in iter(self.proc.stdout.readline, b""):
            self.cap["stdout"] += line
            try:
                obj = json.loads(line.decode("utf-8"))
                ok = is_jsonrpc_message(obj) and line.endswith(b"\n") and b"\n" not in line[:-1]
            except ValueError:
                obj, ok = None, False
            if not ok:
                PURITY_ERRORS.append((self.name, line[:200]))
            with self.cond:
                self.messages.append((time.monotonic(), obj))
                self.cond.notify_all()
        with self.cond:
            self.cond.notify_all()

    def _read_stderr(self):
        for chunk in iter(lambda: self.proc.stderr.readline(), b""):
            self.cap["stderr"] += chunk
            if self.t_ready is None and b" ready (" in chunk:
                self.t_ready = time.monotonic()

    # -- sending ------------------------------------------------------------------------------
    def send(self, obj):
        self.send_raw(json.dumps(obj).encode("utf-8") + b"\n")

    def send_raw(self, data):
        self.proc.stdin.write(data)
        self.proc.stdin.flush()

    def new_id(self):
        self.next_id += 1
        return self.next_id

    def notify(self, method, params=None):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        self.send(msg)

    def start_request(self, method, params=None, rid=None):
        rid = self.new_id() if rid is None else rid
        msg = {"jsonrpc": "2.0", "id": rid, "method": method}
        if params is not None:
            msg["params"] = params
        self.send(msg)
        return rid

    def request(self, method, params=None, rid=None, timeout=20):
        rid = self.start_request(method, params, rid)
        return self.wait_response(rid, timeout)

    # -- waiting ------------------------------------------------------------------------------
    def wait_for(self, pred, timeout=20):
        deadline = time.monotonic() + common.wait_s(timeout)
        with self.cond:
            while True:
                for t, m in self.messages:
                    if isinstance(m, dict) and pred(m):     # batch arrays: see wait_batch
                        return m
                left = deadline - time.monotonic()
                if left <= 0:
                    raise AssertionError("timed out waiting for a message from %s; stderr: %s"
                                         % (self.name, self.stderr_text()[-500:]))
                self.cond.wait(min(left, 0.1))

    def wait_response(self, rid, timeout=20):
        return self.wait_for(lambda m: ("result" in m or "error" in m) and "method" not in m
                             and type(m.get("id")) is type(rid) and m.get("id") == rid, timeout)

    def wait_batch(self, timeout=20):
        """The first batch answer (a JSON array line) from the server."""
        deadline = time.monotonic() + common.wait_s(timeout)
        with self.cond:
            while True:
                for t, m in self.messages:
                    if isinstance(m, list):
                        return m
                left = deadline - time.monotonic()
                if left <= 0:
                    raise AssertionError("timed out waiting for a batch answer from %s" % self.name)
                self.cond.wait(min(left, 0.1))

    def next_message(self, timeout=20):
        """Messages in arrival order, one at a time (for responses with id null)."""
        deadline = time.monotonic() + common.wait_s(timeout)
        with self.cond:
            while self.cursor >= len(self.messages):
                left = deadline - time.monotonic()
                if left <= 0:
                    raise AssertionError("no message from %s" % self.name)
                self.cond.wait(min(left, 0.1))
            m = self.messages[self.cursor][1]
            self.cursor += 1
            return m

    def skip_to_end(self):
        with self.cond:
            self.cursor = len(self.messages)

    def all_messages(self):
        with self.cond:
            return [m for _, m in self.messages]

    def message_times(self):
        with self.cond:
            return list(self.messages)

    # -- MCP helpers -----------------------------------------------------------------------------
    def init(self, version="2025-11-25"):
        r = self.request("initialize", {"protocolVersion": version, "capabilities": {},
                                        "clientInfo": {"name": "tests", "version": "1"}})
        self.notify("notifications/initialized")
        return r

    def call(self, name, args=None, modern=True, meta=None, timeout=20, rid=None):
        params = {"name": name, "arguments": {} if args is None else args}
        m = dict(common.MODERN_META) if modern else {}
        m.update(meta or {})
        if m:
            params["_meta"] = m
        return self.request("tools/call", params, rid=rid, timeout=timeout)

    def start_call(self, name, args=None, modern=True, meta=None, rid=None):
        params = {"name": name, "arguments": {} if args is None else args}
        m = dict(common.MODERN_META) if modern else {}
        m.update(meta or {})
        if m:
            params["_meta"] = m
        return self.start_request("tools/call", params, rid=rid)

    # -- end ------------------------------------------------------------------------------------
    def close_stdin(self):
        try:
            self.proc.stdin.close()
        except OSError:
            pass

    def wait_exit(self, timeout=5):
        try:
            return self.proc.wait(common.wait_s(timeout))
        except subprocess.TimeoutExpired:
            return None

    def stderr_text(self):
        return bytes(self.cap["stderr"]).decode("utf-8", "replace")

    def stop(self):
        if self.proc.poll() is None:
            self.close_stdin()
            if self.wait_exit(3) is None:
                self.proc.kill()
                self.proc.wait(5)
        for t in self.readers:       # let the readers reach EOF before the pipes are closed
            t.join(3)
        for f in (self.proc.stdout, self.proc.stderr):
            try:
                f.close()
            except (OSError, ValueError):
                pass


def result_text(resp):
    """Text of the first content block of a tools/call response (or of its result)."""
    r = resp["result"] if "result" in resp and isinstance(resp["result"], dict) else resp
    return r["content"][0]["text"]


def kill_all():
    for s in list(LIVE):
        try:
            s.stop()
        except Exception:
            pass
    del LIVE[:]
