"""The one command: python tests/run_tests.py

Runs every test_*.py with the socket guard installed (only loopback connections are allowed),
then scans everything the run produced:
  - any NON_LOOPBACK_CONNECT_ATTEMPT marker in any server's stderr, or a guard violation here;
  - stdout purity of every server (each line one JSON-RPC message);
  - the fake API key outside the key fixtures (captured stdout/stderr, all files under the run's
    temp folder, all package files): must be 0 hits;
  - the private mail domain in package files: must be 0 hits;
  - package text files must be ASCII only.
Exit code 0 only when all tests pass and every scan is clean.
"""

import os
import shutil
import sys
import time
import unittest

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
PKG = os.path.dirname(HERE)
RUN_TMP = os.path.join(HERE, "_tmp", "run-" + time.strftime("%Y%m%d-%H%M%S"))
os.makedirs(RUN_TMP, exist_ok=True)
os.environ["TYE_TEST_TMP"] = RUN_TMP
sys.path.insert(0, HERE)

import guard  # noqa: E402

guard.install(mode="raise")

import common  # noqa: E402
import stdio_client  # noqa: E402

TEXT_EXT = (".py", ".md", ".json", ".txt", ".sh", "")


def package_files():
    for root, dirs, files in os.walk(PKG):
        dirs[:] = [d for d in dirs if d not in ("_tmp", "__pycache__")]
        for f in files:
            yield os.path.join(root, f)


def scan():
    problems = []
    key = common.FAKE_KEY.encode("ascii")
    mail = ("@" + "gmail").encode("ascii")
    # 1. guard
    if guard.VIOLATIONS:
        problems.append("guard violations in the test process: %r" % guard.VIOLATIONS)
    for cap in stdio_client.CAPTURED:
        if guard.MARKER.encode() in cap["stderr"]:
            problems.append("guard marker in stderr of %s" % cap["name"])
    # 2. stdout purity
    if stdio_client.PURITY_ERRORS:
        problems.append("stdout purity: %r" % stdio_client.PURITY_ERRORS[:5])
    # 3. key outside fixtures
    for cap in stdio_client.CAPTURED:
        for stream in ("stdout", "stderr"):
            if key in cap[stream]:
                problems.append("fake key in %s of %s" % (stream, cap["name"]))
    files_scanned = 0
    for root, dirs, files in os.walk(RUN_TMP):
        if os.path.abspath(root).startswith(os.path.abspath(common.KEYS_DIR)):
            continue
        for f in files:
            p = os.path.join(root, f)
            files_scanned += 1
            try:
                with open(p, "rb") as fh:
                    if key in fh.read():
                        problems.append("fake key in file %s" % p)
            except OSError:
                pass
    pkg_scanned = 0
    for p in package_files():
        pkg_scanned += 1
        with open(p, "rb") as fh:
            data = fh.read()
        if key in data:
            problems.append("fake key literal in package file %s" % p)
        if mail in data.lower():
            problems.append("private mail domain in package file %s" % p)
        if os.path.splitext(p)[1] in TEXT_EXT and any(b > 127 for b in data):
            problems.append("non-ASCII bytes in %s" % p)
    # 4. 0.2.0 (S17, G1_LIM_02): every isError tool result any server wrote starts with "[CODE] "
    problems += s17_problems()
    return problems, files_scanned, pkg_scanned


S17_CODES = ("RECIPE_INVALID", "BUILD_FAILED", "OP_NOT_ALLOWED", "ACCOUNT_NOT_ELIGIBLE", "AUTH_EXPIRED", "NO_KEY",
             "KEY_FORMAT", "BUSY", "RATE_LIMITED", "QUOTA_DAILY", "ADDRESS_BLOCKED", "KEY_BLOCKED",
             "CONFIG_INVALID", "INVALID_ARGUMENT", "INSTALL_BROKEN", "PAUSED_LOCAL", "UNREACHABLE", "TIMEOUT",
             "OUTPUT_UNWRITABLE", "DISK_LIMIT", "UPSTREAM_ERROR")
S17_CHECKED = []


def s17_problems():
    import json
    import re
    code_re = re.compile(r"^\[(%s)\] " % "|".join(S17_CODES))
    problems = []
    for cap in stdio_client.CAPTURED:
        for raw in bytes(cap["stdout"]).splitlines():
            try:
                msg = json.loads(raw.decode("utf-8"))
            except ValueError:
                continue
            for x in (msg if isinstance(msg, list) else [msg]):
                res = x.get("result") if isinstance(x, dict) else None
                if isinstance(res, dict) and res.get("isError") is True:
                    S17_CHECKED.append(1)
                    text = str((res.get("content") or [{}])[0].get("text"))
                    if not code_re.match(text):
                        problems.append("isError result without an S17 code from %s: %r" % (cap["name"], text[:100]))
    return problems


def main():
    t0 = time.monotonic()
    # With the output redirected to a file the stream may be cp1252; a failure text with a character
    # it cannot encode (a Thai Documents path) must not lose the summary and scans.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")
        except Exception:
            pass
    pattern = sys.argv[1] if len(sys.argv) > 1 else "test_*.py"     # optional: run a subset
    suite = unittest.defaultTestLoader.discover(HERE, pattern=pattern, top_level_dir=HERE)
    result = unittest.TextTestRunner(verbosity=2, stream=sys.stdout).run(suite)
    stdio_client.kill_all()
    problems, n_files, n_pkg = scan()
    print("")
    print("=" * 70)
    print("tests run: %d, failures: %d, errors: %d, skipped: %d" % (
        result.testsRun, len(result.failures), len(result.errors), len(result.skipped)))
    print("server processes spawned: %d, stdout lines checked: %d" % (
        len(stdio_client.CAPTURED), sum(c["stdout"].count(b"\n") for c in stdio_client.CAPTURED)))
    print("scans: run files %d, package files %d, guard violations %d (expected in self-test: %d), problems %d" % (
        n_files, n_pkg, len(guard.VIOLATIONS), len(guard.EXPECTED), len(problems)))
    print("S17 codes: %d isError results checked in the captured server output" % len(S17_CHECKED))
    # every skipped case with its reason, one line each (the verbose lines can interleave with the
    # stderr of child processes when both go to one file)
    for test, reason in result.skipped:
        print("SKIPPED %s: %s" % (test.id(), reason))
    for p in problems:
        print("SCAN PROBLEM: " + p)
    ok = result.wasSuccessful() and not problems
    print("time: %.1f s (TYE_TEST_SLOW %g)" % (time.monotonic() - t0, common._slow()))
    print("RESULT: %s" % ("PASS" if ok else "FAIL"))
    if ok:
        shutil.rmtree(RUN_TMP, ignore_errors=True)
        parent = os.path.dirname(RUN_TMP)
        try:
            os.rmdir(parent)
        except OSError:
            pass
    else:
        print("temp folder kept for inspection: %s" % RUN_TMP)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
