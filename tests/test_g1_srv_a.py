"""0.2.0 server tests, part A (G1_CFG_*, G1_I18N_02/04, G1_FS_01-03, G1_LN_01/02/04, version and the
Python floor). The platform is injected (system, home, readers, hooks); nothing is monkeypatched.
Offline: the only server traffic goes to the fake /cad/step on 127.0.0.1."""

import errno
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unittest

import certgen
import common
import fake_tye
from stdio_client import ServerProcess, result_text

BOX = [{"op": "box", "params": {"dx": 10, "dy": 20, "dz": 5}, "label": "b"}]
THAI = "\u0e2a\u0e21\u0e0a\u0e32\u0e22"                  # a Thai user name
HOSTS = ("mcpb", "claude-plugin", "gemini-extension", "generic")


def mod():
    return common.server_module()


def builder(base, extra=None, hooks=None):
    m = mod()
    env = {"TYE_BASE_URL": base, "TYE_API_KEY": common.FAKE_KEY, "TYE_OUTPUT_DIR": common.fresh_dir("out"),
           "TYE_STATE_DIR": common.fresh_dir("state"), "TYE_MCP_TEST_TIMESCALE": common.BUILD_SCALE,
           "TYE_BUILD_TIMEOUT_S": "120"}
    env.update(extra or {})
    cfg = m.Config(env, hooks)
    return m, cfg, m.Builder(cfg, m.Limiter(cfg))


def counters(b):
    st = b.limiter.update(lambda st, now: json.loads(json.dumps(st)))
    return dict((k, st.get(k)) for k in ("outcomes", "consecutiveFailures", "trips", "sent", "pausedUntil",
                                         "keyRefusals", "dayBytes"))


def win_error(code, en=errno.EINVAL):
    """An OSError with a winerror on any OS (the message is a localised-looking text on purpose)."""
    if os.name == "nt":
        return OSError(None, "Zugriff verweigert", None, code)
    e = OSError(en, "Zugriff verweigert")
    e.winerror = code
    return e


# ---------------------------------------------------------------------------------------------
# Version, Python floor, host texts (units)
# ---------------------------------------------------------------------------------------------

class TestVersion(unittest.TestCase):
    def test_version_everywhere_in_the_package(self):
        m = mod()
        self.assertEqual(m.SERVER_VERSION, "0.2.0")
        self.assertEqual(m.USER_AGENT, "tye-mcp/0.2.0")
        self.assertEqual(m.SERVER_INFO["version"], m.SERVER_VERSION)
        with open(os.path.join(common.SRC, "__init__.py"), encoding="ascii") as f:
            self.assertIn('__version__ = "%s"' % m.SERVER_VERSION, f.read())
        with open(common.SERVER, encoding="ascii") as f:
            src = f.read()
        self.assertIn("Licence: see the LICENSE file.", src)
        self.assertNotIn("Private, not for distribution", src)

    def test_S13_python_floor_text(self):
        m = mod()
        self.assertEqual(m.python_version_problem((3, 9, 7)),
                         "tye-mcp: Python 3.10 or newer is needed (found 3.9). Install Python 3.12 or newer from "
                         "https://www.python.org/downloads/ (on Windows, the Python install manager) or from your "
                         "package manager.")
        self.assertIsNone(m.python_version_problem((3, 10, 0)))


class TestHostTextUnits(unittest.TestCase):
    def test_S03_host_of_and_texts(self):
        m = mod()
        self.assertEqual(m.host_of({}), "generic")
        self.assertEqual(m.host_of({"TYE_HOST": " Claude-Plugin "}), "claude-plugin")
        self.assertEqual(m.host_of({"TYE_HOST": "other"}), "generic")
        self.assertEqual(m.host_of({"TYE_MCPB": "1"}), "mcpb")
        self.assertEqual(m.host_of({"TYE_HOST": "${user_config.host}", "TYE_MCPB": "1"}), "mcpb")
        for h in HOSTS:
            self.assertIn(m.KEY_SENTENCE, m.no_key_text(h), h)
            self.assertIn("tye_recipe_guide and tye_check_recipe work without a key.", m.no_key_text(h))
        for t in list(m.KEY_FIX_HOST.values()) + [m.KEY_FIX_ENV, m.KEY_FIX_FILE]:
            self.assertTrue(t.endswith("."), t)
        self.assertIn("/plugin configure tye-mcp@tye", m.KEY_FIX_HOST["claude-plugin"])
        self.assertIn("gemini extensions config tye-mcp", m.KEY_FIX_HOST["gemini-extension"])
        self.assertIn("Settings > Extensions", m.KEY_FIX_MCPB)
        self.assertEqual(m.setting_where("generic", "the folder", "TYE_OUTPUT_DIR"),
                         "To change the folder, set TYE_OUTPUT_DIR in this server's configuration and restart the app.")
        self.assertIn("restart Gemini CLI", m.setting_where("gemini-extension", "the folder", "TYE_OUTPUT_DIR"))
        self.assertNotIn("TYE_OUTPUT_DIR", m.setting_where("mcpb", "the folder", "TYE_OUTPUT_DIR"))


# ---------------------------------------------------------------------------------------------
# G1_CFG: settings and folders
# ---------------------------------------------------------------------------------------------

