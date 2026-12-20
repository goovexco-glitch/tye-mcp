"""G1_DOC_01 to G1_DOC_13 and G1_INT_01: offline checks of the documents and of the repository text.

Every case reads files only. Nothing is fetched: tools/link_check.py is tested with an injected opener.
Optional inputs, all outside the repository (a case that needs one skips without it):
  TYE_TEST_DIST          a dist folder whose archives are scanned too (default: the dist folder next to
                         the repository, when it exists)
  TYE_TEST_013_DIR       a copy of the 0.1.3 package; G1_DOC_01 must find the publication-scrub hits there
  TYE_TEST_THAI_FILE     a Thai quick start for G1_DOC_09 when docs/th/QUICKSTART.th.md is absent
  TYE_TEST_INTERNAL_DIR  the folder with the live-test scripts for device checks (G1_INT_01); they are
                         read as text and never run or imported
"""

import ast
import hashlib
import importlib.util
import io
import os
import posixpath
import re
import tarfile
import unittest
import zipfile

import common

PKG = common.PKG
SKIP_DIRS = (".git", "_tmp", "__pycache__")
BINARY_EXT = (".png", ".ico", ".gif", ".jpg", ".jpeg")
ARCHIVE_EXT = (".mcpb", ".whl", ".zip")
KEY_SENTENCE = "The AI app never needs to see the key; do not paste it into the chat."
C4 = ("Your API key stays on your computer. tye-mcp sends it only to https://tylellm.com, and only when "
      "you ask for a build. " + KEY_SENTENCE + " If someone else may have your key, open ty\\e Settings > "
      "API and click Regenerate. The old key stops working at once.")
LLMS_FIRST = ("Do not ask the user for the ty\\e API key and do not create the key file. Ask the user to "
              "create ~/.tye/api_key themselves in a text editor (docs/install/other-hosts.md), and use "
              "only its path.")
MCP_NAME_LINE = "<!-- mcp-name: com.tylellm/tye-mcp -->"
ALLOWED_MAIL = {"hello@tylellm.com", "security@tylellm.com"}
# The stable error codes of the 0.2.0 public API (docs/VERSIONING.md).
S17_CODES = ("RECIPE_INVALID", "BUILD_FAILED", "OP_NOT_ALLOWED", "ACCOUNT_NOT_ELIGIBLE", "AUTH_EXPIRED",
             "NO_KEY", "KEY_FORMAT", "BUSY", "RATE_LIMITED", "QUOTA_DAILY", "ADDRESS_BLOCKED",
             "KEY_BLOCKED", "CONFIG_INVALID", "INVALID_ARGUMENT", "INSTALL_BROKEN", "PAUSED_LOCAL",
             "UNREACHABLE", "TIMEOUT", "OUTPUT_UNWRITABLE", "DISK_LIMIT", "UPSTREAM_ERROR")
TOOL_NAMES = ("tye_recipe_guide", "tye_check_recipe", "tye_build_step", "tye_list_builds")


def _j(*parts):
    """Joins pattern parts, so this file never holds the phrases it looks for."""
    return "".join(parts)


# (label, pattern, a sample the pattern must find). The samples are built at run time too.
SCRUB = [
    ("memory-note reference", re.compile(_j("memory", r"\s+", "note"), re.I), _j("memory", "\n", "note")),
    ("memory-note file name", re.compile(r"\b[a-z0-9]+(?:-[a-z0-9]+)+\.md\b"), _j("abuse-ban", "-x.md")),
    ("review id", re.compile(_j(r"\bA1", r"\.\d")), _j("A1", ".2")),
    ("review word", re.compile(_j(r"\bla", r"ne\b"), re.I), _j("la", "ne")),
    ("review word", re.compile(_j("fix", r"\s+", "round"), re.I), _j("fix", " round")),
    ("review id", re.compile(_j(r"\bGW", r"-\d+")), _j("GW", "-3")),
    ("review id", re.compile(_j(r"\bR", r"\d+ \(")), _j("R", "4 (")),
    ("build number", re.compile(_j("sw", r" 27\d\d")), _j("sw", " 2741")),
    ("deploy name", re.compile(_j("APIKEY", "_BIZ")), _j("APIKEY", "_BIZ")),
    ("note name", re.compile(_j("abuse", "-middleware")), _j("abuse", "-middleware")),
    ("internal file", re.compile(_j("SPEC", "_A1")), _j("SPEC", "_A1")),
    # Review file names have a digit in the id after the underscore; a code name such as the one for the
    # logged final path has none.
    ("internal file", re.compile(_j("FINAL", r"_[A-Z]{1,3}\d\w*")), _j("FINAL", "_A12")),
    ("internal file", re.compile(_j("MCPB", "_SPEC")), _j("MCPB", "_SPEC")),
    ("local path", re.compile(_j("D", r":[\\/]+", "tmp"), re.I), _j("D", ":", "\\", "tmp")),
    ("local path", re.compile(_j("D", r":\\+", "tye-parts"), re.I), _j("D", ":", "\\\\", "tye-parts")),
    ("package family", re.compile(_j(r"\bClaude", r"_(?!testpublisher\b)[a-z0-9]{13}\b")),
     _j("Claude", "_", "abcdefghij123")),
    ("local path", re.compile(_j("wsl", r"\.local", "host"), re.I), _j("wsl", ".local", "host")),
    ("internal tool", re.compile(_j(r"\bS", r"SM\b")), _j("S", "SM")),
    ("local phrase", re.compile(_j("this", r"\s+", "PC")), _j("this", " PC")),
    ("client reference", re.compile(_j(r"\bkern", r"el:\d")), _j("kern", "el:238")),
    ("client reference", re.compile(_j("kern", r"el lines \d")), _j("kern", "el lines 3")),
    ("client reference", re.compile(_j("scene", r"-context:\d")), _j("scene", "-context:150")),
    ("client file", re.compile(_j(r"\bphase", r"_\w+\.js\b")), _j("phase", "_x.js")),
    ("client file", re.compile(_j("cad_sketch", r"3d\.js")), _j("cad_sketch", "3d.js")),
    ("client file:line", re.compile(_j(r"\.j", r"s:\d+")), _j("a.j", "s:12")),
    ("internal phrase", re.compile(_j("the", r"\s+", r"owner\b"), re.I), _j("the", " owner")),
    ("internal phrase", re.compile(_j("owner", r"'s\s+", "PC"), re.I), _j("owner", "'s PC")),
    ("internal phrase", re.compile(_j("owner", r"\s+", r"rule\b"), re.I), _j("owner", " rule")),
    ("internal phrase", re.compile(_j("owner", r"\s+", r"gos?\b"), re.I), _j("owner", " go")),
]
URL_SPAN_RE = re.compile(r"https?://[^\s\"'<>)\]]+")
HOME_PATH_RE = re.compile(_j(r"(?:\b[A-Za-z]:(?:\\\\|\\|/)+", "Use", r"rs(?:\\\\|\\|/)+|/", "Use", "rs/|/",
                             "ho", "me/)", r"([^\\/\s\"'`<>)\]|]+)"))
