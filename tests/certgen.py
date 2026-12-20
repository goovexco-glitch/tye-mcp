"""Test certificates from the Python standard library alone (no openssl command, no download).

RSA-2048 keys from `secrets` with Miller-Rabin, PKCS#1 v1.5 SHA-256 signatures with pow(), and DER
X.509 v3 certificates with basicConstraints (critical), keyUsage, extKeyUsage, SAN, SKI and AKI, so
the strict chain checks of Python 3.13 (VERIFY_X509_STRICT) accept them. For tests only: the private
keys are written in plain PEM and nothing here is meant for real use.

ensure() returns {name: path}, cached in tests/_tmp/certs (one key for the CAs, one for the leaves):
  ca            the test CA "tye-mcp test CA"
  localhost     leaf for localhost, 127.0.0.1 and ::1          (+ leaf_key)
  tylellm       leaf for tylellm.com (used only behind tests/fake_proxy.py; never resolved)
  wronghost     leaf for wrong-host.invalid
  expired       leaf for localhost, valid 2020-01-01 to 2021-01-01
  notyet        leaf for localhost, valid from 2048-01-01
  selfsigned    self-signed leaf for localhost
  lax_ca        a CA without keyUsage, SKI and a critical basicConstraints
  lax_leaf      leaf for localhost from lax_ca, without AKI: accepted by default on 3.12,
                refused under VERIFY_X509_STRICT
"""

import base64
import datetime
import hashlib
import ipaddress
import os
import secrets
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
CERT_DIR = os.path.join(HERE, "_tmp", "certs")
FORMAT = "certgen 1"
E = 65537
_LOCK = threading.Lock()
_SMALL = [p for p in range(3, 2000, 2) if all(p % q for q in range(3, int(p ** 0.5) + 1, 2))]

OID_RSA = "1.2.840.113549.1.1.1"
OID_SHA256_RSA = "1.2.840.113549.1.1.11"
OID_CN, OID_O = "2.5.4.3", "2.5.4.10"
OID_BC, OID_KU, OID_EKU = "2.5.29.19", "2.5.29.15", "2.5.29.37"
OID_SAN, OID_SKI, OID_AKI = "2.5.29.17", "2.5.29.14", "2.5.29.35"
OID_SERVER_AUTH = "1.3.6.1.5.5.7.3.1"
DIGEST_INFO_SHA256 = bytes.fromhex("3031300d060960864801650304020105000420")


