"""Render every generated file of the tye-mcp repository from templates/*.in and release.json.

Usage (run with -I, from anywhere):
  py -3 -I tools/gen_files.py [--src <repository>] [--draft | --release] [--check]
                              [--mcpb-sha256 <hex>] [--links <file>]

--draft (the default) accepts the release.json placeholders. Every licence field holds license_spdx
once owner_go.licence is set, in both modes, and "LicenseRef-Pending" while it is null. --check
writes nothing: it renders in memory and lists every committed generated file that differs (exit 1).
--links writes the install links (A10) to the given file.

Templates use tokens of the form @@NAME@@. In .json.in and .toml.in templates every token sits
inside a string, and its value is escaped for that string. Each rendered file must parse, be ASCII,
use LF line endings and hold no @@ token. The server facts (version, GUIDE_VERSION, tool names,
whether cli() exists) are read from src/tye_mcp at run time; this tool never edits src/.

What it writes (all inside --src):
  generated/mcpb-manifest.json, generated/mcpb-manifest-uv.json, generated/pyproject-uv.toml
  pyproject.toml, server.json, gemini-extension.json, .claude-plugin/marketplace.json
  plugins/tye-mcp/... (plugin.json, .mcp.json, skill, commands, README, copies of the server,
                       the guide, LICENSE, NOTICE and the icon)
  examples/hosts/... (one snippet and one .md twin per host)
  assets/icon-512.png and assets/icon-400.png (placeholder while owner_go.logo is null)
Files in plugins/tye-mcp/, examples/hosts/ and generated/ that are not generated are removed (--check
lists them). The release gate treats only the files this tool writes, by exact name, as generated
(is_generated); it reads every other file as hand-written.
"""

import argparse
import base64
import datetime
import importlib.util
import json
import os
import re
import sys
import urllib.parse

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN_RE = re.compile(r"@@([A-Z0-9_]+)@@")
PLACEHOLDER_RE = re.compile(r"OWNER-|YYYY-|PLANS-PAGE", re.I)
# --release: text that must not be left in a hand-written public file (tools/build_release.py lists
# each line by path and number) or in a generated file (an error of this tool). "<!-- DRAFT" marks a
# text that still waits for its review. Any letter case counts, and each pattern is searched in the
# whole text, so a marker split over two lines counts too.
HAND_LEFT_RE = re.compile(r"OWNER-[A-Z]+|YYYY-MM(?:-DD)?|PLANS-PAGE|LicenseRef-Pending|<!--\s*DRAFT", re.I)
GENERATED_LEFT_RE = re.compile(r"@@[A-Z0-9_]+@@|OWNER-[A-Z]+|YYYY-MM(?:-DD)?|PLANS-PAGE|LicenseRef-Pending|"
                               r"<!--\s*DRAFT", re.I)
LICENSE_PLACEHOLDER = "LICENSE PENDING OWNER DECISION (default Apache-2.0)"
DRAFT_LICENSE = "LicenseRef-Pending"
OWNER_GO_KEYS = ["licence", "notice_trademark", "guide_ip", "logo", "privacy_text", "data_texts",
                 "company_name", "units_mm", "ban_wording", "mailboxes", "urls_checked",
                 "device_checks", "plugin_validate", "thai"]
GUIDE_FILES = ["overview", "operations", "generators", "placement", "examples", "errors"]
RECIPES = ["bracket_holes_fillets", "flange_bolt_circle", "shaft_keyway"]
SHA_PENDING = "PENDING-BUILD"
KEY_FILE = "~/.tye/api_key"
CHECKED_ON = "2026-12-08"

PLUGIN_DIR = "plugins/tye-mcp"
HOSTS_DIR = "examples/hosts"
# folders that hold only generated files: --check reports any other file there, and a write removes it
OWNED_DIRS = (PLUGIN_DIR, HOSTS_DIR, "generated")

