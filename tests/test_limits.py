"""L01-L12: one build at a time, gap, window, breakers A and B, key refusal, shared state, timescale.

End-to-end tests drive the real server process against the fake on 127.0.0.1 with a small
TYE_MCP_TEST_TIMESCALE so minutes become seconds. Pure functions are unit tested at the end.
In 0.2.0, every server here runs at common.BUILD_SCALE (0.05, a 6 s build budget) unless the test
measures a gap (L03); waits for a request at the fake are 20 s (both times TYE_TEST_SLOW). At 0.01 the
1.2 s budget made builds time out on a loaded computer."""

import json
import os
import time
import unittest

import common
import fake_tye
from stdio_client import ServerProcess, result_text

BOX = [{"op": "box", "params": {"dx": 10, "dy": 20, "dz": 5}}]
ARGS = {"features": BOX, "name": "lim"}
PAUSED_A = "because the last 3 builds failed"
PAUSED_B = "because 5 of the last 10 builds failed"


def read_limits(state_dir):
    """limits.json. This read takes no state.lock, so on Windows it can meet the server's os.replace
    of the file (PermissionError while the old file is being deleted); it then tries again."""
    for attempt in range(50):
        try:
            with open(os.path.join(state_dir, "limits.json"), encoding="utf-8") as f:
                return json.load(f)
        except PermissionError:
            if attempt == 49:
                raise
            time.sleep(0.02)


class LimitsBase(unittest.TestCase):
    def setUp(self):
        self.fake = fake_tye.FakeTye()
        self.addCleanup(self.fake.stop)

    def spawn(self, **kw):
        s = ServerProcess(self.fake.url, name=self.id(), **kw)
        self.addCleanup(s.stop)
        return s

    def build(self, s, timeout=20):
        r = s.call("tye_build_step", ARGS, timeout=timeout)
        self.assertIn("result", r, r)
        return r["result"]

    def wait_count(self, n, timeout=20):
        deadline = time.monotonic() + common.wait_s(timeout)
        while self.fake.count < n:
            if time.monotonic() > deadline:
                self.fail("the fake did not receive %d requests" % n)
            time.sleep(0.02)


class TestOneAtATime(LimitsBase):
    def test_L01_second_call_in_same_process_is_busy(self):
        s = self.spawn(timescale=common.BUILD_SCALE)     # budget 6 s
        self.fake.push(fake_tye.FSLOW(1.5))
        rid = s.start_call("tye_build_step", ARGS)
        self.wait_count(1)
        r = self.build(s)
        self.assertTrue(r["isError"])
        self.assertTrue(result_text(r).startswith("[BUSY] Another build is running"))
        first = s.wait_response(rid, timeout=20)["result"]
        self.assertFalse(first["isError"], result_text(first))
        self.assertEqual(self.fake.count, 1)

    def test_L02_second_process_is_busy(self):
        state = common.fresh_dir("shared-state")
        a = self.spawn(timescale=common.BUILD_SCALE, state_dir=state)
        b = self.spawn(timescale=common.BUILD_SCALE, state_dir=state)
        self.fake.push(fake_tye.FSLOW(1.5))
        rid = a.start_call("tye_build_step", ARGS)
        self.wait_count(1)
        r = self.build(b)
        self.assertTrue(r["isError"])
        self.assertIn("in this app or another app on this computer", result_text(r))
        self.assertFalse(a.wait_response(rid, timeout=20)["result"]["isError"])
        self.assertEqual(self.fake.count, 1)
        # once the first build is done the second process can build
        self.assertFalse(self.build(b)["isError"])


class TestGapAndWindow(LimitsBase):
    def test_L03_gap_between_requests(self):
        s = self.spawn(timescale="0.1")                  # gap 0.3 s
        for _ in range(3):
            self.assertFalse(self.build(s)["isError"])
        t = [r["t"] for r in self.fake.requests]
        for a, b in zip(t, t[1:]):
            self.assertGreaterEqual(b - a, 0.28, t)

    def test_L04_window_of_20(self):
        s = self.spawn(timescale=common.BUILD_SCALE)     # window 30 s, gap 0.15 s, budget 6 s
        for i in range(20):
            r = self.build(s)
            self.assertFalse(r["isError"], "build %d: %s" % (i + 1, result_text(r)))
        r = self.build(s)
        self.assertTrue(r["isError"])
        self.assertTrue(result_text(r).startswith("[RATE_LIMITED] Build limit reached: 20 builds in the last 10 minutes."))
        self.assertIn("The next build is possible in", result_text(r))
        self.assertEqual(self.fake.count, 20)
        self.assertEqual(len(read_limits(s.state_dir)["requests"]), 20)


