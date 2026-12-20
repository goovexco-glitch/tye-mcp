"""Offline checks of the documentation (tests/test_g1_doc.py, case G1_DOC_04).

What it checks:
  1. Sentence limits in the user docs (README.md, QUICKSTART.md, docs/install/, docs/troubleshooting/,
     docs/FAQ.md, docs/network.md): on average 15 words or fewer per sentence, and no sentence over
     30 words. Fenced code, inline code, tables, headings, HTML comments and URLs are not counted as
     prose (inline code and a URL count as one word each).
  2. Every relative link in every Markdown file of the repository resolves: the file or folder exists
     inside the repository, and a #anchor names a heading of the target Markdown file.
  3. README.md has 40 to 900 words (prose and tables; fenced code and HTML comments not counted).
  4. No public text uses the phrase that claims every country (the docs say "wherever ty\\e plans are
     sold").

It only reads files. It never opens a URL and never imports anything outside the standard library.

Usage:
    py -3 -I tools/docs_lint.py [repository root] [--stats]
Exit code 0 when there is no problem, 1 otherwise.
"""

import os
import re
import sys
import urllib.parse

AVG_MAX = 15.0
SENTENCE_MAX = 30
README_MIN = 40
README_MAX = 900

USER_DOCS = ("README.md", "QUICKSTART.md", "docs/FAQ.md", "docs/network.md")
USER_DOC_DIRS = ("docs/install", "docs/troubleshooting")
SKIP_DIRS = (".git", "_tmp", "__pycache__", "dist")
# Built from parts, so this file never contains the phrase it looks for.
ANY_COUNTRY_RE = re.compile(r"\bany\s+" + "count" + r"ry\b", re.I)
BINARY_EXT = (".png", ".ico", ".gif", ".jpg", ".jpeg", ".mcpb", ".whl", ".zip", ".gz")

FENCE_RE = re.compile(r"^\s*(```|~~~)")
LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
INLINE_CODE_RE = re.compile(r"(`+)(.+?)\1")
IMAGE_RE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
REF_DEF_RE = re.compile(r"^\s*\[[^\]]+\]:\s*(\S+)", re.M)
URL_RE = re.compile(r"<?\b(?:https?|mailto|cursor|vscode):[^\s>)\]]+>?")
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
SENT_SPLIT_RE = re.compile(r"(?<=[.!?])[\"')\]]*\s+")
WORD_RE = re.compile(r"[A-Za-z0-9]")


def repo_files(root):
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for f in sorted(files):
            yield os.path.join(base, f)


def rel(root, path):
    return os.path.relpath(path, root).replace(os.sep, "/")


def read_text(path):
    with open(path, "rb") as f:
        return f.read().decode("utf-8", "replace")


def user_docs(root):
    out = []
    for name in USER_DOCS:
        p = os.path.join(root, *name.split("/"))
        if os.path.isfile(p):
            out.append(p)
    for d in USER_DOC_DIRS:
        folder = os.path.join(root, *d.split("/"))
        if os.path.isdir(folder):
            for f in sorted(os.listdir(folder)):
                if f.endswith(".md"):
                    out.append(os.path.join(folder, f))
    return out


def _blank_comments(text):
    """HTML comments become blank text with the same line breaks (line numbers stay right)."""
    return COMMENT_RE.sub(lambda m: "\n" * m.group(0).count("\n"), text)


def prose_blocks(text):
    """(first line number, joined text) for every paragraph and list item outside code and tables."""
    text = _blank_comments(text)
    blocks, cur, start, in_fence = [], [], 0, False

    def flush():
        if cur:
            blocks.append((start, " ".join(cur)))
        del cur[:]

    for no, raw in enumerate(text.split("\n"), 1):
        line = raw.rstrip()
        if FENCE_RE.match(line):
            flush()
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        s = line.strip()
        if not s or s.startswith("|") or s.startswith("#"):
            flush()
            continue
        if s.startswith(">"):
            s = s.lstrip(">").strip()
        if LIST_RE.match(line):
            flush()
            s = LIST_RE.sub("", line, count=1).strip()
        if not cur:
            start = no
        cur.append(s)
    flush()
    return blocks


def clean_prose(s):
    s = INLINE_CODE_RE.sub(" CODE ", s)
    s = IMAGE_RE.sub(lambda m: m.group(1), s)
    s = LINK_RE.sub(lambda m: m.group(1), s)
    s = URL_RE.sub(" URL ", s)
    s = s.replace("**", "").replace("__", "")
    return s


def words(s):
    return [t for t in s.split() if WORD_RE.search(t)]


def sentences(text):
    """(line number, sentence, word count) for every prose sentence of a Markdown text."""
    out = []
    for line, block in prose_blocks(text):
        for sent in SENT_SPLIT_RE.split(clean_prose(block)):
            n = len(words(sent))
            if n:
                out.append((line, sent.strip(), n))
    return out


