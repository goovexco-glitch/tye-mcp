"""External link check for the public host docs.

Never run by the build or by the offline tests. A person runs it, or CI after the go to activate CI:

    py -3 -I tools/link_check.py --network README.md QUICKSTART.md docs/install/*.md

Without --network it only lists the URLs it would check and the ones it refuses; it opens nothing.

Deny-list (in code, checked before any request and again for every redirect):
  - tylellm.com and every subdomain, in any letter case, with or without a trailing dot, and any host
    that contains "tylellm" after percent-decoding and Unicode normalisation;
  - a URL with user information before the host (https://name@host/);
  - a host that is an IP address or only digits, and a host with non-ASCII characters;
  - every scheme other than http and https.
ty\\e blocks a network address when many requests from it fail, and an API key when many requests
made with it fail, so no program may send requests to it; only a person checks the tylellm.com
links, in a browser.

The offline tests inject an opener (G1_DOC_13) and check that it is never called for a refused URL.
"""

import ipaddress
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

DENY_WORD = "tylellm"
TIMEOUT_S = 15
USER_AGENT = "tye-mcp-link-check/1"
URL_RE = re.compile(r"https?://[^\s<>()\"'`\]]+")
# Placeholders and local addresses in the docs: listed, never fetched.
PLACEHOLDER_RE = re.compile(r"OWNER-ORG|PLANS-PAGE|ABSOLUTE_PATH|YOUR_NAME|@@|<|>|\.\.\.|"
                            r"localhost|127\.0\.0\.1|\[::1\]|example\.(com|org|net|test)|\.example\b", re.I)


def deny_reason(url):
    """Why this URL must not be requested, or None when it may be checked."""
    try:
        parts = urllib.parse.urlsplit(str(url).strip())
    except ValueError:
        return "not a valid URL"
    if parts.scheme.lower() not in ("http", "https"):
        return "only http and https URLs are checked"
    netloc = parts.netloc
    if "@" in netloc or "\\" in netloc:
        return "a URL with user information is never checked"
    raw = unicodedata.normalize("NFKC", urllib.parse.unquote(netloc)).lower()
    if DENY_WORD in raw.replace(".", "").replace("-", "") or DENY_WORD in raw:
        return "tylellm.com and its subdomains are never checked by a program"
    try:
        host = parts.hostname or ""
    except ValueError:
        return "not a valid host"
    host = unicodedata.normalize("NFKC", urllib.parse.unquote(host)).strip().rstrip(".").lower()
    if not host:
        return "no host"
    if DENY_WORD in host:
        return "tylellm.com and its subdomains are never checked by a program"
    if any(ord(c) > 127 for c in host):
        return "hosts with non-ASCII characters are not checked"
    try:
        ipaddress.ip_address(host)
        return "IP-address hosts are not checked"
    except ValueError:
        pass
    if re.fullmatch(r"[0-9.]+", host) or re.fullmatch(r"0x[0-9a-fx.]*", host):
        return "numeric hosts are not checked"
    return None


class _DenyRedirects(urllib.request.HTTPRedirectHandler):
    """Refuses a redirect to a denied URL before it is followed."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        reason = deny_reason(newurl)
        if reason:
            raise urllib.error.HTTPError(newurl, code, "redirect refused: " + reason, headers, fp)
        return urllib.request.HTTPRedirectHandler.redirect_request(self, req, fp, code, msg, headers, newurl)


def network_opener(url, timeout):
    """The real opener (only with --network). Returns (status, final URL)."""
    reason = deny_reason(url)
    if reason:                                  # second check, in case a caller skipped check()
        raise ValueError("refused: " + reason)
    opener = urllib.request.build_opener(_DenyRedirects())
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.status, resp.geturl()
    except urllib.error.HTTPError as e:
        if e.code not in (403, 405):
            raise
    req = urllib.request.Request(url, method="GET", headers={"User-Agent": USER_AGENT})
    with opener.open(req, timeout=timeout) as resp:
        return resp.status, resp.geturl()


def check(urls, opener, timeout=TIMEOUT_S):
    """[(url, result)] in input order. The opener is called only for URLs the deny-list allows."""
    out = []
    for url in urls:
        reason = deny_reason(url)
        if reason:
            out.append((url, "REFUSED (%s)" % reason))
            continue
        try:
            status, final = opener(url, timeout)
        except Exception as e:                  # a failed link is a result, not a crash
            out.append((url, "FAILED (%s: %s)" % (type(e).__name__, str(e)[:120])))
            continue
        later = deny_reason(final) if final and final != url else None
        if later:
            out.append((url, "REFUSED AFTER REDIRECT (%s)" % later))
        elif 200 <= int(status) < 400:
            out.append((url, "OK %d" % int(status)))
        else:
            out.append((url, "FAILED (HTTP %d)" % int(status)))
    return out


def extract_urls(text):
    """URLs in a text, without trailing punctuation, placeholders and local addresses skipped."""
    seen, out = set(), []
    for m in URL_RE.finditer(text):
        url = m.group(0).rstrip(".,;:!?*_")
        if PLACEHOLDER_RE.search(url) or url in seen:
            continue
        seen.add(url)
        out.append(url)
    return out


def main(argv=None, opener=None):
    argv = sys.argv[1:] if argv is None else argv
    network = "--network" in argv
    files = [a for a in argv if not a.startswith("--")]
    if not files:
        print("usage: link_check.py [--network] FILE...", file=sys.stderr)
        return 2
    urls = []
    for name in files:
        with open(name, "rb") as f:
            for u in extract_urls(f.read().decode("utf-8", "replace")):
                if u not in urls:
                    urls.append(u)
    if not network and opener is None:
        for u in urls:
            reason = deny_reason(u)
            print("%s  %s" % ("REFUSED (%s)" % reason if reason else "would check", u))
        print("link_check: %d URL(s); nothing was opened (add --network to check them)" % len(urls))
        return 0
    results = check(urls, opener or network_opener)
    bad = 0
    for u, r in results:
        print("%s  %s" % (r, u))
        if r.startswith("FAILED"):
            bad += 1
    print("link_check: %d URL(s), %d failed" % (len(results), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
