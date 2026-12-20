# Verify a download

Each release lists the SHA-256 checksum of every public file in `SHA256SUMS`. Check a file before you
install it. Get the files only from the places listed in [../README.md](../README.md#trust).

## Check the checksum

Download the file and `SHA256SUMS` from the same release page. Then compute the checksum of the file
and compare it with the line for that file in `SHA256SUMS`. The two must be the same.

Windows (PowerShell):

```
Get-FileHash -Algorithm SHA256 .\tye-mcp-0.2.0.mcpb
```

macOS (Terminal):

```
shasum -a 256 tye-mcp-0.2.0.mcpb
```

Linux (Terminal):

```
sha256sum tye-mcp-0.2.0.mcpb
```

PowerShell prints the checksum in capital letters, and `SHA256SUMS` uses small letters. Compare the
letters and digits; the case does not matter.

On Linux you can check all files of a release at once, in the folder with the downloads:

```
sha256sum -c SHA256SUMS --ignore-missing
```

## Signatures

tye-mcp 0.2.0 is not signed. When a later version is signed, this page will show how to check the
signature with the `mcpb verify` command.

## Build attestations

Releases are not built by a CI service yet. When they are, this page will show how to check a file
with `gh attestation verify`.

## Rebuild from source

You can rebuild the release files from the source and compare them with the downloads, in one
command.

1. Get the source of the release tag from the GitHub repository. Download the "Source code" archive
   of the release, or clone the tag. On Windows, clone with `git clone -c core.autocrlf=false`.
   Otherwise Git may turn LF into CRLF, and the build stops with "CR byte" errors.
2. Put the 4 files that are attached to the release, and nothing else, in a folder of their own
   (see below), as plain files (not links), outside the source folder: `tye-mcp-0.2.0.mcpb`,
   `tye_mcp-0.2.0-py3-none-any.whl`, `tye_mcp-0.2.0.tar.gz` (the sdist; its name has an underscore)
   and `SHA256SUMS`. Do not put GitHub's "Source code (zip)" and "Source code (tar.gz)" files
   (`tye-mcp-0.2.0.zip` and `tye-mcp-0.2.0.tar.gz`, with a hyphen) in that folder. GitHub adds them
   to every release, this build does not make them, and the compare then ends with FAIL. Never copy
   the downloads into `../dist/0.2.0`, seen from the source folder: that is the folder that the
   build writes.
3. Build the files and compare them with the downloads (standard library only; nothing is
   downloaded):

   ```
   py -3 -I tools/build_release.py --release --compare FOLDER_WITH_THE_DOWNLOADS
   ```

   On macOS and Linux, use `python3 -I` instead of `py -3 -I`. For a draft build, use `--draft`
   instead of `--release`. If `../dist/0.2.0` already holds a `RELEASED` marker (the build stops
   there: a published version is never rebuilt, and the output says to use `--dist`) or any other
   files, add `--dist AN_EMPTY_FOLDER`; the build then writes into `AN_EMPTY_FOLDER/0.2.0` instead.
4. Read the last line. The command first prints the lines of the build. Some of them say
   `RESULT PASS`: one line for each bundle, and one for the whole build
   (`RESULT PASS (release build in ...)`, or `draft build` with `--draft`). They say only that the
   build worked. The result of the compare is the last line: `RESULT PASS (compare ...)` or
   `RESULT FAIL (compare ...)`. The command exits with code 0 only when that line says PASS.

`--compare` works only in the same command as `--release` or `--draft`, so that it compares the files
that this command has just built from the source. On its own, or with `--check-only` or `--rehash`, it
is refused before anything is built or read: "FAIL compare: --compare needs --draft or --release in
the same run, ..." (or "... cannot be used with --check-only or --rehash, ..."). A name that is not an
existing, readable folder is refused before the build too: "FAIL compare: ... does not exist", "... is
not a folder" or "... cannot be read". So are, also before the build, the folder that the build writes
(`../dist/0.2.0`), the dist folder that holds it (`../dist`), and a folder that holds no archive and
whose `0.2.0` subfolder is the folder that the build writes, however you name them (a link, another
letter case or another spelling of the same path too): "FAIL compare: ... is the build output folder;
name the folder that holds only the downloads" (or "... is the dist root, ..."). So are a folder
inside the source folder ("FAIL compare: ... is inside the source folder ..."; the build rewrites
`generated/`, `plugins/tye-mcp/` and `examples/hosts/` there and would delete downloads saved in
them), and a folder in which an archive, `SHA256SUMS` or `install-links.txt` is a link or a
junction, or is a file that the build writes ("FAIL compare: ... is a link; ..."). So the build never
replaces downloads that were saved there. A hard link to a file of the build is a file of its own
name: the build replaces its own file, and the download keeps its bytes. If the two files are still
one file when they are compared, that is an error: "... is the build's own file ..., not a download".
Each refusal ends with `RESULT FAIL` and compares nothing; a refusal before the build ends with
`RESULT FAIL (nothing was built or compared)`. So does a build that stops before it writes anything:
a `RELEASED` marker in `../dist/0.2.0`, or a file or folder with the name of a release file there that
cannot be removed ("FAIL cannot remove ...", for example a read-only file on Windows, or a folder).

`--compare` checks every entry inside each archive: its name, its type (file or folder), its mode and,
for a file, its SHA-256 checksum. A name that is used twice, a link or other special entry, a name
that is not a plain relative name (only letters, digits, `.`, `_`, `+`, `-` and `/` between parts; no
`.` or `..` part), and a setuid, setgid or sticky mode are errors.

It also checks that each archive has exactly the layout that this build writes, so that the common
ways of reading it see the same entries:

- A zip-based file (.mcpb, .whl, .zip): every byte belongs to an entry header, the compressed data of
  that entry, the table of contents (the central directory) or the end record, in this order, with
  nothing before, between or after them. Each entry header must equal its record in the table of
  contents (version, flags, method, time, date, checksum, sizes and name). Extra fields, comments,
  flags (for example encryption or a data descriptor), zip64 values, other disks, MS-DOS attributes
  and a host other than Unix are errors; these archives use none. The compressed data of an entry
  must be one deflate stream that ends exactly at its compressed size and gives exactly its size and
  checksum. Python's zipfile must read the same table of contents, names, modes and contents.
- A .tar.gz: one gzip member with no header flag set (no text flag, header checksum, file name,
  comment or extra field), and nothing after it. Inside, only POSIX ustar headers of files and
  folders under one top folder, each with a valid checksum, zero bytes in the header fields and
  padding that these archives leave empty, and only zero bytes after the end marker. Python's
  tarfile must read the same entries.

Then it compares the other bytes. Two archives may differ only in the compressed data and in the
sizes and offsets that follow from it. For a zip-based file, the order of the entries, their other
header fields (versions, flags, method, time, date and attributes) and the end record must be the
same. For a .tar.gz, the gzip header and the whole tar archive inside it must be the same bytes.

A signature block at the end of a signed .mcpb must hold one DER SEQUENCE of exactly its length.
`--compare` cannot check a signature, and your build is never signed, so a block in the download is an
error ("a signature block of ... bytes that the other file does not have"). To compare a signed
download with your build, first check the signature with `mcpb verify`. Then copy the download into a
folder of its own, remove the block from the copy, and compare that folder:

```
py -3 -I tools/sign_mcpb.py --strip COPY_OF_THE_DOWNLOAD.mcpb
```

`--compare` compares the folder that you name when it holds any archive: any file or folder whose
name ends in .mcpb, .whl, .zip or .tar.gz, in upper or lower case. Only when that folder holds no
archive at all does it use its subfolder named after the version (`0.2.0`), if there is one. After
the build and before the results it prints one line that names the folder it compares:
`compare folder: ...`.

On the side of your build, `--compare` reads only the files that this command wrote. Any other archive
in `../dist/0.2.0` (a file or folder whose name ends in .mcpb, .whl, .zip or .tar.gz, for example a
download copied there) is listed as "... not written by this build; not compared" and is never
compared. Other files there are not read at all.

`--compare` compares only the archives that are in both folders. Your build also makes internal
archives that are never published. `--compare` lists them as "not compared"; that is not an error. But
any file or folder whose name ends in .mcpb, .whl, .zip or .tar.gz (upper or lower case) that is only
in the folder with the downloads is an error: "... is only in ...; this build did not make it". So
put only the files of this release in that folder. An older tye-mcp download, GitHub's "Source code"
files of the release (`tye-mcp-0.2.0.zip`, `tye-mcp-0.2.0.tar.gz`) or any other file or folder whose
name ends in .mcpb, .whl, .zip or .tar.gz there makes the result FAIL. Files with other
names (for example .tgz, .tar, .7z or .mcpb.part) are not read at all, so keep the exact file names
of the release. `SHA256SUMS` and `install-links.txt` are only noted ("identical" or "differs") and do
not change the result; check `SHA256SUMS` with the commands in "Check the checksum" above. The last
line, the result of the compare, says `RESULT PASS (compare ... with ...)` only when every compared
entry is the same and none of the errors above was found. The `RESULT PASS` lines before it come
from the build and say nothing about the downloads (step 4 above).

The strongest result is "archive bytes identical": your archive and the download are the same file.
Prefer it. The checksums of the archives themselves match only when the zlib library gives the same
output. Another zlib build (for example zlib-ng) can give other compressed data for identical
contents. Then `RESULT PASS` with "archive bytes differ only in the compressed data" means this: the
names, types, modes and contents of all entries are the same, both archives have the layout above,
and every other byte is the same or follows from the compressed sizes. It is weaker than identical
bytes: the compressed data itself differs, only what it gives is the same. The compressed data can
also hold bytes that no unpacker shows (that line gives the size of both archives), so only "archive
bytes identical" rules out any extra content.

## Run the offline tests

The tests start a fake ty\e on 127.0.0.1 and refuse every other network connection. They never
contact ty\e.

Windows (PowerShell):

```
py -3 -I tests/run_tests.py
```

macOS or Linux (Terminal):

```
python3 -I tests/run_tests.py
```

The last line says `RESULT: PASS` or `RESULT: FAIL`.