# template -> generated file (paths relative to the repository root)
RENDERED = [
    ("mcpb-manifest.json.in", "generated/mcpb-manifest.json"),
    ("mcpb-manifest-uv.json.in", "generated/mcpb-manifest-uv.json"),
    ("pyproject-uv.toml.in", "generated/pyproject-uv.toml"),
    ("pyproject.toml.in", "pyproject.toml"),
    ("server.json.in", "server.json"),
    ("gemini-extension.json.in", "gemini-extension.json"),
    ("marketplace.json.in", ".claude-plugin/marketplace.json"),
    ("plugin.json.in", PLUGIN_DIR + "/.claude-plugin/plugin.json"),
    ("plugin-mcp.json.in", PLUGIN_DIR + "/.mcp.json"),
    ("skill-tye-cad.md.in", PLUGIN_DIR + "/skills/tye-cad/SKILL.md"),
    ("cmd-design-part.md.in", PLUGIN_DIR + "/commands/design-part.md"),
    ("cmd-list-builds.md.in", PLUGIN_DIR + "/commands/list-builds.md"),
    ("cmd-setup.md.in", PLUGIN_DIR + "/commands/setup.md"),
    ("plugin-README.md.in", PLUGIN_DIR + "/README.md"),
]
# byte copies into the plugin folder: (repository path, generated path)
PLUGIN_COPIES = ([("src/tye_mcp/tye_mcp_server.py", PLUGIN_DIR + "/server/tye_mcp_server.py")]
                 + [("src/tye_mcp/guide/%s.md" % g, PLUGIN_DIR + "/server/guide/%s.md" % g) for g in GUIDE_FILES]
                 + [("LICENSE", PLUGIN_DIR + "/LICENSE"), ("NOTICE", PLUGIN_DIR + "/NOTICE")])
ICON_512 = "assets/icon-512.png"
ICON_400 = "assets/icon-400.png"
PLUGIN_ICON = PLUGIN_DIR + "/assets/icon.png"


class GenError(Exception):
    pass


def _tool(name):
    spec = importlib.util.spec_from_file_location("tye_tools_" + name, os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read_bytes(src, rel):
    with open(os.path.join(src, *rel.split("/")), "rb") as f:
        return f.read()


def load_release(src):
    with open(os.path.join(src, "release.json"), "rb") as f:
        rel = json.loads(f.read().decode("ascii"))
    return rel


def server_facts(src):
    """What the build needs to know about the server, read from src/tye_mcp (never edited here)."""
    raw = read_bytes(src, "src/tye_mcp/tye_mcp_server.py")
    text = raw.decode("ascii", "replace")
    init = read_bytes(src, "src/tye_mcp/__init__.py").decode("ascii", "replace")

    def one(pattern, s):
        m = re.search(pattern, s, re.M)
        return m.group(1) if m else None
    return {
        "version": one(r'^SERVER_VERSION = "([^"]+)"\s*$', text),
        "guide_version": one(r'^GUIDE_VERSION = "([^"]+)"\s*$', text),
        "init_version": one(r'^__version__ = "([^"]+)"\s*$', init),
        "has_cli": bool(re.search(r"^def cli\(", text, re.M)),
        "tools": re.findall(r'^\s*"name": "(tye_[a-z_]+)",\s*$', text, re.M),
        "size": len(raw),
    }


def licence_value(rel, mode):
    """license_spdx once owner_go.licence is set, in --draft too (a draft then names the approved
    licence); "LicenseRef-Pending" while it is null. The mode does not change the value."""
    go = (rel.get("owner_go") or {}).get("licence")
    if go:
        return rel.get("license_spdx") or DRAFT_LICENSE
    return DRAFT_LICENSE


def fixed_date(rel, facts, mode):
    """The zip and tar date: release_date in --release, the date part of GUIDE_VERSION in --draft."""
    raw = rel.get("release_date", "") if mode == "release" else (facts.get("guide_version") or "")[:10]
    try:
        d = datetime.date(int(raw[0:4]), int(raw[5:7]), int(raw[8:10]))
        if len(raw) != 10 or raw[4] != "-" or raw[7] != "-":
            raise ValueError(raw)
    except (ValueError, IndexError):
        what = "release_date" if mode == "release" else "GUIDE_VERSION in the server"
        raise GenError("%s does not start with a date YYYY-MM-DD (got %r)" % (what, raw))
    return d


def fixed_time_tuple(d):
    return (d.year, d.month, d.day, 0, 0, 0)


def fixed_time_epoch(d):
    return int((datetime.datetime(d.year, d.month, d.day, tzinfo=datetime.timezone.utc)
                - datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)).total_seconds())


