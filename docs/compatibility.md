# Compatibility

This page shows where tye-mcp has been tested. A row says "tested" only with a dated device check
report. Every other row says "untested": it is not tested yet, even when it should work.

## AI apps

| OS | AI app | Python | tye-mcp | Status | Date | Report |
|---|---|---|---|---|---|---|
| Windows 11 | stdio test driver (no AI app) | 3.12.4 (python.org) | 0.1.1 | live build PASS | 2026-12-03 | live test log of 2026-12-03 |
| Windows 11 | Claude Desktop, extension (.mcpb) | 3.12.4 (python.org) | 0.2.0 | tested | 2026-12-20 | device check report 2026-12-20 (a test build with the same server file and Windows start) |
| Windows 10 | Claude Desktop, extension (.mcpb) | 3.10 or newer | 0.2.0 | untested | - | - |
| Windows 10 or 11 | Claude Desktop, extension (.mcpb), Python not from python.org (install manager, Microsoft Store) | 3.10 or newer | 0.2.0 | untested | - | - |
| Windows 10 or 11 | Claude Desktop, manual config | 3.10 or newer | 0.2.0 | untested | - | - |
| Windows 10 or 11 | Claude Code, plugin (Python install manager) | 3.10 or newer | 0.2.0 | untested | - | - |
| Windows 10 or 11 | Claude Code, plugin (python.org installer) | 3.10 or newer | 0.2.0 | untested | - | - |
| Windows 10 or 11 | Claude Code, manual route (`py -3 -I`) | 3.10 or newer | 0.2.0 | untested | - | - |
| macOS | Claude Desktop, extension (.mcpb), Homebrew Python | 3.10 or newer | 0.2.0 | untested | - | - |
| macOS | Claude Desktop, extension (.mcpb), python.org Python | 3.10 or newer | 0.2.0 | untested | - | - |
| macOS | Claude Desktop, manual config with uvx | 3.10 or newer | 0.2.0 | untested | - | - |
| macOS | Claude Code, plugin | 3.10 or newer | 0.2.0 | untested | - | - |
| Linux (Ubuntu 22.04 or newer) | Claude Code, plugin | 3.10 or newer | 0.2.0 | untested | - | - |
| Linux | Claude Desktop beta, extension (.mcpb) | 3.10 or newer | 0.2.0 | untested | - | - |
| any | Cursor | 3.10 or newer | 0.2.0 | untested | - | - |
| any | VS Code | 3.10 or newer | 0.2.0 | untested | - | - |
| Windows 10 or 11 | Gemini CLI, extension (Python install manager) | 3.10 or newer | 0.2.0 | untested | - | - |
| Windows 10 or 11 | Gemini CLI, extension (python.org installer) | 3.10 or newer | 0.2.0 | untested | - | - |
| macOS or Linux | Gemini CLI, extension | 3.10 or newer | 0.2.0 | untested | - | - |
| any | Gemini CLI, manual config | 3.10 or newer | 0.2.0 | untested | - | - |
| any | Codex CLI, Copilot CLI, Windsurf, Zed, JetBrains, Cline, Continue, Antigravity CLI | 3.10 or newer | 0.2.0 | untested | - | - |
| any | ChatGPT desktop app (Codex config) | 3.10 or newer | 0.2.0 | untested | - | - |

The first row comes from a live test with a small test program instead of an AI app. It proves that
a build reached ty\e and came back as a STEP file. It does not test any AI app.

The Windows 11 row comes from a device check on 2026-12-20, with python.org Python 3.12.4. A test
build of 0.2.0 was installed in Claude Desktop. It started, built a part in a chat, refused a wrong
key with HTTP 401 without showing the key, and took the real key back after Save. That test build has
the same server file and the same Windows start as the release file. The release file itself was
not installed in a device check. The report does not give the version number of Claude Desktop.

## How Claude Desktop starts the extension

Claude Desktop may run the command of the extension as written. It may also run the Python that it
found, with the same arguments. Device checks on Windows 11 saw the second way. On 2026-12-20 the
server of a test build of 0.2.0 started that way. Its Windows start is the same as in this release.
The extension file is made to start both ways, and the offline tests run both. The first way, and
Claude Desktop on macOS and Linux, are untested. The other rows above stay untested until a device
check.

## Python versions

tye-mcp needs Python 3.10 or newer. Only Python 3.12 has been used in the tests so far. Python 3.10,
3.11, 3.13 and 3.14 are untested.

## Offline test suite

The offline tests (`tests/run_tests.py`, fakes on 127.0.0.1 only) pass on Windows 11 with Python
3.12.4, and in WSL (Ubuntu 24.04) with Python 3.12.3 on a Windows drive. They have not run on macOS or
on a Linux file system. Two cases need real POSIX file modes and have not run anywhere yet: the
warning for a key file that other users can read, and the launcher check of a Python that is not
executable.

## Plugin validation

`claude plugin validate --strict` on the plugin and on the marketplace: untested.

## How a row becomes "tested"

The person who runs a device check reports the OS version, the AI app and its version, the Python
version and where it came from, and the result. Only then does a row change to "tested", with the
date and the report. The check of 2026-12-20 is an exception: it did not record the version number
of Claude Desktop.
