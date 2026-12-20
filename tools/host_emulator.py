"""Predict the command, args and env that Claude Desktop builds from an MCPB manifest, and start the
server that way for a protocol check (initialize and tools/list only).

This is a Python port of getMcpConfigForManifest, hasRequiredConfigMissing and replaceVariables
as described from the public mcpb library source (src/shared/config.ts on
github.com/modelcontextprotocol/mcpb, branch main, read 2026-12-03). It is NOT Claude Desktop's
own code; Claude Desktop is assumed to use this library. Standard library only.

Semantics reproduced:
  - platform_overrides[platform] is applied first: command if truthy, args if present (an empty
    list still replaces), env shallow-merged with override keys winning.
  - If a user_config entry marked required has no user value (None or "" or an empty list, or a
    list holding None/""), the result is None: the host does not start the server.
  - Variables, in this order: __dirname, pathSeparator, "/", the system dirs (HOME, DESKTOP,
    DOCUMENTS, DOWNLOADS), then user_config.<key> for manifest defaults overlaid by user values.
  - One substitution pass in that order. A default such as "${HOME}/x" is inserted after HOME was
    already processed, so the nested ${HOME} stays literal.
  - An optional key with no value and no default has no variable, so "${user_config.key}" stays
    literally in the string.
  - In a list, an item that is exactly "${user_config.key}" expands to the value (a list expands
    into several items); a missing or empty-string value keeps the literal item.

Two host behaviours for a server of type "python" (host_python):
  - as written (host_python None): the command of the manifest runs, as the library describes;
  - replaced (host_python set): the command is replaced by host_python, the Python that the host
    found, and the args are kept. This is not in the library source. It is what Claude Desktop did in
    device check DC-2 (2026-12-19, Windows 11, the current Claude Desktop): its log named its own
    python.exe as the command, and python.exe got the manifest args "-3 -I <server>" and stopped with
    "Unknown option: -3". The exact rule of the app (which commands, which platforms, how it picks the
    Python) is not public; this mode replaces the command on every platform. A uv server is never
    replaced here. That a real host runs the mcp_config of a uv server as written (its command, args
    and env, TYE_HOST=mcpb included) is assumed, not verified: MANIFEST.md of the public mcpb
    repository says that for uv "mcp_config is optional (host manages execution)", so a host may use
    a command and env of its own. No uv bundle has been started by a real host.

Platforms: win32, darwin and linux (resolve() uses the path separator of the chosen platform).
local_argv() turns a resolved command into one this computer can run (/bin/sh falls back to the sh
on PATH, for example Git Bash on Windows). handshake() starts it and sends only initialize,
notifications/initialized and tools/list; it never calls a tool.

Command line (run with -I):
  py -3 -I tools/host_emulator.py --manifest <manifest.json> --ext <extension folder>
      [--platform win32|darwin|linux] [--set key=value ...] [--home <folder>]
      [--host-python <python>] [--run [--env NAME=VALUE ...] [--guard <guarded_server.py>]]
  Without --run it prints the resolved config (secret values masked). With --run it also starts
  the server and prints the server name, version and tool names. --host-python resolves the
  replaced behaviour: the command becomes that Python, the args stay.
"""

import copy
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time

_EXACT_ITEM_RE = re.compile(r"^\$\{(user_config\.[^}]+)\}$")