def values(rel, mode, mcpb_sha256=None):
    org, repo, ver = rel["github_org"], rel["repo_name"], rel["version"]
    repo_url = "https://github.com/%s/%s" % (org, repo)
    return {
        "VERSION": ver,
        "AUTHOR": rel["author_name"],
        "HOMEPAGE": rel["homepage"],
        "PRIVACY_URL": rel["privacy_url"],
        "TERMS_URL": rel["terms_url"],
        "PLANS_URL": rel["plans_url"],
        "PYPI_NAME": rel["pypi_name"],
        "REGISTRY_NAME": rel["registry_name"],
        "MARKETPLACE": rel["marketplace_name"],
        "REPO_URL": repo_url,
        "DOCS_URL": repo_url + "#readme",
        "SUPPORT_URL": repo_url + "/issues",
        "ICON_URL": "https://raw.githubusercontent.com/%s/%s/v%s/assets/icon-512.png" % (org, repo, ver),
        "MCPB_URL": "%s/releases/download/v%s/tye-mcp-%s.mcpb" % (repo_url, ver, ver),
        "MCPB_SHA256": mcpb_sha256 or SHA_PENDING,
        "LICENSE": licence_value(rel, mode),
    }


def _escape(value, kind):
    if kind in ("json", "toml"):
        return json.dumps(value, ensure_ascii=True)[1:-1]
    return value


def render(text, vals, kind, name="template"):
    """Replace every @@NAME@@ token; unknown tokens raise GenError. Single pass: inserted values are
    never scanned for tokens again."""
    missing = sorted(set(t for t in TOKEN_RE.findall(text) if t not in vals))
    if missing:
        raise GenError("%s: unknown token(s) %s" % (name, ", ".join("@@%s@@" % t for t in missing)))
    return TOKEN_RE.sub(lambda m: _escape(str(vals[m.group(1)]), kind), text)


def _kind(path):
    if path.endswith(".json") or path.endswith(".json.in"):
        return "json"
    if path.endswith(".toml") or path.endswith(".toml.in"):
        return "toml"
    return "text"


def validate_text(path, data):
    """Problems of one generated text file (an empty list when it is fine)."""
    problems = []
    if any(b > 127 for b in data):
        problems.append("%s: not ASCII" % path)
    if b"\r" in data:
        problems.append("%s: CR byte" % path)
    if not data.endswith(b"\n"):
        problems.append("%s: does not end with LF" % path)
    text = data.decode("ascii", "replace")
    if TOKEN_RE.search(text):
        problems.append("%s: an @@ token is left" % path)
    kind = _kind(path)
    if kind == "json":
        try:
            json.loads(text)
        except ValueError as e:
            problems.append("%s: invalid JSON (%s)" % (path, e))
    elif kind == "toml":
        try:
            import tomllib
        except ImportError:
            tomllib = None
        if tomllib is not None:
            try:
                tomllib.loads(text)
            except ValueError as e:
                problems.append("%s: invalid TOML (%s)" % (path, e))
    return problems


# ---------------------------------------------------------------------------------------------
# Host snippets (A9) and install links (A10). The snippets come from this table, not from
# templates/*.in: one data table keeps the 13 hosts consistent.
# ---------------------------------------------------------------------------------------------

GUI = "ABSOLUTE_PATH_TO_UVX"