class TestBreakers(LimitsBase):
    def test_L05_breaker_a_and_recovery(self):
        # 0.1.3 (N2): at 0.004 the build budget was 120 s x 0.004 = 0.48 s, so on a loaded PC a build
        # could time out before it reached the fake (a failed outcome, but fake.count stayed short). At
        # 0.01 (1.2 s) it still did (0.2.0 tests). Now the budget is 6 s and the pause 30 s; the test
        # waits until the pausedUntil that limits.json records.
        s = self.spawn(timescale=common.BUILD_SCALE)     # pause 600 s -> 30 s, budget 120 s -> 6 s
        self.fake.push(fake_tye.F500(), fake_tye.F500(), fake_tye.F500())
        r1, r2, r3 = self.build(s), self.build(s), self.build(s)
        texts = [result_text(x) for x in (r1, r2, r3)]
        self.assertNotIn("paused", texts[0])
        self.assertNotIn("paused", texts[1])
        self.assertIn("Building is now paused until", texts[2])
        self.assertIn(PAUSED_A, texts[2])
        r = self.build(s)
        self.assertTrue(result_text(r).startswith("[PAUSED_LOCAL] Building is paused until"))
        self.assertIn(PAUSED_A, result_text(r))
        self.assertIn("tye_check_recipe", result_text(r))
        self.assertEqual(self.fake.count, 3, texts)
        until = read_limits(s.state_dir)["pausedUntil"]
        self.assertLessEqual(until - time.time(), 600 * float(common.BUILD_SCALE) + 1)
        time.sleep(max(0.0, until - time.time()) + 0.5)
        r = self.build(s)
        self.assertFalse(r["isError"], result_text(r))
        self.assertEqual(self.fake.count, 4)
        st = read_limits(s.state_dir)
        self.assertEqual(st["consecutiveFailures"], 0)

    def test_L06_breaker_b_five_of_ten(self):
        s = self.spawn()
        plan = "FFSFFSF"
        for c in plan:
            self.fake.push(fake_tye.F500() if c == "F" else fake_tye.F200())
        texts = [result_text(self.build(s)) for _ in plan]
        for t in texts[:-1]:
            self.assertNotIn("now paused", t)
        self.assertIn("Building is now paused until", texts[-1])
        self.assertIn(PAUSED_B, texts[-1])
        r = self.build(s)
        self.assertIn(PAUSED_B, result_text(r))
        self.assertEqual(self.fake.count, len(plan))

    def test_L07_breaker_shared_across_processes_and_restart(self):
        state = common.fresh_dir("shared-state")
        a = self.spawn(state_dir=state)
        self.fake.push(fake_tye.F500(), fake_tye.F500(), fake_tye.F500())
        for _ in range(3):
            self.build(a)
        b = self.spawn(state_dir=state)
        self.assertIn(PAUSED_A, result_text(self.build(b)))
        a.stop()
        a2 = self.spawn(state_dir=state)
        self.assertIn(PAUSED_A, result_text(self.build(a2)))
        self.assertEqual(self.fake.count, 3)


