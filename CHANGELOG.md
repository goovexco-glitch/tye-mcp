# Changelog

All notable changes to tye-mcp are in this file. The format follows Keep a Changelog
(https://keepachangelog.com/en/1.1.0/). Versions follow Semantic Versioning; see
[docs/VERSIONING.md](docs/VERSIONING.md). Each entry names the guide version: the snapshot of the
ty\e recipe grammar that the guide and the checker match.

## [0.2.0] - 2026-12-20

Guide version: 2026-12-08.1. The first public version, a public preview.

### Added

- Error codes: every error result starts with a stable code in square brackets, for example
  `[RATE_LIMITED]`. See docs/errors.md.
- Linux support: the default output folder follows the Documents folder of the desktop
  (user-dirs.dirs), and the state folder follows XDG_STATE_HOME.
- One launcher for macOS and Linux in the Claude Desktop extension. On macOS it tries Homebrew Python
  first.
- The macOS and Linux launcher names the Python it starts in the log: a `tye-mcp:` line with `using`
  and the path, with the home folder as `~`.
- HTTPS proxy support, off by default (TYE_PROXY): a fixed address, the proxy variables, or the
  system settings.
- Extra CA certificates for managed work networks (TYE_CA_FILE).
- Help texts for each AI app package (TYE_HOST): the Claude Desktop extension, the Claude Code plugin
  and the Gemini CLI extension.
- A check that the output folder is writable before anything is sent (`[OUTPUT_UNWRITABLE]`).
- `[KEY_BLOCKED]`: when ty\e blocks the API key itself, builds pause until the time ty\e gives, and
  the message says that the block is on the key, not on your network address.
- A folder setting that holds the API key is refused (TYE_OUTPUT_DIR) or ignored (TYE_STATE_DIR): the
  key as set in TYE_API_KEY or on the first non-blank line of a regular key file (also a `gx_` key
  inside quotes or other text there), a `gx_` key in a TYE_API_KEY_FILE value that has no `/` or `\`
  (the key pasted there instead of a path, alone or with text around it), each 8 characters or more,
  or a reference to TYE_API_KEY. So no folder is named after that key, and it does not reach a tool
  result through the setting.
- Failures before anything is sent (name lookup, connection, proxy, certificate) give
  `[UNREACHABLE]`. They say that the key was not sent, and they do not count as failed builds.
- A stop after 30 failed builds in a row. It ends 7 days after the last failure.
- The flags `--version`, `--help` and `--diagnose`, the command `tye-mcp` and `python -m tye_mcp`.
- Packages: the Claude Desktop extension for Windows, macOS and Linux, the Claude Code plugin and its
  marketplace, the Gemini CLI extension, a wheel and an sdist for PyPI, the MCP Registry entry, and
  config files for 13 more AI apps.
- Public documents: install pages per AI app, network, data, errors, versions, verification and
  compatibility.

### Changed

- Times in messages show the UTC offset and the time left, for example "14:35 UTC+07:00 (in 10 min)".
- Part names in other scripts give ASCII file names with a short hash, for example `part_1a2b3c4d`.
- Path settings accept one pair of quotes. Unexpanded variable references count as not set. Key files
  may be UTF-16 with a byte-order mark. TYE_BUILD_TIMEOUT_S accepts a comma decimal.
- A relative TYE_STATE_DIR or XDG_STATE_HOME is ignored.
- Without file locks (some network drives), the limits are kept in memory.
- The block texts no longer name a duration or a threshold.
- The recipe guide uses a neutral reference voice and has a section about inches.
- The log line shows the host, the proxy and the TLS setting, and writes the home folder as `~`.
- TYE_MCPB=1 still works, as a deprecated name for TYE_HOST=mcpb.
- The Claude Desktop extension starts the server on Windows with `py -I`, without `-3`. Its launcher
  for macOS and Linux also runs as Python. So the extension is made to start also when Claude Desktop
  runs its own Python with the arguments of the extension.
- The extension, the plugin and the registry entry use the ty\e hex mark as their icon.
- The macOS and Linux launcher looks for Python only in the absolute folders of PATH, never in the
  working folder, and it no longer needs the `dirname` command.
- The macOS and Linux launcher never takes itself as "Python to use", and it stops with one
  `tye-mcp:` line when it is started again by itself.

### Removed

- The private-build notes. The macOS launcher run_macos.sh is replaced by run_posix.sh.

### Security

- Proxy user names and passwords never appear in logs or messages.
- The proxy request carries only the Host, User-Agent and Proxy-Authorization headers, never the key.
- Certificate checks and the TLS 1.2 minimum stay on. There is no setting to turn them off.

### Tested on

- Windows 11 with Claude Desktop (the extension) and python.org Python 3.12.4, in a device check on
  2026-12-20. It used a test build of 0.2.0 with the same server file and Windows start as this
  release.
- The offline tests, on Windows 11 with Python 3.12.4 and in WSL (Ubuntu 24.04) with Python 3.12.3.
- Not tested yet: macOS, Linux, the Claude Code plugin (Windows and Linux), Windows without
  python.org Python, and the other AI apps. See docs/compatibility.md.

### Known issues

- Two tye-mcp on one state folder (Claude Desktop starts two): after a wait of more than 5 seconds
  for the lock, one change of the limits can reset the local limits file. The local limits then
  start again from zero. A fix is planned for 0.2.1. See docs/network.md.

## [0.1.3] - 2026-12-04

Guide version: 2026-12-08.1. A private build, never published.

### Changed

- One phrase says who may use the ty\e API, in every text that needs it.
- The 401 text no longer mentions the plan.
- The 403 text for an account without API access says that the key is real and that the same key
  works again once access is restored.
- The log line names the state folder. On Windows it names the folder of the Claude Desktop app
  package when tye-mcp runs inside it.

## [0.1.2] - 2026-12-03

Guide version: 2026-12-03.4. A private build, never published.

### Added

- The Claude Desktop extension file (.mcpb), with the key in the extension settings.
- An error budget over 24 hours.
- A check of free disk space before anything is sent.
- A warning for operations that can take minutes, and new checker errors for tapped holes.

### Changed

- Each feature is sent with op, params, inputs and label only, as the ty\e app does. Recipe vars are
  sent.
- A large recipe no longer blocks the server while it is checked.
- A 403 that refuses one operation no longer holds a good key.

## [0.1.1] - 2026-12-03

Guide version: 2026-12-03.2. The first private build, never published.

### Added

- The four tools: tye_recipe_guide, tye_check_recipe, tye_build_step and tye_list_builds.
- A recipe checker that runs on your computer.
- STEP files saved in Documents/tye-parts, with a list of builds.
- Limits: one build at a time, at least 3 seconds apart, at most 20 builds in 10 minutes, and pauses
  after failed builds.
- The key from a file (TYE_API_KEY_FILE) or from TYE_API_KEY.

[0.2.0]: https://github.com/goovexco-glitch/tye-mcp/releases/tag/v0.2.0
