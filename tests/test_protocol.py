"""P01-P25: protocol tests over real stdio (spec 15.3)."""

import json
import os
import time
import unittest

import common
import fake_tye
from stdio_client import ServerProcess, result_text

SUPPORTED = ["2026-07-28", "2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
M = common.MODERN_META


class ProtoBase(unittest.TestCase):
    def setUp(self):
        self.fake = fake_tye.FakeTye()
        self.addCleanup(self.fake.stop)

    def spawn(self, **kw):
        s = ServerProcess(self.fake.url, name=self.id(), **kw)
        self.addCleanup(s.stop)
        return s


class TestHandshake(ProtoBase):
    def test_P01_legacy_initialize(self):
        s = self.spawn()
        r = s.init("2025-11-25")["result"]
        self.assertEqual(r["protocolVersion"], "2025-11-25")
        self.assertEqual(r["capabilities"], {"tools": {}})
        self.assertEqual(r["serverInfo"]["name"], "tye-mcp")
        self.assertEqual(r["serverInfo"]["title"], "ty\\e CAD (local)")
        self.assertEqual(r["serverInfo"]["version"], "0.2.0")
        self.assertIn("description", r["serverInfo"])
        self.assertIn("tye_recipe_guide", r["instructions"])
        # notifications/initialized produced no output: the next message is the ping answer
        n = len(s.all_messages())
        self.assertEqual(s.request("ping")["result"], {})
        self.assertEqual(len(s.all_messages()), n + 1)

    def test_P02_older_versions_shaping(self):
        for v in ("2025-06-18", "2025-03-26", "2024-11-05"):
            s = self.spawn()
            r = s.init(v)["result"]
            self.assertEqual(r["protocolVersion"], v)
            tools = s.request("tools/list")["result"]["tools"]
            self.assertEqual([t["name"] for t in tools],
                             ["tye_recipe_guide", "tye_check_recipe", "tye_build_step", "tye_list_builds"])
            for t in tools:
                if v == "2024-11-05":
                    self.assertNotIn("annotations", t)
                    self.assertNotIn("title", t)
                    self.assertNotIn("outputSchema", t)
                elif v == "2025-03-26":
                    self.assertIn("annotations", t)
                    self.assertNotIn("title", t)
                    self.assertNotIn("outputSchema", t)
                else:
                    self.assertIn("title", t)
                    self.assertIn("annotations", t)
            info = r["serverInfo"]
            self.assertEqual("title" in info, v >= "2025-06-18")
            self.assertNotIn("description", info)
            res = s.call("tye_check_recipe", {"features": [{"op": "box", "params": {"dx": 1, "dy": 1, "dz": 1}}]},
                         modern=False)["result"]
            self.assertEqual("structuredContent" in res, v >= "2025-06-18")
            self.assertNotIn("resultType", res)

    def test_P02b_progress_message_absent_2024(self):
        s = self.spawn(timescale="0.05")
        s.init("2024-11-05")
        self.fake.push(fake_tye.FSLOW(0.4))
        rid = s.start_call("tye_build_step", {"features": [{"op": "box", "params": {"dx": 1, "dy": 1, "dz": 1}}]},
                           modern=False, meta={"progressToken": "p1"})
        s.wait_response(rid, 20)
        prog = [m for m in s.all_messages() if m.get("method") == "notifications/progress"]
        self.assertGreaterEqual(len(prog), 1)
        for p in prog:
            self.assertNotIn("message", p["params"])

    def test_P03_initialize_unknown_or_modern_version(self):
        for v in ("1999-01-01", "2026-07-28"):
            s = self.spawn()
            self.assertEqual(s.init(v)["result"]["protocolVersion"], "2025-11-25")

    def test_P04_initialize_without_version(self):
        s = self.spawn()
        e = s.request("initialize", {"capabilities": {}})["error"]
        self.assertEqual(e["code"], -32602)
        self.assertIn("protocolVersion", e["message"])

    def test_P05_server_discover(self):
        s = self.spawn()
        r = s.request("server/discover", {"_meta": M})["result"]
        self.assertEqual(r["resultType"], "complete")
        self.assertEqual(r["supportedVersions"], SUPPORTED)
        self.assertEqual(r["capabilities"], {"tools": {}})
        self.assertEqual(r["_meta"]["io.modelcontextprotocol/serverInfo"]["name"], "tye-mcp")
        self.assertIsInstance(r["ttlMs"], int)
        self.assertGreaterEqual(r["ttlMs"], 0)
        self.assertEqual(r["cacheScope"], "public")
        self.assertIn("instructions", r)
        self.assertEqual(s.request("ping")["result"], {})     # still running

    def test_P06_unsupported_modern_version(self):
        s = self.spawn()
        meta = {"io.modelcontextprotocol/protocolVersion": "2099-01-01",
                "io.modelcontextprotocol/clientCapabilities": {}}
        e = s.request("tools/list", {"_meta": meta})["error"]
        self.assertEqual(e["code"], -32022)
        self.assertEqual(e["message"], "Unsupported protocol version")
        self.assertEqual(e["data"], {"supported": SUPPORTED, "requested": "2099-01-01"})

    def test_P07_modern_tools_list(self):
        s = self.spawn()
        a = s.request("tools/list", {"_meta": M}, rid=7)
        b = s.request("tools/list", {"_meta": M}, rid=8)
        self.assertEqual(json.dumps(a["result"]["tools"]), json.dumps(b["result"]["tools"]))
        raw = bytes(s.cap["stdout"]).decode("utf-8").splitlines()
        ta = raw[0][raw[0].index('"tools":'):]
        tb = raw[1][raw[1].index('"tools":'):]
        self.assertEqual(ta, tb)                       # byte-identical tool arrays
        r = a["result"]
        self.assertEqual(r["resultType"], "complete")
        self.assertEqual(r["ttlMs"], 3600000)
        self.assertEqual(r["cacheScope"], "public")
        self.assertEqual([t["name"] for t in r["tools"]],
                         ["tye_recipe_guide", "tye_check_recipe", "tye_build_step", "tye_list_builds"])
        for t in r["tools"]:
            self.assertTrue(t["title"])
            ann = t["annotations"]
            for k in ("title", "readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint"):
                self.assertIn(k, ann)
            self.assertFalse(ann["destructiveHint"])
            self.assertEqual(t["inputSchema"]["type"], "object")
            for k in ("oneOf", "anyOf", "allOf"):
                self.assertNotIn(k, t["inputSchema"])
        by = dict((t["name"], t["annotations"]) for t in r["tools"])
        self.assertTrue(by["tye_recipe_guide"]["readOnlyHint"])
        self.assertTrue(by["tye_check_recipe"]["readOnlyHint"])
        self.assertTrue(by["tye_list_builds"]["readOnlyHint"])
        self.assertFalse(by["tye_build_step"]["readOnlyHint"])
        self.assertTrue(by["tye_build_step"]["openWorldHint"])
        self.assertFalse(by["tye_build_step"]["idempotentHint"])

    def test_P08_missing_meta(self):
        s = self.spawn()
        meta = {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}
        e = s.request("tools/call", {"name": "tye_recipe_guide", "arguments": {}, "_meta": meta})["error"]
        self.assertEqual(e["code"], -32602)
        self.assertIn("clientCapabilities", e["message"])
        e = s.request("tools/list")["error"]
        self.assertEqual(e["code"], -32602)
        self.assertIn("call initialize first", e["message"])
        e = s.request("tools/list", {"_meta": {"io.modelcontextprotocol/protocolVersion": 5}})["error"]
        self.assertEqual(e["code"], -32602)

    def test_P09_dual_era_probe(self):
        s = self.spawn()
        self.assertIn("result", s.request("server/discover", {"_meta": M}))
        self.assertEqual(s.init("2025-06-18")["result"]["protocolVersion"], "2025-06-18")
        r = s.request("tools/list")["result"]
        self.assertEqual(len(r["tools"]), 4)
        self.assertNotIn("resultType", r)
        self.assertNotIn("ttlMs", r)

    def test_P10_ping(self):
        s = self.spawn()
        self.assertEqual(s.request("ping")["result"], {})
        s.init()
        self.assertEqual(s.request("ping")["result"], {})
        r = s.request("ping", {"_meta": M})["result"]
        self.assertEqual(r["resultType"], "complete")
        self.assertIn("io.modelcontextprotocol/serverInfo", r["_meta"])


class TestMessages(ProtoBase):
    def test_P11_unknown_method_and_notifications(self):
        s = self.spawn()
        s.init()
        e = s.request("resources/list")["error"]
        self.assertEqual(e["code"], -32601)
        self.assertIn("resources/list", e["message"])
        self.assertEqual(s.request("logging/setLevel", {"level": "info"})["error"]["code"], -32601)
        n = len(s.all_messages())
        s.notify("notifications/whatever", {"x": 1})
        s.send({"jsonrpc": "2.0", "id": 99, "result": {}})
        s.send({"jsonrpc": "2.0", "id": 98, "error": {"code": 1, "message": "x"}})
        self.assertEqual(s.request("ping")["result"], {})
        self.assertEqual(len(s.all_messages()), n + 1)

    def test_P12_parse_errors(self):
        s = self.spawn()
        s.send_raw(b"{bad json\n")
        m = s.next_message()
        self.assertEqual(m["error"]["code"], -32700)
        self.assertIsNone(m["id"])
        s.send_raw(b"\xff\xfe{}\n")
        m = s.next_message()
        self.assertEqual(m["error"]["code"], -32700)
        self.assertIsNone(m["id"])
        self.assertEqual(s.request("ping")["result"], {})

    def test_P13_invalid_requests(self):
        s = self.spawn()
        cases = [
            ({"jsonrpc": "1.0", "id": 1, "method": "ping"}, -32600, 1),
            ({"jsonrpc": "2.0", "id": 2}, -32600, 2),
            ({"jsonrpc": "2.0", "id": None, "method": "ping"}, -32600, None),
            ({"jsonrpc": "2.0", "id": True, "method": "ping"}, -32600, None),
            ({"jsonrpc": "2.0", "id": 1.5, "method": "ping"}, -32600, None),
            ([{"jsonrpc": "2.0", "id": 3, "method": "ping"}], -32600, None),
            ({"jsonrpc": "2.0", "id": 4, "method": "ping", "params": [1, 2]}, -32602, 4),
        ]
        for msg, code, rid in cases:
            s.send(msg)
            m = s.next_message()
            self.assertEqual(m["error"]["code"], code, msg)
            self.assertEqual(m["id"], rid, msg)
        batch = s.all_messages()[5]
        self.assertIn("batch", batch["error"]["message"])

    def test_P14_ids_echoed(self):
        s = self.spawn()
        s.init()
        for rid in ("abc", 0, 9007199254740991, "1", 1):
            m = s.request("ping", rid=rid)
            self.assertIs(type(m["id"]), type(rid))
            self.assertEqual(m["id"], rid)

    def test_P15_tools_call_protocol_errors(self):
        s = self.spawn()
        e = s.request("tools/call", {"name": "x", "arguments": {}, "_meta": M})["error"]
        self.assertEqual(e["code"], -32602)
        self.assertEqual(e["message"], "Unknown tool: x")
        e = s.request("tools/call", {"name": "tye_recipe_guide", "arguments": [1], "_meta": M})["error"]
        self.assertEqual(e["code"], -32602)
        e = s.request("tools/call", {"arguments": {}, "_meta": M})["error"]
        self.assertEqual(e["code"], -32602)
        e = s.request("tools/list", {"cursor": "abc", "_meta": M})["error"]
        self.assertEqual(e["message"], "Invalid params: unknown cursor")

    def test_P16_bad_tool_arguments_are_tool_errors(self):
        s = self.spawn()
        cases = [
            ("tye_check_recipe", {"features": [], "bogus": 1}, "Unknown argument 'bogus'"),
            ("tye_check_recipe", {"features": "box"}, "Argument 'features' must be an array"),
            ("tye_check_recipe", {"features": [], "recipe": "x"}, "Give either features or recipe, not both."),
            ("tye_check_recipe", {}, "Give features (a list of feature objects) or recipe"),
            ("tye_build_step", {"features": [], "recipe": "x"}, "Give either features or recipe, not both."),
            ("tye_list_builds", {"limit": 0}, "Argument 'limit' must be an integer from 1 to 50"),
            ("tye_recipe_guide", {"topic": 3}, "Argument 'topic' must be a string"),
        ]
        for name, args, text in cases:
            r = s.call(name, args)["result"]
            self.assertTrue(r["isError"], (name, args))
            self.assertIn(text, result_text(r))
            self.assertNotIn("structuredContent", r)
        self.assertEqual(self.fake.count, 0)

    def test_P17_crlf_and_blank_lines(self):
        s = self.spawn()
        s.send_raw(b"\r\n\n   \r\n" + json.dumps({"jsonrpc": "2.0", "id": 5, "method": "ping"}).encode() + b"\r\n")
        m = s.next_message()
        self.assertEqual(m["id"], 5)
        self.assertEqual(m["result"], {})

    def test_P18_line_over_4_mib(self):
        s = self.spawn()
        s.send_raw(b'{"jsonrpc":"2.0","id":1,"method":"ping","params":{"x":"' + b"a" * (5 * 1024 * 1024) + b'"}}\n')
        m = s.next_message(timeout=20)
        self.assertEqual(m["error"]["code"], -32600)
        self.assertIsNone(m["id"])
        self.assertIn("4 MiB", m["error"]["message"])
        self.assertEqual(s.request("ping")["result"], {})


class TestLifecycle(ProtoBase):
    def test_P20_eof_exits_quickly(self):
        s = self.spawn()
        s.init()
        t = time.monotonic()
        s.close_stdin()
        self.assertEqual(s.wait_exit(3), 0)
        self.assertLess(time.monotonic() - t, common.wait_s(1.0))

    def test_P20b_eof_with_build_in_flight(self):
        s = self.spawn()                      # budget 6 s (common.BUILD_SCALE); the fake waits 5 s
        s.init()
        self.fake.push(fake_tye.FSLOW(5))
        s.start_call("tye_build_step", {"features": [{"op": "box", "params": {"dx": 1, "dy": 1, "dz": 1}}]},
                     modern=False)
        deadline = time.monotonic() + common.wait_s(20)
        while self.fake.count == 0 and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.fake.count, 1)
        t = time.monotonic()
        s.close_stdin()
        self.assertEqual(s.wait_exit(3), 0)
        self.assertLess(time.monotonic() - t, common.wait_s(1.0))
        out = s.output_dir
        files = os.listdir(out) if os.path.isdir(out) else []
        self.assertEqual([f for f in files if not f.startswith(".")], [])

    def test_P21_subscriptions_listen(self):
        s = self.spawn()
        s.start_request("subscriptions/listen", {"_meta": M}, rid="L1")
        ack = s.wait_for(lambda m: m.get("method") == "notifications/subscriptions/acknowledged")
        self.assertEqual(ack["params"]["_meta"]["io.modelcontextprotocol/subscriptionId"], "L1")
        self.assertEqual(ack["params"]["notifications"], {})
        s.notify("notifications/cancelled", {"requestId": "L1"})
        s.start_request("subscriptions/listen", {"_meta": M}, rid="L2")
        s.wait_for(lambda m: m.get("method") == "notifications/subscriptions/acknowledged"
                   and m["params"]["_meta"]["io.modelcontextprotocol/subscriptionId"] == "L2")
        s.close_stdin()
        self.assertEqual(s.wait_exit(3), 0)
        time.sleep(0.1)
        msgs = s.all_messages()
        self.assertFalse([m for m in msgs if m.get("id") == "L1" and "method" not in m])
        done = [m for m in msgs if m.get("id") == "L2" and "result" in m]
        self.assertEqual(len(done), 1)
        self.assertEqual(done[0]["result"]["resultType"], "complete")
        self.assertEqual(done[0]["result"]["_meta"]["io.modelcontextprotocol/subscriptionId"], "L2")
        # legacy era: listen is not offered
        s2 = self.spawn()
        s2.init()
        self.assertEqual(s2.request("subscriptions/listen")["error"]["code"], -32601)

    def test_P22_startup(self):
        out = common.fresh_dir("out-never")
        state = common.fresh_dir("state-never")
        s = self.spawn(output_dir=out, state_dir=state)
        deadline = time.monotonic() + common.wait_s(5)
        while s.t_ready is None and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertIsNotNone(s.t_ready, s.stderr_text())
        self.assertLess(s.t_ready - s.t_spawn, common.wait_s(1.5))
        time.sleep(0.2)
        self.assertEqual(bytes(s.cap["stdout"]), b"")
        err = s.stderr_text()
        self.assertEqual(err.count(" ready ("), 1)
        self.assertIn("key: file", err)
        # read-only tools and a list do not create the output or state folder
        s.call("tye_recipe_guide", {})
        s.call("tye_list_builds", {})
        s.call("tye_check_recipe", {"features": [{"op": "box", "params": {"dx": 1, "dy": 1, "dz": 1}}]})
        self.assertFalse(os.path.exists(out))
        self.assertFalse(os.path.exists(state))

    def test_P23_cancel_unknown_id(self):
        s = self.spawn()
        s.init()
        n = len(s.all_messages())
        s.notify("notifications/cancelled", {"requestId": 12345, "reason": "x"})
        s.notify("notifications/cancelled", {"requestId": None})
        self.assertEqual(s.request("ping")["result"], {})
        self.assertEqual(len(s.all_messages()), n + 1)

    def test_P24_progress(self):
        s = self.spawn(timescale="0.05")      # progress at 0.1 s; the fake answers after 0.25 s
        self.fake.push(fake_tye.FSLOW(0.25))
        rid = s.start_call("tye_build_step", {"features": [{"op": "box", "params": {"dx": 1, "dy": 1, "dz": 1}}]},
                           meta={"progressToken": 77})
        res = s.wait_response(rid, 20)
        self.assertFalse(res["result"]["isError"], result_text(res["result"]))
        time.sleep(0.6)
        timeline = s.message_times()
        t_res = [t for t, m in timeline if m.get("id") == rid and "result" in m][0]
        prog = [(t, m) for t, m in timeline if m.get("method") == "notifications/progress"]
        self.assertGreaterEqual(len(prog), 1)
        values = [m["params"]["progress"] for _, m in prog]
        self.assertEqual(values, sorted(set(values)))
        for t, m in prog:
            self.assertLessEqual(t, t_res)
            self.assertEqual(m["params"]["progressToken"], 77)
            self.assertEqual(m["params"]["total"], 120)
            self.assertIn("Building on ty\\e", m["params"]["message"])

    def test_P25_python_version_gate(self):
        mod = common.server_module()
        self.assertEqual(mod.python_version_problem((3, 9, 7)),
                         "tye-mcp: Python 3.10 or newer is needed (found 3.9). Install Python 3.12 or newer from "
                         "https://www.python.org/downloads/ (on Windows, the Python install manager) or from your "
                         "package manager.")
        self.assertIsNone(mod.python_version_problem((3, 10, 0)))
        self.assertIsNone(mod.python_version_problem((3, 12, 4)))


