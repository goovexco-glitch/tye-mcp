# Install tye-mcp in Claude Desktop

Checked against https://claude.com/docs/connectors/building/mcpb.md on 2026-12-08.

Status: tested. Only the extension on Windows 11 is tested, in a device check on 2026-12-20. That
check used a test build of 0.2.0 with the same server file and Windows start as this release.
macOS, Linux and the manual setup are untested. See [../compatibility.md](../compatibility.md).

The easiest way is the extension file `tye-mcp-0.2.0.mcpb`. An .mcpb file is an MCP Bundle: one file
with the server, the guide and three sample recipes. You type the key into the extension settings, so
you need no key file.

## Before you start

- Install Python 3.10 or newer. See [../python.md](../python.md).
- Windows: use the python.org installer and tick "Add python.exe to PATH". Claude Desktop looks for
  python.exe before it installs a Python extension. The extension starts the server with the `py`
  launcher, or Claude Desktop runs that python.exe instead. The extension is made for both ways. The
  Python docs mark this installer as deprecated since Python 3.14.
- macOS: Homebrew Python or python.org Python. With python.org Python, also run Install
  Certificates.command in its folder under Applications.
- Linux: Claude Desktop for Linux is a beta. Whether extensions work there is not known.

## Install the extension

1. Download `tye-mcp-0.2.0.mcpb` from https://github.com/goovexco-glitch/tye-mcp/releases.
2. Optional: check the download with [../VERIFY.md](../VERIFY.md).
3. Install the file in one of three ways:
   - double-click the file;
   - drag the file into the Claude Desktop window;
   - in Settings > Extensions, open Advanced settings and click Install Extension.
4. Claude Desktop should show a preview with "tye CAD (local)" and 4 tools. It may say that the
   extension is not signed: 0.2.0 is not signed. Click Install.
5. Paste your key into the field "ty\e API key". The field hides the key. Claude Desktop keeps it the
   way it keeps other sensitive settings.
6. Save the settings. Check that "tye CAD (local)" shows as enabled. A new install can show as
   Disabled (seen on 2026-12-20). Then turn its switch on: the server starts without a restart of
   Claude Desktop.

To restart the server without quitting Claude Desktop, turn the switch of tye CAD (local) off and on
again. In the device check on Windows 11 this started the server again. Saving changed settings also
restarted it by itself. If the log shows no new ready line, quit Claude Desktop and start it again.

