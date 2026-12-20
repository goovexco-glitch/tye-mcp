"""Build and check a tye-mcp MCP Bundle (.mcpb) with the Python standard library only.

Usage (run with -I, from anywhere):
  py -3 -I tools/build_mcpb.py [--src <repository dir>] [--manifest <manifest json>]
                               [--launcher <run_posix.sh>] [--out <file.mcpb>]
                               [--noruntime | --uv [--pyproject <toml>]] [--release]
                               [--fixed-time YYYY-MM-DD] [--no-sidecar] [--trial]

Three bundles come from this tool (tools/build_release.py builds all three):
  - the extension, manifest 0.3 (default): generated/mcpb-manifest.json, rendered by
    tools/gen_files.py from templates/mcpb-manifest.json.in;
  - --noruntime: the same with compatibility.runtimes removed (internal fallback bundle);
  - --uv: the uv TRIAL bundle, manifest 0.4 with server.type "uv" (generated/mcpb-manifest-uv.json
    and generated/pyproject-uv.toml), for testing only.

Defaults: --src is the repository root (the parent of tools/), --launcher is launchers/run_posix.sh
and --out is <parent of the repository>/dist/tye-mcp-<version>[-noruntime|-uv-TRIAL].mcpb.
--fixed-time sets the zip timestamp; without it the date part of GUIDE_VERSION in the server is used.
--release refuses any placeholder (@@ tokens, OWNER-, YYYY-, PLANS-PAGE, LicenseRef-Pending, the
LICENSE placeholder line). --no-sidecar skips the .sha256 file next to the bundle.

The mcpb CLI from npm is not used. This script replicates the checks that `mcpb validate`
and `mcpb pack` make (schema fields, entry point present, allowed ${...} tokens, sensitive file
names) and adds stricter ones (allowlist of files, ASCII text, no key literal, tool names match the
server, manifest version equals the server version, icon sizes, server size budget).

The start command of a server of type "python" (check_python_start) must work both ways that a host may
start it: as written, and with the command replaced by the Python that the host found while the
arguments are kept. The second way is not a guess: in device check DC-2 (2026-12-19, Windows 11, the
current Claude Desktop) the host replaced the win32 command "py" with its own python.exe and kept the
arguments "-3 -I <server>", and python.exe stopped with "Unknown option: -3". So each option before the
script is one of PY_OPTIONS (valid for python, for py and for python3), never a py launcher selector
such as -3 or -V:3.12; the script is the last argument, ${__dirname}/<a file in the bundle>; a .py
script goes with a Python command (python3, python or py), and a .sh script goes with /bin/sh, takes no
option (sh refuses -I) and must also run as Python: it is the sh+Python launcher, which compiles as
Python with warnings as errors and holds the line POLYGLOT_LINE.

--trial allows a server whose SERVER_VERSION differs from the manifest version, and forces a
.zip output name starting with TRIAL_DO_NOT_INSTALL_ so it cannot be installed by mistake.
Exit code 0 only if every check passed.
"""

import argparse
import hashlib
import io
import json
import os
import re
import struct
import sys
import zipfile

sys.dont_write_bytecode = True

GUIDE = ["overview", "operations", "generators", "placement", "examples", "errors"]
RECIPES = ["bracket_holes_fillets", "flange_bolt_circle", "shaft_keyway"]
# Allowlist: (path in the repository, path in the bundle). Nothing else is ever packed.
PACKAGE_FILES = ([("src/tye_mcp/tye_mcp_server.py", "server/tye_mcp_server.py")]
                 + [("src/tye_mcp/guide/%s.md" % g, "server/guide/%s.md" % g) for g in GUIDE]
                 + [("examples/recipes/%s.json" % r, "examples/%s.json" % r) for r in RECIPES]
                 + [("README.md", "README.md"), ("LICENSE", "LICENSE"), ("NOTICE", "NOTICE"),
                    ("CHANGELOG.md", "CHANGELOG.md"), ("assets/icon-512.png", "icon.png")])
LAUNCHER_ARC = "server/run_posix.sh"
# The uv TRIAL bundle keeps the package layout, because `uv run --directory` starts the script there.
UV_PACKAGE_FILES = ([("src/tye_mcp/__init__.py", "src/tye_mcp/__init__.py"),
                     ("src/tye_mcp/__main__.py", "src/tye_mcp/__main__.py"),
                     ("src/tye_mcp/tye_mcp_server.py", "src/tye_mcp/tye_mcp_server.py")]
                    + [("src/tye_mcp/guide/%s.md" % g, "src/tye_mcp/guide/%s.md" % g) for g in GUIDE]
                    + [("examples/recipes/%s.json" % r, "examples/%s.json" % r) for r in RECIPES]
                    + [("README.md", "README.md"), ("LICENSE", "LICENSE"), ("NOTICE", "NOTICE"),
                       ("CHANGELOG.md", "CHANGELOG.md"), ("assets/icon-512.png", "icon.png")])