HOSTS = [
    {"file": "claude_desktop_config.json", "host": "Claude Desktop (config by hand)", "gui": True,
     "top": "mcpServers", "url": "https://modelcontextprotocol.io/docs/develop/connect-local-servers",
     "paths": [("macOS", "`~/Library/Application Support/Claude/claude_desktop_config.json`"),
               ("Windows", "`%APPDATA%\\Claude\\claude_desktop_config.json`"),
               ("Linux", "`~/.config/Claude/claude_desktop_config.json`")],
     "key": "file",
     "first": "The easiest route for Claude Desktop is the extension file tye-mcp-{v}.mcpb from the "
              "release page: open it and enter the key in the extension settings. Use this snippet "
              "only when the extension does not work for you."},
    {"file": "claude_code.txt", "host": "Claude Code (manual route)", "gui": False, "top": None,
     "url": "https://code.claude.com/docs/en/mcp",
     "paths": [("All systems", "run the command in a terminal; Claude Code writes `~/.claude.json`")],
     "key": "file",
     "first": "The plugin route is easier: /plugin marketplace add, then /plugin install tye-mcp@{m}. "
              "Use this command when you do not want the plugin, or on Windows without the Python "
              "install manager."},
    {"file": "cursor_mcp.json", "host": "Cursor", "gui": True, "top": "mcpServers",
     "url": "https://docs.grok.com/build/agents-window/mcp",
     "paths": [("All systems", "`~/.cursor/mcp.json`")], "key": "file"},
    {"file": "vscode_mcp.json", "host": "VS Code", "gui": True, "top": "servers",
     "url": "https://code.visualstudio.com/docs/agents/reference/mcp-configuration",
     "paths": [("Workspace", "`.vscode/mcp.json` in your project folder"),
               ("User", "the MCP: Open User Configuration command")],
     "key": "input",
     "first": "VS Code asks for the key the first time the server starts and keeps it as a secret "
              "input. VS Code calls this file format the local harness format and marks it as "
              "deprecated."},
    {"file": "copilot_mcp-config.json", "host": "GitHub Copilot CLI", "gui": False, "top": "mcpServers",
     "url": "https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-mcp-servers",
     "paths": [("All systems", "`~/.copilot/mcp-config.json`")], "key": "file",
     "first": "The entry sets \"type\": \"local\" and \"tools\": [\"*\"], as every example of the Copilot "
              "CLI documentation does. \"*\" turns on all four tye tools."},
    {"file": "windsurf_mcp_config.json", "host": "Windsurf and Devin Desktop", "gui": True,
     "top": "mcpServers", "url": "https://docs.devin.ai/desktop/cascade/mcp",
     "paths": [("Windsurf", "`~/.codeium/windsurf/mcp_config.json`"),
               ("Devin Desktop", "`~/.config/devin/mcp_config.json`")],
     "key": "file",
     "first": "Which of the two paths your version reads was not confirmed. Try the first one, then "
              "the second."},
    {"file": "zed_settings.json", "host": "Zed", "gui": True, "top": "context_servers",
     "url": "https://zed.dev/docs/ai/mcp",
     "paths": [("All systems", "Zed settings (`settings.json`); the path per system was not confirmed")],
     "key": "file"},
    {"file": "cline_mcp_settings.json", "host": "Cline", "gui": True, "top": "mcpServers",
     "url": "https://docs.cline.bot/mcp/configuring-mcp-servers",
     "paths": [("All systems", "Cline > MCP Servers > Configure (`cline_mcp_settings.json`)")],
     "key": "file"},
    {"file": "continue_tye.yaml", "host": "Continue", "gui": True, "top": "mcpServers",
     "url": "https://docs.continue.dev/customize/deep-dives/mcp",
     "paths": [("All systems", "`.continue/mcpServers/tye.yaml` in your project folder")],
     "key": "secret", "merge": "Save the block as its own file in that folder.",
     "first": "Store the key as the Continue secret TYE_API_KEY. The block reads it with "
              "${{ secrets.TYE_API_KEY }}."},
    {"file": "gemini_settings.json", "host": "Gemini CLI (config by hand)", "gui": False,
     "top": "mcpServers", "url": "https://geminicli.com/docs/tools/mcp-server/",
     "paths": [("All systems", "`~/.gemini/settings.json`")], "key": "file",
     "first": "The Gemini CLI extension is easier: gemini extensions install with the repository "
              "address, then gemini extensions config tye-mcp."},
    {"file": "antigravity_mcp_config.json", "host": "Antigravity CLI", "gui": False,
     "top": "mcpServers", "url": "https://antigravity.google/docs/mcp", "summary_only": True,
     "paths": [("All systems", "`~/.gemini/config/mcp_config.json` (from a search summary only)")],
     "key": "file"},
    {"file": "codex_config.toml", "host": "Codex CLI and IDE", "gui": False, "top": "mcp_servers",
     "url": "https://learn.chatgpt.com/docs/extend/mcp?surface=cli",
     "paths": [("All systems", "`~/.codex/config.toml`")], "key": "file",
     "first": "The ChatGPT desktop app reads the same file (not tested). Desktop apps may not see "
              "your shell PATH: there, write the full path of uvx (which uvx or where uvx) as the "
              "command."},
    {"file": "jetbrains_mcp.json", "host": "JetBrains AI Assistant", "gui": True, "top": "mcpServers",
     "url": "https://www.jetbrains.com/help/ai-assistant/mcp.html",
     "paths": [("All systems", "Settings > Tools > AI Assistant > Model Context Protocol (MCP)")],
     "key": "osvar",
     "first": "Support for an env block was not confirmed. Set TYE_API_KEY_FILE=~/.tye/api_key as a "
              "user environment variable of your system instead, then restart the IDE."},
]
TERMINAL_HOSTS = [h["file"] for h in HOSTS if not h["gui"]]
GUI_HOSTS = [h["file"] for h in HOSTS if h["gui"]]


def _server_obj(command, version, env=None, extra=None):
    obj = {"command": command, "args": ["tye-mcp@%s" % version]}
    if env is not None:
        obj["env"] = env
    obj.update(extra or {})
    return obj


