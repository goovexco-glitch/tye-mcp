# ty\e CAD plugin for Claude Code (tye-mcp 0.2.0)

Status: this plugin has not been tested in Claude Code yet. docs/compatibility.md shows what has
been tested: https://github.com/goovexco-glitch/tye-mcp/blob/v0.2.0/docs/compatibility.md

## Windows: install the Python install manager first

This plugin starts its server with the `python3` command. On Windows, `python3` works only when
Python comes from the Python install manager (python.org). With the traditional python.org
installer, `python3` opens the Microsoft Store alias instead, and the server does not start.

Two ways on Windows:

1. Install the Python install manager from https://www.python.org/downloads/ and restart Claude Code.
2. Or skip the plugin and add the server by hand with the py launcher:
   `claude mcp add --env TYE_API_KEY_FILE=~/.tye/api_key --env TYE_BUILD_TIMEOUT_S=120 --transport stdio --scope user tye -- py -3 -I C:\full\path\tye_mcp_server.py`

## What it does

The plugin lets Claude Code design a solid CAD part with ty\e and save it as a STEP file on your
computer. It adds the tye tools, a skill that explains the recipe flow, and three commands:
`/tye-mcp:design-part`, `/tye-mcp:list-builds` and `/tye-mcp:setup`.

## What runs

Claude Code runs `python3 -I server/tye_mcp_server.py` from the plugin folder. It is one Python
file that uses only the Python standard library. It starts no other program.

## What is sent, and where

Only the tool `tye_build_step` uses the network. It sends one request to one destination:
https://tylellm.com/cad/step. The request holds exactly these items:

- the feature list (op, params, inputs and label of each feature);
- the vars, if any;
- the base file name;
- your API key;
- the User-Agent `tye-mcp/0.2.0`.

Your IP address is part of the connection. Nothing else leaves your computer: not the
conversation, not file paths. There is no telemetry.

Your AI app sees the tool results, including the file path, which can contain your user name.
Your AI app may send them to its own provider.

## What is stored, and where

- STEP files and a small list of them (`.tye-mcp-builds.jsonl`) in the output folder. The default
  is Documents/tye-parts.
- Limiter counters in the state folder: `%LOCALAPPDATA%\tye-mcp` on Windows,
  `~/Library/Application Support/tye-mcp` on macOS, `~/.local/state/tye-mcp` on Linux.
- The API key is kept by Claude Code in your system's secure credential store. The server never
  writes it to a file.

## Requirements

- Claude Code. The `network` setting of this plugin needs Claude Code v2.1.328 or later.
- Needs Python 3.10 or newer. Tested with Python 3.12; docs/compatibility.md shows
  what has been tested: https://github.com/goovexco-glitch/tye-mcp/blob/v0.2.0/docs/compatibility.md
- A ty\e API key. The ty\e API needs a Pro or Max plan, or an organisation account with API access (Business, Science or Security).

## Set the key

Run `/plugin configure tye-mcp@tye`, enter the key, then restart Claude Code.
The AI app never needs to see the key; do not paste it into the chat.

## Not supported

- claude.ai chat ignores the local server of a plugin, so building does not work there.
- Cowork ignores a server whose settings have no default and never asks for them, so building
  does not work there either.

Use Claude Code or Claude Desktop with tye-mcp to build parts.

## More

Documentation: https://github.com/goovexco-glitch/tye-mcp#readme
Questions and bugs: https://github.com/goovexco-glitch/tye-mcp/issues
Licence: see LICENSE and NOTICE in this folder.
