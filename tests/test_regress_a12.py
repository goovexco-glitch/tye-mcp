"""Regression tests of tye-mcp 0.1.3: the one phrase for who may use the ty\\e API, the 401 and
403 texts (since a server fix a 401 is never about the plan), and the state folder of a
process inside an MSIX package (Claude Desktop on Windows). Offline: every request goes to the fake
/cad/step on 127.0.0.1; the package checks use a fake kernel32."""

import ctypes
import json
import os
import re
import sys
import time
import types
import unittest
from unittest import mock

import common
import fake_tye
from stdio_client import ServerProcess

BOX = [{"op": "box", "params": {"dx": 10, "dy": 20, "dz": 5}, "label": "b"}]
ONE = "a Pro or Max plan, or an organisation account with API access (Business, Science or Security)"
PFN = "Claude_testpublisher"                  # a made-up family name of the real shape
TIER_TEXT_012 = ("ty\\e refused an operation in this recipe for this account (HTTP 403). The API key is fine. "
                 "Remove the operation the message names (Science and Security operations need an authorised "
                 "organisation). ")


def builder(base, mcpb=False, env_key=False):
    """A Builder in this process (the fake is on 127.0.0.1; the guard allows only loopback).
    mcpb: as the extension runs it; env_key: the key only in TYE_API_KEY, no key file."""
    m = common.server_module()
    env = {"TYE_BASE_URL": base, "TYE_API_KEY_FILE": common.write_key_file(),
           "TYE_OUTPUT_DIR": common.fresh_dir("out"), "TYE_STATE_DIR": common.fresh_dir("state"),
           "TYE_MCP_TEST_TIMESCALE": common.BUILD_SCALE, "TYE_BUILD_TIMEOUT_S": "120"}
    if mcpb:
        env.update({"TYE_MCPB": "1", "TYE_API_KEY_FILE": "", "TYE_API_KEY": common.FAKE_KEY})
    elif env_key:
        del env["TYE_API_KEY_FILE"]
        env["TYE_API_KEY"] = common.FAKE_KEY
    cfg = m.Config(env)
    return m, cfg, m.Builder(cfg, m.Limiter(cfg))


ROUTES = ((False, False), (True, False), (False, True))      # (mcpb, env_key): key file, extension, env


def key_fix_of(m, mcpb, env_key):
    return m.KEY_FIX_MCPB if mcpb else (m.KEY_FIX_ENV if env_key else m.KEY_FIX_FILE)


def run(m, b, args):
    return b.run(args, m.Call(1, common.MODERN))


def state_of(b):
    return b.limiter.update(lambda st, now: json.loads(json.dumps(st)))


class FakeCase(unittest.TestCase):
    def setUp(self):
        self.fake = fake_tye.FakeTye()
        self.addCleanup(self.fake.stop)


# ---------------------------------------------------------------------------------------------
# 401 and 403 texts
# ---------------------------------------------------------------------------------------------