def sentence_stats(text):
    sents = sentences(text)
    total = sum(n for _, _, n in sents)
    avg = (float(total) / len(sents)) if sents else 0.0
    return sents, avg


def check_sentences(root):
    problems = []
    for p in user_docs(root):
        sents, avg = sentence_stats(read_text(p))
        if avg > AVG_MAX:
            problems.append("%s: %.1f words per sentence on average (limit %.0f)" % (rel(root, p), avg, AVG_MAX))
        for line, sent, n in sents:
            if n > SENTENCE_MAX:
                problems.append("%s:%d: sentence of %d words (limit %d): %s" % (
                    rel(root, p), line, n, SENTENCE_MAX, sent[:90]))
    return problems


def github_slug(heading):
    s = heading.strip().lower()
    s = INLINE_CODE_RE.sub(lambda m: m.group(2), s)
    s = LINK_RE.sub(lambda m: m.group(1), s)
    s = re.sub(r"[^a-z0-9 _-]", "", s)
    return s.replace(" ", "-")


def anchors(text):
    seen, out = {}, set()
    in_fence = False
    for line in _blank_comments(text).split("\n"):
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = re.match(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$", line)
        if m:
            slug = github_slug(m.group(1))
            n = seen.get(slug, 0)
            seen[slug] = n + 1
            out.add(slug if n == 0 else "%s-%d" % (slug, n))
    return out


def link_targets(text):
    """Link targets outside fenced code and inline code."""
    kept, in_fence = [], False
    for line in _blank_comments(text).split("\n"):
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if not in_fence:
            kept.append(INLINE_CODE_RE.sub(" ", line))
    body = "\n".join(kept)
    targets = [m.group(2) for m in LINK_RE.finditer(body)]
    targets += [m.group(1) for m in REF_DEF_RE.finditer(body)]
    return targets


def check_links(root):
    problems = []
    root_abs = os.path.abspath(root)
    cache = {}
    for p in repo_files(root):
        if not p.endswith(".md"):
            continue
        text = read_text(p)
        for target in link_targets(text):
            t = target.strip("<>")
            if SCHEME_RE.match(t):
                continue                      # external: never fetched here (tools/link_check.py)
            path_part, _, frag = t.partition("#")
            path_part = urllib.parse.unquote(path_part)
            if path_part:
                dest = os.path.abspath(os.path.join(os.path.dirname(p), *path_part.split("/")))
            else:
                dest = os.path.abspath(p)
            if not (dest == root_abs or dest.startswith(root_abs + os.sep)):
                problems.append("%s: link leaves the repository: %s" % (rel(root, p), target))
                continue
            if not os.path.exists(dest):
                problems.append("%s: broken relative link: %s" % (rel(root, p), target))
                continue
            if frag and dest.endswith(".md") and os.path.isfile(dest):
                if dest not in cache:
                    cache[dest] = anchors(read_text(dest))
                if frag.lower() not in cache[dest]:
                    problems.append("%s: anchor #%s not found in %s" % (rel(root, p), frag, rel(root, dest)))
    return problems


def readme_words(text):
    text = _blank_comments(text)
    kept, in_fence = [], False
    for line in text.split("\n"):
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if not in_fence:
            kept.append(line)
    return len(words(clean_prose("\n".join(kept)).replace("|", " ")))


def check_readme(root):
    p = os.path.join(root, "README.md")
    if not os.path.isfile(p):
        return ["README.md is missing"]
    n = readme_words(read_text(p))
    if not README_MIN <= n <= README_MAX:
        return ["README.md has %d words (allowed %d to %d)" % (n, README_MIN, README_MAX)]
    return []


def check_reach(root):
    problems = []
    for p in repo_files(root):
        if p.lower().endswith(BINARY_EXT):
            continue
        text = re.sub(r"\s+", " ", read_text(p))
        for m in ANY_COUNTRY_RE.finditer(text):
            problems.append("%s: says %r; write 'wherever ty\\e plans are sold'" % (rel(root, p), m.group(0)))
    return problems


def lint(root):
    return check_sentences(root) + check_links(root) + check_readme(root) + check_reach(root)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    stats = "--stats" in argv
    args = [a for a in argv if a != "--stats"]
    root = os.path.abspath(args[0] if args else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if stats:
        for p in user_docs(root):
            sents, avg = sentence_stats(read_text(p))
            longest = max([n for _, _, n in sents] or [0])
            print("%-40s sentences %4d  average %5.1f  longest %3d" % (rel(root, p), len(sents), avg, longest))
        print("README.md words: %d" % readme_words(read_text(os.path.join(root, "README.md"))))
    problems = lint(root)
    for pr in problems:
        print("DOCS PROBLEM: " + pr)
    print("docs_lint: %d problem(s)" % len(problems))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
