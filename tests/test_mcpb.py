"""0.1.2 C/D: the Claude Desktop extension bundle (.mcpb) and the env key route.

The bundle is built into this run's temp folder with tools/build_mcpb.py, opened and checked, then
unpacked into a folder whose path has a space ("Claude Extensions") and started the way Claude
Desktop would start it: tools/host_emulator.py turns manifest.json and the user's settings into
command, args and env. Only two things differ from the host: guarded_server.py is put in front of
the server script (socket guard, exit mode), and test overrides are added after the manifest env
(TYE_BASE_URL = the fake on 127.0.0.1, TYE_STATE_DIR, TYE_MCP_TEST_TIMESCALE, TYE_BUILD_TIMEOUT_S).
The fake key is assembled at run time (common.FAKE_KEY) and never printed."""

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import sys
import unittest
import zipfile

import common
import fake_tye
from stdio_client import ServerProcess, result_text

BOX = [{"op": "box", "params": {"dx": 10, "dy": 20, "dz": 5}, "label": "b"}]
EXPECTED_ENTRIES = [
    "manifest.json", "LICENSE", "README.md", "NOTICE", "CHANGELOG.md", "icon.png",
    "examples/bracket_holes_fillets.json", "examples/flange_bolt_circle.json", "examples/shaft_keyway.json",
    "server/guide/errors.md", "server/guide/examples.md", "server/guide/generators.md",
    "server/guide/operations.md", "server/guide/overview.md", "server/guide/placement.md",
    "server/run_posix.sh", "server/tye_mcp_server.py",
]
FORBIDDEN_RE = re.compile(r"(^|/)(tests|_tmp|__pycache__|\.ssh)/|\.(pyc|pyo|log|pem|key|p12|pfx)$|"
                          r"(^|/)(QUICKSTART\.md|claude_desktop_[^/]*|cursor_mcp\.json|api_key[^/]*|\.env[^/]*|"
                          r"limits\.json|ledger\.json|\.tye-mcp-builds\.jsonl|credentials\.json|token\.json)$", re.I)
KEY_SHAPE_RE = re.compile(rb"gx_[A-Za-z0-9_-]{4,}")
_TOOLS = {}