class TestKeyTexts(FakeCase):
    def test_A12_01_401_never_mentions_a_plan(self):
        for mcpb, env_key in ROUTES:
            route = (mcpb, env_key)
            m, cfg, b = builder(self.fake.url, mcpb, env_key)
            self.assertEqual(cfg.key_fix, key_fix_of(m, mcpb, env_key), route)
            self.fake.push(fake_tye.F401())
            n0 = self.fake.count
            res = run(m, b, {"features": BOX})
            self.assertTrue(res.is_error)
            text = res.text
            self.assertIn("ty\\e did not accept the API key (HTTP 401): the key is wrong or was regenerated, or "
                          "the account is not active (rarely, ty\\e could not check the key at that moment).", text)
            self.assertIn(cfg.key_fix + " A regenerated key replaces the old one. " + m.KEY_SENTENCE, text)
            self.assertIn(key_fix_of(m, mcpb, env_key), text)
            self.assertIn("This key will not be sent again for 10 minutes unless the key changes.", text)
            self.assertIn("Invalid API key", text)
            for word in ("plan", "pro or max", "business", "science", "security", "free", "access"):
                self.assertNotIn(word, text.lower(), (route, word))
            if mcpb or env_key:                                   # no key file on these routes
                self.assertNotIn("key file", text, route)
            time.sleep(0.05)
            held = run(m, b, {"features": BOX}).text          # the hold text after a 401
            self.assertTrue(held.startswith("[AUTH_EXPIRED] This API key was refused by ty\\e at"), held)
            self.assertIn("(HTTP 401)", held)
            self.assertNotIn("plan", held.lower())
            # 0.2.0 (S03): the hold names the same fix as the 401 text, plus the key-handling sentence
            self.assertIn(key_fix_of(m, mcpb, env_key) + " " + m.KEY_SENTENCE + " Then try again.", held)
            if env_key:
                self.assertNotIn("key file", held)
            self.assertEqual(self.fake.count, n0 + 1)

    def test_A12_01b_key_fix_follows_the_key_route(self):
        m = common.server_module()
        st = common.fresh_dir("state")
        cases = (({"TYE_API_KEY": "gx_k"}, m.KEY_FIX_ENV),
                 ({"TYE_API_KEY_FILE": "f"}, m.KEY_FIX_FILE),
                 ({"TYE_API_KEY_FILE": "f", "TYE_API_KEY": "gx_k"}, m.KEY_FIX_FILE),     # the file wins
                 ({}, m.KEY_FIX_FILE),                                                 # no key yet
                 ({"TYE_API_KEY_FILE": "", "TYE_API_KEY": "gx_k"}, m.KEY_FIX_ENV),
                 ({"TYE_MCPB": "1", "TYE_API_KEY_FILE": "", "TYE_API_KEY": "gx_k"}, m.KEY_FIX_MCPB))
        for env, want in cases:
            env = dict(env, TYE_STATE_DIR=st, TYE_OUTPUT_DIR=common.fresh_dir("out"))
            self.assertEqual(m.Config(env).key_fix, want, env)
        self.assertNotIn("key file", m.KEY_FIX_ENV)
        self.assertIn("TYE_API_KEY", m.KEY_FIX_ENV)

    def test_A12_02_403_names_the_one_phrase_and_not_a_wrong_key(self):
        for mcpb in (False, True):
            m, cfg, b = builder(self.fake.url, mcpb)
            self.fake.push(fake_tye.F403())
            n0 = self.fake.count
            res = run(m, b, {"features": BOX})
            self.assertTrue(res.is_error)
            text = res.text
            self.assertTrue(text.startswith("[ACCOUNT_NOT_ELIGIBLE] ty\\e knows this API key, but the account "
                                            "has no API access now "
                                            "(HTTP 403): its plan changed to Free."), text)
            self.assertIn("The ty\\e API needs " + ONE + ".", text)
            self.assertIn("The same key works again as soon as access is restored; no new key is needed.", text)
            self.assertIn("tye-mcp waits 10 minutes before it sends this key again.", text)
            self.assertIn("Plan downgraded to Free", text)
            for bad in ("wrong", "regenerat", "invalid", "key file", "paste the current key", "update the key",
                        "did not accept", "settings > api"):
                self.assertNotIn(bad, text.lower(), (mcpb, bad))
            time.sleep(0.05)
            held = run(m, b, {"features": BOX}).text          # the hold text after a 403
            self.assertTrue(held.startswith("[ACCOUNT_NOT_ELIGIBLE] This API key was refused by ty\\e at "), held)
            self.assertIn("(HTTP 403), most likely because the account has no API access now.", held)
            self.assertIn("The ty\\e API needs " + ONE + ".", held)
            self.assertIn("The same key works again once access is restored; tye-mcp sends it again from ", held)
            for bad in ("wrong", "update the key file", "paste the current key", "then try again", "tye_api_key"):
                self.assertNotIn(bad, held.lower(), (mcpb, bad))
            self.assertEqual(self.fake.count, n0 + 1)

    def test_A12_02b_other_403_is_hedged_and_still_held(self):
        # 0.1.3: only ty\e's "Plan downgraded to Free" is stated as fact; an error page, an empty
        # body or another message gets a hedged text. Same kind "key" and the same 10-minute hold.
        bodies = (("html", fake_tye.Resp(403, {"Content-Type": "text/html"},
                                         b"<html><head><title>403 Forbidden</title></head><body>nginx</body></html>")),
                  ("empty", fake_tye.Resp(403, {}, b"")),
                  ("forbidden", fake_tye._json(403, {"detail": "Forbidden"})),
                  ("csrf", fake_tye._json(403, {"detail": "CSRF check failed"})))
        for label, resp in bodies:
            m, cfg, b = builder(self.fake.url)
            self.fake.push(resp)
            n0 = self.fake.count
            res = run(m, b, {"features": BOX})
            self.assertTrue(res.is_error, label)
            text = res.text
            self.assertTrue(text.startswith("[ACCOUNT_NOT_ELIGIBLE] ty\\e refused the request (HTTP 403). Usually "
                                            "this means the account has no API access now (its plan changed "
                                            "to Free);"), (label, text))
            self.assertIn("The ty\\e API needs " + ONE + ".", text)
            self.assertIn("no new key is needed", text)
            self.assertIn("may come from the network or a proxy", text)
            self.assertIn("tye-mcp waits 10 minutes before it sends this key again.", text)
            for bad in ("knows this api key", "wrong", "regenerat", "invalid", "key file", "did not accept",
                        "the api key is fine"):
                self.assertNotIn(bad, text.lower(), (label, bad))
            st = state_of(b)
            self.assertEqual([r["code"] for r in st["keyRefusals"]], [403], label)
            rec = st["keyRefusals"][0]
            self.assertAlmostEqual(rec["until"] - rec["at"], cfg.s(600.0), places=3)
            self.assertEqual(st["outcomes"], [], label)
            time.sleep(0.05)
            held = run(m, b, {"features": BOX}).text
            self.assertIn("(HTTP 403), most likely because the account has no API access now.", held)
            self.assertEqual(self.fake.count, n0 + 1, label)              # held: not sent again
        # the server's own wording keeps the confident text
        m = common.server_module()
        for d in ("Plan downgraded to Free", "plan downgraded to free", "Account downgraded to Free"):
            self.assertTrue(m.PLAN_403_RE.search(d), d)
        for d in ("Forbidden", "", "CSRF check failed", m.HTML_DETAIL, m.NO_DETAIL):
            self.assertIsNone(m.PLAN_403_RE.search(d), d)

    def test_A12_03_tier_403_unchanged(self):
        m, cfg, b = builder(self.fake.url)
        details = ("tier required: 'nurbsSurf' is an Advanced-tier op; upgrade to Pro",
                   "science-tier op; requires an authorized organization")
        for d in details:
            self.fake.push(fake_tye._json(403, {"detail": d}))
        for d in details:
            res = run(m, b, {"features": BOX})
            self.assertTrue(res.is_error)
            self.assertTrue(res.text.startswith("[OP_NOT_ALLOWED] " + TIER_TEXT_012 + m.server_says(d)), res.text)
            self.assertNotIn(ONE, res.text)
            self.assertIn("Failed builds in a row:", res.text)       # an operation refusal, not a key one
            time.sleep(0.05)
        self.assertEqual(state_of(b)["keyRefusals"], [])
        self.fake.push(fake_tye.F200())
        self.assertFalse(run(m, b, {"features": BOX}).is_error)      # the key is still sent
        self.assertEqual(self.fake.count, 3)

    def test_A12_04_401_and_403_both_hold_the_key_10_minutes(self):
        for code, factory in ((401, fake_tye.F401), (403, fake_tye.F403)):
            m, cfg, b = builder(self.fake.url)
            self.fake.push(factory())
            n0 = self.fake.count
            self.assertTrue(run(m, b, {"features": BOX}).is_error)
            st = state_of(b)
            self.assertEqual(len(st["keyRefusals"]), 1, code)
            rec = st["keyRefusals"][0]
            self.assertEqual(rec["code"], code)
            self.assertAlmostEqual(rec["until"] - rec["at"], cfg.s(600.0), places=3)
            self.assertEqual(m.KEY_REFUSAL_S, 600.0)
            self.assertEqual(st["outcomes"], [], code)              # not a breaker outcome
            time.sleep(0.05)
            self.assertTrue(run(m, b, {"features": BOX}).is_error)
            self.assertEqual(self.fake.count, n0 + 1, code)          # held: not sent again
            other = "gx_TEST_ONLY_" + "0001"                          # a changed key is sent at once
            with open(cfg.env["TYE_API_KEY_FILE"], "w", encoding="utf-8") as f:
                f.write(other + "\n")
            self.fake.push(fake_tye.F200())
            time.sleep(0.2)
            self.assertFalse(run(m, b, {"features": BOX}).is_error, code)
            self.assertEqual(self.fake.requests[-1]["headers"]["Authorization"], "Bearer " + other)

    def test_A12_05_no_key_texts_and_instructions_name_the_one_phrase(self):
        m = common.server_module()
        self.assertEqual(m.API_ACCESS, ONE)
        for text in (m.NO_KEY_TEXT, m.NO_KEY_TEXT_MCPB):
            self.assertIn("The ty\\e API needs " + ONE + ".", text)
            self.assertIn("tye_recipe_guide and tye_check_recipe work without a key.", text)
        self.assertTrue(m.NO_KEY_TEXT.startswith("No ty\\e API key is configured."))
        self.assertIn(m.MCPB_SETTINGS, m.NO_KEY_TEXT_MCPB)
        self.assertIn("Each build uses the user's ty\\e API key, which needs " + ONE + ". ", m.INSTRUCTIONS)
        self.assertTrue(m.INSTRUCTIONS.endswith(". Error results start with a code in square brackets, for "
                                                "example [RATE_LIMITED]. Tool results are written in English."))


