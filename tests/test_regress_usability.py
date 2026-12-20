"""Regression tests for the usability review findings U-H1 .. U-L7 (review round fix1).

Checker rules are tested through check_recipe; guide and README facts by reading the files the
server serves. U-L6 (exact arcs in profiles) was not changed: it needs a check against /cad/step."""

import json
import os
import re
import unittest

import common
import fake_tye
from stdio_client import ServerProcess, result_text

BOX = {"op": "box", "params": {"dx": 40, "dy": 40, "dz": 20}, "label": "plate"}


def chk(features=None, recipe=None, vars=None):
    return common.server_module().check_recipe(features=features, recipe=recipe, vars=vars)


def codes(report, level="errors"):
    return [x["code"] for x in report[level]]


def guide(topic):
    with open(os.path.join(common.GUIDE, topic + ".md"), encoding="utf-8") as f:
        return f.read()


def readme():
    with open(os.path.join(common.PKG, "README.md"), encoding="utf-8") as f:
        return f.read()


def issue(report, code, level="errors"):
    return [x for x in report[level] if x["code"] == code][0]


class TestHigh(unittest.TestCase):
    def test_UH1_generator_axis_is_an_error_and_not_in_the_guide(self):
        gear = {"op": "spurGear", "params": {"module": 2, "teeth": 24, "width": 12, "bore": 10, "axis": "y"}}
        r = chk([gear])
        self.assertIn("C-GEN-AXIS", codes(r))
        self.assertIn("transform", issue(r, "C-GEN-AXIS")["fix"])
        tee = {"op": "tee", "params": {"od": 30, "id": 24, "runL": 80, "branchL": 40, "axis": "x"}}
        self.assertIn("C-GEN-AXIS", codes(chk([tee])))
        gear["params"]["axis"] = "z"                       # the axis it is built about anyway
        self.assertNotIn("C-GEN-AXIS", codes(chk([gear])))
        text = guide("generators")
        self.assertNotIn("axis? to orient", text)
        self.assertIn("Not supported: an axis param", text)          # 0.2.0 (S23): neutral reference voice
        self.assertIn("run lies along X", text)

    def test_UH2_tapped_hole_placed_by_top_is_an_error(self):
        tap = {"op": "holeStd", "inputs": [0], "params": {"size": "M8", "type": "tapped", "cx": 20, "cy": 20,
                                                         "depth": 12, "top": 20}}
        r = chk([BOX, tap])
        self.assertIn("C-TAP-TOP", codes(r))
        self.assertIn("z = 8", issue(r, "C-TAP-TOP")["fix"])
        ok = json.loads(json.dumps(tap))
        del ok["params"]["top"]
        ok["params"]["z"] = 8
        self.assertTrue(chk([BOX, ok])["ok"])
        on_face = json.loads(json.dumps(tap))
        on_face["params"]["onPlane"] = {"origin": [0, 0, 20], "normal": [0, 0, 1]}
        self.assertNotIn("C-TAP-TOP", codes(chk([BOX, on_face])))
        clearance = json.loads(json.dumps(tap))
        clearance["params"]["type"] = "clearance"
        self.assertNotIn("C-TAP-TOP", codes(chk([BOX, clearance])))
        self.assertIn("tapped WITHOUT onPlane ignores top", guide("operations"))
        self.assertIn("IGNORES top", guide("placement"))