To change the key, clear the field "ty\e API key", paste the new key and Save. The Save restarts the
server, so the log shows a new ready line with a time after the Save (see
[Check the log](#check-the-log)). If no new ready line appears, the edit was not saved. Clear the
field, paste the key again and Save. The field shows one dot per character. That shows an empty field
or a cut-off paste, but it cannot show which key the field holds.

The settings are in Settings > Extensions. On newer versions, open Settings > Desktop app, then click
Manage next to Extensions. Choose tye CAD (local), then Configure.

## Optional settings

| Setting | What it does |
|---|---|
| Folder for STEP files | Where built STEP files are saved. Empty means Documents/tye-parts. If OneDrive or iCloud syncs your Documents folder, choose a folder outside it (see below). |
| HTTPS proxy (optional) | Empty means a direct connection. See [../network.md](../network.md). |
| Extra CA certificates (optional) | Only for a managed work network. See [../network.md](../network.md). |
| Python to use (optional, macOS and Linux) | Empty means automatic. A Python set here is used only if it is 3.10 or newer and has the trusted CA certificates, or if no other Python found has them. Not used on Windows. |

### Is Documents in OneDrive or iCloud?

Windows can move the Documents folder into OneDrive (Known Folder Move), and macOS can keep it in
iCloud Drive. Then the default output folder is synced too, and every STEP file is uploaded. To tell:

- The ready line in the log (next section) names the output folder. On Windows it starts with
  `output ~\OneDrive` (or `~\OneDrive - ` and the name of an organisation) when Documents is in
  OneDrive. Your home folder is written as `~`.
- Windows: in File Explorer, right-click Documents, choose Properties and open the Location tab. A
  path in OneDrive means that Documents is moved there.
- macOS: Documents is in iCloud Drive when the iCloud Drive option "Desktop & Documents Folders" is
  on (System Settings, your name, then iCloud).

To keep the files on your computer only, set "Folder for STEP files" to a folder outside OneDrive or
iCloud, for example `C:\tye-parts` on Windows or `~/tye-parts` on macOS. Save the settings: Claude
Desktop restarts the server by itself. Check that a new ready line names the new folder. If not,
turn the switch of tye CAD (local) off and on, or quit Claude Desktop and start it again.

## Check the log

A good start writes one line that begins with `tye-mcp 0.2.0 ready` and contains `host mcpb`.
Claude Desktop can start two copies, so the log can show two such lines.
`key: missing` means that the key was not saved. `Unknown option: -3` means that an older extension
file is still installed. See the next section.

Windows (PowerShell):

```
Get-ChildItem "$env:LOCALAPPDATA\Claude\logs\mcp-server-tye*.log" | Sort-Object LastWriteTime | Select-Object -Last 1 | Select-String "ready"
```

An older Claude Desktop that is not the app-package build writes its logs to `%APPDATA%\Claude\logs`.

macOS (Terminal):

```
grep "ready" ~/Library/Logs/Claude/mcp-server-tye*.log | tail -n 1
```

Linux: the log folder of the beta is not documented here yet.

## Upgrade from an older version

tye-mcp 0.1.x has another author name in its extension file. So Claude Desktop keeps it as a separate
extension, and installing 0.2.0 does not replace it. Two copies of the same tools would clash. If you
set up tye-mcp 0.1.x by hand, delete its `tye` entry from the config file first.

1. Open Settings > Extensions. Choose tye CAD (local) with version 0.1.x, then Uninstall. If 0.2.0 is
   already installed, tye CAD (local) shows twice. Remove the one with version 0.1.x.
2. Install `tye-mcp-0.2.0.mcpb` as described above, and paste your key again.

If the log still shows `Unknown option: -3`, an older extension file is still in use, also when the
version number is the same. Uninstall every tye CAD (local) entry. Quit Claude Desktop completely and
start it again. Then install `tye-mcp-0.2.0.mcpb` and paste your key again. Check that tye CAD (local)
shows only once.

## Manual setup (fallback)

Use this only if the extension does not install. Do not use it together with the extension.

The entry runs tye-mcp with uvx from the PyPI project https://pypi.org/project/tye-mcp/ (see
[../python.md](../python.md#uv-and-uvx)). Without uv, use the source form at the end of this section.

1. Create the key file. The steps are in
   [other-hosts.md](other-hosts.md#create-the-key-file).
2. Find the full path of uvx: the output of `where.exe uvx` (Windows) or `which uvx` (macOS, Linux).
3. In Claude Desktop, open Settings > Developer > Edit Config. This opens the folder with
   `claude_desktop_config.json`.
4. MERGE the `tye` entry into the file. Do not paste a second `{...}` object after the first. If the
   file already has `"mcpServers"`, add the `"tye"` entry inside it, with a comma before it.
5. Replace ABSOLUTE_PATH_TO_UVX with the path from step 2. In JSON, write each backslash twice.
6. Quit Claude Desktop completely and start it again. On Windows, right-click the Claude icon in the
   system tray and choose Quit. On macOS, choose Claude > Quit.

Where the config file is:

- Windows: `%APPDATA%\Claude\claude_desktop_config.json`
- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Linux: `~/.config/Claude/claude_desktop_config.json`

The app-package build of Claude Desktop on Windows can use another folder. Use the file that Edit
Config opens.

The entry with uvx (also in `examples/hosts/claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "tye": {
      "command": "ABSOLUTE_PATH_TO_UVX",
      "args": ["tye-mcp@0.2.0"],
      "env": {"TYE_API_KEY_FILE": "~/.tye/api_key"}
    }
  }
}
```

The source form, without uv: download `tye_mcp-0.2.0.tar.gz` from the release page, check it
([../VERIFY.md](../VERIFY.md)) and unpack it. Keep the `guide` folder next to `tye_mcp_server.py`.
In step 2, find the full path of Python instead ([../python.md](../python.md)). In step 4, use the
entry below. In step 5, replace FULL_PATH_TO_PYTHON with that path, and FULL_PATH_TO with the full
path of the unpacked folder:

```json
{
  "mcpServers": {
    "tye": {
      "command": "FULL_PATH_TO_PYTHON",
      "args": ["-I", "FULL_PATH_TO/src/tye_mcp/tye_mcp_server.py"],
      "env": {"TYE_API_KEY_FILE": "~/.tye/api_key"}
    }
  }
}
```

## Organisations and signatures

An organisation admin can install an extension for the whole organisation. Some organisations allow
only signed extensions. tye-mcp 0.2.0 is not signed yet. [../VERIFY.md](../VERIFY.md) says how to
check a download without a signature.

## Remove

Open the extension settings, choose tye CAD (local), then Uninstall. To delete the data too, see
[../DATA.md](../DATA.md).
