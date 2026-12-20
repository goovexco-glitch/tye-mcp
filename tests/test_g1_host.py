"""G1_LN_03 (spec section 7, AC8; device check DC-2 of 2026-12-19): tools/host_emulator.py resolves
the win32, darwin and linux commands from the BUILT bundles (the extension .mcpb and the -noruntime
bundle; the uv-TRIAL bundle is resolved only) and starts each route this computer can run, for
initialize and tools/list only, in BOTH ways a host may start a server of type python:

- as written: win32 `py -I <ext>\\server\\tye_mcp_server.py` (Windows only); linux and darwin
  `/bin/sh <ext>/server/run_posix.sh`, run by this computer's sh (WSL sh, or Git Bash sh on Windows,
  where `uname -s` is not Linux and the launcher takes the same "other systems" list); darwin with a
  `uname` stub that prints Darwin and the user_config python_path (TYE_PYTHON) set to the python3 stub;
- replaced: the command becomes the Python that the host found (here: the Python that runs the tests)
  and the args stay. In device check DC-2 (2026-12-19, Windows 11, the current Claude Desktop) the host
  did this with the win32 override, and python.exe stopped on "-3". win32 runs this way on every OS;
  linux and darwin run the launcher as Python, which needs POSIX (its Python part uses os.execv and
  uname, as a Mac or a Linux computer has them).

Negative controls: replaced, the fix-10 win32 args "-3 -I <server>" stop with "Unknown option: -3"
(what DC-2 saw), and the sh part of the launcher alone does not compile as Python. build_mcpb refuses
both. Parity (POSIX only): the sh part and the Python part of the launcher choose the same Python with
the same messages, except the one intended difference (C11-1): when no usual place has a
Python 3.10+, the Python part takes the Python that runs it. Launcher messages: none shows the
TYE_PYTHON value, and a reference to another TYE_ name is not expanded (HS11-1: a fake TEST_ONLY key in
TYE_PYTHON, in TYE_API_KEY, TYE_API_KEY_FILE and in a TYE_PROXY password never reaches stderr; a file
named like that key in the working folder is never run); one line says when TYE_PYTHON is passed over
(HS11-3); and a Python that says it is 3.9 (the real Python with sys.version_info set by a .pth of its
own venv-like folder, so the real version checks of both parts run in it) is never chosen, neither as
TYE_PYTHON nor as the app's Python in the fallback (HS11-7). One line names the Python that runs the
server, with the home folder as ~ (HS11-6). An empty or relative PATH entry never takes the python3 of
the working folder, also with bash as sh (HS11-5). The sh part finds its folder without dirname, and
stops with one line when it cannot (HS11-4). TYE_PYTHON set to the launcher itself is not a Python,
and a copy of the launcher started from inside the launcher stops at once (RV12-NEW-1): those runs
have a cap on processes and end within the handshake limit. A PATH entry that holds a glob, a folder
named python3 and a file that is not executable (where the file system keeps modes) are passed over,
the home folder is never taken as the start of a sibling folder's name, and an empty marker is not
set in either part (RV13L-6).

Test rails 3 and 4: every route that starts the server runs with TYE_BASE_URL set to a loopback port
that the test bound and closed, and the server always runs as `-I tests/guarded_server.py <server>`:
the routes through the launcher reach it only through the python3 stub, which runs the real Python that
way; the python routes get the guard put in front of the server. Only initialize,
notifications/initialized and tools/list are sent. The stub forwards the launcher's version check to the
real Python and answers the certificate-store check itself (yes), so pass 1 of the launcher always takes
the stub and no unguarded Python can be chosen. The parity runs start no server: their Python stubs
print what they were given and exit, and the one real Python they can reach runs a stub server file.
stdout and stderr of every server go into stdio_client.CAPTURED for the end-of-run guard, key and S17
scans.
"""

import contextlib
import copy
import importlib.util
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import unittest
import zipfile

import common
import stdio_client

TOOLS = ["tye_recipe_guide", "tye_check_recipe", "tye_build_step", "tye_list_builds"]
BUNDLES = (("mcpb", []), ("noruntime", ["--noruntime"]))
STATE = {}
POSIX_ONLY = "the Python part of the launcher is for macOS and Linux (os.execv, uname); this is Windows"