# -- DER ---------------------------------------------------------------------------------------
def _tlv(tag, body):
    n = len(body)
    if n < 128:
        head = bytes([n])
    else:
        b = n.to_bytes((n.bit_length() + 7) // 8, "big")
        head = bytes([0x80 | len(b)]) + b
    return bytes([tag]) + head + body


def _int(v):
    return _tlv(0x02, v.to_bytes(v.bit_length() // 8 + 1, "big"))


def _seq(*items):
    return _tlv(0x30, b"".join(items))


def _oid(dotted):
    parts = [int(x) for x in dotted.split(".")]
    out = bytearray([40 * parts[0] + parts[1]])
    for p in parts[2:]:
        chunk = [p & 0x7F]
        p >>= 7
        while p:
            chunk.append(0x80 | (p & 0x7F))
            p >>= 7
        out.extend(reversed(chunk))
    return _tlv(0x06, bytes(out))


def _bits(body, unused=0):
    return _tlv(0x03, bytes([unused]) + body)


def _time(dt):
    if dt.year < 2050:
        return _tlv(0x17, dt.strftime("%y%m%d%H%M%SZ").encode("ascii"))
    return _tlv(0x18, dt.strftime("%Y%m%d%H%M%SZ").encode("ascii"))


def _name(cn):
    rdn = lambda oid, v: _tlv(0x31, _seq(_oid(oid), _tlv(0x0C, v.encode("utf-8"))))
    return _seq(rdn(OID_O, "tye-mcp tests"), rdn(OID_CN, cn))


def _ext(oid, value, critical=False):
    return _seq(_oid(oid), b"\x01\x01\xff" if critical else b"", _tlv(0x04, value))


def _pem(kind, der):
    b = base64.b64encode(der).decode("ascii")
    return "-----BEGIN %s-----\n%s\n-----END %s-----\n" % (
        kind, "\n".join(b[i:i + 64] for i in range(0, len(b), 64)), kind)


# -- RSA ---------------------------------------------------------------------------------------
def is_probable_prime(n, rounds=24):
    if n < 2:
        return False
    for p in [2] + _SMALL:
        if n % p == 0:
            return n == p
    d, s = n - 1, 0
    while d % 2 == 0:
        d, s = d // 2, s + 1
    for _ in range(rounds):
        x = pow(secrets.randbelow(n - 3) + 2, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(s - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _prime(bits):
    while True:
        c = secrets.randbits(bits) | (3 << (bits - 2)) | 1      # top two bits set: n has 2 * bits bits
        if c % E != 1 and is_probable_prime(c):
            return c


def new_key(bits=2048):
    while True:
        p, q = _prime(bits // 2), _prime(bits // 2)
        if p != q:
            break
    d = pow(E, -1, (p - 1) * (q - 1))
    return {"n": p * q, "e": E, "d": d, "p": p, "q": q}


def key_pem(k):
    p, q, d = k["p"], k["q"], k["d"]
    der = _seq(_int(0), _int(k["n"]), _int(k["e"]), _int(d), _int(p), _int(q),
               _int(d % (p - 1)), _int(d % (q - 1)), _int(pow(q, -1, p)))
    return _pem("RSA PRIVATE KEY", der)


def sign(k, data):
    """PKCS#1 v1.5 with SHA-256 (RFC 8017 section 8.2), signed with the CRT."""
    t = DIGEST_INFO_SHA256 + hashlib.sha256(data).digest()
    size = (k["n"].bit_length() + 7) // 8
    m = int.from_bytes(b"\x00\x01" + b"\xff" * (size - 3 - len(t)) + b"\x00" + t, "big")
    p, q, d = k["p"], k["q"], k["d"]
    m1, m2 = pow(m, d % (p - 1), p), pow(m, d % (q - 1), q)
    s = m2 + q * ((pow(q, -1, p) * (m1 - m2)) % p)
    assert pow(s, k["e"], k["n"]) == m
    return s.to_bytes(size, "big")


def _public(k):
    return _seq(_int(k["n"]), _int(k["e"]))


# -- certificates ------------------------------------------------------------------------------
def certificate(cn, key, issuer_cn, issuer_key, not_before, not_after, ca=False, dns=(), ips=(), strict=True,
                aki=True):
    exts = [_ext(OID_BC, _seq(b"\x01\x01\xff") if ca else _seq(), critical=strict)]
    if ca and strict:
        exts.append(_ext(OID_KU, _bits(b"\x86", 1), critical=True))      # digitalSignature, keyCertSign, cRLSign
    elif not ca:
        exts.append(_ext(OID_KU, _bits(b"\xa0", 5), critical=True))      # digitalSignature, keyEncipherment
        exts.append(_ext(OID_EKU, _seq(_oid(OID_SERVER_AUTH))))
    if dns or ips:
        names = [_tlv(0x82, d.encode("ascii")) for d in dns] + [_tlv(0x87, ipaddress.ip_address(i).packed) for i in ips]
        exts.append(_ext(OID_SAN, _seq(*names)))
    if strict:
        exts.append(_ext(OID_SKI, _tlv(0x04, hashlib.sha1(_public(key)).digest())))
    if aki:
        exts.append(_ext(OID_AKI, _seq(_tlv(0x80, hashlib.sha1(_public(issuer_key)).digest()))))
    alg = _seq(_oid(OID_SHA256_RSA), b"\x05\x00")
    spki = _seq(_seq(_oid(OID_RSA), b"\x05\x00"), _bits(_public(key)))
    tbs = _seq(_tlv(0xA0, _int(2)), _int(secrets.randbits(63) | 1 << 62), alg, _name(issuer_cn),
               _seq(_time(not_before), _time(not_after)), _name(cn), spki, _tlv(0xA3, _seq(*exts)))
    return _pem("CERTIFICATE", _seq(tbs, alg, _bits(sign(issuer_key, tbs))))


def _dt(y, mo=1, d=1, h=0, mi=0, s=0):
    return datetime.datetime(y, mo, d, h, mi, s)


def ensure(folder=None):
    """Write (once) and return the test certificates as {name: path}."""
    folder = folder or CERT_DIR
    names = ("ca", "ca_key", "leaf_key", "localhost", "tylellm", "wronghost", "expired", "notyet", "selfsigned",
             "lax_ca", "lax_leaf")
    paths = dict((n, os.path.join(folder, n + ".pem")) for n in names)
    marker = os.path.join(folder, "FORMAT")
    with _LOCK:
        try:
            with open(marker) as f:
                if f.read().strip() == FORMAT and all(os.path.isfile(p) for p in paths.values()):
                    return paths
        except OSError:
            pass
        os.makedirs(folder, exist_ok=True)
        ca_key, leaf_key = new_key(), new_key()
        start, end = _dt(2020), _dt(2049, 12, 31, 23, 59, 59)
        local = dict(dns=("localhost",), ips=("127.0.0.1", "::1"))
        ca, lax = "tye-mcp test CA", "tye-mcp lax test CA"
        out = {
            "ca": certificate(ca, ca_key, ca, ca_key, start, end, ca=True),
            "ca_key": key_pem(ca_key),
            "leaf_key": key_pem(leaf_key),
            "localhost": certificate("localhost", leaf_key, ca, ca_key, start, end, **local),
            "tylellm": certificate("tylellm.com", leaf_key, ca, ca_key, start, end, dns=("tylellm.com",)),
            "wronghost": certificate("wrong-host.invalid", leaf_key, ca, ca_key, start, end,
                                     dns=("wrong-host.invalid",)),
            "expired": certificate("localhost", leaf_key, ca, ca_key, start, _dt(2021), **local),
            "notyet": certificate("localhost", leaf_key, ca, ca_key, _dt(2048), end, **local),
            "selfsigned": certificate("localhost", leaf_key, "localhost", leaf_key, start, end, **local),
            "lax_ca": certificate(lax, ca_key, lax, ca_key, start, end, ca=True, strict=False, aki=False),
            "lax_leaf": certificate("localhost", leaf_key, lax, ca_key, start, end, strict=False, aki=False,
                                    **local),
        }
        for n, text in out.items():
            with open(paths[n], "w", encoding="ascii", newline="\n") as f:
                f.write(text)
        with open(marker, "w", encoding="ascii", newline="\n") as f:
            f.write(FORMAT + "\n")
        return paths


if __name__ == "__main__":
    import sys
    import time
    t = time.monotonic()
    for k, v in sorted(ensure(sys.argv[1] if len(sys.argv) > 1 else None).items()):
        print(k, v)
    print("%.1f s" % (time.monotonic() - t))
