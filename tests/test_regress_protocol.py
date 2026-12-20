"""Regression tests for the protocol review findings F1-F8 (review round fix1).

F9 (notifications/cancelled for an open listen at shutdown) was not changed: the spec pages
disagree; README section 16 records the choice."""

import os
import signal
import subprocess
import time
import unittest

import common
import fake_tye
from stdio_client import ServerProcess, result_text

M = common.MODERN_META
BOX = [{"op": "box", "params": {"dx": 10, "dy": 20, "dz": 5}}]


class ListWriter(object):
    """Stands in for the stdout Writer in unit tests: keeps every message."""

    def __init__(self):
        self.sent = []

    def send(self, obj):
        self.sent.append(obj)
        return True


def unit_session(env=None):
    """A Session with a list writer. Nothing in these unit tests opens a socket."""
    m = common.server_module()
    e = {"TYE_BASE_URL": "http://127.0.0.1:9", "TYE_OUTPUT_DIR": common.fresh_dir("out"),
         "TYE_STATE_DIR": common.fresh_dir("state")}
    e.update(env or {})
    return m, m.Session(m.Config(e), ListWriter())


class ProtoBase(unittest.TestCase):
    def setUp(self):
        self.fake = fake_tye.FakeTye()
        self.addCleanup(self.fake.stop)

    def spawn(self, **kw):
        s = ServerProcess(self.fake.url, name=self.id(), **kw)
        self.addCleanup(s.stop)
        return s


class TestF1NoProgressAfterCancel(ProtoBase):
    def test_F1_session_drops_progress_once_the_cancel_is_processed(self):
        m, s = unit_session()
        call = m.Call("b1", common.MODERN, "tok", s._send_progress)
        s.inflight[m.id_key("b1")] = call
        s._send_progress(call, 2)
        self.assertEqual(len(s.writer.sent), 1)
        self.assertEqual(s.writer.sent[0]["params"]["total"], 55)          # F2: total = the budget
        s.handle_notification("notifications/cancelled", {"requestId": "b1"})
        self.assertTrue(call.cancelled.is_set())
        s._send_progress(call, 7)                    # a build thread that has not noticed yet
        self.assertEqual(len(s.writer.sent), 1)

    def test_F1_builder_tick_checks_the_cancel_first(self):
        m, s = unit_session()
        seen = []
        call = m.Call("b2", common.MODERN, "tok", lambda c, n: seen.append(n))
        call.start -= 100.0                          # many progress marks are due
        call.cancelled.set()
        s.builder._tick(call)
        self.assertEqual(seen, [])
        with self.assertRaises(m.Cancelled):
            s.builder._sleep(call, 1.0, time.monotonic() + 5)
        self.assertEqual(seen, [])

    def test_F1_e2e_no_progress_after_cancel_and_ping(self):
        self.fake.push(fake_tye.FSLOW(2.5))
        s = self.spawn(timescale="0.05")
        rid = s.start_call("tye_build_step", {"features": BOX}, meta={"progressToken": "p1"})
        s.wait_for(lambda x: x.get("method") == "notifications/progress", timeout=20)
        s.notify("notifications/cancelled", {"requestId": rid, "reason": "test"})
        pong = s.request("ping", {"_meta": M})
        time.sleep(1.0)
        msgs = s.all_messages()
        at = msgs.index(pong)
        after = [x for x in msgs[at + 1:] if isinstance(x, dict) and x.get("method") == "notifications/progress"]
        self.assertEqual(after, [])
        self.assertFalse(any(isinstance(x, dict) and x.get("id") == rid for x in msgs))