class TestConfigUnits(unittest.TestCase):
    def test_G1_CFG_01_relative_xdg_state_home(self):
        m = mod()
        self.assertEqual(m.resolve_state_dir({"XDG_STATE_HOME": "rel/state"}, "Linux", "/home/u"),
                         "/home/u/.local/state/tye-mcp")
        self.assertEqual(m.resolve_state_dir({"XDG_STATE_HOME": "/srv/state"}, "Linux", "/home/u"),
                         "/srv/state/tye-mcp")

    def test_G1_CFG_02_relative_state_dir(self):
        m = mod()
        cases = (("Windows", "C:\\Users\\u", {"LOCALAPPDATA": "C:\\Users\\u\\AppData\\Local"},
                  "C:\\Users\\u\\AppData\\Local\\tye-mcp", "D:\\state"),
                 ("Darwin", "/Users/u", {}, "/Users/u/Library/Application Support/tye-mcp", "/var/state"),
                 ("Linux", "/home/u", {}, "/home/u/.local/state/tye-mcp", "/var/state"))
        note = "(TYE_STATE_DIR ignored: not an absolute path)"
        for system, home, env, default, absolute in cases:
            e = dict(env, TYE_STATE_DIR="state")
            self.assertEqual(m.resolve_state_dir(e, system, home), default, system)
            self.assertIn(note, m.state_notes(e, system, home))
            e = dict(env, TYE_STATE_DIR=absolute)
            self.assertEqual(m.resolve_state_dir(e, system, home), absolute, system)
            self.assertNotIn(note, m.state_notes(e, system, home))

    def test_G1_CFG_03_sandbox_notes(self):
        m = mod()
        st = common.fresh_dir("state")
        for var, box in (("FLATPAK_ID", "Flatpak"), ("SNAP", "Snap")):
            env = {"TYE_STATE_DIR": st, var: "x", "TYE_OUTPUT_DIR": common.fresh_dir("out")}
            cfg = m.Config(env)
            line = m.ready_line(cfg, env)
            self.assertIn("(state is private to this app (%s); set TYE_STATE_DIR to share limits with other apps)"
                          % box, line)
        env = {"TYE_STATE_DIR": "rel", "TYE_OUTPUT_DIR": common.fresh_dir("out")}
        self.assertIn("(TYE_STATE_DIR ignored: not an absolute path)", m.ready_line(m.Config(env), env))

    def test_G1_CFG_04_user_dirs_table(self):
        m = mod()
        home = "/home/u"
        seen = []

        def reader_of(data):
            def reader(path):
                seen.append(path)
                if isinstance(data, Exception):
                    raise data
                return data
            return reader

        def out(data, env=None, dirs=("/home/u/Dokumente", "/data/docs", "/home/u/Documents")):
            folder, err = m.resolve_output_dir(env or {}, "Linux", home, isdir=lambda p: p in dirs,
                                               user_dirs_reader=reader_of(data))
            self.assertIsNone(err)
            return folder

        self.assertEqual(out(b'XDG_DOCUMENTS_DIR="$HOME/Dokumente"\n'), "/home/u/Dokumente/tye-parts")
        self.assertEqual(out(b'XDG_DOCUMENTS_DIR="/data/docs"\n'), "/data/docs/tye-parts")
        self.assertEqual(out(b'# XDG_DOCUMENTS_DIR="/data/docs"\n'), "/home/u/Documents/tye-parts")
        self.assertEqual(out(b'XDG_DOCUMENTS_DIR="$HOME/"\n'), "/home/u/Documents/tye-parts")
        self.assertEqual(out(b'XDG_DOCUMENTS_DIR="$HOME"\n'), "/home/u/Documents/tye-parts")
        self.assertEqual(out(b'XDG_DOCUMENTS_DIR="Dokumente"\n'), "/home/u/Documents/tye-parts")
        self.assertEqual(out(FileNotFoundError(errno.ENOENT, "x")), "/home/u/Documents/tye-parts")
        self.assertEqual(out(b"#" * (70 * 1024) + b'\nXDG_DOCUMENTS_DIR="/data/docs"\n'),
                         "/home/u/Documents/tye-parts")
        self.assertEqual(out(b'XDG_DOCUMENTS_DIR="/data/docs"\nXDG_DOCUMENTS_DIR="$HOME/Dokumente"\n'),
                         "/home/u/Dokumente/tye-parts")                    # the last accepted line wins
        self.assertEqual(out(b'XDG_DOCUMENTS_DIR="/gone"\n'), "/home/u/Documents/tye-parts")   # not a folder
        self.assertEqual(out(b'XDG_DOCUMENTS_DIR="/gone"\n', dirs=()), "/home/u/tye-parts")
        del seen[:]
        out(b"", {"XDG_CONFIG_HOME": "relative/conf"})
        self.assertEqual(seen, ["/home/u/.config/user-dirs.dirs"])
        del seen[:]
        out(b"", {"XDG_CONFIG_HOME": "/etc/u"})
        self.assertEqual(seen, ["/etc/u/user-dirs.dirs"])
        # macOS never reads user-dirs.dirs
        del seen[:]
        folder, _ = m.resolve_output_dir({}, "Darwin", "/Users/u", isdir=lambda p: False,
                                         user_dirs_reader=reader_of(b'XDG_DOCUMENTS_DIR="/data/docs"\n'))
        self.assertEqual((folder, seen), ("/Users/u/tye-parts", []))

    def test_G1_CFG_05_quoted_path_settings(self):
        m = mod()
        self.assertEqual(m.resolve_output_dir({"TYE_OUTPUT_DIR": ' "C:\\Users\\u\\My Parts" '}, "Windows",
                                              "C:\\Users\\u"), ("C:\\Users\\u\\My Parts", None))
        self.assertEqual(m.resolve_output_dir({"TYE_OUTPUT_DIR": "'/home/u/my parts'"}, "Linux", "/home/u"),
                         ("/home/u/my parts", None))
        self.assertEqual(m.resolve_state_dir({"TYE_STATE_DIR": '"/var/tye state"'}, "Linux", "/home/u"),
                         "/var/tye state")
        self.assertEqual(m.env_value({"TYE_API_KEY_FILE": '"/k"'}, "TYE_API_KEY_FILE"), "/k")
        self.assertEqual(m.env_value({"TYE_BASE_URL": '"x"'}, "TYE_BASE_URL"), '"x"')     # not a path setting
        self.assertEqual(m.strip_quotes("'\"a\"'"), '"a"')                                   # one pair only
        self.assertEqual(m.strip_quotes('"a'), '"a')
        key_file = common.write_key_file()
        self.assertEqual(m.read_key({"TYE_API_KEY_FILE": '"%s"' % key_file}), (common.FAKE_KEY, None))
        ca = certgen.ensure()["ca"]
        cfg = m.Config({"TYE_CA_FILE": " '%s' " % ca, "TYE_STATE_DIR": common.fresh_dir("state"),
                        "TYE_OUTPUT_DIR": '"%s"' % common.fresh_dir("out")})
        self.assertEqual((cfg.ca_file, cfg.ca_count, cfg.ca_error), (ca, 1, None))
        self.assertIsNone(cfg.output_error)

    def test_G1_CFG_06_unset_markers(self):
        m = mod()
        for raw in ("${env:X}", "${input:k}", "${user_config.x}", "null", "undefined", "$X", "${X}", "%X%",
                    "$TYE_OUTPUT_DIR", "${TYE_OUTPUT_DIR}", "%TYE_OUTPUT_DIR%", ' "null" '):
            env = {"TYE_OUTPUT_DIR": raw, "TYE_STATE_DIR": common.fresh_dir("state")}
            self.assertIsNone(m.env_value(env, "TYE_OUTPUT_DIR"), raw)
            folder, err = m.resolve_output_dir(env, "Linux", "/home/u", isdir=lambda p: False,
                                               user_dirs_reader=lambda p: b"")
            self.assertEqual((folder, err), ("/home/u/tye-parts", None), raw)
            cfg = m.Config(env)
            self.assertTrue(cfg.output_placeholder, raw)
            self.assertIsNone(cfg.output_error, raw)
        # own name even when set
        self.assertIsNone(m.env_value({"TYE_OUTPUT_DIR": "$TYE_OUTPUT_DIR"}, "TYE_OUTPUT_DIR"))
        # a set variable is expanded, not unset
        self.assertEqual(m.resolve_output_dir({"TYE_OUTPUT_DIR": "$HOME", "HOME": "/home/u"}, "Linux", "/home/u"),
                         ("/home/u", None))
        self.assertEqual(m.resolve_output_dir({"TYE_OUTPUT_DIR": "${HOME}", "HOME": "/home/u"}, "Linux",
                                              "/home/u"), ("/home/u", None))
        self.assertEqual(m.resolve_output_dir({"TYE_OUTPUT_DIR": "%USERPROFILE%", "USERPROFILE": "C:\\Users\\u"},
                                              "Windows", "C:\\Users\\u"), ("C:\\Users\\u", None))
        self.assertEqual(m.env_value({"TYE_OUTPUT_DIR": "$HOME/parts"}, "TYE_OUTPUT_DIR"), "$HOME/parts")
        # the key: a ${env:...} left by a host is no key
        self.assertEqual(m.read_key({"TYE_API_KEY": "${env:TYE_KEY}"})[1], m.NO_KEY_TEXT)
        self.assertEqual(m.key_source({"TYE_API_KEY_FILE": "${input:keyfile}", "TYE_API_KEY": "%NOPE_X%"}), "missing")

    def test_G1_CFG_07_key_file_encodings(self):
        m = mod()
        text = "\n" + common.FAKE_KEY + "\n"

        def key_from(data):
            path = os.path.join(common.KEYS_DIR, "enc_%d_%s.txt" % (len(data), time.monotonic_ns()))
            with open(path, "wb") as f:
                f.write(data)
            return m.read_key({"TYE_API_KEY_FILE": path})

        good = (text.encode("utf-8"), b"\xef\xbb\xbf" + text.encode("utf-8"),
                b"\xff\xfe" + text.encode("utf-16-le"), b"\xfe\xff" + text.encode("utf-16-be"),
                text.replace("\n", "\r\n").encode("utf-8"),
                b"\xff\xfe" + text.replace("\n", "\r\n").encode("utf-16-le"))
        for data in good:
            self.assertEqual(key_from(data), (common.FAKE_KEY, None), data[:4])
        self.assertEqual(key_from(text.encode("utf-16-le")), (None, m.BAD_KEY_TEXT))

    def test_G1_CFG_07b_key_file_mode_warning(self):
        # The key-file 0o077 warning (spec 8.2 item 5). Runs only where chmod works (a Linux or macOS file
        # system). Added in G1.5; it has not run on this build's two test systems, which both lack POSIX
        # modes.
        if os.name != "posix":
            raise unittest.SkipTest("POSIX file modes only (Windows has no group or other mode bits)")
        m = mod()
        path = common.write_key_file()
        os.chmod(path, 0o600)
        if os.stat(path).st_mode & 0o077:
            raise unittest.SkipTest("drvfs: no POSIX modes (chmod has no effect on WSL's D: mount)")

        def read():
            buf = io.BytesIO()
            wrapper = io.TextIOWrapper(buf, encoding="utf-8")
            old = sys.stderr
            sys.stderr = wrapper
            try:
                got = m.read_key({"TYE_API_KEY_FILE": path})
            finally:
                sys.stderr = old
                wrapper.flush()
            data = buf.getvalue()
            wrapper.detach()
            return got, data
        got, err = read()
        self.assertEqual(got, (common.FAKE_KEY, None))
        self.assertNotIn(b"readable by other users", err)
        os.chmod(path, 0o644)
        got, err = read()
        self.assertEqual(got, (common.FAKE_KEY, None))                  # a warning, not a refusal
        self.assertIn(b"tye-mcp: key file is readable by other users; run chmod 600 ", err)
        self.assertNotIn(common.FAKE_KEY.encode("ascii"), err)

    def test_G1_CFG_08_budget_number_forms(self):
        m = mod()
        self.assertEqual(m.build_budget("55,5"), (55.5, None))
        self.assertEqual(m.build_budget(" 30 "), (30.0, None))
        self.assertEqual(m.build_budget("abc"), (55.0, "TYE_BUILD_TIMEOUT_S is not a number; using 55"))
        self.assertEqual(m.build_budget("1,000.5")[1], "TYE_BUILD_TIMEOUT_S is not a number; using 55")
        self.assertEqual(m.Config({"TYE_BUILD_TIMEOUT_S": "60,5", "TYE_STATE_DIR": common.fresh_dir("s")}).budget_s,
                         60.5)

    def test_G1_CFG_10_examples_follow_the_os(self):
        m = mod()
        self.assertEqual(m.example_folder("Windows"), "C:\\tye-parts")
        self.assertEqual(m.example_folder("Darwin"), "~/tye-parts")
        self.assertEqual(m.example_folder("Linux"), "~/tye-parts")
        for system, home, state in (("Windows", "C:\\Users\\u", "C:\\s"), ("Darwin", "/Users/u", "/s"),
                                    ("Linux", "/home/u", "/s")):
            for host in ("mcpb", "claude-plugin"):
                cfg = m.Config({"TYE_HOST": host, "TYE_OUTPUT_DIR": "parts", "TYE_STATE_DIR": state},
                               {"system": system, "home": home})
                self.assertIn("must be a full path such as %s." % m.example_folder(system), cfg.output_error)
                self.assertEqual("Pick the folder with Browse." in cfg.output_error, host == "mcpb")
        self.assertIn("C:\\tye-parts", m.unwritable_text("C:\\x", OSError(errno.EACCES, "x"), "Windows"))
        self.assertIn("~/tye-parts", m.unwritable_text("/x", OSError(errno.EPERM, "x"), "Darwin"))
        with open(common.SERVER, encoding="ascii") as f:
            src = f.read()
        for bad in ("D:\\\\", "D:/", "D:\\tye", "tye-parts\\\\D"):
            self.assertNotIn(bad, src)


