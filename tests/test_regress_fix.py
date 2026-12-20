"""0.1.2 regression tests (findings of the 0.1.2 verify reviews v_regress, v_mcpb and v_use:
R1, R2, R4, F2, H1, M1, M2, M3, L1-L9). Offline: every request goes to the fake /cad/step on
127.0.0.1, in this process or in a guarded server process."""

import json
import os
import re
import time
import unittest

import common
import fake_tye
from stdio_client import ServerProcess, result_text

BOX = {"op": "box", "params": {"dx": 80, "dy": 60, "dz": 12}, "label": "plate"}


def chk(features, **kw):
    return common.server_module().check_recipe(features=features, **kw)


def codes(report, kind="errors"):
    return [x["code"] for x in report[kind]]


def issue(report, code, kind="errors"):
    for x in report[kind]:
        if x["code"] == code:
            return x
    raise AssertionError("%s not in %s: %s" % (code, kind, json.dumps(report)[:800]))


def tapped(cx, cy, origin, normal, **extra):
    p = {"size": "M6", "type": "tapped", "depth": 10, "cx": cx, "cy": cy,
         "onPlane": {"origin": origin, "normal": normal}}
    p.update(extra)
    return {"op": "holeStd", "inputs": [0], "params": p}


def guide(topic):
    with open(os.path.join(common.GUIDE, topic + ".md"), encoding="utf-8") as f:
        return f.read()


def builder(base, extra_env=None):
    m = common.server_module()
    env = {"TYE_BASE_URL": base, "TYE_API_KEY_FILE": common.write_key_file(),
           "TYE_OUTPUT_DIR": common.fresh_dir("out"), "TYE_STATE_DIR": common.fresh_dir("state"),
           "TYE_MCP_TEST_TIMESCALE": common.BUILD_SCALE, "TYE_BUILD_TIMEOUT_S": "120"}
    env.update(extra_env or {})
    for k, v in list(env.items()):
        if v is None:
            del env[k]
    cfg = m.Config(env)
    return m, cfg, m.Builder(cfg, m.Limiter(cfg))


# ---------------------------------------------------------------------------------------------
# H1: a tapped holeStd on onPlane is built at the plane origin
# ---------------------------------------------------------------------------------------------