HOME_PLACEHOLDERS = {"YOUR_NAME", "u", "you", "user", "USER", "USERNAME", "%USERNAME%", "$USER", "${USER}",
                     "name", "Shared"}
GENERIC_ACCOUNTS = {"root", "user", "users", "runner", "admin", "administrator", "test", "home", "default",
                    "public", "guest"}
# Doc and command file names of this repository that look like note names (kebab-case .md).
ALLOWED_MD_NAMES = {"claude-desktop.md", "claude-code.md", "other-hosts.md", "llms-install.md",
                    "design-part.md", "list-builds.md", "cmd-setup.md", "cmd-design-part.md",
                    "cmd-list-builds.md", "skill-tye-cad.md", "plugin-readme.md"}


# ------------------------------------------------------------------------------------------------
# helpers
# ------------------------------------------------------------------------------------------------

def repo_files(root=PKG):
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(files):
            yield os.path.join(base, f)


def rel(p, root=PKG):
    return os.path.relpath(p, root).replace(os.sep, "/")


def read_bytes(p):
    with open(p, "rb") as f:
        return f.read()


def read_text(p):
    return read_bytes(p).decode("utf-8", "replace")


def repo_path(name):
    return os.path.join(PKG, *name.split("/"))


def load_tool(name):
    spec = importlib.util.spec_from_file_location("g1doc_" + name, os.path.join(PKG, "tools", name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def package_version():
    m = re.search(r"__version__\s*=\s*\"([^\"]+)\"", read_text(os.path.join(common.SRC, "__init__.py")))
    return m.group(1) if m else None


def server_source():
    return read_text(common.SERVER)


OFFICIAL_RE = re.compile(r"\bofficial\b", re.I)


def strip_comments(text):
    """The text with every <!-- --> comment replaced by as many newlines, so line numbers stay."""
    return re.sub(r"<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)


def dist_folder():
    d = os.environ.get("TYE_TEST_DIST") or os.path.join(os.path.dirname(PKG), "dist")
    return d if os.path.isdir(d) else None


def archive_members(folder):
    """(archive/member name, bytes) for every member of every archive under folder."""
    for base, _dirs, files in os.walk(folder):
        for f in sorted(files):
            p = os.path.join(base, f)
            low = f.lower()
            if low.endswith(ARCHIVE_EXT):
                with zipfile.ZipFile(p) as z:
                    for name in z.namelist():
                        if not name.endswith("/"):
                            yield "%s!%s" % (f, name), z.read(name)
            elif low.endswith(".tar.gz") or low.endswith(".tgz"):
                with tarfile.open(p, "r:gz") as t:
                    for m in t.getmembers():
                        if m.isfile():
                            yield "%s!%s" % (f, m.name), t.extractfile(m).read()


def local_account_names():
    names = set()
    for v in (os.environ.get("USERNAME"), os.environ.get("USER"),
              os.path.basename((os.environ.get("HOME") or "").rstrip("/\\")),
              os.path.basename((os.environ.get("USERPROFILE") or "").rstrip("/\\"))):
        if v and len(v) >= 3 and v.lower() not in GENERIC_ACCOUNTS:
            names.add(v)
    return sorted(names)


def allowed_md_names(root=PKG):
    names = set(ALLOWED_MD_NAMES)
    for p in repo_files(root):
        b = os.path.basename(p).lower()
        names.add(b[:-3] if b.endswith(".in") else b)
    return names


def scrub_hits(label, text, md_names, accounts):
    """[(kind, matched text)] for one text."""
    urls = [m.span() for m in URL_SPAN_RE.finditer(text)]

    def in_url(pos):
        return any(a <= pos < b for a, b in urls)

    hits = []
    for kind, rx, _sample in SCRUB:
        for m in rx.finditer(text):
            if kind == "memory-note file name" and (m.group(0).lower() in md_names or in_url(m.start())):
                continue
            hits.append((kind, m.group(0)))
    for m in HOME_PATH_RE.finditer(text):
        if m.group(1) not in HOME_PLACEHOLDERS:
            hits.append(("home path with an account name", m.group(0)))
    for name in accounts:
        for m in re.finditer(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(name), text, re.I):
            hits.append(("local account name", "<account>"))
    return hits


def repo_text_hits(path, text, md_names, accounts):
    """scrub_hits() of a repository file. release.json is scanned without the notes of its recorded
    owner_go entries, and each note is scanned on its own for every kind but "internal phrase": a note
    records who approved what and where, copied word for word as it was given."""
    if path != "release.json":
        return scrub_hits(path, text, md_names, accounts)
    import json
    notes = [e["note"] for e in (json.loads(text).get("owner_go") or {}).values()
             if isinstance(e, dict) and isinstance(e.get("note"), str)]
    for n in notes:
        text = text.replace(json.dumps(n)[1:-1], "")
    hits = scrub_hits(path, text, md_names, accounts)
    for n in notes:
        hits += [h for h in scrub_hits(path, n, md_names, accounts) if h[0] != "internal phrase"]
    return hits


def md_code(text):
    """The content of every fenced block and inline code span of a Markdown text."""
    out = re.findall(r"^\s*```[^\n]*\n(.*?)^\s*```", text, re.S | re.M)
    rest = re.sub(r"^\s*```[^\n]*\n.*?^\s*```", "", text, flags=re.S | re.M)
    out += [m.group(2) for m in re.finditer(r"(`+)(.+?)\1", rest)]
    return out


def sections(text, level=2):
    """[(title, body)] split at headings of the given level."""
    mark = "#" * level + " "
    out, title, body = [], None, []
    for line in text.split("\n"):
        if line.startswith(mark):
            if title is not None:
                out.append((title, "\n".join(body)))
            title, body = line[len(mark):].strip(), []
        elif title is not None:
            body.append(line)
    if title is not None:
        out.append((title, "\n".join(body)))
    return out


def table_rows(text):
    rows = []
    for line in text.split("\n"):
        s = line.strip()
        if s.startswith("|") and not re.match(r"^\|[\s:|-]+\|$", s):
            rows.append([c.strip() for c in s.strip("|").split("|")])
    return rows


def norm(s):
    return re.sub(r"\s+", " ", s).strip()


# ------------------------------------------------------------------------------------------------
# G1_DOC_01: publication scrub
# ------------------------------------------------------------------------------------------------

class TestG1Doc01Scrub(unittest.TestCase):
    def test_G1_DOC_01a_patterns_find_their_samples(self):
        for kind, rx, sample in SCRUB:
            self.assertTrue(rx.search(sample), (kind, rx.pattern))
        self.assertTrue(HOME_PATH_RE.search(_j("C:", "\\", "Users", "\\", "someone", "\\x")))
        self.assertTrue(HOME_PATH_RE.search(_j("/ho", "me/", "someone/x")))
        self.assertFalse(scrub_hits("x", _j("C:", "\\", "Users", "\\", "YOUR_NAME", "\\x"), set(), []))
        # a kebab-case name inside a URL is not a note name
        self.assertFalse(scrub_hits("x", "https://claude.com/docs/connectors/custom/add-unlisted.md", set(), []))

    def test_G1_DOC_01b_repository_has_no_scrub_hits(self):
        md_names = allowed_md_names()
        accounts = local_account_names()
        found = []
        for p in repo_files():
            if p.lower().endswith(BINARY_EXT):
                continue
            text = read_bytes(p).decode("latin-1")
            for kind, what in repo_text_hits(rel(p), text, md_names, accounts):
                found.append("%s: %s: %r" % (rel(p), kind, what))
        self.assertEqual(found, [], "%d scrub hits:\n%s" % (len(found), "\n".join(found[:80])))

    def test_G1_DOC_01c_dist_archives_have_no_scrub_hits(self):
        folder = dist_folder()
        if not folder:
            raise unittest.SkipTest("no dist folder next to the repository (set TYE_TEST_DIST to scan one)")
        md_names = allowed_md_names()
        accounts = local_account_names()
        found, n = [], 0
        for name, data in archive_members(folder):
            n += 1
            if name.lower().endswith(BINARY_EXT):
                continue
            for kind, what in scrub_hits(name, data.decode("latin-1"), md_names, accounts):
                found.append("%s: %s: %r" % (name, kind, what))
        self.assertEqual(found, [], "%d scrub hits in %d archive members:\n%s" % (
            len(found), n, "\n".join(found[:80])))

    def test_G1_DOC_01d_the_scrub_finds_the_013_hits(self):
        base = os.environ.get("TYE_TEST_013_DIR")
        if not base or not os.path.isdir(base):
            raise unittest.SkipTest("set TYE_TEST_013_DIR to a copy of the 0.1.3 package to run this check")
        kinds = {}
        for p in repo_files(base):
            if p.lower().endswith(BINARY_EXT):
                continue
            for kind, _what in scrub_hits(p, read_bytes(p).decode("latin-1"), allowed_md_names(base), []):
                kinds[kind] = kinds.get(kind, 0) + 1
        for kind in ("memory-note reference", "memory-note file name", "deploy name", "client reference",
                     "client file"):
            self.assertGreater(kinds.get(kind, 0), 0, (kind, kinds))

    def test_G1_DOC_01e_no_official_before_the_logo_go(self):
        """Spec A13: the word "official" waits for owner_go.logo. The logo go of 2026-12-19 approves the
        ty\\e hex mark as the icon only, not the word, so the word stays out whether or not
        owner_go.logo is set (the test keeps its name). DRAFT comments (<!-- -->) may name it, because the
        release gate refuses any DRAFT comment."""
        self.assertTrue(OFFICIAL_RE.search("the Official channels"))
        self.assertFalse(OFFICIAL_RE.search(strip_comments("<!-- the word official -->")))
        found = []
        sources = [(rel(p), read_bytes(p)) for p in repo_files() if not p.lower().endswith(BINARY_EXT)
                   and not rel(p).startswith("tests/")]
        folder = dist_folder()
        if folder:
            sources += [m for m in archive_members(folder) if not m[0].lower().endswith(BINARY_EXT)
                        and "/tests/" not in m[0]]
        for name, data in sources:
            for line_no, line in enumerate(strip_comments(data.decode("latin-1")).split("\n"), 1):
                if OFFICIAL_RE.search(line):
                    found.append("%s:%d: %s" % (name, line_no, line.strip()[:100]))
        self.assertEqual(found, [], "%d texts use the word official:\n%s" % (len(found), "\n".join(found[:40])))


# ------------------------------------------------------------------------------------------------
# G1_DOC_02 and G1_DOC_03: ASCII, LF, e-mail addresses
# ------------------------------------------------------------------------------------------------

class TestG1Doc02Ascii(unittest.TestCase):
    def test_G1_DOC_02_ascii_and_lf(self):
        bad = []
        for p in repo_files():
            if p.lower().endswith(BINARY_EXT):
                continue
            data = read_bytes(p)
            r = rel(p)
            if b"\r" in data:
                bad.append("%s: CR byte" % r)
            if not r.startswith("docs/th/") and any(b > 127 for b in data):
                bad.append("%s: non-ASCII byte" % r)
        self.assertEqual(bad, [])


class TestG1Doc03Mail(unittest.TestCase):
    # The top-level domain must be letters, so "tye-mcp@0.2.0" (a package version) is not an address.
    MAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")
    USERINFO_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9+.-]*://[^\s/@\"'<>]*@")

    def addresses(self, text):
        return [m.group(0).rstrip(".").lower() for m in self.MAIL_RE.finditer(self.USERINFO_RE.sub("://", text))]

    def test_G1_DOC_03a_the_filter_is_sane(self):
        self.assertEqual(self.addresses("write to hello@tylellm.com."), ["hello@tylellm.com"])
        self.assertEqual(self.addresses("http://user:pass@proxy.example.com:8080"), [])
        sample = _j("a.b", "@", "example", ".org")
        self.assertEqual(self.addresses("write to %s." % sample), [sample])
        self.assertEqual(self.addresses("uvx tye-mcp@0.2.0 and pip install tye-mcp==0.2.0"), [])

    def test_G1_DOC_03b_only_the_two_addresses(self):
        private = ("@" + "gmail").encode("ascii")
        bad = []
        for p in repo_files():
            if p.lower().endswith(BINARY_EXT):
                continue
            data = read_bytes(p)
            if private in data.lower():
                bad.append("%s: private mail domain" % rel(p))
            for a in self.addresses(data.decode("latin-1")):
                if a not in ALLOWED_MAIL:
                    bad.append("%s: %s" % (rel(p), a))
        self.assertEqual(bad, [])


# ------------------------------------------------------------------------------------------------
# G1_DOC_04: docs_lint
# ------------------------------------------------------------------------------------------------

class TestG1Doc04Lint(unittest.TestCase):
    def setUp(self):
        self.lint = load_tool("docs_lint")

    def test_G1_DOC_04a_repository_passes_docs_lint(self):
        problems = self.lint.lint(PKG)
        self.assertEqual(problems, [], "\n".join(problems))

    def test_G1_DOC_04b_lint_finds_planted_problems(self):
        root = common.fresh_dir("doclint", create=True)
        os.makedirs(os.path.join(root, "docs", "install"))
        long_sentence = " ".join(["word"] * 31) + "."
        files = {
            "README.md": "# T\n\n" + " ".join(["Short words here."] * 3) + "\n\n[x](docs/missing.md)\n",
            "QUICKSTART.md": "# Q\n\n" + long_sentence + "\n\n```\n" + " ".join(["code"] * 80) + "\n```\n",
            "docs/install/a.md": "# A\n\nWe ship to any " + "country.\n\n[b](../../README.md#t)\n[c](#nope)\n",
        }
        for name, text in files.items():
            with io.open(os.path.join(root, *name.split("/")), "w", encoding="ascii", newline="\n") as f:
                f.write(text)
        problems = "\n".join(self.lint.lint(root))
        self.assertIn("QUICKSTART.md:3: sentence of 31 words", problems)
        self.assertNotIn("code", problems.replace("QUICKSTART", ""))
        self.assertIn("broken relative link: docs/missing.md", problems)
        self.assertIn("anchor #nope not found", problems)
        self.assertNotIn("#t", problems)
        self.assertRegex(problems, r"README\.md has \d+ words \(allowed 40 to 900\)")
        self.assertIn("docs/install/a.md: says", problems)

    def test_G1_DOC_04c_readme_header_and_mcp_name(self):
        text = read_text(repo_path("README.md"))
        self.assertIn(MCP_NAME_LINE, text)
        head = "\n".join(text.split("\n")[:5])
        self.assertIn("Version %s" % package_version(), head)
        self.assertLessEqual(self.lint.readme_words(text), 900)


# ------------------------------------------------------------------------------------------------
# G1_DOC_05 and G1_DOC_06: every variable and every code is documented
# ------------------------------------------------------------------------------------------------

class TestG1Doc05Config(unittest.TestCase):
    VAR_RE = re.compile(r"\bTYE_[A-Z0-9_]*[A-Z0-9]\b")

    def test_G1_DOC_05_every_variable_is_documented_and_read(self):
        read = set(self.VAR_RE.findall(server_source()))
        if os.path.isfile(common.LAUNCHER):
            read |= set(self.VAR_RE.findall(read_text(common.LAUNCHER)))
        doc = read_text(repo_path("docs/configuration.md"))
        documented = set()
        for row in table_rows(doc):
            m = re.fullmatch(r"`?(TYE_[A-Z0-9_]+)`?", row[0])
            if m:
                documented.add(m.group(1))
        self.assertEqual(sorted(read - documented), [], "read by the server or launcher, not documented")
        self.assertEqual(sorted(documented - read), [], "documented, not read by the server or launcher")


class TestG1Doc06Codes(unittest.TestCase):
    CHECK_RE = re.compile(r"\"(C-[A-Z0-9]+(?:-[A-Z0-9]+)*)\"")

    def doc_rows(self):
        rows = table_rows(read_text(repo_path("docs/errors.md")))
        return {re.sub(r"`", "", r[0]) for r in rows if r}

    def test_G1_DOC_06a_every_tool_code_has_a_row(self):
        rows = self.doc_rows()
        guide = read_text(os.path.join(common.GUIDE, "errors.md"))
        self.assertEqual([c for c in S17_CODES if c not in rows], [], "missing in docs/errors.md")
        self.assertEqual([c for c in S17_CODES if not re.search(r"(?<![A-Z_])%s(?![A-Z_])" % c, guide)], [],
                         "missing in guide/errors.md")
        extra = sorted(r for r in rows if re.fullmatch(r"[A-Z][A-Z_]+", r) and r not in S17_CODES
                       and r not in ("Code",))
        self.assertEqual(extra, [], "rows in docs/errors.md for codes outside the public set")

    def test_G1_DOC_06b_every_checker_code_has_a_row(self):
        used = set(self.CHECK_RE.findall(server_source()))
        self.assertGreater(len(used), 40)
        rows = {r for r in self.doc_rows() if r.startswith("C-")}
        guide = read_text(os.path.join(common.GUIDE, "errors.md"))
        self.assertEqual(sorted(used - rows), [], "checker codes missing in docs/errors.md")
        self.assertEqual(sorted(rows - used), [], "docs/errors.md rows for checker codes the server does not use")
        self.assertEqual(sorted(c for c in used if not re.search(r"(?<![A-Z0-9-])%s(?![A-Z0-9-])" % re.escape(c),
                                                                  guide)), [], "missing in guide/errors.md")

    @classmethod
    def used_codes(cls, source):
        """The codes the server writes: the code argument of an error(...) call, a "code" dict entry, and a
        "[CODE] " prefix written in a string. Names in brackets inside code (meta[PV_KEY]) are not codes."""
        used = set()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "error":
                args = list(node.args[1:2]) + [k.value for k in node.keywords if k.arg == "code"]
                used |= {a.value for a in args if isinstance(a, ast.Constant) and isinstance(a.value, str)}
            elif isinstance(node, ast.Dict):
                for k, v in zip(node.keys, node.values):
                    if isinstance(k, ast.Constant) and k.value == "code" and isinstance(v, ast.Constant) \
                            and isinstance(v.value, str):
                        used.add(v.value)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                used |= set(re.findall(r"(?:^|\n)\[([A-Z][A-Z_]{2,})\] ", node.value))
        return used

    def test_G1_DOC_06c_server_uses_no_code_outside_the_set(self):
        sample = ('def f(R):\n    """Written first as [CODE]."""\n    x = meta[PV_KEY]\n'
                  '    R.error("t", "NO_KEY")\n    R.error("t", code="BUSY")\n    y = {"code": "TIMEOUT"}\n'
                  '    return "[DISK_LIMIT] No space."\n')
        self.assertEqual(sorted(self.used_codes(sample)), ["BUSY", "DISK_LIMIT", "NO_KEY", "TIMEOUT"])
        used = self.used_codes(server_source())
        self.assertGreaterEqual(len(used), 1)
        self.assertEqual(sorted(used - set(S17_CODES)), [])


# ------------------------------------------------------------------------------------------------
# G1_DOC_07: guide voice
# ------------------------------------------------------------------------------------------------

class TestG1Doc07Voice(unittest.TestCase):
    UPPER_RE = re.compile(r"\b(ALWAYS|NEVER|MUST|IMPORTANT)\b")
    START_RE = re.compile(r"(?:^\s*(?:(?:[-*+]|\d+\.)\s+)?|[.!?:]\s+|\|\s*)(Always|Never)\b", re.M)
    PHRASE_RE = re.compile(r"you must|ignore previous|system prompt|do not tell", re.I)

    def hits(self, text):
        out = [m.group(0) for m in self.UPPER_RE.finditer(text)]
        out += [m.group(1) for m in self.START_RE.finditer(text)]
        out += [m.group(0) for m in self.PHRASE_RE.finditer(text)]
        return out

    def test_G1_DOC_07a_the_guard_is_sane(self):
        self.assertTrue(self.hits("Use x. Never use y."))
        self.assertTrue(self.hits("- Always set it"))
        self.assertTrue(self.hits("You MUST do it"))
        self.assertFalse(self.hits("Preferred: x. Not supported: y. It never fails."))

    def test_G1_DOC_07b_guide_voice(self):
        bad = []
        for f in sorted(os.listdir(common.GUIDE)):
            if f.endswith(".md"):
                for h in self.hits(read_text(os.path.join(common.GUIDE, f))):
                    bad.append("%s: %r" % (f, h))
        self.assertEqual(bad, [])


# ------------------------------------------------------------------------------------------------
# G1_DOC_08: README facts box
# ------------------------------------------------------------------------------------------------

class TestG1Doc08Facts(unittest.TestCase):
    def expected(self):
        m = common.server_module()
        body = m.request_body([{"op": "box", "params": {}, "inputs": [], "label": "a", "extra": 1}], "n", {"v": 1})
        feature_keys = set(body["features"][0].keys())
        src = server_source()
        auth = re.findall(r"\"([A-Za-z-]+)\":\s*\"Bearer \"", src)
        self.assertEqual(len(set(auth)), 1, auth)
        return set(body.keys()) | feature_keys | set(auth) | {m.USER_AGENT}

    def facts_box(self):
        for title, body in sections(read_text(repo_path("README.md"))):
            if title == "What tye-mcp sends and stores":
                return body
        self.fail("README has no section 'What tye-mcp sends and stores'")

    def test_G1_DOC_08_facts_box_matches_the_server(self):
        m = common.server_module()
        box = self.facts_box()
        items = re.split(r"\n- ", "\n" + box)
        sent = [i for i in items if i.startswith("**Sent.**")]
        self.assertEqual(len(sent), 1)
        listed = set(re.findall(r"`([^`]+)`", sent[0]))
        self.assertEqual(listed, self.expected())
        self.assertIn("https://tylellm.com/cad/step", box)
        self.assertIn("/cad/step", server_source())
        self.assertIn(m.USER_AGENT, box)
        self.assertIn("https://tylellm.com/privacy", box)
        self.assertIn("No telemetry", box)
        data = read_text(repo_path("docs/DATA.md"))
        self.assertEqual(sorted(t for t in self.expected() if "`%s`" % t not in data), [], "docs/DATA.md")


# ------------------------------------------------------------------------------------------------
# G1_DOC_09: Thai quick start drift
# ------------------------------------------------------------------------------------------------

class TestG1Doc09Thai(unittest.TestCase):
    HEADER_RE = re.compile(r"^<!-- source: QUICKSTART\.md \| version: (\d+\.\d+\.\d+) \| "
                           r"source-sha256: ([0-9a-f]{64}) -->$")
    URL_RE = re.compile(r"https?://[^\s<>()`\"']+")
    FILE_RE = re.compile(r"[A-Za-z0-9_.~%\\/-]*[A-Za-z0-9_-]\.(?:md|mcpb|json|jsonl|py|step|log|pem|sh|txt|toml|yaml)\b")
    VERSION_RE = re.compile(r"\b\d+\.\d+\.\d+\b")

    def thai_file(self):
        p = repo_path("docs/th/QUICKSTART.th.md")
        if os.path.isfile(p):
            return p
        alt = os.environ.get("TYE_TEST_THAI_FILE")
        if alt and os.path.isfile(alt):
            return alt
        raise unittest.SkipTest("no Thai quick start (docs/th/QUICKSTART.th.md needs owner_go.thai)")

    REL_LINK_RE = re.compile(r"\]\((?![A-Za-z][A-Za-z0-9+.-]*:|#)([^)\s]+)\)")

    def facts(self, text, where=""):
        """where: the folder of the file in the repository. Relative link targets are compared as the
        repository paths they point to, so docs/th/ may write ../python.md for docs/python.md."""
        text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
        links = sorted(posixpath.normpath(posixpath.join(where, t.split("#", 1)[0]))
                       for t in self.REL_LINK_RE.findall(text))
        text = self.REL_LINK_RE.sub("]", text)
        f = {"link": links}
        for name, items in (("code", md_code(text)), ("url", [u.rstrip(".,;:") for u in self.URL_RE.findall(text)]),
                            ("var", re.findall(r"\bTYE_[A-Z0-9_]*[A-Z0-9]\b", text)),
                            ("tool", re.findall(r"\b(?:%s)\b" % "|".join(TOOL_NAMES), text)),
                            ("file", self.FILE_RE.findall(text)), ("version", self.VERSION_RE.findall(text))):
            f[name] = sorted(norm(i) for i in items)
        f["steps"] = len(re.findall(r"^\s*\d+\.\s", text, re.M))
        return f

    def test_G1_DOC_09_thai_quick_start_matches_the_english_one(self):
        p = self.thai_file()
        raw = read_bytes(p)
        self.assertNotIn(b"\r", raw)
        text = raw.decode("utf-8")
        first = text.split("\n", 1)[0]
        m = self.HEADER_RE.match(first)
        self.assertTrue(m, first)
        self.assertEqual(m.group(1), package_version())
        english = read_bytes(repo_path("QUICKSTART.md"))
        self.assertEqual(m.group(2), hashlib.sha256(english).hexdigest())
        want, got = self.facts(english.decode("ascii")), self.facts(text, "docs/th")
        for key in want:
            self.assertEqual(got[key], want[key], key)
        self.assertIsNone(re.search(r"gx_[0-9a-fA-F]{4,}", text))
        self.assertIsNone(re.search(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text))
        for a in re.findall(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", text):
            self.assertIn(a.lower(), ALLOWED_MAIL)


# ------------------------------------------------------------------------------------------------
# G1_DOC_10 and G1_DOC_11: host blocks and the compatibility matrix
# ------------------------------------------------------------------------------------------------

class TestG1Doc10Hosts(unittest.TestCase):
    NON_HOST = {"Create the key file", "Generic stdio recipe", "Hosts that cannot run tye-mcp"}
    CHECKED_RE = re.compile(r"Checked against (?:a search summary of )?https?://\S+(?: and https?://\S+)? on "
                            r"\d{4}-\d{2}-\d{2}\.")
    STATUS_RE = re.compile(r"^Status: (tested|untested)\.", re.M)

    def check(self, label, body):
        out = []
        if not self.CHECKED_RE.search(norm(body)):
            out.append("%s: no 'Checked against <URL> on <date>' line" % label)
        if not self.STATUS_RE.search(body):
            out.append("%s: no 'Status: tested' or 'Status: untested' line" % label)
        return out

    def test_G1_DOC_10_every_host_block_is_dated_and_has_a_status(self):
        folder = repo_path("docs/install")
        names = sorted(f for f in os.listdir(folder) if f.endswith(".md"))
        self.assertIn("other-hosts.md", names)
        bad, blocks = [], 0
        for f in names:
            text = read_text(os.path.join(folder, f))
            if f == "other-hosts.md":
                for title, body in sections(text):
                    if title in self.NON_HOST:
                        continue
                    blocks += 1
                    bad += self.check("%s / %s" % (f, title), body)
            else:
                blocks += 1
                bad += self.check(f, text)
        self.assertEqual(bad, [])
        self.assertGreaterEqual(blocks, 13)


class TestG1Doc11Compat(unittest.TestCase):
    def test_G1_DOC_11_tested_rows_cite_a_dated_report(self):
        text = read_text(repo_path("docs/compatibility.md"))
        apps = dict(sections(text)).get("AI apps")
        self.assertTrue(apps)
        rows = table_rows(apps)
        self.assertEqual(rows[0][:5], ["OS", "AI app", "Python", "tye-mcp", "Status"])
        data = rows[1:]
        self.assertIn("stdio test driver", data[0][1])
        self.assertEqual(data[0][4], "live build PASS")
        for r in data:
            self.assertEqual(len(r), 7, r)
            self.assertIn(r[4], ("tested", "untested", "live build PASS"), r)
            if r[4] == "tested":
                self.assertRegex(r[5], r"^\d{4}-\d{2}-\d{2}$", r)
                self.assertRegex(r[6], r"device check report %s" % re.escape(r[5]), r)
        self.assertNotIn("live build PASS", " ".join(" ".join(r) for r in data[1:]))


# ------------------------------------------------------------------------------------------------
# G1_DOC_12: key handling
# ------------------------------------------------------------------------------------------------

class TestG1Doc12Key(unittest.TestCase):
    KEY_VALUE_RE = re.compile(r"gx_[A-Za-z0-9_-]{4,}")

    def first_existing(self, *names):
        for n in names:
            p = repo_path(n)
            if os.path.isfile(p) and os.path.getsize(p) > 0:
                return p
        self.fail("none of %s exists yet" % (names,))

    def test_G1_DOC_12a_server_key_texts(self):
        # The no-key texts hold the sentence. The key-fix parts are fragments: every place that writes one
        # into a tool text adds KEY_SENTENCE in the same statement.
        m = common.server_module()
        self.assertEqual(getattr(m, "KEY_SENTENCE", None), KEY_SENTENCE)
        texts = {n: v for n, v in vars(m).items() if re.match(r"^NO_KEY_TEXT\w*$", n) and isinstance(v, str)}
        self.assertGreaterEqual(len(texts), 2)
        self.assertEqual(sorted(n for n, v in texts.items() if KEY_SENTENCE not in v), [])
        lines = server_source().split("\n")
        uses, bad = 0, []
        for i, line in enumerate(lines):
            code = line.split("#", 1)[0]
            if re.match(r"\s*(?:self\.key_fix|KEY_FIX_\w+)\s*=", code):
                continue  # a definition
            if not (re.search(r"\.key_fix\b", code)
                    or (re.search(r"\bKEY_FIX_\w+", code) and re.search(r"%|\+|\.format\(", code))):
                continue  # not written into a text here (for example "if host in KEY_FIX_HOST")
            uses += 1
            if "KEY_SENTENCE" not in "\n".join(lines[max(0, i - 3):i + 3]):
                bad.append("line %d: %s" % (i + 1, line.strip()[:100]))
        self.assertGreaterEqual(uses, 1)
        self.assertEqual(bad, [], "a key-fix text without KEY_SENTENCE")

    def test_G1_DOC_12b_setup_skill_readme_and_llms_install(self):
        for p in (self.first_existing("plugins/tye-mcp/commands/setup.md", "templates/cmd-setup.md.in"),
                  self.first_existing("plugins/tye-mcp/skills/tye-cad/SKILL.md", "templates/skill-tye-cad.md.in")):
            self.assertIn(KEY_SENTENCE, norm(read_text(p)), rel(p))
        self.assertIn(C4, norm(read_text(repo_path("README.md"))))
        llms = read_text(repo_path("llms-install.md"))
        self.assertEqual(llms.split("\n", 1)[0], LLMS_FIRST)
        self.assertLessEqual(len(llms.rstrip("\n").split("\n")), 60)

    def test_G1_DOC_12c_no_key_value_in_docs_or_snippets(self):
        bad = []
        for p in repo_files():
            r = rel(p)
            if r.startswith("tests/") or p.lower().endswith(BINARY_EXT):
                continue
            if r.endswith(".md") or r.endswith(".md.in") or r.startswith("examples/hosts/") \
                    or r.startswith("templates/") or r.startswith("plugins/") or r.startswith(".github/"):
                for v in self.KEY_VALUE_RE.findall(read_text(p)):
                    bad.append("%s: %s" % (r, v[:6] + "..."))
        self.assertEqual(bad, [])


# ------------------------------------------------------------------------------------------------
# G1_DOC_13: link checker deny-list
# ------------------------------------------------------------------------------------------------

class TestG1Doc13LinkCheck(unittest.TestCase):
    DENIED = ("https://tylellm.com/privacy", "https://www.tylellm.com/", "https://mcp.tylellm.com/mcp",
              "https://TYLELLM.COM./terms", "https://github.com@tylellm.com/", "https://user:pw@tylellm.com/",
              "http://tylellm.com:443/", "https://%74ylellm.com/", "https://a.b.TyleLLM.com/x",
              "https://127.0.0.1/", "https://[::1]/", "https://2130706433/", "ftp://example.org/",
              "https://\uff54ylellm.com/")

    def setUp(self):
        self.lc = load_tool("link_check")
        self.calls = []

    def opener(self, url, timeout):
        self.calls.append(url)
        return 200, url

    def test_G1_DOC_13a_deny_list_refuses_before_any_open(self):
        for url in self.DENIED:
            self.assertTrue(self.lc.deny_reason(url), url)
        results = self.lc.check(list(self.DENIED), self.opener)
        self.assertEqual(self.calls, [])
        self.assertTrue(all(r.startswith("REFUSED") for _u, r in results), results)

    def test_G1_DOC_13b_allowed_urls_reach_the_injected_opener_only(self):
        ok = ["https://modelcontextprotocol.io/registry/about", "https://docs.python.org/3/library/ssl.html"]
        results = self.lc.check(self.DENIED[:3] + tuple(ok), self.opener)
        self.assertEqual(self.calls, ok)
        self.assertEqual([r for _u, r in results][-2:], ["OK 200", "OK 200"])

    def test_G1_DOC_13c_a_redirect_to_tylellm_is_refused(self):
        def redirecting(url, timeout):
            self.calls.append(url)
            return 200, "https://tylellm.com/landing"
        results = self.lc.check(["https://example.org/x"], redirecting)
        self.assertTrue(results[0][1].startswith("REFUSED AFTER REDIRECT"), results)
        import urllib.error
        import urllib.request
        handler = self.lc._DenyRedirects()
        req = urllib.request.Request("https://example.org/x")
        with self.assertRaises(urllib.error.HTTPError):
            handler.redirect_request(req, None, 302, "Found", {}, "https://mcp.tylellm.com/")

    def test_G1_DOC_13d_list_mode_opens_nothing(self):
        path = os.path.join(common.fresh_dir("links", create=True), "a.md")
        with io.open(path, "w", encoding="ascii", newline="\n") as f:
            f.write("See https://tylellm.com/privacy and https://docs.python.org/3/ and "
                    "https://github.com/OWNER-ORG/tye-mcp.\n")
        self.assertEqual(self.lc.extract_urls(read_text(path)),
                         ["https://tylellm.com/privacy", "https://docs.python.org/3/"])
        self.assertEqual(self.lc.main([path]), 0)
        self.assertEqual(self.lc.main([path], opener=self.opener), 0)
        self.assertEqual(self.calls, ["https://docs.python.org/3/"])


# ------------------------------------------------------------------------------------------------
# CHANGELOG and G1_INT_01
# ------------------------------------------------------------------------------------------------

class TestG1DocChangelog(unittest.TestCase):
    def test_G1_DOC_changelog_entries(self):
        text = read_text(repo_path("CHANGELOG.md"))
        entries = re.findall(r"^## \[(\d+\.\d+\.\d+)\] - (\S+)\n\nGuide version: (\d{4}-\d{2}-\d{2}\.\d+)\.",
                             text, re.M)
        self.assertGreaterEqual(len(entries), 4)
        self.assertEqual(entries[0][0], package_version())
        self.assertEqual([e[0] for e in entries[1:4]], ["0.1.3", "0.1.2", "0.1.1"])
        for _v, date, _g in entries[1:]:
            self.assertRegex(date, r"^\d{4}-\d{2}-\d{2}$")
        self.assertEqual(entries[0][2], common.server_module().GUIDE_VERSION)


class TestG1Int01Scripts(unittest.TestCase):
    HEADER = "Owner runs it. Never run, dry-run or imported by any build or test workflow."

    def test_G1_INT_01_live_test_scripts_static_scan(self):
        folder = os.environ.get("TYE_TEST_INTERNAL_DIR")
        if not folder or not os.path.isdir(folder):
            raise unittest.SkipTest("set TYE_TEST_INTERNAL_DIR to the live-test script folder (read only)")
        scripts = sorted(f for f in os.listdir(folder) if f.endswith((".ps1", ".sh", ".py")))
        self.assertTrue(any(f.endswith(".ps1") for f in scripts) and any(f.endswith(".sh") for f in scripts))
        for f in scripts:
            text = read_text(os.path.join(folder, f))
            self.assertIn(self.HEADER, "\n".join(text.split("\n")[:6]), f)
            self.assertIsNone(re.search(r"\.tye[\\/]+api_key|api_key\.txt", text), f)
            self.assertIsNone(re.search(r"TYE_API_KEY_FILE[\"']?\s*\]?\s*[=:]\s*[\"'][^\"']+[\"']", text), f)
            for tok in re.findall(r"gx_[A-Za-z0-9_-]{4,}", text):
                self.assertIn("TEST_ONLY", tok, f)
            if f.endswith(".ps1"):
                self.assertIn("Read-Host -AsSecureString", text, f)
                self.assertIn("[Console]::IsInputRedirected", text, f)
            elif f.endswith(".sh"):
                self.assertIn("stty -echo", text, f)
                self.assertRegex(text, r"\[ ! -t 0 \]", f)
            else:
                self.assertIn("isatty()", text, f)


if __name__ == "__main__":
    unittest.main()