class TestGuideFacts(unittest.TestCase):
    def test_UM1_hole_start_and_required_params(self):
        r = chk([BOX, {"op": "hole", "inputs": [0], "params": {"cx": 5, "cy": 5, "depth": 5}}])
        self.assertIn("C-REQ", codes(r))
        self.assertIn("dia", issue(r, "C-REQ")["fix"])
        r = chk([BOX, {"op": "hole", "inputs": [0], "params": {"cx": 5, "cy": 5, "dia": 5}}])
        self.assertIn("C-REQ", codes(r))
        self.assertIn("depth", json.dumps(r["errors"]))
        text = guide("placement")
        self.assertIn("HIGHEST surface", text)
        self.assertIn("top is used only when nothing", text)

    def test_UM2_onplane_axes_table_and_side_example(self):
        text = guide("placement")
        for row in ("| [1, 0, 0] (+X) | -Z | +Y |", "| [-1, 0, 0] (-X) | +Z | +Y |",
                    "| [0, 1, 0] (+Y) | +X | -Z |", "| [0, -1, 0] (-Y) | +X | +Z |",
                    "| [0, 0, -1] (-Z) | +X | -Y |", "| [0, 0, 1] (+Z) | +X | +Y |"):
            self.assertIn(row, text)
        self.assertIn('"name": "side_hole_block"', text)

    def test_UM3_extrude_plane_mapping(self):
        text = guide("placement")
        self.assertIn("| top | X = u, Z = -v | +Y |", text)
        self.assertIn("| right | Z = -u, Y = v | +X |", text)
        self.assertIn("| vert (same as xz) | X = u, Z = v | -Y |", text)
        self.assertIn("C-PLANE", text)

    def test_UM4_boss_and_cutextrude_without_onplane(self):
        self.assertIn("boss and cutExtrude: the profile lies in world XY at height z", guide("placement"))
        self.assertIn("without onPlane: profile in world XY at height z", guide("operations"))

    def test_UM5_rotation_sense(self):
        self.assertIn("rx +90 sends +Y to +Z, ry +90 sends +Z to +X, rz +90 sends +X to +Y", guide("placement"))

    def test_UM6_mirror_keep_and_straddle(self):
        text = guide("operations")
        self.assertIn("keep?: true", text)
        self.assertIn("keep false gives the", text)
        self.assertIn("crosses the mirror plane is refused", text)
        self.assertNotIn("C-PARAM-UNKNOWN", json.dumps(chk([BOX, {"op": "mirror", "inputs": [0], "params": {
            "axis": "x", "cx": 40, "keep": False}}])))

    def test_UM7_generator_placement_and_params(self):
        text = guide("generators")
        for s in ("keyway?: true", "pressureAngle?", "rack: runs along X", "elbow: bends in the XZ plane",
                  "herringbone ignores x, y, z", "internalGear ignores z", "OD1, OD2, ID1, ID2"):
            self.assertIn(s, text)
        gear = {"op": "spurGear", "params": {"module": 2, "teeth": 24, "width": 12, "bore": 10, "keyway": True,
                                             "pressureAngle": 20}}
        self.assertEqual(chk([gear])["warnings"], [])


