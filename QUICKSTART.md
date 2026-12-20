# tye-mcp 0.2.0 quick start

This page takes you from nothing to your first STEP file in about 5 minutes. STEP is a standard file
format for 3D CAD models. tye-mcp is an MCP server: a small program that your AI app starts to get
new tools. MCP means Model Context Protocol. The full manual is [README.md](README.md) with the
[docs](docs) folder.

## Step 0: Get an API key

1. Check your plan. The ty\e API needs a Pro or Max plan, or an organisation account with API
   access (Business, Science or Security).
2. To see the plans, open https://tylellm.com/#pricing. Prices are shown in Thai baht (THB).
3. In ty\e, open Settings > API and create a key. The key starts with gx_.
4. Keep the key private. The AI app never needs to see the key; do not paste it into the chat.

## Choose your AI app

- Route A: Claude Desktop, the chat app. You install one file. Start here if you are not sure.
- Route B: Claude Code, the coding tool.
- Other AI apps: see [docs/install/other-hosts.md](docs/install/other-hosts.md).

You can use both routes on one computer.

## Route A: Claude Desktop (about 3 minutes)

Claude Desktop runs on Windows and macOS, and as a beta on Linux. tye-mcp 0.2.0 has been tested in
Claude Desktop on Windows 11 only. macOS and Linux are not tested yet. See
[docs/compatibility.md](docs/compatibility.md).

Before you start, install Python 3.10 or newer ([docs/python.md](docs/python.md)). On Windows, use
the python.org installer and tick "Add python.exe to PATH". The Python docs mark this installer as
deprecated since Python 3.14.

1. Download `tye-mcp-0.2.0.mcpb` from https://github.com/goovexco-glitch/tye-mcp/releases.
2. Optional: check the download with [docs/VERIFY.md](docs/VERIFY.md).
3. Double-click the file. If nothing happens, drag the file into the Claude Desktop window.
4. Claude Desktop should show a preview with "tye CAD (local)" and 4 tools. It may say that the
   extension is not signed: 0.2.0 is not signed. Click Install.
5. Paste your key into the field "ty\e API key". The field hides the key.
6. Optional: choose a "Folder for STEP files". If OneDrive or iCloud syncs your Documents folder,
   choose a folder outside it.
7. Click Save. Check that "tye CAD (local)" shows as enabled. If it shows as Disabled, turn its
   switch on; the server starts without a restart.
8. Copy some other text. Then the key does not stay on the clipboard.

To change the settings later, open Settings > Extensions in Claude Desktop. On newer versions, open
Settings > Desktop app, then click Manage next to Extensions. Choose tye CAD (local), then Configure.

## Route B: Claude Code (about 3 minutes)

The Claude Code plugin is not tested yet. See [docs/compatibility.md](docs/compatibility.md).

Windows first: the plugin starts the server with `python3`. This needs the Python install
manager. With the traditional python.org installer, `python3` opens a Microsoft Store stub instead,
and the server does not start. In that case, use the manual route in
[docs/install/claude-code.md](docs/install/claude-code.md).

1. In Claude Code, run `/plugin marketplace add goovexco-glitch/tye-mcp`.
2. Run `/plugin install tye-mcp@tye`.
3. Run `/plugin configure tye-mcp@tye`. Enter your key when Claude Code asks for it.
4. Restart Claude Code.
5. Run `/mcp`. Expected: the tye server of the tye-mcp plugin shows as connected.

Never put the key on a command line. A shell keeps a history of command lines.

## Check it offline first (3 checks)

These checks use only the guide, the checker and the list on your computer. Nothing is sent to ty\e.

1. Start a new chat. Type: `Use the tye tools. Read the tye recipe guide, topic overview, and tell me its first heading.`
   Allow tye_recipe_guide. Expected answer: "Overview".
2. Type: `Check, but do not build, a recipe for a flat bracket plate 100 x 60 x 6 mm with four M8 clearance holes, each 10 mm in from both edges.`
   Allow tye_check_recipe. Expected: "Recipe OK" with 0 errors, or a short list of fixes. The AI app
   then fixes the recipe and checks it again.
3. Type: `List my tye builds.` Allow tye_list_builds. Expected: no builds yet, or the files you built
   before.

## The first build

1. Type: `Build that bracket as a STEP file named bracket_test.` Allow tye_build_step. This sends
   the recipe and your key to https://tylellm.com.
2. Expected: the result starts with `Saved bracket_test_` and names the folder of the file.
3. Open https://tylellm.com/app and go to the CAD workspace. Use Import STEP in the CAD workspace
   (File > Import STEP...) and pick the file. The part replaces the part that is open.
4. Check the part: 100 x 60 x 6 mm with 4 holes. Do not drag the file onto the window. That shows
   only a mesh and attaches the file to the chat.

If the build fails, do not retry more than twice. After 3 failed builds in a row, building pauses for
10 minutes or longer. Every error starts with a code in square brackets, for example `[RATE_LIMITED]`.
[docs/errors.md](docs/errors.md) explains each code.

## If something goes wrong

- The tools do not show in Claude Desktop: is "tye CAD (local)" enabled, with the key filled in?
  If it shows as Disabled, turn its switch on. If the tools still do not show, quit Claude Desktop
  completely and start it again.
- `[NO_KEY]`: no key is set. In Claude Desktop, open the extension settings (Route A). In Claude
  Code, run `/plugin configure tye-mcp@tye` and restart Claude Code.
- `[AUTH_EXPIRED]`: the key is wrong or was regenerated, or the account is not active. Enter the
  current key from ty\e Settings > API.
- `[ACCOUNT_NOT_ELIGIBLE]`: the key is real, but the account has no API access now. The same key
  works again once access is restored.
- `[UNREACHABLE]`: tye-mcp could not reach ty\e. The key was not sent. See
  [docs/network.md](docs/network.md).
- `[PAUSED_LOCAL]`, `[ADDRESS_BLOCKED]` or `[KEY_BLOCKED]`: wait until the time in the message. Do not
  retry before.
- More help: [docs/troubleshooting/windows.md](docs/troubleshooting/windows.md),
  [docs/troubleshooting/macos.md](docs/troubleshooting/macos.md) and
  [docs/troubleshooting/linux.md](docs/troubleshooting/linux.md).

## Remove tye-mcp and its data

1. Claude Desktop: open the extension settings (Route A), choose tye CAD (local), then Uninstall.
2. Claude Code: run `/plugin uninstall tye-mcp@tye`.
3. Optional: delete the folder with your STEP files. The default is tye-parts in your Documents
   folder.
4. Optional: delete the state folder. It holds only the counters and timestamps for the limits. After
   a refused key, it also holds a salted fingerprint of that key. The first build after 10 minutes
   removes it.

   Windows (PowerShell):

   ```
   Remove-Item -Recurse "$env:LOCALAPPDATA\tye-mcp"
   ```

   macOS (Terminal):

   ```
   rm -r ~/Library/Application\ Support/tye-mcp
   ```

   Linux (Terminal):

   ```
   rm -r ~/.local/state/tye-mcp
   ```

5. If you made a key file, delete it: `~/.tye/api_key`.
6. If someone else may have your key, open ty\e Settings > API and click Regenerate. The old key stops
   working at once.

More about data: [docs/DATA.md](docs/DATA.md).
