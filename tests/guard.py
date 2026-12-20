"""Socket guard: any connection or name lookup that is not loopback fails the test run.

Allowed: 127.0.0.0/8, ::1 (also IPv4-mapped) and the name "localhost". Everything else writes
NON_LOOPBACK_CONNECT_ATTEMPT <target> to stderr and then
  - in a server subprocess (mode "exit"): os._exit(97);
  - in the test process (mode "raise"): raises GuardViolation (a BaseException, so no code path
    swallows it as a network error) and records it in VIOLATIONS, which run_tests checks.
Name resolution of other hosts is blocked too, so not even a DNS query leaves the PC. That covers
forward lookups (getaddrinfo, gethostbyname, gethostbyname_ex) and reverse ones (gethostbyaddr,
which socket.getfqdn uses, and getnameinfo), and the address of sendto and sendmsg.
"""

import contextlib
import ipaddress
import os
import socket
import sys

MARKER = "NON_LOOPBACK_CONNECT_ATTEMPT"
VIOLATIONS = []          # unexpected violations in this process
EXPECTED = []            # violations raised inside expected_violation() (guard self-tests)
_STATE = {"installed": False, "mode": "raise", "expecting": 0}


class GuardViolation(BaseException):
    pass


def is_loopback_host(host):
    if host is None:
        return True                      # passive / bind-any lookups
    if isinstance(host, (bytes, bytearray)):
        host = host.decode("ascii", "replace")
    h = str(host).strip().lower()
    if h in ("", "localhost", "localhost."):
        return True
    if h.startswith("[") and h.endswith("]"):
        h = h[1:-1]
    h = h.split("%")[0]
    try:
        ip = ipaddress.ip_address(h)
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_loopback


def _check_address(address):
    if isinstance(address, (str, bytes)):     # AF_UNIX path: local
        return
    if isinstance(address, tuple) and address:
        if not is_loopback_host(address[0]):
            _violation("%s:%s" % (address[0], address[1] if len(address) > 1 else "?"))


def _violation(target):
    msg = "%s %s" % (MARKER, target)
    try:
        sys.stderr.write(msg + "\n")
        sys.stderr.flush()
    except Exception:
        pass
    if _STATE["mode"] == "exit":
        os._exit(97)
    if _STATE["expecting"]:
        EXPECTED.append(target)
    else:
        VIOLATIONS.append(target)
    raise GuardViolation(msg)


@contextlib.contextmanager
def expected_violation():
    """For guard self-tests: violations inside this block are recorded as expected."""
    _STATE["expecting"] += 1
    try:
        yield
    finally:
        _STATE["expecting"] -= 1


def install(mode="raise"):
    if _STATE["installed"]:
        _STATE["mode"] = mode
        return
    _STATE["installed"] = True
    _STATE["mode"] = mode
    sock_cls = socket.socket
    orig_connect = sock_cls.connect
    orig_connect_ex = sock_cls.connect_ex
    orig_sendto = sock_cls.sendto
    orig_create_connection = socket.create_connection
    orig_getaddrinfo = socket.getaddrinfo
    orig_gethostbyname = socket.gethostbyname
    orig_gethostbyname_ex = socket.gethostbyname_ex
    orig_gethostbyaddr = socket.gethostbyaddr
    orig_getnameinfo = socket.getnameinfo
    orig_sendmsg = getattr(sock_cls, "sendmsg", None)          # not on Windows

    def connect(self, address):
        _check_address(address)
        return orig_connect(self, address)

    def connect_ex(self, address):
        _check_address(address)
        return orig_connect_ex(self, address)

    def sendto(self, data, *args):
        if args:
            _check_address(args[-1])
        return orig_sendto(self, data, *args)

    def create_connection(address, *args, **kwargs):
        _check_address(address)
        return orig_create_connection(address, *args, **kwargs)

    def getaddrinfo(host, *args, **kwargs):
        if not is_loopback_host(host):
            _violation("getaddrinfo(%s)" % (host,))
        return orig_getaddrinfo(host, *args, **kwargs)

    def gethostbyname(host):
        if not is_loopback_host(host):
            _violation("gethostbyname(%s)" % (host,))
        return orig_gethostbyname(host)

    def gethostbyname_ex(host):
        if not is_loopback_host(host):
            _violation("gethostbyname_ex(%s)" % (host,))
        return orig_gethostbyname_ex(host)

    def gethostbyaddr(host):
        if not is_loopback_host(host):
            _violation("gethostbyaddr(%s)" % (host,))
        return orig_gethostbyaddr(host)

    def getnameinfo(sockaddr, flags):
        _check_address(sockaddr)
        return orig_getnameinfo(sockaddr, flags)

    def sendmsg(self, buffers, *args):
        if len(args) >= 3:
            _check_address(args[2])
        return orig_sendmsg(self, buffers, *args)

    sock_cls.connect = connect
    sock_cls.connect_ex = connect_ex
    sock_cls.sendto = sendto
    socket.create_connection = create_connection
    socket.getaddrinfo = getaddrinfo
    socket.gethostbyname = gethostbyname
    socket.gethostbyname_ex = gethostbyname_ex
    socket.gethostbyaddr = gethostbyaddr               # socket.getfqdn calls it by this module name
    socket.getnameinfo = getnameinfo
    if orig_sendmsg is not None:
        sock_cls.sendmsg = sendmsg