class TestH1TapPlane(unittest.TestCase):
    def test_H1_tapped_on_plane_with_cx_cy_is_an_error_with_the_origin(self):
        r = chk([BOX, tapped(10, 10, [0, 0, 12], [0, 0, 1])])
        x = issue(r, "C-TAP-PLANE")
        self.assertFalse(r["ok"])
        self.assertEqual(x["where"], "features[1].params.cx")
        self.assertIn("Here: origin [10, 10, 12].", x["fix"])
        # the side-face example of topic placement: normal +X, local x = -Z, local y = +Y
        r = chk([{"op": "box", "params": {"dx": 80, "dy": 50, "dz": 30}},
                 tapped(-15, 25, [80, 0, 0], [1, 0, 0])])
        self.assertIn("Here: origin [80, 25, 15].", issue(r, "C-TAP-PLANE")["fix"])
        # -Y face: local x = +X, local y = +Z
        r = chk([BOX, tapped(5, 6, [0, 0, 0], [0, -2, 0])])
        self.assertIn("Here: origin [5, 0, 6].", issue(r, "C-TAP-PLANE")["fix"])
        # only cy set
        r = chk([BOX, tapped(0, 7, [0, 0, 12], [0, 0, 1])])
        self.assertEqual(issue(r, "C-TAP-PLANE")["where"], "features[1].params.cy")

    def test_H1_other_forms(self):
        # a slanted normal: no computed origin, the rule is named
        r = chk([BOX, tapped(3, 4, [0, 0, 12], [0, 1, 1])])
        self.assertIn("origin + cx * local x + cy * local y", issue(r, "C-TAP-PLANE")["fix"])
        # a formula cx: no computed origin
        r = chk([BOX, tapped("=a", 0, [0, 0, 12], [0, 0, 1])], vars={"a": 5})
        self.assertNotIn("Here:", issue(r, "C-TAP-PLANE")["fix"])
        # an explicit frame
        f = {"op": "holeStd", "inputs": [0], "params": {"size": "M6", "type": "tap", "depth": 10, "cx": 5,
                                                        "frame": {"o": [0, 0, 12], "rot": {"ax": [0, 0, 1], "ang": 0}}}}
        self.assertIn("frame origin", issue(chk([BOX, f]), "C-TAP-PLANE")["fix"])

    def test_H1_not_raised_when_right(self):
        ok = chk([BOX, tapped(0, 0, [10, 10, 12], [0, 0, 1])])
        self.assertTrue(ok["ok"], json.dumps(ok))
        self.assertEqual(codes(ok, "warnings"), ["C-HEAVY"])
        # clearance holes keep cx / cy on a plane; a tapped hole without onPlane keeps them too
        cl = tapped(10, 10, [0, 0, 12], [0, 0, 1])
        cl["params"]["type"] = "clearance"
        self.assertNotIn("C-TAP-PLANE", codes(chk([BOX, cl])))
        world = {"op": "holeStd", "inputs": [0], "params": {"size": "M6", "type": "tapped", "depth": 10,
                                                            "cx": 10, "cy": 10, "z": 2}}
        self.assertNotIn("C-TAP-PLANE", codes(chk([BOX, world])))

    def test_H1_v_use_part5_recipes(self):
        """The usability review's part 5: round 2 (cx/cy on one plane) is refused, round 3 passes."""
        bad = [BOX] + [dict(tapped(x, y, [0, 0, 12], [0, 0, 1]), inputs=[i])
                       for i, (x, y) in enumerate([(10, 10), (70, 10), (10, 50), (70, 50)])]
        r = chk(bad)
        self.assertEqual(codes(r).count("C-TAP-PLANE"), 4)
        good = [BOX] + [dict(tapped(0, 0, [x, y, 12], [0, 0, 1]), inputs=[i])
                        for i, (x, y) in enumerate([(10, 10), (70, 10), (10, 50), (70, 50)])]
        r = chk(good)
        self.assertTrue(r["ok"], json.dumps(r))
        self.assertEqual(codes(r, "warnings"), ["C-HEAVY"])
        self.assertIn("4 real threads", issue(r, "C-HEAVY", "warnings")["message"])

    def test_H1_C_TAP_TOP_fix_gives_z_first(self):
        f = {"op": "holeStd", "inputs": [0], "params": {"size": "M8", "type": "tapped", "cx": 20, "cy": 20,
                                                        "depth": 12, "top": 20}}
        fix = issue(chk([BOX, f]), "C-TAP-TOP")["fix"]
        self.assertTrue(fix.startswith("Remove top and set z = top - depth. Here: z = 8."), fix)
        self.assertIn("cx = cy = 0", fix)

    def test_H1_guide_text(self):
        pl = guide("placement")
        self.assertNotIn("onPlane works for every type, tapped included.", pl)
        self.assertIn("A TAPPED hole on onPlane is built at origin", pl)
        self.assertIn("C-TAP-PLANE", guide("errors"))
        ex = guide("examples")
        self.assertIn("plate_80x60x12_4xM6", ex)


# ---------------------------------------------------------------------------------------------
# M1: patterns of cut-out bodies
# ---------------------------------------------------------------------------------------------

