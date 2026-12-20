"""Build the tye-mcp wheel and sdist with zipfile, tarfile and gzip only (no build backend).

Usage (run with -I, from anywhere):
  py -3 -I tools/build_dist.py [--src <repository>] [--out <folder>] [--draft | --release]
                               [--fixed-time YYYY-MM-DD]

Writes <out>/tye_mcp-<v>-py3-none-any.whl and <out>/tye_mcp-<v>.tar.gz. --out defaults to
<parent of the repository>/dist/<version>. The metadata comes from templates/METADATA.in and
release.json; the long description is README.md with every relative link made absolute
(<repository>/blob/v<version>/<path>, or /raw/ for an image; inline links with or without a title,
reference definitions and HTML href and src values), and the sdist's README.md is that same text. A
relative target with a .. part stops the build. The header
fields match the [project] table of templates/pyproject.toml.in (a test compares them).
License-Expression is license_spdx once owner_go.licence is set (in --draft too, the default), else
LicenseRef-Pending. Both archives are reproducible: sorted entries, one fixed timestamp
(--fixed-time, else the draft or release date rule of tools/gen_files.py), fixed modes, no .pyc.

Wheel layout: tye_mcp/__init__.py, __main__.py, tye_mcp_server.py, guide/*.md, then the
.dist-info folder (METADATA, WHEEL, entry_points.txt, licenses/LICENSE, licenses/NOTICE, and RECORD
as the last entry). The sdist has one top folder tye_mcp-<v>/ with PKG-INFO (the METADATA text),
pyproject.toml, README.md, LICENSE, NOTICE, CHANGELOG.md, src/tye_mcp/... and examples/recipes/*.json.
"""

import argparse
import base64
import gzip
import hashlib
import importlib.util
import io
import os
import re
import sys
import tarfile
import zipfile

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
GUIDE = ["overview", "operations", "generators", "placement", "examples", "errors"]
RECIPES = ["bracket_holes_fillets", "flange_bolt_circle", "shaft_keyway"]
PACKAGE = ["__init__.py", "__main__.py", "tye_mcp_server.py"] + ["guide/%s.md" % g for g in GUIDE]
SDIST_TOP = ["pyproject.toml", "README.md", "LICENSE", "NOTICE", "CHANGELOG.md"]
MCP_NAME_RE = re.compile(r"<!--\s*mcp-name:\s*([^ ]+)\s*-->")
ENTRY_POINT = "tye-mcp = tye_mcp.tye_mcp_server:cli"


