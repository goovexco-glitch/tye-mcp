"""T05-T23: tye_build_step end to end (real server process, fake /cad/step on 127.0.0.1)."""

import hashlib
import json
import os
import socket
import time
import unittest

import common
import fake_tye
from stdio_client import ServerProcess, result_text

BOX = [{"op": "box", "params": {"dx": 10, "dy": 20, "dz": 5}, "label": "b"}]


class BuildBase(unittest.TestCase):
    def setUp(self):
        self.fake = fake_tye.FakeTye()
        self.addCleanup(self.fake.stop)

    def spawn(self, base_url=None, **kw):
        s = ServerProcess(base_url or self.fake.url, name=self.id(), **kw)
        self.addCleanup(s.stop)
        return s

    def build(self, s, args=None, timeout=20, **kw):
        r = s.call("tye_build_step", BOX_ARGS() if args is None else args, timeout=timeout, **kw)
        self.assertIn("result", r, r)
        return r["result"]


def BOX_ARGS(name="part"):
    return {"features": json.loads(json.dumps(BOX)), "name": name}


class TestKeys(BuildBase):
    def test_T05_no_key(self):
        s = self.spawn(key=None)
        r = self.build(s)
        self.assertTrue(r["isError"])
        self.assertTrue(result_text(r).startswith("[NO_KEY] No ty\\e API key is configured."))
        self.assertIn("TYE_API_KEY_FILE", result_text(r))
        self.assertEqual(self.fake.count, 0)
        # the guide and the checker still work
        self.assertFalse(s.call("tye_recipe_guide", {})["result"]["isError"])
        self.assertFalse(s.call("tye_check_recipe", {"features": BOX})["result"]["isError"])

    def test_T06_key_sources(self):
        # key file with BOM and CRLF
        kf = common.write_key_file(bom=True, crlf=True)
        s = self.spawn(key=None, env_extra={"TYE_API_KEY_FILE": kf})
        self.assertFalse(self.build(s)["isError"])
        self.assertEqual(self.fake.requests[-1]["headers"]["Authorization"], "Bearer " + common.FAKE_KEY)
        # env key
        s = self.spawn(key="env")
        self.assertFalse(self.build(s)["isError"])
        self.assertEqual(self.fake.requests[-1]["headers"]["Authorization"], "Bearer " + common.FAKE_KEY)
        # the file wins over the env key
        s = self.spawn(key="file", env_extra={"TYE_API_KEY": "gx_TEST_ONLY_OTHER_1234"})
        self.assertFalse(self.build(s)["isError"])
        self.assertEqual(self.fake.requests[-1]["headers"]["Authorization"], "Bearer " + common.FAKE_KEY)
        n = self.fake.count
        # unreadable file: error, no fallback to the env key
        missing = os.path.join(common.KEYS_DIR, "does_not_exist.txt")
        s = self.spawn(key="env", env_extra={"TYE_API_KEY_FILE": missing})
        r = self.build(s)
        self.assertTrue(r["isError"])
        self.assertTrue(result_text(r).startswith("[KEY_FORMAT] TYE_API_KEY_FILE is set but the file could not be "
                                                  "read"))
        # a key that does not look like a ty\e key
        s = self.spawn(key=None, env_extra={"TYE_API_KEY_FILE": common.write_key_file("abc")})
        r = self.build(s)
        self.assertTrue(r["isError"])
        self.assertIn("should start with gx_", result_text(r))
        self.assertEqual(self.fake.count, n)


