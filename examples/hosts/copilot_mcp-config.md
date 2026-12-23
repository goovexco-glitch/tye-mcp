# GitHub Copilot CLI: tye-mcp 0.2.0

Snippet: `copilot_mcp-config.json`. Checked against https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-mcp-servers on 2026-12-08.

Status: untested.

The snippet runs tye-mcp with uvx from the PyPI project https://pypi.org/project/tye-mcp/.
GooveXCo publishes that project from this repository. Without uv, see "Without uv" below.

The entry sets "type": "local" and "tools": ["*"], as every example of the Copilot CLI documentation does. "*" turns on all four tye tools.

## Where it goes

- All systems: `~/.copilot/mcp-config.json`

Merge the `tye` entry into the `mcpServers` part of the existing file.

## Command

The snippet runs `uvx tye-mcp@0.2.0` with uvx from your PATH.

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

- macOS and Linux: command `python3`, arguments `-I` and `/full/path/tye_mcp_server.py`.
- Windows: command `py`, arguments `-3`, `-I` and `C:\full\path\tye_mcp_server.py`.

Needs Python 3.10 or newer. Tested with Python 3.12.
