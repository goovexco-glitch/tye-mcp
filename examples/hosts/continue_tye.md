# Continue: tye-mcp 0.2.0

Snippet: `continue_tye.yaml`. Checked against https://docs.continue.dev/customize/deep-dives/mcp on 2026-12-08.

Status: untested.

The snippet runs tye-mcp with uvx from the PyPI project https://pypi.org/project/tye-mcp/.
GooveXCo publishes that project from this repository. Without uv, see "Without uv" below.

Store the key as the Continue secret TYE_API_KEY. The block reads it with ${{ secrets.TYE_API_KEY }}.

## Where it goes

- All systems: `.continue/mcpServers/tye.yaml` in your project folder

Save the block as its own file in that folder.

## Command

This app may not see your shell PATH when it starts from a menu, the Dock or Finder.
Replace ABSOLUTE_PATH_TO_UVX with the output of `which uvx` (macOS, Linux) or `where.exe uvx` (Windows).
The snippet runs `uvx tye-mcp@0.2.0`, the version this snippet was made for.

## The API key

The key goes into the Continue secret store, not into the file.
The AI app never needs to see the key; do not paste it into the chat.

## Without uv

Download `src/tye_mcp/tye_mcp_server.py` and the folder `src/tye_mcp/guide` from the release, and keep them side by side.
Then use this command and these arguments instead of uvx:

- macOS and Linux: command `/full/path/to/python3`, arguments `-I` and `/full/path/tye_mcp_server.py`.
- Windows: command `py`, arguments `-3`, `-I` and `C:\full\path\tye_mcp_server.py`.

Find the full path of Python with `which python3` (macOS, Linux).

Needs Python 3.10 or newer. Tested with Python 3.12.
