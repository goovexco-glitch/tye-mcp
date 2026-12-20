# Configuration

Every setting of tye-mcp is an environment variable that starts with TYE_. The AI app passes them to
the server. The Claude Desktop extension, the Claude Code plugin and the Gemini CLI extension set
some of them from their own settings fields.

Path values may have one pair of quotes around them, so "Copy as path" on Windows works. A value such
as `${env:NAME}`, `${input:NAME}` or an unset `$NAME` counts as not set. `~` and environment variables
in paths are expanded.

| Variable | Meaning | Default | Example |
|---|---|---|---|
| TYE_API_KEY_FILE | Full path of a text file that holds your API key. Preferred. When set, it wins over TYE_API_KEY, with no fallback if the file cannot be read. | not set | `~/.tye/api_key` |
| TYE_API_KEY | The API key itself. The extension and the plugin use it; their settings store the key securely. | not set | set by the AI app |
| TYE_OUTPUT_DIR | Folder for the STEP files. Must be an absolute path. A value that holds your API key is refused: tye_list_builds says so, and so does tye_build_step after its key and network setting checks (a missing, unreadable or wrongly formatted key is reported first). A value holds the key when it contains the key as set in TYE_API_KEY or on the first non-blank line of a regular key file (also a `gx_` key inside quotes or other text there), a `gx_` key in a TYE_API_KEY_FILE value that has no `/` or `\` (the key pasted there instead of a path, alone or with text around it), each 8 characters or more, or `%TYE_API_KEY%`, `$TYE_API_KEY` or `${TYE_API_KEY}`. Not looked for: a key on a later line of the key file or past its first 65,536 bytes, a UTF-16 key file without a byte order mark, and a key file that is not a regular file (such as a pipe). A folder name that only looks like a key is fine. | Windows: Documents\tye-parts. macOS: ~/Documents/tye-parts, or ~/tye-parts without Documents. Linux: tye-parts in the Documents folder named in user-dirs.dirs, then ~/Documents/tye-parts, then ~/tye-parts | `C:\tye-parts` or `~/tye-parts` |
| TYE_STATE_DIR | Folder for the limits (limits.json, ledger.json, longrun.json and lock files). Must be an absolute path; a relative path, or a value that holds your API key (as for TYE_OUTPUT_DIR), is ignored and the default is used. | Windows `%LOCALAPPDATA%\tye-mcp`, macOS `~/Library/Application Support/tye-mcp`, Linux `$XDG_STATE_HOME/tye-mcp` (only when it is an absolute path) or `~/.local/state/tye-mcp` | `~/.tye-mcp` |
| TYE_BASE_URL | The ty\e address. Only https://tylellm.com and loopback addresses are accepted. | `https://tylellm.com` | leave it unset |
| TYE_ALLOW_OTHER_BASE_URL | "1" allows another https host in TYE_BASE_URL. The API key goes to that host, so use it only for a host you trust. | not set | leave it unset |
| TYE_BUILD_TIMEOUT_S | Seconds the server waits for one build, 10 to 120. A comma decimal such as 55,5 works. Raise it only if the AI app waits longer. | `55` (Claude Code plugin and Gemini CLI extension: `120`) | `120` |
| TYE_PROXY | HTTPS proxy. Empty or `off`: direct. `env`: the HTTPS_PROXY variable, with NO_PROXY. `system`: the proxy settings of the computer. Or an address `http://[user:password@]host:port`. See [network.md](network.md). | `off` | `system` |
| TYE_CA_FILE | Full path of a PEM file with extra root certificates. Only for a managed work network. See [network.md](network.md). | not set | `C:\certs\company-root.pem` |
| TYE_HOST | Which AI app package started the server: `mcpb`, `claude-plugin` or `gemini-extension`. Set by those packages; it changes the help texts only. | not set (generic) | set by the package |
| TYE_MCPB | Old name: `1` means the same as TYE_HOST=mcpb. Deprecated. | not set | leave it unset |
| TYE_MCP_DEBUG | `1` logs method names, timings and HTTP status codes. It never logs keys or recipes. | not set | `1` |
| TYE_PYTHON | Only for the macOS and Linux launcher of the Claude Desktop extension: the Python to use. Set by the setting "Python to use". | not set (automatic) | `/opt/homebrew/bin/python3` |
| TYE_MCP_TEST_TIMESCALE | Only for the offline tests. It shortens the waits. Do not set it. | not set | not used |

The server starts without a key. Then the guide and the checker work, and tye_build_step explains how
to add the key.

## Where the server reads them

- Claude Desktop extension: the extension settings. See [install/claude-desktop.md](install/claude-desktop.md).
- Claude Code plugin: `/plugin configure tye-mcp@tye`. See [install/claude-code.md](install/claude-code.md).
- Other AI apps: the `env` block of the config. See [install/other-hosts.md](install/other-hosts.md).

## Check the settings

Run the server with `--diagnose`. It prints the settings it sees and never contacts the network. It
shows where the key comes from, never the key itself. See [../SUPPORT.md](../SUPPORT.md).