class TestHostTextsStdio(unittest.TestCase):
    def setUp(self):
        self.fake = fake_tye.FakeTye()
        self.addCleanup(self.fake.stop)

    def test_G1_CFG_09_host_texts(self):
        m = mod()
        routes = [(h, {"TYE_HOST": h}) for h in HOSTS] + [("mcpb", {"TYE_MCPB": "1"})]
        for host, env in routes:
            s = ServerProcess(self.fake.url, key=None, env_extra=env, name="g1-cfg-09-nokey-" + host)
            self.addCleanup(s.stop)
            s.init()
            self.assertIn("host %s," % host, s.stderr_text() or "")
            text = result_text(s.call("tye_build_step", {"features": BOX}))
            self.assertIn(m.no_key_text(host), text, host)
            self.assertIn(m.KEY_SENTENCE, text)
            s.stop()
            s = ServerProcess(self.fake.url, key="env", env_extra=env, name="g1-cfg-09-401-" + host)
            self.addCleanup(s.stop)
            s.init()
            fix = m.KEY_FIX_HOST.get(host, m.KEY_FIX_ENV)
            self.fake.push(fake_tye.F401())
            text = result_text(s.call("tye_build_step", {"features": BOX}))
            self.assertIn("(HTTP 401)", text)
            self.assertIn(fix, text, host)
            self.assertIn(m.KEY_SENTENCE, text)
            n = self.fake.count
            hold = result_text(s.call("tye_build_step", {"features": BOX}))
            self.assertEqual(self.fake.count, n)                         # held: not sent
            self.assertIn("(HTTP 401). %s %s Then try again." % (fix, m.KEY_SENTENCE), hold, host)
            s.stop()
        # a plan 403 is not a key problem: its hold names the plan, not a key fix
        s = ServerProcess(self.fake.url, key="file", name="g1-cfg-09-403")
        self.addCleanup(s.stop)
        s.init()
        self.fake.push(fake_tye.F403())
        result_text(s.call("tye_build_step", {"features": BOX}))
        n = self.fake.count
        hold = result_text(s.call("tye_build_step", {"features": BOX}))
        self.assertEqual(self.fake.count, n)
        self.assertIn("(HTTP 403), most likely because the account has no API access now.", hold)