class TestSuccess(BuildBase):
    def test_T07_success(self):
        s = self.spawn()
        r = self.build(s, {"features": BOX, "name": "my part", "vars": {"L": 5}})
        self.assertFalse(r["isError"], result_text(r))
        sc = r["structuredContent"]
        types = {"fileName": str, "path": str, "folder": str, "bytes": int, "sha256": str, "faces": int,
                 "bodies": int, "buildMs": int, "featureCount": int, "warnings": list, "openInTye": str}
        for k, t in types.items():
            self.assertIsInstance(sc[k], t, k)
        self.assertEqual((sc["faces"], sc["bodies"], sc["buildMs"], sc["featureCount"]), (6, 1, 1234, 1))
        self.assertTrue(os.path.isfile(sc["path"]))
        with open(sc["path"], "rb") as f:
            data = f.read()
        self.assertEqual(data, fake_tye.STEP_BODY)
        self.assertEqual(sc["bytes"], len(data))
        self.assertEqual(sc["sha256"], hashlib.sha256(data).hexdigest())
        self.assertTrue(sc["fileName"].startswith("my_part_"))
        self.assertEqual(os.path.dirname(sc["path"]), s.output_dir)
        text = result_text(r)
        self.assertTrue(text.startswith("Saved %s (" % sc["fileName"]))
        self.assertIn("6 faces, 1 body, built in 1.2 s", text)                      # U-L4 singular
        # 0.1.2 (conformance 5.4): the app address comes first, then the menu path
        self.assertIn("To open it in ty\\e (%s/app), use Import STEP in the CAD workspace" % self.fake.url, text)
        self.assertIn("display mesh", text)                                            # U-L5
        self.assertTrue(text.endswith("\nService: %s" % self.fake.url), text)         # SEC-10
        self.assertEqual(text.count("Service:"), 1)
        self.assertEqual(json.loads(r["content"][1]["text"]), sc)
        # manifest line
        with open(os.path.join(s.output_dir, ".tye-mcp-builds.jsonl"), encoding="utf-8") as f:
            lines = [json.loads(x) for x in f.read().splitlines()]
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["fileName"], sc["fileName"])
        self.assertEqual(lines[0]["sha256"], sc["sha256"])
        self.assertNotIn("features", lines[0])
        # what the fake saw
        req = self.fake.requests[0]
        self.assertEqual((req["method"], req["path"]), ("POST", "/cad/step"))
        self.assertEqual(req["headers"]["Authorization"], "Bearer " + common.FAKE_KEY)
        self.assertEqual(req["headers"]["Content-Type"], "application/json")       # as the /api samples
        self.assertEqual(req["headers"]["User-Agent"], "tye-mcp/0.2.0")
        self.assertEqual(sorted(req["json"]), ["features", "name", "vars"])
        self.assertEqual(req["json"]["features"], BOX)
        self.assertEqual(req["json"]["name"], "my_part")
        self.assertEqual(req["json"]["vars"], {"L": 5})
        # without vars the body has exactly features and name
        time.sleep(0.05)
        self.build(s, {"features": BOX})
        self.assertEqual(sorted(self.fake.requests[1]["json"]), ["features", "name"])
        self.assertEqual(self.fake.requests[1]["json"]["name"], "tye_part")

    def test_T08_recipe_text_sends_features(self):
        s = self.spawn()
        feats = [{"op": "cylinder", "params": {"r": 5, "h": 50, "axis": "z"}, "label": "shank"}]
        recipe = "M10 shank\n<tye-cmd>%s</tye-cmd>\n" % json.dumps({"action": "solid", "features": feats})
        r = self.build(s, {"recipe": recipe})
        self.assertFalse(r["isError"], result_text(r))
        body = self.fake.requests[0]["json"]
        self.assertEqual(body["features"], feats)
        self.assertNotIn("recipe", body)

    def test_T09_never_overwrite(self):
        s = self.spawn()
        os.makedirs(s.output_dir)
        pre = {}
        now = time.time()
        for d in range(0, 6):
            stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now + d))
            p = os.path.join(s.output_dir, "keep_%s.step" % stamp)
            with open(p, "wb") as f:
                f.write(b"user file %d" % d)
            pre[p] = b"user file %d" % d
        r = self.build(s, {"features": BOX, "name": "keep"})
        self.assertFalse(r["isError"], result_text(r))
        self.assertTrue(r["structuredContent"]["fileName"].endswith("_2.step"), r["structuredContent"]["fileName"])
        for p, data in pre.items():
            with open(p, "rb") as f:
                self.assertEqual(f.read(), data)

    def test_T10_unsafe_name_stays_in_folder(self):
        s = self.spawn()
        r = self.build(s, {"features": BOX, "name": "../../evil"})
        self.assertFalse(r["isError"], result_text(r))
        self.assertEqual(os.path.dirname(r["structuredContent"]["path"]), s.output_dir)
        self.assertTrue(r["structuredContent"]["fileName"].startswith("evil_"))
        self.assertEqual(self.fake.requests[0]["json"]["name"], "evil")


