#!/bin/sh
# tye-mcp launcher for macOS and Linux (Claude Desktop extension). One file in two languages, so that
# it starts whichever way the app runs it:
# - "/bin/sh run_posix.sh" (the command of the manifest as written): POSIX sh runs the part up to
#   "exit 1" and never reads further;
# - "<the Python the app found> run_posix.sh" (an app that replaces the command of a python server and
#   keeps the arguments): Python runs the part after the line "0 and 0 <<'0'", which makes the same
#   choice the same way. Only when no usual place has a Python 3.10+ does it differ: it then takes the
#   Python that runs it, if that is 3.10 or newer.
# For Python, the sh part is one string; for sh, the Python part is a here-document that is never run.
# So the sh part holds no backslash and no three double quotes in a row, and the Python part holds no
# line that is only 0.
# Apps started from the Dock or Finder do not see the shell PATH, so the usual install places are
# tried as well. On macOS /usr/bin/python3 is either Python 3.9 or a stub that can start an install
# dialog, so it is never used there. Homebrew comes first: python.org builds have no CA store until
# Install Certificates.command has run. Only the absolute PATH entries are searched: an empty or
# relative entry would take a python3 from the working folder of the app.
# Pass 1 takes the first Python 3.10 or newer with CA certificates, pass 2 the first Python 3.10 or
# newer. When TYE_PYTHON is a file but another Python is chosen, one line says so. One line names the
# Python that runs the server (the home folder as ~). The server runs in isolated mode (-I). Every
# message goes to stderr.
# The launcher never takes itself as a Python: TYE_PYTHON set to this file counts as not a Python.
# It exports _TYE_MCP_LAUNCHER, and a start that finds it set stops at once, so a copy of the
# launcher chosen as "Python to use" cannot start it again and again.
""":"
if [ -n "${_TYE_MCP_LAUNCHER-}" ]; then
    echo 'tye-mcp: the launcher was started again by itself, so it stops. "Python to use" (TYE_PYTHON) must name a Python, not a file of the extension.' >&2
    exit 1
fi
_TYE_MCP_LAUNCHER=1
export _TYE_MCP_LAUNCHER
case $0 in
    */*) d=${0%/*} ;;
    *) d=. ;;
esac
case $d in
    '') dir=/ ;;
    /*) dir=$(cd "$d" 2>/dev/null && pwd -P) ;;
    *) dir=$(cd "./$d" 2>/dev/null && pwd -P) ;;
esac
if [ -z "$dir" ]; then
    echo 'tye-mcp: the folder of the launcher cannot be read, so the server cannot start. Install the extension again.' >&2
    exit 1
fi
nl='
'
list=

add() {
    [ -n "$1" ] && list="$list$1$nl"
}

trim() {
    s=$1
    while :; do
        case $s in
            ' '* | '	'*) s=${s#?} ;;
            *' ' | *'	') s=${s%?} ;;
            *) break ;;
        esac
    done
}

# TYE_PYTHON: spaces and one pair of quotes are stripped. A value a host left unresolved counts as
# not set: ${user_config.*}, null, undefined, ${env:..}, ${input:..}, or one $NAME, ${NAME} or
# %NAME% when NAME is not set or is TYE_PYTHON itself. One such reference to a set NAME is expanded,
# except a reference to another TYE_ name, which stays as written: TYE_API_KEY and TYE_PROXY can hold
# secrets. The messages about TYE_PYTHON do not show its value.
trim "${TYE_PYTHON-}"
case $s in
    '"'*'"' | "'"*"'") s=${s#?}; s=${s%?}; trim "$s" ;;
esac
tp=$s
case $tp in
    null | undefined | '${user_config.'*'}' | '${env:'*'}' | '${input:'*'}') tp= ;;
esac
n=
case $tp in
    '${'*'}') n=${tp#??}; n=${n%?} ;;
    [$]*) n=${tp#?} ;;
    %?*%) n=${tp#?}; n=${n%?} ;;
esac
case $n in
    '' | [0-9]* | *[!A-Za-z0-9_]*) ;;
    TYE_PYTHON) tp= ;;
    TYE_*) ;;
    *) eval 'tp=${'"$n"'-}' ;;
esac
own=
if [ -n "$tp" ]; then
    if [ -f "$tp" ] && [ -x "$tp" ]; then
        own=$tp
        [ "$tp" -ef "$0" ] || add "$tp"
    else
        echo "tye-mcp: TYE_PYTHON is not an executable file; trying the usual places." >&2
    fi
fi

# python3 on PATH: the first executable file in an absolute entry, the same walk as the Python part
# (command -v would take an empty or relative entry, and a shell function of that name)
p=
IFS=:
set -f
for e in ${PATH-}; do
    case $e in
        /*) [ -z "$p" ] && [ -f "$e/python3" ] && [ -x "$e/python3" ] && p=$e/python3 ;;
    esac
done
set +f
unset IFS

case $(uname -s 2>/dev/null) in
    Darwin)
        add /opt/homebrew/bin/python3
        add /usr/local/bin/python3
        add /Library/Frameworks/Python.framework/Versions/3.14/bin/python3
        add /Library/Frameworks/Python.framework/Versions/3.13/bin/python3
        add /Library/Frameworks/Python.framework/Versions/3.12/bin/python3
        add /Library/Frameworks/Python.framework/Versions/3.11/bin/python3
        add /Library/Frameworks/Python.framework/Versions/3.10/bin/python3
        add /Library/Frameworks/Python.framework/Versions/Current/bin/python3
        add /opt/local/bin/python3
        if [ -n "${HOME-}" ]; then
            add "$HOME/.pyenv/shims/python3"
            add "$HOME/.local/bin/python3"
            add "$HOME/miniconda3/bin/python3"
            add "$HOME/anaconda3/bin/python3"
        fi
        add /opt/miniconda3/bin/python3
        [ "$p" = /usr/bin/python3 ] || add "$p"
        ;;
    *)
        add "$p"
        add /usr/bin/python3
        add /usr/local/bin/python3
        if [ -n "${HOME-}" ]; then
            add "$HOME/.local/bin/python3"
            add "$HOME/.pyenv/shims/python3"
        fi
        ;;
esac

h=${HOME-}
while :; do
    case $h in
        */) h=${h%/} ;;
        *) break ;;
    esac
done
ver='import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'
ca='import os, ssl, sys; p = ssl.get_default_verify_paths(); sys.exit(0 if sys.version_info >= (3, 10) and (p.cafile and os.path.isfile(p.cafile) or p.capath and os.path.isdir(p.capath)) else 1)'
set -f
IFS=$nl
for check in "$ca" "$ver"; do
    for py in $list; do
        if [ -f "$py" ] && [ -x "$py" ] && "$py" -I -c "$check" </dev/null >/dev/null 2>&1; then
            if [ -n "$own" ] && [ "$py" != "$own" ]; then
                echo "tye-mcp: TYE_PYTHON is not used: it is not a working Python 3.10+, or it has no CA certificates and another Python has them." >&2
            fi
            shown=$py
            if [ -n "$h" ]; then
                case $py in
                    "$h"/*) shown='~'${py#"$h"} ;;
                esac
            fi
            echo "tye-mcp: using $shown" >&2
            exec "$py" -I "$dir/tye_mcp_server.py"
        fi
    done
done
echo "tye-mcp: no Python 3.10+ was found. Install Python 3.12 or newer from https://www.python.org/downloads/ or your package manager, or set TYE_PYTHON to the full path of a Python 3.10+ executable, then restart the app." >&2
exit 1
":"""
0 and 0 <<'0'
# The Python part. It keeps to the syntax that Python 2.7 and every Python 3 read, so that any Python
# an app may pick can run it. It never reads stdin and never writes stdout.
import os
import sys

