"""0.1.2 regression tests: FINAL.md 5.5 items (SEC-09, SEC-03, N-01..N-04, U-M9) and the conformance
mismatches M1..M14 (0.1.2 conformance review). Offline: every request goes to the fake
/cad/step on 127.0.0.1 (in this process or in a guarded server process)."""

import itertools
import json
import os
import shutil
import sys
import threading
import time
import types
import unittest

import common
import fake_tye
from stdio_client import ServerProcess, result_text

BOX = [{"op": "box", "params": {"dx": 10, "dy": 20, "dz": 5}, "label": "b"}]
MIB = 1024 * 1024


def chk(features, **kw):
    return common.server_module().check_recipe(features=features, **kw)


def codes(report, kind="errors"):
    return [x["code"] for x in report[kind]]


def builder(base, extra_env=None):
    """A Builder in this process (fast; the fake is on 127.0.0.1, the guard allows only loopback)."""
    m = common.server_module()
    env = {"TYE_BASE_URL": base, "TYE_API_KEY_FILE": common.write_key_file(),
           "TYE_OUTPUT_DIR": common.fresh_dir("out"), "TYE_STATE_DIR": common.fresh_dir("state"),
           "TYE_MCP_TEST_TIMESCALE": common.BUILD_SCALE, "TYE_BUILD_TIMEOUT_S": "120"}     # 6 s budget, 0.15 s gap
    env.update(extra_env or {})
    cfg = m.Config(env)
    return m, cfg, m.Builder(cfg, m.Limiter(cfg))


def state_of(b):
    return b.limiter.update(lambda st, now: json.loads(json.dumps(st)))


def run(m, b, args):
    return b.run(args, m.Call(1, common.MODERN))


class FakeCase(unittest.TestCase):
    def setUp(self):
        self.fake = fake_tye.FakeTye()
        self.addCleanup(self.fake.stop)


# ---------------------------------------------------------------------------------------------
# SEC-09: bounded checker work, off the stdin thread
# ---------------------------------------------------------------------------------------------

class CapWriter(object):
    def __init__(self):
        self.msgs = []
        self.threads = []
        self.cond = threading.Condition()

    def send(self, obj):
        with self.cond:
            self.msgs.append(obj)
            self.threads.append(threading.current_thread().name)
            self.cond.notify_all()
        return True

    def wait_id(self, rid, timeout=20):
        end = time.monotonic() + common.wait_s(timeout)
        with self.cond:
            while True:
                for i, msg in enumerate(self.msgs):
                    if isinstance(msg, dict) and msg.get("id") == rid and "method" not in msg:
                        return msg, self.threads[i]
                left = end - time.monotonic()
                if left <= 0:
                    raise AssertionError("no answer for id %r" % rid)
                self.cond.wait(left)

    def ids(self):
        with self.cond:
            return [x.get("id") for x in self.msgs if isinstance(x, dict)]


def session():
    m = common.server_module()
    cfg = m.Config({"TYE_BASE_URL": "http://127.0.0.1:9", "TYE_STATE_DIR": common.fresh_dir("state"),
                    "TYE_OUTPUT_DIR": common.fresh_dir("out")})
    w = CapWriter()
    return m, m.Session(cfg, w), w


def line(obj):
    return json.dumps(obj).encode("utf-8")


def check_msg(rid, features):
    return line({"jsonrpc": "2.0", "id": rid, "method": "tools/call",
                 "params": {"name": "tye_check_recipe", "arguments": {"features": features},
                            "_meta": dict(common.MODERN_META)}})


def ping_msg(rid):
    return line({"jsonrpc": "2.0", "id": rid, "method": "ping", "params": {"_meta": dict(common.MODERN_META)}})


def big_formula_features():
    """The 437 KB recipe of reverify probe P02 (64000 names in one formula): 13.55 s in 0.1.1."""
    return [{"op": "box", "params": {"dx": "=" + "+".join("a%d" % i for i in range(64000)), "dy": 1, "dz": 1}}]


