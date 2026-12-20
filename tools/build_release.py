"""One command for every tye-mcp artefact (standard library only).

Usage (run with -I, from anywhere):
  py -3 -I tools/build_release.py --draft   [--src <repository>] [--dist <dist root>] [--compare <folder>]
  py -3 -I tools/build_release.py --release [--src <repository>] [--dist <dist root>] [--compare <folder>]
  py -3 -I tools/build_release.py --check-only [--src ...] [--dist ...]
  py -3 -I tools/build_release.py --rehash [--draft | --release] [--src ...] [--dist ...] [--drafts <folder>]

A build (--draft or --release) runs, in this order:
  1. the release gate (--release only), one BLOCKER line each, and then nothing is built:
     the LICENSE placeholder line, every placeholder value of release.json, every null owner_go
     entry, the generated placeholder icon when owner_go.logo is set, and every line of a
     hand-written public file (the repository without tests/, tools/ and the files gen_files.py
     writes, by exact name) that still holds a placeholder (OWNER-..., the YYYY-MM-DD date or
     YYYY-MM, PLANS-PAGE, LicenseRef-Pending) or a "<!-- DRAFT" review marker, in any letter case and
     also when split over two lines, as <path>:<line>. Those lines are edited by hand: no tool
     rewrites a hand-written file;
  2. the version check: release.json version == SERVER_VERSION == __init__.__version__;
  3. tools/gen_files.py (templates, plugin folder, host snippets, icons);
  4. tools/build_mcpb.py three times (extension, -noruntime, -uv-TRIAL);
  5. tools/build_dist.py (wheel and sdist), the plugin zip and install-links.txt;
  6. server.json with the fileSha256 of the built .mcpb;
  7. the checks of every artefact;
  8. SHA256SUMS of the public assets, written last.
Output: <dist root>/<version>/ (default dist root: <parent of the repository>/dist).

--check-only builds nothing; it fails on any mismatch between the dist files, SHA256SUMS (also a name
listed twice) and the fileSha256 in server.json. --rehash recomputes SHA256SUMS and server.json
fileSha256 after a signature was appended (tools/sign_mcpb.py) and prints the hash block for the
release notes. With
--drafts <folder> it also writes each hash into the .md and .html files of that folder: every
"<hash or SHA256-PENDING>  <file>" line and every <code><file></code></td><td><code>...</code> cell of a
public file (CRLF line ends and trailing blanks are kept or dropped, never a reason to skip a row); it
fails while any SHA256-PENDING is left outside <!-- --> comments.
--compare <folder> goes only with --draft or --release: after the build of the same run it compares each
archive that this build wrote with the archive of the same name in <folder> (the downloads, or another
build). Without a build in the run (alone, or with --check-only or --rehash) it is refused, and so is a
<folder> that is not an existing, readable folder or that this build writes into (below); then nothing is
built or compared. Archive bytes can
differ between zlib builds while everything else is identical, so it reads every archive itself,
byte by byte, in the exact layout this build writes (zip_layout, tar_layout), and refuses anything else
in either folder: a byte that belongs to no part of that layout, a name that is not a plain relative
name (letters, digits, ".", "_", "+", "-" and "/"), a name used twice, an extra field or file comment,
a local header that differs from its central record in any field, flags, zip64 values, a deflate
stream that does not end exactly at its compressed size or gives another size, MS-DOS attributes or a
non-Unix host, a type other than file or folder, a setuid, setgid or sticky mode, a .mcpb signature
block that is not one DER SEQUENCE; in a .tar.gz, gzip header fields or data after the gzip member, a
header that is not a plain ustar header of a file or folder (pax, GNU, links, devices), data in unused
header bytes or padding, a name outside the one top folder, data after the end marker. Python's
zipfile or tarfile must read the same entries. Then two archives pass only when their entries (name,
type, mode, SHA-256) are the same and every other byte is the same too, except the compressed data and
the sizes and offsets that follow from it: for a zip every header field and the order, for a .tar.gz
the gzip header and the whole tar archive. A signature block on one side only is a difference that
--compare cannot clear (check it with mcpb verify, then compare a copy without it); a build is never
signed. An archive that only this build has (for example the internal ones, which are never published)
is noted and not compared; an archive that only the other folder has is an error. On the build's side
only the archives that this run wrote count: any other archive in <dist root>/<version> (a file or folder
whose name ends in .mcpb, .whl, .tar.gz or .zip, for example an earlier download copied there as
"tye-mcp-<version> (1).mcpb") is noted and never compared, the other files there are not read, and a file
with an asset name there is replaced by the build. The folder this build writes (<dist root>/<version>),
the dist root that holds it, and a folder whose <version> subfolder would be compared and is that folder
are refused as the other folder BEFORE the build, however they are named (a link, a junction, another
letter case, an extended-length or UNC path): the build would replace downloads saved there, and the
folder would then be compared with itself. So are, also before the build, a folder inside the source
folder (the build rewrites generated/, plugins/tye-mcp/ and examples/hosts/ there and would delete
downloads saved in them), and a folder in which an archive, SHA256SUMS or install-links.txt is a link or a
junction, or is a file of the build output folder or of the dist root: the build would replace the file
it stands for. compare() also refuses a pair that is one file. A file or folder with an asset name in
<dist root>/<version> that cannot be removed before the build ends the run with a FAIL line and
"RESULT FAIL (nothing was built or compared)".
A dist/<version>/RELEASED marker stops every command that would change that folder, with a RESULT FAIL
line (and, for a build, the hint to build into another dist root with --dist).
"""

import argparse
import gzip
import hashlib
import importlib.util
import io
import json
import os
import platform
import re
import stat
import struct
import sys
import tarfile
import zipfile
import zlib

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
_TOOLS = {}


