# Python for tye-mcp

Needs Python 3.10 or newer. Tested with Python 3.12; docs/compatibility.md shows what has been
tested. Other versions are untested until a test run records them in
[compatibility.md](compatibility.md).

tye-mcp uses only the Python standard library. You install no packages.

## Windows

There are two ways to get Python from python.org.

- **Python install manager.** It gives the commands `py`, `python` and `python3`. The Claude Code
  plugin and the Gemini CLI extension need `python3`, so they work only with the install manager.
  The Python docs say that its `python3` command is meant to catch accidental use of the POSIX
  command and "is not meant to be widely used or recommended". The plugin and the extension still
  need it; the manual routes with `py` avoid it.
- **Traditional python.org installer.** It gives the `py` launcher. On the first page, tick "Add
  python.exe to PATH". Claude Desktop looks for python.exe before it installs a Python extension.
  With this installer, `python3` opens a Microsoft Store stub. See
  [troubleshooting/windows.md](troubleshooting/windows.md). The Python docs mark this installer as
  deprecated since Python 3.14; it is not made for Python 3.16 and later.

On Windows, the Claude Desktop extension starts the server with `py -I`. Both ways give `py`.
Claude Desktop may instead run the python.exe that it found, with the same arguments. The extension is
made to start both ways. A device check on Windows 11 on 2026-12-20 saw Claude Desktop run its
python.exe, and the server started. That was a test build of 0.2.0 with the same Windows start (see
[compatibility.md](compatibility.md)). The start with `py` is not tested in Claude Desktop yet. A
Python from the Microsoft Store is not tested with the extension either.

Download page: https://www.python.org/downloads/

## macOS

- **Homebrew:** `brew install python@3.12`. Homebrew Python finds the trusted certificates by itself.
- **python.org installer:** after the install, open the Python folder under Applications and run
  Install Certificates.command. Without this step, secure connections fail.
- Do not use /usr/bin/python3. It can be Python 3.9, which is too old. It can also open a dialog that
  asks you to install developer tools.

The Claude Desktop extension finds Homebrew Python first. It does so also when Claude Desktop runs its
own Python to start it. To choose another Python, use the setting "Python to use".

## Linux

Use the package manager of your distribution. Ubuntu 22.04 and newer have Python 3.10 or newer.

Debian or Ubuntu (Terminal):

```
sudo apt install python3 ca-certificates
```

Fedora (Terminal):

```
sudo dnf install python3 ca-certificates
```

## Find the full path of Python

Apps started from the Start menu, the Dock or Finder may not see the PATH of your terminal. In their
config, use the full path of Python. The printed path is the value for "command" in a config file.

Windows (PowerShell):

```
py -3 -c "import sys; print(sys.executable)"
```

macOS or Linux (Terminal):

```
python3 -c "import sys; print(sys.executable)"
```

In a JSON config on Windows, write each backslash twice, or use forward slashes.

## Why -I

The source form, the Claude Desktop extension, the Claude Code plugin and the Gemini CLI extension
run the tye-mcp server with `python -I`. `uvx tye-mcp` and the `tye-mcp` command from pip do not use
`-I`. The `-I` flag starts Python in isolated mode. Python then ignores the PYTHON* environment
variables, your user site-packages folder and the current folder. Code that is installed into that
Python itself still loads, so use a Python that you trust.

One start is not isolated. On macOS and Linux, Claude Desktop may start the launcher of the extension
(run_posix.sh) with its own Python and without `-I`. That first start reads the PYTHON* variables (for
example PYTHONHOME and PYTHONPATH) and your user site-packages folder, with its .pth files and
usercustomize. Code there runs before the launcher starts itself again with `-I`. The launcher then
starts the server with `-I`. This is not tested on a Mac or in Claude Desktop.

## uv and uvx

tye-mcp is on PyPI: https://pypi.org/project/tye-mcp/. GooveXCo publishes that project from this
repository.

Many configs use `uvx tye-mcp@0.2.0`. uvx comes with uv, a Python tool from Astral
(https://docs.astral.sh/uv/). uvx downloads tye-mcp from PyPI and runs it. Installing uv is your
choice. Without uv, use the source form of each install page.
