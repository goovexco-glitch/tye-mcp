# Versions and the public API

tye-mcp uses Semantic Versioning 2.0.0 (https://semver.org/). A version has three numbers:
MAJOR.MINOR.PATCH.

Versions 0.x are a public preview. Version 1.0.0 comes after live tests on Windows, macOS and Linux,
with two AI apps each, and after 30 days without a breaking change.

## The public API

These parts are the public API from version 0.2.0:

- The tool names: tye_recipe_guide, tye_check_recipe, tye_build_step and tye_list_builds.
- Their input schemas, their structured result fields and their hints. tye_build_step keeps
  openWorldHint true.
- The error codes in [errors.md](errors.md): RECIPE_INVALID, BUILD_FAILED, OP_NOT_ALLOWED,
  ACCOUNT_NOT_ELIGIBLE, AUTH_EXPIRED, NO_KEY, KEY_FORMAT, BUSY, RATE_LIMITED, QUOTA_DAILY,
  ADDRESS_BLOCKED, KEY_BLOCKED, CONFIG_INVALID, INVALID_ARGUMENT, INSTALL_BROKEN, PAUSED_LOCAL,
  UNREACHABLE, TIMEOUT, OUTPUT_UNWRITABLE, DISK_LIMIT and UPSTREAM_ERROR.
- The variables in [configuration.md](configuration.md): TYE_API_KEY, TYE_API_KEY_FILE,
  TYE_OUTPUT_DIR, TYE_STATE_DIR, TYE_BASE_URL, TYE_ALLOW_OTHER_BASE_URL, TYE_BUILD_TIMEOUT_S,
  TYE_PROXY, TYE_CA_FILE, TYE_HOST and TYE_MCP_DEBUG; TYE_PYTHON (launcher only); TYE_MCPB (a
  deprecated alias); TYE_MCP_TEST_TIMESCALE (tests only).
- The setting keys of the Claude Desktop extension (user_config) and of the Claude Code plugin
  (userConfig): api_key, output_dir, proxy and ca_file. The extension also has python_path.
- The variables of the Gemini CLI extension settings: TYE_API_KEY, TYE_OUTPUT_DIR, TYE_PROXY and
  TYE_CA_FILE.
- The default folders for STEP files and for the state.
- The format of the build list `.tye-mcp-builds.jsonl`.
- The supported MCP protocol versions.
- The command-line flags `--version`, `--help` and `--diagnose`.

Message texts and the log line are not part of the public API. They may change in any version.

## What each number means

- **MAJOR:** a change that breaks the public API, for example a removed tool, a renamed error code or a
  removed variable.
- **MINOR:** a new feature that keeps the public API working, for example a new tool, a new optional
  input or a new error code.
- **PATCH:** a fix that keeps the public API working.

In 0.x versions, a MINOR version may also break the public API. The changelog then says so clearly.

## Deprecation

Before a part of the public API is removed, it is marked as deprecated. The removal comes at least one
MINOR version and 60 days later. The changelog names every deprecated part.

## Support window

- Fixes go into the latest MINOR version.
- Security fixes also go into the previous MINOR version, for 90 days after the newer one comes out.

See [../SECURITY.md](../SECURITY.md) for security reports.