def _json(obj):
    return (json.dumps(obj, indent=2, ensure_ascii=True) + "\n").encode("ascii")


def snippet_bytes(h, v):
    cmd = GUI if h["gui"] else "uvx"
    keyenv = {"TYE_API_KEY_FILE": KEY_FILE}
    f = h["file"]
    if f == "claude_code.txt":
        return ("claude mcp add --env TYE_API_KEY_FILE=%s --env TYE_BUILD_TIMEOUT_S=120 "
                "--transport stdio --scope user tye -- uvx tye-mcp@%s\n" % (KEY_FILE, v)).encode("ascii")
    if f == "vscode_mcp.json":
        return _json({"inputs": [{"type": "promptString", "id": "tye-key",
                                  "description": "ty\\e API key", "password": True}],
                      "servers": {"tye": dict([("type", "stdio")] + list(_server_obj(
                          cmd, v, {"TYE_API_KEY": "${input:tye-key}"}).items()))}})
    if f == "zed_settings.json":
        return _json({"context_servers": {"tye": _server_obj(cmd, v, keyenv)}})
    if f == "cline_mcp_settings.json":
        return _json({"mcpServers": {"tye": _server_obj(cmd, v, keyenv,
                                                         {"disabled": False, "autoApprove": []})}})
    if f == "gemini_settings.json":
        return _json({"mcpServers": {"tye": _server_obj(cmd, v, {"TYE_API_KEY_FILE": KEY_FILE,
                                                                   "TYE_BUILD_TIMEOUT_S": "120"},
                                                         {"timeout": 150000})}})
    if f == "jetbrains_mcp.json":
        return _json({"mcpServers": {"tye": _server_obj(cmd, v)}})
    if f == "copilot_mcp-config.json":
        # the Copilot CLI documentation gives every local server "type": "local" and "tools": ["*"]
        return _json({"mcpServers": {"tye": dict([("type", "local")] + list(_server_obj(
            cmd, v, keyenv, {"tools": ["*"]}).items()))}})
    if f == "continue_tye.yaml":
        return ("name: tye\n"
                "version: %s\n"
                "schema: v1\n"
                "mcpServers:\n"
                "  - name: tye\n"
                "    type: stdio\n"
                "    command: %s\n"
                "    args:\n"
                "      - tye-mcp@%s\n"
                "    env:\n"
                "      TYE_API_KEY: ${{ secrets.TYE_API_KEY }}\n" % (v, cmd, v)).encode("ascii")
    if f == "codex_config.toml":
        return ("[mcp_servers.tye]\n"
                "command = \"uvx\"\n"
                "args = [\"tye-mcp@%s\"]\n"
                "env = {TYE_API_KEY_FILE = \"%s\", TYE_BUILD_TIMEOUT_S = \"120\"}\n"
                "tool_timeout_sec = 150\n" % (v, KEY_FILE)).encode("ascii")
    return _json({h["top"]: {"tye": _server_obj(cmd, v, keyenv)}})


def _twin_name(f):
    return f.rsplit(".", 1)[0] + ".md"