# ---------------------------------------------------------------------------------------------
# G1_I18N
# ---------------------------------------------------------------------------------------------

class TestI18n(unittest.TestCase):
    def test_G1_I18N_02_non_ascii_homes(self):
        m = mod()
        whome = "C:\\Users\\" + THAI
        env = {"USERPROFILE": whome, "LOCALAPPDATA": whome + "\\AppData\\Local"}
        self.assertEqual(m.resolve_output_dir(env, "Windows", None, lambda: None, lambda: None),
                         (whome + "\\Documents\\tye-parts", None))
        self.assertEqual(m.resolve_state_dir(env, "Windows"), whome + "\\AppData\\Local\\tye-mcp")
        self.assertEqual(m.expand_path("~\\key.txt", env, "Windows", whome), whome + "\\key.txt")
        self.assertEqual(m.expand_path("%USERPROFILE%\\k", env, "Windows", whome), whome + "\\k")
        for system, home in (("Linux", "/home/\u00e9l\u00e8ve " + THAI), ("Darwin", "/Users/\u0436\u0435\u043d\u044f")):
            env = {"HOME": home}
            folder, err = m.resolve_output_dir(env, system, None, isdir=lambda p: p == home + "/Documents",
                                               user_dirs_reader=lambda p: b"")
            self.assertEqual((folder, err), (home + "/Documents/tye-parts", None))
            self.assertTrue(m.resolve_state_dir(env, system).startswith(home + "/"))
            self.assertEqual(m.expand_path("~/k", env, system, home), home + "/k")
        # a real folder with a non-ASCII name holds the key file
        d = os.path.join(common.KEYS_DIR, "key-" + THAI + "-\u4e2d\u6587 & it's")
        os.makedirs(d)
        path = os.path.join(d, "api key.txt")
        shutil.copyfile(common.write_key_file(), path)
        self.assertEqual(m.read_key({"TYE_API_KEY_FILE": path}), (common.FAKE_KEY, None))

    def test_G1_I18N_04_times_with_offsets(self):
        m = mod()
        t0 = 1767225600.0          # 2026-01-01 00:00:00 UTC
        want = {
            0: ["00:00 UTC (in 30 s)", "00:10 UTC (in 10 min)", "03:00 UTC (in 3 h)", "2026-01-02 06:00 UTC (in 30 h)"],
            25200: ["07:00 UTC+07:00 (in 30 s)", "07:10 UTC+07:00 (in 10 min)", "10:00 UTC+07:00 (in 3 h)",
                    "2026-01-02 13:00 UTC+07:00 (in 30 h)"],
            -10800: ["21:00 UTC-03:00 (in 30 s)", "21:10 UTC-03:00 (in 10 min)", "00:00 UTC-03:00 (in 3 h)",
                     "2026-01-02 03:00 UTC-03:00 (in 30 h)"],
            20700: ["05:45 UTC+05:45 (in 30 s)", "05:55 UTC+05:45 (in 10 min)", "08:45 UTC+05:45 (in 3 h)",
                    "2026-01-02 11:45 UTC+05:45 (in 30 h)"],
            49500: ["13:45 UTC+13:45 (in 30 s)", "13:55 UTC+13:45 (in 10 min)", "16:45 UTC+13:45 (in 3 h)",
                    "2026-01-02 19:45 UTC+13:45 (in 30 h)"],
        }
        for off, texts in want.items():
            got = [m.hhmm(t0 + d, t0, off) for d in (30, 600, 3 * 3600, 30 * 3600)]
            self.assertEqual(got, texts, off)
        self.assertEqual(m.hhmm(t0 + 7199, t0, 0), "01:59 UTC (in 120 min)")
        self.assertEqual(m.hhmm(t0 + 7201, t0, 0), "02:00 UTC (in 3 h)")             # hours round up
        self.assertEqual(m.hhmm(t0 - 180, t0, 0), "23:57 UTC (3 min ago)")
        self.assertEqual(m.hhmm(float("nan"), t0), "later")
        local = m.hhmm(time.time() + 600)
        self.assertRegex(local, r"^\d\d:\d\d UTC([+-]\d\d:\d\d)? \(in (10 min|600 s|9 min)\)$")
        self.assertTrue(all(ord(c) < 128 for c in local))


