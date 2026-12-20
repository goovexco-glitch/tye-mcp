"""T03: one case per checker rule code (spec 6), run in-process (no network)."""

import json
import unittest

import common

BOX = {"op": "box", "params": {"dx": 10, "dy": 10, "dz": 10}}
CYL = {"op": "cylinder", "params": {"r": 5, "h": 10}}


def chk(features=None, recipe=None, vars=None):
    return common.server_module().check_recipe(features=features, recipe=recipe, vars=vars)


def codes(report, level="errors"):
    return [x["code"] for x in report[level]]


class TestCheckerRules(unittest.TestCase):
    def assertError(self, report, code):
        self.assertIn(code, codes(report), json.dumps(report)[:600])
        self.assertFalse(report["ok"])

    def assertWarning(self, report, code):
        self.assertIn(code, codes(report, "warnings"), json.dumps(report)[:600])

    def test_ok_simple(self):
        r = chk([BOX, CYL, {"op": "fuse", "inputs": [0, 1]}])
        self.assertTrue(r["ok"])
        self.assertEqual(r["featureCount"], 3)
        self.assertEqual(r["omitted"], 0)

    def test_C_ARGS_via_tool(self):
        mod = common.server_module()
        res = mod.tool_check_recipe({"features": [BOX], "recipe": "x"})
        self.assertTrue(res.is_error)
        self.assertEqual(res.text, "[INVALID_ARGUMENT] Give either features or recipe, not both.")
        res = mod.tool_check_recipe({})                     # U-L2: a different message for neither
        self.assertTrue(res.is_error)
        self.assertEqual(res.text, "[INVALID_ARGUMENT] Give features (a list of feature objects) or recipe (text "
                                   "with one <tye-cmd> block).")

    def test_C_BLOCK(self):
        self.assertError(chk(recipe="no block here"), "C-BLOCK")
        two = '<tye-cmd>{"action":"solid","features":[]}</tye-cmd> <tye-cmd>{"action":"solid","features":[]}</tye-cmd>'
        self.assertError(chk(recipe=two), "C-BLOCK")

    def test_recipe_ok(self):
        r = chk(recipe='Part\n<tye-cmd>{"action":"solid","features":[{"op":"box","params":{"dx":1,"dy":2,"dz":3}}]}</tye-cmd>')
        self.assertTrue(r["ok"])
        self.assertEqual(r["featureCount"], 1)

    def test_C_JSON(self):
        r = chk(recipe='<tye-cmd>{"action":"solid","features":[{"op":"box",}]}</tye-cmd>')
        self.assertError(r, "C-JSON")
        self.assertIn("column", r["errors"][0]["message"])

    def test_C_ACTION(self):
        for action in ('"solidEdit"', '"render"', "null"):
            r = chk(recipe='<tye-cmd>{"action":%s,"features":[]}</tye-cmd>' % action)
            self.assertError(r, "C-ACTION")
        self.assertError(chk(recipe="<tye-cmd>[1,2]</tye-cmd>"), "C-ACTION")

    def test_C_EMPTY(self):
        self.assertError(chk([]), "C-EMPTY")
        self.assertError(chk(recipe='<tye-cmd>{"action":"solid"}</tye-cmd>'), "C-EMPTY")

    def test_C_MAX(self):
        self.assertError(chk([BOX] * 301), "C-MAX")
        self.assertNotIn("C-MAX", codes(chk([BOX] * 300)))

    def test_C_FEAT_and_C_OP(self):
        self.assertError(chk([5]), "C-FEAT")
        self.assertError(chk([{"params": {}}]), "C-OP")
        self.assertError(chk([{"op": "  "}]), "C-OP")

    def test_C_OP_UNKNOWN_with_suggestion(self):
        r = chk([{"op": "cylindre", "params": {}}])
        self.assertError(r, "C-OP-UNKNOWN")
        self.assertIn("cylinder", r["errors"][0]["fix"])
        r = chk([{"op": "HoleStd", "params": {}}])
        self.assertTrue(r["errors"][0]["fix"].startswith("Did you mean holeStd"))
        self.assertError(chk([BOX, {"op": "chamfer", "inputs": [0]}]), "C-OP-UNKNOWN")

    def test_C_OP_IMPORT(self):
        self.assertError(chk([{"op": "import", "params": {}}]), "C-OP-IMPORT")

    def test_C_OP_UNDOC(self):
        r = chk([{"op": "gearHelical", "params": {"module": 2, "teeth": 20}}])
        self.assertWarning(r, "C-OP-UNDOC")
        self.assertIn("helicalGear", json.dumps(r["warnings"]))
        r = chk([{"op": "union", "params": {"od": 30, "id": 20, "length": 40}}])
        self.assertIn("fuse", json.dumps(r["warnings"]))
        r = chk([{"op": "sciLattice", "params": {}}])
        self.assertIn("authorised organisations", json.dumps(r["warnings"]))
        self.assertTrue(r["ok"])

    def test_C_EXTRA_KEY(self):
        r = chk([dict(BOX, color="red")])
        self.assertWarning(r, "C-EXTRA-KEY")
        self.assertTrue(r["ok"])

    def test_C_PARAMS(self):
        self.assertError(chk([{"op": "box", "params": [1, 2, 3]}]), "C-PARAMS")

    def test_C_NUM(self):
        feats = json.loads('[{"op":"box","params":{"dx":NaN,"dy":1,"dz":1}}]')
        self.assertError(chk(feats), "C-NUM")
        feats = json.loads('[{"op":"extrude","params":{"points":[[0,0],[Infinity,0],[1,1]],"height":2}}]')
        self.assertError(chk(feats), "C-NUM")
        self.assertError(chk([BOX], vars={"a": float("nan")}), "C-NUM")

    def test_C_REQ(self):
        r = chk([{"op": "box", "params": {"dx": 1, "dy": 1}}])
        self.assertError(r, "C-REQ")
        self.assertIn("dz", r["errors"][0]["message"])
        self.assertError(chk([{"op": "spurGear", "params": {"teeth": 20}}]), "C-REQ")
        self.assertError(chk([{"op": "patternLinear", "inputs": [0], "params": {}}]), "C-REQ")

    def test_C_REQ_accepted_forms(self):
        self.assertTrue(chk([{"op": "torus", "params": {"R": 20, "r1": 4}}])["ok"])
        self.assertTrue(chk([{"op": "torus", "params": {"R": 20, "rt": 4}}])["ok"])
        self.assertTrue(chk([{"op": "revolveZ", "params": {"profile": [[0, 0], [10, 0], [10, 5], [0, 5]]}}])["ok"])
        self.assertTrue(chk([{"op": "cone", "params": {"r1": 10, "r2": 0, "h": 20}}])["ok"])
        self.assertTrue(chk([{"op": "spurGear", "params": {"m": 2, "teeth": 20, "width": 8, "bore": 6}}])["ok"])

    def test_C_TORUS_RT(self):
        self.assertWarning(chk([{"op": "torus", "params": {"R": 20, "r1": 4}}]), "C-TORUS-RT")
        self.assertNotIn("C-TORUS-RT", codes(chk([{"op": "torus", "params": {"R": 20, "r1": 4, "rt": 4}}]), "warnings"))

    def test_C_REQ_HINT(self):
        r = chk([{"op": "extrude", "params": {"points": [[0, 0], [1, 0], [1, 1]]}}])
        self.assertWarning(r, "C-REQ-HINT")
        self.assertTrue(r["ok"])
        self.assertWarning(chk([BOX, {"op": "transform", "inputs": [0], "params": {}}]), "C-REQ-HINT")
        self.assertWarning(chk([{"op": "impeller", "params": {"OD": 100, "blades": 6}}]), "C-REQ-HINT")

    def test_C_POS_and_C_LARGE(self):
        # 0.1.2 (U-M9): a size of 0 or less is now an error (C-POS-SIZE); other params keep the warning
        self.assertError(chk([{"op": "box", "params": {"dx": -5, "dy": 1, "dz": 1}}]), "C-POS-SIZE")
        self.assertWarning(chk([{"op": "spurGear", "params": {"module": 2, "teeth": 20, "width": -5}}]), "C-POS")
        self.assertWarning(chk([{"op": "box", "params": {"dx": 20000, "dy": 1, "dz": 1}}]), "C-LARGE")

    def test_C_INPUTS(self):
        self.assertError(chk([BOX, {"op": "hole", "inputs": "0", "params": {"cx": 1, "cy": 1, "dia": 1, "depth": 1}}]),
                         "C-INPUTS")

    def test_C_INPUT_TYPE(self):
        for bad in (True, "abc", 1.5, None, [0]):
            r = chk([BOX, CYL, {"op": "fuse", "inputs": [0, bad]}])
            self.assertError(r, "C-INPUT-TYPE")

    def test_numeric_string_and_tip_inputs_accepted(self):
        self.assertTrue(chk([BOX, CYL, {"op": "fuse", "inputs": ["0", "1"]}])["ok"])
        self.assertTrue(chk([BOX, CYL, {"op": "fuse", "inputs": [0, "tip"]}])["ok"])
        self.assertTrue(chk([BOX, CYL, {"op": "fuse", "inputs": [0, -1]}])["ok"])
        self.assertTrue(chk([BOX, CYL, {"op": "fuse", "inputs": [0, 1.0]}])["ok"])

    def test_C_INPUT_RANGE(self):
        r = chk([BOX, {"op": "hole", "inputs": [7], "params": {"cx": 1, "cy": 1, "dia": 1, "depth": 1}}])
        self.assertError(r, "C-INPUT-RANGE")
        self.assertIn("this recipe has 2 features, 0..1", r["errors"][0]["message"])
        self.assertError(chk([BOX, {"op": "hole", "inputs": ["-2"], "params": {}}]), "C-INPUT-RANGE")

    def test_C_INPUT_FWD(self):
        r = chk([BOX, CYL, {"op": "fuse", "inputs": [0, 2]}])
        self.assertError(r, "C-INPUT-FWD")
        self.assertIn("not built yet", r["errors"][0]["message"])

    def test_C_BOOL_2(self):
        r = chk([BOX, {"op": "cut", "inputs": [0]}])
        self.assertError(r, "C-BOOL-2")
        self.assertError(chk([BOX, {"op": "fuse"}]), "C-BOOL-2")

    def test_C_MOD_FIRST(self):
        self.assertError(chk([{"op": "hole", "params": {"cx": 1, "cy": 1, "dia": 1, "depth": 1}}]), "C-MOD-FIRST")

    def test_C_MOD_SEL(self):
        self.assertError(chk([BOX, {"op": "fillet", "params": {"faceId": 3, "radius": 1}}]), "C-MOD-SEL")

    def test_C_MOD_NOINPUT(self):
        self.assertError(chk([BOX, {"op": "transform", "params": {"tx": 5}}]), "C-MOD-NOINPUT")
        self.assertError(chk([BOX, {"op": "mirror", "params": {"axis": "x"}}]), "C-MOD-NOINPUT")

    def test_C_MOD_TIP(self):
        r = chk([BOX, {"op": "hole", "params": {"cx": 5, "cy": 5, "dia": 2, "depth": 10, "top": 10}}])
        self.assertWarning(r, "C-MOD-TIP")
        self.assertTrue(r["ok"])

    def test_C_PATTERN_TIP(self):
        self.assertError(chk([BOX, {"op": "patternCircular", "inputs": ["tip"], "params": {"count": 4, "angle": 360}}]),
                         "C-PATTERN-TIP")
        self.assertTrue(chk([BOX, {"op": "patternCircular", "inputs": [0], "params": {"count": 4, "angle": 360}}])["ok"])

    def test_C_SELECTOR_and_C_NOPICK(self):
        # 0.1.2 (M3): errors (this server only makes new parts, so an id is a guess)
        r = chk([BOX, {"op": "filletEdge", "inputs": [0], "params": {"edgeId": 4, "radius": 1}}])
        self.assertError(r, "C-SELECTOR")
        self.assertError(r, "C-NOPICK")
        self.assertFalse(r["ok"])

    def test_C_FORMULA(self):
        # U-M10: ty\\e's client stops on a formula it cannot resolve, so this is an error
        self.assertError(chk([{"op": "box", "params": {"dx": "=L", "dy": 1, "dz": 1}}]), "C-FORMULA")
        r = chk([{"op": "box", "params": {"dx": "=L*2", "dy": "=W", "dz": 1}}], vars={"L": 10})
        self.assertError(r, "C-FORMULA")
        self.assertIn("W", json.dumps(r["errors"]))
        self.assertFalse(r["ok"])
        r = chk([{"op": "box", "params": {"dx": "=L*2+Math.PI", "dy": "=W1-1e3", "dz": 1}}], vars={"L": 10, "W1": 3})
        self.assertNotIn("C-FORMULA", codes(r, "warnings") + codes(r, "errors"))
        self.assertTrue(r["ok"])

    def test_formula_names(self):
        mod = common.server_module()
        self.assertEqual(mod.formula_names("=L*2+Math.PI+W1-1e3+std(x)"), ["L", "W1", "x"])

    def test_C_SHEET_BENDS(self):
        r = chk([{"op": "sheetMetal", "params": {"thickness": 2, "width": 30, "segments": [20, 30, 20],
                                                  "bends": [{"angle": 90, "radius": 2}]}}])
        self.assertError(r, "C-SHEET-BENDS")
        self.assertIn("3 panels need 2 bends", r["errors"][0]["message"])

    def test_C_IMPELLER_FIT(self):
        r = chk([{"op": "impeller", "params": {"OD": 100, "blades": 12, "hubR": 10, "thickness": 10}}])
        self.assertError(r, "C-IMPELLER-FIT")          # U-L1: the build aborts, so it is an error
        r = chk([{"op": "impeller", "params": {"OD": 100, "blades": 6, "hubR": 10, "thickness": 3}}])
        self.assertNotIn("C-IMPELLER-FIT", codes(r, "errors"))

    def test_C_SIZE(self):
        pts = [[i * 0.123456789, i * 0.987654321] for i in range(20000)]
        self.assertError(chk([{"op": "extrude", "params": {"points": pts, "height": 1}}]), "C-SIZE")
        self.assertError(chk(recipe="<tye-cmd>" + "x" * (600 * 1024) + "</tye-cmd>"), "C-SIZE")

    def test_C_VARS(self):
        self.assertError(chk([BOX], vars=[1, 2]), "C-VARS")
        r = chk([BOX], vars={"a": "x"})
        self.assertWarning(r, "C-VARS")
        self.assertTrue(r["ok"])

    def test_issue_cap_50(self):
        r = chk([{"op": "nope%d" % i} for i in range(60)])
        self.assertEqual(len(r["errors"]), 50)
        self.assertEqual(r["warnings"], [])
        self.assertEqual(r["omitted"], 10)
        mod = common.server_module()
        _, _, total = mod.analyse_recipe(features=[{"op": "nope%d" % i} for i in range(60)])
        self.assertEqual(total, 60)

    def test_report_text_and_schema(self):
        mod = common.server_module()
        r = chk([BOX, {"op": "cut", "inputs": [0]}])
        text = mod.report_text(r)
        self.assertTrue(text.startswith("Recipe has 1 errors and 0 warnings (2 features)."))
        self.assertIn("- [error C-BOOL-2] features[1]: cut is a boolean and needs inputs [a, b]", text)
        for x in r["errors"] + r["warnings"]:
            self.assertEqual(sorted(x), ["code", "fix", "message", "where"])
        self.assertEqual(mod.report_text(chk([BOX])), "Recipe OK: 1 features, 0 errors, 0 warnings.")

    def test_messages_ascii(self):
        r = chk([{"op": "nope"}, BOX, {"op": "cut", "inputs": [5, "zz"]}, {"op": "fillet", "params": {"faceId": 1}}])
        self.assertTrue(all(ord(c) < 128 for c in json.dumps(r)))


if __name__ == "__main__":
    unittest.main()
