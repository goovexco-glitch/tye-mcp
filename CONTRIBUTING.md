# Contributing

Issues are welcome; pull requests are not accepted yet.

## Issues

- Use the issue forms. They ask for the `--diagnose` output, the version, the OS and the AI app.
- Write in English or Thai.
- Never post an API key, an IP address or a private part. See [SUPPORT.md](SUPPORT.md).
- Report security problems privately. See [SECURITY.md](SECURITY.md).

## Run the tests

The tests use only the Python standard library. They never contact ty\e.

Windows (PowerShell):

```
py -3 -I tests/run_tests.py
```

macOS or Linux (Terminal):

```
python3 -I tests/run_tests.py
```

More about tests and builds: [docs/BUILDING.md](docs/BUILDING.md).

## Branches

- `main` moves only at a release tag, so `main` is always a released version.
- Development happens outside this repository. It has no development branch.

The Claude Code marketplace and the Gemini CLI extension install from the default branch. An
unreleased commit on `main` would reach users as if it were a release.