VER = "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
CA = ("import os, ssl, sys; p = ssl.get_default_verify_paths(); sys.exit(0 if sys.version_info >= (3, 10) "
      "and (p.cafile and os.path.isfile(p.cafile) or p.capath and os.path.isdir(p.capath)) else 1)")
BLANKS = " \t"
NAME_FIRST = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_"
NAME_CHARS = NAME_FIRST + "0123456789"
UNSET_PREFIXES = ("${user_config.", "${env:", "${input:")
DARWIN = [
    "/opt/homebrew/bin/python3",
    "/usr/local/bin/python3",
    "/Library/Frameworks/Python.framework/Versions/3.14/bin/python3",
    "/Library/Frameworks/Python.framework/Versions/3.13/bin/python3",
    "/Library/Frameworks/Python.framework/Versions/3.12/bin/python3",
    "/Library/Frameworks/Python.framework/Versions/3.11/bin/python3",
    "/Library/Frameworks/Python.framework/Versions/3.10/bin/python3",
    "/Library/Frameworks/Python.framework/Versions/Current/bin/python3",
    "/opt/local/bin/python3",
    "~/.pyenv/shims/python3",
    "~/.local/bin/python3",
    "~/miniconda3/bin/python3",
    "~/anaconda3/bin/python3",
    "/opt/miniconda3/bin/python3",
    "PATH",
]
OTHER = [
    "PATH",
    "/usr/bin/python3",
    "/usr/local/bin/python3",
    "~/.local/bin/python3",
    "~/.pyenv/shims/python3",
]
MARK = "_TYE_MCP_LAUNCHER"
AGAIN = ('the launcher was started again by itself, so it stops. "Python to use" (TYE_PYTHON) must name a Python, '
         'not a file of the extension.')
NOT_FOUND = ("no Python 3.10+ was found. Install Python 3.12 or newer from https://www.python.org/downloads/ or "
             "your package manager, or set TYE_PYTHON to the full path of a Python 3.10+ executable, then "
             "restart the app.")
NOT_A_FILE = "TYE_PYTHON is not an executable file; trying the usual places."
NOT_USED = ("TYE_PYTHON is not used: it is not a working Python 3.10+, or it has no CA certificates and another "
            "Python has them.")


def say(text):
    sys.stderr.write("tye-mcp: " + text + "\n")
    sys.stderr.flush()


