# tye-mcp: ty\e CAD for your AI app

Version 0.2.0 (public preview).

tye-mcp lets an AI app on your computer design a solid CAD part with ty\e and save it as a STEP file.
It is one Python file and uses only the Python standard library. GooveXCo, the company that makes
ty\e, publishes it.

STEP is a standard file format for 3D CAD models. tye-mcp is an MCP server. MCP (Model Context
Protocol) is the standard way for an AI app to use tools on your computer. tye-mcp gives your AI app
four tools: tye_recipe_guide, tye_check_recipe, tye_build_step and tye_list_builds. Only
tye_build_step uses the network.

## Who can use it

You need a ty\e API key. The ty\e API needs a Pro or Max plan, or an organisation account with API
access (Business, Science or Security). tye-mcp works wherever ty\e plans are sold.

## Install

New to tye-mcp? [QUICKSTART.md](QUICKSTART.md) takes about 5 minutes.

- Claude Desktop (Windows, macOS; Linux beta): [docs/install/claude-desktop.md](docs/install/claude-desktop.md)
- Claude Code: [docs/install/claude-code.md](docs/install/claude-code.md)
- Cursor: [docs/install/cursor.md](docs/install/cursor.md)
- VS Code: [docs/install/vscode.md](docs/install/vscode.md)
- Gemini CLI, Codex, Copilot CLI, Windsurf, Zed, JetBrains, Cline, Continue and other MCP apps:
  [docs/install/other-hosts.md](docs/install/other-hosts.md)

tye-mcp is also on PyPI: https://pypi.org/project/tye-mcp/. GooveXCo publishes that project from this
repository. The config entries on the install pages run it with `uvx tye-mcp@0.2.0`. Each page also
has a source form without uv.

The MCP Registry entry is com.tylellm/tye-mcp
(https://registry.modelcontextprotocol.io/v0.1/servers/com.tylellm%2Ftye-mcp/versions/latest).

ChatGPT and Claude on the web or on a phone cannot start programs on your computer, so they cannot
use tye-mcp. On the ChatGPT desktop app, see the Codex snippet (not tested).

## What tye-mcp sends and stores

- **Destination.** tye-mcp sends data to one address only: `https://tylellm.com/cad/step`. It
  sends only when your AI app calls tye_build_step.
- **Sent.** The recipe fields `features` (each with `op`, `params`, `inputs` and `label` only),
  `name` (the base file name) and `vars` (only when the recipe has them). Your API key, in the
  `Authorization` header. The User-Agent `tye-mcp/0.2.0`. Standard HTTP headers for the content
  type. Your IP address is part of the connection.
- **Not sent.** The chat, file paths and anything else on your computer.
- **Stored on your computer.** The STEP files and a list of them (.tye-mcp-builds.jsonl) in the
  output folder. Timestamps for the limits in the state folder. tye-mcp never writes the key to a
  file. If OneDrive or iCloud syncs the output folder, the files are uploaded there too.
- **No telemetry.** tye-mcp sends nothing else to anyone.
- **Your AI app.** Your AI app sees the tool results, including the file path, which can contain
  your user name. Your AI app may send them to its own provider.
- **ty\e.** The ty\e privacy notice covers what ty\e receives: https://tylellm.com/privacy

Details: [docs/DATA.md](docs/DATA.md).

## Your API key

Your API key stays on your computer. tye-mcp sends it only to https://tylellm.com, and only when you
ask for a build. The AI app never needs to see the key; do not paste it into the chat. If someone
else may have your key, open ty\e Settings > API and click Regenerate. The old key stops working at
once.

## Trust

- **One file.** The server is [src/tye_mcp/tye_mcp_server.py](src/tye_mcp/tye_mcp_server.py). It
  uses only the Python standard library and starts no other program. There are no dependencies, so
  there is no SBOM.
- **Checksums.** Each release lists the SHA-256 checksum of every file in SHA256SUMS.
- **Verify.** [docs/VERIFY.md](docs/VERIFY.md) shows how to check a download and how to rebuild it
  from source.
- **Where to get it.** Get tye-mcp only from these places:
  - the GitHub repository https://github.com/goovexco-glitch/tye-mcp and its releases,
  - the PyPI project tye-mcp linked from that repository (https://pypi.org/project/tye-mcp/),
  - the MCP Registry name com.tylellm/tye-mcp,
  - and links on https://tylellm.com.

  Check the SHA-256 checksum of a download before you install (docs/VERIFY.md).

## Requirements

- Windows, macOS or Linux.
- Needs Python 3.10 or newer. Tested with Python 3.12; docs/compatibility.md shows what has been
  tested. See [docs/python.md](docs/python.md) and [docs/compatibility.md](docs/compatibility.md).
- An internet connection for builds. The guide and the checker work offline.

## Using it

Ask your AI app in plain words. For example: "Build a 100 x 60 x 6 mm bracket with four M8
clearance holes as a STEP file." The AI app reads the guide, checks the recipe and builds it. The
result names the saved file. To open it in ty\e, use Import STEP in the CAD workspace (File > Import
STEP...). Any CAD program that reads STEP can open it too.

## Limits

These limits protect your API key and your network address. Details: [docs/network.md](docs/network.md).

- One build at a time on your computer, at least 3 seconds apart, and at most 20 builds in 10
  minutes.
- After 3 failed builds in a row, building pauses for 10 minutes or longer (see
  [docs/errors.md](docs/errors.md)). The guide and the checker still work.
- After 30 failed builds in a row, building stops for up to 7 days. See
  [docs/errors.md](docs/errors.md).
- One build may take 55 seconds (120 seconds in Claude Code and Gemini CLI).
- Replies over 32 MiB are refused. tye-mcp keeps 1 GB of disk free and saves at most 2 GiB a day.

## Support and security

- Questions and bugs: GitHub Issues, in English or Thai. See [SUPPORT.md](SUPPORT.md).
- Security problems: report them privately to security@tylellm.com. See
  [SECURITY.md](SECURITY.md). Never send a real API key.
- Error codes: [docs/errors.md](docs/errors.md). Questions: [docs/FAQ.md](docs/FAQ.md).

## Languages

These documents are in English. You can ask your AI app in any language. Tool names, error codes and
file paths stay in English.

## Licence and trademark

tye-mcp is licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE) and
[NOTICE](NOTICE). The ty\e name and logo are trademarks of Goove X Co.,Ltd.

<!-- mcp-name: com.tylellm/tye-mcp -->
