# Support

## Where to ask

- **Questions and bugs:** GitHub Issues at https://github.com/goovexco-glitch/tye-mcp/issues, in
  English or Thai.
- **Account, plan and billing:** https://tylellm.com/contact
- **General contact:** hello@tylellm.com
- **Security problems:** do not open an issue. See [SECURITY.md](SECURITY.md).

Before you ask, read [docs/errors.md](docs/errors.md), [docs/FAQ.md](docs/FAQ.md) and the
troubleshooting page for your system in [docs/troubleshooting](docs/troubleshooting).

## What to post

Post the output of `--diagnose`. It shows the versions, the OS, the folders, the limits and where the
key comes from. It does not show a key that is set as the key (TYE_API_KEY, the key file or the key
field of the extension or plugin), and it writes your home folder as `~`. It does show the folder
settings, so never put the key into a folder setting. It never contacts the network.

Post the `--diagnose` output, not the log line of your AI app.

How to run it:

- From the source on Windows (PowerShell):

  ```
  py -3 -I C:\tye-mcp\src\tye_mcp\tye_mcp_server.py --diagnose
  ```

- From the source on macOS or Linux (Terminal):

  ```
  python3 -I ~/tye-mcp/src/tye_mcp/tye_mcp_server.py --diagnose
  ```

- After the PyPI release only (tye-mcp is not on PyPI yet; until this repository links the PyPI
  project, do not use these): `uvx tye-mcp@0.2.0 --diagnose`, or `tye-mcp --diagnose` after
  `pip install tye-mcp`.

- Claude Desktop extension: the extension log names the server file. On macOS and Linux it names the
  launcher `run_posix.sh`, and `tye_mcp_server.py` is in the same folder; a `tye-mcp:` line with
  `using` and a path names the Python that runs it (your home folder is written as `~`). Run the
  server file with that Python and `--diagnose`, as in the source examples.

A terminal may have other settings than your AI app. So also say how your AI app starts tye-mcp.

## What never to post

- Never post your API key. If you posted it by mistake, open ty\e Settings > API and click
  Regenerate.
- Do not post an IP address.
- If you use a proxy, replace its host name with `PROXY`.
- Do not post private parts or recipes that you want to keep private.