# ---------------------------------------------------------------------------------------------
# State folder of a process inside an MSIX package
# ---------------------------------------------------------------------------------------------

class FakeKernel32(object):
    """GetCurrentPackageFamilyName(UINT32 *length, PWSTR name) as Windows answers it."""

    def __init__(self, name=None, first=None, second=None, exc=None, length=None):
        self.name, self.first, self.second, self.exc, self.length = name, first, second, exc, length
        self.calls = []

    def GetCurrentPackageFamilyName(self, plen, buf):
        self.calls.append("null" if buf is None else "buffer")
        if self.exc is not None:
            raise self.exc
        if self.name is None:
            return 15700 if self.first is None else self.first        # APPMODEL_ERROR_NO_PACKAGE
        need = len(self.name) + 1
        if buf is None:
            plen._obj.value = self.length if self.length is not None else need
            return 122 if self.first is None else self.first          # ERROR_INSUFFICIENT_BUFFER
        if self.second is not None:
            # 0.1.3 (F5): a real name in the buffer, so only the return-code check can refuse it
            if plen._obj.value >= need:
                buf.value = self.name
            return self.second
        if plen._obj.value < need:
            plen._obj.value = need
            return 122
        buf.value = self.name
        return 0


class Tripwire(object):
    def __init__(self):
        self.touched = 0

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        self.touched += 1
        raise AssertionError("ctypes.windll used: %s" % name)


