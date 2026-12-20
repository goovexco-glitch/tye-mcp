"""G1_PKG_01 to G1_PKG_17: the distribution artefacts (bundles, plugin, marketplace, wheel, sdist,
registry file, Gemini extension, host snippets, install links, checksums, signing, icons, release gate).

How it works: the repository is copied twice into this run's temp folder (tests/_tmp). Each copy is
reset to the draft values of release.json and LICENSE (a no-op on a draft tree; on the release
commit it gives the draft state back: the values approved on 2026-12-08 and the logo go of 2026-12-19
stay, common.APPROVED_GO and common.APPROVED, and the rest is open again), and tools/build_release.py
--draft builds each copy into its own dist folder. The two builds must be byte-identical. On a draft
tree, a third copy gets test-only values for what is still open (a date, the plans page, owner_go
entries whose note says "test fixture", a fixture logo only while owner_go.logo is open) and its
hand-written placeholders are filled in; on the release
commit the third copy is the tree as it is. Either way it must pass --release. The committed
generated files are checked in the mode of the tree (common.tree_mode()). Nothing is written inside the
repository, nothing is fetched, and no tool is called on a server: G1_PKG_06 reruns the protocol,
build and limits test modules in a child test run against the server unpacked from the wheel
(every server there runs through stdio_client and the socket guard), and the host emulator case
starts a server only for initialize and tools/list, with a closed loopback base.
"""

import base64
import contextlib
import gzip
import hashlib
import importlib.util
import io
import json
import os
import re
import shutil
import socket
import struct
import subprocess
import sys
import tarfile
import unittest
import urllib.parse
import zipfile
import zlib

import common
from stdio_client import ServerProcess, result_text

try:
    import tomllib
except ImportError:          # Python 3.10
    tomllib = None

KEY_SHAPE_RE = re.compile(rb"gx_[A-Za-z0-9_-]{4,}")
PLACEHOLDER_RE = re.compile(r"OWNER-|YYYY-|PLANS-PAGE")
LICENSE_LINE = "LICENSE PENDING " + "OWNER DECISION (default Apache-2.0)"
AC10_GO = ["licence", "notice_trademark", "guide_ip", "logo", "privacy_text", "data_texts", "company_name",
           "units_mm", "ban_wording", "mailboxes", "urls_checked", "device_checks", "plugin_validate"]
# still open after the approvals of 2026-12-08 and the logo go of 2026-12-19 (common.APPROVED_GO): the gate
# must list each one
OPEN_GO = [k for k in AC10_GO if k not in common.APPROVED_GO]
APPROVED_REPO_URL = "https://github.com/%s/tye-mcp" % common.APPROVED["github_org"]
# "is licensed under the Apache License" (README.md, and the Apache License appendix in LICENSE); NOTICE
# says the name and logo "are not licensed under the Apache License", and that negative does not count
LICENCE_CLAIM_RE = re.compile(r"(?<!not )licensed\s+under\s+the\s+Apache\s+License", re.I)
TOOLS = ["tye_recipe_guide", "tye_check_recipe", "tye_build_step", "tye_list_builds"]
GUIDE = ["overview", "operations", "generators", "placement", "examples", "errors"]
A1_ENV = {"TYE_API_KEY": "${user_config.api_key}", "TYE_API_KEY_FILE": "",
          "TYE_OUTPUT_DIR": "${user_config.output_dir}", "TYE_PROXY": "${user_config.proxy}",
          "TYE_CA_FILE": "${user_config.ca_file}", "TYE_PYTHON": "${user_config.python_path}",
          "TYE_BASE_URL": "", "TYE_ALLOW_OTHER_BASE_URL": "", "TYE_HOST": "mcpb"}
MCPB_ENTRIES = sorted(["manifest.json", "LICENSE", "NOTICE", "CHANGELOG.md", "README.md", "icon.png",
                       "examples/bracket_holes_fillets.json", "examples/flange_bolt_circle.json",
                       "examples/shaft_keyway.json", "server/run_posix.sh", "server/tye_mcp_server.py"]
                      + ["server/guide/%s.md" % g for g in GUIDE])
GUI_HOSTS = ["claude_desktop_config.json", "cursor_mcp.json", "vscode_mcp.json", "windsurf_mcp_config.json",
             "zed_settings.json", "jetbrains_mcp.json", "cline_mcp_settings.json", "continue_tye.yaml"]
TERMINAL_HOSTS = ["claude_code.txt", "codex_config.toml", "gemini_settings.json", "copilot_mcp-config.json",
                  "antigravity_mcp_config.json"]
TOP_KEY = {"claude_desktop_config.json": "mcpServers", "cursor_mcp.json": "mcpServers", "vscode_mcp.json": "servers",
           "copilot_mcp-config.json": "mcpServers", "windsurf_mcp_config.json": "mcpServers",
           "zed_settings.json": "context_servers", "cline_mcp_settings.json": "mcpServers",
           "continue_tye.yaml": "mcpServers", "gemini_settings.json": "mcpServers",
           "antigravity_mcp_config.json": "mcpServers", "codex_config.toml": "mcp_servers",
           "jetbrains_mcp.json": "mcpServers"}
_TOOLS = {}
STATE = {}


def tool(name, root=None):
    """Load tools/<name>.py of a tree (default: the repository) by path; no bytecode is written."""
    root = root or common.PKG
    key = (root, name)
    if key not in _TOOLS:
        spec = importlib.util.spec_from_file_location("g1pkg_%s_%d" % (name, len(_TOOLS)),
                                                      os.path.join(root, "tools", name + ".py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _TOOLS[key] = mod
    return _TOOLS[key]


def rb(path):
    with open(path, "rb") as f:
        return f.read()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def copy_tree(dst):
    shutil.copytree(common.PKG, dst, ignore=shutil.ignore_patterns("_tmp", "__pycache__", ".git", "dist"))
    return dst


def run_build(src, dist, *args):
    """tools/build_release.py of that tree, in process. Returns (exit code, output)."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = tool("build_release", src).main(["--src", src, "--dist", dist] + list(args))
    return code, buf.getvalue()


@contextlib.contextmanager
def no_rebuild(src):
    """build() of the tools/build_release.py of src replaced, inside the with block only, by one that writes
    nothing and returns <dist root>/<version>: the folder that the draft build of setUpModule (or of the test)
    wrote. For the --draft --compare cases that check what compare() finds rather than the build: a real build
    of the same tree writes the same bytes again (G1_PKG_13 compares two builds), and costs seconds per case.
    main() runs as it is: the refusals, the "compare folder:" line, the names that the build writes and
    compare(). The cases about the build itself (G1_PKG_13 and G1_PKG_14) run real --draft --compare builds."""
    br = tool("build_release", src)
    real = br.build
    br.build = lambda src_, dist_root, mode, log: (0, os.path.join(dist_root, release_of(src_)["version"]))
    try:
        yield
    finally:
        br.build = real


def run_compare(folder, src=None, dist=None):
    """--draft --compare <folder> of build B (or of src and dist) under no_rebuild()."""
    src, dist = src or STATE["b"], dist or STATE["dist_b"]
    with no_rebuild(src):
        return run_build(src, dist, "--draft", "--compare", folder)


def after_build(test, out, own):
    """The output of a real --draft --compare run after the last line of its build, which must have passed."""
    mark = "RESULT PASS (draft build in %s)\n" % own
    test.assertIn(mark, out)
    return out.split(mark, 1)[1]


def release_of(src):
    return json.loads(rb(os.path.join(src, "release.json")).decode("ascii"))


def assets(src, dist):
    rel = release_of(src)
    v = rel["version"]
    d = os.path.join(dist, v)
    return {"dir": d, "v": v, "mcpb": os.path.join(d, "tye-mcp-%s.mcpb" % v),
            "noruntime": os.path.join(d, "tye-mcp-%s-noruntime.mcpb" % v),
            "uv": os.path.join(d, "tye-mcp-%s-uv-TRIAL.mcpb" % v),
            "plugin": os.path.join(d, "tye-mcp-%s-plugin.zip" % v),
            "whl": os.path.join(d, "tye_mcp-%s-py3-none-any.whl" % v),
            "sdist": os.path.join(d, "tye_mcp-%s.tar.gz" % v),
            "sums": os.path.join(d, "SHA256SUMS"), "links": os.path.join(d, "install-links.txt")}


def write_text(path, text):
    with open(path, "w", encoding="ascii", newline="\n") as f:
        f.write(text)


def write_release(src, rel):
    write_text(os.path.join(src, "release.json"), json.dumps(rel, indent=2) + "\n")


def reset_to_draft(src):
    """In a COPY: the draft values of release.json and LICENSE (spec 3.1 with the approvals of 2026-12-08). A
    no-op on a draft tree; on the release commit it gives back the draft state: release_date and plans_url are
    placeholders again and every owner_go entry outside common.APPROVED_GO is null, while the approved values
    (github_org, author_name, owner_go.licence and its LICENSE text) stay. LICENSE becomes the placeholder line
    only while owner_go.licence is null. Hand-written files are not touched."""
    rel = release_of(src)
    want = json.loads(json.dumps(rel))
    want.update({"release_date": "YYYY-MM-DD", "plans_url": "https://tylellm.com/PLANS-PAGE"})
    want["owner_go"] = dict((k, v if k in common.APPROVED_GO else None) for k, v in rel["owner_go"].items())
    if want != rel:
        write_release(src, want)
    lic = os.path.join(src, "LICENSE")
    if not want["owner_go"].get("licence") and LICENSE_LINE not in rb(lic).decode("ascii", "replace"):
        write_text(lic, LICENSE_LINE + "\n")
    return src


def fixture_logo(src):
    """A 512x512 test logo: the placeholder with one pixel changed (so it is not the placeholder)."""
    png = tool("png_tools", src)
    px = bytearray(png.placeholder(512))
    i = (256 * 512 + 256) * 4
    px[i] ^= 0x01
    with open(os.path.join(src, "assets", "icon-512.png"), "wb") as f:
        f.write(png.write_png(512, 512, bytes(px)))


def set_release_values(src):
    """Test-only values in a COPY of the tree (never in the repository) for what is still open:
    release_date, plans_url, each null owner_go entry (its note says "test fixture"), github_org and
    LICENSE only while they are placeholders, and a fixture logo only while owner_go.logo is null (with
    the logo go the logo file stays). The approved values stay as they are. Hand-written files are not
    touched."""
    rel = release_of(src)
    logo_open = not rel["owner_go"].get("logo")
    rel["release_date"] = "2026-12-31"
    rel["plans_url"] = "https://tylellm.com/plans"
    if PLACEHOLDER_RE.search(rel["github_org"].upper()):
        rel["github_org"] = "example-org"
    for k in list(rel["owner_go"]):
        if not rel["owner_go"][k]:
            rel["owner_go"][k] = {"date": "2026-12-08", "note": "test fixture only, not a real approval"}
    write_release(src, rel)
    lic = os.path.join(src, "LICENSE")
    if LICENSE_LINE.lower() in rb(lic).decode("ascii", "replace").lower():
        write_text(lic, "TEST FIXTURE LICENSE TEXT (not the real licence)\n")
    if logo_open:
        fixture_logo(src)


# any letter case; searched in the whole text, so a DRAFT marker split over two lines counts (at the line
# of its "<!--")
HAND_LEFT_RE = re.compile(r"OWNER-[A-Z]+|YYYY-MM(?:-DD)?|PLANS-PAGE|LicenseRef-Pending|<!--\s*DRAFT", re.I)
SKIP_FILES = {"release.json", "LICENSE"}


def hand_written_hits(src):
    """path:line of every line of a hand-written public file of the tree (all but tests/, tools/, the
    files that gen_files.py renders, by exact name, release.json and LICENSE) that holds a placeholder or a
    DRAFT marker. Written here without the gate's code, so G1_PKG_16 compares two independent scans."""
    rendered = set(tool("gen_files", src).outputs(src, "draft")[0])
    hits = set()
    for root, dirs, files in os.walk(src):
        top = os.path.relpath(root, src).replace(os.sep, "/")
        dirs[:] = [d for d in dirs if d not in ("_tmp", "__pycache__", ".git")
                   and not (top == "." and d in ("tests", "tools", "dist"))]
        for f in files:
            p = f if top == "." else top + "/" + f
            if p in SKIP_FILES or p in rendered or f.endswith(".png"):
                continue
            text = rb(os.path.join(root, f)).decode("ascii", "replace")
            for m in HAND_LEFT_RE.finditer(text):
                hits.add("%s:%d" % (p, text.count("\n", 0, m.start()) + 1))
    return sorted(hits)


def fill_hand_written(src):
    """What the release editor does by hand, done here on a COPY: each placeholder gets a test value and
    each DRAFT comment goes. OWNER-ORG becomes the github_org of release.json (example-org while that is a
    placeholder too)."""
    org = release_of(src)["github_org"]
    org = "example-org" if PLACEHOLDER_RE.search(org.upper()) else org
    for p in sorted(set(h.rsplit(":", 1)[0] for h in hand_written_hits(src))):
        path = os.path.join(src, *p.split("/"))
        t = rb(path).decode("ascii")
        t = re.sub(r"<!--\s*DRAFT.*?-->[ \t]*\n?", "", t, flags=re.S | re.I)
        for old, new in (("OWNER-ORG", org), ("PLANS-PAGE", "plans"), ("YYYY-MM-DD", "2026-12-31"),
                         ("YYYY-MM", "2026-12"), ("LicenseRef-Pending", "Apache-2.0")):
            t = re.sub(re.escape(old), new, t, flags=re.I)
        write_text(path, t)


def setUpModule():
    base = common.fresh_dir("g1pkg", create=True)
    STATE["base"] = base
    STATE["a"] = reset_to_draft(copy_tree(os.path.join(base, "a", "repo")))
    STATE["b"] = reset_to_draft(copy_tree(os.path.join(base, "b", "repo")))
    STATE["dist_a"] = os.path.join(base, "a", "dist")
    STATE["dist_b"] = os.path.join(base, "b", "dist")
    STATE["code_a"], STATE["log_a"] = run_build(STATE["a"], STATE["dist_a"], "--draft")
    STATE["code_b"], STATE["log_b"] = run_build(STATE["b"], STATE["dist_b"], "--draft")


def built():
    """Assets of build A; fails the calling test with the build log when a draft build failed."""
    for k in ("a", "b"):
        if STATE.get("code_" + k) != 0:
            raise AssertionError("--draft build %s failed:\n%s" % (k, STATE.get("log_" + k, "")[-3000:]))
    return assets(STATE["a"], STATE["dist_a"])


def zip_members(path):
    with zipfile.ZipFile(path) as z:
        return dict((n, z.read(n)) for n in z.namelist())


def hide_local_entry(data, local):
    """The zip data with local entries put before its first entry, and every central directory offset
    (and the end record's) moved past them: Python's zipfile still sees only the genuine entries."""
    e = len(data) - 22                                    # no archive comment
    size, off = struct.unpack("<II", data[e + 12:e + 20])
    cd, p = bytearray(data[off:off + size]), 0
    while p < len(cd):
        nlen, xlen, clen = struct.unpack("<HHH", cd[p + 28:p + 34])
        cd[p + 42:p + 46] = struct.pack("<I", struct.unpack("<I", cd[p + 42:p + 46])[0] + len(local))
        p += 46 + nlen + xlen + clen
    end = bytearray(data[e:])
    end[16:20] = struct.pack("<I", off + len(local))
    return local + data[:off] + bytes(cd) + bytes(end)


def end_record(total, cd_size, cd_off, comment_len=0):
    return struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, total, total, cd_size, cd_off, comment_len)


def zip_parts(data):
    """(local entries, central directory, entry count) of a zip with no archive comment."""
    e = len(data) - 22
    total, size, off = struct.unpack("<HII", data[e + 10:e + 20])
    return data[:off], data[off:off + size], total


def stored_entry(name, body, offset):
    """A stored local entry and its central record (mode 644) for a local header at offset."""
    nb, crc = name.encode("ascii"), zlib.crc32(body) & 0xFFFFFFFF
    local = struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, 0, 0, 0, 0x21, crc, len(body), len(body), len(nb), 0)
    central = struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, 0x031E, 20, 0, 0, 0, 0x21, crc, len(body), len(body),
                          len(nb), 0, 0, 0, 0, 0o100644 << 16, offset)
    return local + nb + body, central + nb


def second_end_record(data, name, where):
    """The genuine entries plus one more local entry, an outer central directory that names all of them
    and its end record, and a copy of the genuine central directory with a second end record that
    points at it: in the outer end record's comment (with one byte after it, so the outer record is
    the one that ends at the end of the file), in an MCPB signature block, or after the outer end
    record (ending at the end of the file). Python's zipfile reads the last end record, so it lists
    only the genuine entries; a local-header walk sees the extra one."""
    loc, cd, total = zip_parts(data)
    extra, cen = stored_entry(name, b"print('not the real server')\n", len(loc))
    head = loc + extra + cd + cen
    outer = end_record(total + 1, len(cd) + len(cen), len(loc) + len(extra))
    if where == "comment":
        inner = cd + end_record(total, len(cd), len(head) + 22) + b"\x00"
        return head + outer[:-2] + struct.pack("<H", len(inner)) + inner
    if where == "signature":
        payload = cd + end_record(total, len(cd), len(head) + 22 + 11 + 4)
        return head + outer + b"MCPB_SIG_V1" + struct.pack("<I", len(payload)) + payload + b"MCPB_SIG_END"
    return head + outer + cd + end_record(total, len(cd), len(head) + 22)


def patch_first_entry(data, local_flags=0, local_method=None, central_flags=0):
    """The zip data with bits set in the flags of the first local header and of its central record, or
    another method in the local header only."""
    out = bytearray(data)
    cd_off = len(zip_parts(data)[0])
    out[6:8] = struct.pack("<H", struct.unpack("<H", out[6:8])[0] | local_flags)
    if local_method is not None:
        out[8:10] = struct.pack("<H", local_method)
    out[cd_off + 8:cd_off + 10] = struct.pack("<H", struct.unpack("<H", out[cd_off + 8:cd_off + 10])[0] | central_flags)
    return bytes(out)


ZCEN, ZLOC = "<IHHHHHHIIIHHHHHII", "<IHHHHHIIIHH"
ZKEYS = ("made", "need", "flags", "method", "time", "date", "crc", "csize", "usize", "dstart", "iattr", "eattr")
LKEYS = ("lneed", "lflags", "lmethod", "ltime", "ldate", "lcrc", "lcsize", "lusize")


def zip_split(data):
    """The entries of a zip without an archive comment as dicts, for tampered copies (zip_join()): the central
    fields (ZKEYS), their local copies (LKEYS), name, extra and comment of the central record, lname and
    lextra of the local header, and body (the compressed bytes)."""
    total, cd_off = struct.unpack("<H", data[-12:-10])[0], struct.unpack("<I", data[-6:-2])[0]
    ents, p = [], cd_off
    for _ in range(total):
        c = struct.unpack(ZCEN, data[p:p + 46])
        loc = struct.unpack(ZLOC, data[c[16]:c[16] + 30])
        en = dict(zip(ZKEYS + LKEYS, c[1:10] + c[13:16] + loc[1:9]))
        q, s = p + 46, c[16] + 30
        en.update(name=data[q:q + c[10]], extra=data[q + c[10]:q + c[10] + c[11]],
                  comment=data[q + c[10] + c[11]:q + c[10] + c[11] + c[12]], lname=data[s:s + loc[9]],
                  lextra=data[s + loc[9]:s + loc[9] + loc[10]])
        en["body"] = data[s + loc[9] + loc[10]:s + loc[9] + loc[10] + loc[7]]
        ents.append(en)
        p = q + c[10] + c[11] + c[12]
    return ents


def zip_join(ents, disk=0, count=None):
    """A zip from zip_split() dicts: local entries from offset 0, the central directory, an end record."""
    loc, cen = bytearray(), bytearray()
    for en in ents:
        cen += struct.pack(ZCEN, 0x02014B50, *[en[k] for k in ZKEYS[:9]], len(en["name"]), len(en["extra"]),
                           len(en["comment"]), *[en[k] for k in ZKEYS[9:]], len(loc)) + en["name"] + en["extra"] + en["comment"]
        loc += struct.pack(ZLOC, 0x04034B50, *[en[k] for k in LKEYS], len(en["lname"]), len(en["lextra"]))
        loc += en["lname"] + en["lextra"] + en["body"]
    n = len(ents) if count is None else count
    return bytes(loc + cen) + struct.pack("<IHHHHIIH", 0x06054B50, disk, disk, n, n, len(cen), len(loc), 0)


