# Install tye-mcp in other AI apps

This page has a generic recipe and one section per AI app. Each section says which public page it was
checked against, and whether tye-mcp was tested there. The config files are also in
`examples/hosts/`.

tye-mcp is not on PyPI yet. Until this repository links the PyPI project, do not use
`uvx tye-mcp` or `pip install tye-mcp`. Use the source form: step 1 of the generic recipe below. The
uvx entries on this page are for the time after the PyPI release.

## Create the key file

Most AI apps on this page read the key from a file. You create the file yourself, in a text editor.
Never let an AI app create it. The AI app never needs to see the key; do not paste it into the chat.

Windows:

1. Open PowerShell and create the folder:

   ```
   New-Item -ItemType Directory -Force "$env:USERPROFILE\.tye"
   ```

2. Open Notepad and paste your key from ty\e Settings > API on one line.
3. Choose File > Save as. Set "Save as type" to "All files (*.*)". Then Notepad adds no .txt.
4. Save the file as `%USERPROFILE%\.tye\api_key`.

macOS or Linux:

1. Open Terminal and create the folder:

   ```
   mkdir -p ~/.tye && chmod 700 ~/.tye
   ```

2. Open the file in nano:

   ```
   nano ~/.tye/api_key
   ```

3. Paste your key from ty\e Settings > API on one line. Press Ctrl+O, Enter, then Ctrl+X.
4. Make the file private:

   ```
   chmod 600 ~/.tye/api_key
   ```

The configs use the path `~/.tye/api_key`. tye-mcp expands `~` itself on every system. tye-mcp reads
the file at every build, so after a new key you only update the file.

## Generic stdio recipe

Any AI app that can start a local MCP server over stdio can use tye-mcp.

1. Source form: the full path of Python 3.10 or newer as the command, with the arguments `-I` and the
   full path of `src/tye_mcp/tye_mcp_server.py`. Get `tye_mcp-0.2.0.tar.gz` from the release page,
   check it ([../VERIFY.md](../VERIFY.md)) and unpack it. Keep the `guide` folder next to
   `tye_mcp_server.py`. On Windows the command can be `py` with the arguments `-3`, `-I` and the path.
2. After the PyPI release only: `uvx` with the argument `tye-mcp@0.2.0`. Desktop apps may not see the
   PATH of your terminal. For them, use the full path from `which uvx` (macOS, Linux) or `where uvx`
   (Windows).
3. Environment: `TYE_API_KEY_FILE` set to `~/.tye/api_key`.
4. Optional: a longer build budget with `TYE_BUILD_TIMEOUT_S` (10 to 120 seconds). Use it only if the
   AI app waits longer than the budget.

All settings are in [../configuration.md](../configuration.md).

## Gemini CLI

Checked against https://geminicli.com/docs/extensions/reference/ and
https://geminicli.com/docs/tools/mcp-server/ on 2026-12-08.

Status: untested.

Windows first: the extension starts the server with `python3`. On Windows this works only with the
Python install manager. With the traditional python.org installer, `python3` opens a Microsoft Store
stub instead. The stub prints "Python was not found" and the server does not start. Then use the
manual route with the command `py` and the arguments `-3`, `-I` and the full path of
`tye_mcp_server.py`. See [../python.md](../python.md) and
[../troubleshooting/windows.md](../troubleshooting/windows.md).

Extension route:

1. Run `gemini extensions install https://github.com/goovexco-glitch/tye-mcp`.
2. Run `gemini extensions config tye-mcp` and set the ty\e API key.
3. Restart Gemini CLI.

If the key does not reach the server, create the key file `~/.tye/api_key` instead. Then run
`gemini extensions config tye-mcp` again and set "Key file (optional)" to `~/.tye/api_key`. An
extension does not get the variables of your shell, only the ones that its settings declare, so a
user variable TYE_API_KEY_FILE does not reach it.