class TestPackagedState(unittest.TestCase):
    def setUp(self):
        self.m = common.server_module()

    def pfn(self, k32):
        return self.m.package_family_name(kernel32=k32, platform="win32")

    def test_A12_06_package_family_name_with_a_fake_kernel32(self):
        k = FakeKernel32(name=PFN)                                    # packaged: 122, then the name
        self.assertEqual(self.pfn(k), PFN)
        self.assertEqual(k.calls, ["null", "buffer"])
        k = FakeKernel32()                                            # not packaged: 15700
        self.assertIsNone(self.pfn(k))
        self.assertEqual(k.calls, ["null"])
        k = FakeKernel32(exc=OSError("access violation"))             # exception
        self.assertIsNone(self.pfn(k))
        self.assertIsNone(self.pfn(types.SimpleNamespace()))          # function missing (Windows 7)
        self.assertIsNone(self.pfn(FakeKernel32(name=PFN, first=87)))       # another error code
        k = FakeKernel32(name=PFN, second=87)                         # the retry fails (a name in the
        self.assertIsNone(self.pfn(k))                                # buffer: only rc can refuse it)
        self.assertEqual(k.calls, ["null", "buffer"])
        self.assertIsNone(self.pfn(FakeKernel32(name=PFN, length=5000)))    # absurd length
        self.assertIsNone(self.pfn(FakeKernel32(name=PFN, length=0)))
        self.assertIsNone(self.pfn(FakeKernel32(name="..\\x_abc")))          # not a family name
        self.assertIsNone(self.pfn(FakeKernel32(name="no-underscore")))
        k = FakeKernel32(name=PFN)
        self.assertIsNone(self.m.package_family_name(kernel32=k, platform="darwin"))
        self.assertIsNone(self.m.package_family_name(kernel32=k, platform="linux"))
        self.assertEqual(k.calls, [])                                 # never asked off Windows

    def test_A12_07_real_kernel32_answers_without_error(self):
        # On the Windows test machine the process is not packaged (measured: 15700). A packaged runner
        # may see a name.
        got = self.m.package_family_name()
        self.assertTrue(got is None or self.m.PACKAGE_FAMILY_RE.fullmatch(got), got)

    def test_A12_08_packaged_state_dir(self):
        m = self.m
        calls = []

        def fam(name=PFN):
            def _f():
                calls.append(1)
                return name
            return _f
        local = "C:\\Users\\u\\AppData\\Local"
        want = local + "\\Packages\\" + PFN + "\\LocalCache\\Local\\tye-mcp"
        self.assertEqual(m.packaged_state_dir({"LOCALAPPDATA": local}, system="Windows", family=fam()), want)
        self.assertEqual(m.resolve_state_dir({"LOCALAPPDATA": local}, system="Windows"), local + "\\tye-mcp")
        # LOCALAPPDATA missing: the same fallback as the default folder
        self.assertEqual(m.packaged_state_dir({"USERPROFILE": "C:\\Users\\u"}, system="Windows", family=fam()), want)
        # an unset marker counts as not set, as for the default folder itself
        for v in ("", "  ", "null", "${user_config.state_dir}"):
            self.assertEqual(m.packaged_state_dir({"LOCALAPPDATA": local, "TYE_STATE_DIR": v}, system="Windows",
                                                  family=fam()), want, v)
        calls[:] = []
        # TYE_STATE_DIR set: no note, and the package is not even asked
        for v in ("D:\\state", "%USERPROFILE%\\.tye-mcp"):
            self.assertIsNone(m.packaged_state_dir({"LOCALAPPDATA": local, "USERPROFILE": "C:\\Users\\u",
                                                    "TYE_STATE_DIR": v}, system="Windows", family=fam()))
        self.assertEqual(calls, [])
        # 0.2.0 (S04): a TYE_STATE_DIR that is not an absolute path is ignored, so the package counts again
        self.assertEqual(m.packaged_state_dir({"LOCALAPPDATA": local, "TYE_STATE_DIR": "state"}, system="Windows",
                                              family=fam()), want)
        calls[:] = []
        self.assertIsNone(m.packaged_state_dir({"LOCALAPPDATA": local}, system="Darwin", family=fam()))
        self.assertIsNone(m.packaged_state_dir({"LOCALAPPDATA": local}, system="Linux", family=fam()))
        self.assertEqual(calls, [])
        self.assertIsNone(m.packaged_state_dir({"LOCALAPPDATA": local}, system="Windows", family=fam(None)))
        # the ready-line text
        st = local + "\\tye-mcp"
        self.assertEqual(m.state_dir_text(st, {"LOCALAPPDATA": local}, system="Windows", family=fam()),
                         want + " (inside the Claude Desktop package: Windows may keep a copy here)")
        self.assertEqual(m.state_dir_text(st, {"LOCALAPPDATA": local}, system="Windows", family=fam(None)), st)
        # 0.1.3: another package (Python from the Microsoft Store) is named as itself
        psf = "PythonSoftwareFoundation.Python.3.12_qbz5n2kfra8p0"
        got = m.state_dir_text(st, {"LOCALAPPDATA": local}, system="Windows", family=fam(psf))
        self.assertEqual(got, local + "\\Packages\\" + psf + "\\LocalCache\\Local\\tye-mcp (inside app package " + psf
                         + ": Windows may keep a copy here)")
        self.assertNotIn("Claude", got)
        for other in ("ClaudeHelper_abc123", "claude_testpublisher"):          # only the Claude_ family
            self.assertNotIn("Claude Desktop", m.state_dir_text(st, {"LOCALAPPDATA": local}, system="Windows",
                                                                family=fam(other)), other)
        self.assertEqual(m.state_dir_text("D:\\s", {"TYE_STATE_DIR": "D:\\s"}, system="Windows", family=fam()),
                         "D:\\s")
        self.assertEqual(m.state_dir_text("D:\\a\nb\rc", {"TYE_STATE_DIR": "x"}, system="Windows"), "D:\\a b c")

    def test_A12_09_non_windows_never_calls_ctypes_windll(self):
        m = self.m
        trip = Tripwire()
        with mock.patch.object(ctypes, "windll", trip, create=True):
            for plat in ("darwin", "linux"):
                self.assertIsNone(m.package_family_name(platform=plat))
            for system in ("Darwin", "Linux"):
                self.assertIsNone(m.packaged_state_dir({"LOCALAPPDATA": "x"}, system=system))
                self.assertEqual(m.state_dir_text("s", {"LOCALAPPDATA": "x"}, system=system), "s")
            self.assertEqual(trip.touched, 0)
            # the tripwire works: on Windows the same call does reach ctypes.windll (and fails closed)
            self.assertIsNone(m.package_family_name(platform="win32"))
            self.assertEqual(trip.touched, 1)

    def test_A12_10_ready_line_unit(self):
        m = self.m
        tmp = common.fresh_dir("lad", create=True)
        env = {"LOCALAPPDATA": tmp, "USERPROFILE": tmp, "HOME": tmp, "XDG_STATE_HOME": tmp,
               "TYE_OUTPUT_DIR": os.path.join(tmp, "out"), "TYE_BASE_URL": "http://127.0.0.1:9"}
        cfg = m.Config(env)
        calls = []

        def fam():
            calls.append(1)
            return PFN
        line = m.ready_line(cfg, env, family=fam)
        self.assertNotIn("\n", line)
        if tmp.isascii():
            self.assertTrue(line.isascii(), line)
        self.assertTrue(line.startswith("tye-mcp %s ready (python " % m.SERVER_VERSION), line)
        t = lambda p: m.tilde(p, tmp)                                 # 0.2.0 (S26): the home folder as ~
        self.assertIn(", output %s, state " % t(os.path.join(tmp, "out")), line)
        self.assertTrue(line.endswith(", build budget 55 s)"), line)
        if sys.platform.startswith("win"):
            real = os.path.join(tmp, "Packages", PFN, "LocalCache", "Local", "tye-mcp")
            self.assertIn("state %s (inside the Claude Desktop package: Windows may keep a copy here), proxy off, tls: default, "
                          "build budget" % t(real), line)
            self.assertEqual(calls, [1])
        else:
            self.assertIn("state %s, proxy off, tls: default, build budget" % t(cfg.state_dir), line)
            self.assertEqual(calls, [])                               # never asked off Windows
        env["TYE_STATE_DIR"] = os.path.join(tmp, "shared")
        cfg = m.Config(env)
        line = m.ready_line(cfg, env, family=fam)
        self.assertIn("state %s, proxy off, tls: default, build budget" % t(os.path.join(tmp, "shared")), line)
        self.assertNotIn("may keep a copy here", line)
        self.assertFalse(os.path.exists(os.path.join(tmp, "tye-mcp")))   # nothing created
        # 0.1.3 (VC-8): one line also with odd characters in the output and state folders, and a
        # TYE_API_KEY value that a folder setting picked up is shown as [key]
        key = "gx_TEST_ONLY_" + "4242"
        odd = (("TYE_OUTPUT_DIR", os.path.join(tmp, "a\nb")), ("TYE_OUTPUT_DIR", os.path.join(tmp, "a\x85b")),
               ("TYE_STATE_DIR", os.path.join(tmp, "s" + chr(0x2028) + "t")),       # line separator
               ("TYE_STATE_DIR", os.path.join(tmp, "s" + chr(0x2029) + "t")),       # paragraph separator
               ("TYE_STATE_DIR", os.path.join(tmp, "s" + chr(0x202E) + "t")),       # bidi override
               ("TYE_STATE_DIR", os.path.join(tmp, key)))
        for name, value in odd:
            e = dict(env, TYE_API_KEY=key)
            e[name] = value
            line = m.ready_line(m.Config(e), e, family=fam)
            self.assertEqual(len(line.splitlines()), 1, ascii(value))
            self.assertNotIn(key, line)
            if tmp.isascii():
                self.assertTrue(line.isascii(), ascii(line))
        # 0.2.0: a TYE_STATE_DIR that holds the key is no longer used (shown as [key]); it is ignored, so
        # no folder is named after the key, and the line says why
        self.assertIn(" (TYE_STATE_DIR ignored: it holds a ty\\e API key), proxy off, tls: default, build budget",
                      line)
        self.assertNotIn("[key]", line)
        e = dict(env, TYE_API_KEY="gx_k")                                 # too short to mask safely
        self.assertIn("state %s, proxy off, tls: default, build budget" % t(os.path.join(tmp, "shared")),
                      m.ready_line(m.Config(e), e))
        thai = os.path.join(tmp, "".join(chr(c) for c in (0x0E40, 0x0E2D, 0x0E01, 0x0E2A, 0x0E32, 0x0E23)))
        e = dict(env, TYE_OUTPUT_DIR=thai)
        self.assertIn(", output %s, state " % t(thai), m.ready_line(m.Config(e), e, family=fam))   # kept readable