def zip_edit(data, fn, *names):
    """zip_join() of the entries after fn(*entries called names) changed them in place."""
    ents = zip_split(data)
    fn(*[[e for e in ents if e["name"] == n.encode("ascii")][0] for n in names])
    return zip_join(ents)


def u7075(raw, name):
    """An Info-ZIP Unicode Path extra field (0x7075) that gives the raw name another name."""
    body = struct.pack("<BI", 1, zlib.crc32(raw)) + name.encode("ascii")
    return struct.pack("<HH", 0x7075, len(body)) + body


def raw_deflate(data, level=9):
    c = zlib.compressobj(level, zlib.DEFLATED, -15)
    return c.compress(data) + c.flush()


def sig_block(der):
    return b"MCPB_SIG_V1" + struct.pack("<I", len(der)) + der + b"MCPB_SIG_END"


def recompressed(data, level):
    """The archive with every deflate stream made again at another zlib level, as another zlib build (for
    example zlib-ng) may give it; every other byte that does not follow from the compressed sizes is kept
    (for a .tar.gz: the gzip header, CRC and size)."""
    if data[:2] == b"\x1f\x8b":
        d = zlib.decompressobj(-15)
        raw = d.decompress(data[10:])
        return data[:10] + raw_deflate(raw, level) + d.unused_data
    ents = zip_split(data)
    for en in ents:
        body = raw_deflate(zlib.decompress(en["body"], -15), level)
        en.update(body=body, csize=len(body), lcsize=len(body))
    return zip_join(ents)


def tar_header(h, **fields):
    """A tar header with fields (offset, bytes) put in and its checksum made again."""
    h = bytearray(h)
    for off, val in fields.values():
        h[off:off + len(val)] = val
    h[148:156] = b" " * 8
    h[148:156] = b"%06o\0 " % sum(h)
    return bytes(h)


def tar_rewrite(gz, fn):
    """The .tar.gz with fn(name, header, data with its padding) -> bytes applied to every member before the end
    marker, gzipped again with the same gzip header."""
    raw, out, p = zlib.decompressobj(-15).decompress(gz[10:]), [], 0
    while raw[p:p + 512] != bytes(512):
        h = raw[p:p + 512]
        n = -(-int(h[124:136].strip(b"\0 ") or b"0", 8) // 512) * 512 if h[156:157] != b"5" else 0
        out.append(fn(h[0:100].split(b"\0")[0].decode("ascii"), h, raw[p + 512:p + 512 + n]))
        p += 512 + n
    return regzip(gz[:10], b"".join(out) + raw[p:])


def regzip(head, raw):
    return head + raw_deflate(raw) + struct.pack("<II", zlib.crc32(raw), len(raw) & 0xFFFFFFFF)


def pax_header(key, value, typ=b"x", name=b"PaxHeader"):
    """A pax extended (x) or global (g) header with one record, and its data."""
    body = b" %s=%s\n" % (key, value)
    n = len(body) + 1
    while len(b"%d" % n) + len(body) != n:
        n = len(b"%d" % n) + len(body)
    data = b"%d" % n + body
    h = bytearray(512)
    h[0:len(name)], h[100:124], h[136:148] = name, b"0000644\0" + b"0000000\0" * 2, b"00000000000\0"
    h[124:136], h[156:157], h[257:265] = b"%011o\0" % len(data), typ, b"ustar\x0000"
    return tar_header(bytes(h)) + data + bytes(-len(data) % 512)


class TestMcpb(unittest.TestCase):
    def test_G1_PKG_01_extension_bundle(self):
        a = built()
        b = assets(STATE["b"], STATE["dist_b"])
        files = zip_members(a["mcpb"])
        self.assertEqual(sorted(files), MCPB_ENTRIES)                       # allowlist, nothing else
        with zipfile.ZipFile(a["mcpb"]) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(z.namelist()[0], "manifest.json")
            self.assertEqual((z.getinfo("server/run_posix.sh").external_attr >> 16) & 0o777, 0o755)
        for n, d in files.items():
            if not n.endswith(".png"):
                self.assertTrue(all(c < 128 for c in d), n)                   # ASCII text
                self.assertNotIn(b"\r", d, n)
            self.assertIsNone(KEY_SHAPE_RE.search(d), n)                       # no key literal
            self.assertNotIn(b"TEST_" + b"ONLY", d, n)
        m = json.loads(files["manifest.json"].decode("ascii"))
        v = a["v"]
        self.assertEqual((m["manifest_version"], m["name"], m["display_name"], m["version"]),
                         ("0.3", "tye-mcp", "tye CAD (local)", v))
        for k in ("homepage", "documentation", "support"):
            self.assertTrue(m[k].startswith("https://"), k)
        self.assertEqual(m["repository"]["type"], "git")
        self.assertTrue(m["repository"]["url"].startswith("https://github.com/"))
        self.assertEqual(m["support"], m["repository"]["url"] + "/issues")
        self.assertEqual(m["documentation"], m["repository"]["url"] + "#readme")
        self.assertNotIn("email", m["author"])
        self.assertEqual(m["author"]["url"], "https://tylellm.com")
        self.assertEqual(m["icon"], "icon.png")
        self.assertEqual(m["icons"], [{"src": "icon.png", "size": "512x512"}])
        self.assertEqual(struct.unpack(">II", files["icon.png"][16:24]), (512, 512))
        srv = m["server"]
        self.assertEqual((srv["type"], srv["entry_point"]), ("python", "server/tye_mcp_server.py"))
        mc = srv["mcp_config"]
        self.assertEqual((mc["command"], mc["args"]), ("python3", ["-I", "${__dirname}/server/tye_mcp_server.py"]))
        self.assertEqual(mc["env"], A1_ENV)
        po = mc["platform_overrides"]
        # no -3: Claude Desktop ran its own python.exe with these args (device check DC-2), and -I is valid
        # for py and for python alike
        self.assertEqual(po["win32"], {"command": "py", "args": ["-I", "${__dirname}/server/tye_mcp_server.py"]})
        for plat in ("darwin", "linux"):
            self.assertEqual(po[plat], {"command": "/bin/sh", "args": ["${__dirname}/server/run_posix.sh"]})
        self.assertEqual([t["name"] for t in m["tools"]], TOOLS)
        self.assertIs(m["tools_generated"], False)
        self.assertEqual(m["keywords"], ["cad", "step", "3d", "solid", "tye", "mcp"])
        # the values approved on 2026-12-08: the licence, the legal name and the GitHub organisation
        self.assertEqual(m["license"], common.APPROVED["license_spdx"])
        self.assertEqual(m["author"]["name"], common.APPROVED["author_name"])
        self.assertEqual(m["repository"]["url"], APPROVED_REPO_URL)
        self.assertEqual(m["privacy_policies"], ["https://tylellm.com/privacy"])
        self.assertEqual(m["compatibility"], {"platforms": ["win32", "darwin", "linux"],
                                              "runtimes": {"python": ">=3.10.0 <4.0.0"}})
        self.assertNotIn("localization", m)
        uc = m["user_config"]
        self.assertEqual(sorted(uc), ["api_key", "ca_file", "output_dir", "proxy", "python_path"])
        self.assertEqual([uc[k]["type"] for k in ("api_key", "output_dir", "proxy", "ca_file", "python_path")],
                         ["string", "directory", "string", "file", "file"])
        self.assertTrue(uc["api_key"]["sensitive"] and uc["api_key"]["required"] and uc["proxy"]["sensitive"])
        self.assertIn("User-Agent tye-mcp/%s." % v, m["long_description"])
        self.assertNotIn("not for distribution", m["long_description"])
        self.assertIn("tested with Python 3.12", m["long_description"])
        # the checker of build_mcpb accepts it; on a draft tree a draft fails the release checks by name, now
        # only on what is still open (the undated CHANGELOG entry and the placeholders left in hand-written
        # files); on the release commit (common.tree_mode() "release": the entry is dated and no placeholder
        # is left) the same files pass them, and an undated entry planted into a copy still fails them; the
        # approved licence, LICENSE text and the manifest itself pass them
        bm = tool("build_mcpb", STATE["a"])
        errors, warnings = [], []
        bm.check_tree(m, files, False, errors, warnings)
        self.assertEqual(errors, [])
        errors = []
        bm.check_tree(m, files, False, errors, [], release=True)
        if common.tree_mode() == "draft":
            self.assertTrue(any("CHANGELOG.md: undated entry" in e and "YYYY-" in e for e in errors), errors)
        else:
            self.assertEqual(errors, [])
            planted = dict(files)
            planted["CHANGELOG.md"] = b"## [9.9.9] - YYYY-MM-DD\n\n" + files["CHANGELOG.md"]
            errors = []
            bm.check_tree(m, planted, False, errors, [], release=True)
            self.assertTrue(any("CHANGELOG.md: undated entry" in e and "YYYY-" in e for e in errors), errors)
        self.assertFalse([e for e in errors if "LicenseRef-Pending" in e or "LICENSE:" in e
                          or e.startswith("manifest.json:")], errors)
        # refused mutations
        for mutate, word in ((lambda mm: mm["icons"][0].__setitem__("size", "256x256"), "PNG header"),
                             (lambda mm: mm.__setitem__("support", "http://example.com"), "support"),
                             (lambda mm: mm["server"]["mcp_config"]["env"].__setitem__("TYE_HOST", "x"), "TYE_HOST"),
                             (lambda mm: mm["server"]["mcp_config"]["env"].__setitem__("TYE_PROXY", "gx_" + "TEST_ONLY_mutation"),
                              "API key"),
                             (lambda mm: mm["user_config"].pop("ca_file"), "ca_file"),
                             (lambda mm: mm["server"]["mcp_config"]["platform_overrides"]["win32"]["args"].insert(0, "-3"),
                              "device check DC-2")):
            bad = json.loads(json.dumps(m))
            mutate(bad)
            errors = []
            bm.check_tree(bad, files, False, errors, [])
            self.assertTrue(any(word in e for e in errors), (word, errors))
        small = dict(files)
        small["icon.png"] = tool("png_tools", STATE["a"]).placeholder_png(128)
        errors = []
        bm.check_tree(m, small, False, errors, [])
        self.assertTrue(any("at least 256x256" in e for e in errors), errors)
        # size budget, reproducible bytes, the release build has no placeholder
        self.assertLessEqual(len(files["server/tye_mcp_server.py"]), 245760)
        for k in ("mcpb", "noruntime", "uv", "plugin", "whl", "sdist", "sums", "links"):
            self.assertEqual(rb(a[k]), rb(b[k]), k)
        rel_files = release_build()
        rm = json.loads(rel_files["manifest.json"].decode("ascii"))
        self.assertEqual(rm["license"], release_of(STATE["release_src"])["license_spdx"])
        for n, d in rel_files.items():
            if not n.endswith(".png"):
                text = d.decode("ascii")
                self.assertIsNone(re.search(r"@@[A-Z0-9_]+@@|OWNER-ORG|PLANS-PAGE|LicenseRef-Pending|<!--\s*DRAFT",
                                            text), n)
        self.assertIsNone(PLACEHOLDER_RE.search(rel_files["manifest.json"].decode("ascii")))

    def test_G1_PKG_02_uv_trial_bundle(self):
        a = built()
        self.assertIn("TRIAL", os.path.basename(a["uv"]))
        files = zip_members(a["uv"])
        m = json.loads(files["manifest.json"].decode("ascii"))
        self.assertEqual(m["manifest_version"], "0.4")
        self.assertEqual(m["server"]["type"], "uv")
        self.assertEqual(m["server"]["entry_point"], "src/tye_mcp/tye_mcp_server.py")
        mc = m["server"]["mcp_config"]
        self.assertEqual(mc["command"], "uv")
        self.assertEqual(mc["args"], ["run", "--directory", "${__dirname}", "src/tye_mcp/tye_mcp_server.py"])
        self.assertEqual(mc["env"]["TYE_HOST"], "mcpb")
        self.assertNotIn("platform_overrides", mc)
        py = files["pyproject.toml"].decode("ascii")
        self.assertIsNone(re.search(r"^\s*\[build-system\]", py, re.M))
        self.assertRegex(py, r"(?m)^\[tool\.uv\]\npackage = false$")
        self.assertIn('requires-python = ">=3.10"', py)
        if tomllib is not None:
            t = tomllib.loads(py)
            self.assertEqual(t["tool"]["uv"]["package"], False)
            self.assertEqual(t["project"]["dependencies"], [])
        self.assertFalse([n for n in files if n.startswith(("server/lib", "server/venv", ".venv"))])
        for n in ["src/tye_mcp/tye_mcp_server.py", "src/tye_mcp/__init__.py"] + ["src/tye_mcp/guide/%s.md" % g for g in GUIDE]:
            self.assertEqual(files[n], rb(os.path.join(STATE["a"], *n.split("/"))), n)
        errors = []
        tool("build_mcpb", STATE["a"]).check_tree(m, files, False, errors, [], uv=True)
        self.assertEqual(errors, [])
        nr = json.loads(zip_members(a["noruntime"])["manifest.json"].decode("ascii"))
        self.assertNotIn("runtimes", nr["compatibility"])


def release_build():
    """A --release build of a third copy with test-only release values; returns its bundle members."""
    if "release_files" in STATE:
        return STATE["release_files"]
    if "release_error" in STATE:
        raise AssertionError(STATE["release_error"])
    src = copy_tree(os.path.join(STATE["base"], "r", "repo"))
    if common.tree_mode() == "draft":
        set_release_values(src)            # what the release approvals set
        fill_hand_written(src)             # what the release editor changes by hand
    dist = os.path.join(STATE["base"], "r", "dist")
    code, log = run_build(src, dist, "--release")
    STATE["release_log"] = log
    if code != 0:
        STATE["release_error"] = "--release build of a release-ready copy failed:\n" + log[-3000:]
        raise AssertionError(STATE["release_error"])
    STATE["release_files"] = zip_members(assets(src, dist)["mcpb"])
    STATE["release_src"], STATE["release_dist"] = src, dist
    return STATE["release_files"]


class TestPluginAndMarketplace(unittest.TestCase):
    def plugin_dir(self):
        return os.path.join(common.PKG, "plugins", "tye-mcp")

    def test_G1_PKG_03_plugin_folder(self):
        base = self.plugin_dir()
        files = {}
        for root, dirs, names in os.walk(base):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for n in names:
                p = os.path.join(root, n)
                files[os.path.relpath(p, base).replace(os.sep, "/")] = rb(p)
        self.assertLessEqual(len(files), 512)
        for n, d in files.items():
            self.assertNotIn(n.split("/")[0], ("hooks", "bin"), n)
            self.assertFalse(n.endswith(".mcpb") or n.endswith(".gitattributes"), n)
            if not n.endswith(".png"):
                self.assertLess(len(d), 256 * 1024, n)
                self.assertTrue(all(c < 128 for c in d) and b"\r" not in d, n)
        for p in (os.path.join(common.PKG, ".gitattributes"), os.path.join(common.PKG, "plugins", ".gitattributes")):
            self.assertFalse(os.path.exists(p), p)
        pj = json.loads(files[".claude-plugin/plugin.json"].decode("ascii"))
        want_types = {"name": str, "displayName": str, "version": str, "description": str, "author": dict,
                      "homepage": str, "repository": str, "license": str, "keywords": list, "icon": str,
                      "documentationUrl": str, "supportUrl": str, "privacyPolicyUrl": str,
                      "termsOfServiceUrl": str, "network": dict, "userConfig": dict}
        self.assertEqual(sorted(pj), sorted(want_types))
        for k, t in want_types.items():
            self.assertIsInstance(pj[k], t, k)
        self.assertNotIn("engines", pj)
        self.assertEqual(pj["name"], "tye-mcp")
        self.assertEqual(pj["network"], {"hosts": ["tylellm.com"]})
        self.assertEqual(pj["icon"], "./assets/icon.png")
        self.assertIn("assets/icon.png", files)
        self.assertEqual(pj["privacyPolicyUrl"], "https://tylellm.com/privacy")
        self.assertEqual(pj["termsOfServiceUrl"], "https://tylellm.com/terms")
        uc = pj["userConfig"]
        self.assertEqual(sorted(uc), ["api_key", "ca_file", "output_dir", "proxy"])
        self.assertTrue(uc["api_key"]["sensitive"] and uc["api_key"]["required"])
        self.assertTrue(uc["proxy"]["sensitive"])
        self.assertEqual(uc["proxy"].get("default"), "off")
        mcp = json.loads(files[".mcp.json"].decode("ascii"))["mcpServers"]["tye"]
        self.assertEqual(mcp["command"], "python3")
        self.assertEqual(mcp["args"][0], "-I")
        for arg in mcp["args"][1:]:
            self.assertTrue(arg.startswith("${CLAUDE_PLUGIN_ROOT}/"), arg)
        self.assertEqual(mcp["args"][1], "${CLAUDE_PLUGIN_ROOT}/server/tye_mcp_server.py")
        env = mcp["env"]
        for k, v in (("TYE_API_KEY_FILE", ""), ("TYE_BASE_URL", ""), ("TYE_ALLOW_OTHER_BASE_URL", ""),
                     ("TYE_HOST", "claude-plugin"), ("TYE_BUILD_TIMEOUT_S", "120"),
                     ("TYE_API_KEY", "${user_config.api_key}"), ("TYE_OUTPUT_DIR", "${user_config.output_dir}"),
                     ("TYE_PROXY", "${user_config.proxy}"), ("TYE_CA_FILE", "${user_config.ca_file}")):
            self.assertEqual(env.get(k), v, k)
        self.assertNotIn("TYE_STATE_DIR", env)
        self.assertEqual(mcp["timeout"], 150000)
        readme = files["README.md"].decode("ascii")
        self.assertGreaterEqual(len(readme.split()), 40)
        self.assertIn("https://tylellm.com/cad/step", readme)
        first = readme.split("\n## ", 2)
        self.assertIn("Windows", first[1].split("\n", 1)[0])          # the first section is the Windows one
        self.assertIn("Python install manager", first[1])
        for word in ("telemetry", "claude.ai chat", "Cowork", "tye-mcp/%s" % pj["version"]):
            self.assertIn(word, readme)
        self.assertIn("LICENSE", files)
        self.assertEqual(files["LICENSE"], rb(os.path.join(common.PKG, "LICENSE")))
        if os.path.exists(os.path.join(common.PKG, "NOTICE")):
            self.assertEqual(files["NOTICE"], rb(os.path.join(common.PKG, "NOTICE")))
        # byte copies of src (drift check: run tools/gen_files.py after changing src)
        self.assertEqual(files["server/tye_mcp_server.py"], rb(os.path.join(common.SRC, "tye_mcp_server.py")))
        for g in GUIDE:
            self.assertEqual(files["server/guide/%s.md" % g], rb(os.path.join(common.GUIDE, g + ".md")), g)
        skill = files["skills/tye-cad/SKILL.md"].decode("ascii")
        self.assertTrue(skill.startswith("---\nname: tye-cad\ndescription: Use when the user asks for a 3D CAD part"))
        self.assertLessEqual(len(skill.splitlines()), 125)
        for word in ("[PAUSED_LOCAL]", "[ADDRESS_BLOCKED]", "[RATE_LIMITED]", "[UNREACHABLE]", "[OP_NOT_ALLOWED]",
                     "[NO_KEY]", "[AUTH_EXPIRED]", "/plugin configure", "25.4 mm", "Latin letters", "Cowork",
                     "The AI app never needs to see the key; do not paste it into the chat."):
            self.assertIn(word, skill)
        for cmd in ("design-part", "list-builds", "setup"):
            text = files["commands/%s.md" % cmd].decode("ascii")
            self.assertTrue(text.startswith("---\ndescription: "), cmd)
        self.assertIn("$ARGUMENTS", files["commands/design-part.md"].decode("ascii"))
        self.assertIn("tye_list_builds", files["commands/list-builds.md"].decode("ascii"))
        setup = files["commands/setup.md"].decode("ascii")
        self.assertIn("The AI app never needs to see the key; do not paste it into the chat.", setup)
        self.assertLess(setup.index("Windows"), setup.index("macOS"))

    def test_G1_PKG_04_marketplace(self):
        raw = rb(os.path.join(common.PKG, ".claude-plugin", "marketplace.json"))
        self.assertTrue(all(c < 128 for c in raw))
        mk = json.loads(raw.decode("ascii"))
        self.assertEqual(mk["name"], "tye")
        self.assertIsNone(re.match(r"^(claude|anthropic)", mk["name"], re.I))
        self.assertTrue(mk["owner"]["name"])
        self.assertEqual(len(mk["plugins"]), 1)
        entry = mk["plugins"][0]
        self.assertEqual(entry["name"], "tye-mcp")
        self.assertNotIn("version", entry)
        self.assertTrue(entry["source"].startswith("./"))
        src = os.path.join(common.PKG, *entry["source"][2:].split("/"))
        self.assertTrue(os.path.isfile(os.path.join(src, ".claude-plugin", "plugin.json")), src)


class TestPython(unittest.TestCase):
    def test_G1_PKG_05_wheel(self):
        a = built()
        b = assets(STATE["b"], STATE["dist_b"])
        self.assertEqual(os.path.basename(a["whl"]), "tye_mcp-%s-py3-none-any.whl" % a["v"])
        self.assertEqual(rb(a["whl"]), rb(b["whl"]))                                # reproducible
        di = "tye_mcp-%s.dist-info/" % a["v"]
        with zipfile.ZipFile(a["whl"]) as z:
            names = z.namelist()
            data = dict((n, z.read(n)) for n in names)
            infos = dict((n, z.getinfo(n)) for n in names)
        body = [n for n in names if not n.startswith(di)]
        meta = [n for n in names if n.startswith(di)]
        self.assertEqual(names, body + meta)
        self.assertEqual(body, sorted(body))
        self.assertEqual(meta[-1], di + "RECORD")
        self.assertEqual(meta[:-1], sorted(meta[:-1]))
        self.assertEqual(sorted(body), sorted(["tye_mcp/__init__.py", "tye_mcp/__main__.py", "tye_mcp/tye_mcp_server.py"]
                                              + ["tye_mcp/guide/%s.md" % g for g in GUIDE]))
        self.assertEqual(sorted(meta), sorted(di + n for n in ("METADATA", "WHEEL", "entry_points.txt", "RECORD",
                                                                 "licenses/LICENSE", "licenses/NOTICE")))
        self.assertFalse([n for n in names if n.endswith((".pyc", ".pyo")) or "__pycache__" in n])
        for n, zi in infos.items():
            self.assertEqual(zi.external_attr >> 16, 0o644, n)
            self.assertEqual(zi.compress_type, zipfile.ZIP_DEFLATED, n)
        rows = data[di + "RECORD"].decode("ascii").splitlines()
        self.assertEqual(rows[-1], di + "RECORD,,")
        self.assertEqual(len(rows), len(names))
        for row in rows[:-1]:
            path, h, size = row.split(",")
            want = base64.urlsafe_b64encode(hashlib.sha256(data[path]).digest()).rstrip(b"=").decode("ascii")
            self.assertEqual((h, int(size)), ("sha256=" + want, len(data[path])), path)
        md = data[di + "METADATA"].decode("ascii")
        head, _, body_text = md.partition("\n\n")
        lines = head.splitlines()
        self.assertEqual(lines[0], "Metadata-Version: 2.4")
        self.assertIn("Name: tye-mcp", lines)
        self.assertIn("Version: %s" % a["v"], lines)
        self.assertIn("License-Expression: %s" % common.APPROVED["license_spdx"], lines)
        self.assertIn("Author: %s" % common.APPROVED["author_name"], lines)
        self.assertIn("Project-URL: Source, %s" % APPROVED_REPO_URL, lines)
        self.assertEqual([x for x in lines if x.startswith("License-File:")], ["License-File: LICENSE", "License-File: NOTICE"])
        self.assertFalse([x for x in lines if x.startswith("License:")])
        self.assertFalse([x for x in lines if x.startswith("Classifier: License")])
        self.assertIn("Requires-Python: >=3.10", lines)
        self.assertIn("Description-Content-Type: text/markdown", lines)
        self.assertIn("<!-- mcp-name: com.tylellm/tye-mcp -->", body_text)
        # the long description is README.md with each relative link made absolute (PyPI shows it on
        # pypi.org, where a relative link gives 404): <repository>/blob/v<version>/<path>
        readme = rb(os.path.join(STATE["a"], "README.md")).decode("ascii")
        repo_url = tool("gen_files", STATE["a"]).values(release_of(STATE["a"]), "draft")["REPO_URL"]
        prefix = "%s/blob/v%s/" % (repo_url, a["v"])
        self.assertNotIn(prefix, readme)
        self.assertEqual(body_text.replace(prefix, ""), readme)
        targets = re.findall(r"\]\(([^)\s]+)\)", body_text)
        relative = [x for x in re.findall(r"\]\(([^)\s]+)\)", readme) if not re.match(r"^([A-Za-z][\w+.-]*:|#|/)", x)]
        self.assertGreater(len(relative), 0)
        self.assertEqual([x for x in targets if not re.match(r"^([A-Za-z][\w+.-]*:|#|/)", x)], [])
        self.assertEqual(len([x for x in targets if x.startswith(prefix)]), len(relative))
        self.assertIn("](%sQUICKSTART.md)" % prefix, body_text)
        self.assertEqual(data[di + "WHEEL"].decode("ascii"),
                         "Wheel-Version: 1.0\nGenerator: tye-mcp-build %s\nRoot-Is-Purelib: true\nTag: py3-none-any\n" % a["v"])
        self.assertEqual(data[di + "entry_points.txt"].decode("ascii"),
                         "[console_scripts]\ntye-mcp = tye_mcp.tye_mcp_server:cli\n")
        self.assertEqual(data["tye_mcp/tye_mcp_server.py"], rb(os.path.join(STATE["a"], "src", "tye_mcp", "tye_mcp_server.py")))

    def test_G1_PKG_05_long_description_link_forms(self):
        # the PyPI long description: every link form gets an absolute target (/raw/ for an image), the
        # wheel check finds a relative target of every form, and a target with a .. part stops the build
        built()
        bd = tool("build_dist", STATE["a"])
        repo, v = "https://github.com/example-org/tye-mcp", "0.2.0"
        blob, raw = "%s/blob/v%s/" % (repo, v), "%s/raw/v%s/" % (repo, v)
        forms = [
            ("[plain](docs/FAQ.md)", "[plain](%sdocs/FAQ.md)" % blob),
            ("[dot](./QUICKSTART.md#top)", "[dot](%sQUICKSTART.md#top)" % blob),
            ('[titled](docs/FAQ.md "The FAQ")', '[titled](%sdocs/FAQ.md "The FAQ")' % blob),
            ("[single](docs/network.md 'Network')", "[single](%sdocs/network.md 'Network')" % blob),
            ('[angle](<docs/python.md> "Python")', '[angle](<%sdocs/python.md> "Python")' % blob),
            ("![logo](assets/icon-512.png)", "![logo](%sassets/icon-512.png)" % raw),
            ('![logo](assets/icon-400.png "Logo")', '![logo](%sassets/icon-400.png "Logo")' % raw),
            ("[![badge](assets/icon-400.png)](docs/errors.md)",
             "[![badge](%sassets/icon-400.png)](%sdocs/errors.md)" % (raw, blob)),
            ('  [data]: docs/DATA.md "Data"', '  [data]: %sdocs/DATA.md "Data"' % blob),
            ("[picture]: assets/icon-512.png", "[picture]: %sassets/icon-512.png" % raw),
            ('<a href="docs/VERIFY.md">verify</a>', '<a href="%sdocs/VERIFY.md">verify</a>' % blob),
            ("<img alt='icon' src='assets/icon-400.png'>", "<img alt='icon' src='%sassets/icon-400.png'>" % raw),
            ('<A HREF="SUPPORT.md">support</A>', '<A HREF="%sSUPPORT.md">support</A>' % blob)]
        kept = ["[web](https://example.com/a)", "[anchor](#trust)", "[root](/abs)", "[mail](mailto:hello@tylellm.com)",
                '<a href="https://example.com/b">web</a>', "[^1]: a footnote, not a link"]
        text = "\n".join([f for f, _ in forms] + kept) + "\n"
        want = "\n".join([w for _, w in forms] + kept) + "\n"
        self.assertEqual(bd.absolute_links(text, repo, v), want)
        self.assertEqual(len(bd.link_problems(text)), 14)               # one per relative target
        for f, _ in forms:
            self.assertEqual(len(bd.link_problems(f)), 2 if "badge" in f else 1, f)
        self.assertEqual(bd.link_problems(want), [])
        self.assertEqual(bd.link_problems("![logo](%sassets/icon-512.png)" % blob),
                         ["an image link to a /blob/ page (%sassets/icon-512.png); use /raw/" % blob])
        for up in ("[up](../outside.md)", '<a href="docs/../README.md">up</a>', "[up]: ../outside.md"):
            self.assertEqual(bd.absolute_links(up, repo, v), up)       # left as it is, and refused below
            self.assertEqual(len(bd.link_problems(up)), 1, up)
        # a build of a copy whose README uses every form: the wheel check passes, and the long description
        # (and the sdist README) has no relative target
        src = copy_tree(os.path.join(STATE["base"], "links", "repo"))
        readme = os.path.join(src, "README.md")
        write_text(readme, rb(readme).decode("ascii") + "\n" + text)
        out = os.path.join(STATE["base"], "links", "out")
        paths, errors, _warnings = tool("build_dist", src).build(src, out, "draft")
        self.assertEqual(errors, [])
        rel = release_of(src)
        errors = []
        tool("build_release", src).check_wheel(paths[0], rel["version"], errors)
        self.assertEqual(errors, [])
        with zipfile.ZipFile(paths[0]) as z:
            desc = z.read("tye_mcp-%s.dist-info/METADATA" % rel["version"]).decode("ascii").partition("\n\n")[2]
        prefix = tool("gen_files", src).values(rel, "draft")["REPO_URL"]
        self.assertIn("![logo](%s/raw/v%s/assets/icon-512.png)" % (prefix, rel["version"]), desc)
        self.assertIn('[titled](%s/blob/v%s/docs/FAQ.md "The FAQ")' % (prefix, rel["version"]), desc)
        self.assertEqual(tool("build_dist", src).link_problems(desc), [])
        # a target with a .. part stops the build
        write_text(readme, rb(readme).decode("ascii") + "[up](../outside.md)\n")
        paths, errors, _warnings = tool("build_dist", src).build(src, out, "draft")
        self.assertEqual(paths, [])
        self.assertEqual(errors, ["README.md: the link target ../outside.md has a .. part; on PyPI it would point "
                                  "outside the repository (use a path from the repository folder)"])

    def test_G1_PKG_06_wheel_runs_the_protocol_build_and_limits_tests(self):
        a = built()
        target = common.fresh_dir("wheel-unpacked", create=True)
        with zipfile.ZipFile(a["whl"]) as z:
            for n in z.namelist():
                if n.endswith("/"):
                    continue
                p = os.path.join(target, *n.split("/"))
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, "wb") as f:
                    f.write(z.read(n))
        server = os.path.join(target, "tye_mcp", "tye_mcp_server.py")
        # guide topics load from the unpacked guide/ (through stdio_client, guard in argv, loopback base)
        s = ServerProcess("http://127.0.0.1:9", name="wheel-guide",
                          argv=[sys.executable, "-I", common.GUARDED, server])
        try:
            s.init()
            for g in GUIDE:
                r = s.call("tye_recipe_guide", {"topic": g})["result"]
                self.assertFalse(r.get("isError"), result_text(r)[:300])
                page = rb(os.path.join(target, "tye_mcp", "guide", g + ".md")).decode("ascii").rstrip("\n")
                self.assertGreater(len(page), 200, g)
                self.assertTrue(result_text(r).startswith(page + "\n\n"), g)      # the unpacked guide file
        finally:
            s.stop()
        # the protocol, build and limits modules again, against the unpacked server (child test run)
        env = dict((k, v) for k, v in os.environ.items() if k not in ("TYE_TEST_TMP",))
        env["TYE_TEST_SERVER"] = server
        p = subprocess.run([sys.executable, "-I", os.path.join(common.HERE, "run_tests.py"), "test_[bpl]*.py"],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd=common.HERE,
                           timeout=900)
        out = p.stdout.decode("utf-8", "replace")
        self.assertEqual(p.returncode, 0, out[-4000:])
        self.assertIn("RESULT: PASS", out)
        ran = re.search(r"tests run: (\d+), failures: 0, errors: 0", out)
        self.assertTrue(ran and int(ran.group(1)) > 0, out[-2000:])
        for mod in ("test_protocol", "test_build", "test_limits"):
            self.assertIn("(%s." % mod, out, mod)

    def test_G1_PKG_07_sdist(self):
        a = built()
        b = assets(STATE["b"], STATE["dist_b"])
        raw = rb(a["sdist"])
        self.assertEqual(raw, rb(b["sdist"]))                                       # reproducible
        rel = release_of(STATE["a"])
        epoch = tool("gen_files", STATE["a"]).fixed_time_epoch(tool("gen_files", STATE["a"]).fixed_date(
            rel, tool("gen_files", STATE["a"]).server_facts(STATE["a"]), "draft"))
        self.assertEqual(raw[:2], b"\x1f\x8b")
        self.assertEqual(struct.unpack("<I", raw[4:8])[0], epoch)                   # fixed gzip mtime
        self.assertEqual(raw[3] & 0x08, 0)                                          # no file name field
        tar = gzip.decompress(raw)
        self.assertEqual(tar[257:265], b"ustar\x0000")                              # POSIX (pax) header
        top = "tye_mcp-%s" % a["v"]
        with tarfile.open(a["sdist"], "r:gz") as t:
            members = t.getmembers()
            names = [m.name for m in members]
            self.assertEqual(names, sorted(names))
            self.assertEqual(set(n.split("/")[0] for n in names), {top})
            for m in members:
                self.assertEqual((m.uid, m.gid, m.uname, m.gname, m.mtime), (0, 0, "", "", epoch), m.name)
                self.assertEqual(m.mode, 0o755 if m.isdir() else 0o644, m.name)
                self.assertTrue(m.isdir() or m.isfile(), m.name)
            files = sorted(m.name[len(top) + 1:] for m in members if m.isfile())
            want = sorted(["PKG-INFO", "pyproject.toml", "README.md", "LICENSE", "NOTICE", "CHANGELOG.md",
                           "src/tye_mcp/__init__.py", "src/tye_mcp/__main__.py", "src/tye_mcp/tye_mcp_server.py"]
                          + ["src/tye_mcp/guide/%s.md" % g for g in GUIDE]
                          + ["examples/recipes/%s.json" % r for r in ("bracket_holes_fillets", "flange_bolt_circle",
                                                                      "shaft_keyway")])
            self.assertEqual(files, want)
            pkg_info = t.extractfile(top + "/PKG-INFO").read()
            pyproject = t.extractfile(top + "/pyproject.toml").read().decode("ascii")
            sd_readme = t.extractfile(top + "/README.md").read()
        with zipfile.ZipFile(a["whl"]) as z:
            self.assertEqual(pkg_info, z.read("tye_mcp-%s.dist-info/METADATA" % a["v"]))
        # pyproject says readme = "README.md": the sdist's README.md is the PKG-INFO description, so a
        # wheel built from the sdist gets the same Description
        self.assertEqual(sd_readme, pkg_info.partition(b"\n\n")[2])
        if hasattr(tarfile, "data_filter"):
            out = common.fresh_dir("sdist-x", create=True)
            with tarfile.open(a["sdist"], "r:gz") as t:
                t.extractall(out, filter="data")
            self.assertTrue(os.path.isfile(os.path.join(out, top, "src", "tye_mcp", "tye_mcp_server.py")))
        if tomllib is None:
            self.skipTest("tomllib needs Python 3.11 (the rest of this case passed)")
        t = tomllib.loads(pyproject)
        self.assertEqual(t["project"]["version"], a["v"])
        self.assertEqual(t["project"]["license"], common.APPROVED["license_spdx"])
        self.assertEqual(t["project"]["authors"], [{"name": common.APPROVED["author_name"]}])
        self.assertEqual(t["project"]["urls"]["Source"], APPROVED_REPO_URL)
        self.assertEqual(t["project"]["license-files"], ["LICENSE", "NOTICE"])
        self.assertEqual(t["project"]["scripts"], {"tye-mcp": "tye_mcp.tye_mcp_server:cli"})
        self.assertEqual(t["project"]["requires-python"], ">=3.10")
        self.assertEqual(t["project"]["dependencies"], [])
        self.assertEqual(t["build-system"]["build-backend"], "flit_core.buildapi")
        # core metadata: PKG-INFO has no Dynamic field, so every field must be what a backend derives
        # from this pyproject [project] table (a wheel built from the sdist must match the sdist)
        p = t["project"]
        self.assertNotIn("dynamic", p)
        self.assertEqual(p["readme"], "README.md")
        head = pkg_info.decode("ascii").partition("\n\n")[0].splitlines()
        want = ["Metadata-Version: 2.4", "Name: " + p["name"], "Version: " + p["version"],
                "Summary: " + p["description"], "Author: " + p["authors"][0]["name"],
                "License-Expression: " + p["license"], "Requires-Python: " + p["requires-python"],
                "Keywords: " + ",".join(p["keywords"]), "Description-Content-Type: text/markdown"]
        want += ["License-File: " + f for f in p["license-files"]]
        want += ["Project-URL: %s, %s" % (k, u) for k, u in p["urls"].items()]
        want += ["Classifier: " + c for c in p.get("classifiers", [])]
        self.assertEqual(sorted(head), sorted(want))
        self.assertEqual(sorted(p["urls"]), ["Changelog", "Documentation", "Homepage", "Issues", "Source"])
        self.assertEqual(len(p.get("classifiers", [])), 5)


