"""Shared test helpers. Everything the tests write goes under TMP_ROOT (inside tests/_tmp)."""

import importlib.util
import os
import sys
import unittest
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)                         # the repository root
SRC = os.path.join(PKG, "src", "tye_mcp")           # the Python package (server and guide)
# TYE_TEST_SERVER (a path) runs the suite against another copy of the server, for example the one
# unpacked from the wheel. That copy reads the guide next to itself (guide_dir()); every other path
# below stays in this repository.
SERVER = os.path.abspath(os.environ.get("TYE_TEST_SERVER") or os.path.join(SRC, "tye_mcp_server.py"))
GUARDED = os.path.join(HERE, "guarded_server.py")
GUIDE = os.path.join(SRC, "guide")
EXAMPLES = os.path.join(PKG, "examples", "recipes")
HOST_EXAMPLES = os.path.join(PKG, "examples", "hosts")
MANIFEST = os.path.join(PKG, "generated", "mcpb-manifest.json")     # rendered by tools/gen_files.py
LAUNCHER = os.path.join(PKG, "launchers", "run_posix.sh")


def pkg_path(rel):
    """Where a file named by its 0.1.3 package path (forward slashes) lives in this repository."""
    if rel == "tye_mcp_server.py" or rel.startswith("guide/"):
        return os.path.join(SRC, *rel.split("/"))
    if rel == "manifest.json":
        return MANIFEST
    if rel == "run_macos.sh":
        return LAUNCHER
    if rel == "QUICKSTART.md":                      # the public 0.2.0 quick start (G1.5)
        return os.path.join(PKG, "QUICKSTART.md")
    return os.path.join(PKG, *rel.split("/"))


_TREE = {}


def build_tool(name, root=None):
    """tools/<name>.py of a tree (default: this repository), loaded by path; no bytecode is written."""
    root = root or PKG
    key = (root, name)
    if key not in _TREE:
        sys.dont_write_bytecode = True
        spec = importlib.util.spec_from_file_location("common_tool_%s_%d" % (name, len(_TREE)),
                                                      os.path.join(root, "tools", name + ".py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _TREE[key] = mod
    return _TREE[key]


def tree_mode():
    """"release" when tools/build_release.py --release has nothing to list for this tree (the release
    commit, whose generated files are rendered in release mode), else "draft". Tests that read the
    committed generated files check the properties of that mode."""
    if "mode" not in _TREE:
        br = build_tool("build_release")
        rel = build_tool("gen_files").load_release(PKG)
        _TREE["mode"] = "draft" if br.release_blockers(PKG, rel) else "release"
    return _TREE["mode"]


def tree_licence():
    """The licence value the committed generated files carry, in either mode: license_spdx once
    owner_go.licence is set, LicenseRef-Pending while it is null."""
    gen = build_tool("gen_files")
    return gen.licence_value(gen.load_release(PKG), tree_mode())


# The release values approved on 2026-12-08, and the logo go given in chat on 2026-12-19
# (recorded in release.json). The tests pin them; every other owner_go entry, release_date and plans_url
# stay open, and the release gate must list them.
APPROVED_GO = ("licence", "company_name", "units_mm", "mailboxes", "logo")
APPROVED_GO_DATES = {"licence": "2026-12-08", "company_name": "2026-12-08", "units_mm": "2026-12-08",
                     "mailboxes": "2026-12-08", "logo": "2026-12-19"}
# assets/icon-512.png after the logo go: the ty\e hex mark (512x512 RGBA PNG), the approved file
LOGO_SHA256 = "47f2ced0cdb501b524d54018e1c88dcc8dc4af9c860fe348cbade9e82fbd2f2c"
LOGO_BYTES = 29927
APPROVED = {"github_org": "goovexco-glitch", "author_name": "Goove X Co.,Ltd.", "license_spdx": "Apache-2.0"}
# LICENSE: the Apache License 2.0 text, byte for byte (the canonical LICENSE-2.0.txt)
APACHE_LICENSE_SHA256 = "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"
APACHE_LICENSE_BYTES = 11358

# The fake key is assembled at run time so the literal never appears in any package file
# (run_tests scans the package for it).
FAKE_KEY = "gx_TEST_ONLY_" + "0000"


def _slow():
    try:
        v = float(os.environ.get("TYE_TEST_SLOW") or 1)
    except ValueError:
        return 1.0
    return min(10.0, max(1.0, v)) if v == v else 1.0


# TYE_TEST_SLOW=<factor> (1 to 10, default 1) is for a run on a busy computer (other jobs, a shared CI
# runner). It multiplies every test-side wait (for an answer, for a request at the fake, for a process
# to exit, and the time limits that tests check) and the default build budget of the servers the tests
# start. A test that measures a pause, a gap or the budget itself keeps its own timescale.
SLOW = _slow()
# The default timescale of a server whose builds reach the fake: 120 s x 0.05 = a 6 s build budget
# (0.01 gave 1.2 s, too short on a loaded computer), times TYE_TEST_SLOW.
BUILD_SCALE = "%g" % min(1.0, 0.05 * SLOW)


def wait_s(seconds):
    """A test-side wait or time limit, in seconds, times TYE_TEST_SLOW."""
    return seconds * SLOW

TMP_ROOT = os.environ.get("TYE_TEST_TMP") or os.path.join(HERE, "_tmp", "adhoc-" + uuid.uuid4().hex[:8])
KEYS_DIR = os.path.join(TMP_ROOT, "keys")
os.makedirs(KEYS_DIR, exist_ok=True)

MODERN = "2026-07-28"
MODERN_META = {"io.modelcontextprotocol/protocolVersion": MODERN,
               "io.modelcontextprotocol/clientCapabilities": {}}


def fresh_dir(tag, create=False):
    """A new path under TMP_ROOT (not created unless asked)."""
    path = os.path.join(TMP_ROOT, "%s-%s" % (tag, uuid.uuid4().hex[:8]))
    if create:
        os.makedirs(path)
    return path


def write_key_file(content=None, bom=False, crlf=False):
    """Key fixture file (the only place the fake key is stored on disk)."""
    content = FAKE_KEY if content is None else content
    path = os.path.join(KEYS_DIR, "api_key_%s.txt" % uuid.uuid4().hex[:8])
    text = "\n" + content + "\n"
    if crlf:
        text = text.replace("\n", "\r\n")
    data = text.encode("utf-8")
    if bom:
        data = b"\xef\xbb\xbf" + data
    with open(path, "wb") as f:
        f.write(data)
    return path


_MOD = []


def server_module():
    """Import tye_mcp_server.py in this process (for unit tests of its pure functions)."""
    if not _MOD:
        sys.dont_write_bytecode = True
        spec = importlib.util.spec_from_file_location("tye_mcp_server", SERVER)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _MOD.append(mod)
    return _MOD[0]


def step_files(folder):
    if not os.path.isdir(folder):
        return []
    return sorted(f for f in os.listdir(folder) if f.endswith(".step"))