def twin_bytes(h, v, market="tye"):
    f = h["file"]
    out = ["# %s: tye-mcp %s" % (h["host"], v), ""]
    checked = ("Checked against a search summary of %s on %s." if h.get("summary_only")
               else "Checked against %s on %s.") % (h["url"], CHECKED_ON)
    out += ["Snippet: `%s`. %s" % (f, checked), "", "Status: untested.", ""]
    # round 1 of 0.2.0 is GitHub only: until the repository links the PyPI project, the uvx form would
    # run whatever package holds the name there, with the key file in its environment
    out += ["tye-mcp is not on PyPI yet. Until this repository links the PyPI project, do not use the uvx",
            "form of this snippet: use the route in \"Without uv\" below.", ""]
    if h.get("first"):
        out += [h["first"].replace("{v}", v).replace("{m}", market), ""]
    out += ["## Where it goes", ""]
    for where, path in h["paths"]:
        out.append("- %s: %s" % (where, path))
    if h.get("merge"):
        out += ["", h["merge"]]
    elif h["top"]:
        out += ["", "Merge the `tye` entry into the `%s` part of the existing file." % h["top"]]
    out += ["", "## Command", ""]
    if h["gui"]:
        out += ["This app may not see your shell PATH when it starts from a menu, the Dock or Finder.",
                "Replace ABSOLUTE_PATH_TO_UVX with the output of `which uvx` (macOS, Linux) or "
                "`where uvx` (Windows).",
                "The snippet runs `uvx tye-mcp@%s`, the version this snippet was made for." % v]
    else:
        out += ["The snippet runs `uvx tye-mcp@%s` with uvx from your PATH." % v]
    out += ["", "## The API key", ""]
    if h["key"] == "file" or h["key"] == "osvar":
        out += ["The snippet names a key file, never the key itself.",
                "Create the file `~/.tye/api_key` yourself in a text editor and paste the key into it.",
                "",
                "1. Windows: use Notepad and choose Save as type: All files, so no .txt is added.",
                "2. macOS and Linux: use nano in Terminal, then run `chmod 600 ~/.tye/api_key`.",
                "",
                "tye-mcp expands `~` itself on every system."]
    elif h["key"] == "input":
        out += ["The key goes into the VS Code secret input `tye-key`, not into the file."]
    else:
        out += ["The key goes into the Continue secret store, not into the file."]
    out += ["The AI app never needs to see the key; do not paste it into the chat.", ""]
    out += ["## Without uv", ""]
    out += ["Download `src/tye_mcp/tye_mcp_server.py` and the folder `src/tye_mcp/guide` from the "
            "release, and keep them side by side."]
    if f == "claude_code.txt":
        out += ["", "macOS and Linux:", "",
                "    claude mcp add --env TYE_API_KEY_FILE=%s --env TYE_BUILD_TIMEOUT_S=120 --transport stdio "
                "--scope user tye -- python3 -I /full/path/tye_mcp_server.py" % KEY_FILE,
                "", "Windows:", "",
                "    claude mcp add --env TYE_API_KEY_FILE=%s --env TYE_BUILD_TIMEOUT_S=120 --transport stdio "
                "--scope user tye -- py -3 -I C:\\full\\path\\tye_mcp_server.py" % KEY_FILE]
    else:
        py = "/full/path/to/python3" if h["gui"] else "python3"
        # Claude Desktop: no -3, the argument that python.exe refuses ("Unknown option: -3") when the app
        # runs its own Python with the arguments of the entry (device check DC-2, 2026-12-19, seen for the
        # extension; whether it does this for a config entry is not known). -I is valid both ways.
        win = "`-I`" if f == "claude_desktop_config.json" else "`-3`, `-I`"
        out += ["Then use this command and these arguments instead of uvx:", "",
                "- macOS and Linux: command `%s`, arguments `-I` and `/full/path/tye_mcp_server.py`." % py,
                "- Windows: command `py`, arguments %s and `C:\\full\\path\\tye_mcp_server.py`." % win]
        if h["gui"]:
            out += ["", "Find the full path of Python with `which python3` (macOS, Linux)."]
    out += ["", "Needs Python 3.10 or newer. Tested with Python 3.12.", ""]
    return ("\n".join(out)).encode("ascii")


def host_files(v, market="tye"):
    files = {}
    for h in HOSTS:
        files[HOSTS_DIR + "/" + h["file"]] = snippet_bytes(h, v)
        files[HOSTS_DIR + "/" + _twin_name(h["file"])] = twin_bytes(h, v, market)
    return files


def link_objects(v):
    env = {"TYE_API_KEY_FILE": KEY_FILE}
    cursor = {"command": "uvx", "args": ["tye-mcp@%s" % v], "env": env}
    vscode = {"name": "tye", "type": "stdio", "command": "uvx", "args": ["tye-mcp@%s" % v], "env": env}
    return cursor, vscode


def install_links(v):
    cursor, vscode = link_objects(v)
    cj = json.dumps(cursor, separators=(",", ":"))
    vj = json.dumps(vscode, separators=(",", ":"))
    cur = ("cursor://anysphere.cursor-deeplink/mcp/install?name=tye&config="
           + urllib.parse.quote(base64.b64encode(cj.encode("ascii")).decode("ascii"), safe=""))
    vsc = "vscode:mcp/install?" + urllib.parse.quote(vj, safe="")
    web = "https://vscode.dev/redirect?url=" + urllib.parse.quote(vsc, safe="")
    return {"cursor": cur, "vscode": vsc, "vscode-web": web, "vscode-cli": "code --add-mcp '%s'" % vj}