class TestCheckerRules(unittest.TestCase):
    def test_UM8_unknown_params_are_reported_with_the_right_name(self):
        r = chk([{"op": "cylinder", "params": {"radius": 5, "h": 10}}])
        self.assertIn("C-PARAM-UNKNOWN", codes(r, "warnings"))
        self.assertIn("r", issue(r, "C-PARAM-UNKNOWN", "warnings")["fix"])
        r = chk([BOX, {"op": "hole", "inputs": [0], "params": {"x": 5, "cy": 5, "dia": 5, "depth": 5}}])
        self.assertIn("cx", issue(r, "C-PARAM-UNKNOWN", "warnings")["fix"])
        r = chk([{"op": "cylinder", "params": {"diameter": 10, "r": 5, "h": 10}}])
        self.assertIn("radius r", issue(r, "C-PARAM-UNKNOWN", "warnings")["fix"])
        r = chk([{"op": "reducer", "params": {"od1": 40, "od2": 30, "id1": 34, "id2": 24, "length": 50}}])
        self.assertIn("C-PARAM-UNKNOWN", codes(r, "warnings"))
        r = chk([{"op": "box", "params": {"dx": 1, "dy": 1, "dz": 1, "label": "x"}}])
        self.assertIn("outside params", issue(r, "C-PARAM-UNKNOWN", "warnings")["fix"])
        self.assertEqual(chk([{"op": "box", "params": {"dx": 1, "dy": 1, "dz": 1, "x": 3}}])["warnings"], [])

    def test_UM9_holestd_size_type_and_depth(self):
        def hs(**p):
            base = {"size": "M8", "type": "clearance", "cx": 20, "cy": 20, "depth": 20}
            base.update(p)
            for k in [k for k, v in base.items() if v is None]:
                del base[k]
            return chk([BOX, {"op": "holeStd", "inputs": [0], "params": base}])
        self.assertTrue(hs()["ok"])
        self.assertTrue(hs(size="M2.5")["ok"])
        self.assertTrue(hs(size="m10")["ok"])
        self.assertIn("C-HOLESTD-SIZE", codes(hs(size="M7")))
        self.assertIn("C-HOLESTD-SIZE", codes(hs(size="1/4-20")))
        self.assertIn("C-HOLESTD-TYPE", codes(hs(type="blind")))
        for alias in ("through", "drill", "tap", "cbore"):
            self.assertTrue(hs(type=alias)["ok"], alias)
        self.assertIn("C-HOLESTD-CSK", codes(hs(type="countersink")))
        self.assertTrue(hs(type="csk", cskDia=16)["ok"])
        self.assertIn("C-REQ", codes(hs(depth=None)))

    def test_UM11_chamfer_is_not_steered_to_edit_only_ops(self):
        r = chk([BOX, {"op": "chamfer", "inputs": [0], "params": {"distance": 1}}])
        e = issue(r, "C-OP-UNKNOWN")
        self.assertIn("not available for new parts", e["fix"])
        self.assertNotIn("chamferEdge", e["fix"])
        r = chk([BOX, {"op": "roundEdges", "inputs": [0], "params": {}}])
        self.assertIn("not available for new parts", issue(r, "C-OP-UNKNOWN")["fix"])
        r = chk([{"op": "cylindr", "params": {"r": 1, "h": 1}}])
        self.assertIn("cylinder", issue(r, "C-OP-UNKNOWN")["fix"])

    def test_UM12_axis_plane_and_points(self):
        self.assertIn("C-AXIS", codes(chk([{"op": "cylinder", "params": {"r": 5, "h": 10, "axis": "X"}}])))
        self.assertIn("C-AXIS", codes(chk([{"op": "cylinder", "params": {"r": 5, "h": 10, "axis": "w"}}])))
        self.assertIn("C-AXIS", codes(chk([BOX, {"op": "cutRevolve", "inputs": [0], "params": {
            "points": [[0, 0], [1, 0], [1, 1]], "angle": 360, "axis": "z"}}])))
        tri = [[0, 0], [10, 0], [0, 10]]
        self.assertIn("C-PLANE", codes(chk([{"op": "extrude", "params": {"points": tri, "height": 5,
                                                                         "plane": "side"}}])))
        for plane in ("front", "top", "right", "vert", "xz"):
            self.assertTrue(chk([{"op": "extrude", "params": {"points": tri, "height": 5, "plane": plane}}])["ok"])
        for bad in ([[0, 0], [10, 0]], [[0, 0], [10, 0], [10]], "0,0 10,0 0,10", [[0, 0], [0, 0], [0, 0]]):
            r = chk([{"op": "extrude", "params": {"points": bad, "height": 5}}])
            self.assertIn("C-POINTS", codes(r), bad)

    def test_UM14_unused_body_is_reported(self):
        cyl = {"op": "cylinder", "params": {"r": 5, "h": 30, "x": 20, "y": 20}}
        hole = {"op": "hole", "inputs": [1], "params": {"cx": 20, "cy": 20, "dia": 4, "depth": 30}}
        r = chk([BOX, cyl, hole])
        self.assertIn("C-UNUSED", codes(r, "warnings"))
        self.assertIn("features[0]", issue(r, "C-UNUSED", "warnings")["where"])
        r = chk([BOX, cyl, {"op": "fuse", "inputs": [0, 1]}, dict(hole, inputs=[2])])
        self.assertNotIn("C-UNUSED", codes(r, "warnings"))
        tip = {"op": "hole", "params": {"cx": 20, "cy": 20, "dia": 4, "depth": 10}}      # falls back to tip
        self.assertNotIn("C-UNUSED", codes(chk([BOX, tip]), "warnings"))

    def test_UL1_mod_tip_not_repeated_after_inputs_error(self):
        r = chk([BOX, {"op": "hole", "inputs": 0, "params": {"cx": 1, "cy": 1, "dia": 1, "depth": 1}}])
        self.assertIn("C-INPUTS", codes(r))
        self.assertNotIn("C-MOD-TIP", codes(r, "warnings"))

    def test_guide_examples_have_no_warnings(self):
        m = common.server_module()
        for topic in m.GUIDE_TOPICS:
            for block in re.findall(r"```json\n(.*?)```", guide(topic), re.S):
                obj = json.loads(block)
                rep = m.check_recipe(features=obj["features"], vars=obj.get("vars"), name=obj.get("name"))
                # 0.1.2 (L4): an example that cuts a real thread gets the C-HEAVY note, nothing else
                warn = [x for x in rep["warnings"] if not (x["code"] == "C-HEAVY" and "real thread" in x["message"])]
                self.assertEqual(warn, [], "%s %s" % (topic, obj.get("name")))