def _js_string(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def has_required_config_missing(manifest, user_config):
    options = manifest.get("user_config") or {}
    values = user_config or {}
    for key, opt in options.items():
        if not opt.get("required"):
            continue
        v = values.get(key)
        if isinstance(v, list):
            if len(v) == 0 or any(x is None or x == "" for x in v):
                return True
        elif v is None or v == "":
            return True
    return False


def replace_variables(value, variables):
    if isinstance(value, str):
        result = value
        for key, replacement in variables.items():
            token = "${" + key + "}"
            if token in result:
                if isinstance(replacement, list):
                    continue            # the library warns and leaves the token
                result = result.replace(token, replacement)
        return result
    if isinstance(value, list):
        out = []
        for item in value:
            m = _EXACT_ITEM_RE.match(item) if isinstance(item, str) else None
            if m:
                rep = variables.get(m.group(1))
                truthy = (isinstance(rep, list)) or (isinstance(rep, str) and rep != "")
                if truthy:
                    if isinstance(rep, list):
                        out.extend(rep)
                    else:
                        out.append(rep)
                else:
                    out.append(item)
            else:
                out.append(replace_variables(item, variables))
        return out
    if isinstance(value, dict):
        return dict((k, replace_variables(v, variables)) for k, v in value.items())
    return value


def get_mcp_config(manifest, extension_path, user_config, platform, path_separator, system_dirs,
                   host_python=None):
    """Return {"command", "args", "env"} as the host would spawn it, or None. With host_python, a server
    of type python gets that command and keeps its args (the replaced behaviour of device check DC-2)."""
    base = (manifest.get("server") or {}).get("mcp_config")
    if not base:
        return None
    result = copy.deepcopy(base)
    overrides = result.pop("platform_overrides", None) or {}
    if platform in overrides:
        o = overrides[platform] or {}
        if o.get("command"):
            result["command"] = o["command"]
        if o.get("args") is not None:
            result["args"] = list(o["args"])
        if o.get("env") is not None:
            env = dict(result.get("env") or {})
            env.update(o["env"])
            result["env"] = env
    if host_python and (manifest.get("server") or {}).get("type") == "python":
        result["command"] = host_python
    if has_required_config_missing(manifest, user_config):
        return None
    variables = {"__dirname": extension_path, "pathSeparator": path_separator, "/": path_separator}
    variables.update(system_dirs or {})
    merged = {}
    for key, opt in (manifest.get("user_config") or {}).items():
        if "default" in opt and opt["default"] is not None:
            merged[key] = opt["default"]
    for key, v in (user_config or {}).items():
        merged[key] = v
    for key, v in merged.items():
        if v is None:
            continue
        name = "user_config." + key
        if isinstance(v, list):
            variables[name] = [_js_string(x) for x in v]
        else:
            variables[name] = _js_string(v)
    result = replace_variables(result, variables)
    result.setdefault("args", [])
    result.setdefault("env", {})
    return result


def masked(config, secret_keys=("TYE_API_KEY",)):
    """A copy safe to print: values of secret env keys are replaced by their length."""
    if config is None:
        return None
    c = copy.deepcopy(config)
    for k in secret_keys:
        if k in c.get("env", {}):
            v = c["env"][k]
            c["env"][k] = "<%d chars, %s>" % (len(v), "placeholder" if v.startswith("${") else "value")
    return c


SEPARATORS = {"win32": "\\", "darwin": "/", "linux": "/"}


def this_platform():
    if sys.platform == "win32":
        return "win32"
    return "darwin" if sys.platform == "darwin" else "linux"


def system_dirs(home, platform):
    sep = SEPARATORS[platform]
    return {"HOME": home, "DESKTOP": home + sep + "Desktop", "DOCUMENTS": home + sep + "Documents",
            "DOWNLOADS": home + sep + "Downloads"}


def resolve(manifest, extension_path, user_config, platform, home=None, dirs=None, host_python=None):
    """get_mcp_config for win32, darwin or linux, with that platform's path separator. host_python
    selects the replaced behaviour (see the module docstring)."""
    if platform not in SEPARATORS:
        raise ValueError("platform must be win32, darwin or linux (got %r)" % platform)
    if dirs is None:
        home = home or ("C:\\Users\\user" if platform == "win32" else "/home/user")
        dirs = system_dirs(home, platform)
    return get_mcp_config(manifest, extension_path, user_config, platform, SEPARATORS[platform], dirs,
                          host_python=host_python)


def local_argv(cfg, which=shutil.which):
    """The resolved command as a command line for this computer. Raises LookupError when the
    command does not exist here (for example py on Linux, or no sh on Windows)."""
    cmd = cfg["command"]
    exe = None
    if os.path.isabs(cmd) and os.path.isfile(cmd):
        exe = cmd
    else:
        exe = which(cmd)
        if exe is None and cmd.startswith("/"):
            exe = which(cmd.rsplit("/", 1)[-1])
    if exe is None:
        raise LookupError("%s is not available on this computer" % cmd)
    return [exe] + list(cfg.get("args") or [])


def insert_guard(argv, guard):
    """argv with a guard script placed in front of the server script (python routes only)."""
    for i, a in enumerate(argv):
        if a.replace("\\", "/").endswith("/tye_mcp_server.py"):
            return argv[:i] + [guard] + argv[i:]
    raise ValueError("argv names no tye_mcp_server.py (a launcher route needs a python3 stub instead)")


def handshake(argv, env, timeout=30, cwd=None):
    """Start the server and send initialize, notifications/initialized and tools/list only, then
    close stdin. Returns {"init": result, "tools": [names], "returncode", "stderr", "stdout"}."""
    proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env=env, cwd=cwd)
    lines = queue.Queue()
    err = []

    def pump_out():
        for line in iter(proc.stdout.readline, b""):
            lines.put(line)
        lines.put(None)

    def pump_err():
        for chunk in iter(proc.stderr.readline, b""):
            err.append(chunk)
    threads = [threading.Thread(target=pump_out, daemon=True), threading.Thread(target=pump_err, daemon=True)]
    for th in threads:
        th.start()
    out = []
    deadline = time.monotonic() + timeout

    def send(obj):
        proc.stdin.write(json.dumps(obj).encode("utf-8") + b"\n")
        proc.stdin.flush()

    def wait(rid):
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError("no answer to request %d" % rid)
            try:
                line = lines.get(timeout=left)
            except queue.Empty:
                raise TimeoutError("no answer to request %d" % rid)
            if line is None:
                raise EOFError("the server closed stdout before answering request %d" % rid)
            out.append(line)
            msg = json.loads(line.decode("utf-8"))
            if isinstance(msg, dict) and msg.get("id") == rid:
                return msg
    result = {"init": None, "tools": None}
    try:
        send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
              "params": {"protocolVersion": "2025-11-25", "capabilities": {},
                         "clientInfo": {"name": "tye-host-emulator", "version": "1"}}})
        result["init"] = wait(1).get("result")
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        send({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        result["tools"] = [t.get("name") for t in (wait(2).get("result") or {}).get("tools", [])]
    finally:
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(5)
        for th in threads:
            th.join(3)
        while True:
            try:
                line = lines.get_nowait()
            except queue.Empty:
                break
            if line is not None:
                out.append(line)
    result.update(returncode=proc.returncode, stderr=b"".join(err), stdout=b"".join(out))
    return result


def _pairs(items):
    out = {}
    for it in items or []:
        if "=" not in it:
            raise SystemExit("expected NAME=VALUE, got %r" % it)
        k, v = it.split("=", 1)
        out[k] = v
    return out


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description="Resolve (and optionally start) the server as Claude Desktop would.")
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--ext", required=True, help="the unpacked extension folder (the ${__dirname} value)")
    ap.add_argument("--platform", default=this_platform(), choices=sorted(SEPARATORS))
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="a user_config value")
    ap.add_argument("--home", default=None)
    ap.add_argument("--host-python", default=None, metavar="PYTHON",
                    help="the replaced behaviour: the host runs this Python with the manifest args")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--env", action="append", default=[], metavar="NAME=VALUE")
    ap.add_argument("--guard", default=None)
    a = ap.parse_args(argv)
    with open(a.manifest, "rb") as f:
        manifest = json.loads(f.read().decode("utf-8"))
    # a folder of another platform (for example a POSIX path resolved on Windows) is taken as written
    ext = os.path.abspath(a.ext) if a.platform == this_platform() else a.ext
    cfg = resolve(manifest, ext, _pairs(a.set), a.platform, home=a.home, host_python=a.host_python)
    print(json.dumps(masked(cfg), indent=2))
    if cfg is None:
        print("the host would not start the server: a required setting is missing")
        return 1
    if not a.run:
        return 0
    args = local_argv(cfg)
    if a.guard:
        args = insert_guard(args, a.guard)
    env = dict(os.environ)
    env.update(cfg["env"])
    env.update(_pairs(a.env))
    r = handshake(args, env)
    info = (r["init"] or {}).get("serverInfo", {})
    print("server %s %s, tools: %s, exit code %s" % (info.get("name"), info.get("version"),
                                                      ", ".join(r["tools"] or []), r["returncode"]))
    return 0 if r["tools"] else 1


if __name__ == "__main__":
    sys.exit(main())
