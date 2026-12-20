"""0.2.0 server tests, part B (S15-S28): G1_FS_04 file locks, G1_I18N_01/03 folders and names in any
script, G1_LIM_01 long-run stop, G1_LIM_02 error codes, G1_LIM_03 block wording, G1_LIM_04 key and
address blocks, G1_LIM_05 two server processes on one state folder (device check DC-5), G1_CLI_01-03
flags and the console entry point, G1_CFG_11 and G1_CFG_12 (a key in a folder setting), the S26 ready
line, G1_NET_12 slow link, S24 INSTRUCTIONS and S25 host timeouts. Hooks are injected (lock backend,
clock, home); nothing about the platform is faked. Offline: the only server traffic goes to the fake
/cad/step on 127.0.0.1, and every subprocess runs under tests/guarded_server.py (test rails 1, 3 and 4)."""

import ast
import errno
import hashlib
import io
import json
import os
import queue
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import unittest
import zipfile

import common
import fake_tye
import stdio_client
from stdio_client import ServerProcess, result_text
from test_regress_a11 import CapWriter, check_msg, line

BOX = [{"op": "box", "params": {"dx": 10, "dy": 20, "dz": 5}, "label": "b"}]
THAI = "\u0e2a\u0e21\u0e0a\u0e32\u0e22"                  # a Thai user name
S17_CODES = ("RECIPE_INVALID", "BUILD_FAILED", "OP_NOT_ALLOWED", "ACCOUNT_NOT_ELIGIBLE", "AUTH_EXPIRED", "NO_KEY",
             "KEY_FORMAT", "BUSY", "RATE_LIMITED", "QUOTA_DAILY", "ADDRESS_BLOCKED", "KEY_BLOCKED",
             "CONFIG_INVALID", "INVALID_ARGUMENT", "INSTALL_BROKEN", "PAUSED_LOCAL", "UNREACHABLE", "TIMEOUT",
             "OUTPUT_UNWRITABLE", "DISK_LIMIT", "UPSTREAM_ERROR")
CODE_RE = re.compile(r"^\[(%s)\] " % "|".join(S17_CODES))
BANNED = ("clears by " + "itself", "more than " + "half")     # in fragments: no public file holds the phrases
SEEN = []           # (where, text) of every isError result produced in this process by this module
S18_MOVED = "S18 (checker codes C-NUM-TEXT and C-UNITS-INCH) moved to 0.2.1 under the AC4 size budget"


def mod():
    return common.server_module()


def builder(base, extra=None, hooks=None, scale=common.BUILD_SCALE):
    """A Builder in this process. extra: env changes (None removes a variable)."""
    m = mod()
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


def run(m, b, args=None, where="", call=None):
    res = b.run({"features": BOX} if args is None else args, call or m.Call(1, common.MODERN))
    if res.is_error:
        SEEN.append((where, res.text))
    return res


def code_of(text):
    hit = CODE_RE.match(text or "")
    return hit.group(1) if hit else None