# ---------------------------------------------------------------------------------------------
# G1_FS: the write probe
# ---------------------------------------------------------------------------------------------

class TestProbe(unittest.TestCase):
    def setUp(self):
        self.fake = fake_tye.FakeTye()
        self.addCleanup(self.fake.stop)

    def test_G1_FS_01_probe_failures(self):
        m = mod()
        self.assertEqual(m.LONGEST_NAME, 85)
        name = m.probe_name()
        self.assertEqual(len(name), 85)
        self.assertTrue(m.PROBE_RE.fullmatch(name))
        self.assertNotEqual(name, m.probe_name())
        errors = [OSError(errno.EACCES, "Zugriff verweigert"), OSError(errno.ENAMETOOLONG, "x"),
                  OSError(errno.EROFS, "x"), win_error(5, errno.EACCES), win_error(206)]
        for e in errors:
            def opener(path, flags, mode, e=e):
                self.assertTrue(m.PROBE_RE.fullmatch(os.path.basename(path)))
                raise e
            m_, cfg, b = builder(self.fake.url, hooks={"probe_open": opener})
            before = counters(b)
            res = b.run({"features": BOX}, m.Call(1, common.MODERN))
            core = m.unwritable_text(cfg.output_dir, e, cfg.system)
            self.assertEqual(res.text, "[OUTPUT_UNWRITABLE] %s Nothing was sent to ty\\e. %s" % (
                core, cfg.where("the folder", "TYE_OUTPUT_DIR")))
            self.assertNotIn("Zugriff", res.text)
            self.assertEqual(counters(b), before)
            self.assertEqual(os.listdir(cfg.output_dir), [])
        self.assertEqual(self.fake.count, 0)
        # the OS texts, by errno and winerror on each OS
        mac = m.unwritable_text("/Users/u/Documents/tye-parts", OSError(errno.EPERM, "x"), "Darwin")
        self.assertIn("macOS did not allow writing to /Users/u/Documents/tye-parts.", mac)
        self.assertIn("Privacy & Security > Files and Folders", mac)
        for e in (OSError(errno.EACCES, "x"), win_error(5, errno.EACCES)):
            self.assertIn("Controlled folder access", m.unwritable_text("C:\\Users\\u\\Documents", e, "Windows"))
        for e, system in ((OSError(errno.ENAMETOOLONG, "x"), "Linux"), (win_error(206), "Windows")):
            self.assertIn("The folder path is too long for this computer.", m.unwritable_text("/x", e, system))
        self.assertIn("LongPathsEnabled", m.unwritable_text("C:\\x", win_error(206), "Windows"))
        self.assertNotIn("LongPathsEnabled", m.unwritable_text("/x", OSError(errno.ENAMETOOLONG, "x"), "Linux"))
        self.assertEqual(m.unwritable_text("/mnt/ro", OSError(errno.EROFS, "x"), "Linux"),
                         "The folder is read-only.")
        self.assertEqual(m.unwritable_text("/x", OSError(errno.EIO, "x"), "Linux"),
                         "This computer could not write to /x (EIO).")
        # mcpb: the setting is named the way the user sees it
        m_, cfg, b = builder(self.fake.url, {"TYE_HOST": "mcpb"},
                             {"probe_open": lambda *a: (_ for _ in ()).throw(OSError(errno.EIO, "x"))})
        res = b.run({"features": BOX}, m.Call(1, common.MODERN))
        self.assertIn("Settings > Extensions", res.text)
        self.assertNotIn("TYE_OUTPUT_DIR", res.text)

    def test_G1_FS_02_long_paths(self):
        m = mod()
        base = common.fresh_dir("long", create=True)
        folder = base
        while len(folder) < 260:
            folder = os.path.join(folder, "a" * 40)
        e = win_error(206) if os.name == "nt" else OSError(errno.ENAMETOOLONG, "x")

        def opener(path, flags, mode):
            raise e

        m_, cfg, b = builder(self.fake.url, {"TYE_OUTPUT_DIR": folder}, {"probe_open": opener})
        res = b.run({"features": BOX}, m.Call(1, common.MODERN))
        self.assertTrue(res.text.startswith("[OUTPUT_UNWRITABLE] The folder path is too long for this computer."),
                        res.text)
        self.assertEqual(self.fake.count, 0)
        if os.name != "nt":
            folder = os.path.join(base, "b" * 256)          # one component longer than 255 bytes
            m_, cfg, b = builder(self.fake.url, {"TYE_OUTPUT_DIR": folder})
            res = b.run({"features": BOX}, m.Call(1, common.MODERN))
            self.assertTrue(res.text.startswith("[OUTPUT_UNWRITABLE] The folder path is too long"), res.text)
            self.assertEqual(self.fake.count, 0)

    def test_G1_FS_02b_long_path_real_windows(self):
        if os.name != "nt":
            raise unittest.SkipTest("Windows only (the POSIX real-OS case is in test_G1_FS_02_long_paths)")
        m = mod()
        folder = common.fresh_dir("long", create=True)
        while len(folder) < 270:
            folder = os.path.join(folder, "a" * 40)
        try:
            import winreg
            k = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem")
            enabled = winreg.QueryValueEx(k, "LongPathsEnabled")[0]
            winreg.CloseKey(k)
        except OSError:
            enabled = 0
        if enabled == 1:
            raise unittest.SkipTest("LongPathsEnabled is 1 on this computer: the real-OS long path case "
                                    "cannot fail here")
        m_, cfg, b = builder(self.fake.url, {"TYE_OUTPUT_DIR": os.path.join(folder, "c" * 40)})
        res = b.run({"features": BOX}, m.Call(1, common.MODERN))
        self.assertTrue(res.text.startswith("[OUTPUT_UNWRITABLE] The folder path is too long"), res.text)
        self.assertEqual(self.fake.count, 0)

    def test_G1_FS_03_old_probe_leftovers(self):
        m = mod()
        folder = common.fresh_dir("leftovers", create=True)
        now = time.time()
        old, fresh, other = m.probe_name(), m.probe_name(), ".tye-mcp-probe-zz.tmp"
        for n, age in ((old, 7200), (fresh, 60), (other, 7200)):
            p = os.path.join(folder, n)
            open(p, "wb").close()
            os.utime(p, (now - age, now - age))
        self.assertIsNone(m.probe_folder(folder, now=now))
        self.assertEqual(sorted(os.listdir(folder)), sorted([fresh, other]))
        # a build with a clock two hours ahead removes the newer probe too; a non-probe name stays
        m_, cfg, b = builder(self.fake.url, {"TYE_OUTPUT_DIR": folder}, {"clock": lambda: now + 7200})
        res = b.run({"features": BOX}, m.Call(1, common.MODERN))
        self.assertFalse(res.is_error, res.text)
        self.assertNotIn(fresh, os.listdir(folder))
        self.assertIn(other, os.listdir(folder))
        listing = m.tool_list_builds(cfg, {})
        self.assertNotIn(".tye-mcp-probe", listing.text)
        self.assertIn("1 STEP files", listing.text)