def load_tool(name):
    spec = importlib.util.spec_from_file_location("g1host_" + name, os.path.join(common.PKG, "tools", name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def find_sh():
    """The sh of this computer (as in test_g1_srv_a): /bin/sh on POSIX, Git Bash sh on Windows."""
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


def launcher_parts(text):
    """(sh part, Python part) of the sh+Python launcher, split at its two markers."""
    lines = text.split("\n")
    a, b = lines.index('""":"'), lines.index('":"""')
    c = lines.index("0 and 0 <<'0'")
    return "\n".join(lines[a + 1:b]) + "\n", "\n".join(lines[c + 1:-2]) + "\n"


def setUpModule():
    """Build the bundles from this tree (draft) and unpack each as Claude Desktop does."""
    root = common.fresh_dir("g1host", create=True)
    bm = load_tool("build_mcpb")
    STATE["root"], STATE["build_log"], STATE["code"], STATE["ext"] = root, {}, {}, {}
    for name, extra in BUNDLES + (("uv", ["--uv"]),):
        out = os.path.join(root, "tye-mcp-%s.mcpb" % name)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = bm.main(["--src", common.PKG, "--out", out, "--no-sidecar"] + extra)
        STATE["build_log"][name], STATE["code"][name] = buf.getvalue(), code
        ext = os.path.join(root, "Claude Extensions " + name, "local.mcpb.tye-mcp")
        os.makedirs(ext)
        if code == 0:
            with zipfile.ZipFile(out) as z:
                z.extractall(ext)
        STATE["ext"][name] = ext


class Base(unittest.TestCase):

    def bundle(self, name):
        if STATE["code"].get(name) != 0:
            self.fail("build_mcpb (%s) failed:\n%s" % (name, STATE["build_log"].get(name, "")[-3000:]))
        ext = STATE["ext"][name]
        with open(os.path.join(ext, "manifest.json"), "rb") as f:
            return ext, json.loads(f.read().decode("ascii"))

    def setUp(self):
        self.emu = load_tool("host_emulator")
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        self.base = "http://127.0.0.1:%d" % s.getsockname()[1]
        s.close()

    def child_env(self, cfg, home, path=None):
        env = dict((k, v) for k, v in os.environ.items() if not k.upper().startswith("TYE_"))
        env.update(cfg["env"])
        env.update({"TYE_BASE_URL": self.base, "TYE_STATE_DIR": common.fresh_dir("state"),
                    "TYE_OUTPUT_DIR": common.fresh_dir("out"), "HOME": home})
        if path is not None:
            env["PATH"] = path
        return env

    def check_run(self, name, r, manifest):
        cap = {"name": "G1_LN_03 " + name, "stdout": bytearray(r["stdout"]), "stderr": bytearray(r["stderr"])}
        stdio_client.CAPTURED.append(cap)
        err = r["stderr"].decode("utf-8", "replace")
        self.assertNotIn("NON_LOOPBACK", err)
        for line in r["stdout"].decode("utf-8", "replace").splitlines():
            self.assertEqual(json.loads(line).get("jsonrpc"), "2.0", line)     # stdout purity
        self.assertIsNotNone(r["init"], err[-1500:])
        self.assertEqual(r["init"]["serverInfo"]["name"], "tye-mcp")
        self.assertEqual(r["init"]["serverInfo"]["version"], manifest["version"])
        self.assertEqual(r["tools"], TOOLS)
        self.assertIn("tye-mcp %s ready (" % manifest["version"], err)
        self.assertIn("host mcpb", err)
        self.assertEqual(r["returncode"], 0, err[-1500:])
        return err


class TestG1Ln03HostEmulator(Base):

    def test_G1_LN_03_resolves_three_platforms(self):
        uc = {"api_key": common.FAKE_KEY}
        winext = "C:\\Users\\user\\AppData\\Roaming\\Claude\\Claude Extensions\\x"
        # the manifest writes "${__dirname}/server/..." (as 0.1.3 did); Python on Windows takes the "/"
        winserver = winext + "/server/tye_mcp_server.py"
        hostpy = "C:\\Program Files\\Python312\\python.exe"
        for name, _ in BUNDLES:
            ext, manifest = self.bundle(name)
            self.assertEqual(manifest["server"]["type"], "python", name)
            win = self.emu.resolve(manifest, winext, uc, "win32")
            self.assertEqual((win["command"], win["args"]), ("py", ["-I", winserver]), name)
            # replaced (DC-2): the host's own Python, the same args; every arg is valid for python itself
            win = self.emu.resolve(manifest, winext, uc, "win32", host_python=hostpy)
            self.assertEqual((win["command"], win["args"]), (hostpy, ["-I", winserver]), name)
            for plat in ("darwin", "linux"):
                for host_python, command in ((None, "/bin/sh"), ("/opt/homebrew/bin/python3", "/opt/homebrew/bin/python3")):
                    cfg = self.emu.resolve(manifest, "/home/user/.config/Claude/Claude Extensions/x", uc, plat,
                                           host_python=host_python)
                    self.assertEqual(cfg["command"], command, (name, plat))
                    self.assertEqual(cfg["args"], ["/home/user/.config/Claude/Claude Extensions/x/server/run_posix.sh"],
                                     (name, plat))
            for plat in ("win32", "darwin", "linux"):
                cfg = self.emu.resolve(manifest, "/x", uc, plat)
                self.assertEqual(cfg["env"]["TYE_HOST"], "mcpb", plat)
                self.assertEqual(cfg["env"]["TYE_API_KEY"], common.FAKE_KEY, plat)
                self.assertEqual(cfg["env"]["TYE_PYTHON"], "${user_config.python_path}", plat)   # unset marker (S14)
                self.assertIsNone(self.emu.resolve(manifest, "/x", {}, plat), plat)        # required key missing
            cfg = self.emu.resolve(manifest, "/x", dict(uc, python_path="/opt/py/bin/python3"), "darwin")
            self.assertEqual(cfg["env"]["TYE_PYTHON"], "/opt/py/bin/python3")

    def test_G1_LN_03_uv_trial_resolves_and_is_never_replaced(self):
        ext, manifest = self.bundle("uv")
        self.assertEqual(manifest["server"]["type"], "uv")
        for plat in ("win32", "darwin", "linux"):
            for host_python in (None, "/usr/bin/python3"):
                cfg = self.emu.resolve(manifest, "/x", {"api_key": common.FAKE_KEY}, plat, host_python=host_python)
                self.assertEqual(cfg["command"], "uv", plat)
                self.assertEqual(cfg["args"][:3], ["run", "--directory", "/x"], plat)

    def win32_route(self, name, host_python):
        ext, manifest = self.bundle(name)
        cfg = self.emu.resolve(manifest, ext, {"api_key": common.FAKE_KEY}, "win32", host_python=host_python)
        try:
            argv = self.emu.local_argv(cfg)
        except LookupError as e:
            raise unittest.SkipTest(str(e))
        argv = self.emu.insert_guard(argv, common.GUARDED)
        self.assertEqual(argv[1:3], ["-I", common.GUARDED])
        self.assertEqual(os.path.normcase(os.path.abspath(argv[3])),
                         os.path.normcase(os.path.join(ext, "server", "tye_mcp_server.py")))
        home = common.fresh_dir("home", create=True)
        r = self.emu.handshake(argv, self.child_env(cfg, home), timeout=common.wait_s(30), cwd=STATE["root"])
        self.check_run("win32 %s %s" % (name, "replaced" if host_python else "as written"), r, manifest)

    def test_G1_LN_03_win32_route_runs(self):
        if sys.platform != "win32":
            raise unittest.SkipTest("the win32 command as written is py, the Python launcher for Windows")
        for name, _ in BUNDLES:
            with self.subTest(bundle=name):
                self.win32_route(name, None)

    def test_G1_LN_03_win32_route_runs_replaced(self):
        for name, _ in BUNDLES:
            with self.subTest(bundle=name):
                self.win32_route(name, sys.executable)

    def test_G1_LN_03_win32_fix10_args_fail_replaced(self):
        """Negative control: the 0.2.0 fix-10 win32 args, replaced as in DC-2, stop before any code runs."""
        ext, manifest = self.bundle("mcpb")
        old = copy.deepcopy(manifest)
        old["server"]["mcp_config"]["platform_overrides"]["win32"]["args"] = [
            "-3", "-I", "${__dirname}/server/tye_mcp_server.py"]
        cfg = self.emu.resolve(old, ext, {"api_key": common.FAKE_KEY}, "win32", host_python=sys.executable)
        argv = self.emu.insert_guard(self.emu.local_argv(cfg), common.GUARDED)
        p = subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           env=self.child_env(cfg, common.fresh_dir("home", create=True)), timeout=60)
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(p.stdout, b"")
        self.assertIn(b"Unknown option: -3", p.stderr)

    def sh_stubs(self, root, ext, plat):
        stubs = os.path.join(root, "stubs")
        os.makedirs(stubs)
        stub = os.path.join(stubs, "python3")
        real = sh_path(sys.executable)
        server_sh = sh_path(os.path.join(ext, "server", "tye_mcp_server.py"))
        with open(stub, "w", encoding="ascii", newline="\n") as f:
            f.write('#!/bin/sh\n'
                    'if [ "$1" = "-I" ] && [ "$2" = "-c" ]; then\n'
                    '    case $3 in\n'
                    '        *get_default_verify_paths*)\n'
                    '            exec "%s" -I -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" ;;\n'
                    '    esac\n'
                    '    exec "%s" -I -c "$3"\n'
                    'fi\n'
                    'if [ "$1" != "-I" ] || [ "$2" != "%s" ]; then\n'
                    '    echo "STUB-WRONG-ARGS $*" >&2\n'
                    '    exit 3\n'
                    'fi\n'
                    'echo "STUB-CHOSEN python3" >&2\n'
                    'exec "%s" -I "%s" "%s"\n' % (real, real, server_sh, real, arg_path(common.GUARDED),
                                                  arg_path(os.path.join(ext, "server", "tye_mcp_server.py"))))
        os.chmod(stub, 0o755)
        # a uname stub on both routes, so the list under test is the route's own on any host (on a Mac the
        # real uname would pick the Darwin list for the linux route)
        uname = os.path.join(root, "uname")
        os.makedirs(uname)
        with open(os.path.join(uname, "uname"), "w", encoding="ascii", newline="\n") as f:
            f.write("#!/bin/sh\necho %s\n" % ("Darwin" if plat == "darwin" else "Linux"))
        os.chmod(os.path.join(uname, "uname"), 0o755)
        uc = {"api_key": common.FAKE_KEY}
        path_dirs = [sh_path(uname), sh_path(stubs)]
        if plat == "darwin":
            path_dirs = [sh_path(uname)]                     # no python3 on PATH: TYE_PYTHON must win
            uc["python_path"] = sh_path(stub)
        return uc, ":".join(path_dirs + ["/usr/bin", "/bin"])

    def check_stub_route(self, label, r, manifest):
        err = self.check_run(label, r, manifest)
        self.assertEqual(err.count("STUB-CHOSEN python3"), 1, err[-1500:])
        self.assertNotIn("STUB-WRONG-ARGS", err)
        return err

    def sh_route(self, name, plat):
        sh = find_sh()
        if not sh:
            raise unittest.SkipTest("no sh on this computer")
        ext, manifest = self.bundle(name)
        root = common.fresh_dir("ln03-" + plat, create=True)
        home = os.path.join(root, "home")
        os.makedirs(home)
        uc, path = self.sh_stubs(root, ext, plat)
        cfg = self.emu.resolve(manifest, sh_path(ext), uc, plat, home=sh_path(home))
        self.assertEqual(cfg["command"], "/bin/sh")
        self.assertEqual(cfg["args"], [sh_path(ext) + "/server/run_posix.sh"])
        env = self.child_env(cfg, sh_path(home))
        # this computer's sh runs the resolved command with PATH = the stub folders, then the system folders
        argv = [sh, "-c", 'PATH=$1; export PATH; shift; exec /bin/sh "$@"', "ln03", path] + list(cfg["args"])
        r = self.emu.handshake(argv, env, timeout=common.wait_s(30), cwd=root)
        return self.check_stub_route("%s %s as written" % (plat, name), r, manifest)

    def py_route(self, name, plat):
        """The replaced way: this computer's Python runs the launcher (no -I, as an app would)."""
        ext, manifest = self.bundle(name)
        root = common.fresh_dir("ln03py-" + plat, create=True)
        home = os.path.join(root, "home")
        os.makedirs(home)
        uc, path = self.sh_stubs(root, ext, plat)
        cfg = self.emu.resolve(manifest, ext, uc, plat, home=home, host_python=sys.executable)
        self.assertEqual(cfg["command"], sys.executable)
        self.assertEqual(cfg["args"], [ext + "/server/run_posix.sh"])
        argv = self.emu.local_argv(cfg)
        r = self.emu.handshake(argv, self.child_env(cfg, home, path=path), timeout=common.wait_s(30), cwd=root)
        return self.check_stub_route("%s %s replaced" % (plat, name), r, manifest)

    def test_G1_LN_03_linux_route_runs(self):
        for name, _ in BUNDLES:
            with self.subTest(bundle=name):
                err = self.sh_route(name, "linux")
                self.assertNotIn("TYE_PYTHON is not", err)          # the unset ${user_config.python_path} is ignored

    def test_G1_LN_03_darwin_route_runs(self):
        for name, _ in BUNDLES:
            with self.subTest(bundle=name):
                self.sh_route(name, "darwin")

    def test_G1_LN_03_linux_route_runs_replaced(self):
        if os.name == "nt":
            raise unittest.SkipTest(POSIX_ONLY)
        for name, _ in BUNDLES:
            with self.subTest(bundle=name):
                err = self.py_route(name, "linux")
                self.assertNotIn("TYE_PYTHON is not", err)

    def test_G1_LN_03_darwin_route_runs_replaced(self):
        if os.name == "nt":
            raise unittest.SkipTest(POSIX_ONLY)
        for name, _ in BUNDLES:
            with self.subTest(bundle=name):
                self.py_route(name, "darwin")


class TestG1Ln03Launcher(Base):
    """The sh+Python launcher itself, and the build check that keeps a start command valid both ways."""

    def launcher(self):
        ext, manifest = self.bundle("mcpb")
        with open(os.path.join(ext, "server", "run_posix.sh"), "rb") as f:
            return f.read()

    def test_G1_LN_03_launcher_is_sh_and_python(self):
        data = self.launcher()
        with open(os.path.join(common.PKG, "launchers", "run_posix.sh"), "rb") as f:
            self.assertEqual(data, f.read())
        bm = load_tool("build_mcpb")
        self.assertIsNone(bm.python_compile_problem(data))        # Python, warnings as errors
        text = data.decode("ascii")
        sh_part, py_part = launcher_parts(text)
        self.assertNotIn("\\", sh_part)
        self.assertNotIn('"""', sh_part)
        self.assertTrue(sh_part.rstrip("\n").endswith("exit 1"))
        self.assertNotIn("0", py_part.split("\n"))
        self.assertTrue(text.endswith("\n0\n"))
        sh = find_sh()
        if sh:
            p = subprocess.run([sh, "-n", sh_path(os.path.join(common.PKG, "launchers", "run_posix.sh"))],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
            self.assertEqual((p.returncode, p.stderr), (0, b""))

    def test_G1_LN_03_sh_part_alone_fails_replaced(self):
        """Negative control: a launcher that is sh only (the fix-10 kind) does not run as Python."""
        sh_part, _ = launcher_parts(self.launcher().decode("ascii"))
        root = common.fresh_dir("ln03-shonly", create=True)
        p = os.path.join(root, "run_posix.sh")
        with open(p, "w", encoding="ascii", newline="\n") as f:
            f.write("#!/bin/sh\n" + sh_part)
        r = subprocess.run([sys.executable, p], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=60)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(b"SyntaxError", r.stderr)
        self.assertEqual(r.stdout, b"")

    def test_G1_LN_03_build_refuses_a_start_that_fails_one_way(self):
        bm = load_tool("build_mcpb")
        files = {"server/tye_mcp_server.py": b"print(1)\n", "server/run_posix.sh": self.launcher(),
                 "server/sh_only.sh": b"#!/bin/sh\ncase $x in \\$*) ;; esac\n"}
        good = [("platform_overrides.win32", "py", ["-I", "${__dirname}/server/tye_mcp_server.py"]),
                ("platform_overrides.linux", "/bin/sh", ["${__dirname}/server/run_posix.sh"]),
                ("mcp_config", "python3", ["-I", "${__dirname}/server/tye_mcp_server.py"])]
        for where, command, args in good:
            errors = []
            bm.check_python_start(where, command, args, files, errors)
            self.assertEqual(errors, [], where)
        bad = [("py", ["-3", "-I", "${__dirname}/server/tye_mcp_server.py"], "device check DC-2"),
               ("py", ["-V:3.12", "${__dirname}/server/tye_mcp_server.py"], "device check DC-2"),
               ("python3", ["-X", "${__dirname}/server/tye_mcp_server.py"], "not one of"),
               ("/bin/sh", ["${__dirname}/server/sh_only.sh"], "does not run as Python"),
               ("/bin/sh", ["-e", "${__dirname}/server/run_posix.sh"], "takes no option"),
               ("/bin/sh", ["${__dirname}/server/tye_mcp_server.py"], "needs a Python command"),
               ("python3", ["${__dirname}/server/run_posix.sh"], "needs the command /bin/sh"),
               ("python3", ["-I", "${__dirname}/server/missing.py"], "a file in the bundle"),
               ("python3", [], "no args")]
        for command, args, words in bad:
            errors = []
            bm.check_python_start("platform_overrides.win32", command, args, files, errors)
            self.assertTrue(errors, (command, args))
            self.assertIn(words, " ".join(errors), (command, args))


PY_STUB = ('#!/bin/sh\n'
           'if [ "$1" = "-I" ] && [ "$2" = "-c" ]; then\n'
           '    case $3 in *get_default_verify_paths*) exit %d ;; esac\n'
           '    exit %d\n'
           'fi\n'
           'if [ "$1" != "-I" ]; then echo "STUB-WRONG-ARGS $*" >&2; exit 3; fi\n'
           'echo "STUB-CHOSEN %s $2" >&2\n'
           'exit 0\n')
STUB_SERVER = ('import sys\n'
               'sys.stderr.write("STUB-SERVER %s isolated=%d\\n" % (sys.executable, sys.flags.isolated))\n')
HIJACK = 'import sys\nsys.stderr.write("HIJACK\\n")\nraise SystemExit(9)\n'
KEY_TEXT = "gx_TEST_ONLY_" + "launcher_text"                  # a key pasted into "Python to use"
PROXY = "http://tye:TEST_ONLY_" + "pw@127.0.0.1:9"            # a proxy address with a password
NOT_A_FILE = "tye-mcp: TYE_PYTHON is not an executable file; trying the usual places."
NOT_USED = ("tye-mcp: TYE_PYTHON is not used: it is not a working Python 3.10+, or it has no CA certificates and "
            "another Python has them.")
AGAIN = ('tye-mcp: the launcher was started again by itself, so it stops. "Python to use" (TYE_PYTHON) must name a '
         'Python, not a file of the extension.')
NO_FOLDER = ("tye-mcp: the folder of the launcher cannot be read, so the server cannot start. Install the extension "
             "again.")
MARK = "_TYE_MCP_LAUNCHER"
CAP = 60                    # processes over this user's count now; a launcher that starts itself stops there
FEW = 15                    # processes a good launcher run may show (it needs about 5)


def using(path):
    return "tye-mcp: using " + path


def user_tasks():
    """Tasks (threads) of this user now, from /proc (RLIMIT_NPROC counts threads), or None without /proc."""
    if not os.path.isdir("/proc"):
        return None
    uid, n = os.getuid(), 0
    for p in os.listdir("/proc"):
        if p.isdigit():
            try:
                if os.stat("/proc/" + p).st_uid == uid:
                    n += len(os.listdir("/proc/%s/task" % p))
            except OSError:
                pass
    return n


def group_pids(pgid):
    """The live processes of a process group, from /proc."""
    out = set()
    for p in os.listdir("/proc"):
        if p.isdigit():
            try:
                with open("/proc/%s/stat" % p, "rb") as f:
                    st = f.read().decode("ascii", "replace")
                fields = st[st.rindex(")") + 2:].split()
                if int(fields[2]) == pgid and fields[0] != "Z":
                    out.add(int(p))
            except (OSError, ValueError, IndexError):
                pass
    return out


def run_capped(argv, env, cwd, limit_s):
    """Run argv in a session of its own, with at most CAP more tasks of this user (RLIMIT_NPROC), and count
    its process group every 10 ms. The whole group is killed at the end, whatever happened. Returns (exit
    code, or None when it did not end within limit_s; stdout; stderr; processes seen; processes left after
    the kill)."""
    import resource
    import signal
    import threading
    import time
    base = user_tasks()
    if base is None:
        raise unittest.SkipTest("no /proc here to count the processes of the launcher")
    hard = resource.getrlimit(resource.RLIMIT_NPROC)[1]
    limit = base + CAP if hard == resource.RLIM_INFINITY else min(base + CAP, hard)

    def cap():
        resource.setrlimit(resource.RLIMIT_NPROC, (limit, limit))

    p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                         cwd=cwd, start_new_session=True, preexec_fn=cap)
    seen, stop = set([p.pid]), threading.Event()

    def sample():
        while not stop.is_set():
            seen.update(group_pids(p.pid))
            time.sleep(0.01)

    t = threading.Thread(target=sample)
    t.daemon = True
    t.start()
    try:
        out, err = p.communicate(b'{"jsonrpc":"2.0","id":0,"method":"initialize"}\n', timeout=limit_s)
        rc = p.returncode
    except subprocess.TimeoutExpired:
        rc = None
    finally:
        stop.set()
        t.join()
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass
    if rc is None:
        try:
            out, err = p.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            out, err = b"", b""
    left = group_pids(p.pid)
    for _ in range(50):
        if not left:
            break
        time.sleep(0.1)
        left = group_pids(p.pid)
    return rc, out, err, len(seen), len(left)


def make_old_python(folder):
    """A Python that says it is 3.9 (HS11-7): the real Python, linked into a venv-like folder whose .pth
    sets sys.version_info to (3, 9, 18, 'final', 0) at every start, -I included. So the real version
    checks of the launcher run in it and see 3.9 (the stubs answer them by exit code only). Returns its
    path, or None when this computer cannot make it."""
    real = os.path.realpath(sys.executable)
    exe = os.path.join(folder, "bin", "python3")
    try:
        os.makedirs(os.path.dirname(exe))
        os.symlink(real, exe)
    except (OSError, NotImplementedError):
        return None
    with open(os.path.join(folder, "pyvenv.cfg"), "w", encoding="utf-8", newline="\n") as f:
        f.write("home = %s\ninclude-system-site-packages = false\nversion = %d.%d.%d\n"
                % ((os.path.dirname(real),) + tuple(sys.version_info[:3])))
    site = os.path.join(folder, "lib", "python%d.%d" % sys.version_info[:2], "site-packages")
    os.makedirs(site)
    with open(os.path.join(site, "old39.pth"), "w", encoding="ascii", newline="\n") as f:
        f.write("import sys; sys.version_info = (3, 9, 18, 'final', 0)\n")
    r = subprocess.run([exe, "-I", "-c", "import sys; sys.exit(0 if sys.version_info[:2] == (3, 9) else 1)"],
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
    return exe if r.returncode == 0 else None


class TestG1Ln03LauncherParity(unittest.TestCase):
    """The sh part and the Python part make the same choice (POSIX only). No real server starts."""

    @classmethod
    def setUpClass(cls):
        if os.name == "nt":
            raise unittest.SkipTest(POSIX_ONLY)
        cls.root = root = common.fresh_dir("ln03-parity", create=True)
        server = os.path.join(root, "server")
        os.makedirs(server)
        shutil.copy(os.path.join(common.PKG, "launchers", "run_posix.sh"), os.path.join(server, "run_posix.sh"))
        with open(os.path.join(server, "tye_mcp_server.py"), "w", encoding="ascii", newline="\n") as f:
            f.write(STUB_SERVER)
        cls.launcher = os.path.join(server, "run_posix.sh")
        cls.home = os.path.join(root, "home")                 # empty
        os.makedirs(cls.home)
        cls.home2 = os.path.join(root, "home2")               # with ~/.pyenv/shims/python3
        cls.dirs = {}
        for system in ("Darwin", "Linux"):
            d = os.path.join(root, "uname-" + system)
            os.makedirs(d)
            with open(os.path.join(d, "uname"), "w", encoding="ascii", newline="\n") as f:
                f.write("#!/bin/sh\necho %s\n" % system)
            os.chmod(os.path.join(d, "uname"), 0o755)
            cls.dirs[system] = d
        cls.py = {}
        for folder, name, ok_ver, ok_ca in (("tp", "py_a", 1, 1), ("tp", "py_noca", 1, 0), ("tp", "py39", 0, 0),
                                            ("pathb", "python3", 1, 1), ("home2/.pyenv/shims", "python3", 1, 1),
                                            ("pathn", "python3", 1, 0)):
            d = os.path.join(root, folder)
            os.makedirs(d, exist_ok=True)
            p = os.path.join(d, name)
            with open(p, "w", encoding="ascii", newline="\n") as f:
                f.write(PY_STUB % (0 if ok_ca else 1, 0 if ok_ver else 1, folder + "/" + name))
            os.chmod(p, 0o755)
            cls.py[folder + "/" + name] = p
        cls.dirs["pathb"] = os.path.join(root, "pathb")
        cls.dirs["pathn"] = os.path.join(root, "pathn")                # a 3.10+ without CA certificates
        # RV13L-6: a folder named python3 (not a file), a PATH entry that is a glob for pathb, and a
        # python3 (a 3.10+ with CA certificates) that is not executable
        cls.dirs["dirpy"] = os.path.join(root, "dirpy")
        os.makedirs(os.path.join(cls.dirs["dirpy"], "python3"))
        cls.dirs["glob"] = os.path.join(root, "path[b]")
        cls.dirs["path644"] = os.path.join(root, "path644")
        os.makedirs(cls.dirs["path644"])
        cls.py644 = os.path.join(cls.dirs["path644"], "python3")
        with open(cls.py644, "w", encoding="ascii", newline="\n") as f:
            f.write(PY_STUB % (0, 0, "path644/python3"))
        os.chmod(cls.py644, 0o644)
        cls.modes = not os.access(cls.py644, os.X_OK) and not os.stat(cls.py644).st_mode & 0o111
        # the working folder of every run: it holds a Python stub named like the key, so a launcher that
        # expanded a reference to TYE_API_KEY or TYE_API_KEY_FILE would run it (HS11-1)
        cls.keydir = os.path.join(root, "keydir")
        os.makedirs(cls.keydir)
        # and a python3, which an empty or relative PATH entry would find (HS11-5)
        for name in (common.FAKE_KEY, "python3"):
            planted = os.path.join(cls.keydir, name)
            with open(planted, "w", encoding="ascii", newline="\n") as f:
                f.write(PY_STUB % (0, 0, "keydir/planted"))
            os.chmod(planted, 0o755)
        # CDPATH points at a folder that also has a server/ folder (HS11-4: cd must not use CDPATH)
        os.makedirs(os.path.join(root, "decoy", "server"))
        cls.decoy = os.path.join(root, "decoy")
        # TYE_PYTHON as the launcher itself (RV12-NEW-1): the file, the path spelled another way, a
        # symbolic link to it, and a copy in another folder (which only the marker stops)
        cls.self_refs = [("the launcher", cls.launcher),
                         ("the launcher, another spelling", os.path.join(server, ".", "..", "server", "run_posix.sh"))]
        link = os.path.join(root, "link", "python3")
        os.makedirs(os.path.dirname(link))
        try:
            os.symlink(cls.launcher, link)
            cls.self_refs.append(("a link to the launcher", link))
        except (OSError, NotImplementedError):
            pass
        cls.copy = os.path.join(root, "copy", "run_posix.sh")
        os.makedirs(os.path.dirname(cls.copy))
        shutil.copy(cls.launcher, cls.copy)
        os.chmod(cls.copy, 0o755)
        cls.bash = "/bin/bash" if os.path.isfile("/bin/bash") else shutil.which("bash")
        cls.old39 = make_old_python(os.path.join(root, "old39"))
        hijack = os.path.join(root, "hijack")
        os.makedirs(hijack)
        with open(os.path.join(hijack, "subprocess.py"), "w", encoding="ascii", newline="\n") as f:
            f.write(HIJACK)
        cls.hijack = hijack
        # the fixed macOS places, from the Python part (definitions only: main() runs only as __main__)
        ns = {"__name__": "tye_launcher_lists", "__file__": cls.launcher}
        with open(cls.launcher, "rb") as f:
            exec(compile(f.read().decode("ascii"), cls.launcher, "exec"), ns)
        cls.lists = ns["DARWIN"], ns["OTHER"]
        cls.ns = ns
        cls.darwin_clean = not [x for x in ns["DARWIN"] if x.startswith("/") and os.path.exists(x)]
        # a Python of the app that is not /usr/bin/python3, for the one intended difference (C11-1)
        cls.hostpy = os.path.join(root, "app", "bin", "python3")
        os.makedirs(os.path.dirname(cls.hostpy))
        try:
            os.symlink(os.path.realpath(sys.executable), cls.hostpy)
        except (OSError, NotImplementedError):
            cls.hostpy = None

    def part_env(self, dirs, tye_python, extra=None, home=None, system=True):
        env = {"PATH": ":".join(dirs + (["/usr/bin", "/bin"] if system else [])), "HOME": home or self.home,
               "REFVAR": self.py["tp/py_a"], "TYE_API_KEY": common.FAKE_KEY, "TYE_API_KEY_FILE": common.FAKE_KEY,
               "TYE_PROXY": PROXY}
        if tye_python is not None:
            env["TYE_PYTHON"] = tye_python
        env.update(extra or {})
        return env

    def run_part(self, part, dirs, tye_python, extra=None, py=None, home=None, system=True, cwd=None, script=None,
                 capped=False):
        """Run one part: "sh" (/bin/sh), "bash" (bash in POSIX mode, the /bin/sh of macOS) or "python".
        Returns (exit code, chosen lines, tye-mcp lines); capped=True runs it under run_capped() and
        returns ((exit code, chosen lines, tye-mcp lines), processes seen, processes left)."""
        env = self.part_env(dirs, tye_python, extra, home, system)
        script = script or self.launcher
        if part == "sh":
            argv = ["/bin/sh", script]
        elif part == "bash":
            argv = [self.bash, "--posix", script]
        else:
            argv = [py or sys.executable, script]
        if capped:
            rc, out, err, seen, left = run_capped(argv, env, cwd or self.keydir, common.wait_s(30))
        else:
            p = subprocess.run(argv, input=b'{"jsonrpc":"2.0","id":0,"method":"initialize"}\n', cwd=cwd or self.keydir,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, timeout=120)
            rc, out, err = p.returncode, p.stdout, p.stderr
        for secret in (common.FAKE_KEY, KEY_TEXT, "TEST_ONLY_" + "pw"):     # HS11-1: never in the host log
            self.assertNotIn(secret.encode("ascii"), err, (part, tye_python))
        err = err.decode("utf-8", "replace").replace(self.root + "/", "")
        lines = err.splitlines()
        self.assertNotIn("STUB-WRONG-ARGS", err)
        self.assertNotIn("HIJACK", err)
        self.assertNotIn("keydir/planted", err)
        self.assertEqual(out, b"", (part, err))                    # the launcher never writes stdout
        r = (rc, [l for l in lines if l.startswith(("STUB-CHOSEN ", "STUB-SERVER "))],
             [l for l in lines if l.startswith("tye-mcp:")])
        return (r, seen, left) if capped else r

    def cases(self):
        """(label, PATH folders, TYE_PYTHON, HOME, expected chosen line, expected tye-mcp lines, more
        arguments of run_part). An expectation of None is not checked. The chosen line is checked only
        where nothing on this computer can come first: TYE_PYTHON and the PATH of the Linux list come
        before every fixed place; on the Darwin list the fixed macOS places come first, so those cases are
        checked only when none of them exists here. Each start says which Python runs the server (HS11-6)."""
        d, l, b, py = self.dirs["Darwin"], self.dirs["Linux"], self.dirs["pathb"], self.py
        a = py["tp/py_a"]
        ca, cb = "STUB-CHOSEN tp/py_a server/tye_mcp_server.py", "STUB-CHOSEN pathb/python3 server/tye_mcp_server.py"
        ua, ub = using("tp/py_a"), using("pathb/python3")
        clean = self.darwin_clean
        return [
            ("TYE_PYTHON first", [l, b], a, None, ca, [ua], {}),
            ("placeholder ignored", [l, b], "${user_config.python_path}", None, cb, [ub], {}),
            ("${env:..} ignored", [l, b], "${env:PY}", None, cb, [ub], {}),
            ("${input:..} ignored", [l, b], "${input:x}", None, cb, [ub], {}),
            ("null ignored", [l, b], " null ", None, cb, [ub], {}),
            ("undefined ignored", [l, b], "undefined", None, cb, [ub], {}),
            ("own name ignored", [l, b], "$TYE_PYTHON", None, cb, [ub], {}),
            ("own name braces", [l, b], "${TYE_PYTHON}", None, cb, [ub], {}),
            ("own name percent", [l, b], "%TYE_PYTHON%", None, cb, [ub], {}),
            ("reference", [l, b], "$REFVAR", None, ca, [ua], {}),
            ("reference braces", [l, b], "${REFVAR}", None, ca, [ua], {}),
            ("reference percent", [l, b], "%REFVAR%", None, ca, [ua], {}),
            ("quoted", [l, b], ' "%s" ' % a, None, ca, [ua], {}),
            ("single quoted", [l, b], " '%s'\t" % a, None, ca, [ua], {}),
            ("one quote only", [l, b], '"', None, cb, [NOT_A_FILE, ub], {}),
            ("unset reference", [l, b], "$NOT_SET_ANYWHERE", None, cb, [ub], {}),
            ("digit reference", [l, b], "$1abc", None, cb, [NOT_A_FILE, ub], {}),
            ("bad reference", [l, b], "${FOO:-x}", None, cb, [NOT_A_FILE, ub], {}),
            ("empty braces", [l, b], "${}", None, cb, [NOT_A_FILE, ub], {}),
            ("3.9 skipped", [l, b], py["tp/py39"], None, cb, [NOT_USED, ub], {}),
            ("no CA loses in pass 1", [l, b], py["tp/py_noca"], None, cb, [NOT_USED, ub], {}),
            ("missing file", [l, b], os.path.join(self.root, "missing", "python3"), None, cb, [NOT_A_FILE, ub], {}),
            # HS11-1: the value is never shown; a reference to a TYE_ name is never expanded (the working
            # folder holds an executable named like the key, which an expanded reference would run)
            ("key as the value", [l, b], KEY_TEXT, None, cb, [NOT_A_FILE, ub], {}),
            ("key in a path", [l, b], "/nope/%s/python3" % KEY_TEXT, None, cb, [NOT_A_FILE, ub], {}),
            ("key reference", [l, b], "$TYE_API_KEY", None, cb, [NOT_A_FILE, ub], {}),
            ("key reference braces", [l, b], "${TYE_API_KEY}", None, cb, [NOT_A_FILE, ub], {}),
            ("key reference percent", [l, b], "%TYE_API_KEY%", None, cb, [NOT_A_FILE, ub], {}),
            ("key file reference", [l, b], "$TYE_API_KEY_FILE", None, cb, [NOT_A_FILE, ub], {}),
            ("proxy reference", [l, b], "${TYE_PROXY}", None, cb, [NOT_A_FILE, ub], {}),
            ("linux list: PATH first", [l, b], None, None, cb, [ub], {}),
            ("linux list: no stub", [l], None, None, None, None, {}),
            ("linux list: home place after /usr/bin", [l], None, self.home2, None, None, {}),
            ("darwin list: TYE_PYTHON first", [d, b], a, None, ca, [ua], {}),
            ("darwin list: PATH last", [d, b], None, None, cb if clean else None, None, {}),
            ("darwin list: home place before PATH", [d, b], None, self.home2,
             "STUB-CHOSEN home2/.pyenv/shims/python3 server/tye_mcp_server.py" if clean else None,
             [using("~/.pyenv/shims/python3")] if clean else None, {}),
            ("darwin list: home with a slash at the end", [d, b], None, self.home2 + "/",
             "STUB-CHOSEN home2/.pyenv/shims/python3 server/tye_mcp_server.py" if clean else None,
             [using("~//.pyenv/shims/python3")] if clean else None, {}),
            ("darwin list: no CA alone, pass 2", [d], py["tp/py_noca"], None,
             "STUB-CHOSEN tp/py_noca server/tye_mcp_server.py" if clean else None,
             [using("tp/py_noca")] if clean else None, {}),
            ("darwin list: /usr/bin/python3 on PATH never used", [d], None, None, None, None, {}),
            ("home is /", [l, b], None, "/", cb, [ub], {}),
            # HS11-5: an empty or relative PATH entry would find keydir/python3, the working folder's
            ("empty PATH entry first", ["", l, b], None, None, cb, [ub], {}),
            ("empty PATH entry", [l, "", b], None, None, cb, [ub], {}),
            ("empty PATH entry last", [l, b, ""], None, None, cb, [ub], {"system": False}),
            ("relative PATH entry", [".", l, b], None, None, cb, [ub], {}),
            ("darwin list: empty PATH entry", [d, "", b], None, None, cb if clean else None,
             [ub] if clean else None, {}),
            # HS11-4: no dirname on PATH (only the stub folders); a relative launcher path with CDPATH set
            ("no dirname on PATH", [l, b], None, None, cb, [ub], {"system": False}),
            ("relative launcher path, CDPATH set", [l, b], None, None, cb, [ub],
             {"cwd": self.root, "script": os.path.join("server", "run_posix.sh"), "extra": {"CDPATH": self.decoy}}),
            # RV13L-6: HOME (root/home) is the start of the name of a sibling folder (root/home2): no ~
            ("home is the start of a sibling folder's name", [l, b], py["home2/.pyenv/shims/python3"], None,
             "STUB-CHOSEN home2/.pyenv/shims/python3 server/tye_mcp_server.py", [using("home2/.pyenv/shims/python3")], {}),
            # a PATH entry is a name, not a pattern: path[b] would match pathb
            ("a PATH entry with a glob", [l, self.dirs["glob"], os.path.join(self.root, "home2", ".pyenv", "shims")],
             None, None, "STUB-CHOSEN home2/.pyenv/shims/python3 server/tye_mcp_server.py",
             [using("home2/.pyenv/shims/python3")], {}),
            # a folder named python3 first on PATH is not a Python
            ("a folder named python3 on PATH", [l, self.dirs["dirpy"], b], None, None, cb, [ub], {}),
        ]

    def test_G1_LN_03_sh_and_python_parts_choose_the_same(self):
        for label, dirs, tp, home, expect, msgs, kw in self.cases():
            with self.subTest(case=label):
                kw = dict(kw)
                extra = kw.pop("extra", {})
                r_sh = self.run_part("sh", dirs, tp, home=home, extra=extra, **kw)
                r_py = self.run_part("python", dirs, tp, extra=dict(extra, PYTHONPATH=self.hijack), home=home, **kw)
                self.assertEqual(r_sh, r_py)
                if expect is not None:
                    self.assertEqual(r_sh[0], 0, r_sh)
                    self.assertEqual(r_sh[1], [expect])
                if msgs is not None:
                    self.assertEqual(r_sh[2], msgs)

    def test_G1_LN_03_the_launcher_is_never_its_own_python(self):
        """RV12-NEW-1: "Python to use" set to the launcher itself (also spelled another way, or through a
        symbolic link) is not a Python in either part, and a copy of the launcher elsewhere stops at once
        when it is started as a check, through the exported marker. Each run ends within the handshake
        limit with the "is not used" line, a few processes and none left; the runs have a cap on
        processes and are killed at the end, whatever happens."""
        l, b = self.dirs["Linux"], self.dirs["pathb"]
        want = (0, ["STUB-CHOSEN pathb/python3 server/tye_mcp_server.py"], [NOT_USED, using("pathb/python3")])
        for label, tp in self.self_refs + [("a copy of the launcher", self.copy)]:
            for part in ("sh", "python"):
                with self.subTest(case=label, part=part):
                    extra = {"PYTHONPATH": self.hijack} if part == "python" else {}
                    r, seen, left = self.run_part(part, [l, b], tp, extra=extra, capped=True)
                    self.assertEqual(r, want, "seen %d processes" % seen)
                    self.assertLessEqual(seen, FEW)
                    self.assertEqual(left, 0)

    def test_G1_LN_03_sh_part_never_lists_itself(self):
        """RV12-NEW-1, sh part, traced with sh -x: the launcher (or its other spelling, or a link to it) is
        never added to the list of Pythons. The marker alone would also stop a start of it, so only the
        trace shows that the comparison works. Control: the trace shows the Python that is added."""
        l, b = self.dirs["Linux"], self.dirs["pathb"]
        for label, tp in self.self_refs:
            with self.subTest(case=label):
                env = self.part_env([l, b], tp)
                rc, out, err, seen, left = run_capped(["/bin/sh", "-x", self.launcher], env, self.keydir,
                                                      common.wait_s(30))
                text = err.decode("utf-8", "replace")
                self.assertEqual((rc, out, left), (0, b"", 0), text[-1500:])
                added = lambda path: [x for x in text.splitlines() if re.match(r"\++ add '?%s'?$" % re.escape(path), x)]
                self.assertEqual(added(tp), [])
                self.assertEqual(len(added(self.py["pathb/python3"])), 1, text[-1500:])

    def test_G1_LN_03_python_part_never_lists_itself(self):
        """RV12-NEW-1, Python part: candidates() records TYE_PYTHON as its own (so the "is not used" line
        comes) but does not list it when it is this launcher; a copy is another file and is listed (the
        marker stops it). shown() writes the home folder as ~, as the sh part does."""
        candidates, shown = self.ns["candidates"], self.ns["shown"]
        b = self.dirs["pathb"]
        for label, tp in self.self_refs:
            with self.subTest(case=label):
                found, own = candidates({"TYE_PYTHON": tp, "PATH": b, "HOME": self.home}, "Linux")
                self.assertEqual(own, tp)
                self.assertNotIn(tp, found)
                self.assertEqual(found[0], self.py["pathb/python3"])
        found, own = candidates({"TYE_PYTHON": self.copy, "PATH": b, "HOME": self.home}, "Linux")
        self.assertEqual((found[0], own), (self.copy, self.copy))
        for path, home, want in (("/h/u/bin/python3", "/h/u", "~/bin/python3"), ("/h/u/bin/python3", "/h/u//", "~/bin/python3"),
                                 ("/h/ux/python3", "/h/u", "/h/ux/python3"), ("/h/u", "/h/u", "/h/u"),
                                 ("/usr/bin/python3", "/", "/usr/bin/python3"), ("/usr/bin/python3", "", "/usr/bin/python3")):
            self.assertEqual(shown(path, {"HOME": home}), want, (path, home))

    def test_G1_LN_03_a_start_inside_the_launcher_stops(self):
        """RV12-NEW-1: with the marker set, both parts stop at once with one line and exit 1."""
        l, b = self.dirs["Linux"], self.dirs["pathb"]
        for part in ("sh", "python"):
            with self.subTest(part=part):
                extra = {MARK: "1", "PYTHONPATH": self.hijack} if part == "python" else {MARK: "1"}
                self.assertEqual(self.run_part(part, [l, b], self.py["tp/py_a"], extra=extra), (1, [], [AGAIN]))
        # an empty marker is not set, in either part
        self.assertEqual(self.run_part("sh", [l, b], None, extra={MARK: ""})[2], [using("pathb/python3")])
        self.assertEqual(self.run_part("python", [l, b], None, extra={MARK: "", "PYTHONPATH": self.hijack}),
                         (0, ["STUB-CHOSEN pathb/python3 server/tye_mcp_server.py"], [using("pathb/python3")]))

    def test_G1_LN_03_sh_part_stops_without_its_folder(self):
        """HS11-4: the sh part takes its folder from $0 (no dirname). When that folder cannot be entered,
        it says so in one line and exits 1; a $0 without a slash means the working folder."""
        with open(self.launcher, encoding="ascii") as f:
            text = f.read()
        env = self.part_env([self.dirs["Linux"], self.dirs["pathb"]], None)
        for name, cwd, want in ((os.path.join(self.root, "gone", "run_posix.sh"), self.keydir, (1, [], [NO_FOLDER])),
                                ("run_posix.sh", os.path.join(self.root, "server"),
                                 (0, ["STUB-CHOSEN pathb/python3 server/tye_mcp_server.py"], [using("pathb/python3")])),
                                ("/run_posix.sh", self.keydir,            # $0 in / : the folder is /
                                 (0, ["STUB-CHOSEN pathb/python3 //tye_mcp_server.py"], [using("pathb/python3")]))):
            with self.subTest(name=name):
                p = subprocess.run(["/bin/sh", "-c", text, name], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, env=env, cwd=cwd, timeout=120)
                lines = p.stderr.decode("utf-8", "replace").replace(self.root + "/", "").splitlines()
                self.assertEqual((p.returncode, [x for x in lines if x.startswith("STUB-CHOSEN ")],
                                  [x for x in lines if x.startswith("tye-mcp:")]), want, lines)
                self.assertEqual(len(lines), len(want[1]) + len(want[2]), lines)    # no other line

    def test_G1_LN_03_bash_as_sh_takes_no_python_from_the_working_folder(self):
        """HS11-5 with bash in POSIX mode, the /bin/sh of macOS: bash's command -v gives an absolute path
        for an empty or relative PATH entry, and it takes a shell function from the environment. The PATH
        walk of the sh part does neither, so bash, sh and the Python part choose the same."""
        if not self.bash:
            raise unittest.SkipTest("no bash on this computer")
        l, b = self.dirs["Linux"], self.dirs["pathb"]
        want = (0, ["STUB-CHOSEN pathb/python3 server/tye_mcp_server.py"], [using("pathb/python3")])
        for label, dirs, extra in (("empty entry first", ["", l, b], {}), ("empty entry", [l, "", b], {}),
                                   ("relative entry", [".", l, b], {}),
                                   ("a shell function python3", [l, b], {"BASH_FUNC_python3%%": "() { return 0; }"})):
            with self.subTest(case=label):
                r_bash = self.run_part("bash", dirs, None, extra=extra)
                r_py = self.run_part("python", dirs, None, extra=dict(extra, PYTHONPATH=self.hijack))
                self.assertEqual(r_bash, want)
                self.assertEqual(r_py, want)

    def test_G1_LN_03_a_file_that_is_not_executable_is_not_a_python(self):
        """RV13L-6: a python3 with mode 0644 (a host that drops the zip modes would leave such files) is passed
        over in the PATH walk of both parts and of bash as sh, and as TYE_PYTHON it is "not an executable
        file". Needs a file system that keeps POSIX modes; on one that ignores them (drvfs, Windows
        drives) chmod 0644 leaves the file executable, so the case is skipped there."""
        if not self.modes:
            raise unittest.SkipTest("this file system ignores file modes: after chmod 0644 the file is still executable")
        l, b, n = self.dirs["Linux"], self.dirs["pathb"], self.dirs["path644"]
        chosen = ["STUB-CHOSEN pathb/python3 server/tye_mcp_server.py"]
        parts = ("sh", "python") + (("bash",) if self.bash else ())
        for label, dirs, tp, want in (("first on PATH", [l, n, b], None, (0, chosen, [using("pathb/python3")])),
                                      ("as TYE_PYTHON", [l, b], self.py644, (0, chosen, [NOT_A_FILE, using("pathb/python3")]))):
            for part in parts:
                with self.subTest(case=label, part=part):
                    extra = {"PYTHONPATH": self.hijack} if part == "python" else {}
                    self.assertEqual(self.run_part(part, dirs, tp, extra=extra), want)

    def test_G1_LN_03_python_part_checks_the_execute_bit(self):
        """RV13L-6, Python part, on any file system: with os.access saying "not executable" for the 0644
        python3 (what a file system with modes says), candidates() treats it as TYE_PYTHON that is not an
        executable file, and the PATH walk passes it over. Control: the same calls with the real os.access,
        where the file system ignores modes, take the file."""
        from unittest import mock
        candidates, command_v = self.ns["candidates"], self.ns["command_v"]
        n, b = self.dirs["path644"], self.dirs["pathb"]
        real = os.access

        def access(path, mode, *args, **kwargs):
            if mode & os.X_OK and os.path.normpath(path) == os.path.normpath(self.py644):
                return False
            return real(path, mode, *args, **kwargs)

        env = {"TYE_PYTHON": self.py644, "PATH": ":".join([n, b]), "HOME": self.home}
        err = io.StringIO()
        with mock.patch.object(os, "access", access), contextlib.redirect_stderr(err):
            found, own = candidates(env, "Linux")
            walked = command_v("python3", env)
        self.assertEqual(own, "")
        self.assertNotIn(self.py644, found)
        self.assertEqual(found[0], self.py["pathb/python3"])
        self.assertEqual(walked, self.py["pathb/python3"])
        self.assertEqual(err.getvalue(), NOT_A_FILE + "\n")
        if not self.modes:      # control: here the file counts as executable without the patch
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                found, own = candidates(env, "Linux")
            self.assertEqual((own, found[0], command_v("python3", env)), (self.py644, self.py644, self.py644))
            self.assertEqual(err.getvalue(), "")

    def test_G1_LN_03_old_python_is_never_chosen(self):
        """HS11-7: a Python that says it is 3.9 runs the real version checks of both parts (the stubs
        answer them by exit code only). As TYE_PYTHON, with only a 3.10+ without CA certificates on
        PATH, pass 2 passes it over; as the app's Python, the fallback of the Python part refuses it."""
        if self.old39 is None:
            raise unittest.SkipTest("cannot make the Python that says it is 3.9 here (no symbolic link or venv)")
        if not self.darwin_clean:
            raise unittest.SkipTest("a usual macOS place has a Python here, so the Darwin list does not reach the cases")
        d, n = self.dirs["Darwin"], self.dirs["pathn"]
        r_sh = self.run_part("sh", [d, n], self.old39)
        r_py = self.run_part("python", [d, n], self.old39, extra={"PYTHONPATH": self.hijack})
        self.assertEqual(r_sh, r_py)
        self.assertEqual(r_sh, (0, ["STUB-CHOSEN pathn/python3 server/tye_mcp_server.py"],
                                [NOT_USED, using("pathn/python3")]))
        r_sh = self.run_part("sh", [d], None)
        r_py = self.run_part("python", [d], None, py=self.old39)
        self.assertEqual(r_sh[:2], (1, []))
        self.assertEqual(r_py, r_sh)
        self.assertEqual(len(r_py[2]), 1)
        self.assertIn("no Python 3.10+ was found", r_py[2][0])

    def test_G1_LN_03_python_part_lists_are_the_sh_lists(self):
        darwin, other = self.lists
        self.assertEqual([x.replace("~/", "$HOME/") for x in darwin if x != "PATH"],
                         __import__("test_g1_srv_a").S27_DARWIN)
        self.assertEqual(darwin[-1], "PATH")
        self.assertEqual(other, ["PATH", "/usr/bin/python3", "/usr/local/bin/python3", "~/.local/bin/python3",
                                 "~/.pyenv/shims/python3"])

    def test_G1_LN_03_python_part_falls_back_to_its_own_python(self):
        """The one intended difference (C11-1): no usual place has a Python 3.10+, and the app's Python is
        3.10+ and not /usr/bin/python3 on macOS: the Python part starts the server with it."""
        if self.hostpy is None:
            raise unittest.SkipTest("cannot make a symbolic link for the app's Python here")
        if not self.darwin_clean:
            raise unittest.SkipTest("a usual macOS place has a Python here, so there is nothing to fall back from")
        r_sh = self.run_part("sh", [self.dirs["Darwin"]], None)
        r_py = self.run_part("python", [self.dirs["Darwin"]], None, py=self.hostpy)
        self.assertEqual(r_sh[:2], (1, []))
        self.assertEqual(len(r_sh[2]), 1)
        self.assertIn("no Python 3.10+ was found", r_sh[2][0])
        self.assertEqual(r_py[0], 0, r_py)
        self.assertEqual(r_py[1], ["STUB-SERVER app/bin/python3 isolated=1"])
        self.assertEqual(r_py[2], ["tye-mcp: no Python 3.10+ in the usual places; using app/bin/python3, the Python "
                                   "that runs this launcher."])
        if os.path.isfile("/usr/bin/python3"):  # never /usr/bin/python3 on macOS: the same as the sh part
            self.assertEqual(self.run_part("python", [self.dirs["Darwin"]], None, py="/usr/bin/python3"), r_sh)
        # TYE_PYTHON is a file but too old: the fallback says first that TYE_PYTHON is not used (HS11-3)
        r_py = self.run_part("python", [self.dirs["Darwin"]], self.py["tp/py39"], py=self.hostpy)
        self.assertEqual(r_py[:2], (0, ["STUB-SERVER app/bin/python3 isolated=1"]), r_py)
        self.assertEqual(r_py[2][0], NOT_USED)
        self.assertEqual(len(r_py[2]), 2, r_py)

if __name__ == "__main__":
    unittest.main()