class TestM1Patterns(unittest.TestCase):
    def hole(self, op="hole", **p):
        params = {"dia": 8, "depth": 12, "cx": 40, "cy": 0}
        if op == "holeStd":
            params = {"size": "M8", "type": "clearance", "depth": 12, "cx": 40, "cy": 0}
        params.update(p)
        return {"op": op, "inputs": [0], "params": params}

    def test_M1_errors(self):
        circ = {"op": "patternCircular", "inputs": [1], "params": {"count": 6, "angle": 360}}
        lin = {"op": "patternLinear", "inputs": [1], "params": {"count": 3, "dx": 10}}
        r = chk([BOX, self.hole("holeStd"), circ])
        self.assertIn("C-PATTERN-CUT", codes(r))
        self.assertIn("patternCircular of a holeStd", issue(r, "C-PATTERN-CUT")["message"])
        self.assertIn("C-PATTERN-CUT", codes(chk([BOX, self.hole("holeStd"), lin])))
        self.assertIn("C-PATTERN-CUT", codes(chk([BOX, self.hole(), lin])))
        cut = {"op": "cutExtrude", "inputs": [0], "params": {"points": [[0, 0], [5, 0], [5, 5]], "depth": 3}}
        self.assertIn("C-PATTERN-CUT", codes(chk([BOX, cut, lin])))
        # a hole at the origin is not rewritten by ty\e, so its pattern fills the hole back in
        self.assertIn("C-PATTERN-CUT", codes(chk([BOX, self.hole(cx=0, cy=0), circ])))
        # a boolean cut, a cutExtrude given as a wire
        cyl = {"op": "cylinder", "params": {"r": 3, "h": 20, "x": 40}}
        self.assertIn("C-PATTERN-CUT", codes(chk([BOX, cyl, {"op": "cut", "inputs": [0, 1]},
                                                  dict(circ, inputs=[2])])))
        wire = {"op": "cutExtrude", "inputs": [0], "params": {"wire": [{"a": [0, 0], "b": [5, 0]}], "depth": 3}}
        self.assertIn("C-PATTERN-CUT", codes(chk([BOX, wire, circ])))

    def test_M1_rewritten_circular_is_a_warning_and_plain_patterns_pass(self):
        circ = {"op": "patternCircular", "inputs": [1], "params": {"count": 6, "angle": 360}}
        r = chk([BOX, self.hole(), circ])
        self.assertTrue(r["ok"])
        self.assertIn("about the world Z axis through (0, 0)", issue(r, "C-PATTERN-REWRITE", "warnings")["message"])
        cut = {"op": "cutExtrude", "inputs": [0], "params": {"points": [[30, 0], [35, 0], [35, 5]], "depth": 3}}
        self.assertIn("C-PATTERN-REWRITE", codes(chk([BOX, cut, circ]), "warnings"))
        # a pattern of a solid (no cut) is fine
        boss = [{"op": "cylinder", "params": {"r": 3, "h": 5, "x": 40}},
                {"op": "patternCircular", "inputs": [0], "params": {"count": 6, "angle": 360}}]
        r = chk(boss)
        self.assertTrue(r["ok"])
        self.assertEqual(r["warnings"], [])


# ---------------------------------------------------------------------------------------------
# M2: tapThread / extThread placement and params
# ---------------------------------------------------------------------------------------------

class TestM2Threads(unittest.TestCase):
    def test_M2_no_x_y_is_named(self):
        r = chk([BOX, {"op": "tapThread", "inputs": [0], "params": {"D": 6, "L": 10, "pitch": 1}}])
        hint = [x for x in r["warnings"] if x["code"] == "C-REQ-HINT"]
        self.assertEqual(len(hint), 1, json.dumps(r))
        self.assertIn("tapThread has no x or y", hint[0]["message"])
        self.assertIn("world origin", hint[0]["message"])
        self.assertIn("holeStd type tapped", hint[0]["fix"])
        r = chk([BOX, {"op": "extThread", "inputs": [0], "params": {"D": 6, "L": 10, "pitch": 1, "x": 5}}])
        self.assertIn("extThread has no y", issue(r, "C-REQ-HINT", "warnings")["message"])

    def test_M2_placed_threads_and_params(self):
        r = chk([BOX, {"op": "tapThread", "inputs": [0], "params": {"D": 6, "L": 10, "pitch": 1, "x": 10, "y": 10, "z": 2}}])
        self.assertEqual(codes(r, "warnings"), ["C-HEAVY"])
        r = chk([BOX, {"op": "tapThread", "inputs": [0], "params": {"D": 6, "L": 10, "pitch": 1,
                                                                     "frame": {"o": [1, 2, 3]}}}])
        self.assertNotIn("C-REQ-HINT", codes(r, "warnings"))
        # bore is in the grammar text but the build code does not pass it; size hints
        r = chk([BOX, {"op": "tapThread", "inputs": [0], "params": {"x": 1, "y": 1, "bore": 0}}])
        warn = codes(r, "warnings")
        self.assertIn("C-PARAM-UNKNOWN", warn)
        self.assertEqual(warn.count("C-REQ-HINT"), 3)            # D, L and pitch
        self.assertIn("tapThread  {D, L, pitch, x, y, z?}", guide("operations"))
        self.assertIn("axis +Z through (x, y)", guide("operations"))


# ---------------------------------------------------------------------------------------------
# M3 + L1: edit-only ops are errors; rounded corners come from cornerR
# ---------------------------------------------------------------------------------------------