def install_links_text(v):
    links = install_links(v)
    lines = ["# tye-mcp %s install links. Input for the docs after the PyPI release; not a public asset." % v,
             "# Next to each link the docs say: If the server does not start, open the config and replace",
             "# uvx with its full path (which uvx or where uvx).",
             "# The key file ~/.tye/api_key is created by the user in a text editor."]
    for k in ("cursor", "vscode", "vscode-web", "vscode-cli"):
        lines.append("%s %s" % (k, links[k]))
    return ("\n".join(lines) + "\n").encode("ascii")


# ---------------------------------------------------------------------------------------------
# Icons
# ---------------------------------------------------------------------------------------------

def logo_problem(src, rel):
    """With owner_go.logo set, assets/icon-512.png must be the logo file: present, a 512x512 PNG,
    and not the generated placeholder. Returns the problem as text, or None."""
    if not (rel.get("owner_go") or {}).get("logo"):
        return None
    try:
        data = read_bytes(src, ICON_512)
    except OSError:
        return "%s is missing: owner_go.logo is set, so the logo file must be placed there" % ICON_512
    png = _tool("png_tools")
    try:
        w, h, px = png.read_png(data)
    except ValueError as e:
        return "%s cannot be read as a PNG (%s)" % (ICON_512, e)
    if (w, h) != (512, 512):
        return "%s must be 512x512 (got %dx%d)" % (ICON_512, w, h)
    if px == png.placeholder(512):
        return ("%s is still the generated placeholder, but owner_go.logo is set: place the logo file "
                "there" % ICON_512)
    return None


def icon_files(src, rel, errors, mode="draft"):
    """assets/icon-512.png and icon-400.png. Existing bytes are kept when the pixels are already the
    wanted ones, so a different zlib build never rewrites a committed icon. In --release with
    owner_go.logo set, the generated placeholder is refused (it must never ship as the logo)."""
    png = _tool("png_tools")
    files = {}

    def existing(path):
        try:
            return read_bytes(src, path)
        except OSError:
            return None

    logo = (rel.get("owner_go") or {}).get("logo")
    cur512 = existing(ICON_512)
    if logo:
        if cur512 is None:
            errors.append("%s is missing: owner_go.logo is set, so the logo file must be placed there" % ICON_512)
            return files
        w, h, px512 = png.read_png(cur512)
        if (w, h) != (512, 512):
            errors.append("%s must be 512x512 (got %dx%d)" % (ICON_512, w, h))
            return files
        if mode == "release" and px512 == png.placeholder(512):
            errors.append(logo_problem(src, rel))
        files[ICON_512] = cur512
    else:
        px512 = png.placeholder(512)
        keep = False
        if cur512 is not None:
            try:
                keep = png.read_png(cur512) == (512, 512, px512)
            except ValueError:
                keep = False
        files[ICON_512] = cur512 if keep else png.write_png(512, 512, px512)
    px400 = png.resize_box(512, 512, px512, 400, 400)
    cur400 = existing(ICON_400)
    keep = False
    if cur400 is not None:
        try:
            keep = png.read_png(cur400) == (400, 400, px400)
        except ValueError:
            keep = False
    files[ICON_400] = cur400 if keep else png.write_png(400, 400, px400)
    files[PLUGIN_ICON] = files[ICON_512]
    return files


# ---------------------------------------------------------------------------------------------
# Main entry points
# ---------------------------------------------------------------------------------------------

def existing_sha256(src):
    """fileSha256 of the mcpb package in the committed server.json (kept when no build gives one)."""
    try:
        sj = json.loads(read_bytes(src, "server.json").decode("ascii"))
        for p in sj.get("packages", []):
            if p.get("registryType") == "mcpb" and re.match(r"^[0-9a-f]{64}$", str(p.get("fileSha256"))):
                return p["fileSha256"]
    except (OSError, ValueError, AttributeError):
        pass
    return None


def outputs(src, mode="draft", mcpb_sha256=None):
    """Every generated file as {repository path: bytes}, plus a list of errors."""
    errors = []
    rel = load_release(src)
    vals = values(rel, mode, mcpb_sha256 or existing_sha256(src))
    files = {}
    for tpl, out in RENDERED:
        text = read_bytes(src, "templates/" + tpl).decode("ascii")
        if not text.strip():
            errors.append("templates/%s is empty" % tpl)
            continue
        try:
            files[out] = render(text, vals, _kind(tpl), tpl).encode("ascii")
        except (GenError, UnicodeEncodeError) as e:
            errors.append(str(e))
    for path, data in files.items():
        errors.extend(validate_text(path, data))
    for srcrel, out in PLUGIN_COPIES:
        try:
            files[out] = read_bytes(src, srcrel)
        except OSError:
            errors.append("%s is missing, so %s cannot be copied" % (srcrel, out))
    files.update(host_files(rel["version"], rel["marketplace_name"]))
    try:
        files.update(icon_files(src, rel, errors, mode))
    except ValueError as e:
        errors.append("icon: %s" % e)
    if mode == "release":
        errors.extend(release_left(files))
    return files, errors