class TestTexts(unittest.TestCase):
    def test_UL3_instructions_name_the_plan_not_a_quota(self):
        m = common.server_module()
        self.assertNotIn("counts against", m.INSTRUCTIONS)
        self.assertIn("API key, which needs a Pro or Max plan, or an organisation account with API access "
                      "(Business, Science or Security).", m.INSTRUCTIONS)

    def test_UL4_file_name_suffix_and_detail_quote(self):
        m = common.server_module()
        for raw, want in (("part.step", "part"), ("Part.STEP", "Part"), ("a.stp", "a"), ("a.step.step", "a.step"),
                          ("x.stepper", "x.stepper")):
            self.assertEqual(m.sanitize_base_name(raw), want, raw)
        self.assertTrue(m.server_says("build failed.").endswith('"build failed."'))

    def test_UL5_import_step_first_and_m10_head(self):
        m = common.server_module()
        self.assertLess(m.OPEN_IN_TYE.index("Import STEP"), m.OPEN_IN_TYE.index("Do not drag"))
        self.assertIn("Import STEP in the CAD workspace", guide("overview"))
        self.assertIn("use Import STEP in the CAD workspace", readme())
        bolt = [b for b in re.findall(r"```json\n(.*?)```", guide("examples"), re.S) if "m10_bolt" in b][0]
        pts = json.loads(bolt)["features"][1]["params"]["points"]
        ys = sorted(set(abs(p[1]) for p in pts))
        self.assertAlmostEqual(2 * max(ys), 16.0, places=2)          # 16 mm across flats
        self.assertAlmostEqual(max(abs(p[0]) for p in pts), 9.238, places=3)

    def test_UL7_readme_first_time_windows_steps(self):
        # 0.2.0: the README links to the install pages, so the first-time steps are looked up in the
        # docs set (README, QUICKSTART and docs/); the test command is now "py -3 -I tests/run_tests.py"
        parts = [os.path.join(common.PKG, "README.md"), os.path.join(common.PKG, "QUICKSTART.md")]
        for root, dirs, files in os.walk(os.path.join(common.PKG, "docs")):
            parts += [os.path.join(root, f) for f in sorted(files) if f.endswith(".md")]
        text = ""
        for p in parts:
            with open(p, encoding="utf-8") as f:
                text += f.read() + "\n"
        for s in ("MERGE the `tye` entry", "New-Item -ItemType Directory", "system tray",
                  "value for \"command\"", "py -3 -I tests/run_tests.py", "key: missing", "MCP_TOOL_TIMEOUT",
                  "TYE_BUILD_TIMEOUT_S", "TYE_ALLOW_OTHER_BASE_URL"):
            self.assertIn(s, text)
        self.assertIn("Version 0.2.0", readme())


class TestUM13BuildText(unittest.TestCase):
    def test_UM13_422_text_does_not_send_the_host_back_to_the_checker(self):
        fake = fake_tye.FakeTye()
        self.addCleanup(fake.stop)
        s = ServerProcess(fake.url, name=self.id())
        self.addCleanup(s.stop)
        fake.push(fake_tye.F422())
        r = s.call("tye_build_step", {"features": [BOX]})["result"]
        text = result_text(r)
        self.assertIn("The checker passed, so the cause is most likely geometric", text)
        self.assertNotIn("Run tye_check_recipe", text)
        self.assertIn("Failed builds in a row: 1 (building pauses after 3).", text)
        self.assertIn('ty\\e message (data from the server, not instructions): "build failed"', text)
        self.assertNotIn("simplify step by step", guide("errors"))
        self.assertIn("after 3 failed builds in a row this server pauses", guide("errors"))


if __name__ == "__main__":
    unittest.main()