class TestM3EditOnly(unittest.TestCase):
    def test_M3_errors(self):
        r = chk([BOX, {"op": "fillet", "inputs": [0], "params": {"faceId": 3, "radius": 6}}])
        self.assertIn("C-SELECTOR", codes(r))
        self.assertIn("C-NOPICK", codes(r))
        self.assertFalse(r["ok"])
        r = chk([BOX, {"op": "fillet", "inputs": [0], "params": {"r": 6}}])
        self.assertIn("C-NOPICK", codes(r))
        self.assertIn("fillet is missing radius.", [x["message"] for x in r["errors"]])
        self.assertEqual(issue(r, "C-PARAM-UNKNOWN", "warnings")["fix"], "Did you mean radius?")
        for op, p in (("shell", {"thickness": 2}), ("chamferEdge", {"distance": 1}),
                      ("filletEdgeVar", {"r1": 1, "r2": 2})):
            self.assertIn("C-NOPICK", codes(chk([BOX, {"op": op, "inputs": [0], "params": p}])), op)
        self.assertIn("cornerR", issue(r, "C-NOPICK")["fix"])

    def test_M3_build_refuses_without_sending(self):
        fake = fake_tye.FakeTye()
        self.addCleanup(fake.stop)
        m, cfg, b = builder(fake.url)
        res = b.run({"features": [BOX, {"op": "fillet", "inputs": [0], "params": {"faceId": 3, "radius": 6}}]},
                    m.Call(1, common.MODERN))
        self.assertTrue(res.is_error)
        self.assertIn("C-NOPICK", res.text)
        self.assertEqual(fake.count, 0)

    def test_L1_one_answer_for_rounded_corners(self):
        self.assertNotIn("a few points along each arc", guide("overview"))
        self.assertNotIn("a few points along each arc", guide("operations"))
        self.assertIn("cornerR", guide("overview"))
        with open(os.path.join(common.EXAMPLES, "bracket_holes_fillets.json"), encoding="utf-8") as f:
            ex = json.load(f)
        self.assertIn("cornerR", ex["features"][0]["params"])
        r = chk(ex["features"])
        self.assertTrue(r["ok"])
        self.assertEqual(r["warnings"], [])


# ---------------------------------------------------------------------------------------------
# L2 cornerR cap, L3 cut sign, L4 threads are slow
# ---------------------------------------------------------------------------------------------

class TestLowCheckerItems(unittest.TestCase):
    L = [[0, 0], [44, 0], [44, 6], [6, 6], [6, 44], [0, 44]]

    def test_L2_corner_radius_cap(self):
        r = chk([{"op": "extrude", "params": {"points": self.L, "height": 100, "cornerR": 30}}])
        x = issue(r, "C-CORNER-R", "warnings")
        self.assertIn("corner 0: 30 -> 21.56", x["message"])
        self.assertIn("(and 3 more)", x["message"])
        # the root fillet of the L-angle (corner 3, concave) fits: no warning
        r = chk([{"op": "extrude", "params": {"points": [[0, 0], [50, 0], [50, 6], [6, 6], [6, 50], [0, 50]],
                                              "height": 100, "cornerR": [0, 0, 0, 6, 0, 0]}}])
        self.assertEqual(r["warnings"], [])
        # mirror and offset change the profile first: not checked
        r = chk([{"op": "extrude", "params": {"points": self.L, "height": 10, "cornerR": 30, "offset": 1}}])
        self.assertNotIn("C-CORNER-R", codes(r, "warnings"))
        self.assertIn("49% of the shorter edge", guide("operations"))

    def test_L3_cut_sign(self):
        cut = {"op": "cutExtrude", "inputs": [0], "params": {"points": [[0, 0], [10, 0], [10, 10]], "depth": 4,
                                                             "onPlane": {"origin": [0, 0, 12], "normal": [0, 0, 1]}}}
        r = chk([BOX, cut])
        self.assertTrue(r["ok"])
        self.assertIn("(here -4)", issue(r, "C-CUT-SIGN", "warnings")["fix"])
        cut["params"]["depth"] = -4
        self.assertNotIn("C-CUT-SIGN", codes(chk([BOX, cut]), "warnings"))
        del cut["params"]["onPlane"]
        cut["params"]["depth"] = 4
        self.assertNotIn("C-CUT-SIGN", codes(chk([BOX, cut]), "warnings"))

    def test_L4_threads_are_heavy(self):
        m = common.server_module()
        feats = [BOX, {"op": "holeStd", "inputs": [0], "params": {"size": "M6", "type": "tapped", "depth": 10,
                                                                  "cx": 10, "cy": 10, "z": 2}},
                 {"op": "extThread", "inputs": [1], "params": {"D": 6, "L": 10, "pitch": 1, "x": 1, "y": 1}}]
        x = issue(chk(feats), "C-HEAVY", "warnings")
        self.assertIn("2 real threads", x["message"])
        self.assertEqual(m.heavy_ops(feats), ["tapped holeStd", "extThread"])
        m, cfg, b = builder("http://127.0.0.1:9")
        t = b._timeout_result(type("C", (), {"heavy": m.heavy_ops(feats)})())["text"]
        self.assertIn("tapped holeStd, extThread can take several minutes", t)


