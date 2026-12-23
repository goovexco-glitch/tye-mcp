# Claude Code (manual route): tye-mcp 0.2.0

Snippet: `claude_code.txt`. Checked against https://code.claude.com/docs/en/mcp on 2026-12-08.

Status: untested.

The snippet runs tye-mcp with uvx from the PyPI project https://pypi.org/project/tye-mcp/.
GooveXCo publishes that project from this repository. Without uv, see "Without uv" below.

The plugin route is easier: /plugin marketplace add, then /plugin install tye-mcp@tye. Use this command when you do not want the plugin, or on Windows without the Python install manager.

## Where it goes

- All systems: run the command in a terminal; Claude Code writes `~/.claude.json`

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

macOS and Linux:

    claude mcp add --env TYE_API_KEY_FILE=~/.tye/api_key --env TYE_BUILD_TIMEOUT_S=120 --transport stdio --scope user tye -- python3 -I /full/path/tye_mcp_server.py

Windows:

    claude mcp add --env TYE_API_KEY_FILE=~/.tye/api_key --env TYE_BUILD_TIMEOUT_S=120 --transport stdio --scope user tye -- py -3 -I C:\full\path\tye_mcp_server.py

Needs Python 3.10 or newer. Tested with Python 3.12.
