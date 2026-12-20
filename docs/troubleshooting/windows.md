# Troubleshooting on Windows

Start with the log line. A good start writes one line that begins with `tye-mcp 0.2.0 ready`. It
names the host, the output folder, the state folder, the proxy and the build budget. Your home folder
is written as `~`. Claude Desktop can start two copies, so its log can show two such lines.

## Where the logs are

- Claude Desktop: `%LOCALAPPDATA%\Claude\logs`, the newest `mcp-server-tye*.log`. An older Claude
  Desktop that is not the app-package build uses `%APPDATA%\Claude\logs`.
  [../install/claude-desktop.md](../install/claude-desktop.md#check-the-log) has a line that prints the
  ready line.
- Claude Code: run `/mcp` and choose the server for its status.
- Cursor: the Output panel, then "MCP Logs".
- Other apps: see the page of the app in [../install/other-hosts.md](../install/other-hosts.md).

## The server does not start

- **"Python was not found" in Claude Code or Gemini CLI.** On a normal Windows 10 or 11, `python3`
  is a Microsoft Store stub in `%LOCALAPPDATA%\Microsoft\WindowsApps`. It prints "Python was not
  found" and stops. The Claude Code plugin and the Gemini CLI extension use `python3`. Fix it in
  one of two ways:
  1. Install Python with the Python install manager. It gives a real `python3`.
  2. Or use a manual route. For Claude Code, use `py -3 -I` as in
     [../install/claude-code.md](../install/claude-code.md). For Gemini CLI, see
     [../install/other-hosts.md](../install/other-hosts.md).

  Turning off the stub is not a fix by itself. The entries for python.exe and python3.exe are in
  Settings > Apps > Advanced app settings > App execution aliases. Turning them off removes the Store
  prompt, but it does not add `python3`. So the plugin still needs way 1 or way 2.
- **Claude Desktop says that Python is missing.** Run the python.org installer again. Choose Modify,
  tick "Add python.exe to PATH", and finish. Quit Claude Desktop from the system tray and start it
  again.
- **The app does not see your PATH.** Apps started from the Start menu may not see changes to PATH.
  Sign out of Windows and sign in again. Or use full paths in the config ([../python.md](../python.md)).
- **"can't open file ... [Errno 2]" in the extension log.** Quit Claude Desktop. Create the folders in
  that path, up to and including `Claude Extensions`. Then install the extension again.
- **`Unknown option: -3` in the extension log.** An older extension file is installed. Claude Desktop
  ran its own python.exe with the arguments of that file. Uninstall every tye CAD (local) entry, quit
  Claude Desktop from the system tray, start it again, then install the current file. See
  [../install/claude-desktop.md](../install/claude-desktop.md#upgrade-from-an-older-version).
- **`spawn py ENOENT` in the extension log.** Windows did not find the `py` launcher. Both python.org
  installers give `py`. Install Python, then quit Claude Desktop from the system tray and start it
  again.
- **"No suitable Python runtime found" in the extension log.** The `py` launcher did not find the
  Python that the PY_PYTHON variable or a py.ini file asks for. Remove PY_PYTHON, or set it to 3. Or
  install Python 3.10 or newer.

## Certificates

`[UNREACHABLE]` with a certificate message means that Windows does not trust the certificate of this
connection. The key was not sent.

1. Run Windows Update, then try again.
2. On a managed work network, see [../network.md](../network.md).
3. On a home or public network, do not add certificates. Use another network.

## Reading a log in PowerShell

The logs are UTF-8 files. In Windows PowerShell 5.1, add `-Encoding UTF8` when you read one with
Get-Content. Without it, a folder name that is not in English prints as wrong letters. For example,
the ready line of the newest tye-mcp log of Claude Desktop:

```
Get-ChildItem "$env:LOCALAPPDATA\Claude\logs\mcp-server-tye*.log" | Sort-Object LastWriteTime | Select-Object -Last 1 | Get-Content -Encoding UTF8 | Select-String "ready"
```

## OneDrive and Known Folder Move

The default output folder is tye-parts in your Documents folder. If OneDrive backs up Documents
(Known Folder Move), your STEP files and the list are uploaded to OneDrive too.

To tell: the ready line names the output folder. It starts with `output ~\OneDrive` (or
`~\OneDrive - ` and the name of an organisation) when Documents is in OneDrive. Or, in File Explorer,
right-click Documents, choose Properties and open the Location tab: a path in OneDrive means that
Documents is moved there.

To keep the files on your computer only, choose a folder outside OneDrive, for example
`C:\tye-parts`. In the Claude Desktop extension, set "Folder for STEP files" and save. The Save
restarts the server by itself. Check that a new ready line names the new folder. If not, turn the
switch of tye CAD (local) off and on, or quit Claude Desktop from the system tray and start it again.
Other AI apps use
TYE_OUTPUT_DIR (see [../configuration.md](../configuration.md)).

## Controlled folder access and antivirus

`[OUTPUT_UNWRITABLE]` means that tye-mcp could not write to the output folder. Nothing was sent.
Controlled folder access can cause this. It is in Windows Security > Virus and threat protection >
Ransomware protection.

1. Allow Python in Controlled folder access.
2. Or choose another folder, for example `C:\tye-parts`.

Some antivirus programs block scripts in new folders. Allow Python there, or choose another folder.

## Long paths

If the error says that the folder path is too long, choose a shorter folder path. Or turn on long
paths in Windows (LongPathsEnabled).

## The app-package build of Claude Desktop and the state folder

Claude Desktop can run as an app package (MSIX). MSIX is the Windows app-package format. Windows can
then redirect what a tye-mcp started by Claude Desktop writes under AppData. So it may keep its
limits apart from a tye-mcp started by Claude Code or a terminal. They would not count each other's
builds and failures.

When tye-mcp runs inside the package, its log line names the folder like this:
`%LOCALAPPDATA%\Packages\<package family name>\LocalCache\Local\tye-mcp`, followed by
`(inside the Claude Desktop package: Windows may keep a copy here)`.

This is not tested inside the package. Claude Desktop may start tye-mcp outside its package. Then the
log line names the default folder, with no note.

To share the limits, set TYE_STATE_DIR to the same folder outside AppData in every AI app. For
example, use `%USERPROFILE%\.tye-mcp`. Do not pick a folder under AppData for this. The extension has
no setting for TYE_STATE_DIR.

Do not share one state folder between AI apps on Windows and AI apps in WSL. Their file locks do not
see each other, so the limits would not be kept one at a time.

## Key file

The key file is `%USERPROFILE%\.tye\api_key`. Files in your user folder are private to your account
by default. If tye-mcp says that the key file could not be read, check the name. Notepad may have
saved it as `api_key.txt`.

## Network folders and file locks

If the state folder is on a network drive without file locks, tye-mcp keeps its limits in memory. The
log line then shows `limits: memory (file locks not supported)`. Use a local state folder to share the
limits between AI apps.

## Ask for help

Run the server with `--diagnose` and post the output. See [../../SUPPORT.md](../../SUPPORT.md).