# ---------------------------------------------------------------------------------------------
# L5 bodies hint, L6 and L7 errors-guide texts, L8 ready line, L9 vars schema text
# ---------------------------------------------------------------------------------------------

class TestTexts(unittest.TestCase):
    def test_L5_two_bodies_get_a_hint(self):
        fake = fake_tye.FakeTye()
        self.addCleanup(fake.stop)
        m, cfg, b = builder(fake.url)
        two = fake_tye.F200()
        two.headers = [(k, "2" if k == "X-Tye-Bodies" else v) for k, v in two.headers]
        fake.push(two, fake_tye.F200())
        res = b.run({"features": [BOX]}, m.Call(1, common.MODERN))
        self.assertFalse(res.is_error, res.text)
        self.assertIn("ty\\e reports 2 bodies. If this should be one part", res.text)
        time.sleep(0.2)
        res = b.run({"features": [BOX]}, m.Call(2, common.MODERN))
        self.assertFalse(res.is_error, res.text)
        self.assertNotIn("reports 1 bodies", res.text)
        self.assertNotIn("If this should be one part", res.text)

    def test_L6_L7_errors_guide(self):
        e = guide("errors")
        self.assertIn("Settings > Extensions > tye CAD (local) > Configure", e)
        self.assertNotIn("A success resets it.", e)
        self.assertIn("two successful builds in a row", e)

    def test_L8_ready_line_names_a_missing_key_file(self):
        m = common.server_module()
        missing = os.path.join(common.fresh_dir("keys"), "api_key.txt.txt")
        self.assertEqual(m.key_source_detail({"TYE_API_KEY_FILE": missing}), "file (not found)")
        self.assertEqual(m.key_source_detail({"TYE_API_KEY_FILE": common.write_key_file()}), "file")
        self.assertEqual(m.key_source_detail({"TYE_API_KEY": "x"}), "env")
        self.assertEqual(m.key_source_detail({}), "missing")
        s = ServerProcess("http://127.0.0.1:9", key=None, env_extra={"TYE_API_KEY_FILE": missing},
                          name=self.id())
        self.addCleanup(s.stop)
        s.call("tye_recipe_guide", {})
        self.assertIn("key: file (not found),", s.stderr_text())
        self.assertFalse(os.path.exists(missing))

    def test_L9_vars_schema_text(self):
        m = common.server_module()
        d = m.VARS_SCHEMA["description"]
        self.assertIn("true or false", d)
        self.assertIn("formula", d)


# ---------------------------------------------------------------------------------------------
# F2: "null" / "undefined" output folder from the extension host
# ---------------------------------------------------------------------------------------------