# ---------------------------------------------------------------------------------------------
# G1_LN: the POSIX launcher
# ---------------------------------------------------------------------------------------------

def find_sh():
    if os.name != "nt":
        return "/bin/sh" if os.path.exists("/bin/sh") else shutil.which("sh")
    for p in (shutil.which("sh"),
              os.path.join(os.environ.get("ProgramFiles", "C:\\Program Files"), "Git", "usr", "bin", "sh.exe"),
              os.path.join(os.environ.get("ProgramFiles", "C:\\Program Files"), "Git", "bin", "sh.exe")):
        if p and os.path.isfile(p):
            return p
    return None


def sh_path(p):
    """A path as sh sees it (Git Bash: /d/tmp/...)."""
    p = os.path.abspath(p)
    if os.name != "nt":
        return p
    drive, rest = os.path.splitdrive(p)
    return "/" + drive[0].lower() + rest.replace("\\", "/")


def arg_path(p):
    return os.path.abspath(p).replace("\\", "/")


OLD_DARWIN = ["/Library/Frameworks/Python.framework/Versions/Current/bin/python3"] + [
    "/Library/Frameworks/Python.framework/Versions/3.%d/bin/python3" % v for v in (14, 13, 12, 11, 10)] + [
    "/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/opt/local/bin/python3"]
S27_DARWIN = (["/opt/homebrew/bin/python3", "/usr/local/bin/python3"]
              + ["/Library/Frameworks/Python.framework/Versions/3.%d/bin/python3" % v for v in (14, 13, 12, 11, 10)]
              + ["/Library/Frameworks/Python.framework/Versions/Current/bin/python3", "/opt/local/bin/python3",
                 "$HOME/.pyenv/shims/python3", "$HOME/.local/bin/python3", "$HOME/miniconda3/bin/python3",
                 "$HOME/anaconda3/bin/python3", "/opt/miniconda3/bin/python3"])


