"""T01 guide topics, T02 every guide example passes the checker, T04 tye_list_builds."""

import json
import os
import re
import unittest

import common
import fake_tye
from stdio_client import ServerProcess, result_text

BOX = [{"op": "box", "params": {"dx": 10, "dy": 20, "dz": 5}}]


class TestGuide(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = ServerProcess("http://127.0.0.1:9", key=None, name="guide")

    @classmethod
    def tearDownClass(cls):
        cls.s.stop()

    def test_T01_topics(self):
        m = common.server_module()
        for topic in m.GUIDE_TOPICS:
            r = self.s.call("tye_recipe_guide", {"topic": topic})["result"]
            self.assertFalse(r["isError"], topic)
            text = result_text(r)
            self.assertTrue(text.startswith("# "), topic)
            self.assertLessEqual(len(text.encode("utf-8")), 12 * 1024, topic)
            self.assertTrue(all(ord(c) < 128 for c in text), topic)
            self.assertIn("Guide version %s." % m.GUIDE_VERSION, text)
            self.assertNotIn("structuredContent", r)
        default = result_text(self.s.call("tye_recipe_guide", {})["result"])
        overview = result_text(self.s.call("tye_recipe_guide", {"topic": "overview"})["result"])
        self.assertEqual(default, overview)

    def test_T01b_unknown_topic(self):
        r = self.s.call("tye_recipe_guide", {"topic": "gears"})["result"]
        self.assertTrue(r["isError"])
        text = result_text(r)
        self.assertTrue(text.startswith("[INVALID_ARGUMENT] Unknown topic 'gears'. Topics: overview, operations"))
        r = self.s.call("tye_recipe_guide", {"topic": 3})["result"]
        self.assertTrue(r["isError"])

    def test_T01c_guide_folder_missing_files_are_reported(self):
        # every topic in the table has its file on disk
        m = common.server_module()
        for topic in m.GUIDE_TOPICS:
            self.assertTrue(os.path.isfile(os.path.join(common.GUIDE, topic + ".md")), topic)


class TestGuideExamples(unittest.TestCase):
    def test_T02_every_json_block_passes_the_checker(self):
        m = common.server_module()
        n = 0
        for topic in m.GUIDE_TOPICS:
            with open(os.path.join(common.GUIDE, topic + ".md"), encoding="utf-8") as f:
                text = f.read()
            for block in re.findall(r"```json\n(.*?)```", text, re.S):
                obj = json.loads(block)
                self.assertTrue(isinstance(obj, dict) and isinstance(obj.get("features"), list), topic)
                self.assertLessEqual(set(obj), {"features", "name", "vars"}, topic)
                rep = m.check_recipe(features=obj["features"], vars=obj.get("vars"), name=obj.get("name"))
                self.assertTrue(rep["ok"], "%s: %s" % (topic, m.report_text(rep)))
                n += 1
        self.assertGreaterEqual(n, 8)


class TestListBuilds(unittest.TestCase):
    def setUp(self):
        self.fake = fake_tye.FakeTye()
        self.addCleanup(self.fake.stop)

    def test_T04_list_builds(self):
        s = ServerProcess(self.fake.url, name="list")
        self.addCleanup(s.stop)
        r = s.call("tye_list_builds", {})["result"]
        self.assertFalse(r["isError"])
        self.assertEqual(r["structuredContent"], {"folder": s.output_dir, "total": 0, "files": []})
        self.assertTrue(result_text(r).startswith("No STEP files built yet. Folder: "))
        self.assertFalse(os.path.exists(s.output_dir))          # listing never creates the folder
        names = []
        for i in range(3):
            b = s.call("tye_build_step", {"features": BOX, "name": "p%d" % i})["result"]
            self.assertFalse(b["isError"], result_text(b))
            names.append(b["structuredContent"]["fileName"])
        r = s.call("tye_list_builds", {})["result"]
        sc = r["structuredContent"]
        self.assertEqual(sc["total"], 3)
        self.assertEqual([x["fileName"] for x in sc["files"]], names[::-1])      # newest first
        for x in sc["files"]:
            self.assertEqual(sorted(x), ["bodies", "bytes", "createdAt", "faces", "fileName", "path", "sha256"])
            self.assertEqual(os.path.dirname(x["path"]), s.output_dir)
        self.assertTrue(result_text(r).startswith("3 STEP files in %s, newest first (showing 3):" % s.output_dir))
        r = s.call("tye_list_builds", {"limit": 2})["result"]
        self.assertEqual(r["structuredContent"]["total"], 3)
        self.assertEqual(len(r["structuredContent"]["files"]), 2)
        for bad in (0, 51, "2", 2.5, True):
            r = s.call("tye_list_builds", {"limit": bad})["result"]
            self.assertTrue(r["isError"], bad)
        # a deleted file drops out of the list
        os.remove(sc["files"][0]["path"])
        r = s.call("tye_list_builds", {})["result"]
        self.assertEqual(r["structuredContent"]["total"], 2)


if __name__ == "__main__":
    unittest.main()