UV_PYPROJECT_ARC = "pyproject.toml"
DEFAULT_MANIFEST = "generated/mcpb-manifest.json"
DEFAULT_UV_MANIFEST = "generated/mcpb-manifest-uv.json"
DEFAULT_UV_PYPROJECT = "generated/pyproject-uv.toml"
FIXED_TIME = (2026, 12, 8, 0, 0, 0)        # used only when the server has no GUIDE_VERSION date
SERVER_MAX = 245760                         # 240 KiB build gate
SERVER_WARN = 230000

TOP_KEYS = {"$schema", "manifest_version", "dxt_version", "name", "display_name", "version", "description",
            "long_description", "author", "repository", "homepage", "documentation", "support",
            "icon", "icons", "screenshots", "server", "tools", "tools_generated", "prompts",
            "prompts_generated", "keywords", "license", "privacy_policies", "compatibility",
            "user_config", "_meta", "localization"}
TOP_REQUIRED = ["manifest_version", "name", "version", "description", "author", "server"]
AUTHOR_KEYS = {"name", "email", "url"}
SERVER_KEYS = {"type", "entry_point", "mcp_config"}
MCP_KEYS = {"command", "args", "env", "platform_overrides"}
OVERRIDE_KEYS = {"command", "args", "env"}
PLATFORMS = {"darwin", "win32", "linux"}
UC_KEYS = {"type", "title", "description", "required", "default", "multiple", "sensitive", "min", "max"}
UC_TYPES = {"string", "number", "boolean", "directory", "file"}
COMPAT_KEYS = {"claude_desktop", "platforms", "runtimes"}
ICON_KEYS = {"src", "size", "theme"}
# user_config of the tye-mcp manifests: key -> (type, sensitive, required, env variable)
USER_CONFIG = {"api_key": ("string", True, True, "TYE_API_KEY"),
               "output_dir": ("directory", False, False, "TYE_OUTPUT_DIR"),
               "proxy": ("string", True, False, "TYE_PROXY"),
               "ca_file": ("file", False, False, "TYE_CA_FILE"),
               "python_path": ("file", False, False, "TYE_PYTHON")}
UV_SKIP_CONFIG = {"python_path"}            # the uv bundle has no launcher, so no Python choice
PINNED_ENV = {"TYE_API_KEY_FILE": "", "TYE_BASE_URL": "", "TYE_ALLOW_OTHER_BASE_URL": "", "TYE_HOST": "mcpb"}
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?(\+[0-9A-Za-z.-]+)?$")
TOKEN_RE = re.compile(r"\$\{([^}]*)\}")
WHOLE_TOKEN_RE = re.compile(r"^\$\{user_config\.[a-z][a-z0-9_]*\}$")
KEY_LITERAL_RE = re.compile(rb"gx_[A-Za-z0-9_-]{4,}")
SENSITIVE_NAME_RE = re.compile(r"(^|/)(credentials\.json|token\.json|id_rsa[^/]*|\.env[^/]*|api_key[^/]*|"
                               r"limits\.json|ledger\.json|longrun\.json|\.tye-mcp-builds\.jsonl)$|"
                               r"\.(pem|key|p12|pfx|log|pyc|pyo)$|"
                               r"(^|/)(\.ssh|__pycache__|tests|_tmp|\.venv|lib|venv)/", re.I)
TOOL_NAME_RE = re.compile(r'^\s*"name": "(tye_[a-z_]+)",\s*$', re.M)
MAIL_DOMAIN = b"@" + b"gmail"          # assembled so this file does not contain it
FAKE_MARKER = b"TEST_" + b"ONLY"       # the fake test key marker
SERVER_VERSION_RE = re.compile(r'^SERVER_VERSION = "([^"]+)"\s*$', re.M)
GUIDE_VERSION_RE = re.compile(r'^GUIDE_VERSION = "(\d{4})-(\d{2})-(\d{2})\.\d+"\s*$', re.M)
PNG_SIG = b"\x89PNG\r\n\x1a\n"
# The start command of a python server (check_python_start; device check DC-2)
PY_OPTIONS = {"-I"}
PY_COMMANDS = {"python3", "python", "py"}
PY_SELECTOR_RE = re.compile(r"^-(\d+(\.\d+)?(-(32|64|arm64))?|V:.*)$")
SH_COMMAND = "/bin/sh"
POLYGLOT_LINE = "0 and 0 <<'0'"
LICENSE_PLACEHOLDER = b"LICENSE PENDING OWNER DECISION"
RELEASE_TEXT_RE = re.compile(r"@@[A-Z0-9_]+@@|OWNER-ORG|PLANS-PAGE|LicenseRef-Pending")
RELEASE_MANIFEST_RE = re.compile(r"@@|OWNER-|YYYY-|PLANS-PAGE|LicenseRef-Pending")