def _tool(name):
    spec = importlib.util.spec_from_file_location("tye_tools_" + name, os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def normalise(name):
    """Wheel file name form of a project name (PEP 503 normalised, then - to _)."""
    return re.sub(r"[-_.]+", "-", name).lower().replace("-", "_")


def read(src, rel):
    with open(os.path.join(src, *rel.split("/")), "rb") as f:
        return f.read()


# Link forms of the long description: an inline link or image [text](target) or [text](target "title")
# (also 'title' and <target>), a reference definition [label]: target, and an HTML href or src value.
LINK_RE = re.compile(r"(\]\()(<[^<>\n]*>|[^)\s]+)((?:[ \t]+(?:\"[^\"\n]*\"|'[^'\n]*'))?[ \t]*\))")
REF_DEF_RE = re.compile(r"(?m)^( {0,3}\[(?!\^)[^\]\n]+\]:[ \t]*)(<[^<>\n]*>|[^\s<>]+)")
TAG_RE = re.compile(r"<[A-Za-z][^<>]*>")
ATTR_RE = re.compile(r"(?i)(\s(href|src)\s*=\s*)(\"[^\"]*\"|'[^']*')")
RELATIVE_TARGET_RE = re.compile(r"^(?![A-Za-z][A-Za-z0-9+.-]*:)(?![#/])")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp")


def _is_image(text, close):
    """True when the ] at text[close] ends the text of an image, ![...] (nested brackets counted)."""
    depth = 0
    for i in range(close, -1, -1):
        if text[i] == "]":
            depth += 1
        elif text[i] == "[":
            depth -= 1
            if depth == 0:
                return i > 0 and text[i - 1] == "!"
    return False


def link_targets(text):
    """(start, end, target, image) of every link target of text in the forms above, by position. The
    target keeps its <> brackets; image is true for ![...](...) and an src value."""
    out = [(m.start(2), m.end(2), m.group(2), _is_image(text, m.start())) for m in LINK_RE.finditer(text)]
    out += [(m.start(2), m.end(2), m.group(2), False) for m in REF_DEF_RE.finditer(text)]
    for t in TAG_RE.finditer(text):
        for a in ATTR_RE.finditer(t.group(0)):
            s = t.start() + a.start(3) + 1
            out.append((s, s + len(a.group(3)) - 2, a.group(3)[1:-1], a.group(2).lower() == "src"))
    return sorted(out)


def relative_target(target):
    """The repository path of a relative target (brackets and leading ./ removed), else None."""
    t = target[1:-1] if target.startswith("<") and target.endswith(">") else target
    if not t or not RELATIVE_TARGET_RE.match(t):
        return None
    while t.startswith("./"):
        t = t[2:]
    return t


def leaves_folder(path):
    """True when a relative target has a .. part (on PyPI it would point outside the repository)."""
    return ".." in re.split(r"[/\\]", re.split(r"[?#]", path)[0])


def absolute_links(text, repo_url, version):
    """README.md with every relative link target made absolute (all forms of link_targets()):
    <repo>/blob/v<version>/<path>, or <repo>/raw/v<version>/<path> for an image (![...](...), an src value
    or a target with an image file extension), so PyPI shows the picture. PyPI shows the long
    description on pypi.org, where a relative link would give 404. Targets with a scheme (https:,
    mailto:), a leading / and in-page anchors (#...) are kept; so is a target with a .. part, which
    checks() refuses."""
    out, last = [], 0
    for start, end, target, image in link_targets(text):
        path = relative_target(target)
        if start < last or path is None or leaves_folder(path):
            continue
        raw = image or re.split(r"[?#]", path)[0].lower().endswith(IMAGE_EXT)
        new = "%s/%s/v%s/%s" % (repo_url, "raw" if raw else "blob", version, path)
        out += [text[last:start], "<%s>" % new if target.startswith("<") else new]
        last = end
    return "".join(out) + text[last:]


def link_problems(text):
    """The problems of a long description: a relative link target of any form, and an image whose
    target is a GitHub /blob/ page (PyPI would show no picture)."""
    problems = []
    for _start, _end, target, image in link_targets(text):
        if relative_target(target) is not None:
            problems.append("a relative link (%s); it breaks on PyPI" % target)
        elif image and re.match(r"^<?https://github\.com/[^/]+/[^/]+/blob/", target):
            problems.append("an image link to a /blob/ page (%s); use /raw/" % target)
    return problems


def long_description(src, rel, mode):
    """README.md as the PyPI long description (absolute links). The sdist carries the same text as its
    README.md, so a wheel built from the sdist gets the same Description as PKG-INFO."""
    gen = _tool("gen_files")
    vals = gen.values(rel, mode)
    return absolute_links(read(src, "README.md").decode("ascii"), vals["REPO_URL"], rel["version"])


def metadata_text(src, rel, mode):
    """METADATA (and PKG-INFO): the rendered header, an empty line, then the long description."""
    gen = _tool("gen_files")
    vals = gen.values(rel, mode)
    head = gen.render(read(src, "templates/METADATA.in").decode("ascii"), vals, "text", "METADATA.in")
    if not head.endswith("\n"):
        head += "\n"
    return (head + "\n" + long_description(src, rel, mode)).encode("ascii")


def record_hash(data):
    return "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode("ascii")


def wheel_files(src, rel, mode, version):
    dist = "%s-%s" % (normalise(rel["pypi_name"]), version)
    di = dist + ".dist-info"
    pkg = {}
    for f in PACKAGE:
        pkg["tye_mcp/" + f] = read(src, "src/tye_mcp/" + f)
    info = {
        di + "/METADATA": metadata_text(src, rel, mode),
        di + "/WHEEL": ("Wheel-Version: 1.0\nGenerator: tye-mcp-build %s\nRoot-Is-Purelib: true\n"
                        "Tag: py3-none-any\n" % version).encode("ascii"),
        di + "/entry_points.txt": ("[console_scripts]\n%s\n" % ENTRY_POINT).encode("ascii"),
        di + "/licenses/LICENSE": read(src, "LICENSE"),
        di + "/licenses/NOTICE": read(src, "NOTICE"),
    }
    order = sorted(pkg) + sorted(info)
    allf = dict(pkg)
    allf.update(info)
    rows = ["%s,%s,%d" % (n, record_hash(allf[n]), len(allf[n])) for n in order]
    rows.append(di + "/RECORD,,")
    record = ("\n".join(rows) + "\n").encode("ascii")
    order.append(di + "/RECORD")
    allf[di + "/RECORD"] = record
    return dist, order, allf


def build_wheel(src, rel, mode, version, out_dir, fixed):
    dist, order, files = wheel_files(src, rel, mode, version)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for n in order:
            zi = zipfile.ZipInfo(n, date_time=fixed)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.create_system = 3
            zi.external_attr = 0o644 << 16
            z.writestr(zi, files[n], compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    path = os.path.join(out_dir, "%s-py3-none-any.whl" % dist)
    _write(path, buf.getvalue())
    return path


def sdist_members(src, rel, mode, version):
    top = "%s-%s" % (normalise(rel["pypi_name"]), version)
    files = {top + "/PKG-INFO": metadata_text(src, rel, mode)}
    for f in SDIST_TOP:
        files[top + "/" + f] = read(src, f)
    # pyproject says readme = "README.md": the sdist's README.md is the long description itself, so a
    # wheel that a backend builds from the sdist gets the same Description as PKG-INFO
    files[top + "/README.md"] = long_description(src, rel, mode).encode("ascii")
    for f in PACKAGE:
        files[top + "/src/tye_mcp/" + f] = read(src, "src/tye_mcp/" + f)
    for r in RECIPES:
        files["%s/examples/recipes/%s.json" % (top, r)] = read(src, "examples/recipes/%s.json" % r)
    dirs = set()
    for n in files:
        parts = n.split("/")[:-1]
        for i in range(1, len(parts) + 1):
            dirs.add("/".join(parts[:i]))
    return top, files, sorted(dirs)


def build_sdist(src, rel, mode, version, out_dir, epoch):
    top, files, dirs = sdist_members(src, rel, mode, version)
    tbuf = io.BytesIO()
    with tarfile.open(fileobj=tbuf, mode="w", format=tarfile.PAX_FORMAT) as t:
        for name in sorted(list(files) + dirs):
            ti = tarfile.TarInfo(name)
            ti.mtime = epoch
            ti.uid = ti.gid = 0
            ti.uname = ti.gname = ""
            if name in files:
                ti.type = tarfile.REGTYPE
                ti.mode = 0o644
                ti.size = len(files[name])
                t.addfile(ti, io.BytesIO(files[name]))
            else:
                ti.type = tarfile.DIRTYPE
                ti.mode = 0o755
                t.addfile(ti)
    gbuf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=gbuf, mtime=epoch, compresslevel=9) as g:
        g.write(tbuf.getvalue())
    path = os.path.join(out_dir, "%s.tar.gz" % top)
    _write(path, gbuf.getvalue())
    return path


def _write(path, data):
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def checks(src, rel, mode, facts):
    """Problems that stop the build (errors) or only warn."""
    errors, warnings = [], []
    for f in ["src/tye_mcp/" + p for p in PACKAGE] + SDIST_TOP + ["templates/METADATA.in"] \
            + ["examples/recipes/%s.json" % r for r in RECIPES]:
        if not os.path.isfile(os.path.join(src, *f.split("/"))):
            errors.append("input file missing: %s" % f)
    if errors:
        return errors, warnings
    readme = read(src, "README.md").decode("ascii", "replace")
    for _start, _end, target, _image in link_targets(readme):
        path = relative_target(target)
        if path is not None and leaves_folder(path):
            errors.append("README.md: the link target %s has a .. part; on PyPI it would point outside the "
                          "repository (use a path from the repository folder)" % target)
    names = MCP_NAME_RE.findall(readme)
    if rel.get("registry_name") not in names:
        msg = "README.md lacks the line <!-- mcp-name: %s --> (PyPI ownership proof)" % rel.get("registry_name")
        (errors if mode == "release" else warnings).append(msg)
    if not facts.get("has_cli"):
        msg = "the server has no cli() function, so the console script %r would fail" % ENTRY_POINT
        (errors if mode == "release" else warnings).append(msg)
    for name in ("pyproject.toml",):
        text = read(src, name).decode("ascii", "replace")
        if 'version = "%s"' % rel["version"] not in text:
            errors.append("%s does not hold version %s (run tools/gen_files.py)" % (name, rel["version"]))
    return errors, warnings


def build(src, out_dir, mode="draft", fixed_date=None):
    """Build both archives. Returns (paths, errors, warnings)."""
    gen = _tool("gen_files")
    rel = gen.load_release(src)
    facts = gen.server_facts(src)
    version = rel["version"]
    errors, warnings = checks(src, rel, mode, facts)
    for what, v in (("SERVER_VERSION", facts["version"]), ("__version__", facts["init_version"])):
        if v != version:
            errors.append("%s is %s, release.json version is %s" % (what, v, version))
    if errors:
        return [], errors, warnings
    d = fixed_date or gen.fixed_date(rel, facts, mode)
    os.makedirs(out_dir, exist_ok=True)
    paths = [build_wheel(src, rel, mode, version, out_dir, gen.fixed_time_tuple(d)),
             build_sdist(src, rel, mode, version, out_dir, gen.fixed_time_epoch(d))]
    return paths, errors, warnings


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build the tye-mcp wheel and sdist (standard library only).")
    ap.add_argument("--src", default=os.path.dirname(HERE))
    ap.add_argument("--out", default=None)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--draft", action="store_true")
    g.add_argument("--release", action="store_true")
    ap.add_argument("--fixed-time", default=None)
    a = ap.parse_args(argv)
    src = os.path.abspath(a.src)
    gen = _tool("gen_files")
    rel = gen.load_release(src)
    out = os.path.abspath(a.out or os.path.join(os.path.dirname(src), "dist", rel["version"]))
    fixed = None
    if a.fixed_time:
        import datetime
        try:
            fixed = datetime.date(*[int(x) for x in a.fixed_time.split("-")])
        except (ValueError, TypeError):
            print("FAIL --fixed-time must be YYYY-MM-DD")
            return 1
    try:
        paths, errors, warnings = build(src, out, "release" if a.release else "draft", fixed)
    except gen.GenError as e:
        paths, errors, warnings = [], [str(e)], []
    for w in warnings:
        print("WARN %s" % w)
    for e in errors:
        print("FAIL %s" % e)
    for p in paths:
        with open(p, "rb") as f:
            print("built %s  sha256 %s" % (p, hashlib.sha256(f.read()).hexdigest()))
    print("RESULT %s" % ("FAIL" if errors else "PASS"))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