class TestF2NullFolder(unittest.TestCase):
    def test_F2_units(self):
        m = common.server_module()
        for raw in ("null", "undefined", " null ", "${user_config.output_dir}", "", "  "):
            self.assertIsNone(m.env_value({"X": raw}, "X"), raw)
        self.assertEqual(m.env_value({"X": "D:\\nullity"}, "X"), "D:\\nullity")
        cfg = m.Config({"TYE_OUTPUT_DIR": "null", "TYE_MCPB": "1", "TYE_STATE_DIR": common.fresh_dir("state")})
        self.assertIsNone(cfg.output_error)
        self.assertTrue(cfg.output_dir.endswith("tye-parts"))
        self.assertTrue(cfg.output_placeholder)
        cfg = m.Config({"TYE_OUTPUT_DIR": "parts", "TYE_MCPB": "1", "TYE_STATE_DIR": common.fresh_dir("state")})
        self.assertIn("choose tye CAD (local), then Configure.", cfg.output_error)
        self.assertNotIn("TYE_OUTPUT_DIR", cfg.output_error)
        cfg = m.Config({"TYE_OUTPUT_DIR": "parts", "TYE_STATE_DIR": common.fresh_dir("state")})
        self.assertEqual(cfg.output_error, "TYE_OUTPUT_DIR must be an absolute path")

    def test_F2_extension_relative_folder_names_the_setting(self):
        fake = fake_tye.FakeTye()
        self.addCleanup(fake.stop)
        m, cfg, b = builder(fake.url, {"TYE_OUTPUT_DIR": "parts", "TYE_MCPB": "1", "TYE_API_KEY_FILE": None,
                                       "TYE_API_KEY": common.FAKE_KEY})
        res = b.run({"features": [BOX]}, m.Call(1, common.MODERN))
        self.assertTrue(res.is_error)
        self.assertIn("Pick the folder with Browse.", res.text)
        self.assertEqual(fake.count, 0)


# ---------------------------------------------------------------------------------------------
# R1: the ledger survives a 0.1.1 server on the same computer
# ---------------------------------------------------------------------------------------------

# The keys 0.1.1 writes to limits.json (its fresh_state, 0.1.1 tye_mcp_server.py:1753).
V011_KEYS = ("v", "requests", "outcomes", "consecutiveFailures", "pausedUntil", "pauseReason",
             "lastRequestEnd", "trips", "keyRefusals", "salt", "day", "dayBytes")


class TestR1Ledger(unittest.TestCase):
    def limiter(self, state=None):
        m = common.server_module()
        cfg = m.Config({"TYE_STATE_DIR": state or common.fresh_dir("state"), "TYE_BASE_URL": "http://127.0.0.1:9"})
        return m, cfg, m.Limiter(cfg)

    def test_R1_ledger_file_and_a_011_rewrite(self):
        m, cfg, lim = self.limiter()

        def seed(st, now):
            for k in range(10):
                m.record_sent(st, now - 100 + k, True)
            st["tripReason"] = "B"
            st["trips"] = 2
        lim.update(seed)
        with open(os.path.join(cfg.state_dir, "limits.json"), encoding="utf-8") as f:
            limits = json.load(f)
        with open(os.path.join(cfg.state_dir, m.LEDGER_FILE), encoding="utf-8") as f:
            ledger = json.load(f)
        self.assertNotIn("sent", limits)
        self.assertNotIn("tripReason", limits)
        self.assertEqual((len(ledger["sent"]), ledger["tripReason"], ledger["v"]), (10, "B", 1))
        # a 0.1.1 call rewrites limits.json with its own keys only
        with open(os.path.join(cfg.state_dir, "limits.json"), "w", encoding="ascii") as f:
            json.dump(dict((k, limits.get(k)) for k in V011_KEYS), f)
        st = lim.update(lambda st, now: json.loads(json.dumps(st)))
        self.assertEqual(len(st["sent"]), 10)
        self.assertEqual(st["tripReason"], "B")
        refusal = lim.update(lambda st, now: m.admission_refusal(st, now, cfg.s(m.WINDOW_S)))
        self.assertIn("10 of the last 10 requests", refusal)

    def test_R1_migration_and_corrupt_ledger(self):
        m, cfg, lim = self.limiter(common.fresh_dir("state", create=True))
        now = time.time()
        seed = {"v": 1, "sent": [{"t": now - 5, "e": True}], "tripReason": "A", "salt": "0" * 32}
        with open(os.path.join(cfg.state_dir, "limits.json"), "w", encoding="ascii") as f:
            json.dump(seed, f)                       # written before this round: no ledger.json yet
        st = lim.update(lambda st, now: json.loads(json.dumps(st)))
        self.assertEqual((len(st["sent"]), st["tripReason"]), (1, "A"))
        self.assertTrue(os.path.isfile(os.path.join(cfg.state_dir, m.LEDGER_FILE)))
        with open(os.path.join(cfg.state_dir, m.LEDGER_FILE), "wb") as f:
            f.write(b"[" * 100000)
        logged = []
        orig = m.log
        m.log = logged.append
        try:
            st = lim.update(lambda st, now: json.loads(json.dumps(st)))
        finally:
            m.log = orig
        self.assertEqual((st["sent"], st["tripReason"]), ([], ""))
        self.assertIn("ledger.json was corrupt; starting fresh", logged)

    def test_R1_unchanged_files_are_not_rewritten(self):
        """R1 cost: an update that changes nothing writes nothing; one that changes only the ledger
        rewrites only ledger.json (a rewrite is a tmp + replace, so the file id changes)."""
        m, cfg, lim = self.limiter()
        lim.update(lambda st, now: m.record_sent(st, now, False))
        lim.update(lambda st, now: None)        # the first load adds the salt and writes 0 as 0.0
        led, lims = os.path.join(cfg.state_dir, m.LEDGER_FILE), os.path.join(cfg.state_dir, "limits.json")
        ids = (os.stat(led).st_ino, os.stat(lims).st_ino)
        lim.update(lambda st, now: None)
        self.assertEqual((os.stat(led).st_ino, os.stat(lims).st_ino), ids)
        lim.update(lambda st, now: st.__setitem__("tripReason", "A"))
        self.assertNotEqual(os.stat(led).st_ino, ids[0])
        self.assertEqual(os.stat(lims).st_ino, ids[1])
        st = lim.update(lambda st, now: json.loads(json.dumps(st)))
        self.assertEqual((len(st["sent"]), st["tripReason"]), (1, "A"))

    def test_R1_process_keeps_budget_after_011_rewrite(self):
        """A real server process refuses on a seeded ledger even after limits.json was rewritten in
        the 0.1.1 shape; nothing is sent."""
        fake = fake_tye.FakeTye()
        self.addCleanup(fake.stop)
        state = common.fresh_dir("state", create=True)
        now = time.time()
        with open(os.path.join(state, "ledger.json"), "w", encoding="ascii") as f:
            json.dump({"v": 1, "sent": [{"t": now - 60 + i, "e": True} for i in range(10)], "tripReason": "B"}, f)
        with open(os.path.join(state, "limits.json"), "w", encoding="ascii") as f:
            json.dump({"v": 1, "requests": [], "outcomes": [], "consecutiveFailures": 0, "pausedUntil": 0,
                       "pauseReason": "", "lastRequestEnd": 0, "trips": 0, "keyRefusals": [],
                       "salt": "0" * 32, "day": "", "dayBytes": 0}, f)
        s = ServerProcess(fake.url, state_dir=state, name=self.id())
        self.addCleanup(s.stop)
        r = s.call("tye_build_step", {"features": [BOX]}, timeout=20)["result"]
        self.assertTrue(r["isError"])
        self.assertIn("10 of the last 10 requests this computer sent to ty\\e in 24 hours failed", result_text(r))
        self.assertEqual(fake.count, 0)