class TestErrors(BuildBase):
    CASES = [
        ("F400", fake_tye.F400, 400, "no recipe/features", "Run tye_check_recipe"),
        ("F401", fake_tye.F401, 401, "Invalid API key", "Settings > API"),
        ("F403", fake_tye.F403, 403, "Plan downgraded to Free", "no API access now"),
        ("F422", fake_tye.F422, 422, "build failed", "tye_recipe_guide topic errors"),
        ("F422-LIST", fake_tye.F422_LIST, 422, "body.vars: value is not a valid dict", "Run tye_check_recipe"),
        ("F500", fake_tye.F500, 500, "internal error", "Try again later"),
        ("F502-HTML", fake_tye.F502_HTML, 502, "(an HTML error page from the web server)", "Try again later"),
    ]

    def test_T11_error_statuses(self):
        for label, factory, code, detail, step in self.CASES:
            s = self.spawn()
            self.fake.push(factory())
            r = self.build(s)
            text = result_text(r)
            self.assertTrue(r["isError"], label)
            self.assertNotIn("structuredContent", r)
            self.assertIn("(HTTP %d)" % code, text, label)
            self.assertIn(detail, text, label)
            self.assertIn(step, text, label)
            self.assertEqual(common.step_files(s.output_dir), [], label)
            s.stop()

    def test_T12_429_short_retry_after(self):
        s = self.spawn()
        self.fake.push(fake_tye.F429_RA(1), fake_tye.F200())
        r = self.build(s)
        self.assertFalse(r["isError"], result_text(r))
        self.assertEqual(self.fake.count, 2)

    def test_T12b_429_without_retry_after(self):
        s = self.spawn()
        self.fake.push(fake_tye.F429_NORA(), fake_tye.F200())
        r = self.build(s)
        self.assertFalse(r["isError"], result_text(r))
        self.assertEqual(self.fake.count, 2)

    def test_T13_429_long_retry_after(self):
        s = self.spawn()
        self.fake.push(fake_tye.F429_RA(120))
        r = self.build(s)
        self.assertTrue(r["isError"])
        self.assertIn("Wait 120 seconds before the next build", result_text(r))
        self.assertEqual(self.fake.count, 1)
        r = self.build(s)
        self.assertTrue(r["isError"])
        self.assertIn("because ty\\e asked to wait (HTTP 429)", result_text(r))
        self.assertEqual(self.fake.count, 1)

    def test_T14_429_ban(self):
        s = self.spawn()
        self.fake.push(fake_tye.F429_BAN())
        r = self.build(s)
        text = result_text(r)
        self.assertTrue(r["isError"])
        self.assertTrue(text.startswith("[ADDRESS_BLOCKED] ty\\e has blocked requests from this network address "
                                        "(HTTP 429). Builds are paused until "), text)
        r = self.build(s)
        self.assertTrue(result_text(r).startswith("[ADDRESS_BLOCKED] Builds are paused until"), result_text(r))
        self.assertEqual(self.fake.count, 1)

    def test_T15_503(self):
        s = self.spawn()
        self.fake.push(fake_tye.F503(), fake_tye.F503())
        r = self.build(s)
        self.assertTrue(r["isError"])
        self.assertIn("busy (HTTP 503), also after one retry", result_text(r))
        self.assertEqual(self.fake.count, 2)
        s2 = self.spawn()
        self.fake.push(fake_tye.F503(), fake_tye.F200())
        r = self.build(s2)
        self.assertFalse(r["isError"], result_text(r))
        self.assertEqual(self.fake.count, 4)

    def test_T16_timeout(self):
        s = self.spawn(timescale="0.01")       # the budget is measured: 120 s at 0.01 is 1.2 s
        self.fake.push(fake_tye.FSLOW(4))
        t = time.monotonic()
        r = self.build(s)
        self.assertTrue(r["isError"])
        self.assertIn("longer than 120 seconds", result_text(r))
        self.assertLess(time.monotonic() - t, common.wait_s(3.5))
        self.assertEqual(common.step_files(s.output_dir), [])

    def test_T17_refused(self):
        sk = socket.socket()
        sk.bind(("127.0.0.1", 0))
        port = sk.getsockname()[1]
        sk.close()
        s = self.spawn(base_url="http://127.0.0.1:%d" % port)
        r = self.build(s)
        self.assertTrue(r["isError"])
        self.assertTrue(result_text(r).startswith("[UNREACHABLE] Could not reach ty\\e at http://127.0.0.1:%d. " % port),
                        result_text(r))
        self.assertIn("The key was not sent.", result_text(r))

    def test_T18_redirect_not_followed(self):
        other = fake_tye.FakeTye()
        self.addCleanup(other.stop)
        s = self.spawn()
        self.fake.push(fake_tye.F302(other.url + "/cad/step"))
        r = self.build(s)
        self.assertTrue(r["isError"])
        self.assertIn("redirect (HTTP 302)", result_text(r))
        self.assertEqual(other.count, 0)

    def test_T19_200_not_step(self):
        s = self.spawn()
        self.fake.push(fake_tye.F200_HTML())
        r = self.build(s)
        self.assertTrue(r["isError"])
        self.assertIn("not a STEP file", result_text(r))
        self.assertEqual(common.step_files(s.output_dir), [])

    def test_T20_too_big(self):
        s = self.spawn()
        self.fake.push(fake_tye.FBIG())
        r = self.build(s)
        self.assertTrue(r["isError"])
        self.assertIn("larger than 32 MiB", result_text(r))
        self.assertEqual(common.step_files(s.output_dir), [])

    def test_T21_checker_errors_not_sent(self):
        s = self.spawn()
        r = self.build(s, {"features": BOX + [{"op": "cut", "inputs": [0]}]})
        self.assertTrue(r["isError"])
        self.assertTrue(result_text(r).startswith("[RECIPE_INVALID] Not sent: the recipe has 1 errors."))
        self.assertIn("C-BOOL-2", result_text(r))
        self.assertEqual(self.fake.count, 0)
        lim = os.path.join(s.state_dir, "limits.json")
        if os.path.exists(lim):
            with open(lim) as f:
                self.assertEqual(json.load(f)["requests"], [])

    def test_T22_key_echo_masked(self):
        s = self.spawn()
        self.fake.push(fake_tye.FKEYECHO(common.FAKE_KEY))
        r = self.build(s)
        self.assertIn("[key]", result_text(r))
        self.assertNotIn(common.FAKE_KEY, json.dumps(r))

    def test_T23_daily_limit(self):
        s = self.spawn()
        self.fake.push(fake_tye.F429_DAILY())
        r = self.build(s)
        self.assertTrue(r["isError"])
        self.assertIn("daily limit (HTTP 429)", result_text(r))
        self.assertTrue(result_text(r).startswith("[QUOTA_DAILY] "), result_text(r))
        r = self.build(s)
        self.assertTrue(result_text(r).startswith("[QUOTA_DAILY] Building is paused until"), result_text(r))
        self.assertEqual(self.fake.count, 1)


class TestBadConfig(BuildBase):
    def test_bad_output_dir(self):
        s = self.spawn(output_dir="relative/folder")
        r = self.build(s)
        self.assertTrue(r["isError"])
        self.assertIn("TYE_OUTPUT_DIR must be an absolute path", result_text(r))
        self.assertEqual(self.fake.count, 0)

    def test_output_dir_is_a_file(self):
        p = common.fresh_dir("afile")
        with open(p, "w") as f:
            f.write("x")
        s = self.spawn(output_dir=p)
        r = self.build(s)
        self.assertTrue(r["isError"])
        self.assertTrue(result_text(r).startswith("[OUTPUT_UNWRITABLE] This computer could not write to %s (" % p),
                        result_text(r))
        self.assertIn("Nothing was sent to ty\\e.", result_text(r))
        self.assertEqual(self.fake.count, 0)


if __name__ == "__main__":
    unittest.main()