class TestRegistryAndHosts(unittest.TestCase):
    def test_G1_PKG_08_server_json(self):
        a = built()
        sj = json.loads(rb(os.path.join(STATE["a"], "server.json")).decode("ascii"))
        self.assertEqual(sj["$schema"], "https://static.modelcontextprotocol.io/schemas/2025-12-11/server.schema.json")
        self.assertRegex(sj["name"], r"^[a-zA-Z0-9.-]+/[a-zA-Z0-9._-]+$")
        self.assertEqual(sj["name"], "com.tylellm/tye-mcp")
        self.assertTrue(1 <= len(sj["description"]) <= 100)
        self.assertLessEqual(len(sj["title"]), 100)
        self.assertEqual(sj["version"], a["v"])
        for p in sj["packages"]:                                                  # versions, not ranges
            if "version" in p:
                self.assertRegex(p["version"], r"^\d+\.\d+\.\d+$")
        pypi = [p for p in sj["packages"] if p["registryType"] == "pypi"][0]
        self.assertEqual((pypi["identifier"], pypi["version"], pypi["runtimeHint"]), ("tye-mcp", a["v"], "uvx"))
        self.assertEqual(sorted(e["name"] for e in pypi["environmentVariables"]),
                         ["TYE_API_KEY", "TYE_API_KEY_FILE", "TYE_OUTPUT_DIR"])
        mcpb = [p for p in sj["packages"] if p["registryType"] == "mcpb"][0]
        self.assertRegex(mcpb["identifier"], r"^https://github\.com/[^/]+/[^/]+/releases/download/v%s/" % re.escape(a["v"]))
        self.assertIn("mcp", mcpb["identifier"])
        self.assertTrue(mcpb["identifier"].endswith("/" + os.path.basename(a["mcpb"])))
        self.assertRegex(mcpb["fileSha256"], r"^[0-9a-f]{64}$")
        self.assertEqual(mcpb["fileSha256"], sha(rb(a["mcpb"])))
        for icon in sj["icons"]:
            self.assertTrue(icon["src"].startswith("https://") and len(icon["src"]) <= 255)
            self.assertTrue(icon["src"].endswith("/v%s/assets/icon-512.png" % a["v"]))

    def test_G1_PKG_09_gemini_extension(self):
        g = json.loads(rb(os.path.join(common.PKG, "gemini-extension.json")).decode("ascii"))
        self.assertEqual(sorted(g), ["description", "mcpServers", "name", "settings", "version"])
        self.assertEqual(g["name"], "tye-mcp")
        srv = g["mcpServers"]["tye"]
        self.assertEqual(srv["command"], "python3")
        self.assertEqual(srv["args"][0], "-I")
        self.assertTrue(srv["args"][1].startswith("${extensionPath}/"))
        path = srv["args"][1][len("${extensionPath}/"):]
        self.assertTrue(os.path.isfile(os.path.join(common.PKG, *path.split("/"))), path)
        env = srv["env"]
        for k in ("TYE_API_KEY", "TYE_API_KEY_FILE", "TYE_OUTPUT_DIR", "TYE_PROXY", "TYE_CA_FILE"):
            self.assertEqual(env[k], "$" + k)
        for k, v in (("TYE_BASE_URL", ""), ("TYE_ALLOW_OTHER_BASE_URL", ""), ("TYE_HOST", "gemini-extension"),
                     ("TYE_BUILD_TIMEOUT_S", "120")):
            self.assertEqual(env[k], v, k)
        self.assertEqual(srv["timeout"], 150000)
        settings = dict((s["envVar"], s) for s in g["settings"])
        # A8 plus TYE_API_KEY_FILE: an extension gets only the variables its settings declare, so the
        # documented key-file route needs the setting
        self.assertEqual(sorted(settings), ["TYE_API_KEY", "TYE_API_KEY_FILE", "TYE_CA_FILE", "TYE_OUTPUT_DIR",
                                            "TYE_PROXY"])
        self.assertTrue(settings["TYE_API_KEY"]["sensitive"] and settings["TYE_PROXY"]["sensitive"])
        self.assertFalse(settings["TYE_OUTPUT_DIR"]["sensitive"] or settings["TYE_CA_FILE"]["sensitive"]
                         or settings["TYE_API_KEY_FILE"]["sensitive"])
        self.assertEqual(sorted(k[1:] for k in env.values() if k.startswith("$")), sorted(settings))
        for s in g["settings"]:
            self.assertTrue(s["name"] and s["description"])

    def test_G1_PKG_10_host_snippets(self):
        v = release_of(common.PKG)["version"]
        folder = common.HOST_EXAMPLES
        names = sorted(os.listdir(folder))
        snippets = sorted(GUI_HOSTS + TERMINAL_HOSTS)
        self.assertEqual(names, sorted(snippets + [n.rsplit(".", 1)[0] + ".md" for n in snippets]))
        accounts = set()
        for var in ("USERNAME", "USER"):
            if os.environ.get(var):
                accounts.add(os.environ[var].lower())
        if os.environ.get("HOME") or os.environ.get("USERPROFILE"):
            accounts.add(os.path.basename((os.environ.get("HOME") or os.environ.get("USERPROFILE")).rstrip("/\\")).lower())
        accounts -= {"", "user", "root", "runner"}
        for n in names:
            raw = rb(os.path.join(folder, n))
            text = raw.decode("ascii")
            self.assertNotIn("\r", text, n)
            self.assertIsNone(KEY_SHAPE_RE.search(raw), n)                   # no key literal
            self.assertNotIn("gx_" + "TEST", text, n)
            for acc in accounts:
                self.assertNotRegex(text.lower(), r"(users|home)[\\/]+%s\b" % re.escape(acc), n)
            if n.endswith(".md"):
                self.assertIn("The AI app never needs to see the key; do not paste it into the chat.", text, n)
                self.assertRegex(text, r"Checked against (a search summary of )?https://\S+ on \d{4}-\d{2}-\d{2}\.", n)
                self.assertRegex(text, r"(?m)^Status: (tested|untested)\.$", n)
                continue
            self.assertIn("tye-mcp@%s" % v, text, n)
            self.assertFalse(re.search(r"tye-mcp@(?!%s\b)\d" % re.escape(v), text), n)   # one pinned version
            if n.endswith(".json"):
                obj = json.loads(text)
                top = TOP_KEY[n]
                self.assertEqual(list(obj)[-1] if n == "vscode_mcp.json" else list(obj)[0], top, n)
                srv = obj[top]["tye"]
                cmd = srv["command"]
                env = srv.get("env", {})
                if n == "copilot_mcp-config.json":         # as every Copilot CLI documentation example
                    self.assertEqual((srv.get("type"), srv.get("tools")), ("local", ["*"]), n)
            elif n.endswith(".toml"):
                self.assertIn("[%s.tye]" % TOP_KEY[n], text)
                cmd = re.search(r'^command = "([^"]+)"$', text, re.M).group(1)
                env = dict(re.findall(r'(TYE_\w+) = "([^"]*)"', text))
                self.assertIn("tool_timeout_sec = 150", text)
                if tomllib is not None:
                    t = tomllib.loads(text)
                    self.assertEqual(t["mcp_servers"]["tye"]["env"]["TYE_API_KEY_FILE"], "~/.tye/api_key")
            elif n.endswith(".yaml"):
                lines = text.splitlines()
                for line in lines:                                            # YAML line check
                    self.assertRegex(line, r"^( {2})*(- )?[A-Za-z_][\w-]*:( .*)?$|^( {2})*- \S+$", (n, line))
                self.assertIn("%s:" % TOP_KEY[n], lines)
                cmd = re.search(r"^    command: (\S+)$", text, re.M).group(1)
                env = {}
                self.assertIn("TYE_API_KEY: ${{ secrets.TYE_API_KEY }}", text)
            else:
                self.assertEqual(n, "claude_code.txt")
                cmd = "uvx" if " -- uvx tye-mcp@" in text else None
                env = dict(re.findall(r"--env (TYE_\w+)=(\S+)", text))
            if "TYE_API_KEY_FILE" in env:
                self.assertEqual(env["TYE_API_KEY_FILE"], "~/.tye/api_key", n)
            if n in GUI_HOSTS:
                self.assertEqual(cmd, "ABSOLUTE_PATH_TO_UVX", n)
            else:
                self.assertEqual(cmd, "uvx", n)
        # every generated `claude mcp add` line (snippets and docs): no --env value right before the name
        checked = 0
        for root, dirs, files in os.walk(common.PKG):
            dirs[:] = [d for d in dirs if d not in ("_tmp", "__pycache__", ".git", "tests")]
            for f in files:
                if not f.endswith((".md", ".txt", ".in")):
                    continue
                for line in rb(os.path.join(root, f)).decode("ascii", "replace").splitlines():
                    if "claude mcp add" not in line:
                        continue
                    tail = line.split("claude mcp add", 1)[1].split(" -- ", 1)[0]
                    toks = [t.strip("`") for t in tail.split()]
                    if not toks or "..." in toks or any(t.startswith("<") for t in toks):
                        continue
                    checked += 1
                    self.assertFalse(toks[-2].startswith(("--env", "-e")), (f, line))
                    if len(toks) >= 3:
                        self.assertNotIn(toks[-3], ("--env", "-e"), (f, line))
        self.assertGreaterEqual(checked, 3)

    def test_G1_PKG_11_install_links(self):
        gen = tool("gen_files")
        v = release_of(common.PKG)["version"]
        links = gen.install_links(v)
        cursor_snip = json.loads(rb(os.path.join(common.HOST_EXAMPLES, "cursor_mcp.json")).decode("ascii"))["mcpServers"]["tye"]
        vs_snip = json.loads(rb(os.path.join(common.HOST_EXAMPLES, "vscode_mcp.json")).decode("ascii"))["servers"]["tye"]
        q = urllib.parse.urlsplit(links["cursor"])
        self.assertEqual((q.scheme, q.netloc, q.path), ("cursor", "anysphere.cursor-deeplink", "/mcp/install"))
        params = urllib.parse.parse_qs(q.query)
        self.assertEqual(params["name"], ["tye"])
        cur = json.loads(base64.b64decode(params["config"][0]).decode("ascii"))
        self.assertEqual(cur, dict(cursor_snip, command="uvx"))                     # decodes back to the snippet
        self.assertTrue(links["vscode"].startswith("vscode:mcp/install?"))
        vs = json.loads(urllib.parse.unquote(links["vscode"].split("?", 1)[1]))
        self.assertEqual(vs, {"name": "tye", "type": "stdio", "command": "uvx", "args": vs_snip["args"],
                              "env": {"TYE_API_KEY_FILE": "~/.tye/api_key"}})
        self.assertEqual(vs_snip["type"], "stdio")
        web = urllib.parse.urlsplit(links["vscode-web"])
        self.assertEqual((web.scheme, web.netloc, web.path), ("https", "vscode.dev", "/redirect"))
        self.assertEqual(urllib.parse.parse_qs(web.query)["url"], [links["vscode"]])
        m = re.match(r"^code --add-mcp '(.*)'$", links["vscode-cli"])
        self.assertEqual(json.loads(m.group(1)), vs)
        decoded = [json.dumps(cur), json.dumps(vs)] + list(links.values())
        for text in decoded:
            self.assertNotIn("gx_", text)
            self.assertNotIn("${", text)
            self.assertIsNone(re.search(r"(?i)(users|home)(/|%2f|\\)", text), text)
        a = built()
        listed = rb(a["links"]).decode("ascii")
        for k, link in links.items():
            self.assertIn("%s %s\n" % (k, link), listed)
        self.assertIn("replace\n# uvx with its full path (which uvx or where uvx)", listed)