def png_size(data):
    if not data.startswith(PNG_SIG) or len(data) < 24 or data[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", data[16:24])


def is_https(v):
    return isinstance(v, str) and v.startswith("https://") and len(v) > len("https://")


def check_manifest(m, files, errors, warnings, uv=False):
    """Schema 0.3 (and 0.4 for the uv TRIAL) checks by hand. `files` maps bundle path -> bytes."""
    if not isinstance(m, dict):
        errors.append("manifest is not a JSON object")
        return
    for k in sorted(set(m) - TOP_KEYS):
        errors.append("unknown top-level key %r (schema has additionalProperties false)" % k)
    for k in TOP_REQUIRED:
        if k not in m:
            errors.append("missing required key %r" % k)
    want_mv = "0.4" if uv else "0.3"
    if m.get("manifest_version") != want_mv:
        errors.append("manifest_version must be \"%s\" (got %r)" % (want_mv, m.get("manifest_version")))
    for k in ("name", "version", "description", "display_name", "long_description", "license", "homepage",
              "documentation", "support", "icon"):
        if k in m and not isinstance(m[k], str):
            errors.append("%s must be a string" % k)
    if not SEMVER_RE.match(str(m.get("version", ""))):
        errors.append("version is not semver: %r" % m.get("version"))
    if not re.match(r"^[a-z0-9][a-z0-9-]{1,63}$", str(m.get("name", ""))):
        errors.append("name should be lower-case letters, digits and dashes (it names files and logs)")
    if isinstance(m.get("display_name"), str) and re.search(r'[\\/:*?"<>|]', m["display_name"]):
        errors.append("display_name holds a character that is not allowed in a Windows file name")
    a = m.get("author")
    if not isinstance(a, dict) or not isinstance(a.get("name"), str):
        errors.append("author.name is required")
    else:
        for k in sorted(set(a) - AUTHOR_KEYS):
            errors.append("unknown author key %r" % k)
        if "email" in a:
            errors.append("author.email must not be set (contact goes through support)")
        if "url" in a and not is_https(a["url"]):
            errors.append("author.url must be an https URL")
    for k in ("homepage", "documentation", "support"):
        if k in m and not is_https(m[k]):
            errors.append("%s must be an https URL" % k)
    if "repository" in m:
        r = m["repository"]
        if not isinstance(r, dict) or set(r) != {"type", "url"} or not isinstance(r.get("type"), str):
            errors.append("repository must be {type, url}")
        elif not is_https(r.get("url")):
            errors.append("repository.url must be an https URL")
    pp = m.get("privacy_policies")
    if pp is not None:
        if not isinstance(pp, list) or not pp or not all(is_https(u) for u in pp):
            errors.append("privacy_policies must be a non-empty list of https URLs")
    s = m.get("server")
    uc = m.get("user_config") or {}
    if not isinstance(uc, dict):
        errors.append("user_config must be an object")
        uc = {}
    if not isinstance(s, dict):
        errors.append("server must be an object")
    else:
        for k in sorted(set(s) - SERVER_KEYS):
            errors.append("unknown server key %r" % k)
        for k in ("type", "entry_point", "mcp_config"):
            if k not in s:
                errors.append("server.%s is required" % k)
        types = ("uv",) if uv else ("python", "node", "binary")
        if s.get("type") not in types:
            errors.append("server.type must be %s here (got %r)" % (" or ".join(types), s.get("type")))
        ep = s.get("entry_point")
        if not isinstance(ep, str) or ep not in files:
            errors.append("server.entry_point %r is not a file in the bundle" % ep)
        elif not ep.endswith(".py"):
            warnings.append("python entry_point does not end in .py")
        mc = s.get("mcp_config")
        if isinstance(mc, dict):
            check_mcp_config(mc, uc, files, ep if isinstance(ep, str) else "", errors, uv)
            if s.get("type") == "python" and not uv:
                for where, command, args in start_commands(mc):
                    check_python_start(where, command, args, files, errors)
        else:
            errors.append("server.mcp_config must be an object")
    for key, opt in uc.items():
        where = "user_config.%s" % key
        if not re.match(r"^[a-z][a-z0-9_]*$", key):
            errors.append("%s: key should be lower_snake_case" % where)
        if not isinstance(opt, dict):
            errors.append("%s must be an object" % where)
            continue
        for k in sorted(set(opt) - UC_KEYS):
            errors.append("%s: unknown key %r" % (where, k))
        for k in ("type", "title", "description"):
            if not isinstance(opt.get(k), str):
                errors.append("%s.%s is required (string)" % (where, k))
        if opt.get("type") not in UC_TYPES:
            errors.append("%s.type %r not allowed" % (where, opt.get("type")))
        if opt.get("sensitive") and opt.get("type") != "string":
            errors.append("%s: sensitive applies to string fields only" % where)
        if ("min" in opt or "max" in opt) and opt.get("type") != "number":
            errors.append("%s: min/max apply to number fields only" % where)
        if "multiple" in opt and opt.get("type") not in ("directory", "file"):
            errors.append("%s: multiple applies to directory/file only" % where)
        for k in ("required", "sensitive", "multiple"):
            if k in opt and not isinstance(opt[k], bool):
                errors.append("%s.%s must be true or false" % (where, k))
        if "default" in opt and isinstance(opt["default"], str) and "${" in opt["default"]:
            warnings.append("%s.default holds ${...}: the host replaces system dirs before user_config, "
                            "so a nested token can reach the server literally" % where)
    want_uc = dict((k, v) for k, v in USER_CONFIG.items() if not (uv and k in UV_SKIP_CONFIG))
    for key in sorted(set(uc) - set(want_uc)):
        errors.append("user_config.%s is not a tye-mcp setting" % key)
    for key, (typ, sens, req, _env) in sorted(want_uc.items()):
        opt = uc.get(key)
        if not isinstance(opt, dict):
            errors.append("user_config.%s is missing" % key)
            continue
        if opt.get("type") != typ:
            errors.append("user_config.%s.type must be %s" % (key, typ))
        if bool(opt.get("sensitive")) != sens:
            errors.append("user_config.%s.sensitive must be %s" % (key, "true" if sens else "absent or false"))
        if bool(opt.get("required")) != req:
            errors.append("user_config.%s.required must be %s" % (key, "true" if req else "false"))
    tools = m.get("tools")
    if tools is not None:
        if not isinstance(tools, list):
            errors.append("tools must be a list")
        else:
            for i, t in enumerate(tools):
                if not isinstance(t, dict) or not isinstance(t.get("name"), str):
                    errors.append("tools[%d].name is required" % i)
                    continue
                for k in sorted(set(t) - {"name", "description"}):
                    errors.append("tools[%d]: unknown key %r (the schema allows name and description)" % (i, k))
    c = m.get("compatibility")
    if c is not None:
        if not isinstance(c, dict):
            errors.append("compatibility must be an object")
        else:
            for k in sorted(set(c) - COMPAT_KEYS):
                errors.append("compatibility: unknown key %r" % k)
            for p in c.get("platforms", []):
                if p not in PLATFORMS:
                    errors.append("compatibility.platforms: %r not allowed" % p)
            rt = c.get("runtimes", {})
            for k in sorted(set(rt) - {"python", "node"}):
                errors.append("compatibility.runtimes: unknown key %r" % k)
    check_icons(m, files, errors)


def check_icons(m, files, errors):
    if "icon" in m:
        ic = m["icon"]
        if not isinstance(ic, str) or "${" in ic or ic.startswith("/") or re.match(r"^[A-Za-z]:", ic):
            errors.append("icon must be a relative path")
        else:
            size = png_size(files.get(ic, b""))
            if size is None:
                errors.append("icon %r is missing or not a PNG" % ic)
            elif size[0] < 256 or size[1] < 256:
                errors.append("icon %r is %dx%d; at least 256x256 is needed (512x512 recommended)" % ((ic,) + size))
    icons = m.get("icons")
    if icons is None:
        return
    if not isinstance(icons, list) or not icons:
        errors.append("icons must be a non-empty list")
        return
    for i, it in enumerate(icons):
        where = "icons[%d]" % i
        if not isinstance(it, dict):
            errors.append("%s must be an object" % where)
            continue
        for k in sorted(set(it) - ICON_KEYS):
            errors.append("%s: unknown key %r" % (where, k))
        src, size = it.get("src"), it.get("size")
        real = png_size(files.get(src, b"")) if isinstance(src, str) else None
        if real is None:
            errors.append("%s.src %r is not a PNG in the bundle" % (where, src))
        if not isinstance(size, str) or not re.match(r"^\d+x\d+$", size):
            errors.append("%s.size must look like 512x512" % where)
        elif real is not None and size != "%dx%d" % real:
            errors.append("%s.size %s differs from the PNG header (%dx%d)" % ((where, size) + real))
        if "theme" in it and it["theme"] not in ("light", "dark"):
            errors.append("%s.theme must be light or dark" % where)


def check_mcp_config(mc, uc, files, entry_point, errors, uv=False):
    for k in sorted(set(mc) - MCP_KEYS):
        errors.append("unknown mcp_config key %r" % k)
    blocks = [("mcp_config", mc)]
    po = mc.get("platform_overrides") or {}
    if not isinstance(po, dict):
        errors.append("platform_overrides must be an object")
        po = {}
    if uv and po:
        errors.append("the uv bundle has no platform_overrides (uv starts the server on every system)")
    for plat, o in po.items():
        if plat not in PLATFORMS:
            errors.append("platform_overrides: unknown platform %r" % plat)
        if not isinstance(o, dict):
            errors.append("platform_overrides.%s must be an object" % plat)
            continue
        for k in sorted(set(o) - OVERRIDE_KEYS):
            errors.append("platform_overrides.%s: unknown key %r" % (plat, k))
        blocks.append(("platform_overrides." + plat, o))
    if not isinstance(mc.get("command"), str) or not mc.get("command"):
        errors.append("mcp_config.command is required")
    for where, b in blocks:
        strings = []
        if "command" in b:
            if not isinstance(b["command"], str):
                errors.append("%s.command must be a string" % where)
            else:
                strings.append(b["command"])
        if "args" in b:
            if not isinstance(b["args"], list) or not all(isinstance(x, str) for x in b["args"]):
                errors.append("%s.args must be a list of strings" % where)
            else:
                strings.extend(b["args"])
                if not any(x.endswith("/" + entry_point) or x.endswith(entry_point.split("/")[-1])
                           or x.endswith(".sh") for x in b["args"]):
                    errors.append("%s.args do not name the entry point or the launcher" % where)
                for x in b["args"]:
                    if x.startswith("${__dirname}/"):
                        rel = x[len("${__dirname}/"):]
                        if rel not in files:
                            errors.append("%s.args names %r, which is not in the bundle" % (where, rel))
                if uv and b["args"] != ["run", "--directory", "${__dirname}", entry_point]:
                    errors.append("%s.args must be run --directory ${__dirname} %s (the uv example form)"
                                  % (where, entry_point))
        if "env" in b:
            if not isinstance(b["env"], dict) or not all(isinstance(v, str) for v in b["env"].values()):
                errors.append("%s.env must map names to strings" % where)
            else:
                strings.extend(b["env"].values())
                check_env(where, b["env"], errors)
        for sv in strings:
            for tok in TOKEN_RE.findall(sv):
                if tok in ("__dirname", "pathSeparator", "/"):
                    continue
                if tok.startswith("user_config."):
                    if tok[len("user_config."):] not in uc:
                        errors.append("%s references %r, which user_config does not define" % (where, tok))
                    continue
                errors.append("%s: token ${%s} is not allowed in mcp_config (mcpb validate rule)" % (where, tok))
    for where, b in blocks:
        for x in b.get("args", []) or []:
            if "user_config.api_key" in x:
                errors.append("%s: the API key must never be passed as a command-line argument" % where)
    env = mc.get("env") if isinstance(mc.get("env"), dict) else {}
    for name, want in sorted(PINNED_ENV.items()):
        if env.get(name) != want:
            errors.append("mcp_config.env.%s must be %r" % (name, want))
    for key, (_t, _s, _r, var) in sorted(USER_CONFIG.items()):
        if key in uc and env.get(var) != "${user_config.%s}" % key:
            errors.append("mcp_config.env.%s must be ${user_config.%s}" % (var, key))


def start_commands(mc):
    """(where, command, args) of the base mcp_config and of each platform override as the host merges
    them (an override's command if it is set, its args if present), for the overrides that are objects
    and give a string command and a list of string args."""
    out = []
    base_cmd, base_args = mc.get("command"), mc.get("args")
    po = mc.get("platform_overrides") if isinstance(mc.get("platform_overrides"), dict) else {}
    for where, o in [("mcp_config", {})] + [("platform_overrides." + p, po[p]) for p in sorted(po)]:
        if not isinstance(o, dict):
            continue
        command = o.get("command") or base_cmd
        args = o["args"] if o.get("args") is not None else base_args
        if isinstance(command, str) and isinstance(args, list) and all(isinstance(x, str) for x in args):
            out.append((where, command, list(args)))
    return out


def python_compile_problem(data):
    """None when data compiles as Python with every warning as an error, else the reason."""
    import warnings
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError:
        return "not ASCII"
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        try:
            compile(text, "<launcher>", "exec", dont_inherit=True)
        except (SyntaxError, ValueError, Warning) as e:
            return "%s: %s" % (type(e).__name__, e)
    return None


def check_python_start(where, command, args, files, errors):
    """The start command of a python server must work as written AND with the command replaced by the
    host's own Python and the args kept (device check DC-2; see the module docstring)."""
    if not args:
        errors.append("%s: no args; the script must be the last argument" % where)
        return
    opts, script = args[:-1], args[-1]
    for o in opts:
        if PY_SELECTOR_RE.match(o):
            errors.append("%s: %r selects a Python for the py launcher; python itself refuses it (\"Unknown option\"), "
                          "and Claude Desktop ran its own python.exe with the manifest args (device check DC-2)"
                          % (where, o))
        elif o not in PY_OPTIONS:
            errors.append("%s: option %r before the script is not one of %s; each option must be valid for python "
                          "itself (device check DC-2)" % (where, o, ", ".join(sorted(PY_OPTIONS))))
    rel = script[len("${__dirname}/"):] if script.startswith("${__dirname}/") else None
    if rel is None or rel not in files:
        errors.append("%s: the last argument must be ${__dirname}/<a file in the bundle> (got %r)" % (where, script))
        return
    if rel.endswith(".py"):
        if command not in PY_COMMANDS:
            errors.append("%s: a .py script needs a Python command (%s), not %r"
                          % (where, ", ".join(sorted(PY_COMMANDS)), command))
    elif rel.endswith(".sh"):
        if command != SH_COMMAND:
            errors.append("%s: a .sh script needs the command %s, not %r" % (where, SH_COMMAND, command))
        if opts:
            errors.append("%s: a .sh script takes no option before it (sh refuses %s)" % (where, " ".join(opts)))
        data = files[rel]
        problem = python_compile_problem(data)
        if problem:
            errors.append("%s: %s does not run as Python (%s); a host that replaces the command with its own "
                          "Python would fail (device check DC-2)" % (where, rel, problem))
        elif POLYGLOT_LINE not in data.decode("ascii").split("\n"):
            errors.append("%s: %s does not hold the line %s of the sh+Python launcher" % (where, rel, POLYGLOT_LINE))
    else:
        errors.append("%s: the script %r is neither .py nor .sh" % (where, rel))


def check_env(where, env, errors):
    """The S14 rule for env values: only "", one whole ${user_config.x} token, or a plain constant; never a
    literal key, and the key only through TYE_API_KEY."""
    for name, v in env.items():
        if not re.match(r"^[A-Z][A-Z0-9_]*$", name):
            errors.append("%s.env: %r is not an upper-case variable name" % (where, name))
        if "user_config.api_key" in v and name != "TYE_API_KEY":
            errors.append("the API key may only go to env TYE_API_KEY")
        if KEY_LITERAL_RE.search(v.encode("ascii", "replace")) or "gx_" in v:
            errors.append("%s.env.%s holds something that looks like an API key" % (where, name))
        if "${" in v and not WHOLE_TOKEN_RE.match(v):
            errors.append("%s.env.%s must be one whole ${user_config.x} token, not %r" % (where, name, v))
    if "TYE_API_KEY" in env and env["TYE_API_KEY"] != "${user_config.api_key}":
        errors.append("%s.env.TYE_API_KEY must be ${user_config.api_key}" % where)


def scan_file(arc, data, errors):
    if SENSITIVE_NAME_RE.search(arc):
        errors.append("%s: file name is on the must-not-pack list" % arc)
    if arc.endswith(".png"):
        if png_size(data) is None:
            errors.append("%s: not a PNG" % arc)
        return
    if any(b > 127 for b in data):
        errors.append("%s: not ASCII" % arc)
    if b"\r" in data:
        errors.append("%s: CR byte (text files use LF line ends)" % arc)
    if MAIL_DOMAIN in data.lower():
        errors.append("%s: contains a private mail domain" % arc)
    if KEY_LITERAL_RE.search(data) or FAKE_MARKER in data:
        errors.append("%s: contains something that looks like an API key" % arc)
    if arc.endswith(".json"):
        try:
            json.loads(data.decode("ascii"))
        except ValueError as e:
            errors.append("%s: invalid JSON (%s)" % (arc, e))


def check_release(files, errors):
    """--release: no placeholder of the draft tree may be left in the bundle."""
    man = files.get("manifest.json", b"").decode("ascii", "replace")
    for hit in sorted(set(RELEASE_MANIFEST_RE.findall(man))):
        errors.append("manifest.json: placeholder %r is left (release mode)" % hit)
    for arc, data in sorted(files.items()):
        if arc == "manifest.json" or arc.endswith(".png"):
            continue
        text = data.decode("ascii", "replace")
        for hit in sorted(set(RELEASE_TEXT_RE.findall(text))):
            errors.append("%s: placeholder %r is left (release mode)" % (arc, hit))
        if arc == "CHANGELOG.md":
            for line in text.splitlines():
                if line.startswith("## ") and "YYYY-" in line:
                    errors.append("CHANGELOG.md: undated entry %r (release mode)" % line)
    if LICENSE_PLACEHOLDER in files.get("LICENSE", b""):
        errors.append("LICENSE: still the placeholder line (release mode)")


def check_tree(manifest, files, trial, errors, warnings, release=False, uv=False):
    for arc, data in files.items():
        scan_file(arc, data, errors)
        if arc.startswith("/") or ".." in arc.split("/") or "\\" in arc or not arc.isascii():
            errors.append("%s: unsafe archive name" % arc)
    check_manifest(manifest, files, errors, warnings, uv=uv)
    ep = (manifest.get("server") or {}).get("entry_point") if isinstance(manifest, dict) else None
    ep = ep if isinstance(ep, str) else ("src/tye_mcp/tye_mcp_server.py" if uv else "server/tye_mcp_server.py")
    server = files.get(ep, b"")
    src = server.decode("ascii", "replace")
    names = TOOL_NAME_RE.findall(src)
    mnames = [t.get("name") for t in manifest.get("tools") or []]
    if names != mnames:
        errors.append("manifest tools %r differ from the server's tool names %r" % (mnames, names))
    sv = SERVER_VERSION_RE.findall(src)
    if not sv:
        errors.append("SERVER_VERSION not found in the server file")
    elif sv[0] != manifest.get("version"):
        msg = "manifest version %s != server SERVER_VERSION %s" % (manifest.get("version"), sv[0])
        (warnings if trial else errors).append(msg)
    if len(server) > SERVER_MAX:
        errors.append("%s is %d bytes; the budget is %d bytes (240 KiB)" % (ep, len(server), SERVER_MAX))
    elif len(server) > SERVER_WARN:
        warnings.append("%s is %d bytes, over the %d-byte warning line" % (ep, len(server), SERVER_WARN))
    guide = ep.rsplit("/", 1)[0] + "/guide/overview.md"
    if guide not in files:
        errors.append("guide files must sit in %s next to the server (guide_dir())" % guide.rsplit("/", 1)[0])
    if uv:
        check_uv_pyproject(files.get(UV_PYPROJECT_ARC), errors)
        for arc in files:
            if arc.startswith(("server/lib/", "server/venv/", ".venv/")):
                errors.append("%s: the uv bundle carries no lib or venv folder" % arc)
    if release:
        check_release(files, errors)


def check_uv_pyproject(data, errors):
    if data is None:
        errors.append("pyproject.toml is missing from the uv bundle")
        return
    text = data.decode("ascii", "replace")
    if re.search(r"^\s*\[build-system\]", text, re.M):
        errors.append("pyproject.toml of the uv bundle must have no [build-system] table")
    if not re.search(r"^\[tool\.uv\]\s*\npackage = false\s*$", text, re.M):
        errors.append("pyproject.toml of the uv bundle must set [tool.uv] package = false")
    if 'requires-python = ">=3.10"' not in text:
        errors.append('pyproject.toml of the uv bundle must say requires-python = ">=3.10"')
    if not re.search(r"^dependencies = \[\]\s*$", text, re.M):
        errors.append("pyproject.toml of the uv bundle must have dependencies = []")


def _read(src, rel):
    with open(os.path.join(src, *rel.split("/")), "rb") as f:
        return f.read()


def collect(src, manifest_path, launcher_path):
    files = {}
    with open(manifest_path, "rb") as f:
        files["manifest.json"] = f.read()
    for rel, arc in PACKAGE_FILES:
        files[arc] = _read(src, rel)
    with open(launcher_path, "rb") as f:
        files[LAUNCHER_ARC] = f.read()
    return files


def collect_uv(src, manifest_path, pyproject_path):
    files = {}
    with open(manifest_path, "rb") as f:
        files["manifest.json"] = f.read()
    for rel, arc in UV_PACKAGE_FILES:
        files[arc] = _read(src, rel)
    with open(pyproject_path, "rb") as f:
        files[UV_PYPROJECT_ARC] = f.read()
    return files


def missing_inputs(src, uv=False):
    return [rel for rel, _ in (UV_PACKAGE_FILES if uv else PACKAGE_FILES)
            if not os.path.isfile(os.path.join(src, *rel.split("/")))]


def without_runtimes(data):
    """The manifest bytes with compatibility.runtimes removed (key order and 2-space layout kept)."""
    m = json.loads(data.decode("ascii"))
    (m.get("compatibility") or {}).pop("runtimes", None)
    return (json.dumps(m, indent=2, ensure_ascii=True) + "\n").encode("ascii")


def guide_date(server_bytes):
    m = GUIDE_VERSION_RE.search(server_bytes.decode("ascii", "replace"))
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), 0, 0, 0)