def closed_port():
    """A loopback port that was bound and closed (test rail 3)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def hour_near_block(text, span=8):
    words = re.findall(r"[A-Za-z]+", text.lower())
    hits = []
    for i, w in enumerate(words):
        if "hour" in w:
            near = words[max(0, i - span):i + span + 1]
            if any(x.startswith("block") for x in near):
                hits.append(" ".join(near))
    return hits


def wording_hits(text, block_text=False):
    """Wording that states how long a block lasts or when it starts. A block text (block_text) names no
    time in hours at all."""
    low = text.lower()
    return ([b for b in BANNED if b in low] + hour_near_block(text)
            + (["hour"] if block_text and "hour" in low else []))


def captured_errors(caps=None):
    """(server name, text) of every isError tool result in the captured stdout of the servers so far."""
    out = []
    for cap in list(stdio_client.CAPTURED if caps is None else caps):
        for raw in bytes(cap["stdout"]).splitlines():
            try:
                msg = json.loads(raw.decode("utf-8"))
            except ValueError:
                continue
            for x in (msg if isinstance(msg, list) else [msg]):
                res = x.get("result") if isinstance(x, dict) else None
                if isinstance(res, dict) and res.get("isError") is True:
                    content = res.get("content") or [{}]
                    out.append((cap["name"], str(content[0].get("text"))))
    return out


def snapshot(*folders):
    snap = {}
    for folder in folders:
        for root, dirs, files in os.walk(folder):
            for f in dirs + files:
                p = os.path.join(root, f)
                st = os.stat(p)
                snap[p] = (st.st_size, st.st_mtime_ns)
    return snap


def run_cli(args, env_extra=None, server=None, timeout=60, name=None):
    """The server as a command (test rails 3 and 4): guarded_server.py, a closed loopback base, no stdin."""
    env = dict((k, v) for k, v in os.environ.items() if not k.upper().startswith("TYE_"))
    env["TYE_BASE_URL"] = "http://127.0.0.1:%d" % closed_port()
    env.update(env_extra or {})
    p = subprocess.run([sys.executable, "-I", common.GUARDED, server or common.SERVER] + list(args),
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                       cwd=common.TMP_ROOT, timeout=timeout)
    stdio_client.CAPTURED.append({"name": name or "cli " + " ".join(args), "stdout": bytearray(p.stdout),
                                  "stderr": bytearray(p.stderr)})
    return p


class Clock(object):
    """An injected wall clock for the limiter (seconds since the epoch)."""

    def __init__(self):
        self.t = time.time()

    def __call__(self):
        return self.t

    def step(self, seconds):
        self.t += seconds


class ErrCapture(object):
    """Stands in for sys.stderr: log() writes UTF-8 bytes to .buffer."""

    def __init__(self):
        self.buffer = io.BytesIO()

    def write(self, s):
        self.buffer.write(s.encode("utf-8", "replace"))

    def flush(self):
        pass

    def text(self):
        return self.buffer.getvalue().decode("utf-8", "replace")


class FakeCase(unittest.TestCase):
    def setUp(self):
        self.fake = fake_tye.FakeTye()
        self.addCleanup(self.fake.stop)


# ---------------------------------------------------------------------------------------------
# G1_FS_04 (S15): file locks on network file systems
# ---------------------------------------------------------------------------------------------

def failing_backend(en, times=None):
    calls = []

    def backend(fd):
        calls.append(fd)
        if times is None or len(calls) <= times:
            raise OSError(en, "Sperren nicht unterstuetzt")
    return backend, calls


class TestLocks(FakeCase):
    def test_G1_FS_04_lock_errnos(self):
        m = mod()
        p = os.path.join(common.fresh_dir("locks", create=True), "state.lock")
        names = [n for n in ("ENOLCK", "EOPNOTSUPP", "ENOTSUP", "EINVAL", "ENOSYS") if hasattr(errno, n)]
        self.assertIn("ENOLCK", names)
        for n in names:
            backend, calls = failing_backend(getattr(errno, n))
            t = time.monotonic()
            with self.assertRaises(m.LockUnsupported, msg=n):
                m._lock_fd(p, True, 5.0, backend)
            self.assertLess(time.monotonic() - t, 0.5, n)
            self.assertEqual(len(calls), 1, n)                       # at once, never retried
        busy = [errno.EAGAIN, getattr(errno, "EWOULDBLOCK", errno.EAGAIN), errno.EACCES, errno.EDEADLK,
                getattr(errno, "EDEADLOCK", errno.EDEADLK)]          # Windows msvcrt: EDEADLOCK
        for en in busy:
            backend, calls = failing_backend(en, 2)
            fd = m._lock_fd(p, True, 5.0, backend)
            self.assertIsNotNone(fd, en)
            self.assertEqual(len(calls), 3, en)                      # retried until it was free
            m._unlock_fd(fd)
            backend, calls = failing_backend(en, 2)
            self.assertIsNone(m._lock_fd(p, False, 5.0, backend), en)
            self.assertEqual(len(calls), 1, en)                      # non-blocking: one try
            self.assertIn(en, m.LOCK_RETRY)
        backend, calls = failing_backend(errno.EAGAIN)
        t = time.monotonic()
        self.assertIsNone(m._lock_fd(p, True, 0.3, backend))         # a busy lock: up to the timeout
        self.assertGreaterEqual(time.monotonic() - t, 0.29)
        self.assertGreater(len(calls), 2)
        backend, calls = failing_backend(errno.EIO)                  # any other errno: not retried
        self.assertIsNone(m._lock_fd(p, True, 5.0, backend))
        self.assertEqual(len(calls), 1)

    def test_G1_FS_04_memory_switch_with_one_log_line(self):
        m = mod()
        for n in ("ENOLCK", "EOPNOTSUPP"):
            backend, calls = failing_backend(getattr(errno, n))
            cap, old = ErrCapture(), sys.stderr
            sys.stderr = cap
            try:
                m_, cfg, b = builder(self.fake.url, hooks={"lock": backend})
                t = time.monotonic()
                b.limiter.update(lambda st, now: None)
                took = time.monotonic() - t
                self.fake.push(fake_tye.F200(), fake_tye.F200())
                first = run(m, b, where="fs04")
                time.sleep(cfg.s(m.GAP_S))
                second = run(m, b, where="fs04")
            finally:
                sys.stderr = old
            self.assertLess(took, common.wait_s(0.5), n)
            self.assertIsNotNone(b.limiter.mem, n)
            self.assertFalse(first.is_error, first.text)
            self.assertFalse(second.is_error, second.text)           # never "Another build is running"
            lines = [x for x in cap.text().splitlines() if "file locks are not supported" in x]
            self.assertEqual(lines, ["tye-mcp: file locks are not supported in the state folder; limits: memory "
                                     "(file locks not supported) for this process only"], n)
            self.assertFalse([f for f in os.listdir(cfg.state_dir) if f.endswith(".json")], n)
            self.assertEqual(len(common.step_files(cfg.output_dir)), 2)

    def test_G1_FS_04_ready_line_and_diagnose_name_the_limits_mode(self):
        m = mod()
        st = common.fresh_dir("state", create=True)
        env = {"TYE_STATE_DIR": st, "TYE_OUTPUT_DIR": common.fresh_dir("out"), "TYE_BASE_URL": "http://127.0.0.1:9"}
        backend, calls = failing_backend(errno.ENOLCK)
        cfg = m.Config(env, {"lock": backend})
        self.assertNotIn("limits:", m.ready_line(cfg, env))      # startup writes nothing; nothing to try yet
        self.assertEqual(os.listdir(st), [])
        open(os.path.join(st, "state.lock"), "wb").close()
        line_ = m.ready_line(cfg, env)
        self.assertIn(", tls: default, limits: memory (file locks not supported), build budget 55 s)", line_)
        self.assertNotIn("limits:", m.ready_line(m.Config(env), env))          # real locks work here
        self.assertIn("\nlimits: memory (file locks not supported)\n", m.diagnose(env, {"lock": backend}))
        self.assertIn("\nlimits: file\n", m.diagnose(env))
        self.assertEqual(sorted(os.listdir(st)), ["state.lock"])


# ---------------------------------------------------------------------------------------------
# G1_I18N_01 and G1_I18N_03 (S16): folders and names in any script
# ---------------------------------------------------------------------------------------------

FOLDERS = ("\u0e0a\u0e34\u0e49\u0e19\u0e07\u0e32\u0e19 \u0e17\u0e14\u0e2a\u0e2d\u0e1a",          # Thai, with a space
           "\u96f6\u4ef6 & \u56fe\u7eb8",                                                  # Chinese, with "&"
           "\u0414\u0435\u0442\u0430\u043b\u0438",                                          # Cyrillic
           "Pi\u00e8ces d'\u00e9t\u00e9")                                                  # accented, apostrophe


class TestI18nFolders(FakeCase):
    def test_G1_I18N_01_non_ascii_output_folders(self):
        m = mod()
        home = m._home(os.environ, m._system())
        root = common.fresh_dir("i18n", create=True)
        for name in FOLDERS:
            out = os.path.join(root, name)
            s = ServerProcess(self.fake.url, output_dir=out, name="g1-i18n-01")
            self.addCleanup(s.stop)
            s.init()
            ready = [x for x in s.stderr_text().splitlines() if " ready (" in x]
            self.assertEqual(len(ready), 1)
            self.assertIn(", output %s, state " % m.tilde(out, home), ready[0])    # UTF-8, the real name
            self.fake.push(fake_tye.F200())
            r = s.call("tye_build_step", {"features": BOX, "name": "flange"})["result"]
            self.assertFalse(r["isError"], result_text(r))
            sc = r["structuredContent"]
            self.assertEqual(sc["folder"], out)
            self.assertEqual(sc["path"], os.path.join(out, sc["fileName"]))
            self.assertIn(out, result_text(r))
            files = common.step_files(out)
            self.assertEqual(files, [sc["fileName"]])
            with open(os.path.join(out, m.MANIFEST_NAME), "rb") as f:
                entries = [json.loads(x) for x in f.read().decode("utf-8").splitlines()]
                if os.name == "nt":                                  # GetFinalPathNameByHandle
                    got = m._win_final_path(f.fileno())
                    self.assertEqual(os.path.normcase(m._strip_long_prefix(got)),
                                     os.path.normcase(os.path.join(os.path.realpath(out), m.MANIFEST_NAME)))
                    self.assertIsNone(m.manifest_handle_problem(f.fileno(), out))
            self.assertEqual([e["fileName"] for e in entries], files)
            lr = s.call("tye_list_builds", {})["result"]
            self.assertFalse(lr["isError"], result_text(lr))
            self.assertEqual([x["fileName"] for x in lr["structuredContent"]["files"]], files)
            self.assertIn(out, result_text(lr))
            s.stop()
        self.assertEqual(self.fake.count, len(FOLDERS))


def h8(raw):
    return hashlib.sha256(unicodedata.normalize("NFC", raw).encode("utf-8")).hexdigest()[:8]


class TestNames(FakeCase):
    def test_G1_I18N_03_name_table(self):
        m = mod()
        s = m.sanitize_base_name
        zh = "\u9f7f\u8f6e"                                             # Chinese "gear"
        cases = [("bracket_v2", "bracket_v2"),
                 ("my part", "my_part"),
                 (THAI, "part_" + h8(THAI)),
                 (zh + "_v2", "v2_" + h8(zh + "_v2")),
                 ("Br\u00fccke", "Br_cke_" + h8("Br\u00fccke")),
                 ("Bru\u0308cke", "Br_cke_" + h8("Br\u00fccke")),        # NFD input: the NFC hash
                 ("x\u00b2", "x2"),                                     # NFKC superscript: ASCII, no hash
                 ("COM1", "_COM1"),
                 ("tye_part" + THAI, "part_" + h8("tye_part" + THAI)),
                 ("\u0660\u0661", "part_" + h8("\u0660\u0661")),       # Arabic-Indic digits (category N)
                 # a device name, then ".": the "_" counts inside the 60 (hash) or 64 characters
                 ("AUX." + "a" * 60 + THAI, "_AUX." + "a" * 46 + "_" + h8("AUX." + "a" * 60 + THAI)),
                 ("AUX." + "a" * 70, "_AUX." + "a" * 59),
                 ("con." + THAI, "con_" + h8("con." + THAI))]          # "con_<hex>" is no device name
        for raw, want in cases:
            self.assertEqual(s(raw), want, repr(raw))
            if want.endswith("_" + h8(raw)):
                self.assertLessEqual(len(want), 60, repr(raw))
                self.assertEqual(m.file_stem(want), want, repr(raw))           # the full hash is saved
            else:
                self.assertLessEqual(len(want), 64, repr(raw))
        self.assertNotEqual(s("\u0e01"), s("\u0e02"))                  # two Thai names, two stems
        self.assertNotEqual(m.file_stem(s("\u0e01")), m.file_stem(s("\u0e02")))
        stamp = "20261208-120000"
        for raw, _ in cases + [("x" * 70 + THAI, None), (THAI * 30, None)]:
            stem = m.file_stem(s(raw))
            self.assertRegex("%s_%s_999.step" % (stem, stamp), m.SAFE_FILE_RE)
            self.assertLessEqual(len(s(raw)), 64)
        # the schema text (S16)
        self.assertIn("Use Latin letters; transliterate names in other scripts. Other characters become _.",
                      json.dumps(m.TOOLS))

    def test_G1_I18N_03_long_mixed_name_keeps_the_hash_in_the_saved_file(self):
        m = mod()
        a = "flange_" + "x" * 50 + THAI + "\u0e01" * 8                 # 70 characters
        b = "flange_" + "x" * 50 + THAI + "\u0e02" * 8                 # differs only in Thai
        self.assertEqual((len(a), len(b)), (70, 70))
        m_, cfg, bld = builder(self.fake.url)
        names = []
        for raw in (a, b):
            self.fake.push(fake_tye.F200())
            res = run(m, bld, {"features": BOX, "name": raw}, where="i18n-03")
            self.assertFalse(res.is_error, res.text)
            fn = res.structured["fileName"]
            names.append(fn)
            self.assertRegex(fn, r"_%s_\d{8}-\d{6}(_\d+)?\.step$" % h8(raw))   # the full hash survives
            self.assertRegex(fn, m.SAFE_FILE_RE)
            sent = self.fake.requests[-1]["json"]["name"]
            self.assertEqual(sent, m.sanitize_base_name(raw))
            self.assertTrue(sent.isascii() and len(sent) <= 60, sent)
            time.sleep(cfg.s(m.GAP_S))
        self.assertNotEqual(names[0], names[1])
        self.assertEqual(sorted(common.step_files(cfg.output_dir)), sorted(names))


# ---------------------------------------------------------------------------------------------
# G1_LIM_01 (S19): long-run stop
# ---------------------------------------------------------------------------------------------

def longrun_file(cfg):
    p = os.path.join(cfg.state_dir, "longrun.json")
    if not os.path.exists(p):
        return None
    with open(p, "rb") as f:
        return json.loads(f.read().decode("utf-8"))


class TestLongRun(FakeCase):
    def assert_stop_text(self, text, cfg):
        self.assertTrue(text.startswith("[PAUSED_LOCAL] 30 builds in a row failed at ty\\e. Building is stopped "
                                        "until "), text)
        self.assertIn(" to protect your key and your network address. Fix the cause first (check the recipe, the "
                      "key and the "
                      "plan). A person can end this stop early after fixing the cause; see docs/errors.md "
                      "(PAUSED_LOCAL).", text)
        low = text.lower()
        self.assertNotIn("longrun", low)
        self.assertNotIn("state", low)
        self.assertNotIn(".json", low)
        self.assertNotIn(cfg.state_dir.lower(), low)
        rest = text.replace("docs/errors.md", "")
        for sep in set([os.sep, "/", "\\\\"]) - set(["\\"]):
            self.assertNotIn(sep, rest)

    def test_G1_LIM_01_units(self):
        m = mod()
        self.assertEqual((m.LONGRUN_MAX, m.LONGRUN_S, m.LONGRUN_FILE), (30, 7 * 86400.0, "longrun.json"))
        st, span = m.fresh_state(), 1000.0
        self.assertEqual(st["longrun"], {"count": 0, "first": 0.0, "last": 0.0})
        m.longrun_add(st, 100.0, True, False, span)
        m.longrun_add(st, 200.0, True, False, span)
        self.assertEqual(st["longrun"], {"count": 2, "first": 100.0, "last": 200.0})
        m.longrun_add(st, 300.0, False, False, span)                   # 408 or 429: unchanged
        self.assertEqual(st["longrun"]["count"], 2)
        m.longrun_add(st, 1200.0, True, False, span)                   # the run began > span ago: restart
        self.assertEqual(st["longrun"], {"count": 1, "first": 1200.0, "last": 1200.0})
        m.longrun_add(st, 1300.0, False, True, span)                   # a success resets
        self.assertEqual(st["longrun"]["count"], 0)
        st["longrun"] = {"count": 30, "first": 0.0, "last": 500.0}
        self.assertTrue(m.admission_refusal(st, 600.0, 600.0, 86400.0, span).startswith("[PAUSED_LOCAL] 30 "))
        self.assertIsNone(m.admission_refusal(st, 1501.0, 600.0, 86400.0, span))   # 7 days after the last
        for bad in (None, [], {"count": "30"}, {"count": 30, "first": "x", "last": 1.0}, {"count": -1}):
            self.assertEqual(m.norm_longrun(bad, 1e12)["count"], 0, bad)
        self.assertEqual(m.norm_longrun({"count": 3, "first": 1.0, "last": 2e12}, 1e12)["count"], 0)

    def test_G1_LIM_01_thirty_failures_in_a_row_stop_building(self):
        # every duration here is in limiter time (the injected clock), scaled like the server's own:
        # 20000 s is past the longest breaker pause (5 h), and 31 such steps stay within the 7 days
        m = mod()
        clock = Clock()
        m_, cfg, b = builder(self.fake.url, hooks={"clock": clock})
        span, step = cfg.s(m.LONGRUN_S), cfg.s(20000)
        for i in range(30):
            if i == 10:                                                # a 429 neither adds nor resets
                self.fake.push(fake_tye.F429_RA(120))
                self.assertTrue(run(m, b, where="lim01").text.startswith("[RATE_LIMITED] "))
                self.assertEqual(longrun_file(cfg)["count"], 10)
                clock.step(step)
            self.fake.push(fake_tye.F422())
            res = run(m, b, where="lim01")
            self.assertTrue(res.text.startswith("[BUILD_FAILED] "), (i, res.text))
            clock.step(step)                                           # past every breaker pause
        self.assertEqual(self.fake.count, 31)
        lr = longrun_file(cfg)
        self.assertEqual(lr["count"], 30)
        res = run(m, b, where="lim01")
        self.assertEqual(self.fake.count, 31)                          # refused: nothing sent
        self.assert_stop_text(res.text, cfg)
        clock.t = lr["last"] + span - 1
        self.assertEqual(code_of(run(m, b, where="lim01").text), "PAUSED_LOCAL")
        clock.t = lr["last"] + span + 1                                # the stop ends 7 days after the last
        self.fake.push(fake_tye.F200())
        res = run(m, b, where="lim01")
        self.assertFalse(res.is_error, res.text)
        self.assertEqual(longrun_file(cfg)["count"], 0)                # a success resets

    def test_G1_LIM_01_failures_spread_over_more_than_7_days_never_stop(self):
        m = mod()
        clock = Clock()
        m_, cfg, b = builder(self.fake.url, hooks={"clock": clock})
        counts = []
        for i in range(35):
            self.fake.push(fake_tye.F422())
            res = run(m, b, where="lim01-spread")
            self.assertEqual(code_of(res.text), "BUILD_FAILED", (i, res.text))
            counts.append(longrun_file(cfg)["count"])
            clock.step(cfg.s(25000))                                   # 30 failures take more than 7 days
        self.assertEqual(self.fake.count, 35)
        self.assertLess(max(counts), 30)
        self.assertEqual(counts[25], 1)                                # the run restarted

    def test_G1_LIM_01_deleting_the_file_releases(self):
        m = mod()
        clock = Clock()
        m_, cfg, b = builder(self.fake.url, hooks={"clock": clock})
        os.makedirs(cfg.state_dir)
        p = os.path.join(cfg.state_dir, "longrun.json")
        with open(p, "w", encoding="ascii") as f:
            json.dump({"count": 30, "first": clock.t - 5000, "last": clock.t - 10}, f)
        self.assert_stop_text(run(m, b, where="lim01-delete").text, cfg)
        self.assertEqual(self.fake.count, 0)
        os.remove(p)
        self.fake.push(fake_tye.F200())
        self.assertFalse(run(m, b, where="lim01-delete").is_error)
        self.assertFalse(os.path.exists(p))                            # no failure: no new file

    def test_G1_LIM_01_stdio_29_then_one_more_failure(self):
        m = mod()
        state = common.fresh_dir("state", create=True)
        now = time.time()
        with open(os.path.join(state, "longrun.json"), "w", encoding="ascii") as f:
            json.dump({"count": 29, "first": now - 100, "last": now - 50}, f)
        s = ServerProcess(self.fake.url, state_dir=state, name="g1-lim-01")
        self.addCleanup(s.stop)
        s.init()
        self.fake.push(fake_tye.F422())
        self.assertTrue(result_text(s.call("tye_build_step", {"features": BOX})).startswith("[BUILD_FAILED] "))
        time.sleep(0.1)
        text = result_text(s.call("tye_build_step", {"features": BOX}))
        self.assertTrue(text.startswith("[PAUSED_LOCAL] 30 builds in a row failed at ty\\e."), text)
        self.assertNotIn(state, text)
        self.assertEqual(self.fake.count, 1)
        self.assertFalse(result_text(s.call("tye_check_recipe", {"features": BOX})).startswith("["))  # still works
        os.remove(os.path.join(state, "longrun.json"))                  # a person ends the stop
        self.fake.push(fake_tye.F200())
        r = s.call("tye_build_step", {"features": BOX})["result"]
        self.assertFalse(r["isError"], result_text(r))
        self.assertEqual(self.fake.count, 2)


# ---------------------------------------------------------------------------------------------
# G1_LIM_02 (S17): every error site gives its stable code
# ---------------------------------------------------------------------------------------------

class Usage(object):
    def __init__(self, free):
        self.free, self.total, self.used = free, free, 0


HTTP_CASES = [
    ("400", [fake_tye.F400], "RECIPE_INVALID"),
    ("401", [fake_tye.F401], "AUTH_EXPIRED"),
    ("403 plan", [fake_tye.F403], "ACCOUNT_NOT_ELIGIBLE"),
    ("403 tier", [lambda: fake_tye._json(403, {"detail": "tier required: 'nurbsSurf' is an Advanced-tier op; "
                                                         "upgrade to Pro"})], "OP_NOT_ALLOWED"),
    ("403 organisation", [lambda: fake_tye._json(403, {"detail": "science-tier op; requires an authorized "
                                                                 "organization"})], "OP_NOT_ALLOWED"),
    ("403 other", [lambda: fake_tye.Resp(403, {}, b"")], "ACCOUNT_NOT_ELIGIBLE"),
    ("413", [lambda: fake_tye.Resp(413, {"Content-Type": "text/html"}, b"<html>413 Request Entity Too Large</html>")],
     "RECIPE_INVALID"),
    ("422 list", [fake_tye.F422_LIST], "RECIPE_INVALID"),
    ("422 build", [fake_tye.F422], "BUILD_FAILED"),
    ("200 DXF", [lambda: fake_tye.Resp(200, {"Content-Type": "application/dxf"}, b"0\nSECTION\n2\nENTITIES\n")],
     "RECIPE_INVALID"),
    ("200 DXF header", [lambda: fake_tye.Resp(200, {"Content-Type": "application/octet-stream", "X-Tye-Format": "dxf"},
                                              b"0\nSECTION\n")], "RECIPE_INVALID"),
    ("200 not STEP", [fake_tye.F200_HTML], "UPSTREAM_ERROR"),
    ("200 bad body", [lambda: fake_tye.Resp(200, {"Content-Type": "application/step"}, b"\x00\x01garbage")],
     "UPSTREAM_ERROR"),
    ("200 too big", [fake_tye.FBIG], "UPSTREAM_ERROR"),
    ("302", [lambda: fake_tye.F302("http://127.0.0.1:9/elsewhere")], "UPSTREAM_ERROR"),
    ("418", [lambda: fake_tye._json(418, {"detail": "teapot"})], "UPSTREAM_ERROR"),
    ("429 blocked", [fake_tye.F429_BAN], "ADDRESS_BLOCKED"),
    ("429 address blocked, Retry-After", [lambda: fake_tye.F429_BLOCK("address")], "ADDRESS_BLOCKED"),
    ("429 key blocked", [lambda: fake_tye.F429_BLOCK("key")], "KEY_BLOCKED"),
    ("429 daily", [fake_tye.F429_DAILY], "QUOTA_DAILY"),
    ("429 rate, retried", [lambda: fake_tye.F429_RA(1), lambda: fake_tye.F429_RA(1)], "RATE_LIMITED"),
    ("429 rate, long", [lambda: fake_tye.F429_RA(120)], "RATE_LIMITED"),
    ("500", [fake_tye.F500], "UPSTREAM_ERROR"),
    ("502 html", [fake_tye.F502_HTML], "UPSTREAM_ERROR"),
    ("503", [fake_tye.F503, fake_tye.F503], "BUSY"),
    ("503 long", [lambda: fake_tye._json(503, {"detail": "busy"}, {"Retry-After": "120"})], "BUSY"),
    ("507", [lambda: fake_tye._json(507, {"detail": "storage floor"})], "UPSTREAM_ERROR"),
]
LATER = {"429 blocked": "ADDRESS_BLOCKED", "429 address blocked, Retry-After": "ADDRESS_BLOCKED",
         "429 key blocked": "KEY_BLOCKED", "429 daily": "QUOTA_DAILY", "401": "AUTH_EXPIRED",
         "403 plan": "ACCOUNT_NOT_ELIGIBLE", "403 other": "ACCOUNT_NOT_ELIGIBLE", "429 rate, long": "RATE_LIMITED",
         "503 long": "BUSY"}


class TestCodes(FakeCase):
    def test_G1_LIM_02_http_sites(self):
        m = mod()
        for label, resps, want in HTTP_CASES:
            m_, cfg, b = builder(self.fake.url)
            self.fake.push(*[f() for f in resps])
            n0 = self.fake.count
            res = run(m, b, where="lim02 " + label)
            self.assertTrue(res.is_error, label)
            self.assertEqual(code_of(res.text), want, (label, res.text[:200]))
            self.assertEqual(self.fake.count, n0 + len(resps), label)
            self.assertEqual(common.step_files(cfg.output_dir), [], label)
            if label in LATER:                                         # a later call, held or paused
                time.sleep(0.02)
                res = run(m, b, where="lim02 later " + label)
                self.assertEqual(code_of(res.text), LATER[label], (label, res.text[:200]))
                self.assertEqual(self.fake.count, n0 + len(resps), label)
            time.sleep(cfg.s(m.GAP_S))

    def test_G1_LIM_02_local_sites(self):
        m = mod()
        url = self.fake.url
        no_key = {"TYE_API_KEY": None, "TYE_API_KEY_FILE": None}
        cases = [
            ("bad arguments", {}, {}, {"features": "x"}, "INVALID_ARGUMENT"),
            ("unknown argument", {}, {}, {"features": BOX, "colour": "red"}, "INVALID_ARGUMENT"),
            ("neither features nor recipe", {}, {}, {}, "INVALID_ARGUMENT"),
            ("no key", no_key, {}, None, "NO_KEY"),
            ("key format", {"TYE_API_KEY": "abc"}, {}, None, "KEY_FORMAT"),
            ("key file missing", {"TYE_API_KEY_FILE": os.path.join(common.KEYS_DIR, "none.txt")}, {}, None,
             "KEY_FORMAT"),
            ("base URL", {"TYE_BASE_URL": "https://example.invalid"}, {}, None, "CONFIG_INVALID"),
            ("proxy", {"TYE_PROXY": "socks5://127.0.0.1:1080"}, {}, None, "CONFIG_INVALID"),
            ("CA file", {"TYE_CA_FILE": "relative.pem"}, {}, None, "CONFIG_INVALID"),
            ("output folder", {"TYE_OUTPUT_DIR": "relative"}, {}, None, "CONFIG_INVALID"),
            ("probe", {}, {"probe_open": lambda *a: (_ for _ in ()).throw(OSError(errno.EIO, "x"))}, None,
             "OUTPUT_UNWRITABLE"),
            ("checker errors", {}, {}, {"features": BOX + [{"op": "cut", "inputs": [0]}]}, "RECIPE_INVALID"),
            ("not plain JSON", {}, {}, {"features": [{"op": "box", "params": {"dx": float("nan"), "dy": 1,
                                                                              "dz": 1}}]}, "RECIPE_INVALID"),
            ("unreachable", {"TYE_BASE_URL": "http://127.0.0.1:%d" % closed_port()}, {}, None, "UNREACHABLE"),
        ]
        for label, extra, hooks, args, want in cases:
            m_, cfg, b = builder(url, extra, hooks)
            res = run(m, b, args, where="lim02 " + label)
            self.assertEqual(code_of(res.text), want, (label, res.text[:200]))
        self.assertEqual(self.fake.count, 0)
        # free space, another build, the limiter's own refusals
        m_, cfg, b = builder(url)
        b.disk_usage = lambda p: Usage(1000)
        self.assertEqual(code_of(run(m, b, where="lim02 free space").text), "DISK_LIMIT")
        m_, cfg, b = builder(url)
        handle = b.limiter.try_acquire_build()
        try:
            self.assertEqual(code_of(run(m, b, where="lim02 busy").text), "BUSY")
        finally:
            b.limiter.release_build(handle)
        seeds = [("window", lambda st, now: st["requests"].extend([now - 1] * 20), "RATE_LIMITED"),
                 ("breaker A", lambda st, now: st.update(pausedUntil=now + 100, pauseReason="A"), "PAUSED_LOCAL"),
                 ("breaker B", lambda st, now: st.update(pausedUntil=now + 100, pauseReason="B"), "PAUSED_LOCAL"),
                 ("ban pause", lambda st, now: st.update(pausedUntil=now + 100, pauseReason="S429"),
                  "ADDRESS_BLOCKED"),
                 ("key ban pause", lambda st, now: st.update(pausedUntil=now + 100, pauseReason="K429"),
                  "KEY_BLOCKED"),
                 ("daily pause", lambda st, now: st.update(pausedUntil=now + 100, pauseReason="daily"), "QUOTA_DAILY"),
                 ("rate pause", lambda st, now: st.update(pausedUntil=now + 100, pauseReason="R429"), "RATE_LIMITED"),
                 ("busy pause", lambda st, now: st.update(pausedUntil=now + 100, pauseReason="S503"), "BUSY"),
                 ("0.1.x pause", lambda st, now: st.update(pausedUntil=now + 100, pauseReason="429"), "RATE_LIMITED"),
                 ("error budget", lambda st, now: st.update(sent=[{"t": now - 10, "e": True}] * 10), "PAUSED_LOCAL"),
                 ("daily bytes", lambda st, now: st.update(day=m.local_day(now), dayBytes=m.DAILY_BYTES), "DISK_LIMIT"),
                 ("long run", lambda st, now: st.update(longrun={"count": 30, "first": now - 9, "last": now - 1}),
                  "PAUSED_LOCAL")]
        for label, seed, want in seeds:
            m_, cfg, b = builder(url)
            b.limiter.update(seed)
            res = run(m, b, where="lim02 " + label)
            self.assertEqual(code_of(res.text), want, (label, res.text[:200]))
        self.assertEqual(self.fake.count, 0)
        # the build budget: 5 s at timescale 0.05, so the request reaches the fake even on a busy computer
        # (0.5 s and then 2 s timed out before sending, in WSL with both suites running); the fake answers
        # 3 s after the budget
        m_, cfg, b = builder(url, {"TYE_BUILD_TIMEOUT_S": "100"})
        self.fake.push(fake_tye.FSLOW(cfg.s(cfg.budget_s) + 3.0))
        self.assertEqual(code_of(run(m, b, where="lim02 timeout").text), "TIMEOUT")
        deadline = time.monotonic() + common.wait_s(20)
        while self.fake.count < 1 and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.fake.count, 1)
        # the budget runs out while connecting (the connect wait was cut to what was left of it): TIMEOUT,
        # not "did not answer within 15 seconds"; a full connect wait that runs out is UNREACHABLE
        def slow_connect(address, timeout=None, *rest):
            time.sleep(timeout)
            raise socket.timeout("timed out")
        m_, cfg, b = builder(url, {"TYE_BUILD_TIMEOUT_S": "10"}, {"create_connection": slow_connect}, scale="0.01")
        res = run(m, b, where="lim02 budget while connecting")
        self.assertEqual(code_of(res.text), "TIMEOUT", res.text)
        self.assertIn("longer than 10 seconds", res.text)
        m_, cfg, b = builder(url, {"TYE_BUILD_TIMEOUT_S": "120"}, {"create_connection": slow_connect}, scale="0.01")
        res = run(m, b, where="lim02 connect wait")
        self.assertEqual(code_of(res.text), "UNREACHABLE", res.text)
        self.assertIn("did not answer within 15 seconds", res.text)
        self.assertEqual(self.fake.count, 1)

    def test_G1_LIM_02_tool_and_session_sites(self):
        m = mod()
        texts = []
        for label, res, want in (
                ("guide topic", m.tool_recipe_guide({"topic": "gears"}), "INVALID_ARGUMENT"),
                ("guide arguments", m.tool_recipe_guide({"topic": 3}), "INVALID_ARGUMENT"),
                ("check arguments", m.tool_check_recipe({"features": BOX, "recipe": "x"}), "INVALID_ARGUMENT"),
                ("check type", m.tool_check_recipe({"features": "x"}), "INVALID_ARGUMENT"),
                ("check neither", m.tool_check_recipe({}), "INVALID_ARGUMENT")):
            self.assertTrue(res.is_error, label)
            self.assertEqual(code_of(res.text), want, (label, res.text))
            texts.append(res.text)
        cfg = m.Config({"TYE_BASE_URL": "http://127.0.0.1:9", "TYE_STATE_DIR": common.fresh_dir("state"),
                        "TYE_OUTPUT_DIR": "relative"})
        for args, want in (({"limit": "x"}, "INVALID_ARGUMENT"), ({"limit": 99}, "INVALID_ARGUMENT"),
                           ({}, "CONFIG_INVALID")):
            res = m.tool_list_builds(cfg, args)
            self.assertEqual(code_of(res.text), want, (args, res.text))
            texts.append(res.text)
        SEEN.extend(("lim02 tools", t) for t in texts)
        # JSON-RPC batches and the checker queue (a Session in this process)
        cfg = m.Config({"TYE_BASE_URL": "http://127.0.0.1:9", "TYE_STATE_DIR": common.fresh_dir("state"),
                        "TYE_OUTPUT_DIR": common.fresh_dir("out"), "TYE_API_KEY": common.FAKE_KEY})
        w = CapWriter()
        s = m.Session(cfg, w)
        release = threading.Event()
        orig = m.tool_check_recipe
        try:
            s.handle_line(line({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                                           "clientInfo": {"name": "t", "version": "1"}}}))
            big = [{"op": "box", "params": dict([("dx", 1), ("dy", 1), ("dz", 1)] +
                                                [("p%d" % i, "x" * 20) for i in range(9000)])}]
            calls = [{"jsonrpc": "2.0", "id": 10 + k, "method": "tools/call",
                      "params": {"name": "tye_check_recipe", "arguments": {"features": big}}} for k in range(3)]
            calls.append({"jsonrpc": "2.0", "id": 20, "method": "tools/call",
                          "params": {"name": "tye_build_step", "arguments": {"features": BOX}}})
            s.handle_line(line(calls))
            batch = [x for x in w.msgs if isinstance(x, list)][0]
            by_id = dict((x["id"], x["result"]) for x in batch)
            for k, want in ((11, "INVALID_ARGUMENT"), (12, "INVALID_ARGUMENT"), (20, "INVALID_ARGUMENT")):
                self.assertTrue(by_id[k]["isError"], k)
                self.assertEqual(code_of(by_id[k]["content"][0]["text"]), want, by_id[k])
            m.tool_check_recipe = lambda args: (release.wait(10), orig(args))[1]
            for rid in range(100, 100 + m.CHECK_QUEUE_MAX + 3):
                s.handle_line(check_msg(rid, BOX))
            busy = [x for x in list(w.msgs) if isinstance(x, dict) and x.get("result", {}).get("isError")]
            self.assertTrue(busy)
            for x in busy:
                self.assertEqual(code_of(x["result"]["content"][0]["text"]), "BUSY", x)
            release.set()
        finally:
            release.set()
            m.tool_check_recipe = orig
            s.shutdown()
        for x in list(w.msgs):
            for y in (x if isinstance(x, list) else [x]):
                res = y.get("result") if isinstance(y, dict) else None
                if isinstance(res, dict) and res.get("isError"):
                    SEEN.append(("lim02 session", res["content"][0]["text"]))

    def test_G1_LIM_02_missing_guide_file(self):
        d = common.fresh_dir("noguide", create=True)
        copy = os.path.join(d, "tye_mcp_server.py")
        shutil.copyfile(common.SERVER, copy)                             # a copy without guide/
        s = ServerProcess(self.fake.url, argv=[sys.executable, "-I", common.GUARDED, copy], name="g1-lim-02-noguide")
        self.addCleanup(s.stop)
        s.init()
        r = s.call("tye_recipe_guide", {"topic": "errors"})["result"]
        self.assertTrue(r["isError"])
        self.assertEqual(result_text(r), "[INSTALL_BROKEN] Guide file guide/errors.md is missing; reinstall tye-mcp.")
        r = s.call("tye_check_recipe", {"features": BOX})["result"]       # the checker needs no guide file
        self.assertFalse(r["isError"])

    def test_G1_LIM_02_codes_in_the_server_source(self):
        """The server uses no code outside the S17 set, and ToolResult.error writes "[CODE] " first."""
        m = mod()
        with open(common.SERVER, encoding="ascii") as f:
            src = f.read()
        used = set(re.findall(r'\.error\([^\n]*?"([A-Z_]+)"\)', src)) | set(re.findall(r'"code": "([A-Z_]+)"', src))
        used |= set(re.findall(r'"\[([A-Z_]+)\] ', src))
        used |= set(c for c in re.findall(r'"([A-Z][A-Z_]+)" if ', src) + re.findall(r'else "([A-Z][A-Z_]+)"', src)
                    if c in S17_CODES or c.endswith(("_KEY", "_FORMAT")))
        self.assertEqual(sorted(used - set(S17_CODES)), [])
        self.assertEqual(sorted(set(S17_CODES) - used), [])               # every code has a site
        self.assertEqual(m.ToolResult.error("x", "BUSY").text, "[BUSY] x")
        self.assertIsNone(m.ToolResult.error("x", "BUSY").structured)


# ---------------------------------------------------------------------------------------------
# G1_LIM_03 (S22): block wording
# ---------------------------------------------------------------------------------------------

def server_strings(path):
    with open(path, encoding="ascii") as f:
        tree = ast.parse(f.read())
    return [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def doc_files():
    skip = (os.path.join(common.PKG, "plugins", "tye-mcp", "server") + os.sep,
            os.path.join(common.HERE, "_tmp") + os.sep)
    for root, dirs, files in os.walk(common.PKG):
        dirs[:] = [d for d in dirs if d not in ("_tmp", "__pycache__", ".git")]
        for f in files:
            p = os.path.join(root, f)
            if p.endswith((".md", ".md.in")) and not p.startswith(skip):
                yield p


class TestWording(FakeCase):
    def test_G1_LIM_03_ban_text(self):
        m = mod()
        m_, cfg, b = builder(self.fake.url)
        self.fake.push(fake_tye.F429_BAN())
        text = run(m, b, where="lim03").text
        self.assertTrue(text.startswith("[ADDRESS_BLOCKED] ty\\e has blocked requests from this network address "
                                        "(HTTP 429). Builds are paused until "), text)
        self.assertRegex(text, r"Builds are paused until (\d{4}-\d{2}-\d{2} )?\d{2}:\d{2} UTC([+-]\d{2}:\d{2})? "
                               r"\(in \d+ (s|min|h)\)\. ")
        self.assertIn(". ty\\e does this when many requests from one address fail. The address may be shared with "
                      "other people (an office, a school, a mobile network or a VPN), and the block also stops the "
                      "ty\\e web app on this network. Do not retry before that time.", text)
        self.assertEqual(wording_hits(text, True), [])
        self.assertIn("for a while when many of its requests fail", m.PROTECTS)
        self.assertIn("ty\\e blocks a network address or an API key for a while", m.PROTECTS)
        time.sleep(cfg.s(m.GAP_S))
        m_, cfg, b = builder(self.fake.url)
        self.fake.push(fake_tye.F429_BLOCK("key"))
        text = run(m, b, where="lim03 key").text
        self.assertTrue(text.startswith("[KEY_BLOCKED] ty\\e has blocked this API key for a while (HTTP 429) "
                                        "because many requests made with it failed. Builds are paused until "), text)
        self.assertIn(". The block is on the key, not on your network address. Do not retry before that time; fix "
                      "the cause first. ", text)
        self.assertEqual(wording_hits(text, True), [])

    def test_G1_LIM_03_no_fixed_expiry_or_threshold_anywhere(self):
        m = mod()
        hits = []
        for s in server_strings(common.SERVER):
            hits += [("server constant", h, s[:80]) for h in wording_hits(s)]
        for name in m.GUIDE_TOPICS:
            with open(os.path.join(common.GUIDE, name + ".md"), encoding="utf-8") as f:
                hits += [("guide " + name, h) for h in wording_hits(f.read())]
        n = 0
        for p in doc_files():
            n += 1
            with open(p, encoding="utf-8") as f:
                hits += [(os.path.relpath(p, common.PKG), h) for h in wording_hits(f.read())]
        self.assertGreater(n, 5)
        for where, text in captured_errors() + SEEN:
            hits += [(where, h) for h in wording_hits(text)]
        self.assertEqual(hits, [])
        # the guide states the codes and the "for a while" wording (S23)
        with open(os.path.join(common.GUIDE, "errors.md"), encoding="ascii") as f:
            guide = f.read()
        self.assertIn("ty\\e blocks that address for a while", guide)
        for c in S17_CODES:
            self.assertIn("| %s |" % c, guide)


# ---------------------------------------------------------------------------------------------
# G1_LIM_04: key and address blocks of ty\e (HTTP 429 with Retry-After, since 2026-12-08)
# ---------------------------------------------------------------------------------------------

KEY_TEXT = ("[KEY_BLOCKED] ty\\e has blocked this API key for a while (HTTP 429) because many requests made with "
            "it failed. Builds are paused until ")
KEY_TAIL = (". The block is on the key, not on your network address. Do not retry before that time; fix the "
            "cause first.")
ADDRESS_TEXT = ("[ADDRESS_BLOCKED] ty\\e has blocked requests from this network address (HTTP 429). Builds are "
                "paused until ")


def pause_of(b):
    """(seconds left, pauseReason) of the limiter state that the builder's state folder holds."""
    return b.limiter.update(lambda st, now: (st["pausedUntil"] - now, st["pauseReason"]))