class TestVersionsAndHashes(unittest.TestCase):
    def test_G1_PKG_12_one_version_everywhere(self):
        a = built()
        v = release_of(common.PKG)["version"]
        facts = tool("gen_files").server_facts(common.PKG)
        self.assertEqual((facts["version"], facts["init_version"]), (v, v))

        def j(*p):
            return json.loads(rb(os.path.join(common.PKG, *p)).decode("ascii"))
        self.assertEqual(j("generated", "mcpb-manifest.json")["version"], v)
        self.assertEqual(j("generated", "mcpb-manifest-uv.json")["version"], v)
        self.assertEqual(j("plugins", "tye-mcp", ".claude-plugin", "plugin.json")["version"], v)
        self.assertEqual(j("server.json")["version"], v)
        self.assertEqual([p.get("version") for p in j("server.json")["packages"] if p["registryType"] == "pypi"], [v])
        self.assertEqual(j("gemini-extension.json")["version"], v)
        self.assertNotIn("version", j(".claude-plugin", "marketplace.json")["plugins"][0])
        for name in ("pyproject.toml", "generated/pyproject-uv.toml"):
            self.assertIn('\nversion = "%s"\n' % v, rb(os.path.join(common.PKG, *name.split("/"))).decode("ascii"), name)
        for k in ("mcpb", "noruntime", "uv"):
            with zipfile.ZipFile(a[k]) as z:
                self.assertEqual(json.loads(z.read("manifest.json").decode("ascii"))["version"], v, k)
        with zipfile.ZipFile(a["whl"]) as z:
            self.assertIn("\nVersion: %s\n" % v, z.read("tye_mcp-%s.dist-info/METADATA" % v).decode("ascii"))
        changelog = rb(os.path.join(common.PKG, "CHANGELOG.md")).decode("ascii")
        top = re.search(r"^## \[?(\d+\.\d+\.\d+)", changelog, re.M)
        self.assertTrue(top and top.group(1) == v, "top CHANGELOG entry")
        readme = rb(os.path.join(common.PKG, "README.md")).decode("ascii")
        header = readme.split("\n## ", 1)[0]
        self.assertIn(v, header)
        self.assertFalse([x for x in re.findall(r"\b0\.\d+\.\d+\b", header) if x != v], header[:300])
        gv = facts["guide_version"]
        guide = "".join(rb(os.path.join(common.GUIDE, g + ".md")).decode("ascii") for g in GUIDE)
        self.assertIn("GUIDE_VERSION %s" % gv, guide)
        self.assertEqual(set(re.findall(r"GUIDE_VERSION (\d{4}-\d{2}-\d{2}\.\d+)", guide)), {gv})

    def test_G1_PKG_13_sha256sums_and_check_only(self):
        a = built()
        lines = rb(a["sums"]).decode("ascii").splitlines()
        public = sorted([os.path.basename(a[k]) for k in ("mcpb", "whl", "sdist")])
        self.assertEqual(sorted(l.split("  ", 1)[1] for l in lines), public)
        for line in lines:
            self.assertRegex(line, r"^[0-9a-f]{64}  \S+$")
            h, n = line.split("  ")
            self.assertEqual(sha(rb(os.path.join(a["dir"], n))), h, n)
        code, out = run_build(STATE["a"], STATE["dist_a"], "--check-only")
        self.assertEqual(code, 0, out)
        # a one-byte change to a dist file makes --check-only fail
        dist2 = os.path.join(STATE["base"], "a", "dist-flip")
        shutil.copytree(STATE["dist_a"], dist2)
        p = os.path.join(dist2, a["v"], os.path.basename(a["sdist"]))
        data = bytearray(rb(p))
        data[len(data) // 2] ^= 0x01
        with open(p, "wb") as f:
            f.write(bytes(data))
        code, out = run_build(STATE["a"], dist2, "--check-only")
        self.assertEqual(code, 1, out)
        self.assertIn("%s: sha256 differs from SHA256SUMS" % os.path.basename(a["sdist"]), out)
        # a SHA256SUMS that names a file twice fails, also when the last line is right (sha256sum -c checks
        # every line)
        dist3 = os.path.join(STATE["base"], "a", "dist-twice")
        shutil.copytree(STATE["dist_a"], dist3)
        with open(os.path.join(dist3, a["v"], "SHA256SUMS"), "wb") as f:
            f.write(("0" * 64 + "  " + os.path.basename(a["mcpb"]) + "\n").encode("ascii") + rb(a["sums"]))
        code, out = run_build(STATE["a"], dist3, "--check-only")
        self.assertEqual(code, 1, out)
        self.assertIn("SHA256SUMS line %d names %s again (first on line 1)"
                      % (1 + public.index(os.path.basename(a["mcpb"])) + 1, os.path.basename(a["mcpb"])), out)
        # --compare of the two draft builds: every member identical. The dist root of build A holds no archive,
        # so its <version> subfolder is compared, and the first line of the output says so (no_rebuild: the
        # cases up to RV7-SAFE-1 check compare() itself)
        code, out = run_compare(STATE["dist_a"])
        self.assertEqual(code, 0, out)
        self.assertEqual(out.count("member hashes identical"), 6, out)
        root_a, here_b = os.path.abspath(STATE["dist_a"]), os.path.join(os.path.abspath(STATE["dist_b"]), a["v"])
        self.assertTrue(out.startswith("compare folder: %s (%s holds no archive, so its %s subfolder is compared)\n"
                                       % (os.path.join(root_a, a["v"]), root_a, a["v"])), out)
        # docs/VERIFY.md, a real build: a folder with only the public downloads passes; the internal archives
        # that only the local build has are noted, not errors
        dl = os.path.join(STATE["base"], "a", "downloads")
        os.makedirs(dl)
        for n in public + ["SHA256SUMS"]:
            shutil.copy2(os.path.join(a["dir"], n), os.path.join(dl, n))
        code, out = run_build(STATE["b"], STATE["dist_b"], "--draft", "--compare", dl)
        self.assertEqual(code, 0, out)
        tail = after_build(self, out, here_b)
        self.assertEqual(tail.count("member hashes identical"), 3, out)
        self.assertEqual(tail.count("archive bytes identical"), 3, out)
        self.assertEqual(tail.count("; not compared"), 3, out)
        self.assertTrue(tail.startswith("compare folder: %s\n" % os.path.abspath(dl)), out)
        self.assertTrue(tail.endswith("\nRESULT PASS (compare %s with %s)\n" % (here_b, os.path.abspath(dl))), out)
        # an archive that only the other folder has is an error
        with zipfile.ZipFile(os.path.join(dl, "extra.zip"), "w") as z:
            z.writestr("x.txt", "x\n")
        code, out = run_compare(dl)
        self.assertEqual(code, 1, out)
        self.assertIn("extra.zip is only in", out)
        # archive names count by their ending in upper or lower case (RV6-CMP-2): an upper-case PHOTOS.ZIP is the
        # same error
        os.remove(os.path.join(dl, "extra.zip"))
        with zipfile.ZipFile(os.path.join(dl, "PHOTOS.ZIP"), "w") as z:
            z.writestr("photo1.txt", "x\n")
        code, out = run_compare(dl)
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL compare: PHOTOS.ZIP is only in %s; this build did not make it" % os.path.abspath(dl), out)
        self.assertNotIn("extra.zip", out)
        self.assertIn("RESULT FAIL", out)
        os.remove(os.path.join(dl, "PHOTOS.ZIP"))
        # RV6-CMP-1: a named folder that holds any archive is compared itself, also when it has a <version>
        # subfolder; only a folder with no archive at all stands for its <version> subfolder. Here the subfolder
        # holds another .mcpb: the genuine assets in the named folder pass. Then the genuine .mcpb goes into the
        # subfolder and a tampered one into the named folder: that fails (the subfolder alone would pass).
        mcpb_name = os.path.basename(a["mcpb"])
        nested = os.path.join(STATE["base"], "a", "downloads-nested")
        os.makedirs(os.path.join(nested, a["v"]))
        for n in public + ["SHA256SUMS"]:
            shutil.copy2(os.path.join(a["dir"], n), os.path.join(nested, n))
        with zipfile.ZipFile(os.path.join(nested, a["v"], mcpb_name), "w") as z:
            z.writestr("server/tye_mcp_server.py", "print('not the real server')\n")
        code, out = run_compare(nested)
        self.assertEqual(code, 0, out)
        self.assertTrue(out.startswith("compare folder: %s\n" % os.path.abspath(nested)), out)
        self.assertEqual(out.count("member hashes identical"), 3, out)
        self.assertIn("RESULT PASS (compare %s with %s)" % (here_b, os.path.abspath(nested)), out)
        shutil.copy2(a["mcpb"], os.path.join(nested, a["v"], mcpb_name))
        with zipfile.ZipFile(a["mcpb"]) as z, zipfile.ZipFile(os.path.join(nested, mcpb_name), "w") as zo:
            for i in z.infolist():
                zo.writestr(i, z.read(i) + (b"# tampered\n" if i.filename == "server/tye_mcp_server.py" else b""))
        code, out = run_compare(nested)
        self.assertEqual(code, 1, out)
        self.assertTrue(out.startswith("compare folder: %s\n" % os.path.abspath(nested)), out)
        self.assertIn("FAIL compare: %s: entry server/tye_mcp_server.py differs (type, mode or content)"
                      % mcpb_name, out)
        self.assertIn("RESULT FAIL (compare %s with %s)" % (here_b, os.path.abspath(nested)), out)
        # an upper-case archive name also keeps the named folder: OLD.MCPB next to a <version> subfolder with the
        # genuine assets is compared there, and fails
        upper = os.path.join(STATE["base"], "a", "downloads-upper")
        os.makedirs(os.path.join(upper, a["v"]))
        for n in public + ["SHA256SUMS"]:
            shutil.copy2(os.path.join(a["dir"], n), os.path.join(upper, a["v"], n))
        shutil.copy2(a["mcpb"], os.path.join(upper, "OLD.MCPB"))
        code, out = run_compare(upper)
        self.assertEqual(code, 1, out)
        self.assertTrue(out.startswith("compare folder: %s\n" % os.path.abspath(upper)), out)
        self.assertIn("FAIL compare: OLD.MCPB is only in %s; this build did not make it" % os.path.abspath(upper), out)
        self.assertIn("nothing was compared", out)
        # a folder with no archive of the same name compares nothing and fails
        empty = os.path.join(STATE["base"], "a", "empty-downloads")
        os.makedirs(empty)
        code, out = run_compare(empty)
        self.assertEqual(code, 1, out)
        self.assertIn("nothing was compared", out)
        # RV8-SAFE-1: --compare needs a build in the same run. Alone (also with the folder of the downloads, the
        # old two-command route), or with --check-only or --rehash, it is refused before anything is read or
        # written: <dist root>/<version> could hold anything, for example the downloads copied over a build
        own = os.path.join(os.path.abspath(STATE["dist_b"]), a["v"])
        sums_before = rb(os.path.join(own, "SHA256SUMS"))
        fresh = os.path.join(STATE["base"], "b", "dist-not-made")
        need = ("FAIL compare: --compare needs --draft or --release in the same run, so the build it compares is made "
                "from the source now; run again with --release --compare <the folder with the downloads> (--draft "
                "for a draft build)\nRESULT FAIL (nothing was built or compared)\n")
        nobuild = ("FAIL compare: --compare cannot be used with --check-only or --rehash, which build nothing; run again "
                   "with --release --compare <the folder with the downloads> (--draft for a draft build)\n"
                   "RESULT FAIL (nothing was built or compared)\n")
        for args, want in ((["--compare", dl], need), (["--compare", STATE["dist_b"]], need), (["--compare", own], need),
                           (["--check-only", "--compare", dl], nobuild), (["--rehash", "--compare", dl], nobuild),
                           (["--rehash", "--draft", "--compare", dl], nobuild)):
            for dist in (STATE["dist_b"], fresh):
                code, out = run_build(STATE["b"], dist, *args)
                self.assertEqual((code, out), (1, want), (args, dist))
        self.assertFalse(os.path.exists(fresh), fresh)                        # nothing was written
        self.assertEqual(rb(os.path.join(own, "SHA256SUMS")), sums_before)
        # RV9C-TEST-1: --release --compare is the command of docs/VERIFY.md step 3, never the "needs --draft or
        # --release" refusal. On this draft tree it reaches the release gate, which builds and compares nothing (the
        # same command after a passing release build is below)
        code, out = run_build(STATE["b"], fresh, "--release", "--compare", dl)
        self.assertEqual(code, 1, out)
        self.assertTrue(out.startswith("BLOCKER "), out)
        self.assertRegex(out, r"\nRESULT FAIL: --release is blocked by \d+ items \(\d+ settings, approvals or files; "
                              r"\d+ lines in hand-written files\); nothing was built\n$")
        self.assertNotIn("FAIL compare", out)
        self.assertNotIn("compare folder", out)
        self.assertFalse(os.path.exists(fresh), fresh)
        # RV7-SAFE-5: a name that is not a folder ends before the build with one FAIL line, not a traceback
        missing = os.path.abspath(os.path.join(STATE["base"], "a", "no-such-folder"))
        afile = os.path.abspath(os.path.join(dl, "SHA256SUMS"))
        for named, why in ((missing, "%s does not exist" % missing), (afile, "%s is not a folder" % afile),
                           ("", "no folder name given (the --compare value is empty)")):
            code, out = run_build(STATE["b"], fresh, "--draft", "--compare", named)
            self.assertEqual((code, out), (1, "FAIL compare: %s\nRESULT FAIL (nothing was built or compared)\n" % why),
                             named)
            self.assertNotIn("Traceback", out)
        self.assertFalse(os.path.exists(fresh), fresh)
        # RV9C-TEST-4: a folder that exists but cannot be listed is refused before the build too ("cannot be read"):
        # on Windows the name " " (the current folder followed by a blank part: it exists, a listing fails); on POSIX
        # a folder with mode 000 or, where modes do nothing (drvfs), /root or /etc/ssl/private when this user cannot
        # list them (none of them for root, so the case does not run there)
        denied = []
        if os.name == "nt":
            denied.append(" ")
        else:
            m000 = os.path.join(STATE["base"], "b", "mode-000")
            os.makedirs(m000)
            os.chmod(m000, 0)
            self.addCleanup(os.chmod, m000, 0o700)
            for d in (m000, "/root", "/etc/ssl/private"):
                try:
                    os.listdir(d)
                except PermissionError:
                    denied.append(d)
                except OSError:
                    pass
        for named in denied[:1]:
            code, out = run_build(STATE["b"], fresh, "--draft", "--compare", named)
            self.assertEqual(code, 1, (named, out))
            self.assertRegex(out, r"^FAIL compare: %s cannot be read \(.+\)\nRESULT FAIL \(nothing was built or "
                                  r"compared\)\n$" % re.escape(os.path.abspath(named)))
        self.assertFalse(os.path.exists(fresh), fresh)
        # ... and a folder with no archive whose <version> subfolder is a link to such a folder passes that check and
        # the build (compare() is the first to read that subfolder): its OSError is one FAIL line and the RESULT FAIL
        # line, not a traceback after "RESULT PASS (draft build in ...)" (POSIX; on Windows the junction to an
        # unreadable folder is not a folder for isdir(), so the named folder itself is compared)
        if os.name != "nt" and denied:
            held = os.path.abspath(os.path.join(STATE["base"], "b", "dist-holder-denied"))
            os.makedirs(held)
            os.symlink(denied[0], os.path.join(held, a["v"]), target_is_directory=True)
            code, out = run_compare(held)
            other = os.path.join(held, a["v"])
            self.assertEqual(code, 1, out)
            self.assertNotIn("Traceback", out)
            self.assertIn("\nFAIL compare: cannot read %s or %s (" % (own, other), out)
            self.assertTrue(out.endswith("\nRESULT FAIL (compare %s with %s)\n" % (own, other)), out)
        # ... and, on every system, a folder that passed the check before the build and is gone when compare() reads
        # it (a stand-in for build() removes it): the same one FAIL line and RESULT FAIL line, no traceback
        gone = os.path.abspath(os.path.join(STATE["base"], "b", "downloads-gone"))
        os.makedirs(gone)
        br = tool("build_release", STATE["b"])
        real_build = br.build
        br.build = lambda src_, dist_root, mode, log: (os.rmdir(gone), (0, own))[1]
        try:
            code, out = run_build(STATE["b"], STATE["dist_b"], "--draft", "--compare", gone)
        finally:
            br.build = real_build
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"^compare folder: %s\nFAIL compare: cannot read %s or %s \(.+\)\nRESULT FAIL \(compare "
                              r"%s with %s\)\n$" % tuple(re.escape(p) for p in (gone, own, gone, own, gone)))
        # same_folder() never raises: a folder that cannot be read is compared by its real path (RV8-TEST-1)
        br = tool("build_release", STATE["b"])
        self.assertTrue(br.same_folder(missing, os.path.join(missing, ".", "")))
        self.assertFalse(br.same_folder(own, missing))
        # RV7-SAFE-1, RV9C-SAFE-1: the folder this build writes is refused as the other folder, however it is named,
        # and so are the dist root that holds it and a folder with no archive whose <version> subfolder is that
        # folder; BEFORE the build, which would first replace downloads saved there (and a run on the files moved out
        # of it later would compare the build with its own output, never the download). Here the downloads, with a
        # tampered .mcpb, were saved in the build folder: every way, with --draft and with --release, gives exactly
        # the refusal and the RESULT line, builds nothing, and the tampered .mcpb is still there. The ways: the dist
        # root, that folder itself, a link to it (a junction on Windows), a folder that holds only a link named
        # <version> to it, the same path in upper case where the file system ignores letter case (always on Windows)
        # and, on Windows, its \\?\ form and, when the administrative share of its drive can be read, its
        # \\localhost\<drive>$ form (RV9C-TEST-2: realpath() gives other strings for these two, samefile() does not)
        tampered = os.path.join(STATE["base"], "b", "tampered.mcpb")
        with zipfile.ZipFile(a["mcpb"]) as z, zipfile.ZipFile(tampered, "w", zipfile.ZIP_DEFLATED) as zo:
            for i in z.infolist():
                zo.writestr(i, z.read(i) + (b"# tampered\n" if i.filename == "server/tye_mcp_server.py" else b""))
        mcpb_own = os.path.join(own, os.path.basename(a["mcpb"]))
        shutil.copyfile(tampered, mcpb_own)
        saved = dict((n, rb(os.path.join(own, n))) for n in os.listdir(own))
        link = os.path.join(STATE["base"], "b", "dist-link")
        holder = os.path.abspath(os.path.join(STATE["base"], "b", "dist-holder"))
        os.makedirs(holder)
        for lk in (link, os.path.join(holder, a["v"])):
            if os.name == "nt":
                __import__("_winapi").CreateJunction(own, lk)
            else:
                os.symlink(own, lk, target_is_directory=True)
            self.addCleanup(os.rmdir if os.name == "nt" else os.unlink, lk)
        upper = os.path.join(STATE["base"], os.path.relpath(own, STATE["base"]).upper())
        self.assertTrue(os.name != "nt" or os.path.isdir(upper), upper)
        root_b = os.path.abspath(STATE["dist_b"])
        refused = "; name the folder that holds only the downloads\nRESULT FAIL (nothing was built or compared)\n"
        ways = [(STATE["dist_b"], "%s is the dist root, which holds the build output folder %s" % (root_b, own)),
                (own, "%s is the build output folder" % own),
                (link, "%s is the build output folder" % os.path.abspath(link)),
                (holder, "%s is the build output folder (%s holds no archive, so its %s subfolder would be compared)"
                 % (os.path.join(holder, a["v"]), holder, a["v"]))]
        if os.path.isdir(upper):
            ways.append((upper, "%s is the build output folder" % os.path.abspath(upper)))
        if os.name == "nt":
            drive, rest = os.path.splitdrive(own)
            unc = ["\\\\localhost\\%s$%s" % (drive[0], rest)] if drive.endswith(":") else []
            for named in ["\\\\?\\" + own] + unc:
                if os.path.isdir(named):               # an administrative share can be off, or not open to this user
                    ways.append((named, "%s is the build output folder" % os.path.abspath(named)))
        for named, why in ways:
            for mode in ("--draft", "--release"):
                code, out = run_build(STATE["b"], STATE["dist_b"], mode, "--compare", named)
                self.assertEqual((code, out), (1, "FAIL compare: %s%s" % (why, refused)), (named, mode))
                self.assertEqual(dict((n, rb(os.path.join(own, n))) for n in os.listdir(own)), saved, (named, mode))
        shutil.copyfile(a["mcpb"], mcpb_own)               # the build of B again (A and B are identical, above)
        # a link that is dangling before the build and points at the build output folder after it passes the check
        # before the build; the same check after the build refuses it (3 lines after the build's own lines)
        late_root = os.path.abspath(os.path.join(STATE["base"], "b", "dist-late"))
        late_out, late_holder = os.path.join(late_root, a["v"]), os.path.abspath(os.path.join(STATE["base"], "b",
                                                                                               "dist-late-holder"))
        os.makedirs(late_out)
        os.makedirs(late_holder)
        if os.name == "nt":
            __import__("_winapi").CreateJunction(late_out, os.path.join(late_holder, a["v"]))
        else:
            os.symlink(late_out, os.path.join(late_holder, a["v"]), target_is_directory=True)
        self.addCleanup(os.rmdir if os.name == "nt" else os.unlink, os.path.join(late_holder, a["v"]))
        os.rmdir(late_out)
        self.assertFalse(os.path.isdir(os.path.join(late_holder, a["v"])))
        code, out = run_build(STATE["b"], late_root, "--draft", "--compare", late_holder)
        late = os.path.join(late_holder, a["v"])
        self.assertEqual(code, 1, out)
        self.assertEqual(after_build(self, out, late_out),
                         "compare folder: %s (%s holds no archive, so its %s subfolder is compared)\n"
                         "FAIL compare: %s is the build output folder; name the folder that holds only the downloads\n"
                         "RESULT FAIL (compare %s with %s)\n" % (late, late_holder, a["v"], late, late_out, late))
        # RV9C-TEST-3: the names that this build wrote are taken exactly as it writes them. A stale tampered bundle
        # under the upper-case name of an asset in the build folder, and the same file in the downloads, is noted
        # "not written by this build" and is "only in" the downloads, never compared (where letter case counts, a
        # folder holds both names; a build folder of the stand-in build that holds only the upper-case one is the
        # same case on every file system)
        cs_root = os.path.abspath(os.path.join(STATE["base"], "b", "dist-upper-name"))
        cs_out = os.path.join(cs_root, a["v"])
        cs_dl = os.path.abspath(os.path.join(STATE["base"], "a", "downloads-upper-name"))
        up = os.path.basename(a["mcpb"]).upper()
        for d in (cs_out, cs_dl):
            os.makedirs(d)
            shutil.copyfile(tampered, os.path.join(d, up))
        code, out = run_compare(cs_dl, STATE["b"], cs_root)
        self.assertEqual(code, 1, out)
        self.assertIn("\ncompare %s: in %s but not written by this build; not compared\n" % (up, cs_out), out)
        self.assertIn("\nFAIL compare: %s is only in %s; this build did not make it\n" % (up, cs_dl), out)
        self.assertNotIn("archive bytes identical", out)
        self.assertTrue(out.endswith("\nRESULT FAIL (compare %s with %s)\n" % (cs_out, cs_dl)), out)
        # RV9C-TEST-1: --release --compare after a passing release build (the release-ready copy of G1_PKG_16 e): the
        # downloads of that release give RESULT PASS on the last line; its dist root is refused before the build
        release_build()
        rsrc, rdist = STATE["release_src"], os.path.abspath(STATE["release_dist"])
        rdl = os.path.abspath(os.path.join(STATE["base"], "r", "downloads"))
        os.makedirs(rdl)
        for n in public + ["SHA256SUMS"]:
            shutil.copy2(os.path.join(rdist, a["v"], n), os.path.join(rdl, n))
        rout = os.path.join(os.path.abspath(os.path.join(STATE["base"], "r", "dist-compare")), a["v"])
        code, out = run_build(rsrc, os.path.dirname(rout), "--release", "--compare", rdl)
        self.assertEqual(code, 0, out)
        mark = "RESULT PASS (release build in %s)\n" % rout
        self.assertIn(mark, out)
        rtail = out.split(mark, 1)[1]
        self.assertTrue(rtail.startswith("compare folder: %s\n" % rdl), out)
        self.assertEqual(rtail.count("archive bytes identical"), 3, out)
        self.assertTrue(rtail.endswith("\nRESULT PASS (compare %s with %s)\n" % (rout, rdl)), out)
        code, out = run_build(rsrc, rdist, "--release", "--compare", rdist)
        self.assertEqual((code, out), (1, "FAIL compare: %s is the dist root, which holds the build output folder %s%s"
                                       % (rdist, os.path.join(rdist, a["v"]), refused)))
        # RV8-SAFE-1: only the files that this run's build wrote stand for the build. The downloads were copied over
        # the build (a tampered .mcpb), with a tampered "tye-mcp-<v> (1).mcpb" and a photos.zip next to them; the
        # downloads folder holds the genuine wheel and sdist and that "(1)" copy. Compared, the stale "(1)" copy in
        # the build folder would pass against its own copy; with a real build it is noted and never compared
        stale = ["tye-mcp-%s (1).mcpb" % a["v"], "photos.zip"]
        stale_dl = os.path.abspath(os.path.join(STATE["base"], "a", "downloads-stale"))
        os.makedirs(stale_dl)
        for n in public[1:] + ["SHA256SUMS"]:
            shutil.copy2(os.path.join(a["dir"], n), os.path.join(stale_dl, n))
        shutil.copyfile(tampered, os.path.join(stale_dl, stale[0]))
        for n in [os.path.basename(a["mcpb"])] + stale:
            shutil.copyfile(tampered, os.path.join(own, n))
        # RV9C-TEST-5: build() removes each name that it writes before it writes it. Where the file system ignores
        # letter case, a stale plugin zip under the upper-case name is removed and the build writes the name in its own
        # case (written in place, the old name would stay, and the new zip would be "not written by this build"); on
        # POSIX a stale read-only install-links.txt is removed too (written in place, the build would stop)
        plugin = os.path.basename(a["plugin"])
        nocase = os.path.exists(os.path.join(own, plugin.upper()))
        if nocase:
            os.remove(os.path.join(own, plugin))
            shutil.copyfile(tampered, os.path.join(own, plugin.upper()))
            self.assertIn(plugin.upper(), os.listdir(own))
        if os.name != "nt":
            os.chmod(os.path.join(own, "install-links.txt"), 0o444)
        try:
            code, out = run_build(STATE["b"], STATE["dist_b"], "--draft", "--compare", stale_dl)
        finally:
            for n in stale:
                os.remove(os.path.join(own, n))
        self.assertEqual(code, 1, out)
        tail = after_build(self, out, own)
        for n in stale:
            self.assertIn("\ncompare %s: in %s but not written by this build; not compared\n" % (n, own), tail)
        self.assertIn("\nFAIL compare: %s is only in %s; this build did not make it\n" % (stale[0], stale_dl), tail)
        self.assertNotIn("compare %s: 17 entries" % stale[0], tail)
        self.assertEqual(tail.count("archive bytes identical"), 2, out)              # the wheel and the sdist
        self.assertTrue(tail.endswith("\nRESULT FAIL (compare %s with %s)\n" % (own, stale_dl)), out)
        # the build wrote the genuine bundle over the tampered one; the build folder is the build of A again
        if nocase:
            self.assertIn(plugin, os.listdir(own))
            self.assertNotIn(plugin.upper(), os.listdir(own))
        self.assertEqual(sorted(os.listdir(own)), sorted(os.listdir(a["dir"])))
        for n in os.listdir(own):
            self.assertEqual(rb(os.path.join(own, n)), rb(os.path.join(a["dir"], n)), n)
        # tampered downloads fail: a second copy of a name placed first (an unpacker that takes the first
        # copy runs it), a symlink entry, a setuid mode; the entry count printed is the real one
        bad = os.path.join(STATE["base"], "a", "tampered")
        os.makedirs(bad)
        mcpb, sdist = os.path.basename(a["mcpb"]), os.path.basename(a["sdist"])
        with zipfile.ZipFile(a["mcpb"]) as z:
            n_mcpb, n_files = len(z.infolist()), sum(1 for i in z.infolist() if not i.is_dir())
            with zipfile.ZipFile(os.path.join(bad, mcpb), "w") as zo:
                with __import__("warnings").catch_warnings():
                    __import__("warnings").simplefilter("ignore")       # zipfile warns about the duplicate
                    zo.writestr("server/tye_mcp_server.py", "print('not the real server')\n")
                    for i in z.infolist():
                        zo.writestr(i, z.read(i))
        tbuf = io.BytesIO()                                     # gzipped with the genuine gzip header below
        with tarfile.open(a["sdist"], "r:gz") as t, tarfile.open(fileobj=tbuf, mode="w", format=tarfile.PAX_FORMAT) as to:
            members = t.getmembers()
            for mem in members:
                data = t.extractfile(mem) if mem.isfile() else None
                if mem.name.endswith("/__main__.py"):
                    mem.mode = 0o6755
                to.addfile(mem, data)
            link = tarfile.TarInfo(members[0].name.split("/")[0] + "/evil")
            link.type, link.linkname = tarfile.SYMTYPE, "../../../../../../etc/passwd"
            to.addfile(link)
        with open(os.path.join(bad, sdist), "wb") as f:
            f.write(regzip(rb(a["sdist"])[:10], tbuf.getvalue()))
        code, out = run_compare(bad)
        self.assertEqual(code, 1, out)
        self.assertIn("RESULT FAIL", out)
        self.assertIn("%s: %d entries (%d files) against %d, ENTRIES DIFFER" % (mcpb, n_mcpb, n_files, n_mcpb + 1), out)
        self.assertIn("the name server/tye_mcp_server.py is used twice", out)
        self.assertIn("/evil is not a regular file or folder", out)
        self.assertRegex(out, r"__main__\.py has a setuid, setgid or sticky mode \(6755\)")
        self.assertRegex(out, r"%s: entry \S+/__main__\.py differs" % re.escape(sdist))
        self.assertEqual(out.count("member hashes identical"), 0, out)
        # parser differentials. Python's zipfile reads only the central directory that the last end record
        # names, corrects for data placed before the archive and takes a name from a Unicode Path extra field;
        # a streaming unzipper walks the local headers from offset 0; other unzippers take names or sizes from
        # extra fields, inflate past the declared size or apply MS-DOS attributes; GNU tar and bsdtar read the
        # old GNU magic, pax headers and the name prefix differently from Python's tarfile. Each case below
        # must fail with its own problem text. zip cases: a second zip placed before the .mcpb; a local entry
        # that no central record names, before the first entry of the wheel or after its last one; data
        # after the end record; a second end record (in the comment, in a fake signature block, after the end
        # record); an end record comment; a local header that differs only in flags, method, CRC, compressed
        # size, size, or version needed and time, or only by a Unicode Path field; the data-descriptor flag in
        # both records; several disks; an entry count that is not the count of records; a signature block on a
        # wheel or one that is not a DER SEQUENCE; a Unicode Path field that gives a traversal name back its
        # genuine name, or swaps two names; a NUL or a backslash in a name; data after a deflate stream; a
        # deflate stream longer than the size; a zip64 extra field; extra fields and a file comment with data;
        # MS-DOS attributes; a non-Unix host. .tar.gz cases: a second tar after the end; the old GNU magic with
        # a name prefix; a pax header over another ustar name; a pax global header; a gzip file name and
        # comment; data after the gzip member; data in unused header bytes and padding; a folder with a data
        # size. Cases whose entries stay the same but whose other bytes differ ("OTHER"): another time or
        # version in both records, the entries in another order, another modification time in one tar header,
        # another gzip header time.
        whl = os.path.basename(a["whl"])
        extra = io.BytesIO()
        with zipfile.ZipFile(extra, "w") as zx:
            zx.writestr("server/tye_mcp_server.py", "print('not the real server')\n")
            zx.writestr("tye_mcp/evil.py", "print('hidden')\n")
        extra = extra.getvalue()
        hidden = extra[:struct.unpack("<I", extra[-6:-2])[0]]           # the local part of that zip
        sdist_raw = gzip.decompress(rb(a["sdist"]))
        more = io.BytesIO()
        with tarfile.open(fileobj=more, mode="w", format=tarfile.PAX_FORMAT) as tx:
            ti = tarfile.TarInfo("tye_mcp-%s/evil.py" % a["v"])
            ti.size = 16
            tx.addfile(ti, io.BytesIO(b"print('hidden')\n"))
        g_whl, g_mcpb, g_sdist = rb(a["whl"]), rb(a["mcpb"]), rb(a["sdist"])
        w_loc, w_cd, w_total = zip_parts(g_whl)
        tail, _cen = stored_entry("tye_mcp/evil.py", b"print('hidden')\n", len(w_loc))
        tail_hidden = w_loc + tail + w_cd + end_record(w_total, len(w_cd), len(w_loc) + len(tail))
        init, srv, top = "tye_mcp/__init__.py", "tye_mcp/tye_mcp_server.py", "tye_mcp-%s/" % a["v"]
        evil = b"print('hidden')\n"
        trav = b"../../../../evil_server.py"

        def swap(x, y):
            nx, ny = x["name"], y["name"]
            x.update(name=ny, lname=ny, extra=u7075(ny, nx.decode("ascii")))
            y.update(name=nx, lname=nx, extra=u7075(nx, ny.decode("ascii")))

        def longer(en):
            body = raw_deflate(zlib.decompress(en["body"], -15) + b"\n" + evil)
            en.update(body=body, csize=len(body), lcsize=len(body))

        def after_stream(en):
            body = en["body"] + stored_entry("tye_mcp/evil.py", evil, 0)[0]
            en.update(body=body, csize=len(body), lcsize=len(body))

        def reordered(data):
            ents = zip_split(data)
            return zip_join(ents[1:2] + ents[:1] + ents[2:])

        def member(name, fn):
            return lambda n, h, d: fn(h, d) if n == top + name else h + d

        oldgnu = member("pyproject.toml", lambda h, d: tar_header(h, name=(0, b"pyproject.toml".ljust(100, b"\0")),
                                                                  prefix=(345, top[:-1].encode("ascii")),
                                                                  magic=(257, b"ustar  \0")) + d)
        paxpath = member("src/tye_mcp/__init__.py", lambda h, d: pax_header(b"path", (top + "src/" + init).encode("ascii"))
                         + tar_header(h, name=(0, (top + "src/tye_mcp/evil.py").encode("ascii").ljust(100, b"\0"))) + d)

        def padding_fn(h, d):
            size = int(h[124:136].strip(b"\0 "), 8)
            return h + d[:size] + (b"HIDDEN" + bytes(512))[:-size % 512]
        slack = member("README.md", lambda h, d: tar_header(h, link=(157, b"hidden-in-linkname"), pad=(500, b"HIDDEN")) + d)
        padding = member("README.md", padding_fn)
        dotdot = member("README.md", lambda h, d: tar_header(h, name=(0, (top + "../evil.md").encode("ascii").ljust(100, b"\0")))
                        + d)
        outside = member("pyproject.toml", lambda h, d: tar_header(h, name=(0, b"pyproject.toml".ljust(100, b"\0"))) + d)
        badsum = member("README.md", lambda h, d: h[:136] + b"%011o\0" % 1234567 + h[148:] + d)

        def cut_short(en):
            en.update(body=en["body"][:-4], csize=len(en["body"]) - 4, lcsize=len(en["body"]) - 4)

        def stored(en):
            content = zlib.decompress(en["body"], -15)
            en.update(body=content, method=0, lmethod=0, csize=len(content), lcsize=len(content),
                      usize=len(content) + 1, lusize=len(content) + 1)

        def shorter(en):
            body = raw_deflate(zlib.decompress(en["body"], -15)[:-1])
            en.update(body=body, csize=len(body), lcsize=len(body))
        dirsize = member("examples/", lambda h, d: tar_header(h, size=(124, b"%011o\0" % 512)) + d)
        mtime = member("README.md", lambda h, d: tar_header(h, mtime=(136, b"%011o\0" % 1234567)) + d)
        gz_named = bytes([0x1F, 0x8B, 8, 0x18]) + g_sdist[4:10] + b"evil.py\0" + b"hidden payload\0" + g_sdist[10:]
        e = len(g_whl) - 22
        w_cdo = struct.unpack("<I", g_whl[-6:-2])[0]
        cut = 0                                                                 # the header of the first file
        while sdist_raw[cut + 156:cut + 157] != b"0":
            cut += 512 + -(-int(sdist_raw[cut + 124:cut + 136].strip(b"\0 ") or b"0", 8) // 512) * 512
        gap = "bytes between the last entry and the central directory"
        second = "a second end record after the end record, in its comment or in a signature block"
        differs = "the local header differs from the central record"
        plain = "not a plain relative name"
        xfield = "an extra field or a comment in its central record"
        ent, other = "ENTRIES DIFFER", "entries identical, OTHER ARCHIVE BYTES DIFFER"
        cases = (
            ("prepended", mcpb, extra + g_mcpb, "bytes before the archive or between its parts", ent),
            ("hidden", whl, hide_local_entry(g_whl, hidden),
             "bytes before its local entry that no central record names", ent),
            ("tail hidden", whl, tail_hidden, gap, ent),
            ("appended", mcpb, g_mcpb + b"PK\x03\x04 appended", "no end record that ends at the end of the file", ent),
            ("end record in the comment", whl,
             second_end_record(g_whl, "tye_mcp/tye_mcp_server.py", "comment"), second, ent),
            ("end record in the comment with a new name", mcpb,
             second_end_record(g_mcpb, "server/evil.py", "comment"), second, ent),
            ("end record in a signature block", mcpb,
             second_end_record(g_mcpb, "server/tye_mcp_server.py", "signature"), second, ent),
            ("end record after the end record", mcpb, second_end_record(g_mcpb, "server/evil.py", "after"), gap, ent),
            ("end record comment", mcpb, g_mcpb[:-2] + struct.pack("<H", 4) + b"note",
             "the end record has a comment of 4 bytes", ent),
            ("local flags only", whl, patch_first_entry(g_whl, local_flags=0x2), differs, ent),
            ("local method only", whl, patch_first_entry(g_whl, local_method=0), differs, ent),
            ("data descriptor in both records", whl, patch_first_entry(g_whl, local_flags=0x8, central_flags=0x8),
             "encrypted or with a data descriptor", ent),
            ("several disks", whl, g_whl[:e + 4] + struct.pack("<HH", 1, 1) + g_whl[e + 8:],
             "the archive says it spans several disks", ent),
            ("entry count", whl, g_whl[:e + 8] + struct.pack("<HH", w_total - 1, w_total - 1) + g_whl[e + 12:],
             "the central directory lists %d entries" % w_total, ent),
            ("local CRC only", whl, zip_edit(g_whl, lambda x: x.update(lcrc=x["lcrc"] ^ 1), init), differs, ent),
            ("local compressed size only", whl, zip_edit(g_whl, lambda x: x.update(body=x["body"] + b"HIDDEN",
                                                                                   lcsize=x["lcsize"] + 6), init), differs, ent),
            ("local size only", whl, zip_edit(g_whl, lambda x: x.update(lusize=x["lusize"] + 1000), init), differs, ent),
            ("disk number in a central record", whl, zip_edit(g_whl, lambda x: x.update(dstart=7), init),
             "disk 7 or a zip64 size or offset", ent),
            ("CRC in both records", whl, zip_edit(g_whl, lambda x: x.update(crc=x["crc"] ^ 1, lcrc=x["lcrc"] ^ 1), init),
             "its content does not match its CRC", ent),
            ("deflate stream shorter than the size", whl, zip_edit(g_whl, shorter, init),
             "its compressed data inflates to 21 bytes, not to its declared size 22", ent),
            ("deflate stream cut short", whl, zip_edit(g_whl, cut_short, init),
             "its compressed data ends before its deflate stream ends", ent),
            ("declared size too large", whl, zip_edit(g_whl, lambda x: x.update(usize=(64 << 20) + 1, lusize=(64 << 20) + 1),
                                                      init), "its declared size 67108865 is larger than these archives use", ent),
            ("stored with another size", whl, zip_edit(g_whl, stored, init),
             "stored with a compressed size 22 that is not its size 23", ent),
            ("compression method 12", whl, zip_edit(g_whl, lambda x: x.update(method=12, lmethod=12), init),
             "compression method 12", ent),
            ("compressed size into the central directory", whl,
             zip_edit(g_whl, lambda x: x.update(csize=x["csize"] + 10 ** 7, lcsize=x["lcsize"] + 10 ** 7), init),
             "its compressed data runs into the central directory", ent),
            ("no local header", whl, b"PK\x03\x05" + g_whl[4:], "no local header at offset 0", ent),
            ("damaged central directory", whl, g_whl[:w_cdo + 3] + b"\x09" + g_whl[w_cdo + 4:],
             "the central directory is damaged at offset %d" % w_cdo, ent),
            ("zip64 end locator", whl, g_whl[:e] + b"PK\x06\x07" + struct.pack("<IQI", 0, e, 1) + g_whl[e:],
             "zip64 records (not used by these archives)", ent),
            ("local name only", whl, zip_edit(g_whl, lambda x: x.update(lname=b"tye_mcp/__evil__.py"), init), differs, ent),
            ("folder entry with data", whl, zip_edit(g_whl, lambda x: x.update(name=b"tye_mcp/__init__.p/",
                                                                               lname=b"tye_mcp/__init__.p/"), init),
             "tye_mcp/__init__.p/: a folder entry with data", ent),
            ("local version needed and time", whl, zip_edit(g_whl, lambda x: x.update(lneed=63, ltime=0x1234), init),
             differs, ent),
            ("local Unicode Path field only", whl, zip_edit(g_whl, lambda x: x.update(lextra=u7075(x["lname"], "tye_mcp/evil.py")),
                                                            init), differs, ent),
            ("signature block on a wheel", whl, g_whl + sig_block(bytes([0x30, 0x02, 0x05, 0x00])),
             "no end record that ends at the end of the file", ent),
            ("signature block that is not a DER SEQUENCE", mcpb, g_mcpb + sig_block(b"\x30" + evil * 50),
             "the signature block does not hold one DER SEQUENCE", ent),
            ("Unicode Path field over a traversal name", mcpb,
             zip_edit(g_mcpb, lambda x: x.update(name=trav, lname=trav, extra=u7075(trav, "server/tye_mcp_server.py")),
                      "server/tye_mcp_server.py"), plain, ent),
            ("Unicode Path fields that swap two names", whl, zip_edit(g_whl, swap, init, srv), xfield, ent),
            ("NUL in a name", whl, zip_edit(g_whl, lambda x: x.update(name=init.encode() + b"\0/../../evil.py",
                                                                      lname=init.encode() + b"\0/../../evil.py"), init),
             plain, ent),
            ("backslash in a name", whl, zip_edit(g_whl, lambda x: x.update(name=b"tye_mcp\\__init__.py",
                                                                            lname=b"tye_mcp\\__init__.py"), init), plain, ent),
            ("data after the deflate stream", whl, zip_edit(g_whl, after_stream, init),
             "bytes after the end of its deflate stream", ent),
            ("deflate stream longer than the size", whl, zip_edit(g_whl, longer, init),
             "inflates to more than its declared size", ent),
            ("zip64 extra field", whl, zip_edit(g_whl, lambda x: x.update(
                usize=0xFFFFFFFF, lusize=0xFFFFFFFF, need=45, lneed=45, extra=struct.pack("<HHQ", 1, 8, x["usize"]),
                lextra=struct.pack("<HHQ", 1, 8, x["usize"] + 1000)), init), xfield, ent),
            ("extra fields and a comment with data", whl, zip_edit(g_whl, lambda x: x.update(
                lextra=struct.pack("<HH", 0xCAFE, 3000) + evil * 187 + b"####", extra=struct.pack("<HH", 0xCAFE, 16) + evil,
                comment=evil * 100), init), xfield, ent),
            ("MS-DOS attributes", whl, zip_edit(g_whl, lambda x: x.update(eattr=x["eattr"] | 0x07), srv),
             "MS-DOS attributes 0x0007", ent),
            ("made by MS-DOS", mcpb, zip_edit(g_mcpb, lambda x: x.update(made=x["made"] & 0xFF), "server/run_posix.sh"),
             "made by host 0", ent),
            ("other time in both records", whl, zip_edit(g_whl, lambda x: x.update(time=0x1234, ltime=0x1234), init),
             "entry %s: other header fields" % init, other),
            ("other version made by", whl, zip_edit(g_whl, lambda x: x.update(made=(3 << 8) | 63), srv),
             "entry %s: other header fields" % srv, other),
            ("entries in another order", whl, reordered(g_whl), "the entries are in another order", other),
            ("tar after the end", sdist, gzip.compress(sdist_raw + more.getvalue(), mtime=0),
             "bytes after the end of the tar archive", ent),
            ("old GNU magic with a name prefix", sdist, tar_rewrite(g_sdist, oldgnu), "not a POSIX ustar header", ent),
            ("pax path over another name", sdist, tar_rewrite(g_sdist, paxpath), "header type 'x'", ent),
            ("pax global header", sdist, regzip(g_sdist[:10], pax_header(b"comment", evil * 200, b"g", b"pax_global_header")
                                                 + sdist_raw), "header type 'g'", ent),
            ("gzip file name and comment", sdist, gz_named, "gzip header flags 0x18", ent),
            ("gzip method byte", sdist, g_sdist[:2] + b"\x07" + g_sdist[3:], "not a gzip file with deflate data", ent),
            ("gzip without its CRC and size", sdist, g_sdist[:-8],
             "the gzip member is larger than these archives or ends before its CRC and size", ent),
            ("tar cut inside a file", sdist, regzip(g_sdist[:10], sdist_raw[:cut + 512 + 10]),
             "the tar archive ends inside its data", ent),
            ("data after the gzip member", sdist, g_sdist + bytes(4096), "4096 bytes after the end of the gzip member", ent),
            ("data in unused header bytes", sdist, tar_rewrite(g_sdist, slack),
             "data in header fields that these archives leave empty", ent),
            ("data in the padding after a file", sdist, tar_rewrite(g_sdist, padding), "data in the padding after its content", ent),
            ("dot-dot in a tar name", sdist, tar_rewrite(g_sdist, dotdot), "../evil.md': " + plain, ent),
            ("a tar name outside the top folder", sdist, tar_rewrite(g_sdist, outside),
             "pyproject.toml: outside the top folder " + top[:-1], ent),
            ("tar header checksum", sdist, tar_rewrite(g_sdist, badsum), "README.md: its header checksum is wrong", ent),
            ("gzip CRC", sdist, g_sdist[:-8] + struct.pack("<I", struct.unpack("<I", g_sdist[-8:-4])[0] ^ 1) + g_sdist[-4:],
             "the gzip CRC or size does not match the tar archive", ent),
            ("folder with a data size", sdist, tar_rewrite(g_sdist, dirsize), "a folder header with a data size of 512", ent),
            ("other modification time in one tar header", sdist, tar_rewrite(g_sdist, mtime),
             "the tar archives inside differ", other),
            ("other gzip header time", sdist, g_sdist[:4] + b"\1\2\3\4" + g_sdist[8:], "the gzip headers differ", other))
        with tarfile.open(a["sdist"], "r:gz") as t:
            n_sdist = len(t.getmembers())
        # cases where Python's zipfile does not see the genuine archive: it fails, or (a backslash is "/" only on
        # Windows; only newer zipfile versions read the Unicode Path field) it depends on the platform or version
        odd = {"several disks", "backslash in a name", "Unicode Path field over a traversal name",
               "Unicode Path fields that swap two names", "CRC in both records", "deflate stream shorter than the size",
               "deflate stream cut short", "declared size too large", "stored with another size", "compression method 12",
               "compressed size into the central directory", "no local header", "damaged central directory",
               "zip64 end locator", "local name only", "folder entry with data"}
        self.assertEqual(len(cases), 65)
        br = tool("build_release", STATE["b"])
        stopped = set()
        for label, name, data, want, verdict in cases:
            folder = os.path.join(STATE["base"], "a", "zipdiff-" + label.replace(" ", "-"))
            os.makedirs(folder)
            with open(os.path.join(folder, name), "wb") as f:
                f.write(data)
            if br.archive_view(os.path.join(folder, name))[2] is None:
                stopped.add(label)
            if name != sdist and label not in odd:
                # Python's zipfile sees the genuine names and contents
                self.assertEqual(zip_members(os.path.join(folder, name)), zip_members(a[name.rsplit(".", 1)[1]]), label)
            code, out = run_compare(folder)
            self.assertEqual(code, 1, (label, out))
            self.assertIn("RESULT FAIL", out, label)
            self.assertIn(want, out, label)
            self.assertIn("%s: %d entries" % (name, {mcpb: n_mcpb, whl: w_total, sdist: n_sdist}[name]), out, label)
            self.assertIn(verdict, out, label)
            if verdict == ent:
                self.assertIn("%s in %s: " % (name, folder), out, label)
            if label in stopped:
                # the layout check stopped before the entries (RV6-CMP-2): its problem is the reason, and there is
                # no entry list to compare, so no "entry lists differ" line
                self.assertNotIn("%s: entry lists differ" % name, out, label)
            self.assertEqual(out.count("member hashes identical"), 0, (label, out))
        self.assertTrue({"gzip file name and comment", "gzip method byte", "gzip without its CRC and size",
                         "prepended", "appended"} <= stopped, sorted(stopped))
        # what another zlib build may do: every deflate stream made again at another level, every other byte
        # kept. The entries and all other bytes are the same, so it passes, and says where the bytes differ.
        rz = os.path.join(STATE["base"], "a", "recompressed")
        os.makedirs(rz)
        for k in ("mcpb", "whl", "sdist"):
            with open(os.path.join(rz, os.path.basename(a[k])), "wb") as f:
                f.write(recompressed(rb(a[k]), 1))
        code, out = run_compare(rz)
        self.assertEqual(code, 0, out)
        self.assertEqual(out.count("names, types, modes and member hashes identical; archive bytes differ only in the "
                                   "compressed data"), 3, out)
        # that note gives the size of both archives (the compressed data can hold bytes that no unpacker shows)
        here = os.path.join(os.path.abspath(STATE["dist_b"]), a["v"])
        for k in ("mcpb", "whl", "sdist"):
            n = os.path.basename(a[k])
            line = [x for x in out.splitlines() if x.startswith("compare %s: " % n)]
            self.assertEqual(len(line), 1, (n, out))
            self.assertTrue(line[0].endswith("; archive bytes differ only in the compressed data (%d bytes in %s, %d "
                                             "bytes in %s)" % (os.path.getsize(os.path.join(here, n)), here,
                                                               os.path.getsize(os.path.join(rz, n)), os.path.abspath(rz))),
                            line[0])
        # archive_entries() also checks that Python's zipfile reads the layout that zip_layout() checked:
        # the same central directory offset and the same local header offsets and names, in order, and then
        # the same name, mode and content of each entry; and that Python's tarfile reads the entries that
        # tar_layout() checked. Shown with a layout that is one byte off, with the records in reverse order,
        # with one entry renamed in the view, and with a tar entry left out of the view.
        layout_check, tar_check = br.zip_layout, br.tar_layout
        self.assertEqual(br.archive_entries(a["whl"])[1], [])
        self.assertEqual(br.archive_entries(a["sdist"])[1], [])
        try:
            for label, change, text in (
                    ("offset", lambda v: dict(v, layout=(v["layout"][0] + 1, v["layout"][1])),
                     "Python's zipfile reads another central directory than the layout check"),
                    ("order", lambda v: dict(v, layout=(v["layout"][0], v["layout"][1][::-1])),
                     "Python's zipfile reads another central directory than the layout check"),
                    ("name", lambda v: dict(v, entries=[("x" + v["entries"][0][0],) + v["entries"][0][1:]] + v["entries"][1:]),
                     "Python's zipfile reads another name, mode or content")):
                br.zip_layout = lambda data, name, change=change: (lambda p, v: (p, change(v)))(*layout_check(data, name))
                problems = br.archive_entries(a["whl"])[1]
                self.assertEqual(len(problems), 1, (label, problems))
                self.assertIn(text, problems[0], label)
            br.tar_layout = lambda data: (lambda p, v: (p, dict(v, entries=v["entries"][:-1])))(*tar_check(data))
            problems = br.archive_entries(a["sdist"])[1]
            self.assertEqual(len(problems), 1, problems)
            self.assertIn("Python's tarfile reads other entries than the layout check (24 entries; checked: 23)", problems[0])
        finally:
            br.zip_layout, br.tar_layout = layout_check, tar_check

    def test_G1_PKG_13b_compare_refuses_links_and_source_folders(self):
        """RV10-SAFE-1: a downloads folder whose archives or SHA256SUMS are symbolic links (into the build output
        folder, or anywhere) is refused before the build, with --draft and with --release, and the files of the
        build folder stay as they are; compare() refuses a pair that is one file (a hard link, or the same folder on
        both sides). RV10-SAFE-2: a folder inside the source folder (one that tools/gen_files.py owns, or any other)
        is refused before the build, and the downloads saved there stay."""
        a = built()
        v = a["v"]
        public = sorted([os.path.basename(a[k]) for k in ("mcpb", "whl", "sdist")])
        src, dist = STATE["b"], STATE["dist_b"]
        own = os.path.join(os.path.abspath(dist), v)
        refused = "\nRESULT FAIL (nothing was built or compared)\n"
        link_text = ("FAIL compare: %s in %s is a link; the build may replace the file it points to, which would then be "
                     "compared with itself. Copy the downloads into a folder of their own as plain files" + refused)
        saved = dict((n, rb(os.path.join(own, n))) for n in os.listdir(own) if os.path.isfile(os.path.join(own, n)))
        plain = os.path.abspath(os.path.join(STATE["base"], "a", "downloads-plain-13b"))
        os.makedirs(plain)
        for n in public + ["SHA256SUMS"]:
            shutil.copy2(os.path.join(a["dir"], n), os.path.join(plain, n))
        cases = []
        try:
            links = os.path.abspath(os.path.join(STATE["base"], "b", "downloads-links-13b"))
            os.makedirs(links)
            for n in public + ["SHA256SUMS"]:
                os.symlink(os.path.join(own, n), os.path.join(links, n))
            cases.append((links, public[0]))
            sums_link = os.path.abspath(os.path.join(STATE["base"], "b", "downloads-sums-link-13b"))
            os.makedirs(sums_link)
            for n in public:
                shutil.copy2(os.path.join(a["dir"], n), os.path.join(sums_link, n))
            os.symlink(os.path.join(plain, "SHA256SUMS"), os.path.join(sums_link, "SHA256SUMS"))
            cases.append((sums_link, "SHA256SUMS"))
        except (OSError, NotImplementedError):
            pass                     # file symbolic links need Developer Mode or an administrator on Windows
        for named, first in cases:
            for mode in ("--draft", "--release"):
                code, out = run_build(src, dist, mode, "--compare", named)
                self.assertEqual((code, out), (1, link_text % (first, named)), (named, mode))
                self.assertEqual(dict((n, rb(os.path.join(own, n))) for n in saved), saved, (named, mode))
        # hard links are files of their own name: the build replaces its file and the download keeps its bytes;
        # but a pair that is one file when compare() reads it is the build's own file, never a download
        br = tool("build_release", src)
        hard = os.path.abspath(os.path.join(STATE["base"], "b", "downloads-hard-13b"))
        os.makedirs(hard)
        try:
            for n in public:
                os.link(os.path.join(own, n), os.path.join(hard, n))
        except (OSError, NotImplementedError):
            hard = None
        for other, written in [(own, None)] + ([(hard, public)] if hard else []):
            errors, notes = br.compare(own, other, written)
            self.assertEqual(errors, ["%s: %s is the build's own file %s, not a download"
                                      % (n, os.path.join(other, n), os.path.join(own, n))
                                      for n in (written or br.archive_names(own))], other)
            self.assertNotIn("archive bytes", " ".join(notes), other)          # no archive was compared
        if hard:
            code, out = run_compare(hard)
            self.assertEqual(code, 1, out)
            self.assertIn("\nFAIL compare: %s: %s is the build's own file" % (public[0], os.path.join(hard, public[0])), out)
            self.assertTrue(out.endswith("\nRESULT FAIL (compare %s with %s)\n" % (own, hard)), out)
        # inside the source folder: the folders that tools/gen_files.py owns (a build would delete the downloads
        # there) and any other folder there
        srcabs = os.path.abspath(src)
        for sub in ("generated", "plugins/tye-mcp", "examples/hosts", "plugins/tye-mcp/server", "."):
            named = os.path.abspath(os.path.join(src, sub, "downloads-13b"))
            os.makedirs(named)
            self.addCleanup(shutil.rmtree, named, True)
            for n in public + ["SHA256SUMS"]:
                shutil.copy2(os.path.join(a["dir"], n), os.path.join(named, n))
            before = dict((n, rb(os.path.join(named, n))) for n in os.listdir(named))
            for mode in ("--draft", "--release"):
                code, out = run_build(src, dist, mode, "--compare", named)
                self.assertEqual((code, out), (1, "FAIL compare: %s is inside the source folder %s, where the build rewrites "
                                               "generated/, plugins/tye-mcp/ and examples/hosts/ and would delete "
                                               "downloads saved there; put the downloads in a folder outside the source "
                                               "folder%s" % (named, srcabs, refused)), (sub, mode))
                self.assertEqual(dict((n, rb(os.path.join(named, n))) for n in os.listdir(named)), before, (sub, mode))
            shutil.rmtree(named)
        # the plain copies outside the source folder are compared as before
        code, out = run_compare(plain)
        self.assertEqual(code, 0, out)
        self.assertEqual(out.count("archive bytes identical"), 3, out)

    def test_G1_PKG_13c_build_ends_with_a_result_line(self):
        """RV9C-CRASH-1: a folder named like an asset in <dist root>/<version> (every system), and a read-only file
        with an asset name there (Windows, where it cannot be removed), end the build with one FAIL line and "RESULT
        FAIL (nothing was built or compared)", no traceback. RV9C-CRASH-2: a RELEASED marker ends --draft and --draft
        --compare with the hint to build with --dist into another folder and a RESULT FAIL line, and --rehash with a
        RESULT FAIL line. RV9-REG-4: the module docstring says what happens to the other files of that folder."""
        a = built()
        v, src = a["v"], STATE["b"]
        mcpb = os.path.basename(a["mcpb"])
        result = "RESULT FAIL (nothing was built or compared)\n"
        root = os.path.abspath(os.path.join(STATE["base"], "b", "dist-asset-folder-13c"))
        os.makedirs(os.path.join(root, v, mcpb))
        code, out = run_build(src, root, "--draft")
        self.assertEqual(code, 1, out)
        self.assertNotIn("Traceback", out)
        self.assertRegex(out, r"\nFAIL cannot remove %s \(.+\)\n%s$" % (re.escape(os.path.join(root, v, mcpb)),
                                                                        re.escape(result)))
        self.assertTrue(os.path.isdir(os.path.join(root, v, mcpb)))
        if os.name == "nt":
            ro = os.path.abspath(os.path.join(STATE["base"], "b", "dist-read-only-13c"))
            os.makedirs(os.path.join(ro, v))
            p = os.path.join(ro, v, "SHA256SUMS")
            with open(p, "wb") as f:
                f.write(b"old\n")
            os.chmod(p, 0o444)
            self.addCleanup(os.chmod, p, 0o666)
            code, out = run_build(src, ro, "--draft")
            self.assertEqual(code, 1, out)
            self.assertNotIn("Traceback", out)
            self.assertRegex(out, r"\nFAIL cannot remove %s \(.+\)\n%s$" % (re.escape(p), re.escape(result)))
            self.assertEqual(rb(p), b"old\n")
        # RELEASED
        dl = os.path.abspath(os.path.join(STATE["base"], "a", "downloads-13c"))
        os.makedirs(dl)
        for n in sorted([os.path.basename(a[k]) for k in ("mcpb", "whl", "sdist")]):
            shutil.copy2(os.path.join(a["dir"], n), os.path.join(dl, n))
        rel_root = os.path.abspath(os.path.join(STATE["base"], "b", "dist-released-13c"))
        rel_out = os.path.join(rel_root, v)
        os.makedirs(rel_out)
        open(os.path.join(rel_out, "RELEASED"), "w").close()
        hint = ("FAIL %s holds a RELEASED marker; a published version is never rebuilt\n"
                "HINT to rebuild it elsewhere (for example to compare it with the downloads), add --dist AN_EMPTY_FOLDER; "
                "the build then writes into AN_EMPTY_FOLDER%s%s\n%s" % (rel_out, os.sep, v, result))
        for args in (["--draft"], ["--draft", "--compare", dl]):
            code, out = run_build(src, rel_root, *args)
            self.assertEqual((code, out), (1, hint), args)
        code, out = run_build(src, rel_root, "--rehash")
        self.assertEqual((code, out), (1, "FAIL %s holds a RELEASED marker; a published version is never re-signed or "
                                          "rehashed\nRESULT FAIL (nothing was rehashed)\n" % rel_out))
        self.assertEqual(os.listdir(rel_out), ["RELEASED"])
        empty_root = os.path.abspath(os.path.join(STATE["base"], "b", "dist-empty-13c"))
        os.makedirs(os.path.join(empty_root, v))
        code, out = run_build(src, empty_root, "--rehash")
        self.assertEqual(code, 1, out)
        self.assertTrue(out.startswith("FAIL missing in %s: " % os.path.join(empty_root, v)), out)
        self.assertTrue(out.endswith("\nRESULT FAIL (nothing was rehashed)\n"), out)
        doc = " ".join(tool("build_release", src).__doc__.split())
        self.assertIn("any other archive in <dist root>/<version> (a file or folder whose name ends in .mcpb, .whl, "
                      ".tar.gz or .zip, for example an earlier download copied there as \"tye-mcp-<version> (1).mcpb\") "
                      "is noted and never compared, the other files there are not read, and a file with an asset name "
                      "there is replaced by the build", doc)

    def test_G1_PKG_14_sign_mcpb_and_rehash(self):
        a = built()
        src = reset_to_draft(copy_tree(os.path.join(STATE["base"], "s", "repo")))
        shutil.copy2(os.path.join(STATE["a"], "server.json"), os.path.join(src, "server.json"))
        dist = os.path.join(STATE["base"], "s", "dist")
        shutil.copytree(STATE["dist_a"], dist)
        bundle = os.path.join(dist, a["v"], os.path.basename(a["mcpb"]))
        before = rb(bundle)
        der = bytes([0x30, 0x82, 0x00, 0x04, 0x02, 0x02, 0x01, 0x00])          # a dummy DER SEQUENCE
        derfile = os.path.join(STATE["base"], "s", "dummy.der")
        with open(derfile, "wb") as f:
            f.write(der)
        sm = tool("sign_mcpb", src)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(sm.main(["--der", derfile, bundle]), 0, buf.getvalue())
        signed = rb(bundle)
        self.assertEqual(signed, before + b"MCPB_SIG_V1" + struct.pack("<I", len(der)) + der + b"MCPB_SIG_END")
        with zipfile.ZipFile(io.BytesIO(signed)) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(z.read("manifest.json"), zip_members(a["mcpb"])["manifest.json"])
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(sm.main(["--der", derfile, bundle]), 1)            # already signed
        code, out = run_build(src, dist, "--check-only")
        self.assertEqual(code, 1, out)                                          # hashes are stale now
        code, out = run_build(src, dist, "--rehash")
        self.assertEqual(code, 0, out)
        sums = rb(os.path.join(dist, a["v"], "SHA256SUMS")).decode("ascii")
        self.assertIn("%s  %s" % (sha(signed), os.path.basename(bundle)), sums)
        sj = json.loads(rb(os.path.join(src, "server.json")).decode("ascii"))
        self.assertEqual([p["fileSha256"] for p in sj["packages"] if p["registryType"] == "mcpb"], [sha(signed)])
        self.assertEqual(run_build(src, dist, "--check-only")[0], 0)
        # --compare of a signed download with a new build, which is never signed: a signature block (one DER
        # SEQUENCE) at the end of a .mcpb is allowed by the layout check, and the entries are the same, but
        # --compare cannot check a signature, so a block on one side only fails (a real --draft --compare of
        # build B). compare() itself (no_rebuild, with this signed dist as the build's side): the same signed file
        # on both sides passes with a note, and two different blocks fail. A copy without the block
        # (sign_mcpb.py --strip) is the unsigned build again: archive bytes identical (a real build again).
        name = os.path.basename(bundle)
        twin = os.path.abspath(os.path.join(STATE["base"], "s", "signed-twin"))
        shutil.copytree(os.path.join(dist, a["v"]), twin)
        here_b = os.path.join(os.path.abspath(STATE["dist_b"]), a["v"])
        code, out = run_build(STATE["b"], STATE["dist_b"], "--draft", "--compare", twin)
        self.assertEqual(code, 1, out)
        tail = after_build(self, out, here_b)
        self.assertIn("%s: %d entries (%d files), entries identical, OTHER ARCHIVE BYTES DIFFER; archive bytes differ"
                      % (name, len(zip_members(bundle)), len(zip_members(bundle))), tail)
        self.assertIn("FAIL compare: %s in %s: a signature block of %d bytes that the other file does not have; "
                      "--compare cannot check a signature" % (name, twin, len(signed) - len(before)), tail)
        self.assertEqual(tail.count("member hashes identical"), 5, out)
        self.assertTrue(tail.endswith("\nRESULT FAIL (compare %s with %s)\n" % (here_b, twin)), out)
        code, out = run_compare(twin, src, dist)
        self.assertEqual(code, 0, out)
        self.assertIn("%s: the same signature block of %d bytes in both; --compare does not check it (use mcpb verify)"
                      % (name, len(signed) - len(before)), out)
        self.assertIn("%s: %d entries" % (name, len(zip_members(bundle))), out)
        self.assertEqual(out.count("archive bytes identical"), 6, out)
        other_sig = os.path.join(STATE["base"], "s", "other-signature")
        shutil.copytree(twin, other_sig)
        with open(os.path.join(other_sig, name), "r+b") as f:                   # another DER SEQUENCE, same length
            f.seek(len(before) + 15 + 4)
            f.write(b"\x02\x02\x01\x01")
        code, out = run_compare(other_sig, src, dist)
        self.assertEqual(code, 1, out)
        self.assertIn("FAIL compare: %s: the signature blocks differ" % name, out)
        unsigned = os.path.join(STATE["base"], "s", "unsigned-copy")
        os.makedirs(unsigned)
        shutil.copy2(bundle, os.path.join(unsigned, name))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(sm.main(["--strip", os.path.join(unsigned, name)]), 0)
        code, out = run_compare(unsigned, src, dist)
        self.assertEqual(code, 1, out)                                          # the local one is still signed
        code, out = run_build(STATE["b"], STATE["dist_b"], "--draft", "--compare", unsigned)
        self.assertEqual(code, 0, out)
        tail = after_build(self, out, here_b)
        self.assertIn("%s: %d entries (%d files), names, types, modes and member hashes identical; archive bytes "
                      "identical" % (name, len(zip_members(bundle)), len(zip_members(bundle))), tail)
        self.assertTrue(tail.endswith("\nRESULT PASS (compare %s with %s)\n" % (here_b, os.path.abspath(unsigned))), out)
        # --rehash --drafts: the hash rows of the release notes and the docs page (a stale hash too)
        drafts = os.path.join(STATE["base"], "s", "drafts")
        os.makedirs(drafts)
        public = [l.split("  ", 1)[1] for l in sums.splitlines()]
        md = "<!-- replace each SHA256-PENDING -->\n```\n%s  %s\n%s\n```\n" % (
            "0" * 64, public[0], "\n".join("SHA256-PENDING  " + n for n in public[1:]))
        html = "".join("<tr><td><code>%s</code></td><td><code>SHA256-PENDING</code></td></tr>\n" % n for n in public)
        for name, text in (("notes.md", md), ("page.html", html)):
            with open(os.path.join(drafts, name), "w", encoding="ascii", newline="\n") as f:
                f.write(text)
        code, out = run_build(src, dist, "--rehash", "--drafts", drafts)
        self.assertEqual(code, 0, out)
        for name in ("notes.md", "page.html"):
            text = rb(os.path.join(drafts, name)).decode("ascii")
            self.assertNotIn("<code>SHA256-PENDING</code>", text)
            self.assertNotIn("\nSHA256-PENDING  ", text)
            for line in sums.splitlines():
                h, n = line.split("  ", 1)
                self.assertIn(line if name == "notes.md" else "<code>%s</code></td><td><code>%s</code>" % (n, h), text)
        with open(os.path.join(drafts, "page.html"), "a", encoding="ascii", newline="\n") as f:
            f.write("<tr><td><code>other.zip</code></td><td><code>SHA256-PENDING</code></td></tr>\n")
        code, out = run_build(src, dist, "--rehash", "--drafts", drafts)
        self.assertEqual(code, 1, out)                                          # a row left: FAIL
        self.assertIn("1 SHA256-PENDING rows or cells left", out)
        # a Windows editor's CRLF line ends, blanks after a row and an indented row are filled as well and
        # keep their line ends; a row that no public file fills still fails
        crlf = os.path.join(STATE["base"], "s", "drafts-crlf")
        os.makedirs(crlf)
        rows = ["SHA256-PENDING  %s%s" % (n, [" ", "\t", ""][i % 3]) for i, n in enumerate(public)]
        files = {"notes.md": "<!-- SHA256-PENDING rows -->\r\n```\r\n" + "\r\n".join(rows) + "\r\n```\r\n",
                 "page.html": "".join("<tr><td><code>%s</code></td>\r\n  <td><code>SHA256-PENDING</code></td></tr>\r\n"
                                      % n for n in public),
                 "indent.md": "    SHA256-PENDING  %s  \n" % public[0]}
        for name, text in files.items():
            with open(os.path.join(crlf, name), "wb") as f:
                f.write(text.encode("ascii"))
        code, out = run_build(src, dist, "--rehash", "--drafts", crlf)
        self.assertEqual(code, 0, out)
        self.assertEqual(rb(os.path.join(crlf, "notes.md")).decode("ascii"),
                         "<!-- SHA256-PENDING rows -->\r\n```\r\n" + "\r\n".join(sums.splitlines()) + "\r\n```\r\n")
        self.assertEqual(rb(os.path.join(crlf, "page.html")).decode("ascii"), "".join(
            "<tr><td><code>%s</code></td>\r\n  <td><code>%s</code></td></tr>\r\n" % (l.split("  ")[1], l.split("  ")[0])
            for l in sums.splitlines()))
        self.assertEqual(rb(os.path.join(crlf, "indent.md")).decode("ascii"), "    %s\n" % sums.splitlines()[0])
        with open(os.path.join(crlf, "notes.md"), "ab") as f:
            f.write(b"SHA256-PENDING  other.zip \r\n")
        code, out = run_build(src, dist, "--rehash", "--drafts", crlf)
        self.assertEqual(code, 1, out)
        self.assertIn("1 SHA256-PENDING rows or cells left", out)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(sm.main(["--strip", bundle]), 0)
        self.assertEqual(rb(bundle), before)                                    # --strip restores the bytes
        open(os.path.join(dist, a["v"], "RELEASED"), "w").close()
        with contextlib.redirect_stdout(io.StringIO()) as o:
            self.assertEqual(sm.main(["--der", derfile, bundle]), 1)
        self.assertIn("RELEASED", o.getvalue())
        self.assertEqual(rb(bundle), before)
        code, out = run_build(src, dist, "--rehash")
        self.assertEqual(code, 1, out)
        code, out = run_build(src, dist, "--draft")
        self.assertEqual(code, 1, out)
        self.assertIn("RELEASED", out)

    def test_G1_PKG_15_icons(self):
        """The committed icons and every shipped icon. With owner_go.logo set (the go of 2026-12-19) they are
        the logo file, and the placeholder generator makes none of them; without the go (a copy with the go
        taken out) they are the generated placeholder, as before."""
        a = built()
        png = tool("png_tools")
        w, h, px400 = png.read_png(rb(os.path.join(common.PKG, "assets", "icon-400.png")))
        self.assertEqual((w, h, len(px400)), (400, 400, 400 * 400 * 4))
        self.assertTrue(png.corners_transparent(w, h, px400))
        i400 = rb(os.path.join(common.PKG, "assets", "icon-400.png"))
        self.assertEqual(i400[25], 6)                                           # colour type RGBA
        i512 = rb(os.path.join(common.PKG, "assets", "icon-512.png"))
        w, h, px512 = png.read_png(i512)
        self.assertEqual((w, h), (512, 512))
        self.assertTrue(png.corners_transparent(w, h, px512))
        self.assertEqual(i512[25], 6)                                           # colour type RGBA
        self.assertEqual(rb(os.path.join(common.PKG, "plugins", "tye-mcp", "assets", "icon.png")), i512)
        self.assertEqual(px400, png.resize_box(512, 512, px512, 400, 400))
        rel = release_of(common.PKG)
        gen = tool("gen_files")
        self.assertTrue(rel["owner_go"].get("logo"), "the logo go of 2026-12-19 is recorded in release.json")
        # the approved logo file, byte for byte, never the generated placeholder
        self.assertEqual((sha(i512), len(i512)), (common.LOGO_SHA256, common.LOGO_BYTES))
        self.assertNotEqual(px512, png.placeholder(512))
        self.assertIsNone(gen.logo_problem(common.PKG, rel))
        # every shipped icon of the draft build (copy a keeps the go) is that file: the three bundles (icon.png,
        # the one entry of their icons list) and the Claude Code plugin; the wheel and sdist carry none
        ca = rb(os.path.join(STATE["a"], "assets", "icon-512.png"))
        self.assertEqual(ca, i512)
        for k in ("mcpb", "noruntime", "uv"):
            files = zip_members(a[k])
            m = json.loads(files["manifest.json"].decode("ascii"))
            self.assertEqual((m["icon"], m["icons"]), ("icon.png", [{"src": "icon.png", "size": "512x512"}]), k)
            self.assertEqual(files["icon.png"], i512, k)
        self.assertEqual(zip_members(a["plugin"])["assets/icon.png"], i512)
        self.assertEqual(rb(os.path.join(STATE["a"], "plugins", "tye-mcp", "assets", "icon.png")), i512)
        self.assertEqual([n for n in zip_members(a["whl"]) if n.endswith(".png")], [])
        with tarfile.open(a["sdist"]) as tf:
            self.assertEqual([n for n in tf.getnames() if n.endswith(".png")], [])
        # the placeholder generator is not used for the icons of a build with the go: a private gen_files
        # whose png_tools cannot make a placeholder still writes the same icons in draft mode; in release mode
        # it makes the placeholder only to compare (refusing it as the logo), never as an icon
        def no_placeholder_gen():
            g = importlib.util.module_from_spec(importlib.util.spec_from_file_location(
                "g1pkg15_gen", os.path.join(STATE["a"], "tools", "gen_files.py")))
            g.__spec__.loader.exec_module(g)
            real = g._tool
            calls = []

            def patched(name):
                mod = real(name)
                if name == "png_tools":
                    def refuse(*args, **kw):
                        calls.append(args)
                        raise AssertionError("the placeholder generator was used")
                    mod.placeholder = refuse
                    mod.placeholder_png = refuse
                return mod
            g._tool = patched
            return g, calls
        g, calls = no_placeholder_gen()
        errors = []
        files = g.icon_files(STATE["a"], release_of(STATE["a"]), errors, "draft")
        self.assertEqual((errors, calls), ([], []))
        self.assertEqual(files["assets/icon-512.png"], i512)
        self.assertEqual(files["assets/icon-400.png"], i400)
        self.assertEqual(files["plugins/tye-mcp/assets/icon.png"], i512)
        # control: the same private gen_files without the go does reach the placeholder generator
        rel_open = release_of(STATE["a"])
        rel_open["owner_go"]["logo"] = None
        with self.assertRaises(AssertionError):
            g.icon_files(STATE["a"], rel_open, [], "draft")
        self.assertTrue(calls)
        # without the go (a copy with it taken out and the icons generated again): the placeholder, as before
        n = copy_tree(os.path.join(STATE["base"], "nologo", "repo"))
        rel_n = release_of(n)
        rel_n["owner_go"]["logo"] = None
        write_release(n, rel_n)
        errors = []
        for path, data in tool("gen_files", n).icon_files(n, rel_n, errors, "draft").items():
            with open(os.path.join(n, *path.split("/")), "wb") as f:
                f.write(data)
        self.assertEqual(errors, [])
        self.assertEqual(png.read_png(rb(os.path.join(n, "assets", "icon-512.png"))), (512, 512, png.placeholder(512)))
        self.assertEqual(png.read_png(rb(os.path.join(n, "assets", "icon-400.png")))[2],
                         png.resize_box(512, 512, png.placeholder(512), 400, 400))
        # with the logo go set, release mode refuses the placeholder as the logo; draft mode does not
        rel_n["owner_go"]["logo"] = {"date": "2026-12-19", "note": "test fixture only, not a real approval"}
        errors = []
        gen.icon_files(n, rel_n, errors, "release")
        self.assertTrue(any("still the generated placeholder" in e for e in errors), errors)
        self.assertIn("still the generated placeholder", gen.logo_problem(n, rel_n))
        errors = []
        gen.icon_files(n, rel_n, errors, "draft")
        self.assertEqual(errors, [])
        # round trip of the standard-library codec
        self.assertEqual(png.read_png(png.write_png(400, 400, px400)), (400, 400, px400))

    def test_G1_PKG_16_release_gate(self):
        built()

        def gate(src, name):
            dist = os.path.join(STATE["base"], name, "dist-release")
            code, out = run_build(src, dist, "--release")
            self.assertEqual(code, 1, out)
            self.assertFalse(os.path.exists(dist), out)                              # nothing built
            blockers = re.findall(r"^BLOCKER (\S+): ", out, re.M)
            m = re.search(r"^RESULT FAIL: --release is blocked by (\d+) items", out, re.M)
            self.assertTrue(m and int(m.group(1)) == len(blockers), out[-500:])
            lines = [b for b in blockers if re.search(r":\d+$", b)]
            return out, [b for b in blockers if b not in lines], lines

        # a) the draft values (copy a): the AC10 items that are still open by name, plus each line of a
        #    hand-written public file that still holds a placeholder or a DRAFT marker (path:line). The values
        #    approved on 2026-12-08 (the licence and its LICENSE text, github_org, author_name and the
        #    owner_go entries of common.APPROVED_GO) and the logo go of 2026-12-19 are recorded, so they block
        #    no more
        rel_a = release_of(STATE["a"])
        for k, v in common.APPROVED.items():
            self.assertEqual(rel_a[k], v, k)
        for k in common.APPROVED_GO:
            self.assertTrue(isinstance(rel_a["owner_go"][k], dict)
                            and rel_a["owner_go"][k]["date"] == common.APPROVED_GO_DATES[k], k)
        lic = rb(os.path.join(STATE["a"], "LICENSE"))
        self.assertEqual((sha(lic), len(lic)), (common.APACHE_LICENSE_SHA256, common.APACHE_LICENSE_BYTES))
        out, named, lines = gate(STATE["a"], "a")
        want = ["release_date", "plans_url"] + ["owner_go." + k for k in OPEN_GO]
        if os.path.isdir(os.path.join(STATE["a"], "docs", "th")):
            want.append("owner_go.thai")
        self.assertEqual(sorted(named), sorted(want))
        self.assertEqual(sorted(lines), hand_written_hits(STATE["a"]))
        for x in ("YYYY-MM-DD", "PLANS-PAGE"):
            self.assertIn(x, out)
        for x in ["LICENSE", "github_org", "author_name"] + ["owner_go." + k for k in common.APPROVED_GO]:
            self.assertNotIn("BLOCKER %s: " % x, out)
        self.assertNotIn(LICENSE_LINE, out)
        # b) every approval and value set (no file rewritten by any tool): the lines of the hand-written
        #    files still block, each by path and line; planted lines prove README, CHANGELOG and the
        #    other public files are read, in any letter case, with a DRAFT marker split over two lines
        #    (listed at the line of its "<!--"), and in a file inside generated/, plugins/tye-mcp/ or
        #    examples/hosts/ that gen_files.py does not write
        v = copy_tree(os.path.join(STATE["base"], "v", "repo"))
        set_release_values(v)
        planted = []
        for p, text in (("README.md", "See https://github.com/OWNER-ORG/tye-mcp."),
                        ("CHANGELOG.md", "## [9.9.9] - YYYY-MM-DD"),
                        ("QUICKSTART.md", "Plans: https://tylellm.com/PLANS-PAGE"),
                        ("SUPPORT.md", "License: LicenseRef-Pending"),
                        ("docs/FAQ.md", "<!-- DRAFT: planted by G1_PKG_16 -->"),
                        ("docs/install/claude-code.md", "Run `/plugin marketplace add OWNER-ORG/tye-mcp`."),
                        (".github/ISSUE_TEMPLATE/config.yml", "# OWNER-ORG planted by G1_PKG_16"),
                        ("docs/network.md", "See https://github.com/owner-org/tye-mcp (planted in small letters)."),
                        ("docs/python.md", "<!--\nDRAFT: planted by G1_PKG_16, split over two lines -->"),
                        ("docs/DATA.md", "<!-- draft: planted by G1_PKG_16 in small letters -->"),
                        ("docs/errors.md", "Checked in Yyyy-Mm (planted by G1_PKG_16)."),
                        ("generated/notes.md", "OWNER-ORG planted by G1_PKG_16"),
                        ("plugins/tye-mcp/notes.md", "Plans-Page planted by G1_PKG_16"),
                        ("examples/hosts/notes.md", "licenseref-pending planted by G1_PKG_16")):
            full = os.path.join(v, *p.split("/"))
            old = rb(full).decode("ascii") if os.path.exists(full) else ""
            self.assertTrue(old.endswith("\n") or not old, p)
            write_text(full, old + text + "\n")
            planted.append("%s:%d" % (p, old.count("\n") + 1))
        out, named, lines = gate(v, "v")
        self.assertEqual(named, [], out)
        self.assertEqual(sorted(lines), hand_written_hits(v))
        for p in planted:
            self.assertIn(p, lines)
        split = [p for p in planted if p.startswith("docs/python.md:")][0]
        self.assertNotIn("docs/python.md:%d" % (int(split.rsplit(":", 1)[1]) + 1), lines)
        self.assertIn("left in a hand-written public file; edit it by hand", out)
        # c) the logo go is set but assets/icon-512.png is still the generated placeholder
        png = tool("png_tools", v)
        with open(os.path.join(v, "assets", "icon-512.png"), "wb") as f:
            f.write(png.write_png(512, 512, png.placeholder(512)))
        out, named, lines = gate(v, "v2")
        self.assertEqual(named, ["assets/icon-512.png"], out)
        self.assertIn("still the generated placeholder", out)
        # d) thai joins the list only when docs/th exists
        t = reset_to_draft(copy_tree(os.path.join(STATE["base"], "t", "repo")))
        os.makedirs(os.path.join(t, "docs", "th"), exist_ok=True)
        out, named, lines = gate(t, "t")
        self.assertIn("owner_go.thai", named)
        # f) only the files that gen_files.py writes, by exact name, count as generated; any other file in
        #    the folders it owns (generated/ too) is reported by the generated-files check
        gen = tool("gen_files", t)
        self.assertEqual(gen.generated_paths(), set(gen.outputs(t, "draft")[0]))
        for p, want in (("generated/mcpb-manifest.json", True), ("examples/hosts/cursor_mcp.json", True),
                        ("plugins/tye-mcp/server/tye_mcp_server.py", True), ("generated/notes.md", False),
                        ("plugins/tye-mcp/notes.md", False), ("examples/hosts/notes.md", False)):
            self.assertEqual(gen.is_generated(p), want, p)
        strays = ("generated/stray.md", "plugins/tye-mcp/stray.md", "examples/hosts/stray.md")
        for p in strays:
            write_text(os.path.join(t, *p.split("/")), "stray\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = gen.main(["--src", t, "--draft", "--check"])
        self.assertEqual(code, 1, buf.getvalue())
        for p in strays:
            self.assertIn("not generated %s\n" % p, buf.getvalue())
        # g) a placeholder value of release.json and the LICENSE placeholder line count in any letter case
        rel_v = release_of(v)
        rel_v["github_org"] = "Owner-Org"
        write_release(v, rel_v)
        write_text(os.path.join(v, "LICENSE"), LICENSE_LINE.lower() + "\n")
        out, named, lines = gate(v, "v3")
        self.assertEqual(sorted(named), ["LICENSE", "assets/icon-512.png", "github_org"], out)
        # e) --draft passes (setUpModule) and a release-ready copy passes --release
        self.assertEqual(STATE["code_a"], 0)
        release_build()
        self.assertIn("RESULT PASS (release build", STATE["release_log"])
        self.assertEqual(hand_written_hits(STATE["release_src"]), [])

    def test_G1_PKG_17_draft_licence(self):
        a = built()
        # owner_go.licence is set (2026-12-08): a draft build names the approved licence in every
        # licence field, and no field says LicenseRef-Pending any more
        rel = release_of(STATE["a"])
        self.assertTrue(rel["owner_go"]["licence"])
        self.assertEqual(rel["license_spdx"], common.APPROVED["license_spdx"])
        texts = {
            "manifest": json.loads(zip_members(a["mcpb"])["manifest.json"].decode("ascii"))["license"],
            "plugin.json": json.loads(rb(os.path.join(STATE["a"], "plugins", "tye-mcp", ".claude-plugin",
                                                      "plugin.json")).decode("ascii"))["license"],
        }
        with zipfile.ZipFile(a["whl"]) as z:
            md = z.read("tye_mcp-%s.dist-info/METADATA" % a["v"]).decode("ascii")
        texts["METADATA"] = re.search(r"^License-Expression: (.*)$", md, re.M).group(1)
        texts["pyproject"] = re.search(r'^license = "([^"]*)"$', rb(os.path.join(STATE["a"], "pyproject.toml"))
                                       .decode("ascii"), re.M).group(1)
        for k, val in texts.items():
            self.assertEqual(val, common.APPROVED["license_spdx"], k)
        paths = ("generated/mcpb-manifest.json", "generated/mcpb-manifest-uv.json", "pyproject.toml",
                 "plugins/tye-mcp/.claude-plugin/plugin.json")
        for path in paths:
            self.assertNotIn("LicenseRef-Pending", rb(os.path.join(STATE["a"], *path.split("/"))).decode("ascii"), path)
        self.assertNotIn("LicenseRef-Pending", md.split("\n\n", 1)[0])
        # LICENSE is the Apache License 2.0 text, byte for byte, in the tree and in every archive
        lic = rb(os.path.join(STATE["a"], "LICENSE"))
        self.assertEqual((sha(lic), len(lic)), (common.APACHE_LICENSE_SHA256, common.APACHE_LICENSE_BYTES))
        members = {"mcpb": "LICENSE", "noruntime": "LICENSE", "uv": "LICENSE", "plugin": "LICENSE",
                   "whl": "tye_mcp-%s.dist-info/licenses/LICENSE" % a["v"]}
        for k, name in sorted(members.items()):
            self.assertEqual(zip_members(a[k]).get(name), lic, "%s!%s" % (k, name))
        with tarfile.open(a["sdist"], "r:gz") as t:
            self.assertEqual(t.extractfile("tye_mcp-%s/LICENSE" % a["v"]).read(), lic, "sdist!LICENSE")
        # the README says that tye-mcp is under the Apache License, and that sentence reaches the bundle
        # and the PyPI description (NOTICE says the name and logo "are not licensed under the Apache
        # License"; that negative does not count as the claim)
        self.assertTrue(LICENCE_CLAIM_RE.search("is licensed under the Apache License"))
        self.assertFalse(LICENCE_CLAIM_RE.search("are not licensed under the Apache\nLicense."))
        self.assertTrue(LICENCE_CLAIM_RE.search(zip_members(a["mcpb"])["README.md"].decode("ascii")))
        self.assertTrue(LICENCE_CLAIM_RE.search(md.split("\n\n", 1)[1]))
        self.assertFalse(LICENCE_CLAIM_RE.search(rb(os.path.join(STATE["a"], "NOTICE")).decode("ascii")))
        # the committed generated files carry the licence value of the tree (license_spdx, because
        # owner_go.licence is set), in either mode
        want = common.tree_licence()
        self.assertEqual(want, common.APPROVED["license_spdx"])
        for path in paths:
            text = rb(os.path.join(common.PKG, *path.split("/"))).decode("ascii")
            if path.endswith(".toml"):
                got = re.search(r'^license = "([^"]*)"$', text, re.M).group(1)
            else:
                got = json.loads(text)["license"]
            self.assertEqual(got, want, path)
            self.assertNotIn("LicenseRef-Pending", text, path)
        # the gate that is no longer open still works: in a light copy with owner_go.licence null and the
        # LICENSE placeholder line, every licence field says LicenseRef-Pending in both modes, and
        # --release lists LICENSE and owner_go.licence
        p = copy_tree(os.path.join(STATE["base"], "p", "repo"))
        prel = release_of(p)
        prel["owner_go"]["licence"] = None
        write_release(p, prel)
        write_text(os.path.join(p, "LICENSE"), LICENSE_LINE + "\n")
        for mode in ("draft", "release"):
            files = tool("gen_files", p).outputs(p, mode)[0]
            for path in paths:
                text = files[path].decode("ascii")
                self.assertIn("LicenseRef-Pending", text, "%s (%s)" % (path, mode))
                self.assertNotIn("Apache-2.0", text, "%s (%s)" % (path, mode))
            self.assertEqual(files["plugins/tye-mcp/LICENSE"], (LICENSE_LINE + "\n").encode("ascii"), mode)
        head = tool("build_dist", p).metadata_text(p, prel, "draft").decode("ascii").split("\n\n", 1)[0]
        self.assertIn("License-Expression: LicenseRef-Pending", head)
        self.assertNotIn("Apache-2.0", head)
        names = [n for n, _ in tool("build_release", p).release_blockers(p, prel)]
        self.assertIn("LICENSE", names)
        self.assertIn("owner_go.licence", names)


class TestToolsExtra(unittest.TestCase):
    """Not spec ids: the committed generated files are current, the host emulator resolves all three
    platforms (it starts this computer's route for initialize and tools/list only), and the CI draft
    keeps LF line ends at every checkout."""

    def test_G1_PKG_X1_generated_files_are_current(self):
        # in the mode of the tree: --release on the release commit (whose committed generated files
        # are the release-mode ones), --draft on any other tree
        mode = common.tree_mode()
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = tool("gen_files").main(["--src", common.PKG, "--" + mode, "--check"])
        self.assertEqual(code, 0, "run py -3 -I tools/gen_files.py --%s:\n%s" % (mode, buf.getvalue()))

    def test_G1_PKG_X3_ci_draft_keeps_lf_before_each_checkout(self):
        # with core.autocrlf=true (Git for Windows) the checkout would have CRLF line ends, and the build
        # and the tests stop on a CR byte; the inactive CI draft sets it to false before every checkout
        lines = rb(os.path.join(common.PKG, "tools", "ci", "release.yml.draft")).decode("ascii").split("\n")
        checkouts = [i for i, line in enumerate(lines) if line.strip() == "- uses: actions/checkout@v4"]
        self.assertEqual(len(checkouts), 3)
        for i in checkouts:
            self.assertEqual(lines[i - 1].strip(), "run: git config --global core.autocrlf false", i)
            self.assertTrue(lines[i - 2].strip().startswith("- name: "), i)

    def test_G1_PKG_X2_host_emulator_three_platforms(self):
        a = built()
        ext = os.path.join(common.fresh_dir("emu", create=True), "Claude Extensions", "local.mcpb.tye-mcp")
        os.makedirs(ext)
        with zipfile.ZipFile(a["mcpb"]) as z:
            z.extractall(ext)
        manifest = json.loads(rb(os.path.join(ext, "manifest.json")).decode("ascii"))
        emu = tool("host_emulator")
        uc = {"api_key": common.FAKE_KEY}
        cfgs = dict((p, emu.resolve(manifest, ext, uc, p)) for p in ("win32", "darwin", "linux"))
        self.assertEqual(cfgs["win32"]["command"], "py")
        self.assertEqual(cfgs["win32"]["args"][:1], ["-I"])
        self.assertTrue(os.path.isfile(cfgs["win32"]["args"][1]))
        # replaced (device check DC-2): the host's Python with the same args
        swapped = emu.resolve(manifest, ext, uc, "win32", host_python=sys.executable)
        self.assertEqual((swapped["command"], swapped["args"]), (sys.executable, cfgs["win32"]["args"]))
        for p in ("darwin", "linux"):
            self.assertEqual(cfgs[p]["command"], "/bin/sh")
            self.assertTrue(os.path.isfile(cfgs[p]["args"][0]) and cfgs[p]["args"][0].endswith("run_posix.sh"))
        for p, cfg in cfgs.items():
            self.assertEqual(cfg["env"]["TYE_HOST"], "mcpb", p)
            self.assertEqual(cfg["env"]["TYE_API_KEY"], common.FAKE_KEY, p)
            self.assertEqual(cfg["env"]["TYE_PROXY"], "${user_config.proxy}", p)     # left for the server (unset)
        self.assertIsNone(emu.resolve(manifest, ext, {}, "linux"))                    # required key missing
        # this computer's python route, under the guard, with a closed loopback base (initialize, tools/list)
        here = emu.this_platform()
        cfg = cfgs[here]
        if here != "win32":
            cfg = dict(cfg, command="python3", args=["-I", os.path.join(ext, "server", "tye_mcp_server.py")])
        try:
            argv = emu.insert_guard(emu.local_argv(cfg), common.GUARDED)
        except LookupError as e:
            self.skipTest(str(e))
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        base = "http://127.0.0.1:%d" % port
        env = dict(cfg["env"])
        env["TYE_BASE_URL"] = base
        env.pop("TYE_OUTPUT_DIR")              # keep the run's own temp folder (no default folder is created)
        s = ServerProcess(base, key=None, env_extra=env, name="host-emulator-" + here, argv=argv)
        try:
            init = s.init()["result"]
            self.assertEqual(init["serverInfo"]["name"], "tye-mcp")
            listed = s.request("tools/list", {})["result"]["tools"]
            self.assertEqual([t["name"] for t in listed], TOOLS)
        finally:
            s.stop()


if __name__ == "__main__":
    unittest.main()