# ---------------------------------------------------------------------------------------------
# R2: checks inside a JSON-RPC batch
# ---------------------------------------------------------------------------------------------

class TestR2BatchChecks(unittest.TestCase):
    def test_R2_batch_checks_are_capped(self):
        from test_regress_a11 import session, line
        m, s, w = session()
        s.handle_line(line({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                            "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                                       "clientInfo": {"name": "t", "version": "1"}}}))
        big = [{"op": "box", "params": dict([("dx", 1), ("dy", 1), ("dz", 1)] +
                                            [("p%d" % i, "x" * 20) for i in range(9000)])}]
        size = m._json_size({"features": big})
        self.assertGreater(size, 256 * 1024)
        self.assertLess(size, 512 * 1024)
        calls = [{"jsonrpc": "2.0", "id": 10 + k, "method": "tools/call",
                  "params": {"name": "tye_check_recipe", "arguments": {"features": big}}} for k in range(3)]
        calls.append({"jsonrpc": "2.0", "id": 20, "method": "tools/call",
                      "params": {"name": "tye_check_recipe", "arguments": {"features": [BOX]}}})
        t = time.monotonic()
        s.handle_line(line(calls))
        took = time.monotonic() - t
        batch = [x for x in w.msgs if isinstance(x, list)][0]
        by_id = dict((x["id"], x["result"]) for x in batch)
        self.assertEqual(sorted(by_id), [10, 11, 12, 20])
        self.assertFalse(by_id[10]["isError"])
        for k in (11, 12):
            self.assertTrue(by_id[k]["isError"])
            self.assertIn("more than 512 KiB", by_id[k]["content"][0]["text"])
        self.assertFalse(by_id[20]["isError"])              # a small check still fits
        self.assertLess(took, 10.0)
        # the next batch starts with a fresh budget
        s.handle_line(line(calls[:1]))
        batch2 = [x for x in w.msgs if isinstance(x, list)][1]
        self.assertFalse(batch2[0]["result"]["isError"])


# ---------------------------------------------------------------------------------------------
# R4: the manifest is never created through a link
# ---------------------------------------------------------------------------------------------

class TestR4ManifestCreate(unittest.TestCase):
    def test_R4_create_and_append(self):
        m = common.server_module()
        folder = common.fresh_dir("out", create=True)
        m.append_manifest(folder, {"a": 1})
        m.append_manifest(folder, {"a": 2})
        with open(os.path.join(folder, m.MANIFEST_NAME), "rb") as f:
            self.assertEqual(f.read(), b'{"a":1}\n{"a":2}\n')

    def test_R4_dangling_link_raced_in_creates_nothing(self):
        m = common.server_module()
        folder = common.fresh_dir("out", create=True)
        victim = os.path.join(common.fresh_dir("victim", create=True), "created_by_link.txt")
        link = os.path.join(folder, m.MANIFEST_NAME)
        try:
            os.symlink(victim, link)
        except (OSError, NotImplementedError) as e:
            self.skipTest("cannot create a symbolic link here (%s)" % e)
        real_islink = os.path.islink
        os.path.islink = lambda p: False                   # the race: the link appears after the check
        try:
            with self.assertRaises(OSError):
                m.append_manifest(folder, {"a": 1})
        finally:
            os.path.islink = real_islink
        self.assertFalse(os.path.exists(victim))           # 0.1.2 before this round created it (empty)
        with self.assertRaises(OSError) as cm:              # without the race: refused by name
            m.append_manifest(folder, {"a": 1})
        self.assertIn("link", str(cm.exception))
        self.assertFalse(os.path.exists(victim))


# ---------------------------------------------------------------------------------------------
# F1, F3, F4, F6: documents and bundle metadata
# ---------------------------------------------------------------------------------------------

class TestDocsAndManifest(unittest.TestCase):
    def read(self, name):
        with open(common.pkg_path(name), encoding="utf-8") as f:
            return f.read()

    def test_F1_F3_docs(self):
        # G1.5: the 0.1.3 checks read the public 0.2.0 docs set (README, QUICKSTART and docs/). The 0.1.3
        # fallback bundle (-noruntime) is internal in 0.2.0, so the public docs must not name it; the
        # fallback they name is the manual config with the full path of Python (F1). F2 and F3 stay.
        qs = self.read("QUICKSTART.md")
        parts = [self.read("README.md"), qs]
        for root, dirs, files in os.walk(os.path.join(common.PKG, "docs")):
            dirs[:] = sorted(d for d in dirs if d != "th")
            for f in sorted(files):
                if f.endswith(".md"):
                    with open(os.path.join(root, f), encoding="utf-8") as fh:
                        parts.append(fh.read())
        docs = " ".join(" ".join(parts).split())
        self.assertNotIn("noruntime", docs)
        self.assertIn("## Manual setup (fallback)", self.read("docs/install/claude-desktop.md"))
        self.assertIn("use the full path of Python instead", docs)
        for text in (qs, docs):
            self.assertIn("Add python.exe to PATH", text)
        self.assertIn("[Errno 2]", docs)
        self.assertIn("tools/build_release.py --draft", self.read("docs/BUILDING.md"))
        # R1: a hand-made 0.1.x entry is removed before the new one is added
        self.assertIn("claude mcp remove tye", docs)
        self.assertIn("If you set up tye-mcp 0.1.x by hand, delete its `tye` entry from the config file first.",
                      docs)

    def test_F4_F6_manifest_and_launcher(self):
        man = json.loads(self.read("manifest.json"))
        # owner_go.licence is set (Apache-2.0, 2026-12-08): the draft tree and the release commit both carry
        # license_spdx (LicenseRef-Pending only while that entry is null)
        self.assertEqual(man["license"], common.tree_licence())
        self.assertEqual(man["license"], common.APPROVED["license_spdx"])
        self.assertEqual(man["author"]["name"], common.APPROVED["author_name"])
        self.assertIn("/opt/local/bin/python3", self.read("run_macos.sh"))


if __name__ == "__main__":
    unittest.main()