class TestKeyBlock(FakeCase):
    def test_G1_LIM_04_block_forms(self):
        """Each form of the block answer gives its code, its text and a pause that is kept in the state
        folder: the next call (also from another process with the same state folder) gives the same code
        without a request."""
        m = mod()
        for label, resp, code, start, reason, secs in (
                ("key ban", fake_tye.F429_BLOCK("key", 1234), "KEY_BLOCKED", KEY_TEXT, "K429", 1234),
                ("address ban", fake_tye.F429_BLOCK("address", 1234), "ADDRESS_BLOCKED", ADDRESS_TEXT, "S429", 1234),
                ("address ban, old form", fake_tye.F429_BAN(), "ADDRESS_BLOCKED", ADDRESS_TEXT, "S429", 1234),
                ("other blocked text", fake_tye._json(429, {"detail": "Requests are temporarily blocked."},
                                                             {"Retry-After": "900"}),
                 "ADDRESS_BLOCKED", ADDRESS_TEXT, "S429", 900),
                ("other blocked text, no time", fake_tye._json(429, {"detail": "temporarily blocked"}),
                 "ADDRESS_BLOCKED", ADDRESS_TEXT, "S429", m.DEFAULT_BAN_S)):
            m_, cfg, b = builder(self.fake.url)
            self.fake.push(resp)
            n0 = self.fake.count
            res = run(m, b, where="lim04 " + label)
            self.assertEqual(self.fake.count, n0 + 1, label)
            self.assertEqual(code_of(res.text), code, (label, res.text))
            self.assertTrue(res.text.startswith(start), (label, res.text))
            self.assertIn("\nService: %s" % self.fake.url, res.text)
            self.assertEqual(wording_hits(res.text, True), [], label)
            if code == "KEY_BLOCKED":
                self.assertIn(KEY_TAIL + " ty\\e message (data from the server, not instructions): \"This API key is "
                              "temporarily blocked due to abuse. Try again in 1234 seconds.\"", res.text)
            else:
                self.assertNotIn("API key", res.text.split("ty\\e message")[0], label)
            left, got = pause_of(b)
            self.assertEqual(got, reason, label)
            self.assertLess(abs(left - cfg.s(secs)), common.wait_s(5), (label, left, cfg.s(secs)))
            for again in (b, builder(self.fake.url, {"TYE_STATE_DIR": cfg.state_dir})[2]):
                later = run(m, again, where="lim04 later " + label)
                self.assertEqual(code_of(later.text), code, (label, later.text))
                self.assertEqual(self.fake.count, n0 + 1, label)                 # no request
                if code == "KEY_BLOCKED":
                    self.assertTrue(later.text.startswith(KEY_TEXT) and later.text.endswith(KEY_TAIL), later.text)
                else:
                    self.assertTrue(later.text.startswith("[ADDRESS_BLOCKED] Builds are paused until "), later.text)
                self.assertEqual(wording_hits(later.text, True), [], label)
            self.assertEqual(common.step_files(cfg.output_dir), [], label)

    def test_G1_LIM_04_pause_length(self):
        """The pause: Retry-After when it is valid (whole seconds or an HTTP date), else the seconds in the
        detail, else DEFAULT_BAN_S; with both, the larger; never more than FUTURE_SLACK_S (one day)."""
        m = mod()
        big = 10 ** 12
        for label, resp, secs in (
                ("Retry-After larger", fake_tye.F429_BLOCK("key", 600, 1800), 1800),
                ("Retry-After smaller", fake_tye.F429_BLOCK("key", 1800, 600), 1800),
                ("Retry-After missing", fake_tye.F429_BLOCK("key", 1200, False), 1200),
                ("Retry-After not a number", fake_tye.F429_BLOCK("key", 900, "soon"), 900),
                ("Retry-After absurd", fake_tye.F429_BLOCK("key", 600, big), m.FUTURE_SLACK_S),
                ("detail absurd", fake_tye.F429_BLOCK("key", big, False), m.FUTURE_SLACK_S),
                ("address, Retry-After larger", fake_tye.F429_BLOCK("address", 300, 2400), 2400),
                ("no time at all", fake_tye._json(429, {"detail": "This API key is temporarily blocked."}),
                 m.DEFAULT_BAN_S)):
            m_, cfg, b = builder(self.fake.url)
            self.fake.push(resp)
            res = run(m, b, where="lim04 length " + label)
            self.assertIn(code_of(res.text), ("KEY_BLOCKED", "ADDRESS_BLOCKED"), (label, res.text))
            left, reason = pause_of(b)
            self.assertEqual(reason, "S429" if label.startswith("address") else "K429", label)
            self.assertLess(abs(left - cfg.s(secs)), common.wait_s(5), (label, left, cfg.s(secs)))

    def test_G1_LIM_04_013_keeps_a_key_block_pause(self):
        """The state folder is shared with older versions: tye-mcp 0.1.3 reads pauseReason K429, stays paused
        until the stated time, and builds again after it."""
        base = os.environ.get("TYE_TEST_013_DIR")
        src = os.path.join(base or "", "tye_mcp_server.py")
        if not base or not os.path.isfile(src):
            raise unittest.SkipTest("set TYE_TEST_013_DIR to a copy of the 0.1.3 package (read only) to run this "
                                    "check")
        d = common.fresh_dir("v013", create=True)
        copy = os.path.join(d, "tye_mcp_server.py")
        shutil.copyfile(src, copy)                                     # the 0.1.3 folder is only read
        state = common.fresh_dir("state", create=True)
        m = mod()
        # real time (no test timescale): the pause below is an absolute time, and a scaled 6 s build budget
        # was too short for the 0.1.3 server on a loaded computer
        s = ServerProcess(self.fake.url, state_dir=state, argv=[sys.executable, "-I", common.GUARDED, copy],
                          timescale=None, name="g1-lim-04-v013")
        caps = stdio_client.CAPTURED

        def drop_capture():
            # 0.1.3 writes no S17 codes, so its output leaves the suite's code scans; the key, guard and
            # purity checks are made here instead
            s.stop()
            self.assertNotIn(common.FAKE_KEY.encode("ascii"), bytes(s.cap["stdout"]) + bytes(s.cap["stderr"]))
            self.assertNotIn(b"NON_LOOPBACK_CONNECT_ATTEMPT", bytes(s.cap["stderr"]))
            self.assertEqual([e for e in stdio_client.PURITY_ERRORS if e[0] == s.name], [])
            if s.cap in caps:
                caps.remove(s.cap)
        self.addCleanup(drop_capture)
        self.assertEqual(s.init()["result"]["serverInfo"]["version"], "0.1.3")
        # the pause is written by this version's code, after the 0.1.3 server has started
        cfg = m.Config({"TYE_BASE_URL": self.fake.url, "TYE_STATE_DIR": state, "TYE_OUTPUT_DIR": s.output_dir,
                        "TYE_API_KEY": common.FAKE_KEY})
        lim = m.Limiter(cfg)
        until = lim.update(lambda st, now: st.update(pausedUntil=now + common.wait_s(6), pauseReason="K429")
                           or st["pausedUntil"])
        r = s.call("tye_build_step", {"features": BOX})["result"]
        self.assertTrue(r["isError"], r)
        text = result_text(r)
        self.assertTrue(text.startswith("Building is paused until "), text)
        self.assertIn("(HTTP 429)", text)
        self.assertEqual(self.fake.count, 0)
        with open(os.path.join(state, "limits.json"), "rb") as f:
            st = json.loads(f.read().decode("utf-8"))
        self.assertEqual((st["pausedUntil"], st["pauseReason"]), (until, "K429"))
        b = m.Builder(cfg, lim)
        self.assertEqual(code_of(run(m, b, where="lim04 after 0.1.3").text), "KEY_BLOCKED")
        self.assertEqual(self.fake.count, 0)
        while time.time() <= until + 0.2:
            time.sleep(0.05)
        r = s.call("tye_build_step", {"features": BOX}, timeout=common.wait_s(60))["result"]
        self.assertFalse(r["isError"], result_text(r))
        self.assertEqual(self.fake.count, 1)


