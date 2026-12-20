---
description: How to set up the ty\e CAD plugin (API key, Python, proxy)
---

Show the user this setup help. Do not run any command for them.

Status: this plugin has not been tested in Claude Code yet (docs/compatibility.md).

## API key

1. Create a key in ty\e Settings > API. The ty\e API needs a Pro or Max plan, or an organisation account with API access (Business, Science or Security).
2. Run `/plugin configure tye-mcp@tye` and enter the key.
3. Restart Claude Code.

The AI app never needs to see the key; do not paste it into the chat.

## Python 3.10 or newer

- Windows: install the Python install manager from https://www.python.org/downloads/. With the
  traditional python.org installer, `python3` opens the Microsoft Store alias and the server does
  not start. The other route is a manual setup with the py launcher:
  `claude mcp add --env TYE_API_KEY_FILE=~/.tye/api_key --env TYE_BUILD_TIMEOUT_S=120 --transport stdio --scope user tye -- py -3 -I C:\full\path\tye_mcp_server.py`
- macOS: Homebrew Python, or python.org Python after running Install Certificates.command.
- Linux: Python 3 from your package manager.

Needs Python 3.10 or newer. Tested with Python 3.12; docs/compatibility.md shows what has been tested:
https://github.com/goovexco-glitch/tye-mcp/blob/v0.2.0/docs/compatibility.md

## Proxy and certificates (optional)

- Proxy: in the plugin settings, enter `system` to use this computer's proxy settings, or a
  proxy address such as `http://proxy.example.com:8080`. Leave it as `off` to connect directly.
- Extra CA certificates: only on a managed work network that inspects secure connections, and
  only with a root certificate file from your IT team.

## More help

Documentation: https://github.com/goovexco-glitch/tye-mcp#readme