class TestKeyAndOutcomes(LimitsBase):
    def test_L08_key_refusal_and_key_change(self):
        s = self.spawn()
        self.fake.push(fake_tye.F401())
        r = self.build(s)
        self.assertIn("will not be sent again for 10 minutes", result_text(r))
        r = self.build(s)
        self.assertTrue(result_text(r).startswith("[AUTH_EXPIRED] This API key was refused by ty\\e at"))
        self.assertIn("(HTTP 401)", result_text(r))
        self.assertEqual(self.fake.count, 1)
        # a 401 is not a breaker outcome
        self.assertEqual(read_limits(s.state_dir)["outcomes"], [])
        # a different key in the same file is sent at once
        other = "gx_TEST_ONLY_" + "0001"
        with open(s.key_file, "w", encoding="utf-8") as f:
            f.write(other + "\n")
        r = self.build(s)
        self.assertFalse(r["isError"], result_text(r))
        self.assertEqual(self.fake.requests[-1]["headers"]["Authorization"], "Bearer " + other)
        self.assertEqual(self.fake.count, 2)

    def test_L09_cancelled_build_waits_for_the_answer_and_records_it(self):
        """SEC-01: a build cancelled after its request left keeps the build lock until ty\\e answers;
        the real outcome is recorded, no file is saved and no response is sent."""
        s = self.spawn(timescale=common.BUILD_SCALE)
        self.fake.push(fake_tye.FSLOW(2))
        rid = s.start_call("tye_build_step", ARGS)
        self.wait_count(1)
        s.notify("notifications/cancelled", {"requestId": rid, "reason": "user"})
        time.sleep(0.3)
        busy = self.build(s)                     # the first request is still out: nothing new is sent
        self.assertTrue(busy["isError"])
        self.assertIn("Another build is running", result_text(busy))
        self.assertEqual(self.fake.count, 1)
        deadline = time.monotonic() + common.wait_s(20)
        while time.monotonic() < deadline and not read_limits(s.state_dir)["outcomes"]:
            time.sleep(0.05)
        st = read_limits(s.state_dir)
        self.assertEqual([o["ok"] for o in st["outcomes"]], [True])
        self.assertEqual(len(st["requests"]), 1)
        self.assertEqual(common.step_files(s.output_dir), [])
        self.assertFalse(any(isinstance(m, dict) and m.get("id") == rid for m in s.all_messages()))
        # the build lock was released after the answer
        r = self.build(s)
        self.assertFalse(r["isError"], result_text(r))
        self.assertEqual(len(read_limits(s.state_dir)["requests"]), 2)

    def test_L10_retry_is_two_requests_one_outcome(self):
        s = self.spawn()
        self.fake.push(fake_tye.F429_RA(1), fake_tye.F200())
        self.assertFalse(self.build(s)["isError"])
        st = read_limits(s.state_dir)
        self.assertEqual(len(st["requests"]), 2)
        self.assertEqual([o["ok"] for o in st["outcomes"]], [True])
        self.fake.push(fake_tye.F503(), fake_tye.F503())
        self.assertTrue(self.build(s)["isError"])
        st = read_limits(s.state_dir)
        self.assertEqual(len(st["requests"]), 4)
        self.assertEqual([o["ok"] for o in st["outcomes"]], [True, False])
        self.assertEqual(st["consecutiveFailures"], 1)


class TestStateFolder(LimitsBase):
    def test_L11_corrupt_limits_json(self):
        state = common.fresh_dir("state", create=True)
        with open(os.path.join(state, "limits.json"), "wb") as f:
            f.write(b"{not json")
        s = self.spawn(state_dir=state)
        r = self.build(s)
        self.assertFalse(r["isError"], result_text(r))
        self.assertIn("limits.json was corrupt; starting fresh", s.stderr_text())
        self.assertEqual(len(read_limits(state)["requests"]), 1)

    def test_L11b_state_dir_not_writable(self):
        parent = common.fresh_dir("afile")
        with open(parent, "w") as f:
            f.write("x")
        s = self.spawn(state_dir=os.path.join(parent, "state"))
        r = self.build(s)
        self.assertFalse(r["isError"], result_text(r))
        self.assertIn("state folder is not writable", s.stderr_text())
        self.assertIn("kept in memory", s.stderr_text())

    def test_L11c_future_timestamps_discarded(self):
        state = common.fresh_dir("state", create=True)
        far = time.time() + 10 * 86400
        with open(os.path.join(state, "limits.json"), "w") as f:
            json.dump({"v": 1, "requests": [far] * 25, "outcomes": [], "consecutiveFailures": 0,
                       "pausedUntil": far, "pauseReason": "A", "lastRequestEnd": far}, f)
        s = self.spawn(state_dir=state)
        r = self.build(s)
        self.assertFalse(r["isError"], result_text(r))