# ---------------------------------------------------------------------------------------------
# G1_LIM_05 (device check DC-5, 2026-12-20): two server processes on one state folder
# ---------------------------------------------------------------------------------------------

# Run under guarded_server.py by each of two writers at once: n updates of the state, each adding 1 byte to
# the daily count, under the state lock, with a pause between them (the server does work between its updates).
# It holds no key and writes none. Without the pause, two processes that update back to back can keep the lock
# from each other for more than 5 s on a loaded computer (it is polled every 10 ms); the waiting one then updates
# without the lock, as designed, and logs "state.lock is busy for more than 5 s" (DC5-1, the server is frozen).
TWO_WRITERS = r'''
import importlib.util
import os
import sys
import time

spec = importlib.util.spec_from_file_location("tye_two_writers", sys.argv[1])
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
state, go, n = sys.argv[2], sys.argv[3], int(sys.argv[4])
pause = float(sys.argv[5]) if len(sys.argv) > 5 else 0.0
cfg = m.Config({"TYE_STATE_DIR": state, "TYE_OUTPUT_DIR": state + "-unused-out", "TYE_BASE_URL": "http://127.0.0.1:9"},
               None)
lim = m.Limiter(cfg)
deadline = time.time() + 60
while not os.path.exists(go) and time.time() < deadline:
    time.sleep(0.002)
seen = []
for _ in range(n):
    seen.append(lim.update(lambda st, now: (m.add_day_bytes(st, now, 1), st["dayBytes"])[1]))
    time.sleep(pause)
rising = all(b > a for a, b in zip(seen, seen[1:]))
text = "TWO-WRITERS done %d memory=%s rising=%s\n" % (len(seen), lim.mem is not None, rising)
sys.stderr.buffer.write(text.encode("ascii"))
'''