class TestF2BuildBudget(ProtoBase):
    def test_F2_budget_parsing(self):
        m = common.server_module()
        bb = m.build_budget
        self.assertEqual(m.BUILD_BUDGET_S, 55.0)
        self.assertEqual(bb(None), (55.0, None))
        self.assertEqual(bb(" "), (55.0, None))
        self.assertEqual(bb("90"), (90.0, None))
        for raw, want in (("5", 10.0), ("500", 120.0), ("abc", 55.0), ("nan", 55.0), ("inf", 55.0)):
            v, warn = bb(raw)
            self.assertEqual(v, want, raw)
            self.assertTrue(warn, raw)

    def test_F2_description_states_the_budget(self):
        m = common.server_module()
        for budget in (55, 90):
            build = [t for t in m.tools_for(budget) if t["name"] == "tye_build_step"][0]
            self.assertIn("stops waiting for a build after %d seconds" % budget, build["description"])
            self.assertNotIn("2 minutes", build["description"])
        m2, s = unit_session({"TYE_BUILD_TIMEOUT_S": "100"})
        self.assertIn("longer than 100 seconds", s.builder._timeout_result()["text"])
        self.assertIn("TYE_BUILD_TIMEOUT_S", s.builder._timeout_result()["text"])

    def test_F2_e2e_default_budget_in_tools_list_log_and_progress(self):
        self.fake.push(fake_tye.FSLOW(0.3))
        s = self.spawn(timescale="0.05", env_extra={"TYE_BUILD_TIMEOUT_S": None})     # progress at 0.1 s
        tools = s.request("tools/list", {"_meta": M})["result"]["tools"]
        build = [t for t in tools if t["name"] == "tye_build_step"][0]
        self.assertIn("after 55 seconds", build["description"])
        s.start_call("tye_build_step", {"features": BOX}, meta={"progressToken": "p2"})
        p = s.wait_for(lambda x: x.get("method") == "notifications/progress", timeout=20)
        self.assertEqual(p["params"]["total"], 55)
        self.assertIn("build budget 55 s", s.stderr_text())

    def test_F2_e2e_timeout_text_names_the_budget(self):
        self.fake.push(fake_tye.FSLOW(2.0))
        s = self.spawn(timescale="0.01", env_extra={"TYE_BUILD_TIMEOUT_S": "10"})     # 0.1 s at 0.01
        r = s.call("tye_build_step", {"features": BOX}, timeout=20)["result"]
        self.assertTrue(r["isError"])
        self.assertIn("longer than 10 seconds", result_text(r))
        self.assertEqual(common.step_files(s.output_dir), [])


