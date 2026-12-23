# Claude Desktop (config by hand): tye-mcp 0.2.0

Snippet: `claude_desktop_config.json`. Checked against https://modelcontextprotocol.io/docs/develop/connect-local-servers on 2026-12-08.

Status: untested.

The snippet runs tye-mcp with uvx from the PyPI project https://pypi.org/project/tye-mcp/.
GooveXCo publishes that project from this repository. Without uv, see "Without uv" below.

The easiest route for Claude Desktop is the extension file tye-mcp-0.2.0.mcpb from the release page: open it and enter the key in the extension settings. Use this snippet only when the extension does not work for you.

## Where it goes

- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`
- Linux: `~/.config/Claude/claude_desktop_config.json`

Merge the `tye` entry into the `mcpServers` part of the existing file.

## Command

This app may not see your shell PATH when it starts from a menu, the Dock or Finder.
Replace ABSOLUTE_PATH_TO_UVX with the output of `which uvx` (macOS, Linux) or `where.exe uvx` (Windows).
The snippet runs `uvx tye-mcp@0.2.0`, the version this snippet was made for.

## The API key

The snippet names a key file, never the key itself.
Create the file `~/.tye/api_key` yourself in a text editor and paste the key into it.

1. Windows: use Notepad and choose Save as type: All files, so no .txt is added.
2. macOS and Linux: use nano in Terminal, then run `chmod 600 ~/.tye/api_key`.

tye-mcp expands `~` itself on every system.
The AI app never needs to see the key; do not paste it into the chat.

## Without uv

Download `src/tye_mcp/tye_mcp_server.py` and the folder `src/tye_mcp/guide` from the release, and keep them side by side.
Then use this command and these arguments instead of uvx:

- macOS and Linux: command `/full/path/to/python3`, arguments `-I` and `/full/path/tye_mcp_server.py`.
- Windows: command `py`, arguments `-I` and `C:\full\path\tye_mcp_server.py`.

Find the full path of Python with `which python3` (macOS, Linux).

Needs Python 3.10 or newer. Tested with Python 3.12.
