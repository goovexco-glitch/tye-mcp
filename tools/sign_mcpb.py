"""Append or strip an MCPB signature block (append mechanics only; standard library only).

Usage (run with -I):
  py -3 -I tools/sign_mcpb.py --der <signature.der> <bundle.mcpb>
  py -3 -I tools/sign_mcpb.py --strip <bundle.mcpb>

--der appends the block that the mcpb CLI documents for signed bundles:
  b"MCPB_SIG_V1" + 4-byte little-endian length of the DER data + the PKCS#7 DER bytes + b"MCPB_SIG_END"
then re-reads the bundle and checks that it still opens as a zip with intact entries.
--strip removes that block again and restores the unsigned bytes.

This tool does not create or check a signature. A real signature needs a code-signing certificate
and the `mcpb sign` / `mcpb verify` CLI.

Order rule: a signature changes the .mcpb hash, so signing comes before SHA256SUMS, server.json
fileSha256 and any publication. Run `tools/build_release.py --rehash` afterwards. A published
version is never re-signed: this tool refuses to run when a RELEASED marker file sits next to
the bundle (dist/<version>/RELEASED).
"""

import argparse
import io
import os
import struct
import sys
import zipfile

sys.dont_write_bytecode = True

MAGIC = b"MCPB_SIG_V1"
END = b"MCPB_SIG_END"
MAX_DER = 1 << 20


def block(der):
    return MAGIC + struct.pack("<I", len(der)) + der + END


def split(data):
    """(unsigned bytes, der) when data ends with a signature block, else (data, None)."""
    if not data.endswith(END):
        return data, None
    i = data.rfind(MAGIC)
    while i >= 0:
        if i + len(MAGIC) + 4 <= len(data):
            n = struct.unpack("<I", data[i + len(MAGIC):i + len(MAGIC) + 4])[0]
            if i + len(MAGIC) + 4 + n + len(END) == len(data):
                return data[:i], data[i + len(MAGIC) + 4:i + len(MAGIC) + 4 + n]
        i = data.rfind(MAGIC, 0, i)
    return data, None


def zip_ok(data):
    """None when data opens as a zip with intact entries, else the problem."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            bad = z.testzip()
            if bad:
                return "CRC error in %s" % bad
            if not z.namelist():
                return "no entries"
    except zipfile.BadZipFile as e:
        return "not a zip: %s" % e
    return None


def released(bundle):
    return os.path.exists(os.path.join(os.path.dirname(os.path.abspath(bundle)), "RELEASED"))


def sign(bundle, der):
    if released(bundle):
        raise ValueError("a RELEASED marker is next to %s: a published version is never re-signed" % bundle)
    if not der or len(der) > MAX_DER:
        raise ValueError("the DER data must be 1 to %d bytes" % MAX_DER)
    if der[0] != 0x30:
        raise ValueError("the DER data does not start with a SEQUENCE (0x30); is it PKCS#7 DER?")
    with open(bundle, "rb") as f:
        data = f.read()
    if split(data)[1] is not None:
        raise ValueError("%s is already signed; run --strip first" % bundle)
    problem = zip_ok(data)
    if problem:
        raise ValueError("%s: %s" % (bundle, problem))
    signed = data + block(der)
    problem = zip_ok(signed)
    if problem:
        raise ValueError("the signed bundle does not open: %s" % problem)
    _write(bundle, signed)
    with open(bundle, "rb") as f:
        again = f.read()
    if again != signed or zip_ok(again):
        raise ValueError("re-reading %s gave different bytes or a broken zip" % bundle)
    return len(data), len(signed)


def strip(bundle):
    if released(bundle):
        raise ValueError("a RELEASED marker is next to %s: a published bundle is not changed" % bundle)
    with open(bundle, "rb") as f:
        data = f.read()
    unsigned, der = split(data)
    if der is None:
        raise ValueError("%s has no signature block" % bundle)
    problem = zip_ok(unsigned)
    if problem:
        raise ValueError("the unsigned bytes do not open: %s" % problem)
    _write(bundle, unsigned)
    return len(data), len(unsigned)


def _write(path, data):
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Append or strip an MCPB signature block.")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--der", default=None, help="PKCS#7 DER signature file to append")
    g.add_argument("--strip", action="store_true")
    ap.add_argument("bundle")
    a = ap.parse_args(argv)
    try:
        if a.strip:
            before, after = strip(a.bundle)
            print("stripped %s: %d -> %d bytes" % (a.bundle, before, after))
        else:
            with open(a.der, "rb") as f:
                der = f.read()
            before, after = sign(a.bundle, der)
            print("signed %s: %d -> %d bytes; now run tools/build_release.py --rehash" % (a.bundle, before, after))
    except (OSError, ValueError) as e:
        print("FAIL %s" % e)
        return 1
    print("RESULT PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