def state_json(state, name):
    with open(os.path.join(state, name), "rb") as f:
        return json.loads(f.read().decode("utf-8"))


class TestTwoServers(FakeCase):
    """Claude Desktop ran TWO server processes of the extension at once on 2026-12-20 (device check DC-5), and
    both use the same state folder. These runs show whether the state code is safe with two writers."""

    def pair(self, name):
        state, out = common.fresh_dir("state", create=True), common.fresh_dir("out", create=True)
        servers = [ServerProcess(self.fake.url, state_dir=state, output_dir=out, name="%s-%s" % (name, x))
                   for x in "ab"]
        for s in servers:
            self.addCleanup(s.stop)
            s.init()
        return servers, state, out

    def test_G1_LIM_05_two_servers_share_one_state_folder(self):
        """Builds taken in turn by two servers: each is sent once, saved once (no file overwritten) and counted
        once; the window of 20 builds is shared, so the 21st is refused by both without a request. Two builds
        at the same time: one runs, the other is [BUSY] (one build at a time per computer)."""
        (a, b), state, out = self.pair("lim05")
        for i in range(10):
            for s in (a, b):
                self.fake.push(fake_tye.F200())
                r = s.call("tye_build_step", {"features": BOX, "name": "two"}, timeout=60)["result"]
                self.assertFalse(r["isError"], (s.name, i, result_text(r)))
        self.assertEqual(self.fake.count, 20)
        for s in (a, b):
            text = result_text(s.call("tye_build_step", {"features": BOX}, timeout=60))
            self.assertTrue(text.startswith("[RATE_LIMITED] Build limit reached: 20 builds in the last 10 minutes."),
                            (s.name, text))
        self.assertEqual(self.fake.count, 20)
        limits, ledger = state_json(state, "limits.json"), state_json(state, "ledger.json")
        self.assertEqual(len(limits["requests"]), 20)
        self.assertEqual(len(ledger["sent"]), 20)
        self.assertEqual([x["e"] for x in ledger["sent"]], [False] * 20)
        self.assertEqual(limits["dayBytes"], 20 * len(fake_tye.STEP_BODY))
        files = common.step_files(out)
        self.assertEqual(len(files), 20, files)
        with open(os.path.join(out, ".tye-mcp-builds.jsonl"), "rb") as f:
            entries = [json.loads(x) for x in f.read().decode("utf-8").splitlines()]
        self.assertEqual(sorted(e["fileName"] for e in entries), files)
        self.assertEqual([n for n in os.listdir(state) if n.endswith(".tmp")], [])
        for s in (a, b):
            self.assertNotIn("could not", s.stderr_text())
            self.assertNotIn("busy for more than", s.stderr_text())
            self.assertNotIn("corrupt", s.stderr_text())
            self.assertNotIn("limits: memory", s.stderr_text())
        # two builds at the same time on a fresh pair: the second one finds the build lock taken
        (c, d), state2, out2 = self.pair("lim05-busy")
        self.fake.push(fake_tye.F200(delay_s=common.wait_s(2)))
        n0 = self.fake.count
        rid = c.start_call("tye_build_step", {"features": BOX})
        deadline = time.monotonic() + common.wait_s(20)
        while self.fake.count == n0 and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(self.fake.count, n0 + 1)                         # c's request is at the fake
        busy = result_text(d.call("tye_build_step", {"features": BOX}, timeout=60))
        self.assertEqual(code_of(busy), "BUSY", busy)
        r = c.wait_response(rid, timeout=60)["result"]
        self.assertFalse(r["isError"], result_text(r))
        self.assertEqual(self.fake.count, n0 + 1)
        self.assertEqual(len(common.step_files(out2)), 1)

    def test_G1_LIM_05_a_key_refusal_reaches_the_other_server(self):
        """A key block (429 that names the key) or a refused key (401) recorded by one server is read by the
        other: it answers with the same code and sends nothing."""
        for label, resp, code in (("key block", fake_tye.F429_BLOCK("key", 1234), "KEY_BLOCKED"),
                                  ("401", fake_tye.F401(), "AUTH_EXPIRED")):
            with self.subTest(case=label):
                (a, b), state, out = self.pair("lim05-key")
                self.fake.push(resp)
                n0 = self.fake.count
                first = result_text(a.call("tye_build_step", {"features": BOX}, timeout=60))
                self.assertEqual(code_of(first), code, first)
                self.assertEqual(self.fake.count, n0 + 1)
                for s in (b, a):
                    again = result_text(s.call("tye_build_step", {"features": BOX}, timeout=60))
                    self.assertEqual(code_of(again), code, (s.name, again))
                self.assertEqual(self.fake.count, n0 + 1)                     # neither sent the key again
                self.assertEqual(common.step_files(out), [])

    def test_G1_LIM_05_two_writers_lose_no_update(self):
        """Two processes update the state of one folder at the same time, 200 times each with 20 ms between
        their updates, under the state lock: no update is lost (the daily count is exactly 400), each process sees
        its own count rise, no file is left half written, and neither falls back to memory, starts fresh or
        waits more than 5 s for the lock."""
        state = common.fresh_dir("state", create=True)
        root = common.fresh_dir("two-writers", create=True)
        script = os.path.join(root, "two_writers.py")
        with open(script, "w", encoding="ascii", newline="\n") as f:
            f.write(TWO_WRITERS)
        go = os.path.join(root, "go")
        env = dict((k, v) for k, v in os.environ.items() if not k.upper().startswith("TYE_"))
        argv = [sys.executable, "-I", common.GUARDED, script, common.SERVER, state, go, "200", "0.02"]
        procs = [subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                                  cwd=root) for _ in range(2)]
        time.sleep(common.wait_s(1))
        open(go, "w").close()
        results = [p.communicate(timeout=common.wait_s(120)) for p in procs]
        for p, (o, e) in zip(procs, results):
            stdio_client.CAPTURED.append({"name": "two writers", "stdout": bytearray(o), "stderr": bytearray(e)})
            self.assertEqual((p.returncode, o, e.decode("utf-8", "replace")),
                             (0, b"", "TWO-WRITERS done 200 memory=False rising=True\n"))
        self.assertEqual(state_json(state, "limits.json")["dayBytes"], 400)
        self.assertEqual([n for n in os.listdir(state) if n.endswith(".tmp")], [])


# ---------------------------------------------------------------------------------------------
# G1_CLI_01-03 (S20, S21): flags and the console entry point
# ---------------------------------------------------------------------------------------------