class TestSEC09(unittest.TestCase):
    def test_SEC09_formula_names_is_linear(self):
        m = common.server_module()
        f = big_formula_features()[0]["params"]["dx"]
        t = time.perf_counter()
        names = m.formula_names(f)
        self.assertEqual(len(names), 64000)
        self.assertLess(time.perf_counter() - t, 2.0)
        t = time.perf_counter()
        r = chk(big_formula_features())
        self.assertLess(time.perf_counter() - t, 3.0)
        self.assertEqual(codes(r), ["C-FORMULA"])
        self.assertLess(len(r["errors"][0]["message"]), 400)          # names are cut to 5

    def test_SEC09_size_comes_before_feature_checks(self):
        m = common.server_module()
        feats = [{"op": "nosuchop%d" % i, "params": {"x": "y" * 2000}} for i in range(300)]
        t = time.perf_counter()
        r = chk(feats)
        self.assertLess(time.perf_counter() - t, 1.0)
        self.assertEqual(codes(r), ["C-SIZE"])        # no per-feature errors for a body over 512 KiB
        # within the size limit the feature checks run as before
        self.assertIn("C-OP-UNKNOWN", codes(chk([{"op": "nosuchop", "params": {}}])))
        self.assertEqual(m.MAX_BODY, 512 * 1024)

    def test_SEC09_check_runs_on_the_worker_and_ping_is_not_held_up(self):
        m, s, w = session()
        release = threading.Event()
        orig = m.tool_check_recipe
        m.tool_check_recipe = lambda args: (release.wait(10), orig(args))[1]
        try:
            s.handle_line(check_msg(1, BOX))
            t = time.monotonic()
            s.handle_line(ping_msg(2))                 # answered while the check is still running
            _, th = w.wait_id(2, 2)
            self.assertLess(time.monotonic() - t, 1.0)
            self.assertNotIn(1, w.ids())
            release.set()
            msg, th = w.wait_id(1)
            self.assertEqual(th, "tye-check")
            self.assertTrue(msg["result"]["structuredContent"]["ok"])
        finally:
            release.set()
            m.tool_check_recipe = orig
            s.shutdown()

    def test_SEC09_cancel_suppresses_the_answer_and_full_queue_is_a_tool_error(self):
        m, s, w = session()
        release = threading.Event()
        orig = m.tool_check_recipe
        m.tool_check_recipe = lambda args: (release.wait(10), orig(args))[1]
        try:
            n = m.CHECK_QUEUE_MAX + 3
            for rid in range(1, n + 1):
                s.handle_line(check_msg(rid, BOX))
            s.handle_line(line({"jsonrpc": "2.0", "method": "notifications/cancelled",
                                "params": {"requestId": 2}}))
            busy = [msg for msg in list(w.msgs) if msg.get("result", {}).get("isError")]
            self.assertTrue(1 <= len(busy) <= 3, busy)
            self.assertIn("The checker is busy", busy[0]["result"]["content"][0]["text"])
            release.set()
            for rid in range(1, n + 1):
                if rid == 2 or rid in [b["id"] for b in busy]:
                    continue
                w.wait_id(rid)
            time.sleep(0.2)
            self.assertNotIn(2, w.ids())               # cancelled: no answer at all
        finally:
            release.set()
            m.tool_check_recipe = orig
            s.shutdown()

    def test_SEC09_batch_inline_and_shutdown_answers_queued_checks(self):
        m, s, w = session()
        s.handle_line(line({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                            "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                                       "clientInfo": {"name": "t", "version": "1"}}}))
        s.handle_line(line([{"jsonrpc": "2.0", "id": 5, "method": "tools/call",
                             "params": {"name": "tye_check_recipe", "arguments": {"features": BOX}}}]))
        batch = [x for x in w.msgs if isinstance(x, list)]
        self.assertEqual(len(batch), 1)
        self.assertEqual(batch[0][0]["id"], 5)
        s.handle_line(check_msg(6, BOX))
        s.shutdown()                                   # stdin EOF right after the check
        msg, _ = w.wait_id(6, 3)
        self.assertIn("result", msg)

    def test_SEC09_stdio_437kb_check_then_ping(self):
        fake = fake_tye.FakeTye()
        self.addCleanup(fake.stop)
        s = ServerProcess(fake.url, name=self.id())
        self.addCleanup(s.stop)
        s.call("tye_recipe_guide", {})
        t0 = time.monotonic()
        rid = s.start_call("tye_check_recipe", {"features": big_formula_features()})
        pid = s.start_request("ping", {"_meta": dict(common.MODERN_META)})
        s.wait_response(pid, timeout=20)
        t_ping = time.monotonic() - t0
        r = s.wait_response(rid, timeout=30)["result"]
        t_check = time.monotonic() - t0
        self.assertFalse(r["structuredContent"]["ok"])
        self.assertLess(t_check, 5.0)                  # 0.1.1: 13.55 s
        self.assertLess(t_ping, 5.0)
        sys.stderr.write("[SEC-09 measured: 437 KB check answered in %.3f s, ping in %.3f s] "
                         % (t_check, t_ping))


# ---------------------------------------------------------------------------------------------
# SEC-03: mixed success and failure, and the error budget (breaker C)
# ---------------------------------------------------------------------------------------------

def simulate(pattern, horizon_s, ledger_s=None, build_s=1.0):
    """Virtual-clock model of an AI app that asks for a build whenever this server would send one.
    The decisions are the server's own functions (normalise_state, admission_refusal,
    error_budget_refusal, record_sent, apply_outcome); the request loop mirrors Builder: one
    request per build, a 503 retried once after DEFAULT_RA_503_S when admission still allows it.
    pattern: HTTP statuses by arrival (the fake's sequence, as in the review re-check B1..B8)."""
    m = common.server_module()
    ledger_s = m.LEDGER_S if ledger_s is None else ledger_s
    st = m.fresh_state()
    st["salt"] = "0" * 32
    t0 = now = 1.0e9
    arrivals = itertools.cycle(pattern)
    sent = []

    def reopen(st, now):
        if st["pausedUntil"] > now:
            return st["pausedUntil"]
        reqs = [t for t in st["requests"] if t > now - m.WINDOW_S]
        if len(reqs) >= m.WINDOW_MAX:
            return min(reqs) + m.WINDOW_S
        budget = m.error_budget_refusal(st, now, ledger_s)
        return budget[1] if budget else now + 1.0

    def request(now):
        status = next(arrivals)
        st["requests"].append(now)
        end = now + build_s
        st["lastRequestEnd"] = end
        failed = status >= 400 and status not in (408, 429)
        m.record_sent(st, end, failed)
        sent.append((end, failed))
        return status, end

    while True:
        now = max(now, st["lastRequestEnd"] + m.GAP_S)
        if now >= t0 + horizon_s:
            break
        st = m.normalise_state(st, now, m.WINDOW_S)
        if m.admission_refusal(st, now, m.WINDOW_S, ledger_s):
            now = max(reopen(st, now), now + 1e-6)
            continue
        status, now = request(now)
        if status == 503:
            st = m.normalise_state(st, now, m.WINDOW_S)
            if not m.admission_refusal(st, now, m.WINDOW_S, ledger_s):
                now = max(now + m.DEFAULT_RA_503_S, st["lastRequestEnd"] + m.GAP_S)
                status, now = request(now)
        m.apply_outcome(st, now, status == 200, m.PAUSE_S, m.PAUSE_MAX_S)
    return sent, t0


def metrics(sent, t0, horizon_s):
    n, e = len(sent), sum(1 for _, f in sent if f)
    max_n = max_e = 0
    j = 0
    for i in range(n):
        while sent[i][0] - sent[j][0] >= 86400.0:
            j += 1
        win = sent[j:i + 1]
        max_n, max_e = max(max_n, len(win)), max(max_e, sum(1 for _, f in win if f))
    blocks = [sum(1 for _, f in sent[k:k + 100] if f) / 100.0 for k in range(0, n - 99, 100)]
    return {"requests": n, "errors": e, "req_per_h": n * 3600.0 / horizon_s, "err_per_h": e * 3600.0 / horizon_s,
            "max_req_24h": max_n, "max_err_24h": max_e,
            "hours_to_100": None if n < 100 else (sent[99][0] - t0) / 3600.0,
            "ratio_per_100": blocks}


SIM_RESULTS = {}


class TestSEC03(unittest.TestCase):
    def test_SEC03_one_success_does_not_reset_a_B_trip(self):
        m = common.server_module()
        st = m.fresh_state()
        now = 1000.0
        for ok in (False, False, True, False, False, True, True, False):    # 5 of 8 failed
            reason = m.apply_outcome(st, now, ok, 600.0)
            now += 10
        self.assertEqual((reason, st["trips"], st["tripReason"]), ("B", 1, "B"))
        m.apply_outcome(st, now, True, 600.0)          # one success: the doubling stays
        self.assertEqual((st["trips"], st["tripReason"]), (1, "B"))
        self.assertEqual(m.apply_outcome(st, now + 1, False, 600.0), "B")   # trips again: 20 min
        self.assertEqual(st["trips"], 2)
        self.assertAlmostEqual(st["pausedUntil"], now + 1 + 1200.0)
        m.apply_outcome(st, now + 3, True, 600.0)
        m.apply_outcome(st, now + 4, True, 600.0)     # two in a row: reset
        self.assertEqual((st["trips"], st["tripReason"]), (0, ""))
        st = m.fresh_state()                           # breaker A: one success resets, as in 0.1.1
        for i in range(3):
            m.apply_outcome(st, 10.0 + i, False, 600.0)
        self.assertEqual(st["tripReason"], "A")
        m.apply_outcome(st, 20.0, True, 600.0)
        self.assertEqual(st["trips"], 0)

    def test_SEC03_error_budget_units(self):
        m = common.server_module()
        st = m.fresh_state()
        now = 100000.0
        for i in range(9):
            m.record_sent(st, now - 3600 + i, True)
        self.assertIsNone(m.error_budget_refusal(st, now, 86400.0))     # the 10th failure still fits
        m.record_sent(st, now - 3000, True)
        text, opens = m.error_budget_refusal(st, now, 86400.0)
        self.assertIn("10 of the last 10 requests", text)
        self.assertAlmostEqual(opens, now - 3600 + 86400.0)              # when the oldest leaves
        self.assertIn("24 hours", m.admission_refusal(st, now, 600.0, 86400.0))
        self.assertIsNone(m.error_budget_refusal(st, now + 86400.0, 86400.0))
        st = m.fresh_state()
        for i in range(30):
            m.record_sent(st, now - 100 + i, False)
        for i in range(12):
            m.record_sent(st, now - 50 + i, True)
        self.assertIsNone(m.error_budget_refusal(st, now, 86400.0))     # 13 <= 40% of 43
        for i in range(200):
            m.record_sent(st, now, False)
        self.assertEqual(len(st["sent"]), m.LEDGER_MAX)
        st2 = m.normalise_state({"v": 1, "sent": [{"t": now, "e": 1}, {"t": "x"}, {"t": float("nan")}, 5,
                                                   {"t": now + 10 ** 9, "e": True}]}, now, 600.0)
        self.assertEqual(st2["sent"], [{"t": now, "e": True}])

    def test_SEC03_router_error_rule(self):
        m = common.server_module()
        done = threading.Event()
        done.set()
        ex = lambda status, error=None, d=done: types.SimpleNamespace(done=d, error=error, status=status)
        for status, want in ((200, False), (204, False), (408, False), (429, False), (400, True), (401, True),
                             (422, True), (500, True), (503, True), (None, True)):
            self.assertEqual(m.Builder.router_error(ex(status)), want, status)
        self.assertTrue(m.Builder.router_error(ex(200, OSError("reset"))))
        self.assertTrue(m.Builder.router_error(ex(None, d=threading.Event())))   # left, no answer

    def test_SEC03_simulated_B3_B4_over_7_days(self):
        week = 7 * 86400.0
        for name, pattern in (("B3", [200, 500, 500]), ("B4", [200, 503, 503]), ("all500", [500])):
            sent, t0 = simulate(pattern, week)
            r = metrics(sent, t0, week)
            off, t1 = simulate(pattern, week, ledger_s=1e-9)
            r["budget_off"] = metrics(off, t1, week)
            two_h, t2 = simulate(pattern, 7200.0)
            r["first_2h"] = metrics(two_h, t2, 7200.0)
            SIM_RESULTS[name] = r
            self.assertLessEqual(r["max_err_24h"], 10, name)            # breaker C: at most 10 a day
            self.assertLessEqual(r["max_req_24h"], 16, name)
            self.assertLess(r["requests"], 110, name)                   # 0.1.1: 9 (B3) / 22.5 (B4) per hour
            self.assertLessEqual(r["err_per_h"], 0.45, name)
            self.assertTrue(r["hours_to_100"] is None or r["hours_to_100"] > 6 * 24, name)
            self.assertLessEqual(r["first_2h"]["requests"], 15, name)
        # the per-request ratio is the fake's own pattern (67% for B3/B4): no client can change
        # which arrivals fail; what the limiter controls is how many reach ty\e per day
        self.assertAlmostEqual(SIM_RESULTS["B4"]["ratio_per_100"][0], 2.0 / 3.0, delta=0.01)
        # normal use is not slowed down: only successes, the 20-in-10-minutes window is the limit
        ok, t0 = simulate([200], 86400.0)
        okm = metrics(ok, t0, 86400.0)
        SIM_RESULTS["all200"] = okm
        self.assertGreaterEqual(okm["req_per_h"], 119.0)
        out = os.path.join(common.TMP_ROOT, "sec03_simulation.json")
        with open(out, "w", encoding="ascii") as f:
            json.dump(SIM_RESULTS, f, indent=1, sort_keys=True)


class TestSEC03Process(FakeCase):
    def test_SEC03_preseeded_budget_refuses_without_sending(self):
        state = common.fresh_dir("state", create=True)
        now = time.time()
        seed = {"v": 1, "sent": [{"t": now - 60 + i, "e": True} for i in range(10)], "salt": "0" * 32}
        with open(os.path.join(state, "limits.json"), "w", encoding="ascii") as f:
            json.dump(seed, f)
        s = ServerProcess(self.fake.url, state_dir=state, name=self.id())
        self.addCleanup(s.stop)
        r = s.call("tye_build_step", {"features": BOX}, timeout=20)["result"]
        self.assertTrue(r["isError"])
        self.assertIn("10 of the last 10 requests this computer sent to ty\\e in 24 hours failed", result_text(r))
        self.assertEqual(self.fake.count, 0)

    def test_SEC03_B3_sequence_end_to_end(self):
        """A real server process at timescale 0.005 (24 h = 432 s) facing the B3 sequence S, 500,
        500 after 6 failed requests earlier that day (seeded, so the run is short: without the seed
        the budget is reached after 15 requests and 10.2 virtual hours, test_SEC03_simulated...).
        It records every request in the ledger and stops at 10 failures in the window."""
        state = common.fresh_dir("state", create=True)
        now = time.time()
        seed = {"v": 1, "sent": [{"t": now - 30 + i, "e": True} for i in range(6)], "salt": "0" * 32}
        with open(os.path.join(state, "limits.json"), "w", encoding="ascii") as f:
            json.dump(seed, f)
        self.fake.push(*[f() for f in [fake_tye.F200, fake_tye.F500, fake_tye.F500] * 20])
        s = ServerProcess(self.fake.url, state_dir=state, timescale="0.005", name=self.id())
        self.addCleanup(s.stop)
        deadline = time.monotonic() + common.wait_s(40)
        budget_text = None
        while time.monotonic() < deadline:
            text = result_text(s.call("tye_build_step", {"features": BOX}, timeout=20)["result"])
            if "requests this computer sent to ty\\e in 24 hours failed" in text:
                budget_text = text
                break
            if text.startswith(("[PAUSED_LOCAL] Building is paused", "[BUSY] Another build")):
                time.sleep(0.1)
        self.assertIsNotNone(budget_text, "no error-budget refusal within 40 s")
        statuses = [200, 500, 500] * 20
        failed = sum(1 for st in statuses[:self.fake.count] if st >= 400)
        self.assertLessEqual(failed, 4)                          # 6 seeded + 4 = the floor of 10
        self.assertLessEqual(self.fake.count, 6)
        with open(os.path.join(state, "ledger.json"), encoding="ascii") as f:    # review item R1
            st = json.load(f)
        win = [x for x in st["sent"] if x["t"] > time.time() - 432.0]
        self.assertEqual(len(win), 6 + self.fake.count)
        self.assertGreaterEqual(sum(1 for x in win if x["e"]), 6 + failed)       # a time-out counts too
        self.assertLessEqual(sum(1 for x in win if x["e"]), 10)

    def test_SEC03_ledger_counts_router_errors_only(self):
        m, cfg, b = builder(self.fake.url)
        # builds: 200 | 500 | 429 then its retry 200 | 422 | 408 (the router counts neither 408 nor 429)
        self.fake.push(fake_tye.F200(), fake_tye.F500(), fake_tye.F429_RA(1), fake_tye.F200(), fake_tye.F422(),
                       fake_tye._json(408, {"detail": "timeout"}))
        for _ in range(5):
            run(m, b, {"features": BOX})
        self.assertEqual(self.fake.count, 6)
        self.assertEqual([x["e"] for x in state_of(b)["sent"]], [False, True, False, False, True, False])


# ---------------------------------------------------------------------------------------------
# N-01 .. N-04
# ---------------------------------------------------------------------------------------------

class TestN01(FakeCase):
    def test_N01_free_space_is_checked_before_sending(self):
        m, cfg, b = builder(self.fake.url)
        b.disk_usage = lambda p: types.SimpleNamespace(free=m.FREE_SPACE_MARGIN + 10)
        res = run(m, b, {"features": BOX})
        self.assertTrue(res.is_error)
        self.assertIn("Nothing was sent to ty\\e", res.text)
        self.assertEqual(self.fake.count, 0)
        st = state_of(b)
        self.assertEqual((st["requests"], st["sent"], st["outcomes"]), ([], [], []))

    def test_N01_a_reply_that_cannot_be_saved_counts_as_a_failure(self):
        m, cfg, b = builder(self.fake.url)
        calls = []

        def usage(p):
            calls.append(p)                            # first check passes, the one after the reply fails
            return types.SimpleNamespace(free=m.FREE_SPACE_MARGIN + (2 * MIB if len(calls) == 1 else 10))
        b.disk_usage = usage
        res = run(m, b, {"features": BOX})
        self.assertTrue(res.is_error)
        self.assertIn("Nothing was saved", res.text)
        self.assertIn("Failed builds in a row: 1", res.text)
        self.assertEqual(self.fake.count, 1)
        st = state_of(b)
        self.assertEqual((st["consecutiveFailures"], [o["ok"] for o in st["outcomes"]]), (1, [False]))
        self.assertEqual([x["e"] for x in st["sent"]], [False])          # ty\e itself answered 200
        # an OSError while writing is counted the same way
        b.disk_usage = None
        orig = m.write_new_step
        m.write_new_step = lambda *a, **k: (_ for _ in ()).throw(OSError("disk gone"))
        try:
            time.sleep(0.05)
            res = run(m, b, {"features": BOX})
        finally:
            m.write_new_step = orig
        self.assertIn("could not be saved", res.text)
        self.assertIn("Failed builds in a row: 2", res.text)
        self.assertEqual(common.step_files(cfg.output_dir), [])


class TestN02N03N04(unittest.TestCase):
    def folder_with_file(self):
        m = common.server_module()
        folder = common.fresh_dir("out", create=True)
        fname, path = m.write_new_step(folder, "p", fake_tye.STEP_BODY)
        good = {"fileName": fname, "bytes": len(fake_tye.STEP_BODY),
                "sha256": "a" * 64, "createdAt": "2026-12-03T10:00:00+07:00"}
        return m, folder, fname, good

    def write_manifest(self, folder, lines):
        with open(os.path.join(folder, ".tye-mcp-builds.jsonl"), "wb") as f:
            f.write(b"".join(x + b"\n" for x in lines))

    def test_N02_fullmatch_on_manifest_strings(self):
        m, folder, fname, good = self.folder_with_file()
        for k, v in (("sha256", "a" * 64 + "\n"), ("createdAt", "2026-12-03T10:00:00+07:00\n")):
            bad = dict(good)
            bad[k] = v
            self.write_manifest(folder, [json.dumps(bad).encode()])
            self.assertEqual(m.list_builds(folder)["total"], 0, k)
        self.write_manifest(folder, [json.dumps(good).encode()])
        self.assertEqual(m.list_builds(folder)["total"], 1)

    def test_N03_deep_nesting_in_manifest_and_limits(self):
        m, folder, fname, good = self.folder_with_file()
        self.write_manifest(folder, [json.dumps(good).encode(), b"[" * 200000, b'{"a":' * 100000])
        self.assertEqual(m.list_builds(folder)["total"], 1)
        cfg = m.Config({"TYE_STATE_DIR": common.fresh_dir("state", create=True),
                        "TYE_OUTPUT_DIR": common.fresh_dir("out"), "TYE_BASE_URL": "http://127.0.0.1:9"})
        with open(os.path.join(cfg.state_dir, "limits.json"), "wb") as f:
            f.write(b"[" * 200000)
        logged = []
        orig = m.log
        m.log = logged.append
        try:
            st = m.Limiter(cfg).update(lambda st, now: dict(st))
        finally:
            m.log = orig
        self.assertEqual(st["requests"], [])
        self.assertIn("limits.json was corrupt; starting fresh", logged)

    def test_N04_handle_path_check_units(self):
        m, folder, fname, good = self.folder_with_file()
        want = os.path.join(os.path.realpath(folder), m.MANIFEST_NAME)
        self.assertIsNone(m.manifest_handle_problem(0, folder, lambda fd: "\\\\?\\" + want))
        self.assertIsNone(m.manifest_handle_problem(0, folder, lambda fd: want.upper() if os.name == "nt" else want))
        self.assertEqual(m.manifest_handle_problem(0, folder, lambda fd: os.path.join(folder, "other.txt")),
                         "the manifest leads to another file")
        self.assertEqual(m._strip_long_prefix("\\\\?\\UNC\\srv\\share\\x"), "\\\\srv\\share\\x")
        # the lookup failing (no ctypes): skipped as in 0.1.1, logged once
        logged, saved = [], list(m._FINAL_PATH_LOGGED)
        orig = m.log
        m.log = logged.append
        del m._FINAL_PATH_LOGGED[:]
        try:
            boom = lambda fd: (_ for _ in ()).throw(ImportError("no ctypes"))
            self.assertIsNone(m.manifest_handle_problem(0, folder, boom))
            self.assertIsNone(m.manifest_handle_problem(0, folder, boom))
        finally:
            m.log = orig
            m._FINAL_PATH_LOGGED[:] = saved
        self.assertEqual(len(logged), 1)
        self.assertIn("could not check where the build manifest file leads", logged[0])
        # injected mismatch: append refuses and writes nothing
        with self.assertRaises(OSError):
            m.append_manifest(folder, good, final_path=lambda fd: os.path.join(folder, "other.txt"))
        self.assertEqual(os.path.getsize(os.path.join(folder, m.MANIFEST_NAME)), 0)
        self.assertEqual(m.list_builds(folder, final_path=lambda fd: "elsewhere")["total"], 0)

    @unittest.skipUnless(os.name == "nt", "Windows only (POSIX uses O_NOFOLLOW)")
    def test_N04_windows_link_swapped_after_the_islink_check(self):
        m, folder, fname, good = self.folder_with_file()
        # the real lookup works on this Windows, so the check is active
        probe = os.path.join(folder, "probe.txt")
        with open(probe, "wb") as f:
            f.write(b"x")
            got = m._win_final_path(f.fileno())
        self.assertEqual(os.path.normcase(m._strip_long_prefix(got)), os.path.normcase(os.path.realpath(probe)))
        other = os.path.join(common.fresh_dir("victim", create=True), "notes.txt")
        with open(other, "wb") as f:
            f.write(b"user data\n")
        link = os.path.join(folder, m.MANIFEST_NAME)
        try:
            os.symlink(other, link)
        except (OSError, NotImplementedError) as e:
            self.skipTest("cannot create a symbolic link here (%s)" % e)
        real_islink = os.path.islink
        os.path.islink = lambda p: False               # the race: the link appears after the check
        try:
            with self.assertRaises(OSError) as cm:
                m.append_manifest(folder, good)
            listed = m.list_builds(folder)
        finally:
            os.path.islink = real_islink
        self.assertIn("leads to another file", str(cm.exception))
        with open(other, "rb") as f:
            self.assertEqual(f.read(), b"user data\n")
        self.assertEqual(listed["total"], 0)


# ---------------------------------------------------------------------------------------------
# U-M9: sizes of 0 or less
# ---------------------------------------------------------------------------------------------

class TestUM9(unittest.TestCase):
    def test_UM9_non_positive_sizes_are_errors(self):
        hs = lambda depth: [BOX[0], {"op": "holeStd", "inputs": [0],
                                     "params": {"size": "M6", "type": "clearance", "cx": 5, "cy": 5, "depth": depth}}]
        self.assertIn("C-POS-SIZE", codes(chk(hs(0))))
        self.assertIn("C-POS-SIZE", codes(chk(hs(-3))))
        self.assertNotIn("C-POS-SIZE", codes(chk(hs(5))))
        for feat in ({"op": "box", "params": {"dx": 0, "dy": 1, "dz": 1}},
                     {"op": "cylinder", "params": {"r": -1, "h": 5}},
                     {"op": "sphere", "params": {"r": 0}},
                     {"op": "spurGear", "params": {"module": 2, "teeth": 0, "width": 5}}):
            self.assertIn("C-POS-SIZE", codes(chk([feat])), feat)
        hole0 = [BOX[0], {"op": "hole", "inputs": [0], "params": {"cx": 1, "cy": 1, "dia": 0, "depth": 5}}]
        self.assertIn("C-POS-SIZE", codes(chk(hole0)))
        pat = [BOX[0], {"op": "patternLinear", "inputs": [0], "params": {"count": 0, "dx": 10}}]
        self.assertIn("C-POS-SIZE", codes(chk(pat)))
        # a step direction may be negative, and an onPlane cut has a negative depth on purpose
        pat = [BOX[0], {"op": "patternLinear", "inputs": [0], "params": {"count": 3, "dx": -10}}]
        self.assertNotIn("C-POS-SIZE", codes(chk(pat)))
        self.assertNotIn("C-POS", codes(chk(pat), "warnings"))
        cut = [BOX[0], {"op": "cutExtrude", "inputs": [0], "params": {
            "points": [[0, 0], [2, 0], [2, 2]], "depth": -3, "onPlane": {"origin": [0, 0, 5], "normal": [0, 0, 1]}}}]
        self.assertNotIn("C-POS-SIZE", codes(chk(cut)))


# ---------------------------------------------------------------------------------------------
# M1 .. M14 (conformance with the ty\e client and the /api page)
# ---------------------------------------------------------------------------------------------

class TestConformanceChecker(unittest.TestCase):
    def test_M1_block_vars_are_used(self):
        m = common.server_module()
        block = {"action": "solid", "vars": {"L": 120}, "features": [{"op": "box", "params": {"dx": "=L", "dy": 1, "dz": 1}}]}
        recipe = "<tye-cmd>%s</tye-cmd>" % json.dumps(block)
        self.assertTrue(m.check_recipe(recipe=recipe)["ok"])
        self.assertTrue(m.check_recipe(recipe=recipe, vars={"L": 120})["ok"])
        r = m.check_recipe(recipe=recipe, vars={"L": 99})
        self.assertIn("C-VARS", codes(r))
        bad = dict(block, vars=[1])
        self.assertIn("C-VARS", codes(m.check_recipe(recipe="<tye-cmd>%s</tye-cmd>" % json.dumps(bad))))

    def test_M2_formulas_the_client_evaluates(self):
        m = common.server_module()
        cases = {'=std("thread","M16").D/2': [], "=gear(2,24).od/2": [], "=b.D/2": ["b"],
                 "=Number.parseFloat(L)": ["L"], "=big ? 100 : 50": ["big"], "=true ? 1 : 2": [],
                 "=L*2+Math.PI+W1-1e3+std(x)": ["L", "W1", "x"], "=a?.b ?? 3": ["a"], "=W/2 + .5e2": ["W"]}
        for f, want in cases.items():
            self.assertEqual(m.formula_names(f), want, f)

    def test_M4_heavy_ops_warn(self):
        r = chk([{"op": "crownGear", "params": {"module": 2, "teeth": 45, "width": 10}}])
        self.assertIn("C-HEAVY", codes(r, "warnings"))
        self.assertNotIn("C-HEAVY", codes(chk(BOX), "warnings"))
        m, cfg, b = builder("http://127.0.0.1:9")
        call = m.Call(1, common.MODERN)
        call.heavy = ["crownGear"]
        self.assertIn("crownGear can take several minutes", b._timeout_result(call)["text"])
        self.assertNotIn("several minutes", b._timeout_result(m.Call(2, common.MODERN))["text"])

    def test_M5_sheet_metal_dxf_is_refused(self):
        sm = {"op": "sheetMetal", "params": {"thickness": 2, "width": 50, "segments": [30, 20],
                                             "bends": [90], "dxf": True}}
        self.assertIn("C-SHEET-DXF", codes(chk([sm])))

    def test_M6_counterbore_needs_socket_head_data(self):
        hs = lambda size: [BOX[0], {"op": "holeStd", "inputs": [0], "params": {
            "size": size, "type": "counterbore", "cx": 5, "cy": 5, "depth": 5}}]
        self.assertIn("C-HOLESTD-CBORE", codes(chk(hs("M14"))))
        self.assertNotIn("C-HOLESTD-CBORE", codes(chk(hs("M8"))))

    def test_M7_profile_sugar(self):
        half = {"op": "extrude", "params": {"points": [[0, 0], [10, 0], [10, 5], [0, 8]], "height": 4,
                                            "mirror": "x", "cornerR": 1, "offset": 0.5}}
        r = chk([half])
        self.assertTrue(r["ok"], r)
        self.assertNotIn("C-PARAM-UNKNOWN", codes(r, "warnings"))
        two = {"op": "extrude", "params": {"points": [[0, 0], [5, 10]], "height": 4, "mirror": "x"}}
        self.assertTrue(chk([two])["ok"])
        two["params"].pop("mirror")
        self.assertIn("C-POINTS", codes(chk([two])))
        boss = [BOX[0], {"op": "boss", "inputs": [0], "params": {"points": [[0, 0], [4, 0], [4, 4]], "depth": 2,
                                                                 "cornerR": [0, 1, 0]}}]
        self.assertNotIn("C-PARAM-UNKNOWN", codes(chk(boss), "warnings"))

    def test_M8_mbd_warns(self):
        block = {"action": "solid", "features": BOX, "mbd": [{"type": "datum", "text": "A"}]}
        r = common.server_module().check_recipe(recipe="<tye-cmd>%s</tye-cmd>" % json.dumps(block))
        self.assertIn("C-MBD", codes(r, "warnings"))
        self.assertTrue(r["ok"])

    def test_M9_vars_values_and_names(self):
        feats = [{"op": "box", "params": {"dx": "=L", "dy": 1, "dz": 1}}]
        r = chk(feats, vars={"L": 10, "b": "=std('bearing','6205')", "flag": True, "W": "=L/2"})
        self.assertEqual(codes(r, "warnings"), [])
        self.assertTrue(r["ok"])
        self.assertIn("C-FORMULA", codes(chk(feats, vars={"L": "=Q*2"})))
        self.assertIn("C-VARS-KEY", codes(chk(feats, vars={"L": 10, "a-b": 2})))
        self.assertNotIn("C-VARS-KEY", codes(chk(BOX, vars={"a-b": 2})))     # no formula: harmless

    def test_M10_torus_major_radius_in_r1(self):
        self.assertNotIn("C-REQ", codes(chk([{"op": "torus", "params": {"r1": 20, "rt": 4}}])))
        self.assertIn("C-REQ", codes(chk([{"op": "torus", "params": {"rt": 4}}])))

    def test_M11_block_forms(self):
        m = common.server_module()
        body = json.dumps({"action": "solid", "features": BOX})
        self.assertTrue(m.check_recipe(recipe="<TYE-CMD>%s</Tye-Cmd>" % body)["ok"])
        r = m.check_recipe(recipe="<tye-cmd>%s</tye-cmd><tye-cmd>%s</tye-cmd>" % (body, body))
        self.assertIn("C-BLOCK", codes(r))
        self.assertIn("builds only the first one", r["errors"][0]["message"])


class TestConformanceBuild(FakeCase):
    def test_M1_M8_request_body(self):
        m, cfg, b = builder(self.fake.url)
        block = {"action": "solid", "vars": {"L": 12}, "mbd": [{"type": "datum"}],
                 "features": [{"op": "box", "params": {"dx": "=L", "dy": 2, "dz": 3}, "label": "p",
                               "color": "red"}]}
        res = run(m, b, {"recipe": "<tye-cmd>%s</tye-cmd>" % json.dumps(block)})
        self.assertFalse(res.is_error, res.text)
        body = self.fake.requests[0]["json"]
        self.assertEqual(sorted(body), ["features", "name", "vars"])
        self.assertEqual(body["vars"], {"L": 12})
        self.assertEqual(body["features"], [{"op": "box", "params": {"dx": "=L", "dy": 2, "dz": 3}, "label": "p"}])
        self.assertEqual(self.fake.requests[0]["headers"]["Content-Type"], "application/json")
        self.assertTrue(any("mbd" in w for w in res.structured["warnings"]))

    def test_M3_tier_403_is_not_a_key_refusal(self):
        m, cfg, b = builder(self.fake.url)
        tier = fake_tye._json(403, {"detail": "tier required: 'nurbsSurf' is an Advanced-tier op; upgrade to Pro"})
        org = fake_tye._json(403, {"detail": "science-tier op; requires an authorized organization"})
        self.fake.push(tier, org, fake_tye.F200())
        for _ in range(2):
            res = run(m, b, {"features": BOX})
            self.assertTrue(res.is_error)
            self.assertIn("The API key is fine", res.text)
            time.sleep(0.05)
        self.assertEqual(state_of(b)["keyRefusals"], [])
        self.assertFalse(run(m, b, {"features": BOX}).is_error)     # the key is still sent
        self.assertEqual(self.fake.count, 3)
        self.fake.push(fake_tye.F403())                              # a plan 403 still refuses the key
        time.sleep(0.05)
        self.assertIn("needs a Pro or Max plan, or an organisation account with API access",
                      run(m, b, {"features": BOX}).text)
        self.assertIn("This API key was refused", run(m, b, {"features": BOX}).text)
        self.assertEqual(self.fake.count, 4)

    def test_M5_dxf_reply_is_named(self):
        m, cfg, b = builder(self.fake.url)
        self.fake.push(fake_tye.Resp(200, {"Content-Type": "application/dxf", "X-Tye-Format": "dxf"}, b"0\nSECTION\n"))
        res = run(m, b, {"features": BOX})
        self.assertTrue(res.is_error)
        self.assertIn("DXF flat pattern", res.text)
        self.assertIn("Failed builds in a row: 1", res.text)

    def test_M12_M13_texts(self):
        m, cfg, b = builder(self.fake.url)
        self.fake.push(fake_tye._json(413, {"detail": "Request Entity Too Large"}),
                       fake_tye._json(507, {"detail": "storage floor"}), fake_tye.F401())
        res = run(m, b, {"features": BOX})
        self.assertIn("too large (HTTP 413)", res.text)
        time.sleep(0.05)
        self.assertIn("short of storage (HTTP 507)", run(m, b, {"features": BOX}).text)
        time.sleep(0.05)
        text = run(m, b, {"features": BOX}).text
        self.assertIn("the key is wrong or was regenerated, or the account is not active", text)
        self.assertNotIn("plan", text.lower())                         # 0.1.3: never the plan on a 401
        self.assertIn(m.KEY_FIX_FILE, text)

    def test_M14_engine_and_valid_headers(self):
        m, cfg, b = builder(self.fake.url)
        hdr = {"Content-Type": "application/step", "X-Tye-Faces": "6", "X-Tye-Engine": "native", "X-Tye-Valid": "true"}
        self.fake.push(fake_tye.Resp(200, hdr, fake_tye.STEP_BODY))
        res = run(m, b, {"features": BOX})
        self.assertFalse(res.is_error, res.text)
        self.assertEqual((res.structured["engine"], res.structured["valid"]), ("native", True))
        with open(os.path.join(cfg.output_dir, m.MANIFEST_NAME), encoding="utf-8") as f:
            entry = json.loads(f.read().splitlines()[-1])
        self.assertEqual((entry["engine"], entry["valid"]), ("native", True))
        props = m.TOOL_BUILD["outputSchema"]["properties"]
        self.assertEqual((props["engine"]["type"], props["valid"]["type"]), ("string", "boolean"))
        hdr = {"Content-Type": "application/step", "X-Tye-Engine": "Nat!ve<x>", "X-Tye-Valid": "yes"}
        self.fake.push(fake_tye.Resp(200, hdr, fake_tye.STEP_BODY))
        time.sleep(0.05)
        res = run(m, b, {"features": BOX})
        self.assertNotIn("engine", res.structured)
        self.assertNotIn("valid", res.structured)
        self.fake.push(fake_tye.Resp(200, {"Content-Type": "application/step", "X-Tye-Valid": "false"},
                                     fake_tye.STEP_BODY))
        time.sleep(0.05)
        res = run(m, b, {"features": BOX})
        self.assertIs(res.structured["valid"], False)
        self.assertIn("not valid", res.text)


if __name__ == "__main__":
    unittest.main()
