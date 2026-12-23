# VS Code: tye-mcp 0.2.0

Snippet: `vscode_mcp.json`. Checked against https://code.visualstudio.com/docs/agents/reference/mcp-configuration on 2026-12-08.

Status: untested.

The snippet runs tye-mcp with uvx from the PyPI project https://pypi.org/project/tye-mcp/.
GooveXCo publishes that project from this repository. Without uv, see "Without uv" below.

VS Code asks for the key the first time the server starts and keeps it as a secret input. VS Code calls this file format the local harness format and marks it as deprecated.

## Where it goes

- Workspace: `.vscode/mcp.json` in your project folder
- User: the MCP: Open User Configuration command

Merge the `tye` entry into the `servers` part of the existing file.

## Command

This app may not see your shell PATH when it starts from a menu, the Dock or Finder.
Replace ABSOLUTE_PATH_TO_UVX with the output of `which uvx` (macOS, Linux) or `where.exe uvx` (Windows).
The snippet runs `uvx tye-mcp@0.2.0`, the version this snippet was made for.

## The API key

The key goes into the VS Code secret input `tye-key`, not into the file.
The AI app never needs to see the key; do not paste it into the chat.

## Without uv

Download `src/tye_mcp/tye_mcp_server.py` and the folder `src/tye_mcp/guide` from the release, and keep them side by side.
Then use this command and these arguments instead of uvx:

- macOS and Linux: command `/full/path/to/python3`, arguments `-I` and `/full/path/tye_mcp_server.py`.
- Windows: command `py`, arguments `-3`, `-I` and `C:\full\path\tye_mcp_server.py`.

Find the full path of Python with `which python3` (macOS, Linux).

Needs Python 3.10 or newer. Tested with Python 3.12.