def tool(name):
    if name not in _TOOLS:
        spec = importlib.util.spec_from_file_location("tye_tools_" + name, os.path.join(HERE, name + ".py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _TOOLS[name] = mod
    return _TOOLS[name]


def asset_names(rel):
    v = rel["version"]
    norm = tool("build_dist").normalise(rel["pypi_name"])
    public = ["tye-mcp-%s.mcpb" % v, "%s-%s-py3-none-any.whl" % (norm, v), "%s-%s.tar.gz" % (norm, v)]
    internal = ["tye-mcp-%s-noruntime.mcpb" % v, "tye-mcp-%s-uv-TRIAL.mcpb" % v,
                "tye-mcp-%s-plugin.zip" % v, "install-links.txt"]
    return public, internal


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------------------------
# Release gate (AC10)
# ---------------------------------------------------------------------------------------------

def release_blockers(src, rel):
    """Every item that stops --release, as (name, reason), in a fixed order."""
    gen = tool("gen_files")
    items = []
    try:
        with open(os.path.join(src, "LICENSE"), "rb") as f:
            lic = f.read().decode("ascii", "replace")
    except OSError:
        lic = None
    if lic is None:
        items.append(("LICENSE", "the file is missing"))
    elif gen.LICENSE_PLACEHOLDER.lower() in lic.lower():
        items.append(("LICENSE", "still the placeholder line %r" % gen.LICENSE_PLACEHOLDER))
    for key, val in rel.items():
        if key == "owner_go" or not isinstance(val, str):
            continue
        if gen.PLACEHOLDER_RE.search(val):
            items.append((key, "placeholder value %r" % val))
    og = rel.get("owner_go")
    if not isinstance(og, dict):
        items.append(("owner_go", "missing or not an object"))
    else:
        thai_needed = os.path.isdir(os.path.join(src, "docs", "th"))
        for key in gen.OWNER_GO_KEYS:
            if key == "thai" and not thai_needed:
                continue
            entry = og.get(key)
            if entry is None:
                items.append(("owner_go." + key, "null"))
            elif not (isinstance(entry, dict) and isinstance(entry.get("note"), str) and entry["note"].strip()
                      and re.match(r"^\d{4}-\d{2}-\d{2}$", str(entry.get("date", "")))):
                items.append(("owner_go." + key, "not of the form {\"date\": \"YYYY-MM-DD\", \"note\": \"...\"}"))
        problem = gen.logo_problem(src, rel)
        if problem:
            items.append((gen.ICON_512, problem))
    items.extend(hand_written_left(src))
    return items


GATE_SKIP_TOP = ("tests", "tools", "dist")
GATE_SKIP_DIRS = ("_tmp", "__pycache__", ".git")


def public_hand_written(src):
    """Repository paths (forward slashes) of the hand-written public files the gate reads: every file
    except tests/, tools/, the generated files, release.json and LICENSE (both checked by name) and
    PNG images."""
    gen = tool("gen_files")
    out = []
    for root, dirs, names in os.walk(src):
        relroot = os.path.relpath(root, src).replace(os.sep, "/")
        dirs[:] = sorted(d for d in dirs if d not in GATE_SKIP_DIRS
                         and not (relroot == "." and d in GATE_SKIP_TOP))
        for n in sorted(names):
            path = n if relroot == "." else relroot + "/" + n
            if path in ("release.json", "LICENSE") or n.endswith(".png") or gen.is_generated(path):
                continue
            out.append(path)
    return out


def hand_written_left(src):
    """One (path:line, reason) per line of a hand-written public file that still holds a placeholder
    or a DRAFT review marker, in any letter case. The patterns are searched in the whole text, so a
    marker split over two lines counts, at the line where it starts. Nothing rewrites these files; they
    are edited by hand."""
    gen = tool("gen_files")
    items = []
    for path in public_hand_written(src):
        with open(os.path.join(src, *path.split("/")), "rb") as f:
            text = f.read().decode("ascii", "replace")
        lines = {}
        for m in gen.HAND_LEFT_RE.finditer(text):
            h = "<!-- DRAFT" if m.group(0).startswith("<!--") else m.group(0)
            hits = lines.setdefault(text.count("\n", 0, m.start()) + 1, [])
            if h not in hits:
                hits.append(h)
        for i in sorted(lines):
            items.append(("%s:%d" % (path, i), "%s left in a hand-written public file; edit it by hand"
                          % ", ".join(lines[i])))
    return items


# ---------------------------------------------------------------------------------------------
# Archive helpers
# ---------------------------------------------------------------------------------------------

# Every entry name of these archives: parts of plain ASCII letters, digits, ".", "_", "+" and "-", joined by
# "/" (a folder may end with "/"). So every unpacker on every system reads the same relative path: no NUL,
# no backslash, no drive, no leading "/", no empty, "." or ".." part.
NAME_RE = re.compile(r"[A-Za-z0-9._+-]+(?:/[A-Za-z0-9._+-]+)*/?")
MAX_INFLATE = 64 << 20          # no member of these archives comes near this


def plain_name(name):
    return bool(NAME_RE.fullmatch(name)) and not {".", ".."} & set(name.rstrip("/").split("/"))


def shown_name(name):
    """The name for a message: as it is when plain, else escaped (no control character reaches the terminal)."""
    return name if plain_name(name) else ascii(name)


def der_problem(der):
    """None when der is one DER SEQUENCE that fills it exactly (the outer form of a PKCS#7 signature)."""
    if len(der) >= 2 and der[0] == 0x30:
        k = der[1] - 0x80
        if der[1] < 0x80 and 2 + der[1] == len(der) or 1 <= k <= 4 and 2 + k + int.from_bytes(
                der[2:2 + k], "big") == len(der):
            return None
    return "the signature block does not hold one DER SEQUENCE of exactly its length (%d bytes)" % len(der)


def inflate(comp, size):
    """(the bytes of comp, None) when comp is one raw deflate stream that ends exactly at its end and gives
    exactly size bytes, else (None, why)."""
    if size > MAX_INFLATE:
        return None, "its declared size %d is larger than these archives use" % size
    d = zlib.decompressobj(-15)
    try:
        out = d.decompress(comp, size + 1)
    except zlib.error as e:
        return None, "its compressed data is damaged (%s)" % e
    if len(out) > size:
        return None, "its compressed data inflates to more than its declared size %d (hidden data)" % size
    if not d.eof:
        return None, "its compressed data ends before its deflate stream ends"
    if d.unused_data:
        return None, ("%d bytes after the end of its deflate stream, inside its compressed size (hidden data)"
                      % len(d.unused_data))
    if len(out) != size:
        return None, "its compressed data inflates to %d bytes, not to its declared size %d" % (len(out), size)
    return out, None


def zip_layout(data, name):
    """The exact layout of a zip-based archive as this build writes it, so that every reader sees the same
    entries. Python's zipfile reads the central directory that the last end record in the final 64 KiB names
    and may take a name from an extra field; a streaming unzipper walks the local headers from offset 0;
    other unzippers take names or sizes from extra fields, inflate past the declared size or apply MS-DOS
    attributes. So every byte of the file must belong to exactly one of these parts, in this order:
      - one local entry per central record, from offset 0, each ending where the next begins, in central
        directory order: a local header whose fields (version needed, flags, method, time, date, CRC,
        sizes, name length, no extra field) and name equal its central record, then the compressed data:
        stored (compressed size = size) or one deflate stream that ends exactly at the compressed size and
        gives exactly the size, with the CRC of what it gives;
      - the central directory: records without an extra field or a comment;
      - one end record without a comment at the end of the file; a .mcpb may end with one MCPB signature
        block (tools/sign_mcpb.py), which must hold one DER SEQUENCE; no other end record may follow,
        also not inside that block.
    Each entry also has a plain name (NAME_RE), flags 0 (no encryption, data descriptor or UTF-8 flag),
    disk 0, no 0xFFFF or 0xFFFFFFFF value (zip64), host Unix (3) and no MS-DOS attribute bits.
    Returns (problems, view); view is None when the archive could not be read that far, else a dict:
    sig (the signature block or None), entries ([(name, type, mode, sha256 of a file or "")], archive
    order), heads (each central record without its signature, compressed size and local header offset),
    end (the end record without its offset and comment length) and layout ((central directory offset,
    [(local header offset, name)])). Two archives whose views are equal differ only in the compressed data
    and the sizes and offsets that follow from it."""
    full, sig, problems = data, None, []
    if name.endswith(".mcpb"):
        data, der = tool("sign_mcpb").split(data)
        if der is not None:
            sig = full[len(data):]
            problems += [p for p in [der_problem(der)] if p]
    n = len(data)
    floor = max(0, n - 22 - 0xFFFF)
    e = data.rfind(b"PK\x05\x06", floor)
    while e >= 0 and not (e + 22 <= n and e + 22 + struct.unpack("<H", data[e + 20:e + 22])[0] == n):
        e = data.rfind(b"PK\x05\x06", floor, e + 3)
    if e < 0:
        return problems + ["no end record that ends at the end of the file (data after the archive)"], None
    if full.find(b"PK\x05\x06", e + 4) >= 0:
        return problems + ["a second end record after the end record, in its comment or in a signature block "
                           "(Python's zipfile reads the last one, so it would list other entries)"], None
    if e + 22 != n:
        return problems + ["the end record has a comment of %d bytes (these archives write none)" % (n - e - 22)], None
    disk, cd_disk, here, total, cd_size, cd_off = struct.unpack("<HHHHII", data[e + 4:e + 20])
    if disk or cd_disk or here != total:
        return problems + ["the archive says it spans several disks"], None
    if 0xFFFF in (here, total) or 0xFFFFFFFF in (cd_size, cd_off) or e >= 20 and data[e - 20:e - 16] == b"PK\x06\x07":
        return problems + ["zip64 records (not used by these archives)"], None
    if cd_off + cd_size != e:
        return problems + ["%d bytes before the archive or between its parts (a reader that starts at offset 0 "
                           "sees other entries)" % (e - cd_size - cd_off)], None
    recs, p = [], cd_off
    while p < e:
        if data[p:p + 4] != b"PK\x01\x02" or p + 46 > e:
            return problems + ["the central directory is damaged at offset %d" % p], None
        size = 46 + sum(struct.unpack("<HHH", data[p + 28:p + 34]))
        recs.append(data[p:p + size])
        p += size
    if p != e or len(recs) != total:
        return problems + ["the central directory lists %d entries in %d bytes; the end record says %d entries "
                           "in %d bytes" % (len(recs), p - cd_off, total, cd_size)], None
    entries, heads, layout, at = [], [], [], 0
    for rec in recs:
        made, flags, method, crc, csize, usize, nlen, xlen, clen, dstart, eattr, off = struct.unpack(
            "<HxxHHxxxxIIIHHHHxxII", rec[4:46])
        raw = rec[46:46 + nlen]
        nm = raw.decode("utf-8" if flags & 0x800 else "cp437", "replace")       # as Python's zipfile does
        layout.append((off, nm))
        bad = [] if plain_name(nm) else ["not a plain relative name (only letters, digits, '.', '_', '+', '-' and "
                                         "'/' between parts; no '.' or '..' part)"]
        if xlen or clen:
            bad.append("an extra field or a comment in its central record (these archives write none)")
        if flags:
            bad.append("encrypted or with a data descriptor or other flags (0x%04x; these archives set none)" % flags)
        if method not in (0, 8):
            bad.append("compression method %d (these archives use stored and deflate only)" % method)
        if made >> 8 != 3 or eattr & 0xFFFF:
            bad.append("made by host %d with MS-DOS attributes 0x%04x (these archives: Unix (3), none), so an "
                       "unpacker may apply other modes" % (made >> 8, eattr & 0xFFFF))
        if dstart or 0xFFFFFFFF in (csize, usize, off):
            bad.append("disk %d or a zip64 size or offset (not used by these archives)" % dstart)
        if off != at:
            bad.append("%d bytes before its local entry that no central record names (a hidden entry or a gap)"
                       % (off - at) if off > at else "its local entry overlaps another one or is listed out of order")
        mode = eattr >> 16
        kind = "folder" if nm.endswith("/") else "file" if stat.S_IFMT(mode) in (0, stat.S_IFREG) else "other"
        content = None
        if data[off:off + 4] != b"PK\x03\x04" or off + 30 + nlen > cd_off:
            bad.append("no local header at offset %d" % off)
        else:
            if data[off + 4:off + 30] != rec[6:32] or data[off + 30:off + 30 + nlen] != raw:
                bad.append("the local header differs from the central record (version needed, flags, method, "
                           "time, date, CRC, sizes, name or extra field)")
            start = off + 30 + nlen + struct.unpack("<H", data[off + 28:off + 30])[0]
            if start + csize > cd_off:
                bad.append("its compressed data runs into the central directory")
            elif method == 0:
                content = data[start:start + csize] if csize == usize else None
                if content is None:
                    bad.append("stored with a compressed size %d that is not its size %d" % (csize, usize))
            elif method == 8:
                content, why = inflate(data[start:start + csize], usize)
                if why:
                    bad.append(why)
            if content is not None and zlib.crc32(content) != crc:
                bad.append("its content does not match its CRC")
            if kind == "folder" and usize:
                bad.append("a folder entry with data")
            at = start + csize
        problems += ["%s: %s" % (shown_name(nm), b) for b in bad]
        entries.append((nm, kind, mode, hashlib.sha256(content).hexdigest() if kind == "file" and content is not None
                        else "?" if kind == "file" else ""))
        heads.append(rec[4:20] + rec[24:42])
    if at != cd_off:
        problems.append("%d bytes between the last entry and the central directory (a hidden entry or a gap)"
                        % (cd_off - at))
    return problems, {"sig": sig, "entries": entries, "heads": heads, "end": data[e + 4:e + 16],
                      "layout": (cd_off, layout)}


TAR_EMPTY_DEV = (b"\0" * 16, b"0000000\0" * 2)          # device numbers: empty, or zero as older tarfile writes them


def tar_layout(data):
    """The exact layout of a .tar.gz as this build writes it, so that every reader sees the same entries.
    Python's tarfile, GNU tar and bsdtar read the old GNU magic, pax and GNU extension headers and the
    name prefix field differently, and some unpackers use a gzip file name or go on after the end marker.
    So: one gzip member with no optional header field (flags 0) whose deflate stream ends exactly before
    its CRC and size, which must match, and nothing after it; inside, 512-byte POSIX ustar headers ("ustar"
    NUL "00", valid checksum) of regular files (type 0) and folders (type 5, size 0) only, each with a plain
    name (NAME_RE) under one top folder in the name field, zero bytes in every field these archives leave
    empty (the rest of the name field, link name, owner names, device numbers, name prefix, the last 12
    bytes) and in the padding after each file's data; then only zero bytes. Returns (problems, view); view
    is None when the gzip layer could not be read, else a dict: gzip (the 10-byte gzip header), tar (the
    tar bytes) and entries ([(name, type, mode, sha256 of a file or "")], archive order)."""
    if len(data) < 18 or data[:3] != b"\x1f\x8b\x08":
        return ["not a gzip file with deflate data"], None
    if data[3]:
        return ["gzip header flags 0x%02x (these archives set none: no text flag, header CRC, file name, comment or "
                "extra field)" % data[3]], None
    d = zlib.decompressobj(-15)
    try:
        raw = d.decompress(data[10:], MAX_INFLATE + 1)
    except zlib.error as e:
        return ["the gzip data is damaged (%s)" % e], None
    if len(raw) > MAX_INFLATE or not d.eof or len(d.unused_data) < 8:
        return ["the gzip member is larger than these archives or ends before its CRC and size"], None
    problems = []
    if d.unused_data[:8] != struct.pack("<II", zlib.crc32(raw), len(raw) & 0xFFFFFFFF):
        problems.append("the gzip CRC or size does not match the tar archive")
    if d.unused_data[8:]:
        problems.append("%d bytes after the end of the gzip member (an unpacker may read them as more data)"
                        % (len(d.unused_data) - 8))
    entries, p, top = [], 0, None
    while True:
        h = raw[p:p + 512]
        if len(h) < 512:
            problems.append("the tar archive has no end marker")
            break
        if h == bytes(512):
            break
        field = h[0:100]
        nm = field.split(b"\0", 1)[0].decode("latin-1")
        try:
            mode, size = int(h[100:108].strip(b"\0 ") or b"0", 8), int(h[124:136].strip(b"\0 ") or b"0", 8)
            checksum = int(h[148:156].strip(b"\0 ") or b"-1", 8)
        except ValueError:
            problems.append("%s: a damaged number field in its header" % shown_name(nm))
            break
        typ, bad = h[156:157], []
        kind = {b"0": "file", b"5": "folder"}.get(typ, "other")
        name = nm[:-1] if kind == "folder" and nm.endswith("/") else nm
        if checksum != sum(h[:148]) + 256 + sum(h[156:]):
            bad.append("its header checksum is wrong")
        if h[257:265] != b"ustar\x0000":
            bad.append("not a POSIX ustar header (magic %r; these archives write only ustar)" % h[257:265])
        if kind == "other":
            bad.append("header type %r (these archives hold regular files and folders only: no link, device, "
                       "pax or GNU extension header)" % typ.decode("latin-1"))
        if not plain_name(nm):
            bad.append("not a plain relative name (only letters, digits, '.', '_', '+', '-' and '/' between parts; "
                       "no '.' or '..' part)")
        top = top or (name.split("/")[0] if kind != "other" else None)
        if kind != "other" and name.split("/")[0] != top:
            bad.append("outside the top folder %s" % shown_name(top))
        if (field[len(nm) + 1:].strip(b"\0") or h[157:257].strip(b"\0") or h[265:329].strip(b"\0")
                or h[329:345] not in TAR_EMPTY_DEV or h[345:512].strip(b"\0")):
            bad.append("data in header fields that these archives leave empty (link name, owner names, device "
                       "numbers, name prefix or the last 12 bytes)")
        if kind == "folder" and size:
            bad.append("a folder header with a data size of %d (Python's tarfile and other readers differ on it)"
                       % size)
        dlen = -(-size // 512) * 512 if kind != "folder" else 0
        if p + 512 + dlen > len(raw):
            problems.append("%s: the tar archive ends inside its data" % shown_name(nm))
            break
        if raw[p + 512 + size:p + 512 + dlen].strip(b"\0"):
            bad.append("data in the padding after its content")
        problems += ["%s: %s" % (shown_name(nm), b) for b in bad]
        entries.append((name, kind, mode, hashlib.sha256(raw[p + 512:p + 512 + size]).hexdigest() if kind == "file"
                        else ""))
        p += 512 + dlen
    if raw[p:].strip(b"\0"):
        problems.append("%d bytes after the end of the tar archive (a reader that goes on past the end marker sees "
                        "more entries)" % (len(raw) - p))
    return problems, {"gzip": data[:10], "tar": raw, "entries": entries}


def archive_view(path):
    """(entries, problems, view) of a zip-based archive or a .tar.gz: the entries and view of zip_layout() or
    tar_layout() and their problems, plus these: Python's zipfile or tarfile reads other entries than that
    layout (another central directory, other local header offsets, names, modes or contents); a name used
    twice; a type other than file or folder (a link, a device, a fifo); a setuid, setgid or sticky mode.
    zip mode: external_attr >> 16 (0 when the archive does not record it)."""
    with open(path, "rb") as f:
        data = f.read()
    tar = path.endswith(".tar.gz")
    problems, view = tar_layout(data) if tar else zip_layout(data, path)
    entries = view["entries"] if view else []
    try:
        if view and tar:
            with tarfile.open(fileobj=io.BytesIO(view["tar"]), mode="r:") as t:
                seen = [(m.name, "file" if m.isfile() else "folder" if m.isdir() else "other", m.mode,
                         hashlib.sha256(t.extractfile(m).read()).hexdigest() if m.isfile() else "")
                        for m in t.getmembers()]
            if seen != entries:
                problems.append("Python's tarfile reads other entries than the layout check (%d entries; checked: %d)"
                                % (len(seen), len(entries)))
        elif view:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                infos = z.infolist()
                seen = (z.start_dir, [(i.header_offset, i.orig_filename) for i in infos])
                if seen != view["layout"]:
                    problems.append("Python's zipfile reads another central directory than the layout check (at "
                                    "offset %d, %d entries; checked: offset %d, %d entries)"
                                    % (seen[0], len(seen[1]), view["layout"][0], len(view["layout"][1])))
                for i, (nm, kind, mode, digest) in zip(infos, entries) if seen == view["layout"] else ():
                    if (i.filename, i.external_attr >> 16) != (nm, mode) or kind == "file" and digest != "?" and (
                            hashlib.sha256(z.read(i)).hexdigest() != digest):
                        problems.append("%s: Python's zipfile reads another name, mode or content (%s)"
                                        % (shown_name(nm), ascii(i.filename)))
    except (OSError, EOFError, ValueError, RuntimeError, NotImplementedError, struct.error, zlib.error,
            zipfile.BadZipFile, tarfile.TarError) as e:
        problems.append("Python's %s cannot read it (%s)" % ("tarfile" if tar else "zipfile", e))
    seen = set()
    for name, kind, mode, _ in entries:
        key = name.rstrip("/")
        if key in seen:
            problems.append("the name %s is used twice (an unpacker may take either copy)" % shown_name(name))
        seen.add(key)
        if kind == "other":
            problems.append("%s is not a regular file or folder (a link or a special file)" % shown_name(name))
        if mode & 0o7000:
            problems.append("%s has a setuid, setgid or sticky mode (%o)" % (shown_name(name), mode))
    return entries, problems, view


def archive_entries(path):
    """(entries, problems) of archive_view()."""
    return archive_view(path)[:2]


def other_bytes(n, va, vb, where_a, where_b):
    """What differs between two archives whose entries are the same, besides the compressed data and the
    sizes and offsets that follow from it, as error lines; and notes."""
    errors, notes = [], []
    if "tar" in va:
        if va["gzip"] != vb["gzip"]:
            errors.append("%s: the gzip headers differ (%s and %s)" % (n, va["gzip"].hex(), vb["gzip"].hex()))
        if va["tar"] != vb["tar"]:
            errors.append("%s: the tar archives inside differ (header fields, padding or end blocks)" % n)
        return errors, notes
    for where, mine, theirs in ((where_a, va, vb), (where_b, vb, va)):
        if mine["sig"] is not None and theirs["sig"] is None:
            errors.append("%s in %s: a signature block of %d bytes that the other file does not have; --compare "
                          "cannot check a signature (check it with mcpb verify, then compare a copy without it, "
                          "made with tools/sign_mcpb.py --strip)" % (n, where, len(mine["sig"])))
    if va["sig"] is not None and vb["sig"] is not None:
        if va["sig"] != vb["sig"]:
            errors.append("%s: the signature blocks differ" % n)
        else:
            notes.append("%s: the same signature block of %d bytes in both; --compare does not check it (use mcpb "
                         "verify)" % (n, len(va["sig"])))
    if [x[0] for x in va["entries"]] != [x[0] for x in vb["entries"]]:
        errors.append("%s: the entries are in another order" % n)
    else:
        errors += ["%s: entry %s: other header fields (version, flags, method, time, date, attributes or disk)"
                   % (n, x[0]) for x, ha, hb in zip(va["entries"], va["heads"], vb["heads"]) if ha != hb]
    if va["end"] != vb["end"]:
        errors.append("%s: the end records differ" % n)
    return errors, notes


def plugin_files(src):
    base = os.path.join(src, "plugins", "tye-mcp")
    files = {}
    for root, dirs, names in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for n in names:
            p = os.path.join(root, n)
            with open(p, "rb") as f:
                files[os.path.relpath(p, base).replace(os.sep, "/")] = f.read()
    return files


# ---------------------------------------------------------------------------------------------
# Checks of the built artefacts
# ---------------------------------------------------------------------------------------------

def check_plugin(src, version, errors):
    files = plugin_files(src)
    if len(files) > 512:
        errors.append("plugin: %d files, more than 512" % len(files))
    for n, d in sorted(files.items()):
        parts = n.split("/")
        if parts[0] in ("hooks", "bin"):
            errors.append("plugin: %s (no hooks/ or bin/ folder allowed)" % n)
        if n.endswith(".mcpb") or parts[-1] == ".gitattributes":
            errors.append("plugin: %s is not allowed" % n)
        if not n.endswith(".png") and len(d) >= 256 * 1024:
            errors.append("plugin: %s is %d bytes (limit: under 256 KiB)" % (n, len(d)))
    for need in (".claude-plugin/plugin.json", ".mcp.json", "README.md", "LICENSE", "NOTICE",
                 "skills/tye-cad/SKILL.md", "server/tye_mcp_server.py", "assets/icon.png"):
        if need not in files:
            errors.append("plugin: %s is missing" % need)
    try:
        pj = json.loads(files.get(".claude-plugin/plugin.json", b"{}").decode("ascii"))
        if pj.get("version") != version:
            errors.append("plugin.json version %r != %s" % (pj.get("version"), version))
    except ValueError as e:
        errors.append("plugin.json: %s" % e)
    with open(os.path.join(src, "src", "tye_mcp", "tye_mcp_server.py"), "rb") as f:
        if files.get("server/tye_mcp_server.py") != f.read():
            errors.append("plugin: server/tye_mcp_server.py differs from src (run tools/gen_files.py)")
    words = len(files.get("README.md", b"").split())
    if words < 40:
        errors.append("plugin: README.md has %d words (40 or more needed)" % words)
    for p in (os.path.join(src, ".gitattributes"), os.path.join(src, "plugins", ".gitattributes")):
        if os.path.exists(p):
            errors.append("%s must not exist (it stops the directory validation)" % p)


def check_wheel(path, version, errors):
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        di = [n for n in names if ".dist-info/" in n]
        body = [n for n in names if ".dist-info/" not in n]
        if (names != body + di or body != sorted(body) or not di or di[:-1] != sorted(di[:-1])
                or not di[-1].endswith(".dist-info/RECORD")):
            errors.append("wheel: entries are not sorted with .dist-info last and RECORD at the end")
        if any(n.endswith((".pyc", ".pyo")) or "__pycache__" in n for n in names):
            errors.append("wheel: holds bytecode")
        rec = z.read(di[-1]).decode("ascii").splitlines()
        rows = dict((r.split(",")[0], r) for r in rec)
        for n in names:
            if n == di[-1]:
                if rows.get(n) != n + ",,":
                    errors.append("wheel: RECORD row of itself must be %s,," % n)
                continue
            data = z.read(n)
            want = "%s,%s,%d" % (n, tool("build_dist").record_hash(data), len(data))
            if rows.get(n) != want:
                errors.append("wheel: RECORD row for %s is wrong" % n)
        meta = z.read([n for n in di if n.endswith("/METADATA")][0]).decode("ascii")
        if "\nVersion: %s\n" % version not in meta or not meta.startswith("Metadata-Version: 2.4\n"):
            errors.append("wheel: METADATA version fields are wrong")
        if re.search(r"^License:", meta, re.M):
            errors.append("wheel: METADATA must not have a License: field")
        for p in tool("build_dist").link_problems(meta.partition("\n\n")[2]):
            errors.append("wheel: the long description has %s" % p)


def check_sdist(path, wheel_path, errors):
    with tarfile.open(path, "r:gz") as t:
        members = t.getmembers()
        tops = set(m.name.split("/")[0] for m in members)
        if len(tops) != 1:
            errors.append("sdist: %d top folders" % len(tops))
        top = sorted(tops)[0]
        pkg = t.extractfile(top + "/PKG-INFO").read()
        readme = t.extractfile(top + "/README.md").read()
    with zipfile.ZipFile(wheel_path) as z:
        meta = z.read([n for n in z.namelist() if n.endswith(".dist-info/METADATA")][0])
    if pkg != meta:
        errors.append("sdist: PKG-INFO differs from the wheel METADATA")
    if pkg.partition(b"\n\n")[2] != readme:
        errors.append("sdist: README.md is not the long description of PKG-INFO")


def check_server_json(src, rel, mcpb_path, errors):
    try:
        with open(os.path.join(src, "server.json"), "rb") as f:
            sj = json.loads(f.read().decode("ascii"))
    except (OSError, ValueError) as e:
        errors.append("server.json: %s" % e)
        return
    v = rel["version"]
    if not re.match(r"^[a-zA-Z0-9.-]+/[a-zA-Z0-9._-]+$", str(sj.get("name"))):
        errors.append("server.json: name does not match the registry pattern")
    if not 1 <= len(sj.get("description", "")) <= 100 or len(sj.get("title", "")) > 100:
        errors.append("server.json: description must be 1-100 characters, title 100 or fewer")
    if sj.get("version") != v:
        errors.append("server.json: version %r != %s" % (sj.get("version"), v))
    for icon in sj.get("icons", []):
        if not str(icon.get("src", "")).startswith("https://") or len(icon.get("src", "")) > 255:
            errors.append("server.json: icon src must be https and 255 characters or fewer")
    mcpb = [p for p in sj.get("packages", []) if p.get("registryType") == "mcpb"]
    pypi = [p for p in sj.get("packages", []) if p.get("registryType") == "pypi"]
    if len(mcpb) != 1 or len(pypi) != 1:
        errors.append("server.json: needs one pypi and one mcpb package")
        return
    if pypi[0].get("version") != v:
        errors.append("server.json: pypi package version %r != %s" % (pypi[0].get("version"), v))
    ident = mcpb[0].get("identifier", "")
    if not re.match(r"^https://github\.com/[^/]+/[^/]+/releases/download/", ident) or "mcp" not in ident:
        errors.append("server.json: the mcpb URL must be a GitHub Releases URL that contains mcp")
    if not ident.endswith("/" + os.path.basename(mcpb_path)):
        errors.append("server.json: the mcpb URL does not name %s" % os.path.basename(mcpb_path))
    if os.path.isfile(mcpb_path) and mcpb[0].get("fileSha256") != sha256_file(mcpb_path):
        errors.append("server.json: fileSha256 differs from the sha256 of %s" % os.path.basename(mcpb_path))


def check_versions(src, rel, outdir, errors):
    """G1_PKG_12 in the build: one version in every generated file and archive."""
    v = rel["version"]

    def j(path):
        with open(os.path.join(src, *path.split("/")), "rb") as f:
            return json.loads(f.read().decode("ascii"))
    for path in ("generated/mcpb-manifest.json", "generated/mcpb-manifest-uv.json", "gemini-extension.json",
                 "plugins/tye-mcp/.claude-plugin/plugin.json", "server.json"):
        if j(path).get("version") != v:
            errors.append("%s: version is not %s" % (path, v))
    for path in ("pyproject.toml", "generated/pyproject-uv.toml"):
        with open(os.path.join(src, *path.split("/")), "rb") as f:
            if ('\nversion = "%s"\n' % v) not in f.read().decode("ascii"):
                errors.append("%s: version is not %s" % (path, v))
    for name in os.listdir(outdir):
        if name.endswith(".mcpb"):
            with zipfile.ZipFile(os.path.join(outdir, name)) as z:
                if json.loads(z.read("manifest.json").decode("ascii")).get("version") != v:
                    errors.append("%s: manifest version is not %s" % (name, v))


def write_sums(outdir, public):
    lines = []
    for name in sorted(public):
        lines.append("%s  %s" % (sha256_file(os.path.join(outdir, name)), name))
    data = ("\n".join(lines) + "\n").encode("ascii")
    tmp = os.path.join(outdir, "SHA256SUMS.part")
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, os.path.join(outdir, "SHA256SUMS"))
    return lines


def read_sums(path):
    """{name: sha256} of SHA256SUMS, and one problem per line that is not '<hash>  <name>' or that names a
    file again (sha256sum -c checks every line, so a wrong line before a right one must not pass)."""
    out, bad, first = {}, [], {}
    with open(path, "rb") as f:
        for i, line in enumerate(f.read().decode("ascii", "replace").splitlines(), 1):
            m = re.match(r"^([0-9a-f]{64})  (\S+)$", line)
            if not m:
                bad.append("SHA256SUMS line %d is not '<64 lowercase hex>  <name>': %r" % (i, line))
            elif m.group(2) in out:
                bad.append("SHA256SUMS line %d names %s again (first on line %d)" % (i, m.group(2), first[m.group(2)]))
            else:
                out[m.group(2)], first[m.group(2)] = m.group(1), i
    return out, bad


def check_only(src, rel, outdir):
    errors = []
    public, internal = asset_names(rel)
    sums_path = os.path.join(outdir, "SHA256SUMS")
    if not os.path.isfile(sums_path):
        return ["%s is missing" % sums_path]
    sums, bad = read_sums(sums_path)
    errors.extend(bad)
    if sorted(sums) != sorted(public):
        errors.append("SHA256SUMS lists %s; the public assets are %s" % (sorted(sums), sorted(public)))
    for name, want in sorted(sums.items()):
        p = os.path.join(outdir, name)
        if not os.path.isfile(p):
            errors.append("%s is listed in SHA256SUMS but missing" % name)
        elif sha256_file(p) != want:
            errors.append("%s: sha256 differs from SHA256SUMS" % name)
    for name in public:
        if name not in sums and os.path.isfile(os.path.join(outdir, name)):
            errors.append("%s is in dist but not in SHA256SUMS" % name)
    mcpb = os.path.join(outdir, public[0])
    sj_errors = []
    check_server_json(src, rel, mcpb, sj_errors)
    errors.extend(sj_errors)
    try:
        with open(os.path.join(src, "server.json"), "rb") as f:
            sj = json.loads(f.read().decode("ascii"))
        fs = [p.get("fileSha256") for p in sj.get("packages", []) if p.get("registryType") == "mcpb"]
        if fs and sums.get(public[0]) and fs[0] != sums[public[0]]:
            errors.append("server.json fileSha256 differs from SHA256SUMS for %s" % public[0])
    except (OSError, ValueError):
        pass
    return errors


def compare(outdir, other, written=None):
    """Every archive in outdir against the archive of the same name in other: archive_view() of both, their
    entries, then other_bytes(). When the archive bytes differ, the note gives the size of both files: the
    compressed data can hold bytes that no unpacker shows. written: the names that this run's build wrote;
    any other archive in outdir (a stale file, a download copied there) is noted and never compared.
    Returns (errors, notes)."""
    errors, notes = [], []
    mine, theirs = archive_names(outdir), archive_names(other)
    if written is not None:
        for n in mine:
            if n not in written:
                notes.append("%s: in %s but not written by this build; not compared" % (n, outdir))
        mine = [n for n in mine if n in written]
    # A downloads folder holds only the public assets (or some of them); this build also makes the
    # internal archives, which are never published. Those are noted, not compared and not errors.
    for n in sorted(set(mine) - set(theirs)):
        notes.append("%s: only in %s; not compared" % (n, outdir))
    for n in sorted(set(theirs) - set(mine)):
        errors.append("%s is only in %s; this build did not make it" % (n, other))
    if not set(mine) & set(theirs):
        errors.append("no archive of the same name in both folders, so nothing was compared")
    for n in sorted(set(mine) & set(theirs)):
        a, b = os.path.join(outdir, n), os.path.join(other, n)
        try:
            one = os.path.samefile(a, b)
        except OSError:
            one = False
        if one:
            # a link or a hard link to the build's own file would be compared with itself and pass
            errors.append("%s: %s is the build's own file %s, not a download" % (n, b, a))
            continue
        try:
            (ea, pa, va), (eb, pb, vb) = archive_view(a), archive_view(b)
        except (OSError, EOFError, ValueError, RuntimeError, NotImplementedError, struct.error, zlib.error,
                zipfile.BadZipFile, tarfile.TarError) as e:
            errors.append("%s: cannot be read (%s)" % (n, e))
            continue
        bad = ["%s in %s: %s" % (n, where, p) for where, ps in ((outdir, pa), (other, pb)) for p in ps]
        da, db = dict((e[0], e[1:]) for e in ea), dict((e[0], e[1:]) for e in eb)
        # no view: the layout check stopped before the entries (for example a gzip header flag), and its
        # problem above is the reason; an empty entry list there is not a list to compare
        if va is not None and vb is not None and sorted(da) != sorted(db):
            bad.append("%s: entry lists differ (%s)" % (n, ", ".join(shown_name(x) for x in sorted(set(da) ^ set(db)))))
        bad += ["%s: entry %s differs (type, mode or content)" % (n, shown_name(m)) for m in sorted(set(da) & set(db))
                if da[m] != db[m]]
        more, seen = other_bytes(n, va, vb, outdir, other) if not bad else ([], [])
        errors += bad + more
        notes += seen
        same = sha256_file(a) == sha256_file(b)
        files = sum(1 for e in ea if e[1] == "file")
        notes.append("%s: %d entries (%d files)%s, %s; archive bytes %s" % (
            n, len(ea), files, "" if len(ea) == len(eb) else " against %d" % len(eb),
            "ENTRIES DIFFER" if bad else "entries identical, OTHER ARCHIVE BYTES DIFFER" if more else
            "names, types, modes and member hashes identical",
            "identical" if same else ("differ" if bad or more else "differ only in the compressed data")
            + " (%d bytes in %s, %d bytes in %s)" % (os.path.getsize(a), outdir, os.path.getsize(b), other)))
    for n in ("SHA256SUMS", "install-links.txt"):
        pa, pb = os.path.join(outdir, n), os.path.join(other, n)
        if os.path.isfile(pa) and os.path.isfile(pb):
            notes.append("%s: %s" % (n, "identical" if sha256_file(pa) == sha256_file(pb) else "differs"))
    return errors, notes


def archive_names(folder):
    """The names in folder that end in .mcpb, .whl, .tar.gz or .zip, in upper or lower case, sorted."""
    return sorted(n for n in os.listdir(folder) if n.lower().endswith((".mcpb", ".whl", ".tar.gz", ".zip")))


def resolve_other(other, version):
    """The folder that --compare reads: the named folder when it holds any archive (archive_names()); only
    when it holds none, its subfolder named after the version (the layout of a dist folder), if there is
    one; else the named folder."""
    cand = os.path.join(other, version)
    if os.path.isdir(other) and archive_names(other):
        return other
    return cand if os.path.isdir(cand) else other


def folder_problem(path):
    """Why --compare cannot read path as the other folder (empty, missing, not a folder, not readable), or None."""
    if not path:
        return "no folder name given (the --compare value is empty)"
    if not os.path.exists(path):
        return "%s does not exist" % path
    if not os.path.isdir(path):
        return "%s is not a folder" % path
    try:
        os.listdir(path)
    except OSError as e:
        return "%s cannot be read (%s)" % (path, e.strerror or e)
    return None


def own_folder(named, dist_root, outdir, version, src=None):
    """Why --compare cannot take named as the folder with the downloads because this build writes there, or None.
    Checked before the build, which replaces every file of an asset name in outdir: downloads saved there would be
    replaced first and then never compared. Refused: outdir itself, the dist root that holds it, and a folder that
    stands for outdir (resolve_other()), each however it is named (same_folder()); a folder inside src, where the
    build rewrites the folders that tools/gen_files.py owns; and a folder whose archives, SHA256SUMS or
    install-links.txt are links (or junctions), or files of outdir or of the dist root (link_problem())."""
    other = resolve_other(named, version)
    if same_folder(outdir, named):
        return "%s is the build output folder; name the folder that holds only the downloads" % named
    if same_folder(dist_root, named):
        return ("%s is the dist root, which holds the build output folder %s; name the folder that holds only the "
                "downloads" % (named, outdir))
    if same_folder(outdir, other):
        return ("%s is the build output folder (%s holds no archive, so its %s subfolder would be compared); name the "
                "folder that holds only the downloads" % (other, named, version))
    if src is not None:
        for folder in (named, other):
            if inside(folder, src):
                return ("%s is inside the source folder %s, where the build rewrites generated/, plugins/tye-mcp/ and "
                        "examples/hosts/ and would delete downloads saved there; put the downloads in a folder outside "
                        "the source folder" % (folder, src))
    return link_problem(other, dist_root, outdir)


def inside(path, folder):
    """True when path is folder or lies under it, however either is named (same_folder() on each parent of the
    real path)."""
    p = os.path.realpath(path)
    while True:
        if same_folder(p, folder):
            return True
        up = os.path.dirname(p)
        if up == p:
            return False
        p = up


def link_problem(other, dist_root, outdir):
    """Why the files of other cannot stand for downloads, or None: an archive (archive_names()), SHA256SUMS or
    install-links.txt there that is a link or a junction, or whose real path is in outdir or directly in the dist
    root. The build replaces the files of outdir, so such an entry would be the new build and pass."""
    try:
        names = archive_names(other) + [n for n in ("SHA256SUMS", "install-links.txt")
                                        if os.path.lexists(os.path.join(other, n))]
    except OSError:
        return None                   # folder_problem() has checked it; compare() reports what it cannot read
    for n in names:
        p = os.path.join(other, n)
        junction = getattr(os.path, "isjunction", None)
        if os.path.islink(p) or (junction is not None and junction(p)):
            return ("%s in %s is a link; the build may replace the file it points to, which would then be compared "
                    "with itself. Copy the downloads into a folder of their own as plain files" % (n, other))
        real = os.path.realpath(p)
        if inside(real, outdir) or same_folder(os.path.dirname(real), dist_root):
            return ("%s in %s is the file %s, which the build writes or holds; copy the downloads into a folder of "
                    "their own as plain files" % (n, other, real))
    return None


def same_folder(a, b):
    """True when a and b are one folder, however it is named: os.path.samefile() (links, junctions, letter case),
    or, when either cannot be read, the same real path in normcase."""
    try:
        return os.path.samefile(a, b)
    except OSError:
        return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


# ---------------------------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------------------------

def render_server_json(src, mode, sha):
    gen = tool("gen_files")
    files, errors = gen.outputs(src, mode, sha)
    if errors:
        return errors
    path = os.path.join(src, "server.json")
    with open(path + ".part", "wb") as f:
        f.write(files["server.json"])
    os.replace(path + ".part", path)
    return []


def run_quiet(fn, argv):
    buf = io.StringIO()
    old = sys.stdout
    sys.stdout = buf
    try:
        code = fn(argv)
    finally:
        sys.stdout = old
    return code, buf.getvalue()


def build(src, dist_root, mode, log):
    gen = tool("gen_files")
    rel = gen.load_release(src)
    v = rel["version"]
    outdir = os.path.join(dist_root, v)
    if mode == "release":
        blockers = release_blockers(src, rel)
        if blockers:
            for name, why in blockers:
                log("BLOCKER %s: %s" % (name, why))
            lines = len([n for n, _ in blockers if re.search(r":\d+$", n)])
            log("RESULT FAIL: --release is blocked by %d items (%d settings, approvals or files; %d lines "
                "in hand-written files); nothing was built" % (len(blockers), len(blockers) - lines, lines))
            return 1, outdir
    if os.path.exists(os.path.join(outdir, "RELEASED")):
        log("FAIL %s holds a RELEASED marker; a published version is never rebuilt" % outdir)
        log("HINT to rebuild it elsewhere (for example to compare it with the downloads), add --dist AN_EMPTY_FOLDER; "
            "the build then writes into AN_EMPTY_FOLDER%s%s" % (os.sep, v))
        log("RESULT FAIL (nothing was built or compared)")
        return 1, outdir
    facts = gen.server_facts(src)
    errors = []
    for what, have in (("SERVER_VERSION in the server", facts["version"]),
                       ("__version__ in src/tye_mcp/__init__.py", facts["init_version"])):
        if have != v:
            errors.append("%s is %r, release.json version is %r" % (what, have, v))
    try:
        day = gen.fixed_date(rel, facts, mode)
    except gen.GenError as e:
        errors.append(str(e))
        day = None
    if errors:
        for e in errors:
            log("FAIL %s" % e)
        log("RESULT FAIL (%d errors); nothing was built" % len(errors))
        return 1, outdir
    log("mode %s, version %s, GUIDE_VERSION %s, fixed time %s 00:00:00 UTC" % (mode, v, facts["guide_version"], day))
    log("python %s on %s %s, zlib %s (runtime %s)" % (platform.python_version(), platform.system(),
                                                    platform.release(), zlib.ZLIB_VERSION, zlib.ZLIB_RUNTIME_VERSION))
    changed, removed, gerr = gen.generate(src, mode)
    for p in changed:
        log("generated %s" % p)
    for p in removed:
        log("removed %s" % p)
    if gerr:
        for e in gerr:
            log("FAIL %s" % e)
        if any(e.endswith(": CR byte") for e in gerr):
            log("HINT this copy of the source has CRLF line endings. Clone it again with "
                "git clone -c core.autocrlf=false, or use the source archive of the release tag "
                "(docs/BUILDING.md).")
        log("RESULT FAIL (%d generation errors)" % len(gerr))
        return 1, outdir
    public, internal = asset_names(rel)
    try:
        os.makedirs(outdir, exist_ok=True)
    except OSError as e:
        log("FAIL cannot make %s (%s)" % (outdir, e.strerror or e))
        log("RESULT FAIL (nothing was built or compared)")
        return 1, outdir
    for name in public + internal + ["SHA256SUMS"]:
        p = os.path.join(outdir, name)
        if os.path.lexists(p):
            try:
                os.remove(p)
            except OSError as e:
                # a read-only file or a folder with an asset name: the build would fail later with a traceback
                log("FAIL cannot remove %s (%s)" % (p, e.strerror or e))
                log("RESULT FAIL (nothing was built or compared)")
                return 1, outdir
    bm = tool("build_mcpb")
    common = ["--src", src, "--fixed-time", day.isoformat(), "--no-sidecar"] + (["--release"] if mode == "release" else [])
    for extra, name in (([], public[0]), (["--noruntime"], internal[0]), (["--uv"], internal[1])):
        code, out = run_quiet(bm.main, common + extra + ["--out", os.path.join(outdir, name)])
        for line in out.splitlines():
            if line.startswith(("FAIL", "WARN", "RESULT")):
                log("%s: %s" % (name, line))
        if code != 0:
            log("RESULT FAIL (build_mcpb %s)" % name)
            return 1, outdir
    bd = tool("build_dist")
    paths, derr, dwarn = bd.build(src, outdir, mode, day)
    for w in dwarn:
        log("WARN %s" % w)
    if derr:
        for e in derr:
            log("FAIL %s" % e)
        log("RESULT FAIL (build_dist)")
        return 1, outdir
    pz = bm.zip_bytes(plugin_files(src), gen.fixed_time_tuple(day), first=".claude-plugin/plugin.json")
    with open(os.path.join(outdir, internal[2]), "wb") as f:
        f.write(pz)
    with open(os.path.join(outdir, internal[3]), "wb") as f:
        f.write(gen.install_links_text(v))
    errors = render_server_json(src, mode, sha256_file(os.path.join(outdir, public[0])))
    wheel = os.path.join(outdir, public[1])
    check_plugin(src, v, errors)
    check_wheel(wheel, v, errors)
    check_sdist(os.path.join(outdir, public[2]), wheel, errors)
    check_server_json(src, rel, os.path.join(outdir, public[0]), errors)
    check_versions(src, rel, outdir, errors)
    diff, stale, gerr = gen.generate(src, mode, check=True)
    errors.extend("generated file out of date after the build: %s" % p for p in diff + stale)
    errors.extend(gerr)
    if errors:
        for e in errors:
            log("FAIL %s" % e)
        log("RESULT FAIL (%d check errors); SHA256SUMS not written" % len(errors))
        return 1, outdir
    for line in write_sums(outdir, public):
        log("SHA256SUMS %s" % line)
    for name in sorted(public + internal):
        p = os.path.join(outdir, name)
        log("asset %-40s %8d bytes  %s  %s" % (name, os.path.getsize(p), sha256_file(p),
                                               "public" if name in public else "internal"))
    log("RESULT PASS (%s build in %s)" % (mode, outdir))
    return 0, outdir


def fill_drafts(folder, lines, log):
    """--rehash --drafts: the hashes of SHA256SUMS into the hash rows and cells of the drafts. A row may
    be indented and may end in blanks or CR (a Windows editor); the indent and the line end are kept.
    Returns the number of SHA256-PENDING left outside <!-- --> comments (any spelling of a row, not
    only the ones this function fills)."""
    left = 0
    for n in sorted(os.listdir(folder)):
        p = os.path.join(folder, n)
        if not n.endswith((".md", ".html")) or not os.path.isfile(p):
            continue
        with open(p, "rb") as f:
            text = f.read().decode("utf-8")
        new = text
        for line in lines:
            h, name = line.split("  ", 1)
            e = re.escape(name)
            new = re.sub(r"(?m)^([ \t]*)(?:[0-9a-f]{64}|SHA256-PENDING)(  %s)[ \t]*(\r?)$" % e,
                         r"\g<1>%s\2\3" % h, new)
            new = re.sub(r"(<code>\s*%s\s*</code>\s*</td>\s*<td>\s*<code>\s*)(?:[0-9a-f]{64}|SHA256-PENDING)"
                         r"(\s*</code>)" % e, r"\g<1>%s\2" % h, new)
        if new != text:
            with open(p, "wb") as f:
                f.write(new.encode("utf-8"))
            log("hashes written to %s" % p)
        rest = re.sub(r"(?s)<!--.*?-->", "", new).count("SHA256-PENDING")
        if rest:
            log("FAIL %s: %d SHA256-PENDING rows or cells left" % (p, rest))
        left += rest
    return left


def rehash(src, dist_root, mode, log, drafts=None):
    gen = tool("gen_files")
    rel = gen.load_release(src)
    outdir = os.path.join(dist_root, rel["version"])
    if os.path.exists(os.path.join(outdir, "RELEASED")):
        log("FAIL %s holds a RELEASED marker; a published version is never re-signed or rehashed" % outdir)
        log("RESULT FAIL (nothing was rehashed)")
        return 1
    public, _ = asset_names(rel)
    missing = [n for n in public if not os.path.isfile(os.path.join(outdir, n))]
    if missing:
        log("FAIL missing in %s: %s" % (outdir, ", ".join(missing)))
        log("RESULT FAIL (nothing was rehashed)")
        return 1
    errors = render_server_json(src, mode, sha256_file(os.path.join(outdir, public[0])))
    for e in errors:
        log("FAIL %s" % e)
    if errors:
        log("RESULT FAIL (server.json not written; nothing was rehashed)")
        return 1
    lines = write_sums(outdir, public)
    log("server.json fileSha256 and SHA256SUMS updated. Hash block for the release notes and docs drafts:")
    for line in lines:
        log("    " + line)
    errors = check_only(src, rel, outdir)
    if drafts and fill_drafts(drafts, lines, log):
        errors.append("SHA256-PENDING left in %s" % drafts)
    for e in errors:
        log("FAIL %s" % e)
    log("RESULT %s" % ("FAIL" if errors else "PASS"))
    return 1 if errors else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build, check or compare every tye-mcp artefact.")
    ap.add_argument("--src", default=os.path.dirname(HERE))
    ap.add_argument("--dist", default=None, help="dist root (default: <parent of the repository>/dist)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--draft", action="store_true")
    g.add_argument("--release", action="store_true")
    ap.add_argument("--check-only", action="store_true")
    ap.add_argument("--rehash", action="store_true")
    ap.add_argument("--drafts", default=None, metavar="FOLDER", help="with --rehash: fill the hash rows there")
    ap.add_argument("--compare", default=None, metavar="FOLDER",
                    help="with --draft or --release: compare the new build with the archives in FOLDER")
    a = ap.parse_args(argv)
    src = os.path.abspath(a.src)
    dist_root = os.path.abspath(a.dist or os.path.join(os.path.dirname(src), "dist"))
    mode = "release" if a.release else "draft"

    def log(line):
        print(line)
        sys.stdout.flush()
    if a.compare is not None and (a.check_only or a.rehash or not (a.draft or a.release)):
        # without a build in this run, <dist root>/<version> holds whatever was put there (an earlier build, or
        # downloads copied over it), and a download compared with its own copy passes; nothing is read from dist/
        log("FAIL compare: %s; run again with --release --compare <the folder with the downloads> (--draft for a "
            "draft build)" % ("--compare cannot be used with --check-only or --rehash, which build nothing"
                              if a.check_only or a.rehash else "--compare needs --draft or --release in the same "
                              "run, so the build it compares is made from the source now"))
        log("RESULT FAIL (nothing was built or compared)")
        return 1
    rel = tool("gen_files").load_release(src)
    outdir = os.path.join(dist_root, rel["version"])
    if a.check_only:
        errors = check_only(src, rel, outdir)
        for e in errors:
            log("FAIL %s" % e)
        log("RESULT %s (check-only of %s)" % ("FAIL" if errors else "PASS", outdir))
        return 1 if errors else 0
    if a.rehash:
        return rehash(src, dist_root, mode, log, a.drafts and os.path.abspath(a.drafts))
    if not (a.draft or a.release):
        ap.error("choose --draft, --release, --check-only or --rehash (--compare goes with --draft or --release)")
    named = None
    if a.compare is not None:
        # checked before the build: a name that is no readable folder ends here, with no traceback; so does the build
        # output folder (or the dist root, or a folder that stands for it), before the build replaces anything there
        named = os.path.abspath(a.compare) if a.compare else ""
        problem = folder_problem(named) or own_folder(named, dist_root, outdir, rel["version"], src)
        if problem:
            log("FAIL compare: %s" % problem)
            log("RESULT FAIL (nothing was built or compared)")
            return 1
    code, outdir = build(src, dist_root, mode, log)
    if code != 0:
        return code
    if named is not None:
        other = resolve_other(named, rel["version"])
        why = " (%s holds no archive, so its %s subfolder is compared)" % (named, rel["version"])
        log("compare folder: %s%s" % (other, "" if other == named else why))
        if same_folder(outdir, other):
            # the build's own folder would be compared with itself and pass, whatever was copied into it. own_folder()
            # refused it before the build; this is for a folder that became it during the build (a dangling link)
            log("FAIL compare: %s is the build output folder; name the folder that holds only the downloads" % other)
            log("RESULT FAIL (compare %s with %s)" % (outdir, other))
            return 1
        public, internal = asset_names(rel)
        try:
            # only the files that this run's build wrote stand for the build, never a file that was already there
            errors, notes = compare(outdir, other, public + internal)
        except OSError as e:
            errors, notes = ["cannot read %s or %s (%s)" % (outdir, other, e)], []
        for n in notes:
            log("compare %s" % n)
        for e in errors:
            log("FAIL compare: %s" % e)
        log("RESULT %s (compare %s with %s)" % ("FAIL" if errors else "PASS", outdir, other))
        code = 1 if errors else code
    return code


if __name__ == "__main__":
    sys.exit(main())
