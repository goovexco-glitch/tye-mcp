"""C06 + T10 safe file names, never-overwrite writing, and the manifest-based listing."""

import hashlib
import json
import os
import time
import unicodedata
import unittest

import common


class TestNames(unittest.TestCase):
    def setUp(self):
        self.m = common.server_module()

    def test_T10_sanitize(self):
        s = self.m.sanitize_base_name
        thai = chr(0x0E01) + chr(0x0E02)
        fullwidth = chr(0xFF21) + chr(0xFF22) + chr(0xFF23)          # NFKC -> ABC
        h = lambda raw: hashlib.sha256(unicodedata.normalize("NFC", raw).encode("utf-8")).hexdigest()[:8]
        cases = [
            ("my part", "my_part"),
            ("../../evil", "evil"),
            ("..\\..\\evil", "evil"),
            ("a/b\\c:d*e?f", "a_b_c_d_e_f"),
            ("a   b", "a_b"),
            ("name...", "name"),
            ("  .hidden", "hidden"),
            ("", "tye_part"),
            (None, "tye_part"),
            (5, "tye_part"),
            (thai, "part_" + h(thai)),                       # 0.2.0 (S16): other scripts add a hash
            (thai + "x", "x_" + h(thai + "x")),
            ("flange " + thai, "flange_" + h("flange " + thai)),
            (fullwidth, "ABC"),
            ("v1.2-final", "v1.2-final"),
        ]
        for raw, want in cases:
            self.assertEqual(s(raw), want, repr(raw))
        self.assertEqual(len(s("a" * 100)), 64)
        for name in [s(x) for x, _ in cases] + [s("a" * 100)]:
            self.assertRegex(name, r"^[A-Za-z0-9._-]{1,64}$")

    def test_C06_windows_reserved(self):
        s = self.m.sanitize_base_name
        for raw, want in [("CON", "_CON"), ("con", "_con"), ("con.step", "_con"), ("NUL", "_NUL"),
                          ("aux", "_aux"), ("PRN", "_PRN"), ("COM1", "_COM1"), ("LPT9", "_LPT9"),
                          ("COM10", "COM10"), ("CONSOLE", "CONSOLE"), ("nul.", "_nul"), ("con ", "con_")]:
            self.assertEqual(s(raw), want, raw)

    def test_stem_fits_listing_pattern(self):
        m = self.m
        base = m.sanitize_base_name("x" * 200)
        stem = m.file_stem(base)
        self.assertEqual(len(stem), 60)
        longest = "%s_%s_%d.step" % (stem, "20261203-120000", 999)
        self.assertRegex(longest, m.SAFE_FILE_RE)


class TestWrite(unittest.TestCase):
    def setUp(self):
        self.m = common.server_module()
        self.dir = common.fresh_dir("files", create=True)

    def test_never_overwrites(self):
        m, now = self.m, time.time()
        n1, p1 = m.write_new_step(self.dir, "part", b"one", now=now)
        n2, p2 = m.write_new_step(self.dir, "part", b"two", now=now)
        n3, p3 = m.write_new_step(self.dir, "part", b"three", now=now)
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
        self.assertEqual([n1, n2, n3], ["part_%s.step" % stamp, "part_%s_2.step" % stamp, "part_%s_3.step" % stamp])
        for p, data in ((p1, b"one"), (p2, b"two"), (p3, b"three")):
            self.assertEqual(os.path.dirname(p), self.dir)
            with open(p, "rb") as f:
                self.assertEqual(f.read(), data)

    def test_user_file_kept(self):
        m, now = self.m, time.time()
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
        mine = os.path.join(self.dir, "part_%s.step" % stamp)
        with open(mine, "wb") as f:
            f.write(b"user data")
        name, _ = m.write_new_step(self.dir, "part", b"new", now=now)
        self.assertTrue(name.endswith("_2.step"))
        with open(mine, "rb") as f:
            self.assertEqual(f.read(), b"user data")


class TestListing(unittest.TestCase):
    def setUp(self):
        self.m = common.server_module()
        self.dir = common.fresh_dir("listing", create=True)

    def add(self, name, data=b"ISO-10303-21;", size=None, write=True, **extra):
        if write:
            with open(os.path.join(self.dir, name), "wb") as f:
                f.write(data)
        entry = {"fileName": name, "bytes": len(data) if size is None else size, "sha256": "0" * 64,
                 "createdAt": "2026-12-03T12:00:00+07:00"}
        entry.update(extra)
        self.m.append_manifest(self.dir, entry)

    def test_skips_unsafe_and_changed(self):
        m = self.m
        self.add("good_1.step", faces=6, bodies=1)
        self.add("deleted.step", write=False)
        self.add("resized.step", size=999)
        self.add("../x.step", write=False)
        self.add("sub/dir.step", write=False)
        self.add(".hidden.step", write=False)
        self.add("good_2.step")
        self.add("good_1.step", faces=6, bodies=1)           # duplicate line: listed once
        with open(os.path.join(self.dir, m.MANIFEST_NAME), "ab") as f:
            f.write(b"not json\n[1,2]\n{\"fileName\": \"nofields.step\"}\n")
        with open(os.path.join(self.dir, "nofields.step"), "wb") as f:
            f.write(b"x")
        data = m.list_builds(self.dir)
        self.assertEqual([x["fileName"] for x in data["files"]], ["good_1.step", "good_2.step"])
        self.assertEqual(data["total"], 2)
        self.assertEqual(data["files"][0]["faces"], 6)
        self.assertNotIn("faces", data["files"][1])
        self.assertEqual(m.list_builds(self.dir, limit=1)["files"][0]["fileName"], "good_1.step")

    def test_symlink_skipped(self):
        m = self.m
        outside = common.fresh_dir("outside", create=True)
        target = os.path.join(outside, "secret.step")
        with open(target, "wb") as f:
            f.write(b"ISO-10303-21;")
        link = os.path.join(self.dir, "link.step")
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError, AttributeError):
            self.skipTest("symlinks are not permitted for this user")
        self.add("link.step", write=False)
        self.assertEqual(m.list_builds(self.dir)["total"], 0)

    def test_no_folder(self):
        missing = os.path.join(self.dir, "nope")
        self.assertEqual(self.m.list_builds(missing), {"folder": missing, "total": 0, "files": []})
        self.assertFalse(os.path.exists(missing))

    def test_manifest_is_utf8_jsonl(self):
        self.add("good.step")
        with open(os.path.join(self.dir, self.m.MANIFEST_NAME), "rb") as f:
            lines = f.read().split(b"\n")
        self.assertEqual(lines[-1], b"")
        self.assertEqual(json.loads(lines[0].decode("utf-8"))["fileName"], "good.step")


if __name__ == "__main__":
    unittest.main()