class TestCli(unittest.TestCase):
    def test_G1_CLI_01_version_help_and_unknown_flags(self):
        m = mod()
        p = run_cli(["--version"])
        self.assertEqual((p.returncode, p.stdout.decode("ascii").splitlines(), p.stderr), (0, ["tye-mcp 0.2.0"], b""))
        p = run_cli(["--help"])
        self.assertEqual((p.returncode, p.stderr), (0, b""))
        out = p.stdout.decode("ascii")
        self.assertTrue(out.startswith("usage: tye-mcp [--version | --help | --diagnose]"), out)
        for flag in ("--version", "--help", "--diagnose"):
            self.assertIn(flag, out)
        self.assertEqual(out.replace("\r\n", "\n"), m.USAGE)
        for args in (["--bogus"], ["--version", "x"], ["-v"], ["--diagnose", "--help"]):
            p = run_cli(args)
            self.assertEqual(p.returncode, 2, args)
            self.assertEqual(p.stdout, b"", args)
            self.assertTrue(p.stderr.decode("ascii").startswith("usage: tye-mcp"), args)
            self.assertNotIn(b" ready (", p.stderr)

    def test_G1_CLI_02_diagnose(self):
        m = mod()
        fake = fake_tye.FakeTye()
        self.addCleanup(fake.stop)
        home = common.fresh_dir("home-" + THAI, create=True)
        out = os.path.join(home, "Documents", "tye-" + THAI)
        state = os.path.join(home, "state")
        key = common.write_key_file()
        # a real build history first (in this process): a file, the manifest and the state files
        m_, cfg, b = builder(fake.url, {"TYE_OUTPUT_DIR": out, "TYE_STATE_DIR": state})
        fake.push(fake_tye.F200(), fake_tye.F422())
        self.assertFalse(run(m, b, where="cli02").is_error)
        time.sleep(cfg.s(m.GAP_S))
        self.assertTrue(run(m, b, where="cli02").is_error)
        before = snapshot(out, state)
        self.assertIn(os.path.join(state, "longrun.json"), before)
        env = {"USERPROFILE": home, "HOME": home, "TYE_OUTPUT_DIR": out, "TYE_STATE_DIR": state,
               "TYE_API_KEY_FILE": key, "TYE_PROXY": "http://u%40x:secret@proxy.example:8080", "TYE_HOST": "generic"}
        if os.name == "posix":
            os.chmod(key, 0o600)            # a private key file, as the docs ask
        p = run_cli(["--diagnose"], env, name="g1-cli-02")
        self.assertEqual(p.returncode, 0, p.stderr[-400:])
        err = p.stderr
        if os.name == "posix" and os.stat(key).st_mode & 0o077:
            # drvfs: no POSIX modes (chmod has no effect on WSL's D: mount), so the key-file permission
            # warning of read_key is expected here and is the only stderr line allowed. Found by the
            # first WSL run of the 0.2.0 suite (G1.5).
            err = b"".join(x for x in err.splitlines(True)
                           if not x.startswith(b"tye-mcp: key file is readable by other users; run chmod 600 "))
        self.assertEqual(err, b"")
        self.assertTrue(all(c < 128 for c in p.stdout))
        text = p.stdout.decode("ascii").replace("\r\n", "\n")
        self.assertNotIn("gx_", text)
        self.assertNotIn(common.FAKE_KEY, text)
        self.assertNotIn("secret", text)
        self.assertNotIn("u%40x", text)
        esc = json.dumps(THAI)[1:-1]
        self.assertNotIn(home.replace(THAI, esc), text)                 # the home folder is shown as ~
        self.assertIn(esc, text)                                        # non-ASCII written as \uXXXX
        lines = text.splitlines()
        self.assertEqual(lines[0], "tye-mcp %s, guide %s" % (m.SERVER_VERSION, m.GUIDE_VERSION))
        self.assertTrue(lines[1].startswith("python %d.%d." % sys.version_info[:2]))
        self.assertTrue(lines[2].startswith("os ") and lines[2].endswith("; host generic"), lines[2])
        self.assertTrue(lines[3].startswith("key: file ") and lines[3].endswith(" (readable, format ok)"), lines[3])
        sep = os.sep
        self.assertIn("output ~%sDocuments%stye-%s (exists yes, writable yes)" % (sep, sep, esc), lines)
        self.assertIn("state ~%sstate (files: limits.json, ledger.json, longrun.json, state.lock, build.lock)" % sep,
                      lines)
        self.assertIn("limits: file", lines)
        self.assertIn("sent in 24 h: 2, failed 1; failed in a row at ty\\e: 1", lines)
        self.assertIn("proxy http://proxy.example:8080 (setting)", lines)
        self.assertIn("ca file none", lines)
        self.assertTrue([x for x in lines if " (default verify file " in x])
        self.assertIn("last builds: 1", lines)
        self.assertRegex(lines[-1], r"^  \d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}([+-]\d{2}:\d{2}|Z)? ok \d+ bytes$")
        self.assertEqual(snapshot(out, state), before)                  # nothing written, nothing touched
        self.assertEqual(fake.count, 2)                                 # and nothing sent
        # no key, and a key in the environment: the source only
        p = run_cli(["--diagnose"], {"USERPROFILE": home, "HOME": home, "TYE_OUTPUT_DIR": out,
                                     "TYE_STATE_DIR": state}, name="g1-cli-02-nokey")
        self.assertIn("\nkey: none\n", p.stdout.decode("ascii").replace("\r\n", "\n"))
        p = run_cli(["--diagnose"], {"USERPROFILE": home, "HOME": home, "TYE_OUTPUT_DIR": out,
                                     "TYE_STATE_DIR": state, "TYE_API_KEY": common.FAKE_KEY}, name="g1-cli-02-env")
        self.assertIn("\nkey: env (format ok)\n", p.stdout.decode("ascii").replace("\r\n", "\n"))
        self.assertNotIn(b"gx_", p.stdout)
        self.assertEqual(snapshot(out, state), before)
        # a key where a path belongs: the report (and the ready line) show [key], never the key
        k2 = "gx_TEST_ONLY_" + "4242abcd"
        kf = os.path.join(home, "kf", "api_key")
        os.makedirs(os.path.dirname(kf))
        with open(kf, "w", encoding="ascii") as f:
            f.write(k2 + "\n")
        if os.name == "posix":
            os.chmod(kf, 0o600)
        kf2 = os.path.join(home, k2, "api_key")                           # a folder named like a key
        os.makedirs(os.path.dirname(kf2))
        shutil.copyfile(kf, kf2)
        if os.name == "posix":
            os.chmod(kf2, 0o600)
        ref = "%TYE_API_KEY%" if os.name == "nt" else "$TYE_API_KEY"
        # a state setting that holds a key is ignored: the default state folder is under this home
        base = {"USERPROFILE": home, "HOME": home, "TYE_OUTPUT_DIR": out, "TYE_STATE_DIR": state,
                "LOCALAPPDATA": os.path.join(home, "lad"), "XDG_STATE_HOME": os.path.join(home, "xdg")}
        ignored = "(TYE_STATE_DIR ignored: it holds a ty\\e API key)"
        for case, extra, want in (
                ("the key in TYE_API_KEY_FILE", {"TYE_API_KEY_FILE": k2},
                 "\nkey: file [key] (the setting holds a key, not a path)\n"),
                ("a key-shaped folder in the key file path", {"TYE_API_KEY_FILE": kf2}, "\nkey: file ~%s[key]%sapi_key "
                 "(readable, format ok)\n" % (os.sep, os.sep)),
                ("the key in a folder path", {"TYE_API_KEY": k2, "TYE_STATE_DIR": os.path.join(home, k2)}, ignored),
                ("the key variable in a folder path", {"TYE_API_KEY": k2, "TYE_OUTPUT_DIR": os.path.join(home, ref)},
                 "\noutput (The output folder setting holds a ty\\e API key; set it to a folder path. "),
                ("a key file, its key in a folder path", {"TYE_API_KEY_FILE": kf, "TYE_STATE_DIR": os.path.join(home, k2)},
                 ignored)):
            env = dict(base, **extra)
            p = run_cli(["--diagnose"], env, name="g1-cli-02 " + case)
            self.assertEqual(p.returncode, 0, case)
            self.assertNotIn(b"gx_", p.stdout + p.stderr, case)
            self.assertIn(want, p.stdout.decode("ascii").replace("\r\n", "\n"), case)
            self.assertNotIn("gx_", m.ready_line(m.Config(env), env), case)
        self.assertEqual(snapshot(out, state), before)
        self.assertEqual(sorted(os.listdir(home)), sorted(["Documents", "state", "kf", k2]))   # nothing new

    def test_G1_CFG_12_key_in_a_folder_setting(self):
        """A key that a folder setting picked up (the key itself, or %TYE_API_KEY% / $TYE_API_KEY) never
        reaches a tool result, which the AI app shows and sends to its model provider, and no folder is
        named after it: in TYE_OUTPUT_DIR every tool refuses with CONFIG_INVALID; TYE_STATE_DIR is
        ignored, as a relative one is."""
        m = mod()
        fake = fake_tye.FakeTye()
        self.addCleanup(fake.stop)
        home = common.fresh_dir("home-cfg12", create=True)
        k2 = "gx_TEST_ONLY_" + "cfg12abcd"
        ref = "%TYE_API_KEY%" if os.name == "nt" else "$TYE_API_KEY"
        mydir = "%MYDIR%" if os.name == "nt" else "$MYDIR"                    # MYDIR: a folder named after the key
        base = {"USERPROFILE": home, "HOME": home, "LOCALAPPDATA": os.path.join(home, "lad"),
                "XDG_STATE_HOME": os.path.join(home, "xdg"), "TYE_API_KEY": k2,
                "TYE_OUTPUT_DIR": os.path.join(home, "out"), "TYE_STATE_DIR": os.path.join(home, "state")}
        default_state = m.resolve_state_dir(dict(base, TYE_STATE_DIR=""))
        self.assertTrue(default_state.startswith(home), default_state)
        refusal = ("[CONFIG_INVALID] The output folder setting holds a ty\\e API key; set it to a folder path. To "
                   "change the folder, set TYE_OUTPUT_DIR in this server's configuration and restart the app.")
        kf = os.path.join(home, "kf", "api_key")                         # the key in a key file instead
        os.makedirs(os.path.dirname(kf))
        with open(kf, "w", encoding="ascii") as f:
            f.write(k2 + "\n")
        if os.name == "posix":
            os.chmod(kf, 0o600)
        by_file = {"TYE_API_KEY": None, "TYE_API_KEY_FILE": kf}
        for case, extra in (("the key in TYE_OUTPUT_DIR", {"TYE_OUTPUT_DIR": os.path.join(home, k2)}),
                            ("the key variable in TYE_OUTPUT_DIR", {"TYE_OUTPUT_DIR": os.path.join(home, ref)}),
                            ("${TYE_API_KEY} in TYE_OUTPUT_DIR", {"TYE_OUTPUT_DIR": os.path.join(home, "${TYE_API_KEY}")}),
                            ("the key file's key in TYE_OUTPUT_DIR", dict(by_file, TYE_OUTPUT_DIR=os.path.join(home, k2))),
                            ("the key variable, not set, in TYE_OUTPUT_DIR",
                             dict(by_file, TYE_OUTPUT_DIR=os.path.join(home, "${TYE_API_KEY}"))),
                            ("the key file's key in TYE_STATE_DIR", dict(by_file, TYE_STATE_DIR=os.path.join(home, k2))),
                            ("the key in TYE_STATE_DIR", {"TYE_STATE_DIR": os.path.join(home, k2)}),
                            ("the key variable in TYE_STATE_DIR", {"TYE_STATE_DIR": os.path.join(home, ref)}),
                            ("the key with spaces around it, in TYE_OUTPUT_DIR",
                             {"TYE_API_KEY": " \t%s \t" % k2, "TYE_OUTPUT_DIR": os.path.join(home, k2)}),
                            ("a variable that holds the key's folder, in TYE_OUTPUT_DIR",
                             {"MYDIR": os.path.join(home, k2), "TYE_OUTPUT_DIR": mydir}),
                            ("a variable that holds the key's folder, in TYE_STATE_DIR",
                             {"MYDIR": os.path.join(home, k2), "TYE_STATE_DIR": mydir})):
            m_, cfg, b = builder(fake.url, dict(base, **extra))
            n0 = fake.count
            if "STATE" in case:
                fake.push(fake_tye.F200())
            built = run(m, b, where="cfg12 " + case)
            listed = m.tool_list_builds(cfg, {})
            for res in (built, listed):
                blob = json.dumps(res.to_result())
                self.assertNotIn("gx_", blob, case)
                self.assertNotIn("TEST_ONLY", blob, case)
            self.assertNotIn("gx_", m.ready_line(cfg, cfg.env), case)
            if "OUTPUT" in case:
                self.assertEqual((built.text, listed.text), (refusal, refusal), case)
                self.assertEqual(fake.count, n0, case)                 # nothing sent
            else:
                self.assertFalse(built.is_error, (case, built.text))
                self.assertEqual(cfg.state_dir, default_state, case)
                self.assertIn("(TYE_STATE_DIR ignored: it holds a ty\\e API key)", m.state_notes(cfg.env))
                time.sleep(cfg.s(m.GAP_S))
        names = [n for _, dirs, files in os.walk(home) for n in dirs + files]
        self.assertFalse([n for n in names if "gx_" in n or "TYE_API_KEY" in n], names)   # no folder after the key
        # a variable name in another case is another variable, except on Windows (RV3-CFG-4)
        for raw in ("${tye_api_key}", "$Tye_Api_Key", "%tye_api_key%"):
            p = os.path.join(home, raw)
            self.assertEqual(m.holds_key(p, p, base), os.name == "nt", raw)
        # quotes around the key are not part of it (RV3-CFG-5), and a key-shaped token in a setting that is
        # broken in another common way counts too (RV4-CFG-1): two pairs of quotes, one quote, a JSON tail,
        # "Bearer <key>", "TYE_API_KEY=<key>", an export or a JSON line. Such a key fails with KEY_FORMAT
        # before the folder check, so this is checked on the settings themselves
        p = os.path.join(home, "x", k2)
        for q in ("\"%s\"", "'%s'", " \"%s\" ", "\"'%s'\"", "\"%s", "%s\",", "Bearer %s", "TYE_API_KEY=%s",
                  "export TYE_API_KEY=%s", "{\"TYE_API_KEY\": \"%s\"}"):
            self.assertTrue(m.holds_key(p, p, dict(base, TYE_API_KEY=q % k2)), q)
            self.assertIsNone(m.Config(dict(base, TYE_API_KEY=q % k2, TYE_OUTPUT_DIR=p)).output_dir, q)
            self.assertEqual(m.Config(dict(base, TYE_API_KEY=q % k2, TYE_STATE_DIR=p)).state_dir, default_state, q)
            with open(kf, "w", encoding="ascii") as f:
                f.write(q % k2 + "\n")
            by_kf = dict(base, TYE_API_KEY="", TYE_API_KEY_FILE=kf)
            self.assertTrue(m.holds_key(p, p, by_kf), q)
            self.assertIsNone(m.Config(dict(by_kf, TYE_OUTPUT_DIR=p)).output_dir, q)
            self.assertEqual(m.Config(dict(by_kf, TYE_STATE_DIR=p)).state_dir, default_state, q)
        # the key pasted as the TYE_API_KEY_FILE value instead of a path: alone, in quotes, in two pairs of quotes,
        # or next to another TYE_API_KEY (RV5-CFG-1). No key file can be read, so builds stop first; the list tool
        # still must not name a folder that holds the key
        other = "gx_TEST_ONLY_" + "otherkey12"
        for kfv, kv in ((k2, ""), ("\"%s\"" % k2, ""), ("'\"%s\"'" % k2, ""), (k2, other)):
            env = dict(base, TYE_API_KEY=kv, TYE_API_KEY_FILE=kfv)
            self.assertTrue(m.holds_key(p, p, env), kfv)
            cfg = m.Config(dict(env, TYE_OUTPUT_DIR=p))
            listed = m.tool_list_builds(cfg, {})
            self.assertEqual((cfg.output_dir, listed.text), (None, refusal), kfv)
            self.assertNotIn("gx_", json.dumps(listed.to_result()), kfv)
            self.assertEqual(m.Config(dict(env, TYE_STATE_DIR=p)).state_dir, default_state, kfv)
        # ... also with text around it (RV6-CFG-1): every gx_ token of a TYE_API_KEY_FILE value with no / or \ counts.
        # TYE_API_KEY unset: the build stops with KEY_FORMAT, nothing is sent, the output folder that holds the key
        # is refused, the state folder setting is ignored, and no key reaches a tool result. Every token counts, not
        # only the first or the last: another key before or after the key (RV7-SAFE-2), the key between two other
        # keys, and the key after two other keys (RV8-TEST-2)
        other2 = "gx_TEST_ONLY_" + "otherkey34"
        for label, kfv in (("Bearer", "Bearer %s" % k2), ("TYE_API_KEY=", "TYE_API_KEY=%s" % k2),
                           ("another key first", "%s %s" % (other, k2)), ("another key last", "%s %s" % (k2, other)),
                           ("the key between two other keys", "%s %s %s" % (other, k2, other2)),
                           ("two other keys first", "%s %s %s" % (other, other2, k2))):
            for setting in ("TYE_OUTPUT_DIR", "TYE_STATE_DIR"):
                case = "%s with %s" % (label, setting)
                m_, cfg, b = builder(fake.url, dict(base, TYE_API_KEY=None, TYE_API_KEY_FILE=kfv, **{setting: p}))
                self.assertNotIn("TYE_API_KEY", cfg.env, case)
                n0 = fake.count
                built, listed = run(m, b, where="cfg12 " + case), m.tool_list_builds(cfg, {})
                for res in (built, listed):
                    self.assertNotIn("gx_", json.dumps(res.to_result()), case)
                    self.assertNotIn("TEST_ONLY", json.dumps(res.to_result()), case)
                self.assertEqual(code_of(built.text), "KEY_FORMAT", (case, built.text))
                self.assertEqual(fake.count, n0, case)                             # nothing sent
                self.assertNotIn("gx_", m.ready_line(cfg, cfg.env), case)
                if setting == "TYE_OUTPUT_DIR":
                    self.assertEqual((cfg.output_dir, listed.text), (None, refusal), case)
                else:
                    self.assertFalse(listed.is_error, (case, listed.text))
                    self.assertEqual(cfg.state_dir, default_state, case)
                    self.assertIn("(TYE_STATE_DIR ignored: it holds a ty\\e API key)", m.state_notes(cfg.env))
        for kfv in ("%s\"," % k2, "\"%s" % k2, "%s;" % k2, "\"\"\"%s\"\"\"" % k2):   # a JSON tail, one quote, ...
            env = dict(base, TYE_API_KEY="", TYE_API_KEY_FILE=kfv)
            self.assertTrue(m.holds_key(p, p, env), kfv)
            self.assertIsNone(m.Config(dict(env, TYE_OUTPUT_DIR=p)).output_dir, kfv)
            self.assertEqual(m.Config(dict(env, TYE_STATE_DIR=p)).state_dir, default_state, kfv)
        names = [n for _, dirs, files in os.walk(home) for n in dirs + files]
        self.assertFalse([n for n in names if "gx_" in n], names)
        # a key-shaped TYE_API_KEY_FILE value that is another key, or a key file path with a key-shaped folder in
        # it (either separator, on every system), is not the key of that folder (NEW-6)
        for kfv in (other, os.path.join(home, k2, "api_key"), "keys/%s/api_key" % k2, "keys\\%s\\api_key" % k2):
            self.assertFalse(m.holds_key(p, p, dict(base, TYE_API_KEY="", TYE_API_KEY_FILE=kfv)), kfv)
        # both values are searched for a gx_ token: "Bearer <key>" in TYE_API_KEY counts also when a key file with
        # another key is set
        with open(kf, "w", encoding="ascii") as f:
            f.write(other + "\n")
        self.assertTrue(m.holds_key(p, p, dict(base, TYE_API_KEY="Bearer %s" % k2, TYE_API_KEY_FILE=kf)))
        # a key file that is not a regular file is not read at startup: a fifo, or on Windows a named pipe that
        # no one writes to, would stop initialize (RV3-REG-1, RV4-REG-1)
        if os.name == "posix":
            fifo = os.path.join(home, "kf", "fifo")
            try:
                os.mkfifo(fifo, 0o600)
            except OSError:                                         # a drive without fifos (a Windows drive in WSL)
                fifo = os.path.join(tempfile.mkdtemp(prefix="tye-cfg12-"), "fifo")
                self.addCleanup(shutil.rmtree, os.path.dirname(fifo), True)
                os.mkfifo(fifo, 0o600)
        else:
            import _winapi
            fifo = "\\\\.\\pipe\\tye-" + os.path.basename(home)            # unique: home ends in a random part
            pipe = _winapi.CreateNamedPipe(fifo, _winapi.PIPE_ACCESS_DUPLEX, _winapi.PIPE_WAIT, 1, 65536, 65536, 0,
                                           _winapi.NULL)
            self.addCleanup(_winapi.CloseHandle, pipe)
        s = ServerProcess(fake.url, key=None, name="g1-cfg12-fifo",
                          env_extra={"TYE_API_KEY_FILE": fifo, "TYE_STATE_DIR": os.path.join(home, "fifo-state")})
        self.addCleanup(s.stop)
        self.assertEqual(s.init()["result"]["serverInfo"]["version"], "0.2.0")

    def test_G1_CFG_12_only_the_key_counts(self):
        """Only the configured key (or a reference to TYE_API_KEY) makes a folder setting refused or ignored,
        and the default folders are never checked: a folder name shaped like a key that is not the key works,
        also as the home folder with the default output and state folders, and so does a home folder that holds
        the key itself; a key value that does not look like a key is still found, also in quotes, and the ready
        line shows it as [key]; a value under 8 characters is not looked for or shown as [key], one of 8 is.
        stderr keeps showing key-shaped text as [key]."""
        m = mod()
        fake = fake_tye.FakeTye()
        self.addCleanup(fake.stop)
        refusal = ("[CONFIG_INVALID] The output folder setting holds a ty\\e API key; set it to a folder path. To "
                   "change the folder, set TYE_OUTPUT_DIR in this server's configuration and restart the app.")
        # 1. key-shaped folder names; the key is the fake key
        home = common.fresh_dir("home-cfg12b", create=True)
        out, state = os.path.join(home, "gx_TEST_ONLY_parts"), os.path.join(home, "gx_TEST_ONLY_state")
        m_, cfg, b = builder(fake.url, {"TYE_OUTPUT_DIR": out, "TYE_STATE_DIR": state, "HOME": home,
                                        "USERPROFILE": home})
        self.assertEqual((cfg.output_dir, cfg.output_error, cfg.state_dir), (out, None, state))
        self.assertEqual(m.state_notes(cfg.env), [])
        fake.push(fake_tye.F200())
        res = run(m, b, where="cfg12 key-shaped names")
        self.assertFalse(res.is_error, res.text)
        self.assertEqual(len(common.step_files(out)), 1)
        self.assertTrue(os.path.isfile(os.path.join(state, "limits.json")))
        listed = m.tool_list_builds(cfg, {})
        self.assertFalse(listed.is_error, listed.text)
        self.assertIn(out, listed.text)
        line_ = m.ready_line(cfg, cfg.env)
        self.assertNotIn("gx_", line_)
        self.assertIn(", output ~%s[key], state ~%s[key], " % (os.sep, os.sep), line_)
        # 2. a home folder shaped like a key, default output and state folders (Windows: the Documents known
        #    folder is injected, so nothing is written outside the test folder)
        home = common.fresh_dir("gx_TEST_ONLY_home", create=True)
        os.makedirs(os.path.join(home, "Documents"))
        m_, cfg, b = builder(fake.url, {"TYE_OUTPUT_DIR": None, "TYE_STATE_DIR": None, "HOME": home,
                                        "USERPROFILE": home, "LOCALAPPDATA": os.path.join(home, "lad"),
                                        "XDG_STATE_HOME": os.path.join(home, "xdg")},
                             {"known_folder": lambda: os.path.join(home, "Documents")})
        self.assertEqual((cfg.output_dir, cfg.output_error), (os.path.join(home, "Documents", "tye-parts"), None))
        self.assertTrue(cfg.state_dir.startswith(home + os.sep), cfg.state_dir)
        self.assertEqual(m.state_notes(cfg.env), [])
        fake.push(fake_tye.F200())
        res = run(m, b, where="cfg12 key-shaped home")
        self.assertFalse(res.is_error, res.text)
        self.assertEqual(len(common.step_files(cfg.output_dir)), 1)
        self.assertTrue(os.path.isfile(os.path.join(cfg.state_dir, "limits.json")))
        self.assertFalse(m.tool_list_builds(cfg, {}).is_error)
        line_ = m.ready_line(cfg, cfg.env)
        self.assertNotIn("gx_", line_)
        self.assertIn(", output ~{0}Documents{0}tye-parts, state ~{0}".format(os.sep), line_)
        # 2b. the home folder holds the configured key itself: the default folders are still not checked, so the
        #     default output folder works (RV4-NOTES-1). The home comes from the environment (HOME, USERPROFILE;
        #     on Windows the known-folder and registry lookups are turned off, so USERPROFILE\Documents is used)
        k3 = "gx_TEST_ONLY_" + "homekey77"
        home = common.fresh_dir(k3, create=True)
        os.makedirs(os.path.join(home, "Documents"))
        m_, cfg, b = builder(fake.url, {"TYE_API_KEY": k3, "TYE_OUTPUT_DIR": None, "TYE_STATE_DIR": None,
                                        "HOME": home, "USERPROFILE": home, "LOCALAPPDATA": os.path.join(home, "lad"),
                                        "XDG_STATE_HOME": os.path.join(home, "xdg")},
                             {"known_folder": lambda: None, "registry_personal": lambda: None})
        self.assertIn(k3, home)
        self.assertEqual((cfg.output_dir, cfg.output_error), (os.path.join(home, "Documents", "tye-parts"), None))
        self.assertTrue(cfg.state_dir.startswith(home + os.sep), cfg.state_dir)
        self.assertEqual(m.state_notes(cfg.env), [])
        fake.push(fake_tye.F200())
        res = run(m, b, where="cfg12 home holds the key")
        self.assertFalse(res.is_error, res.text)
        self.assertEqual(len(common.step_files(cfg.output_dir)), 1)
        self.assertTrue(os.path.isfile(os.path.join(cfg.state_dir, "limits.json")))
        self.assertFalse(m.tool_list_builds(cfg, {}).is_error)
        # 3. a key value that does not look like a key (KEY_FORMAT) is still found in a folder setting
        home = common.fresh_dir("home-cfg12c", create=True)
        odd = "TEST_ONLY_" + "notakey9"
        for case, extra in (("TYE_OUTPUT_DIR", {"TYE_OUTPUT_DIR": os.path.join(home, "x", odd)}),
                            ("TYE_STATE_DIR", {"TYE_STATE_DIR": os.path.join(home, odd)})):
            m_, cfg, b = builder(fake.url, dict(extra, TYE_API_KEY=odd))
            n0 = fake.count
            built, listed = run(m, b, where="cfg12 odd key " + case), m.tool_list_builds(cfg, {})
            for res in (built, listed):
                self.assertNotIn(odd, json.dumps(res.to_result()), case)
            self.assertEqual(code_of(built.text), "KEY_FORMAT", (case, built.text))
            if case == "TYE_OUTPUT_DIR":
                self.assertEqual(listed.text, refusal)
            else:
                self.assertFalse(listed.is_error, listed.text)
                self.assertNotIn(odd, cfg.state_dir)
                self.assertIn("(TYE_STATE_DIR ignored: it holds a ty\\e API key)", m.state_notes(cfg.env))
            self.assertEqual(fake.count, n0, case)
        # such a value in quotes too: the quotes are not part of it (RV3-CFG-5; it has no gx_ token to find)
        p = os.path.join(home, "x", odd)
        self.assertTrue(m.holds_key(p, p, {"TYE_API_KEY": " '%s' " % odd}))
        # the ready line shows such a value as [key] wherever it is, here in TYE_BASE_URL (RV5-MUT-1)
        env = {"TYE_API_KEY": odd, "TYE_BASE_URL": fake.url + "/" + odd, "HOME": home, "USERPROFILE": home,
               "LOCALAPPDATA": os.path.join(home, "lad"), "XDG_STATE_HOME": os.path.join(home, "xdg"),
               "TYE_OUTPUT_DIR": os.path.join(home, "out"), "TYE_STATE_DIR": os.path.join(home, "state")}
        line_ = m.ready_line(m.Config(env), env)
        self.assertNotIn(odd, line_)
        self.assertIn(", base %s/[key], key: env, " % fake.url, line_)
        # a value under 8 characters is not looked for, nor shown as [key]
        short = os.path.join(home, "abc1234")
        m_, cfg, b = builder(fake.url, {"TYE_API_KEY": "abc1234", "TYE_OUTPUT_DIR": short, "TYE_STATE_DIR": short})
        self.assertEqual((cfg.output_dir, cfg.output_error, cfg.state_dir), (short, None, short))
        env7 = dict(env, TYE_API_KEY="abc1234", TYE_BASE_URL=fake.url + "/abc1234")
        self.assertIn(", base %s/abc1234, key: env, " % fake.url, m.ready_line(m.Config(env7), env7))
        # ... and a value of exactly 8 characters is (RV5-MUT-1), and the ready line shows it as [key] (RV6-MUT-1)
        eight = os.path.join(home, "abcd1234")
        env8 = dict(env, TYE_API_KEY="abcd1234", TYE_BASE_URL=fake.url)
        self.assertTrue(m.holds_key(eight, eight, env8))
        self.assertIsNone(m.Config(dict(env8, TYE_OUTPUT_DIR=eight)).output_dir)
        self.assertNotEqual(m.Config(dict(env8, TYE_STATE_DIR=eight)).state_dir, eight)
        env8 = dict(env8, TYE_BASE_URL=fake.url + "/abcd1234")
        line_ = m.ready_line(m.Config(env8), env8)
        self.assertNotIn("abcd1234", line_)
        self.assertIn(", base %s/[key], key: env, " % fake.url, line_)
        # ... also with blanks around the value: they are not part of it (RV7-SAFE-2)
        env8 = dict(env8, TYE_API_KEY=" \tabcd1234 ")
        self.assertNotIn("abcd1234", m.ready_line(m.Config(env8), env8))
        names = [n for _, dirs, files in os.walk(home) for n in dirs + files]
        self.assertFalse([n for n in names if odd in n], names)

    def test_G1_CLI_03_console_script_from_the_wheel(self):
        work = common.fresh_dir("cli03", create=True)
        dist = os.path.join(work, "dist")
        p = subprocess.run([sys.executable, "-I", os.path.join(common.PKG, "tools", "build_dist.py"), "--src",
                            common.PKG, "--out", dist, "--draft"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           cwd=work, timeout=300)
        self.assertEqual(p.returncode, 0, p.stdout.decode("utf-8", "replace")[-1500:])
        whl = [f for f in os.listdir(dist) if f.endswith(".whl")]
        self.assertEqual(len(whl), 1, whl)
        target = os.path.join(work, "unpacked")
        with zipfile.ZipFile(os.path.join(dist, whl[0])) as z:
            ep = [n for n in z.namelist() if n.endswith(".dist-info/entry_points.txt")]
            self.assertEqual(len(ep), 1)
            entry = z.read(ep[0]).decode("ascii")
            for n in z.namelist():
                if not n.endswith("/"):
                    dst = os.path.join(target, *n.split("/"))
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    with open(dst, "wb") as f:
                        f.write(z.read(n))
        hit = re.search(r"^\[console_scripts\]\s*\ntye-mcp = ([\w.]+):(\w+)\s*$", entry, re.M)
        self.assertIsNotNone(hit, entry)
        module, func = hit.groups()
        self.assertEqual((module, func), ("tye_mcp.tye_mcp_server", "cli"))
        stub = os.path.join(work, "tye-mcp-script.py")               # what an installer writes
        with open(stub, "w", encoding="utf-8", newline="\n") as f:
            f.write("import re\nimport sys\nsys.path.insert(0, %r)\nfrom %s import %s\n"
                    "if __name__ == '__main__':\n"
                    "    sys.argv[0] = re.sub(r'(-script\\.pyw|\\.exe)?$', '', sys.argv[0])\n"
                    "    sys.exit(%s())\n" % (target, module, func, func))
        p = run_cli(["--version"], server=stub, name="g1-cli-03-version")
        self.assertEqual((p.returncode, p.stdout.decode("ascii").splitlines()), (0, ["tye-mcp 0.2.0"]))
        s = ServerProcess("http://127.0.0.1:%d" % closed_port(), argv=[sys.executable, "-I", common.GUARDED, stub],
                          name="g1-cli-03")
        self.addCleanup(s.stop)
        r = s.init()
        self.assertEqual(r["result"]["serverInfo"]["version"], "0.2.0")
        tools = s.request("tools/list", {})["result"]["tools"]
        self.assertEqual(len(tools), 4)
        t = time.monotonic()
        s.close_stdin()                                                # stdin closed after initialize
        code = s.wait_exit(2)
        self.assertIsNotNone(code, "the console script did not exit within 2 s")
        self.assertEqual(code, 0)
        self.assertLess(time.monotonic() - t, common.wait_s(2.0))
        self.assertIn(" ready (", s.stderr_text())
        # python -m tye_mcp (public API): the package's __main__.py from the same unpacked wheel
        stub_m = os.path.join(work, "python-m.py")
        with open(stub_m, "w", encoding="utf-8", newline="\n") as f:
            f.write("import runpy\nimport sys\nsys.path.insert(0, %r)\n"
                    "runpy.run_module('tye_mcp', run_name='__main__', alter_sys=True)\n" % target)
        p = run_cli(["--version"], server=stub_m, name="g1-cli-03-m-version")
        self.assertEqual((p.returncode, p.stdout.decode("ascii").splitlines(), p.stderr), (0, ["tye-mcp 0.2.0"], b""))
        p = run_cli(["--diagnose"], {"HOME": work, "USERPROFILE": work, "TYE_STATE_DIR": os.path.join(work, "state"),
                                     "TYE_OUTPUT_DIR": os.path.join(work, "out")}, server=stub_m,
                    name="g1-cli-03-m-diagnose")
        self.assertEqual(p.returncode, 0, p.stderr[-400:])
        self.assertTrue(all(c < 128 for c in p.stdout))
        text = p.stdout.decode("ascii").replace("\r\n", "\n")
        self.assertTrue(text.startswith("tye-mcp 0.2.0, guide "), text[:200])
        self.assertIn("\nstate ~%sstate (files: none)\n" % os.sep, text)
        self.assertEqual(os.listdir(work).count("state"), 0)                 # --diagnose wrote nothing


# ---------------------------------------------------------------------------------------------
# G1_CFG_11 and S26: the ready line
# ---------------------------------------------------------------------------------------------

READY_RE = re.compile(r"^tye-mcp 0\.2\.0 ready \(python \d+\.\d+\.\d+, host (mcpb|claude-plugin|gemini-extension|generic), "
                      r"base \S+, key: [^,]+, output .+, state .+, proxy (off|invalid|\S+ \([a-z ]+\)), "
                      r"tls: [^,]+, (limits: memory \([^)]+\), )?build budget \d+ s\)$")


class TestReadyLine(unittest.TestCase):
    def test_G1_CFG_11_non_ascii_home_and_proxy(self):
        m = mod()
        home = os.path.join(common.TMP_ROOT, "home-" + THAI)
        env = {"USERPROFILE": home, "HOME": home, "TYE_OUTPUT_DIR": os.path.join(home, "Documents", "tye-parts"),
               "TYE_STATE_DIR": os.path.join(home, "state"), "TYE_BASE_URL": "http://127.0.0.1:9",
               "TYE_PROXY": "http://u%40x:p%3Ass@proxy.example:8080", "TYE_API_KEY": common.FAKE_KEY}
        line_ = m.ready_line(m.Config(env), env)
        self.assertRegex(line_, READY_RE)
        self.assertNotIn(THAI, line_)
        self.assertNotIn(home, line_)
        self.assertIn(", output ~%sDocuments%stye-parts, state ~%sstate, " % (os.sep, os.sep, os.sep), line_)
        self.assertIn(", proxy http://proxy.example:8080 (setting), ", line_)
        for bad in ("u%40x", "p%3Ass", "u@x", "gx_"):
            self.assertNotIn(bad, line_)
        self.assertTrue(line_.isascii())
        # tilde(): the whole home folder only, case-insensitive on Windows, never a bare drive
        self.assertEqual(m.tilde("C:\\Users\\u\\x, C:\\Users\\user\\y", "C:\\Users\\u", "Windows"),
                         "~\\x, C:\\Users\\user\\y")
        self.assertEqual(m.tilde("c:\\users\\user\\x", "C:\\Users\\USER\\", "Windows"), "~\\x")
        self.assertEqual(m.tilde("/home/user/x (/home/user)", "/home/user", "Linux"), "~/x (~)")
        self.assertEqual(m.tilde("/home/USER/x", "/home/user", "Linux"), "/home/USER/x")
        self.assertEqual(m.tilde("C:\\x", "C:\\", "Windows"), "C:\\x")
        self.assertEqual(m.tilde("/x", "", "Linux"), "/x")

    def test_G1_CFG_11_stderr_lines_show_the_home_as_tilde(self):
        """The key-file mode warning (POSIX) and the default-folder line next to the ready line."""
        m = mod()
        home = common.fresh_dir("home-" + THAI, create=True)
        kf = os.path.join(home, ".tye", "api_key")
        os.makedirs(os.path.dirname(kf))
        with open(kf, "w", encoding="ascii") as f:
            f.write("gx_TEST_ONLY_" + "cfg11abc\n")
        if os.name == "posix":
            os.chmod(kf, 0o644)                       # readable by others: the warning (always on drvfs)
        cap, old = ErrCapture(), sys.stderr
        sys.stderr = cap
        try:
            key, err = m.read_key({"HOME": home, "USERPROFILE": home, "TYE_API_KEY_FILE": kf})
        finally:
            sys.stderr = old
        self.assertIsNone(err)
        if os.name == "posix":
            self.assertEqual(cap.text(), "tye-mcp: key file is readable by other users; run chmod 600 ~/.tye/api_key\n")
        else:
            self.assertEqual(cap.text(), "")
        # the server's own stderr, with the output folder left to the default under this home. On Windows
        # the default comes from the Documents known folder of the real account, which is not under this
        # home; so there the server runs from a copy whose known-folder lookup returns
        # %USERPROFILE%\Documents (the rest of the copy is the server under test), and the line must
        # show "~" on every system.
        argv, known = None, None
        if os.name == "nt":
            d = common.fresh_dir("cfg11-server", create=True)
            copy = os.path.join(d, "tye_mcp_server.py")
            with open(common.SERVER, encoding="ascii") as f:
                src = f.read()
            hook = "def _win_known_documents():\n"
            self.assertEqual(src.count(hook), 1)
            src = src.replace(hook, hook + '    return os.path.join(os.environ["USERPROFILE"], "Documents")\n\n\n'
                              "def _real_win_known_documents():\n")
            with open(copy, "w", encoding="ascii", newline="\n") as f:
                f.write(src)
            argv = [sys.executable, "-I", common.GUARDED, copy]
            known = lambda: os.path.join(home, "Documents")
        s = ServerProcess("http://127.0.0.1:%d" % closed_port(), key=None, name="g1-cfg-11-home", argv=argv,
                          env_extra={"HOME": home, "USERPROFILE": home, "TYE_HOST": "mcpb",
                                     "TYE_OUTPUT_DIR": "${user_config.output_dir}", "XDG_CONFIG_HOME": None})
        self.addCleanup(s.stop)
        s.init()
        deadline = time.monotonic() + common.wait_s(15)
        while s.t_ready is None and time.monotonic() < deadline:     # the line comes before the ready line
            time.sleep(0.02)
        err = s.stderr_text()
        self.assertIn("output folder not set in the extension settings; using ", err)
        default = m.resolve_output_dir({"HOME": home, "USERPROFILE": home}, known_folder=known)[0]
        self.assertTrue(default.startswith(home), default)
        self.assertTrue(m.tilde(default, home).startswith("~"), default)
        self.assertIn("; using %s\n" % m.tilde(default, home), err.replace("\r\n", "\n"))
        self.assertNotIn(home, err)

    def test_S26_order_is_fixed(self):
        m = mod()
        base = {"TYE_STATE_DIR": common.fresh_dir("state"), "TYE_OUTPUT_DIR": common.fresh_dir("out"),
                "TYE_BASE_URL": "http://127.0.0.1:9"}
        for extra in ({}, {"TYE_HOST": "mcpb"}, {"TYE_PROXY": "garbage"}, {"TYE_CA_FILE": "relative.pem"},
                      {"TYE_PROXY": "http://127.0.0.1:3128"}, {"TYE_OUTPUT_DIR": "relative"}):
            env = dict(base, **extra)
            line_ = m.ready_line(m.Config(env), env)
            self.assertRegex(line_, READY_RE)
            labels = ["(python ", ", host ", ", base ", ", key: ", ", output ", ", state ", ", proxy ", ", tls: ",
                      ", build budget "]
            pos = [line_.find(x) for x in labels]
            self.assertTrue(all(p > 0 for p in pos), (extra, line_))
            self.assertEqual(pos, sorted(pos), line_)
            self.assertNotIn("\n", line_)
        env = dict(base, TYE_PROXY="garbage")
        self.assertIn(", proxy invalid, ", m.ready_line(m.Config(env), env))
        env = dict(base, TYE_CA_FILE="relative.pem")
        self.assertIn(", tls: CA file invalid (", m.ready_line(m.Config(env), env))


# ---------------------------------------------------------------------------------------------
# S24 INSTRUCTIONS, S25 host timeouts, S18 (moved)
# ---------------------------------------------------------------------------------------------

def read_json(rel):
    with open(os.path.join(common.PKG, *rel.split("/")), encoding="utf-8") as f:
        return json.load(f)


class TestTexts(unittest.TestCase):
    def test_S24_instructions(self):
        m = mod()
        self.assertTrue(m.INSTRUCTIONS.endswith(" Error results start with a code in square brackets, for example "
                                                "[RATE_LIMITED]. Tool results are written in English."))
        self.assertTrue(m.INSTRUCTIONS.isascii())
        self.assertNotIn("language", m.INSTRUCTIONS.lower().replace("written in english", ""))

    def test_S25_host_timeouts(self):
        m = mod()
        self.assertEqual((m.BUILD_BUDGET_S, m.BUILD_BUDGET_MIN_S, m.BUILD_BUDGET_MAX_S), (55.0, 10.0, 120.0))
        self.assertEqual(m.build_budget("120")[0], 120.0)
        self.assertEqual(m.build_budget("150")[0], 120.0)
        for rel in ("plugins/tye-mcp/.mcp.json", "gemini-extension.json"):
            srv = read_json(rel)["mcpServers"]["tye"]
            self.assertEqual((srv["env"]["TYE_BUILD_TIMEOUT_S"], srv["timeout"]), ("120", 150000), rel)
        with open(os.path.join(common.HOST_EXAMPLES, "codex_config.toml"), encoding="ascii") as f:
            codex = f.read()
        self.assertIn('TYE_BUILD_TIMEOUT_S = "120"', codex)
        self.assertRegex(codex, r"(?m)^tool_timeout_sec = 150$")
        manifest = read_json("generated/mcpb-manifest.json")
        self.assertNotIn("TYE_BUILD_TIMEOUT_S", manifest["server"]["mcp_config"]["env"])     # the default, 55
        cursor = read_json("examples/hosts/cursor_mcp.json")["mcpServers"]["tye"]
        self.assertNotIn("TYE_BUILD_TIMEOUT_S", cursor.get("env", {}))

    @unittest.skip(S18_MOVED)
    def test_G1_CHK_01_numbers_written_as_text(self):
        pass

    @unittest.skip(S18_MOVED)
    def test_G1_CHK_02_sizes_that_look_like_inches(self):
        pass


# ---------------------------------------------------------------------------------------------
# G1_NET_12: a slow link (330 ms round trip, 2 Mbit/s)
# ---------------------------------------------------------------------------------------------

class Relay(object):
    """A loopback relay in front of the fake: each chunk leaves one_way_s after it arrived, at rate_bps."""

    def __init__(self, target_port, one_way_s=0.165, rate_bps=250000):
        self.ls = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.ls.bind(("127.0.0.1", 0))
        self.ls.listen(4)
        self.port = self.ls.getsockname()[1]
        self.target, self.delay, self.rate = target_port, one_way_s, rate_bps
        self.socks, self.conns = [], 0
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try:
                c, _ = self.ls.accept()
            except OSError:
                return
            self.conns += 1
            u = socket.create_connection(("127.0.0.1", self.target))
            self.socks += [c, u]
            for a, b in ((c, u), (u, c)):
                q = queue.Queue()
                threading.Thread(target=self._read, args=(a, q), daemon=True).start()
                threading.Thread(target=self._write, args=(b, q), daemon=True).start()

    def _read(self, s, q):
        while True:
            try:
                d = s.recv(16384)
            except OSError:
                d = b""
            q.put((time.monotonic(), d))
            if not d:
                return

    def _write(self, s, q):
        while True:
            t, d = q.get()
            wait = t + self.delay - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            if not d:
                try:
                    s.shutdown(socket.SHUT_WR)
                except OSError:
                    pass
                return
            for i in range(0, len(d), 4096):
                part = d[i:i + 4096]
                try:
                    s.sendall(part)
                except OSError:
                    return
                time.sleep(len(part) / float(self.rate))

    def stop(self):
        for s in [self.ls] + self.socks:
            try:
                s.close()
            except OSError:
                pass


class TestSlowLink(FakeCase):
    def test_G1_NET_12_slow_link_within_budget_with_sane_progress(self):
        m = mod()
        relay = Relay(self.fake.port)
        self.addCleanup(relay.stop)
        body = fake_tye.STEP_BODY + b"/* padding */\n" * 40000             # about 600 KB, a large real reply
        self.fake.push(fake_tye.Resp(200, {"Content-Type": "application/step", "X-Tye-Faces": "6"}, body))
        m_, cfg, b = builder("http://127.0.0.1:%d" % relay.port, {"TYE_MCP_TEST_TIMESCALE": None,
                                                                     "TYE_BUILD_TIMEOUT_S": None})
        self.assertEqual((cfg.scale, cfg.budget_s), (1.0, 55.0))
        progress = []
        call = m.Call(1, common.MODERN, progress_token="p", send_progress=lambda c, n: progress.append(
            (n, time.monotonic() - c.start)))
        t = time.monotonic()
        res = run(m, b, call=call, where="net12")
        took = time.monotonic() - t
        self.assertFalse(res.is_error, res.text)
        self.assertEqual(res.structured["bytes"], len(body))
        self.assertGreater(took, len(body) / 250000.0)                  # the cap was real
        self.assertLess(took, cfg.budget_s)
        self.assertEqual(relay.conns, 1)
        self.assertTrue(progress, "no progress notice in %.1f s" % took)
        values = [n for n, _ in progress]
        self.assertEqual(values, list(range(2, 2 + 5 * len(values), 5)))   # 2, 7, 12 ... seconds
        for n, at in progress:
            self.assertGreaterEqual(at, n - 0.05)
            self.assertLess(at, n + 1.5)


# ---------------------------------------------------------------------------------------------
# Scan (runs last in this module): codes on every error result seen so far
# ---------------------------------------------------------------------------------------------

class TestZZScan(unittest.TestCase):
    def test_G1_LIM_02_every_error_result_so_far_has_a_code(self):
        """run_tests.py repeats this over every server of the whole suite after the run."""
        found = captured_errors() + SEEN
        bad = [(w, t[:120]) for w, t in found if not CODE_RE.match(t)]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