def tool(name):
    """Load tools/<name>.py of the package (not on sys.path; no bytecode is written)."""
    if name not in _TOOLS:
        spec = importlib.util.spec_from_file_location("tye_tools_" + name,
                                                      os.path.join(common.PKG, "tools", name + ".py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _TOOLS[name] = mod
    return _TOOLS[name]


def build_bundle(*extra):
    """Build a bundle into a fresh temp folder; returns (path, stdout text)."""
    out = os.path.join(common.fresh_dir("mcpb", create=True), "tye-mcp-test.mcpb")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = tool("build_mcpb").main(["--out", out] + list(extra))
    if code != 0:
        raise AssertionError("build_mcpb failed:\n" + buf.getvalue())
    return out, buf.getvalue()


def host_platform():
    # macOS and Linux run the launcher script (server/run_posix.sh), which cannot take the guard in
    # front of the server; host_config uses the base mcp_config (python3 -I <script>) there instead.
    return "win32" if sys.platform == "win32" else "linux"


def unpack(bundle):
    ext = os.path.join(common.fresh_dir("mcpb-host", create=True), "Claude Extensions",
                       "local.mcpb.goovexco.tye-mcp")
    os.makedirs(ext)
    with zipfile.ZipFile(bundle) as z:
        for n in z.namelist():
            target = os.path.join(ext, *n.split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as f:
                f.write(z.read(n))
    with open(os.path.join(ext, "manifest.json"), "rb") as f:
        manifest = json.loads(f.read().decode("ascii"))
    return ext, manifest


def host_config(manifest, ext, user_config):
    dirs = {"HOME": common.fresh_dir("home"), "DESKTOP": common.fresh_dir("desk"),
            "DOCUMENTS": common.fresh_dir("docs"), "DOWNLOADS": common.fresh_dir("down")}
    plat = host_platform()
    if plat != "win32":                     # the launcher route: test the base python3 route instead
        manifest = json.loads(json.dumps(manifest))
        manifest["server"]["mcp_config"].get("platform_overrides", {}).pop(plat, None)
    return tool("host_emulator").get_mcp_config(manifest, ext, user_config, plat, os.sep, dirs)


def guarded_argv(cfg):
    """The host's command line with guarded_server.py put in front of the server script."""
    exe = shutil.which(cfg["command"])
    if exe is None:
        raise unittest.SkipTest("%s is not on PATH here" % cfg["command"])
    args = list(cfg["args"])
    i = [k for k, a in enumerate(args) if a.replace("\\", "/").endswith("server/tye_mcp_server.py")][0]
    return [exe] + args[:i] + [common.GUARDED] + args[i:]


class TestBundleFile(unittest.TestCase):
    def test_MB01_manifest_in_package_is_valid(self):
        m = common.server_module()
        b = tool("build_mcpb")
        pkg = common.PKG
        files = b.collect(pkg, common.MANIFEST, common.LAUNCHER)
        manifest = json.loads(files["manifest.json"].decode("ascii"))
        errors, warnings = [], []
        b.check_tree(manifest, files, False, errors, warnings)
        self.assertEqual(errors, [])
        self.assertEqual(manifest["version"], m.SERVER_VERSION)
        self.assertEqual([t["name"] for t in manifest["tools"]], [t["name"] for t in m.TOOLS])

    def test_MB02_zip_contents_and_manifest_fields(self):
        m = common.server_module()
        bundle, out = build_bundle()
        self.assertIn("RESULT PASS", out)
        with zipfile.ZipFile(bundle) as z:
            self.assertIsNone(z.testzip())
            names = z.namelist()
            self.assertEqual(names[0], "manifest.json")
            self.assertEqual(sorted(names), sorted(EXPECTED_ENTRIES))
            data = dict((n, z.read(n)) for n in names)
            mode = (z.getinfo("server/run_posix.sh").external_attr >> 16) & 0o777
            self.assertEqual(mode, 0o755)
        for n, d in data.items():
            self.assertIsNone(FORBIDDEN_RE.search(n), n)
            self.assertTrue(n.endswith(".png") or all(c < 128 for c in d), n)
            self.assertNotIn(("@" + "gmail").encode("ascii"), d.lower(), n)
            self.assertNotIn(common.FAKE_KEY.encode("ascii"), d, n)
            self.assertIsNone(KEY_SHAPE_RE.search(d), n)
        man = json.loads(data["manifest.json"].decode("ascii"))
        for k in ("manifest_version", "name", "version", "description", "author", "server"):
            self.assertIn(k, man)
        self.assertEqual(man["manifest_version"], "0.3")
        self.assertEqual((man["name"], man["version"]), ("tye-mcp", m.SERVER_VERSION))
        self.assertIsInstance(man["author"].get("name"), str)
        self.assertNotIn("email", man["author"])
        srv = man["server"]
        self.assertEqual(srv["type"], "python")
        self.assertIn(srv["entry_point"], data)
        mc = srv["mcp_config"]
        blocks = [mc] + list(mc.get("platform_overrides", {}).values())
        listed = [a[len("${__dirname}/"):] for blk in blocks for a in blk.get("args", [])
                  if a.startswith("${__dirname}/")]
        self.assertTrue(listed)
        for rel in listed:                      # every file the config names is in the bundle
            self.assertIn(rel, data, rel)
        self.assertEqual(mc["env"]["TYE_API_KEY"], "${user_config.api_key}")
        self.assertEqual(mc["env"]["TYE_API_KEY_FILE"], "")
        self.assertEqual(mc["env"]["TYE_HOST"], "mcpb")
        for blk in blocks:                      # the key never goes on the command line
            self.assertFalse(any("api_key" in a for a in blk.get("args", [])))
        api = man["user_config"]["api_key"]
        self.assertTrue(api["sensitive"] and api["required"])
        self.assertFalse(man["user_config"]["output_dir"]["required"])
        self.assertEqual([t["name"] for t in man["tools"]], [t["name"] for t in m.TOOLS])
        self.assertIn("python", man["compatibility"]["runtimes"])
        # the packed files are the package files, byte for byte
        with open(common.SERVER, "rb") as f:
            self.assertEqual(data["server/tye_mcp_server.py"], f.read())

    def test_MB03_reproducible_and_noruntime(self):
        a, _ = build_bundle()
        b, _ = build_bundle()
        sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
        self.assertEqual(sha(a), sha(b))
        c, _ = build_bundle("--noruntime")
        with zipfile.ZipFile(c) as z:
            man = json.loads(z.read("manifest.json").decode("ascii"))
        self.assertNotIn("runtimes", man["compatibility"])
        self.assertEqual(man["compatibility"]["platforms"], ["win32", "darwin", "linux"])

    def test_MB04_validator_refuses_bad_trees(self):
        b = tool("build_mcpb")
        pkg = common.PKG
        base = b.collect(pkg, common.MANIFEST, common.LAUNCHER)
        manifest = json.loads(base["manifest.json"].decode("ascii"))
        for mutate in (lambda f: f.__setitem__("tests/guard.py", b"x = 1\n"),
                       lambda f: f.__setitem__("README.md", f["README.md"] + b"gx_" + b"ABCDEFGH\n"),
                       lambda f: f.__setitem__("server/guide/errors.md", f["server/guide/errors.md"] + b"\xc3\xa9"),
                       lambda f: f.__setitem__("examples/x.log", b"log\n")):
            files = dict(base)
            mutate(files)
            errors = []
            b.check_tree(manifest, files, False, errors, [])
            self.assertTrue(errors)
        bad = json.loads(json.dumps(manifest))
        bad["server"]["mcp_config"]["args"].append("${user_config.api_key}")
        errors = []
        b.check_tree(bad, dict(base), False, errors, [])
        self.assertTrue(any("command-line" in e for e in errors), errors)


class HostBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle, _ = build_bundle()
        cls.ext, cls.manifest = unpack(cls.bundle)

    def setUp(self):
        self.fake = fake_tye.FakeTye()
        self.addCleanup(self.fake.stop)

    def spawn(self, cfg, output_dir=None, overrides=None):
        env = dict(cfg["env"])
        env["TYE_BASE_URL"] = self.fake.url          # test override: the fake on 127.0.0.1
        env.update(overrides or {})
        # timescale 0.05 (common.BUILD_SCALE): a 6 s build budget, so a busy test PC does not turn a build
        # into a time-out
        s = ServerProcess(self.fake.url, key=None, output_dir=output_dir, env_extra=env, timescale=common.BUILD_SCALE,
                          name=self.id(), argv=guarded_argv(cfg))
        self.addCleanup(s.stop)
        return s

    def ready_line(self, s):
        s.call("tye_recipe_guide", {})                # the ready line is written before the first answer
        for line in s.stderr_text().splitlines():
            if " ready (" in line:
                return line
        raise AssertionError("no ready line: " + s.stderr_text()[-300:])


class TestHostStart(HostBase):
    def test_MB05_start_from_unpacked_bundle(self):
        m = common.server_module()
        out = os.path.join(common.fresh_dir("chosen", create=True), "out parts")
        cfg = host_config(self.manifest, self.ext, {"api_key": common.FAKE_KEY, "output_dir": out})
        self.assertIsNotNone(cfg)
        script = [a for a in cfg["args"] if a.replace("\\", "/").endswith("server/tye_mcp_server.py")]
        self.assertEqual(len(script), 1)
        self.assertTrue(os.path.isfile(script[0]), script[0])      # ${__dirname} was substituted
        self.assertIn(" ", script[0])                              # a path with a space works
        self.assertIn("-I", cfg["args"])
        self.assertEqual(cfg["env"]["TYE_API_KEY"], common.FAKE_KEY)
        self.assertEqual(cfg["env"]["TYE_OUTPUT_DIR"], out)
        s = self.spawn(cfg, output_dir=out)
        init = s.init("2025-11-25")["result"]
        self.assertEqual(init["serverInfo"]["version"], m.SERVER_VERSION)
        listed = s.request("tools/list", {})["result"]["tools"]
        self.assertEqual([t["name"] for t in listed], [t["name"] for t in self.manifest["tools"]])
        line = self.ready_line(s)
        self.assertIn("tye-mcp %s ready (" % m.SERVER_VERSION, line)
        self.assertIn("key: env", line)
        self.assertIn("output %s," % out, line)
        # one build through the unpacked copy: the configured key goes out as the Bearer token
        r = s.call("tye_build_step", {"features": BOX, "name": "bundle"}, timeout=20)["result"]
        self.assertFalse(r["isError"], result_text(r))
        self.assertEqual(self.fake.count, 1)
        self.assertEqual(self.fake.requests[0]["headers"]["Authorization"], "Bearer " + common.FAKE_KEY)
        self.assertEqual(os.path.dirname(r["structuredContent"]["path"]), out)
        self.assertEqual(len(common.step_files(out)), 1)
        self.assertNotIn(common.FAKE_KEY, s.stderr_text())

    def test_MB06_required_key_missing_means_no_start(self):
        for uc in ({}, {"api_key": ""}, {"api_key": None}):
            self.assertIsNone(host_config(self.manifest, self.ext, uc))

    def test_MB07_folder_left_empty_uses_the_default(self):
        m = common.server_module()
        cfg = host_config(self.manifest, self.ext, {"api_key": common.FAKE_KEY})
        self.assertEqual(cfg["env"]["TYE_OUTPUT_DIR"], "${user_config.output_dir}")   # left by the host
        s = self.spawn(cfg)
        line = self.ready_line(s)
        env = dict((k, v) for k, v in os.environ.items() if not k.upper().startswith("TYE_"))
        default, err = m.resolve_output_dir(env)
        self.assertIsNone(err)
        self.assertIn("output %s," % m.tilde(default, m._home(env, m._system())), line)   # S26: home as ~
        self.assertNotIn("must be an absolute path", line)
        self.assertIn("output folder not set in the extension settings; using %s" % m.tilde(
            default, m._home(env, m._system())), s.stderr_text())                   # 0.2.0: home as ~ here too
        self.assertEqual(self.fake.count, 0)            # no build here: the default is a real folder

    def test_MB08_placeholder_key_is_missing(self):
        m = common.server_module()
        cfg = host_config(self.manifest, self.ext, {"api_key": common.FAKE_KEY})
        s = self.spawn(cfg, output_dir=common.fresh_dir("out"),
                       overrides={"TYE_API_KEY": "${user_config.api_key}"})
        self.assertIn("key: missing", self.ready_line(s))
        r = s.call("tye_build_step", {"features": BOX})["result"]
        self.assertTrue(r["isError"])
        self.assertEqual(result_text(r), "[NO_KEY] " + m.NO_KEY_TEXT_MCPB)
        self.assertIn(m.MCPB_SETTINGS, result_text(r))
        self.assertEqual(self.fake.count, 0)

    def test_MB09_key_texts_name_the_extension_settings(self):
        m = common.server_module()
        cfg = host_config(self.manifest, self.ext, {"api_key": common.FAKE_KEY})
        s = self.spawn(cfg, output_dir=common.fresh_dir("out"))
        self.fake.push(fake_tye.F401())
        r = s.call("tye_build_step", {"features": BOX}, timeout=20)["result"]
        self.assertTrue(r["isError"])
        self.assertIn(m.MCPB_SETTINGS, result_text(r))
        self.assertIn("the key is wrong or was regenerated, or the account is not active", result_text(r))
        self.assertNotIn("plan", result_text(r).lower())             # 0.1.3: a 401 is never about the plan
        self.assertNotIn("key file", result_text(r))
        r = s.call("tye_build_step", {"features": BOX}, timeout=20)["result"]
        self.assertIn(m.KEY_FIX_MCPB + " " + m.KEY_SENTENCE + " Then try again.", result_text(r))
        self.assertEqual(self.fake.count, 1)


class TestEnvRoute(unittest.TestCase):
    """D: the key from TYE_API_KEY when no key file is set; TYE_API_KEY_FILE keeps precedence."""

    def setUp(self):
        self.fake = fake_tye.FakeTye()
        self.addCleanup(self.fake.stop)

    def spawn(self, **kw):
        s = ServerProcess(self.fake.url, name=self.id(), timescale=common.BUILD_SCALE, **kw)
        self.addCleanup(s.stop)
        s.call("tye_recipe_guide", {})
        return s

    def ready(self, s):
        return [x for x in s.stderr_text().splitlines() if " ready (" in x][0]

    def test_D01_env_key_and_file_precedence(self):
        s = self.spawn(key="env")
        self.assertIn("key: env", self.ready(s))
        self.assertFalse(s.call("tye_build_step", {"features": BOX}, timeout=20)["result"]["isError"])
        self.assertEqual(self.fake.requests[-1]["headers"]["Authorization"], "Bearer " + common.FAKE_KEY)
        # an empty TYE_API_KEY_FILE (as the bundle pins it) does not hide the env key
        s = self.spawn(key="env", env_extra={"TYE_API_KEY_FILE": ""})
        self.assertIn("key: env", self.ready(s))
        # the manual route: a key file wins over TYE_API_KEY
        s = self.spawn(key="file", env_extra={"TYE_API_KEY": "gx_TEST_ONLY_OTHER_1234"})
        self.assertIn("key: file", self.ready(s))
        self.assertFalse(s.call("tye_build_step", {"features": BOX}, timeout=20)["result"]["isError"])
        self.assertEqual(self.fake.requests[-1]["headers"]["Authorization"], "Bearer " + common.FAKE_KEY)

    def test_D02_env_value_units(self):
        m = common.server_module()
        env = {"A": "x", "B": "", "C": "   ", "D": "${user_config.output_dir}", "E": " ${user_config.api_key} ",
               "F": "${user_config.a}/sub", "G": "${HOME}", "HOME": "/h"}
        self.assertEqual(m.env_value(env, "A"), "x")
        for k in ("B", "C", "D", "E", "missing"):
            self.assertIsNone(m.env_value(env, k), k)
        self.assertEqual(m.env_value(env, "F"), "${user_config.a}/sub")    # not a whole placeholder
        self.assertEqual(m.env_value(env, "G"), "${HOME}")
        self.assertIsNone(m.env_value({"G": "${HOME}"}, "G"))      # 0.2.0 (S14): HOME not set, so not set
        self.assertTrue(m.is_mcpb({"TYE_MCPB": "1"}))
        self.assertFalse(m.is_mcpb({"TYE_MCPB": "${user_config.x}"}))
        self.assertEqual(m.key_source({"TYE_API_KEY_FILE": "", "TYE_API_KEY": "k"}), "env")
        self.assertEqual(m.key_source({"TYE_API_KEY": "${user_config.api_key}"}), "missing")
        self.assertEqual(m.key_source({"TYE_API_KEY_FILE": "f", "TYE_API_KEY": "k"}), "file")
        key, err = m.read_key({"TYE_MCPB": "1", "TYE_API_KEY": "${user_config.api_key}"})
        self.assertEqual((key, err), (None, m.NO_KEY_TEXT_MCPB))
        key, err = m.read_key({"TYE_API_KEY": "${user_config.api_key}"})
        self.assertEqual((key, err), (None, m.NO_KEY_TEXT))
        cfg = m.Config({"TYE_MCPB": "1", "TYE_OUTPUT_DIR": "${user_config.output_dir}",
                        "TYE_STATE_DIR": common.fresh_dir("state")})
        self.assertTrue(cfg.mcpb and cfg.output_placeholder)
        self.assertEqual(cfg.key_fix, m.KEY_FIX_MCPB)
        self.assertIsNone(cfg.output_error)


if __name__ == "__main__":
    unittest.main()