class TestPure(unittest.TestCase):
    def setUp(self):
        self.m = common.server_module()

    def test_L12_timescale_only_for_loopback(self):
        m = self.m
        self.assertEqual(m.effective_timescale("0.01", "http://127.0.0.1:9")[0], 0.01)
        self.assertEqual(m.effective_timescale("0.01", "http://localhost:9")[0], 0.01)
        self.assertEqual(m.effective_timescale("0.01", "http://[::1]:9")[0], 0.01)
        scale, warn = m.effective_timescale("0.01", "https://example.test")
        self.assertEqual(scale, 1.0)
        self.assertIn("not a loopback address", warn)
        self.assertEqual(m.effective_timescale("0.01", m.DEFAULT_BASE_URL)[0], 1.0)
        self.assertEqual(m.effective_timescale("0.0001", "http://127.0.0.1:9")[0], 1.0)
        self.assertEqual(m.effective_timescale("2", "http://127.0.0.1:9")[0], 1.0)
        self.assertEqual(m.effective_timescale("abc", "http://127.0.0.1:9")[0], 1.0)
        self.assertEqual(m.effective_timescale(None, "http://127.0.0.1:9"), (1.0, None))
        cfg = m.Config({"TYE_BASE_URL": "https://example.test", "TYE_MCP_TEST_TIMESCALE": "0.01",
                        "TYE_OUTPUT_DIR": os.path.abspath(common.TMP_ROOT)})
        self.assertEqual(cfg.s(600), 600)

    def test_breaker_a(self):
        m = self.m
        st, now = m.fresh_state(), 1000.0
        self.assertIsNone(m.apply_outcome(st, now, False, 600))
        self.assertIsNone(m.apply_outcome(st, now, False, 600))
        self.assertEqual(m.apply_outcome(st, now, False, 600), "A")
        self.assertEqual(st["pausedUntil"], 1600.0)
        self.assertIn(PAUSED_A, m.admission_refusal(st, now + 1, 600))
        self.assertIsNone(m.admission_refusal(st, 1601.0, 600))
        # a success after the pause is not paused again and resets the run
        self.assertIsNone(m.apply_outcome(st, 1601.0, True, 600))
        self.assertEqual(st["consecutiveFailures"], 0)

    def test_breaker_b(self):
        m = self.m
        st, reasons = m.fresh_state(), []
        for c in "FFSFFSF":
            reasons.append(m.apply_outcome(st, 1000.0, c == "S", 600))
        self.assertEqual(reasons, [None, None, None, None, None, None, "B"])
        self.assertIn(PAUSED_B, m.admission_refusal(st, 1001.0, 600))
        # only the last 10 outcomes count
        st = m.fresh_state()
        for c in "FSFSFSFSSSSSSSF":     # 5 failures in all, 2 in the last 10
            m.apply_outcome(st, 1000.0, c == "S", 600)
        self.assertEqual(len(st["outcomes"]), 10)
        self.assertEqual(st["pausedUntil"], 0)

    def test_window(self):
        m = self.m
        st = m.fresh_state()
        st["requests"] = [1000.0 + i for i in range(20)]
        text = m.admission_refusal(st, 1100.0, 600)
        self.assertIn("possible in 500 seconds", text)
        self.assertIsNone(m.admission_refusal(st, 1601.0, 600))

    def test_normalise_state(self):
        m = self.m
        now = 10000.0
        st = m.normalise_state({"v": 1, "requests": [now - 700, now - 5, "x", float("nan"), now + 10 ** 6],
                                "outcomes": [{"t": now, "ok": 1}, {"t": "bad"}] + [{"t": now, "ok": False}] * 12,
                                "consecutiveFailures": -3, "pausedUntil": now + 10 ** 6, "pauseReason": 5,
                                "lastRequestEnd": "x"}, now, 600)
        self.assertEqual(st["requests"], [now - 5])
        self.assertEqual(len(st["outcomes"]), 10)
        self.assertEqual(st["consecutiveFailures"], 0)
        self.assertEqual(st["pausedUntil"], 0)
        self.assertEqual(st["pauseReason"], "")
        self.assertEqual(st["lastRequestEnd"], 0)
        self.assertEqual(m.normalise_state("junk", now, 600), m.fresh_state())


if __name__ == "__main__":
    unittest.main()
