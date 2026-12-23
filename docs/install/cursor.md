# Install tye-mcp in Cursor

Checked against https://cursor.com/docs/context/mcp on 2026-12-08. That page now moves to
docs.grok.com.

Status: untested. See [../compatibility.md](../compatibility.md).

The entry on this page runs tye-mcp with uvx from the PyPI project https://pypi.org/project/tye-mcp/.
Without uv, use the [source form](#without-uv-source-form) at the end of this page.

## Before you start

1. Create the key file. The steps are in [other-hosts.md](other-hosts.md#create-the-key-file).
2. Install uv ([../python.md](../python.md#uv-and-uvx)), or use the source form at the end of this
   page.
3. For the uvx entry, find the full path of uvx. Cursor may not see the PATH of your terminal, so the
   config needs the full path.

Windows (PowerShell):

```
where.exe uvx
```

macOS or Linux (Terminal):

```
which uvx
```

## Add the server

1. Open `~/.cursor/mcp.json`. On Windows this is `%USERPROFILE%\.cursor\mcp.json`. Create the file if
   it does not exist.
2. Add the `tye` entry inside `"mcpServers"`. The entry is also in `examples/hosts/cursor_mcp.json`.
3. Replace ABSOLUTE_PATH_TO_UVX with the path from "Before you start". In JSON, write each backslash
   twice, or use forward slashes.
4. Save the file and restart Cursor.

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

## Approve the tools

Cursor asks you to approve each tool call by default. Read what the call does before you allow it.
Only tye_build_step uses the network. It sends the recipe and your key to https://tylellm.com.

<!-- One-click install links are added here after the PyPI release (tools/gen_files.py writes
     install-links.txt). Next to the link: "If the server does not start, open the config and
     replace uvx with its full path (which uvx or where uvx)." -->

## Time limit

Keep the build budget at its default of 55 seconds. Cursor may stop waiting for a tool call after
about 60 seconds. This limit is not confirmed.

## Logs

Open the Output panel and choose "MCP Logs". A good start writes a line that begins with
`tye-mcp 0.2.0 ready`.

## Without uv (source form)

Download `tye_mcp-0.2.0.tar.gz` from the release page, check it ([../VERIFY.md](../VERIFY.md)) and
unpack it. Keep the `guide` folder next to `tye_mcp_server.py`. Then use
the full path of Python 3.10 or newer as the command ([../python.md](../python.md)):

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