def parse_date(text):
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", text or "")
    if not m:
        raise ValueError("expected YYYY-MM-DD, got %r" % text)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), 0, 0, 0)


def zip_bytes(files, fixed_time=FIXED_TIME, first="manifest.json"):
    order = ([first] if first in files else []) + sorted(k for k in files if k != first)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for arc in order:
            zi = zipfile.ZipInfo(arc, date_time=fixed_time)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.create_system = 3
            mode = 0o100755 if arc.endswith(".sh") else 0o100644
            zi.external_attr = mode << 16
            z.writestr(zi, files[arc], compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return buf.getvalue()


def write_zip(files, out, fixed_time=FIXED_TIME):
    data = zip_bytes(files, fixed_time)
    tmp = out + ".part"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, out)
    return data


def reread(out, expected):
    """Open the written bundle again and compare every entry with what was meant to be packed."""
    errors = []
    with zipfile.ZipFile(out) as z:
        bad = z.testzip()
        if bad:
            errors.append("CRC error in %s" % bad)
        names = z.namelist()
        if names[0] != "manifest.json":
            errors.append("manifest.json is not the first entry")
        if sorted(names) != sorted(expected) or len(names) != len(set(names)):
            errors.append("bundle entries differ from the allowlist")
        for n in names:
            if z.read(n) != expected.get(n):
                errors.append("%s: bytes differ after re-reading" % n)
            info = z.getinfo(n)
            if info.is_dir() or (info.external_attr >> 16) & 0o170000 == 0o120000:
                errors.append("%s: directory or symlink entry" % n)
    return errors


