# Building and testing tye-mcp

Everything here uses only the Python standard library. Nothing is downloaded or installed.

## Branches

- `main` moves only at a release tag. So `main` is always a released version.
- Development happens outside this repository. It has no development branch.

The Claude Code marketplace and the Gemini CLI extension install from the default branch. An
unreleased commit on `main` would reach users as if it were a release.

## Run the tests

Windows (PowerShell), from the repository folder:

```
py -3 -I tests/run_tests.py
```

macOS or Linux (Terminal):

```
python3 -I tests/run_tests.py
```

To run one module, add its file name as a pattern, for example `test_g1_doc.py`.

The tests start a fake ty\e on 127.0.0.1. A socket guard refuses every other connection and every
name lookup of a non-local name. The run fails if any test tries one. The tests never contact ty\e
and never use a real key. A fake key that holds the marker TEST_ONLY is used.

On a Windows drive mounted in WSL, file modes cannot be changed. Tests that need file modes skip there
with the reason "drvfs: no POSIX modes".

On a busy computer, for example a shared CI runner or a computer that runs other jobs, set TYE_TEST_SLOW
to a number from 1 to 10, for example `TYE_TEST_SLOW=3`. It is read only by the tests. It multiplies how
long the tests wait for an answer, a request or an exit, and the build time limit of the test servers.
Tests that measure a pause or a time limit keep their own timing. A run on a busy computer that fails
only on timing (for example "timed out waiting for a message" or a `[TIMEOUT]` build result) is worth
one more try with it.

## Build the release files

```
py -3 -I tools/build_release.py --draft
```

- `--draft` accepts the placeholders in release.json. Draft files are for internal device tests only.
- `--release` refuses to build while any placeholder or any open release approval remains. It lists
  each one by name, one BLOCKER line each:
  - the LICENSE placeholder line, each placeholder value in release.json and each open approval;
  - the icon, when the logo approval is set but `assets/icon-512.png` is still the generated
    placeholder;
  - each line of a hand-written public file that still holds a placeholder or a DRAFT review comment,
    as `path:line`. These are all files except `tests/`, `tools/` and the generated files. A
    placeholder counts in any letter case. A DRAFT comment also counts when it is split over two
    lines; it is listed at the line where it starts.
- Only the files that `tools/gen_files.py` writes, by exact name, are generated files. Any other file
  in `generated/`, `plugins/tye-mcp/` or `examples/hosts/` is read as a hand-written file.
  `tools/gen_files.py --check` lists it as "not generated", and a build removes it.
- No tool rewrites a hand-written file. Edit each listed line by hand, then run `--release` again.
- `--check-only` checks that the files, SHA256SUMS and server.json agree.
- `--compare FOLDER` goes with `--draft` or `--release` in the same command. After that build, it
  compares each archive that the build wrote with the archive of the same name in FOLDER (the
  downloads, or another build): the entries, the exact layout and every byte outside the compressed
  data. Without a build in the same command it is refused, and so are, before the build, the output
  folder or the `dist` folder as FOLDER, a FOLDER inside the source folder, and a FOLDER whose
  archives or SHA256SUMS are links. The result of the compare is the last line. See
  [VERIFY.md](VERIFY.md).

The output goes to the `dist` folder next to the repository folder.

### The PyPI description

The wheel and the sdist carry README.md as the description that PyPI shows. A relative link would
break there, so the build makes each relative link target absolute:
`<repository>/blob/v<version>/<path>`, or `<repository>/raw/v<version>/<path>` for an image. This
covers inline links and images (with or without a title), reference definitions such as
`[name]: path`, and HTML `href` and `src` values. A relative target with a `..` part stops the build;
write the path from the repository folder instead. The build checks the description of the wheel for
any relative target left.

### The release commit

The generated files take the licence and the repository address from release.json, in both modes.
Their licence fields hold a placeholder until `owner_go.licence` is set, and the value of
`license_spdx` after that. Their links use `github_org`. `--release` also checks that no placeholder
is left in them. The release commit holds the files that `--release` writes, because the marketplace and the
Gemini CLI extension install from git. On that commit, this check passes:

```
py -3 -I tools/gen_files.py --release --check
```

The tests read the state of the tree. When `--release` has nothing to list, they check the release
mode. Otherwise they check the draft mode. A `--draft` build of a release commit can change
server.json: the draft .mcpb has the date of GUIDE_VERSION as its file time, not release_date, so its
checksum can differ. Do not commit that.

### Line endings on Windows

Git for Windows may turn LF into CRLF when it checks out files. The build then stops with "CR byte"
errors. Clone with this command instead:

```
git clone -c core.autocrlf=false REPOSITORY_ADDRESS
```

Or use the source archive of the release tag from the release page. The CI draft
(`tools/ci/release.yml.draft`, not active) runs `git config --global core.autocrlf false` before each
checkout for the same reason.

## Text rules

- Every text file is plain ASCII with LF line endings. A test fails on any CR byte.
- There is no .gitattributes file. Attributes that change file contents would stop the plugin
  validation.
- Generated files come from `templates/*.in` with `@@NAME@@` tokens. Generated files are committed,
  because the marketplace and the extension install straight from git.

## Documentation tests

`tests/test_g1_doc.py` checks the documents:

- no internal names, local paths or private addresses;
- ASCII and LF only;
- only the two allowed e-mail addresses;
- short sentences in the user docs, working relative links and a README of 900 words or fewer
  (`tools/docs_lint.py`);
- every TYE_ variable and every error code is documented;
- the README facts match the server;
- no key in any command or code block.

`tools/link_check.py` checks external links. It runs only by hand, with `--network`. It refuses
tylellm.com and every subdomain in code, before any request. Only a person checks those links, in a
browser.

## Signing order

A signature changes the checksum of the .mcpb file. So the order is fixed:

1. Build with `--release`.
2. Sign the .mcpb file, if it is signed at all. Use one of the two tools, never both:
   - `mcpb sign`. It appends the signature block itself.
   - `tools/sign_mcpb.py --der FILE` with a DER signature made elsewhere. It refuses a file that is
     already signed.
3. Run `tools/build_release.py --rehash`. It computes SHA256SUMS and the checksum in server.json
   again.
4. Run `tools/build_release.py --check-only`.
5. Publish.

A published version is never signed later. A signature added later ships as a new PATCH version.

## Protocol notes

- tye-mcp speaks the MCP protocol versions 2026-07-28 (with per-request `_meta`), and 2025-11-25,
  2025-06-18, 2025-03-26 and 2024-11-05 (with initialize).
- JSON-RPC batches are accepted only after initialize with 2025-03-26, the one version that has them.
  tye_build_step inside a batch gets a tool error with the code INVALID_ARGUMENT. tye_check_recipe
  calls in one batch may hold at most 512 KiB of recipes together, because a batch is answered as a
  whole.
- At shutdown, an open subscriptions/listen gets its completion result. The 2026-07-28 cancellation
  page also asks for notifications/cancelled there. The subscriptions page and the schema do not, so
  tye-mcp follows them until the specification settles.