def generated_paths():
    """Every repository path (forward slashes) that this tool writes, by exact name."""
    paths = set(out for _, out in RENDERED) | set(out for _, out in PLUGIN_COPIES)
    paths |= {ICON_512, ICON_400, PLUGIN_ICON}
    for h in HOSTS:
        paths |= {HOSTS_DIR + "/" + h["file"], HOSTS_DIR + "/" + _twin_name(h["file"])}
    return paths


def is_generated(path):
    """True only for a repository path (forward slashes) that this tool writes, by exact name. Any other
    file counts as hand-written, also one inside a folder this tool owns (OWNED_DIRS; --check reports
    it, and a write removes it)."""
    return path in generated_paths()


def release_left(files):
    """--release: one error per generated text file that still holds a token or a draft placeholder."""
    errors = []
    for path in sorted(files):
        if path.endswith(".png"):
            continue
        hits = sorted(set(GENERATED_LEFT_RE.findall(files[path].decode("ascii", "replace"))))
        if hits:
            errors.append("%s: %s left in a generated file (release mode)" % (path, ", ".join(hits)))
    return errors


def owned_stale(src, files):
    """Files inside the folders this tool owns that it does not generate."""
    stale = []
    for folder in OWNED_DIRS:
        base = os.path.join(src, *folder.split("/"))
        for root, dirs, names in os.walk(base):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for n in names:
                rel = os.path.relpath(os.path.join(root, n), src).replace(os.sep, "/")
                if rel not in files:
                    stale.append(rel)
    return sorted(stale)


def differences(src, files):
    diff = []
    for path in sorted(files):
        try:
            cur = read_bytes(src, path)
        except OSError:
            cur = None
        if cur != files[path]:
            diff.append(path)
    return diff


def write(src, files):
    changed = differences(src, files)
    for path in changed:
        full = os.path.join(src, *path.split("/"))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        tmp = full + ".part"
        with open(tmp, "wb") as f:
            f.write(files[path])
        os.replace(tmp, full)
    removed = owned_stale(src, files)
    for path in removed:
        os.remove(os.path.join(src, *path.split("/")))
    for folder in OWNED_DIRS:                        # drop folders left empty
        base = os.path.join(src, *folder.split("/"))
        for root, dirs, names in os.walk(base, topdown=False):
            if root != base and not os.listdir(root):
                os.rmdir(root)
    return changed, removed


def generate(src, mode="draft", mcpb_sha256=None, check=False):
    """Render everything; write it unless check is true. Returns (changed, removed, errors)."""
    files, errors = outputs(src, mode, mcpb_sha256)
    if check:
        return differences(src, files), owned_stale(src, files), errors
    changed, removed = write(src, files)
    return changed, removed, errors


def main(argv=None):
    ap = argparse.ArgumentParser(description="Render the generated files of the tye-mcp repository.")
    ap.add_argument("--src", default=os.path.dirname(HERE))
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--draft", action="store_true")
    g.add_argument("--release", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--mcpb-sha256", default=None)
    ap.add_argument("--links", default=None)
    a = ap.parse_args(argv)
    src = os.path.abspath(a.src)
    mode = "release" if a.release else "draft"
    if a.mcpb_sha256 and not re.match(r"^[0-9a-f]{64}$", a.mcpb_sha256):
        print("FAIL --mcpb-sha256 must be 64 lowercase hex characters")
        return 1
    changed, removed, errors = generate(src, mode, a.mcpb_sha256, check=a.check)
    verb = "differs" if a.check else "written"
    for p in changed:
        print("%s %s" % (verb, p))
    for p in removed:
        print("%s %s" % ("not generated" if a.check else "removed", p))
    if a.links:
        with open(a.links, "wb") as f:
            f.write(install_links_text(load_release(src)["version"]))
        print("links %s" % a.links)
    for e in errors:
        print("FAIL %s" % e)
    bad = errors or (a.check and (changed or removed))
    print("RESULT %s (%s mode, %d changed, %d removed, %d errors)"
          % ("FAIL" if bad else "PASS", mode, len(changed), len(removed), len(errors)))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
