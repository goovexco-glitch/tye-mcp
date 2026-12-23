# Install tye-mcp in Claude Code

Checked against https://code.claude.com/docs/en/plugins/install and
https://code.claude.com/docs/en/mcp on 2026-12-08.

Status: untested. See [../compatibility.md](../compatibility.md).

There are two routes. The plugin route is shorter. The manual route works with any Python setup.
Claude Code on the web and claude.ai chat are not supported. They cannot start tye-mcp on your
computer. Cowork is not supported either: it does not run the server of the plugin, and tye-mcp is
not tested in Cowork.

## Windows first

The plugin starts the server with `python3`. On Windows this works only with the Python install
manager. With the traditional python.org installer, `python3` opens a Microsoft Store stub instead.
The stub prints "Python was not found" and the server does not start.

- If you use the Python install manager, use the plugin route.
- If you use the python.org installer, use the manual route with `py -3 -I`.

See [../python.md](../python.md) and [../troubleshooting/windows.md](../troubleshooting/windows.md).

## Plugin route

1. In Claude Code, run `/plugin marketplace add goovexco-glitch/tye-mcp`.
2. Run `/plugin install tye-mcp@tye`.
3. Run `/plugin configure tye-mcp@tye`. Enter your key when Claude Code asks for it. Claude Code keeps
   it in your system's secure credential store.
4. Restart Claude Code.
5. Run `/mcp`. Expected: the tye server of the tye-mcp plugin shows as connected.

Never use a command-line option for the key. A shell keeps a history of command lines.

The plugin gives a build 120 seconds and Claude Code waits up to 150 seconds. The plugin also adds the
commands `/tye-mcp:design-part`, `/tye-mcp:list-builds` and `/tye-mcp:setup`.

To update, refresh the marketplace with `/plugin marketplace update tye`. Then update tye-mcp in the
`/plugin` menu. Claude Code does not update plugins from other marketplaces by itself.

To remove the plugin, run `/plugin uninstall tye-mcp@tye`.

## Manual route

1. Create the key file. The steps are in [other-hosts.md](other-hosts.md#create-the-key-file).
2. Run the command for your system in a terminal.
3. Start a new Claude Code session and run `/mcp`. Expected: the server `tye` shows as connected.

With uv (Windows PowerShell, macOS or Linux). uvx runs tye-mcp from the PyPI project
https://pypi.org/project/tye-mcp/ (see [../python.md](../python.md#uv-and-uvx)):

```
claude mcp add --env TYE_API_KEY_FILE=~/.tye/api_key --env TYE_BUILD_TIMEOUT_S=120 --transport stdio --scope user tye -- uvx tye-mcp@0.2.0
```

Without uv, use one of the two source commands below. For them, download `tye_mcp-0.2.0.tar.gz` from
the release page, check it ([../VERIFY.md](../VERIFY.md)) and unpack it. Keep the `guide` folder next
to `tye_mcp_server.py`.

Windows (PowerShell). Move the unpacked folder `tye_mcp-0.2.0` to `C:\tye-mcp` first:

```
claude mcp add --env TYE_API_KEY_FILE=~/.tye/api_key --env TYE_BUILD_TIMEOUT_S=120 --transport stdio --scope user tye -- py -3 -I C:\tye-mcp\src\tye_mcp\tye_mcp_server.py
```

macOS or Linux (Terminal). Move the unpacked folder `tye_mcp-0.2.0` to `~/tye-mcp` first:

```
claude mcp add --env TYE_API_KEY_FILE=~/.tye/api_key --env TYE_BUILD_TIMEOUT_S=120 --transport stdio --scope user tye -- python3 -I ~/tye-mcp/src/tye_mcp/tye_mcp_server.py
```

The option `--scope user` must come right before the server name `tye`. If an `--env` option comes
there, Claude Code reads the name as another variable and refuses the command.

Claude Code waits for a tool call only as long as MCP_TOOL_TIMEOUT allows (in milliseconds). Set
MCP_TOOL_TIMEOUT=150000 before you start `claude`. Or leave out `--env TYE_BUILD_TIMEOUT_S=120` to keep
the 55-second build budget.

To remove the manual entry, run `claude mcp remove tye --scope user`.

## If it does not work

- `/mcp` shows the server as failed: run the server command by hand with `--version`. It prints
  `tye-mcp 0.2.0`.
- "Python was not found" on Windows: see the Windows notes in this page.
- `[NO_KEY]`: run `/plugin configure tye-mcp@tye` and restart Claude Code. For the manual route, check
  the key file path.
- Other codes: [../errors.md](../errors.md).
