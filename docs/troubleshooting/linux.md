# Troubleshooting on Linux

Start with the log line. A good start writes one line that begins with `tye-mcp 0.2.0 ready`. It
names the host, the output folder, the state folder, the proxy and the build budget. Your home folder
is written as `~`. An AI app can start two copies, so its log can show two such lines.

## Where the logs are

- Claude Code: run `/mcp` and choose the server for its status.
- Claude Desktop for Linux is a beta. Its log folder is not documented here yet.
- Other apps: see the page of the app in [../install/other-hosts.md](../install/other-hosts.md).

## The server does not start

- **Python is too old or missing.** Install Python 3.10 or newer with your package manager. See
  [../python.md](../python.md).
- **The app does not see your PATH.** Apps started from a desktop menu may not see the PATH of your
  terminal. Use full paths in the config.
- **Claude Desktop says that Python is missing, but `python3` works.** Claude Desktop may look for a
  command named `python`. On Debian or Ubuntu, `sudo apt install python-is-python3` adds it.
- **The extension picks the wrong Python.** The Claude Desktop extension tries `python3` on PATH
  first, then /usr/bin/python3 and other places. To choose one, set "Python to use" in the extension
  settings. The file must be a Python 3.10 or newer that you can run. It must also have the trusted
  CA certificates when another Python here has them. Otherwise the extension uses the other Python,
  and the log says "TYE_PYTHON is not used". The log does not show the value of the setting. The
  next `tye-mcp:` line, with `using` and a path, names the Python that the extension starts (your
  home folder is written as `~`).
- **"Fatal Python error" that names PYTHONHOME.** A PYTHONHOME variable points to another Python.
  Claude Desktop may start the launcher with its own Python, which reads that variable. Remove
  PYTHONHOME, then start the app again.

## Certificates

If every build fails with `[UNREACHABLE]` and a certificate message, the list of trusted certificates
may be missing or old. The key was not sent.

Debian or Ubuntu:

```
sudo apt install ca-certificates
```

Fedora:

```
sudo dnf install ca-certificates
```

If the message says that a connection is intercepted, see [../network.md](../network.md). On a home
or public network, do not add certificates. Use another network.

## Output folder

Without TYE_OUTPUT_DIR, tye-mcp uses tye-parts in the Documents folder of your desktop. It reads the
name from `~/.config/user-dirs.dirs`, so a German desktop gives `~/Dokumente/tye-parts`. Without that
file, it uses `~/Documents/tye-parts`, or `~/tye-parts`.

## Flatpak and Snap

An AI app from Flatpak or Snap may keep a private state folder. Then tye-mcp says so in the log line
and in `--diagnose`. Its limits are not shared with other AI apps. To share them, set TYE_STATE_DIR to
the same absolute folder in every AI app.

In WSL, do not share one state folder with AI apps on Windows. Their file locks do not see each
other, so the limits would not be kept one at a time.

## Key file

The key file is `~/.tye/api_key`. Make it private:

```
chmod 600 ~/.tye/api_key
```

tye-mcp is meant to warn when other users can read the key file. This warning has not been tested on
a Linux file system yet; see [../compatibility.md](../compatibility.md).

## Network homes and file locks

On NFS or SMB without file locks, tye-mcp keeps its limits in memory. The log line then shows
`limits: memory (file locks not supported)`. Set TYE_STATE_DIR to a local folder to share the limits.

## Ask for help

Run the server with `--diagnose` and post the output. See [../../SUPPORT.md](../../SUPPORT.md).
