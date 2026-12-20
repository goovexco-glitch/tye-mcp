# Troubleshooting on macOS

Start with the log line. A good start writes one line that begins with `tye-mcp 0.2.0 ready`. It
names the host, the output folder, the state folder, the proxy and the build budget. Your home folder
is written as `~`. Claude Desktop can start two copies, so its log can show two such lines.

## Where the logs are

- Claude Desktop: `~/Library/Logs/Claude`, the newest `mcp-server-tye*.log`.
- Claude Code: run `/mcp` and choose the server for its status.
- Cursor: the Output panel, then "MCP Logs".

## The server does not start

- **Apps from the Dock or Finder do not see your PATH.** Use full paths in the config. See
  [../python.md](../python.md).
- **Python is too old.** /usr/bin/python3 can be Python 3.9. tye-mcp needs 3.10 or newer.
- **The extension picks the wrong Python.** The extension tries Homebrew Python first, then
  python.org Python, then other places. To choose one, set "Python to use" in the extension
  settings. The file must be a Python 3.10 or newer that you can run. It must also have the trusted
  CA certificates when another Python here has them: a python.org Python gets them from Install
  Certificates.command (see "Certificates" below). Otherwise the extension uses the other Python, and
  the log says "TYE_PYTHON is not used". The log does not show the value of the setting. The next
  `tye-mcp:` line, with `using` and a path, names the Python that the extension starts (your home
  folder is written as `~`).
- **The extension log says that Python was not found or could not be read.** Claude Desktop looks for
  a Python itself before it starts the extension. Install Python 3.10 or newer from Homebrew or
  python.org. Then quit Claude Desktop and start it again. If it still fails, use the
  [manual setup](../install/claude-desktop.md#manual-setup-fallback) with the full path of Python.
- **"Fatal Python error" that names PYTHONHOME.** A PYTHONHOME variable points to another Python.
  Claude Desktop may start the launcher with its own Python, which reads that variable. Remove
  PYTHONHOME, then quit Claude Desktop and start it again.

## Certificates

Python from python.org has no list of trusted certificates until you add it. Then every build fails
with `[UNREACHABLE]` and a certificate message. The key was not sent.

1. Open the Python folder under Applications.
2. Run Install Certificates.command.
3. Try the build again.

Or use Homebrew Python, which needs no extra step.

If the message says that a connection is intercepted, see [../network.md](../network.md). On a home
or public network, do not add certificates. Use another network.

## Files and Folders privacy

`[OUTPUT_UNWRITABLE]` can mean that macOS did not allow the AI app to write to the folder. Nothing was
sent.

1. Open System Settings > Privacy & Security > Files and Folders.
2. Allow the AI app to use the Documents folder.
3. Or choose another folder, for example `~/tye-parts`.

## iCloud Drive

If iCloud syncs your Desktop and Documents folders, your STEP files are uploaded to iCloud too. To keep
them on your computer only, choose a folder outside them, for example `~/tye-parts`.

## Key file

The key file is `~/.tye/api_key`. Make it private:

```
chmod 600 ~/.tye/api_key
```

## Network homes and file locks

If your home folder is on a network share without file locks, tye-mcp keeps its limits in memory. The
log line then shows `limits: memory (file locks not supported)`.

## Ask for help

Run the server with `--diagnose` and post the output. See [../../SUPPORT.md](../../SUPPORT.md).