class TestF3Batches(ProtoBase):
    def test_F3_batch_after_2025_03_26(self):
        s = self.spawn()
        s.init("2025-03-26")
        s.send([{"jsonrpc": "2.0", "id": "a", "method": "ping"},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": "b", "method": "tools/list"},
                {"jsonrpc": "2.0", "id": "c", "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
                {"jsonrpc": "2.0", "id": "d", "method": "tools/call",
                 "params": {"name": "tye_build_step", "arguments": {"features": BOX}}},
                {"jsonrpc": "2.0", "id": "e", "method": "tools/call",
                 "params": {"name": "tye_check_recipe", "arguments": {"features": BOX}}},
                5])
        batch = s.wait_batch()
        self.assertEqual([r.get("id") for r in batch], ["a", "b", "c", "d", "e", None])
        self.assertEqual(batch[0]["result"], {})
        self.assertEqual(len(batch[1]["result"]["tools"]), 4)
        self.assertEqual(batch[2]["error"]["code"], -32600)
        self.assertTrue(batch[3]["result"]["isError"])
        self.assertIn("cannot be called inside a JSON-RPC batch", result_text(batch[3]))
        self.assertFalse(batch[4]["result"]["isError"])
        self.assertEqual(batch[5]["error"]["code"], -32600)
        self.assertEqual(self.fake.count, 0)

    def test_F3_notification_only_batch_gets_no_answer(self):
        s = self.spawn()
        s.init("2025-03-26")
        s.send([{"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 99}}])
        self.assertEqual(s.request("ping", rid="after")["result"], {})
        time.sleep(0.2)
        self.assertFalse(any(isinstance(x, list) for x in s.all_messages()))
        s.send([])
        e = s.wait_for(lambda x: "error" in x and x.get("id") is None)
        self.assertEqual(e["error"]["code"], -32600)

    def test_F3_batches_refused_in_other_versions(self):
        for version in ("2025-11-25", "2025-06-18", "2024-11-05"):
            s = self.spawn()
            s.init(version)
            s.send([{"jsonrpc": "2.0", "id": 1, "method": "ping"}])
            e = s.wait_for(lambda x: "error" in x and x.get("id") is None)
            self.assertEqual(e["error"]["code"], -32600, version)
            self.assertIn("batches are not supported", e["error"]["message"])


class TestF4Signals(ProtoBase):
    def test_F4_signal_with_stdin_open_stops_the_server_quickly(self):
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        s = self.spawn(creationflags=flags)
        self.assertEqual(s.request("ping")["result"], {})        # running and reading stdin
        if os.name == "nt":
            try:
                os.kill(s.proc.pid, signal.CTRL_BREAK_EVENT)
            except OSError as e:
                self.skipTest("this test process has no console to send CTRL_BREAK from (%s)" % e)
        else:
            s.proc.send_signal(signal.SIGTERM)
        code = s.wait_exit(2.0)                                  # stdin is still open
        self.assertIsNotNone(code, "the server did not stop within 2 s of the signal")
        self.assertNotIn("Traceback", s.stderr_text())


class TestF5NaN(ProtoBase):
    def test_F5_nan_and_infinity_are_parse_errors(self):
        m, sess = unit_session()
        for lit in ("NaN", "Infinity", "-Infinity"):
            sess.writer.sent = []
            sess.handle_line(('{"jsonrpc":"2.0","id":5,"method":"ping","params":{"x":%s}}' % lit).encode())
            self.assertEqual(sess.writer.sent[0]["error"]["code"], -32700, lit)
            self.assertIsNone(sess.writer.sent[0]["id"])
        s = self.spawn()
        s.skip_to_end()
        s.send_raw(b'{"jsonrpc":"2.0","id":6,"method":"ping","params":{"x":NaN}}\n')
        e = s.next_message()
        self.assertEqual((e["id"], e["error"]["code"]), (None, -32700))


class TestF6ReusedId(unittest.TestCase):
    def test_F6_finished_build_leaves_a_newer_call_with_the_same_id(self):
        m, s = unit_session()

        class StubBuilder(object):
            closing = False

            def build(self, args, call):
                return m.ToolResult("done")
        s.builder = StubBuilder()
        old = m.Call("dup", common.MODERN)
        new = m.Call("dup", common.MODERN)
        old.cancelled.set()
        s.inflight[m.id_key("dup")] = new          # the client reused the id after cancelling
        s._run_build(old, {})
        self.assertIs(s.inflight.get(m.id_key("dup")), new)
        self.assertEqual(s.writer.sent, [])
        s._run_build(new, {})
        self.assertNotIn(m.id_key("dup"), s.inflight)
        self.assertEqual([x["id"] for x in s.writer.sent], ["dup"])


class TestF7LineLimit(ProtoBase):
    def test_F7_4_MiB_message_with_crlf_is_accepted(self):
        m = common.server_module()
        s = self.spawn()
        msg = b'{"jsonrpc":"2.0","id":77,"method":"ping"}'
        line = msg + b" " * (m.MAX_LINE - len(msg))
        self.assertEqual(len(line), m.MAX_LINE)
        s.send_raw(line + b"\r\n")
        self.assertEqual(s.wait_response(77, timeout=60)["result"], {})
        s.send_raw(line + b" \r\n")                             # one byte too many
        e = s.wait_for(lambda x: "error" in x and x.get("id") is None, timeout=60)
        self.assertIn("larger than 4 MiB", e["error"]["message"])
        self.assertEqual(s.request("ping", rid=78)["result"], {})


class TestF8Params(ProtoBase):
    def test_F8_null_or_scalar_params_are_invalid_requests(self):
        s = self.spawn()
        for params, code in ((None, -32600), (5, -32600), ("x", -32600), (True, -32600), ([1], -32602)):
            rid = s.new_id()
            s.send({"jsonrpc": "2.0", "id": rid, "method": "ping", "params": params})
            r = s.wait_response(rid)
            self.assertEqual(r["error"]["code"], code, params)


if __name__ == "__main__":
    unittest.main()