class TestReadyLineProcess(FakeCase):
    def ready(self, s):
        s.call("tye_recipe_guide", {})
        return [x for x in s.stderr_text().splitlines() if " ready (" in x][0]

    def test_A12_11_ready_line_names_the_state_folder(self):
        s = ServerProcess(self.fake.url, name=self.id())
        self.addCleanup(s.stop)
        line = self.ready(s)
        self.assertIn("tye-mcp 0.2.0 ready (", line)
        self.assertIn(", output %s, state %s, proxy off, tls: default, build budget " % (s.output_dir, s.state_dir),
                      line)
        self.assertNotIn("may keep a copy here", line)
        # the default folder, under a stand-in LOCALAPPDATA (never the real one)
        tmp = common.fresh_dir("lad", create=True)
        s2 = ServerProcess(self.fake.url, name=self.id() + "-default",
                           env_extra={"TYE_STATE_DIR": None, "LOCALAPPDATA": tmp, "XDG_STATE_HOME": tmp,
                                      "HOME": tmp})
        self.addCleanup(s2.stop)
        line = self.ready(s2)
        if sys.platform == "darwin":
            want = os.path.join(tmp, "Library", "Application Support", "tye-mcp")
        else:
            want = os.path.join(tmp, "tye-mcp")
        packaged = "state %s" % os.path.join(tmp, "Packages")      # only if the test runner is packaged
        shown = want
        if sys.platform != "win32":
            # S26: the ready line writes the home folder as "~", and HOME is tmp here (Windows takes the
            # home folder from USERPROFILE, so the full path stays). Found by the first WSL run of the
            # 0.2.0 suite (G1.5); the 0.1.3 suite needed no portability fix in WSL (G1.5a).
            shown = "~" + want[len(tmp):]
        self.assertTrue(("state %s, proxy off, tls: default, build budget" % shown) in line or packaged in line, line)
        self.assertFalse(os.path.exists(want))                      # the ready line touches nothing
        self.assertEqual(self.fake.count, 0)