def isolate():
    """Start this part again with -I when the app started it without (Python 3.4 and newer). Not on
    Windows, where exec starts a new process and the app would see this one end."""
    if os.name != "nt" and sys.version_info >= (3, 4) and not getattr(sys.flags, "isolated", 0):
        exe = sys.executable
        if exe and os.path.isfile(exe):
            try:
                os.execv(exe, [exe, "-I", os.path.abspath(__file__)])
            except OSError:
                pass


def executable(path):
    return bool(path) and os.path.isfile(path) and os.access(path, os.X_OK)


def same_file(a, b):
    """True when both name one file, links followed (test -ef in the sh part)."""
    try:
        return os.path.samefile(a, b)
    except (OSError, AttributeError):
        return False


def shown(path, env):
    """The path as the messages write it: the home folder as ~."""
    h = env.get("HOME", "")
    while h.endswith("/"):
        h = h[:-1]
    if h and path.startswith(h + "/"):
        return "~" + path[len(h):]
    return path


def tye_python(env):
    """TYE_PYTHON as the sh part reads it: the path, or "" when it is not set. A reference to another
    TYE_ name is not expanded (TYE_API_KEY and TYE_PROXY can hold secrets). The messages about
    TYE_PYTHON do not show its value."""
    s = env.get("TYE_PYTHON", "").strip(BLANKS)
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        s = s[1:-1].strip(BLANKS)
    tp = s
    if tp in ("null", "undefined") or (tp.startswith(UNSET_PREFIXES) and tp.endswith("}")):
        tp = ""
    name = ""
    if tp.startswith("${") and tp.endswith("}") and len(tp) >= 3:
        name = tp[2:-1]
    elif tp.startswith("$"):
        name = tp[1:]
    elif len(tp) >= 3 and tp.startswith("%") and tp.endswith("%"):
        name = tp[1:-1]
    if name and name[0] in NAME_FIRST and not [c for c in name if c not in NAME_CHARS]:
        if name == "TYE_PYTHON":
            tp = ""
        elif not name.startswith("TYE_"):
            tp = env.get(name, "")
    return tp


def quiet(argv, capture=False):
    """Run argv with stdin, stdout and stderr on the null device; returns (exit code, stdout bytes)."""
    import subprocess
    null = open(os.devnull, "r+b")
    try:
        p = subprocess.Popen(argv, stdin=null, stdout=subprocess.PIPE if capture else null, stderr=null)
        out = p.communicate()[0]
        return p.returncode, out or b""
    except OSError:
        return -1, b""
    finally:
        null.close()


def command_v(name, env):
    """The first executable file of that name in an absolute PATH entry: the walk of the sh part (an
    empty or a relative entry is skipped)."""
    for d in env.get("PATH", "").split(":"):
        if d.startswith("/") and executable(d + "/" + name):
            return d + "/" + name
    return ""


def candidates(env, system):
    """(the candidates in order, TYE_PYTHON when it is an executable file or else ""). TYE_PYTHON is
    not a candidate when it is this launcher."""
    found = []
    own = ""
    tp = tye_python(env)
    if tp:
        if executable(tp):
            own = tp
            if not same_file(tp, os.path.abspath(__file__)):
                found.append(tp)
        else:
            say(NOT_A_FILE)
    home = env.get("HOME", "")
    for c in (DARWIN if system == "Darwin" else OTHER):
        if c == "PATH":
            c = command_v("python3", env)
            if system == "Darwin" and c == "/usr/bin/python3":
                c = ""
        elif c.startswith("~/"):
            c = home + c[1:] if home else ""
        if c:
            found.append(c)
    return found, own


def start(py, server):
    sys.stderr.flush()
    try:
        os.execv(py, [py, "-I", server])
    except OSError as e:
        say("could not start %s (%s)." % (shown(py, os.environ), e.strerror))
        sys.exit(1)


def main():
    isolate()
    env = os.environ
    if env.get(MARK):
        say(AGAIN)
        sys.exit(1)
    env[MARK] = "1"
    here = os.path.realpath(os.path.dirname(os.path.abspath(__file__)))
    server = os.path.join(here, "tye_mcp_server.py")
    code, out = quiet(["uname", "-s"], capture=True)
    system = out.decode("ascii", "replace").rstrip("\n")
    found, own = candidates(env, system)
    for check in (CA, VER):
        for py in found:
            if executable(py) and quiet([py, "-I", "-c", check])[0] == 0:
                if own and py != own:
                    say(NOT_USED)
                say("using " + shown(py, env))
                start(py, server)
    # The one difference from the sh part: when no usual place has a Python 3.10+, the Python that runs
    # this part (the one the app chose) is used, if it is 3.10 or newer (never /usr/bin/python3 on macOS).
    me = sys.executable
    if executable(me) and not (system == "Darwin" and me == "/usr/bin/python3"):
        if quiet([me, "-I", "-c", VER])[0] == 0:
            if own and me != own:
                say(NOT_USED)
            say("no Python 3.10+ in the usual places; using %s, the Python that runs this launcher."
                % shown(me, env))
            start(me, server)
    say(NOT_FOUND)
    sys.exit(1)


if __name__ == "__main__":
    main()
0