Manual route: add this entry to `~/.gemini/settings.json` (also in
`examples/hosts/gemini_settings.json`). Until tye-mcp is on PyPI, use the source form of the
[generic recipe](#generic-stdio-recipe) (step 1) in place of the uvx command and `tye-mcp@0.2.0`:

```json
{
  "mcpServers": {
    "tye": {
      "command": "uvx",
      "args": ["tye-mcp@0.2.0"],
      "env": {"TYE_API_KEY_FILE": "~/.tye/api_key", "TYE_BUILD_TIMEOUT_S": "120"},
      "timeout": 150000
    }
  }
}
```

Gemini CLI hides variables with KEY in the name from a server, so the `env` block is needed.

## Codex CLI and IDE extension

Checked against https://developers.openai.com/codex/mcp on 2026-12-08.

Status: untested.

Add this to `~/.codex/config.toml` (also in `examples/hosts/codex_config.toml`). Until tye-mcp is
on PyPI, use the source form of the [generic recipe](#generic-stdio-recipe) (step 1) in place of the
uvx command and `tye-mcp@0.2.0`:

```toml
[mcp_servers.tye]
command = "uvx"
args = ["tye-mcp@0.2.0"]
env = {TYE_API_KEY_FILE = "~/.tye/api_key", TYE_BUILD_TIMEOUT_S = "120"}
tool_timeout_sec = 150
```

Codex waits 60 seconds for a tool call by default. That is too short, so the entry sets 150.

The ChatGPT desktop app reads the same file (not tested). It may not see the PATH of your terminal.
Then use the full path of Python (or, after the PyPI release, of uvx) as `command`.

## GitHub Copilot CLI

Checked against
https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-mcp-servers and
https://code.visualstudio.com/docs/agents/reference/mcp-configuration on 2026-12-08.

Status: untested.

Add the `tye` entry to `~/.copilot/mcp-config.json` (also in `examples/hosts/copilot_mcp-config.json`).
Until tye-mcp is on PyPI, use the source form of the [generic recipe](#generic-stdio-recipe) (step 1)
in place of the uvx command and `tye-mcp@0.2.0`:

```json
{
  "mcpServers": {
    "tye": {
      "type": "local",
      "command": "uvx",
      "args": ["tye-mcp@0.2.0"],
      "env": {"TYE_API_KEY_FILE": "~/.tye/api_key"},
      "tools": ["*"]
    }
  }
}
```

The Copilot CLI documentation gives every local server `"type": "local"` and `"tools": ["*"]`.
`"*"` turns on all four tye tools.

## Windsurf and Devin Desktop

Checked against https://docs.windsurf.com/windsurf/cascade/mcp on 2026-12-08. That page now moves to
docs.devin.ai.

Status: untested.

The config file is `~/.codeium/windsurf/mcp_config.json` or `~/.config/devin/mcp_config.json`. Which
one your version uses is not confirmed. Add the `tye` entry inside `"mcpServers"` (also in
`examples/hosts/windsurf_mcp_config.json`). Until tye-mcp is on PyPI, use the source form of the
[generic recipe](#generic-stdio-recipe) (step 1) in place of the uvx command and `tye-mcp@0.2.0`:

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

After the PyPI release, replace ABSOLUTE_PATH_TO_UVX with the output of `which uvx` or `where uvx`.

## Zed

Checked against https://zed.dev/docs/ai/mcp on 2026-12-08.

Status: untested.

Open the Zed settings and add the `tye` entry inside `"context_servers"` (also in
`examples/hosts/zed_settings.json`). Until tye-mcp is on PyPI, use the source form of the
[generic recipe](#generic-stdio-recipe) (step 1) in place of the uvx command and `tye-mcp@0.2.0`:

```json
{
  "context_servers": {
    "tye": {
      "command": "ABSOLUTE_PATH_TO_UVX",
      "args": ["tye-mcp@0.2.0"],
      "env": {"TYE_API_KEY_FILE": "~/.tye/api_key"}
    }
  }
}
```

## JetBrains AI Assistant

Checked against https://www.jetbrains.com/help/ai-assistant/mcp.html on 2026-12-08.

Status: untested.

Add the `tye` entry in the MCP settings of AI Assistant (also in `examples/hosts/jetbrains_mcp.json`).
Until tye-mcp is on PyPI, use the source form of the [generic recipe](#generic-stdio-recipe) (step 1)
in place of the uvx command and `tye-mcp@0.2.0`:

```json
{
  "mcpServers": {
    "tye": {
      "command": "ABSOLUTE_PATH_TO_UVX",
      "args": ["tye-mcp@0.2.0"]
    }
  }
}
```

It is not confirmed that this config accepts an `env` block. So set TYE_API_KEY_FILE as a user
environment variable, then restart the IDE.

Windows (PowerShell):

```
setx TYE_API_KEY_FILE "%USERPROFILE%\.tye\api_key"
```

macOS or Linux: set TYE_API_KEY_FILE to `~/.tye/api_key` in the environment that starts the IDE.

## Cline

Checked against https://docs.cline.bot/mcp/configuring-mcp-servers on 2026-12-08.

Status: untested.

Open the Cline MCP settings and add the `tye` entry to `cline_mcp_settings.json` (also in
`examples/hosts/cline_mcp_settings.json`). Until tye-mcp is on PyPI, use the source form of the
[generic recipe](#generic-stdio-recipe) (step 1) in place of the uvx command and `tye-mcp@0.2.0`:

```json
{
  "mcpServers": {
    "tye": {
      "command": "ABSOLUTE_PATH_TO_UVX",
      "args": ["tye-mcp@0.2.0"],
      "env": {"TYE_API_KEY_FILE": "~/.tye/api_key"},
      "disabled": false,
      "autoApprove": []
    }
  }
}
```

Cline can also install tye-mcp by itself with [../../llms-install.md](../../llms-install.md). You still
create the key file yourself.

## Continue

Checked against https://docs.continue.dev/customize/deep-dives/mcp on 2026-12-08.

Status: untested.

Add this block to your Continue config (also in `examples/hosts/continue_tye.yaml`). Until tye-mcp is
on PyPI, use the source form of the [generic recipe](#generic-stdio-recipe) (step 1) in place of the
uvx command and `tye-mcp@0.2.0`. Store the key as a Continue secret named TYE_API_KEY:

```yaml
name: tye
version: 0.2.0
schema: v1
mcpServers:
  - name: tye
    type: stdio
    command: ABSOLUTE_PATH_TO_UVX
    args:
      - tye-mcp@0.2.0
    env:
      TYE_API_KEY: ${{ secrets.TYE_API_KEY }}
```

## Antigravity CLI

Checked against a search summary of https://antigravity.google/docs/mcp on 2026-12-08. The page itself
was not read.

Status: untested.

The config file is `~/.gemini/config/mcp_config.json` (not confirmed). Use the entry of the manual
Gemini CLI route (also in `examples/hosts/antigravity_mcp_config.json`). Until tye-mcp is on PyPI,
use the source form of the [generic recipe](#generic-stdio-recipe) (step 1) in place of the uvx
command and `tye-mcp@0.2.0`.

## Hosts that cannot run tye-mcp

ChatGPT and Claude on the web or on a phone cannot start programs on your computer, so they cannot
use tye-mcp. On the ChatGPT desktop app, see the Codex snippet (not tested). Microsoft 365 Copilot and
the Gemini app cannot start programs on your computer either. These apps need a hosted server, which
is planned for a later version.
