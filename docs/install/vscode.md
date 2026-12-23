# Install tye-mcp in VS Code

Checked against https://code.visualstudio.com/docs/agents/reference/mcp-configuration and
https://code.visualstudio.com/docs/copilot/customization/mcp-servers on 2026-12-08.

Status: untested. See [../compatibility.md](../compatibility.md).

VS Code asks for the key once and keeps it in its own secret storage. So you need no key file here.

The entry on this page runs tye-mcp with uvx from the PyPI project https://pypi.org/project/tye-mcp/.
Without uv, use the [source form](#without-uv-source-form) at the end of this page.

## Before you start

1. Install uv ([../python.md](../python.md#uv-and-uvx)), or use the source form at the end of this
   page.
2. For the uvx entry, find the full path of uvx. VS Code may not see the PATH of your terminal, so the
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

1. In VS Code, run the command "MCP: Open User Configuration". This opens your `mcp.json`.
2. Add the `tye` entry inside `"servers"` and the `tye-key` entry inside `"inputs"`. Both are also in
   `examples/hosts/vscode_mcp.json`.
3. Replace ABSOLUTE_PATH_TO_UVX with the path from "Before you start". In JSON, write each backslash
   twice, or use forward slashes.
4. Save the file. Start the server from the `mcp.json` editor or the MCP view.
5. VS Code asks for "tye-key". Paste your key. The field hides the key.

```json
{
  "inputs": [
    {"type": "promptString", "id": "tye-key", "description": "ty\\e API key", "password": true}
  ],
  "servers": {
    "tye": {
      "type": "stdio",
      "command": "ABSOLUTE_PATH_TO_UVX",
      "args": ["tye-mcp@0.2.0"],
      "env": {"TYE_API_KEY": "${input:tye-key}"}
    }
  }
}
```

VS Code describes this file format as the "Local harness" and marks it as deprecated. Check the VS
Code page for the current format.

## Trust the server

The first time the server starts, VS Code asks if you trust it. Trust it only if the config is the one
from this page. Only tye_build_step uses the network. It sends the recipe and your key to
https://tylellm.com.

<!-- One-click install links (vscode:mcp/install and the vscode.dev redirect) are added here after the
     PyPI release (tools/gen_files.py writes install-links.txt). Next to the link: "If the server does
     not start, open the config and replace uvx with its full path (which uvx or where uvx)." -->

## Without uv (source form)

Download `tye_mcp-0.2.0.tar.gz` from the release page, check it ([../VERIFY.md](../VERIFY.md)) and
unpack it. Keep the `guide` folder next to `tye_mcp_server.py`. Then use
the full path of Python 3.10 or newer as the command ([../python.md](../python.md)). Set `"command"`
to that path and `"args"` to `["-I", "FULL_PATH_TO/src/tye_mcp/tye_mcp_server.py"]`.