# ---------------------------------------------------------------------------------------------
# Documents and versions
# ---------------------------------------------------------------------------------------------

def shipped_files():
    """Every repository file except the tests (the .mcpb packs a subset of these)."""
    for root, dirs, files in os.walk(common.PKG):
        dirs[:] = [d for d in dirs if d not in ("tests", "_tmp", "__pycache__", ".git")]
        for f in files:
            if f.endswith(".png"):          # binary icons (assets/, plugins/tye-mcp/assets/)
                continue
            yield os.path.join(root, f)


def shipped_rel(p):
    """The name a hit is counted under: the repository path."""
    return os.path.relpath(p, common.PKG).replace(os.sep, "/")


def read(rel):
    with open(common.pkg_path(rel), encoding="ascii") as f:
        return f.read()


def docs_text():
    """README.md, QUICKSTART.md and every docs/*.md (0.2.0: the 0.1.3 README sections moved there),
    whitespace normalised. docs/th/ (a UTF-8 translation, when present) is not part of it."""
    parts = [os.path.join(common.PKG, "README.md"), os.path.join(common.PKG, "QUICKSTART.md")]
    for root, dirs, files in os.walk(os.path.join(common.PKG, "docs")):
        dirs[:] = sorted(d for d in dirs if d != "th")
        parts += [os.path.join(root, f) for f in sorted(files) if f.endswith(".md")]
    out = []
    for p in parts:
        with open(p, encoding="ascii") as f:
            out.append(re.sub(r"\s+", " ", f.read()))
    return "\n".join(out)


def doc(rel):
    with open(os.path.join(common.PKG, *rel.split("/")), encoding="ascii") as f:
        return re.sub(r"\s+", " ", f.read())


def read_text_rows(path):
    """{first cell: the other cells joined} of the markdown tables in a file, whitespace normalised."""
    out = {}
    with open(path, encoding="ascii") as f:
        for ln in f.read().splitlines():
            if ln.startswith("| ") and not ln.startswith("|---"):
                cells = [c.strip() for c in ln.strip().strip("|").split(" | ")]
                out[cells[0].strip("`")] = re.sub(r"\s+", " ", " | ".join(cells[1:]))
    return out