def main(argv=None):
    here = os.path.dirname(os.path.abspath(__file__))
    pkg = os.path.dirname(here)
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=pkg)
    ap.add_argument("--manifest", default=None)
    ap.add_argument("--launcher", default=None)
    ap.add_argument("--pyproject", default=None)
    ap.add_argument("--out", default=None)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--noruntime", action="store_true")
    g.add_argument("--uv", action="store_true")
    ap.add_argument("--release", action="store_true")
    ap.add_argument("--fixed-time", default=None)
    ap.add_argument("--no-sidecar", action="store_true")
    ap.add_argument("--trial", action="store_true")
    a = ap.parse_args(argv)
    src = os.path.abspath(a.src)
    manifest_path = a.manifest or os.path.join(src, *(DEFAULT_UV_MANIFEST if a.uv else DEFAULT_MANIFEST).split("/"))
    launcher_path = a.launcher or os.path.join(src, "launchers", "run_posix.sh")
    pyproject_path = a.pyproject or os.path.join(src, *DEFAULT_UV_PYPROJECT.split("/"))
    missing = missing_inputs(src, a.uv)
    for p in ([manifest_path] + ([pyproject_path] if a.uv else [launcher_path])):
        if not os.path.isfile(p):
            missing.append(p)
    if missing:
        for p in missing:
            print("FAIL input file missing: %s" % p)
        print("RESULT FAIL (%d inputs missing); nothing written" % len(missing))
        return 1
    files = collect_uv(src, manifest_path, pyproject_path) if a.uv else collect(src, manifest_path, launcher_path)
    errors, warnings = [], []
    try:
        manifest = json.loads(files["manifest.json"].decode("ascii"))
    except ValueError as e:
        print("FAIL manifest.json: %s" % e)
        return 1
    if a.noruntime:
        files["manifest.json"] = without_runtimes(files["manifest.json"])
        manifest = json.loads(files["manifest.json"].decode("ascii"))
    suffix = "-noruntime" if a.noruntime else ("-uv-TRIAL" if a.uv else "")
    out = a.out
    if out is None:
        out = os.path.join(os.path.dirname(src), "dist", "tye-mcp-%s%s.mcpb" % (manifest.get("version", "0"), suffix))
    out = os.path.abspath(out)
    if a.trial:
        d, base = os.path.split(out)
        if not base.startswith("TRIAL_DO_NOT_INSTALL_"):
            base = "TRIAL_DO_NOT_INSTALL_" + base
        if base.endswith(".mcpb"):
            base = base[:-5] + ".zip"
        out = os.path.join(d, base)
    try:
        if a.fixed_time:
            fixed = parse_date(a.fixed_time)
        else:
            ep = "src/tye_mcp/tye_mcp_server.py" if a.uv else "server/tye_mcp_server.py"
            fixed = guide_date(files.get(ep, b"")) or FIXED_TIME
    except ValueError as e:
        print("FAIL --fixed-time: %s" % e)
        return 1
    check_tree(manifest, files, a.trial, errors, warnings, release=a.release, uv=a.uv)
    for w in warnings:
        print("WARN %s" % w)
    if errors:
        for e in errors:
            print("FAIL %s" % e)
        print("RESULT FAIL (%d errors); nothing written" % len(errors))
        return 1
    os.makedirs(os.path.dirname(out), exist_ok=True)
    data = write_zip(files, out, fixed)
    errors = reread(out, files)
    sha = hashlib.sha256(data).hexdigest()
    if not a.no_sidecar:
        with open(out + ".sha256", "w", encoding="ascii", newline="\n") as f:
            f.write("%s  %s\n" % (sha, os.path.basename(out)))
    unpacked = sum(len(v) for v in files.values())
    print("bundle %s" % out)
    print("entries %d, unpacked %d bytes, packed %d bytes, sha256 %s" % (len(files), unpacked, len(data), sha))
    for arc in ["manifest.json"] + sorted(k for k in files if k != "manifest.json"):
        print("  %-42s %7d  %s" % (arc, len(files[arc]), hashlib.sha256(files[arc]).hexdigest()[:16]))
    for e in errors:
        print("FAIL %s" % e)
    print("RESULT %s" % ("FAIL" if errors else "PASS"))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