class TestUnitsProtocol(unittest.TestCase):
    def test_classify_message(self):
        mod = common.server_module()
        c = mod.classify_message
        self.assertEqual(c({"jsonrpc": "2.0", "id": 1, "method": "ping"}), ("request", 1, "ping", {}))
        self.assertEqual(c({"jsonrpc": "2.0", "method": "x"})[0], "notification")
        self.assertEqual(c({"jsonrpc": "2.0", "id": 1, "result": {}}), ("response",))
        self.assertEqual(c([])[2], -32600)
        self.assertEqual(c({"jsonrpc": "2.0", "id": False, "method": "x"}), ("error", None, -32600, "Invalid Request"))

    def test_shape_result(self):
        mod = common.server_module()
        r = {"content": [], "structuredContent": {"a": 1}, "isError": False, "ttlMs": 5, "cacheScope": "public"}
        self.assertNotIn("structuredContent", mod.shape_result(r, "2025-03-26"))
        self.assertNotIn("ttlMs", mod.shape_result(r, "2025-11-25"))
        m = mod.shape_result(r, "2026-07-28")
        self.assertEqual(m["resultType"], "complete")
        self.assertIn("io.modelcontextprotocol/serverInfo", m["_meta"])


if __name__ == "__main__":
    unittest.main()