class TestLauncherStatic(unittest.TestCase):
    def text(self):
        with open(common.LAUNCHER, "rb") as f:
            return f.read()

    def test_G1_LN_02_posix_sh(self):
        data = self.text()
        self.assertNotIn(b"\r", data)
        self.assertTrue(all(b < 128 for b in data))
        self.assertTrue(data.startswith(b"#!/bin/sh\n"))
        code = "\n".join(x for x in data.decode("ascii").splitlines() if not x.lstrip().startswith("#"))
        for bad in ("[[", "function ", "$'", "=(", "local ", "source ", "echo -e", "${!", "<<<", "pushd"):
            self.assertNotIn(bad, code)
        sh = find_sh()
        if not sh:
            raise unittest.SkipTest("no sh on this computer")
        p = subprocess.run([sh, "-n", sh_path(common.LAUNCHER)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr)

    def test_G1_LN_04_darwin_order_and_no_test_variables(self):
        text = self.text().decode("ascii")
        block = text.split("    Darwin)", 1)[1].split(";;", 1)[0]
        adds = re.findall(r'^\s*add "?([^"\n]+)"?$', block, re.M)
        self.assertEqual(adds, S27_DARWIN)
        for p in OLD_DARWIN:
            self.assertIn(p, adds)
        self.assertIn('[ "$p" = /usr/bin/python3 ] || add "$p"', block)
        code = "\n".join(x for x in text.splitlines() if not x.lstrip().startswith("#"))
        # python3 on PATH: one walk of the absolute entries before the lists (HS11-5), no command -v
        sh_code = code.split('""":"', 1)[1].split('":"""', 1)[0]
        self.assertNotIn("command -v", sh_code)
        walk = '        /*) [ -z "$p" ] && [ -f "$e/python3" ] && [ -x "$e/python3" ] && p=$e/python3 ;;'
        self.assertEqual(sh_code.count(walk), 1)
        self.assertLess(sh_code.find(walk), sh_code.find("case $(uname -s"))
        upper = set(re.findall(r"\$\{?([A-Z_][A-Z0-9_]*)", code))
        self.assertEqual(upper, {"TYE_PYTHON", "HOME", "PATH", "_TYE_MCP_LAUNCHER"})
        self.assertNotIn("TEST", text)
        self.assertIn('exec "$py" -I "$dir/tye_mcp_server.py"', text)
        linux = text.split("    *)\n        add", 1)[1].split(";;", 1)[0]
        self.assertTrue(linux.startswith(' "$p"\n'), linux[:40])
        self.assertLess(linux.find('"$p"'), linux.find("/usr/bin/python3"))


class TestLauncherStubs(unittest.TestCase):
    """G1_LN_01 under Git Bash sh (Windows) or sh (WSL, Linux). Test rails 3 and 4: the stub chosen for
    the final exec runs the real Python as -I tests/guarded_server.py <server> with a closed loopback
    base, and only initialize is sent."""

    def setUp(self):
        self.sh = find_sh()
        if not self.sh:
            raise unittest.SkipTest("no sh on this computer")
        self.root = common.fresh_dir("launcher", create=True)
        self.launch = os.path.join(self.root, "server")
        os.makedirs(self.launch)
        # In this copy of the launcher, the fixed S27 Darwin paths point into the test folder ("fixed/",
        # where nothing exists unless a case puts a stub there). So a real Python at one of those paths
        # (on a Mac, or a Linux image with /usr/local/bin/python3) cannot decide the Darwin cases, and
        # they run on every computer. The order, the $HOME paths and everything else come unchanged
        # from the launcher under test.
        self.fixed = sh_path(os.path.join(self.root, "fixed"))
        with open(common.LAUNCHER, encoding="ascii") as f:
            text = f.read()
        head, rest = text.split("    Darwin)\n", 1)
        block, tail = rest.split(";;", 1)
        moved, n = re.subn(r"^(\s*add )(/\S+)$", lambda h: '%s"%s%s"' % (h.group(1), self.fixed, h.group(2)),
                           block, flags=re.M)
        self.assertEqual(n, len([p for p in S27_DARWIN if p.startswith("/")]))
        with open(os.path.join(self.launch, "run_posix.sh"), "w", encoding="ascii", newline="\n") as f:
            f.write(head + "    Darwin)\n" + moved + ";;" + tail)
        self.home = os.path.join(self.root, "home")
        os.makedirs(self.home)
        s = __import__("socket").socket()
        s.bind(("127.0.0.1", 0))
        self.base = "http://127.0.0.1:%d" % s.getsockname()[1]
        s.close()

    def stub(self, folder, name, version, ca=True):
        d = os.path.join(self.root, folder)
        os.makedirs(d, exist_ok=True)
        ver_ok = version >= (3, 10)
        path = os.path.join(d, name)
        with open(path, "w", encoding="ascii", newline="\n") as f:
            f.write('#!/bin/sh\n'
                    'if [ "$1" = "-I" ] && [ "$2" = "-c" ]; then\n'
                    '    case $3 in\n'
                    '        *get_default_verify_paths*) exit %d ;;\n'
                    '    esac\n'
                    '    exit %d\n'
                    'fi\n'
                    'echo "STUB-CHOSEN %s" >&2\n'
                    'exec "%s" -I "%s" "%s"\n' % (0 if ver_ok and ca else 1, 0 if ver_ok else 1, folder + "/" + name,
                                                  sh_path(sys.executable), arg_path(common.GUARDED),
                                                  arg_path(common.SERVER)))
        os.chmod(path, 0o755)
        return sh_path(path)

    def uname_darwin(self, name="Darwin"):
        d = os.path.join(self.root, "uname-" + name)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "uname"), "w", encoding="ascii", newline="\n") as f:
            f.write("#!/bin/sh\necho %s\n" % name)
        os.chmod(os.path.join(d, "uname"), 0o755)
        return sh_path(d)

    def launch_with(self, path_dirs, tye_python=None):
        env = dict((k, v) for k, v in os.environ.items() if not k.upper().startswith("TYE_"))
        env.update({"TYE_BASE_URL": self.base, "TYE_STATE_DIR": common.fresh_dir("state"),
                    "TYE_OUTPUT_DIR": common.fresh_dir("out"), "HOME": self.home})
        if tye_python is not None:
            env["TYE_PYTHON"] = tye_python
        req = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                          "params": {"protocolVersion": "2025-11-25", "capabilities": {},
                                     "clientInfo": {"name": "tests", "version": "1"}}}) + "\n"
        p = subprocess.run([self.sh, "-c", 'PATH=$1; export PATH; exec /bin/sh "$0"',
                            sh_path(os.path.join(self.launch, "run_posix.sh")), ":".join(path_dirs + ["/usr/bin", "/bin"])],
                           input=req.encode("ascii"), stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                           timeout=90, cwd=self.root)
        err = p.stderr.decode("utf-8", "replace")
        self.assertNotIn("NON_LOOPBACK", err)
        for line in p.stdout.decode("utf-8", "replace").splitlines():
            self.assertEqual(json.loads(line).get("jsonrpc"), "2.0", line)     # nothing else on stdout
        chosen = re.findall(r"STUB-CHOSEN (\S+)", err)
        if chosen:
            self.assertIn('"serverInfo"', p.stdout.decode("utf-8", "replace"))
        return p, chosen, err

    def test_G1_LN_01_selection(self):
        darwin, linux = self.uname_darwin(), self.uname_darwin("Linux")
        a = self.stub("tp", "py_a", (3, 12))
        noca = self.stub("tp", "py_noca", (3, 12), ca=False)
        old = self.stub("tp", "py39", (3, 9))
        self.stub("pathb", "python3", (3, 13))
        pathb = sh_path(os.path.join(self.root, "pathb"))
        cases = (
            ("TYE_PYTHON first", [darwin, pathb], a, "tp/py_a"),
            ("placeholder ignored", [darwin, pathb], "${user_config.python}", "pathb/python3"),
            ("${env:..} ignored", [darwin, pathb], "${env:PY}", "pathb/python3"),
            ("own name ignored", [darwin, pathb], "$TYE_PYTHON", "pathb/python3"),
            ("quoted", [darwin, pathb], ' "%s" ' % a, "tp/py_a"),
            ("3.9 skipped", [darwin, pathb], old, "pathb/python3"),
            ("no CA loses in pass 1", [darwin, pathb], noca, "pathb/python3"),
            ("no CA alone: pass 2", [darwin], noca, "tp/py_noca"),
            ("linux list: command -v first", [linux, pathb], None, "pathb/python3"),
        )
        for label, dirs, tp, want in cases:
            with self.subTest(label):
                p, chosen, err = self.launch_with(dirs, tp)
                self.assertEqual(chosen, [want], "%s: %s" % (label, err[-800:]))
                self.assertEqual(p.returncode, 0, label)
        self.assertNotIn("not an executable file", self.launch_with([darwin, pathb], "${user_config.python}")[2])
        # the Darwin list order (S27), with stubs at the fixed paths of this copy: Homebrew, then
        # /usr/local, then the python.org framework builds, before PATH; a newer framework build first;
        # pass 1 skips a Python without CA certificates for a later one with them
        fixed = lambda path: "fixed" + path
        order = (("Homebrew before /usr/local and PATH", ["/opt/homebrew/bin/python3", "/usr/local/bin/python3"],
                  "/opt/homebrew/bin/python3", True),
                 ("/usr/local before the framework", ["/usr/local/bin/python3",
                                                      "/Library/Frameworks/Python.framework/Versions/3.14/bin/python3"],
                  "/usr/local/bin/python3", True),
                 ("3.14 framework before 3.12", ["/Library/Frameworks/Python.framework/Versions/3.12/bin/python3",
                                                 "/Library/Frameworks/Python.framework/Versions/3.14/bin/python3"],
                  "/Library/Frameworks/Python.framework/Versions/3.14/bin/python3", True),
                 ("no CA at Homebrew: pass 1 takes MacPorts", ["/opt/homebrew/bin/python3", "/opt/local/bin/python3"],
                  "/opt/local/bin/python3", False))
        for label, paths, want, ca in order:
            with self.subTest(label):
                shutil.rmtree(os.path.join(self.root, "fixed"), ignore_errors=True)
                for path in paths:
                    self.stub(os.path.dirname(fixed(path)), "python3", (3, 12),
                              ca=ca or path != "/opt/homebrew/bin/python3")
                p, chosen, err = self.launch_with([darwin, pathb])
                self.assertEqual(chosen, [fixed(want)], "%s: %s" % (label, err[-800:]))
                self.assertEqual(p.returncode, 0, label)
        shutil.rmtree(os.path.join(self.root, "fixed"), ignore_errors=True)

    def test_G1_LN_01_none_found(self):
        darwin = self.uname_darwin()
        p, chosen, err = self.launch_with([darwin])
        self.assertEqual(chosen, [])
        self.assertEqual(p.returncode, 1, err)
        self.assertEqual(p.stdout, b"")
        self.assertIn("Python 3.10+", err)
        self.assertIn("TYE_PYTHON", err)
        # /usr/bin/python3 is never taken on macOS (it exists on Linux and WSL, not under Git Bash)
        self.assertNotIn("/usr/bin/python3", err)
        p, chosen, err = self.launch_with([darwin], sh_path(os.path.join(self.root, "missing", "python3")))
        self.assertEqual(p.returncode, 1)
        self.assertIn("TYE_PYTHON is not an executable file", err)

    def test_G1_LN_01_not_executable(self):
        # Runs only where chmod works (a Linux or macOS file system). Before G1.5 it skipped everywhere;
        # it has not run on this build's two test systems, which both lack POSIX modes.
        darwin = self.uname_darwin()
        a = self.stub("tp", "py_a", (3, 12))
        real = os.path.join(self.root, "tp", "py_a")
        os.chmod(real, 0o644)
        if os.name == "nt" or os.stat(real).st_mode & 0o111:
            raise unittest.SkipTest("drvfs: no POSIX modes (WSL on D: and Git Bash report every file with a #! "
                                    "line as executable)")
        self.stub("pathb", "python3", (3, 13))
        pathb = sh_path(os.path.join(self.root, "pathb"))
        p, chosen, err = self.launch_with([darwin, pathb], a)
        self.assertIn("TYE_PYTHON is not an executable file", err)
        self.assertEqual(chosen, ["pathb/python3"], err[-800:])
        self.assertEqual(p.returncode, 0)


if __name__ == "__main__":
    unittest.main()