class TestDocs(unittest.TestCase):
    def test_A12_12_pro_or_max_only_inside_the_one_phrase(self):
        n_files, hits = 0, {}
        for p in shipped_files():
            with open(p, "rb") as f:
                text = f.read().decode("ascii")
            n_files += 1
            norm = re.sub(r"\s+", " ", text)
            rel = shipped_rel(p)
            for mt in re.finditer(r"pro\s*(or|and|/)\s*max", norm, re.I):
                i = mt.start()
                self.assertEqual(norm[i - 2:i - 2 + len(ONE)], ONE,
                                 "%s: %r" % (rel, norm[max(0, i - 40):i + 60]))
                hits[rel] = hits.get(rel, 0) + 1
        self.assertGreaterEqual(n_files, 20)
        # G1.5: the public 0.2.0 README names the phrase once (0.1.3: twice); the phrase also sits in the
        # public quick start, docs/FAQ.md and docs/errors.md
        want = {"src/tye_mcp/tye_mcp_server.py": 1, "templates/mcpb-manifest.json.in": 2, "README.md": 1,
                "QUICKSTART.md": 1, "src/tye_mcp/guide/overview.md": 1, "src/tye_mcp/guide/errors.md": 1,
                "src/tye_mcp/guide/generators.md": 1, "docs/FAQ.md": 1, "docs/errors.md": 1}
        # generated files and templates of the packaging tools (tools/gen_files.py)
        want.update({"generated/mcpb-manifest.json": 2, "templates/plugin-README.md.in": 1,
                     "templates/cmd-setup.md.in": 1, "plugins/tye-mcp/README.md": 1,
                     "plugins/tye-mcp/commands/setup.md": 1, "plugins/tye-mcp/server/tye_mcp_server.py": 1,
                     "plugins/tye-mcp/server/guide/overview.md": 1, "plugins/tye-mcp/server/guide/errors.md": 1,
                     "plugins/tye-mcp/server/guide/generators.md": 1})
        self.assertEqual(hits, want)

    def test_A12_13_versions_are_0_1_3(self):
        m = common.server_module()
        # 0.2.0 (S01): the server, the manifest, the README and the public quick start name 0.2.0
        self.assertEqual(m.SERVER_VERSION, "0.2.0")
        self.assertEqual(m.USER_AGENT, "tye-mcp/0.2.0")
        self.assertEqual(json.loads(read("manifest.json"))["version"], "0.2.0")
        self.assertIn("User-Agent tye-mcp/0.2.0.", json.loads(read("manifest.json"))["long_description"])
        self.assertIn("Version 0.2.0", read("README.md"))
        self.assertTrue(read("QUICKSTART.md").startswith("# tye-mcp 0.2.0 quick start"))
        for name in ("README.md", "QUICKSTART.md", "manifest.json"):
            for old in ("0.1.2", "0.1.3"):
                self.assertNotIn(old + " ready", read(name))
                self.assertNotIn("tye-mcp-%s.mcpb" % old, read(name))
                self.assertNotIn("tye-mcp/" + old, read(name))

    def test_A12_14_state_folder_docs(self):
        # G1.5: the 0.1.3 README section 11 (the MSIX state folder) is in docs/troubleshooting/windows.md;
        # DATA.md and errors.md (the long-run stop file) point there. The 0.1.3 rules stay: the split is
        # not stated as fact, it is marked untested, and the advice is one TYE_STATE_DIR outside AppData.
        tw = doc("docs/troubleshooting/windows.md")
        alld = docs_text()
        self.assertIn("it may keep its limits apart from a tye-mcp started by Claude Code or a terminal", tw)
        self.assertIn("set TYE_STATE_DIR to the same folder outside AppData in every AI app. For example, use "
                      "`%USERPROFILE%\\.tye-mcp`", tw)
        self.assertIn("This is not tested inside the package. Claude Desktop may start tye-mcp outside its "
                      "package.", tw)
        self.assertIn("(inside the Claude Desktop package: Windows may keep a copy here)", tw)
        self.assertIn("`%LOCALAPPDATA%\\Packages\\<package family name>\\LocalCache\\Local\\tye-mcp`", tw)
        self.assertIn("Do not pick a folder under AppData for this", tw)
        self.assertIn("not the app-package build uses `%APPDATA%\\Claude\\logs`", tw)
        for rel in ("docs/DATA.md", "docs/errors.md"):
            self.assertIn("Claude Desktop may keep", doc(rel), rel)
            self.assertIn("(troubleshooting/windows.md)", doc(rel), rel)
        # 0.1.3 (O1, N5): no doc states the split as fact, and the MSIX build is not "the Store build"
        for bad in ("(Claude Desktop keeps its own copy)", "share the same safety limits",
                    "shares the limits with the extension", "each keeps its own copy",
                    "from the Microsoft Store runs as an app package", "<package name>",
                    "routes A and C: Claude Desktop keeps its own copy", "Microsoft Store build",
                    "Microsoft Store install", "not from the Microsoft Store", PFN, PFN.lower()):
            self.assertNotIn(bad, alld)
        # no real package family name in any doc: only the placeholder
        self.assertIsNone(re.search(r"Claude_[a-z0-9]{13}", alld))

    def test_A12_15_documented_401_is_never_the_plan(self):
        # 0.1.3 (F2): the 401 meaning the AI app and its user read must not blame the plan again.
        # G1.5: the 0.2.0 docs explain codes, not HTTP lines: AUTH_EXPIRED is the 401, ACCOUNT_NOT_ELIGIBLE
        # the plan 403 (docs/errors.md rows and the quick start's code list).
        er = read("guide/errors.md")
        rows = [ln for ln in er.splitlines() if ln.startswith("| 401 |")]
        self.assertEqual(len(rows), 1)
        de = read_text_rows(os.path.join(common.PKG, "docs", "errors.md"))
        qs = doc("QUICKSTART.md")
        items = {"guide/errors.md": rows[0],
                 "docs/errors.md": de["AUTH_EXPIRED"],
                 "QUICKSTART.md": qs.split("- `[AUTH_EXPIRED]`:", 1)[1].split(" - `[", 1)[0]}
        for name, item in items.items():
            self.assertIn("regenerated", item, name)
            rest = re.sub(r"never (about )?the plan", "", item.lower())
            self.assertNotIn("plan", rest, (name, item))
            # 0.1.3 (N4): synonyms of the plan too ("the subscription has ended", "no longer Pro")
            for word in ("pro or max", "lapse", "free", "downgrad", "subscription", "no longer pro", "pro plan",
                         "max plan", "tier", "expire", "upgrade", "paid", "billing"):
                self.assertNotIn(word, rest, (name, word))
        # and the plan 403 keeps "no new key" (the same key works again) and the 10-minute wait
        self.assertIn("No new key is needed.", de["ACCOUNT_NOT_ELIGIBLE"])
        self.assertIn("tye-mcp waits 10 minutes before it sends that key again", de["ACCOUNT_NOT_ELIGIBLE"])
        self.assertIn("The same key works again once access is restored.",
                      qs.split("- `[ACCOUNT_NOT_ELIGIBLE]`:", 1)[1].split(" - `[", 1)[0])
        # 0.1.3 (O2, N1): a 403 that names a tier refuses one operation; the key is fine
        self.assertIn("The key is fine.", de["OP_NOT_ALLOWED"])
        self.assertNotIn("HTTP 403: the key is real", qs)

    def test_A12_16_guide_texts_of_the_fix_rounds(self):
        # 0.1.3 (N4, N3): doc-only fixes that no other test guarded
        raw = read("guide/errors.md")
        er = re.sub(r"\s+", " ", raw)
        ov = re.sub(r"\s+", " ", read("guide/overview.md"))
        gn = re.sub(r"\s+", " ", read("guide/generators.md"))
        # C11: the header says where the 401 and 403 meanings come from
        self.assertIn("| status | meaning (the /api page; 401 and 403 as ty\\e answers since 2026-12-03) | "
                      "what to do |", raw)
        # C9: the 401 row names the lookup-error case; N3: and the TYE_API_KEY route (restart needed)
        row = [ln for ln in raw.splitlines() if ln.startswith("| 401 |")][0]
        self.assertIn("(rarely, ty\\e could not check the key at that moment; never the plan)", row)
        self.assertIn("in the key file (only TYE_API_KEY set: in TYE_API_KEY, then restart the app; "
                      "extension: Configure)", row)
        self.assertIn("A changed key file is used at once (TYE_API_KEY: after a restart of the app).", er)
        # C12: one build at a time only among the AI apps that share the state folder
        self.assertIn("one build at a time (for all AI apps that use the same state folder)", ov)
        self.assertNotIn("one build at a time on this computer", ov)
        self.assertIn("also by other apps on this computer that use the same state folder", er)
        # C8: /cad/step refusing a single op is stated, not UNCERTAIN
        pro = gn.split("## Pro tier", 1)[1]
        self.assertIn("/cad/step can also refuse a single op for this account (an HTTP 403 that names a tier or "
                      "an authorised organisation, topic errors)", pro)
        self.assertNotIn("UNCERTAIN", pro)

    def test_A12_17_runner_keeps_the_summary_when_a_text_cannot_be_encoded(self):
        # 0.1.3 (F6, N4): run_tests.py reconfigures stdout and stderr with
        # errors="backslashreplace", so a failure text that a cp1252 redirect cannot encode does not cost
        # the summary and the scans. Under run_tests.py the effect itself is checked on the live streams.
        self.assertIn('stream.reconfigure(errors="backslashreplace")', read("tests/run_tests.py"))
        main = sys.modules.get("__main__")
        if os.path.basename(getattr(main, "__file__", None) or "") == "run_tests.py":
            self.assertEqual(getattr(sys.stdout, "errors", None), "backslashreplace")
            self.assertEqual(getattr(sys.stderr, "errors", None), "backslashreplace")


if __name__ == "__main__":
    unittest.main()
