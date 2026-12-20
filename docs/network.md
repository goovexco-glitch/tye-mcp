# Network: proxies, certificates and limits

tye-mcp makes one kind of network request: POST https://tylellm.com/cad/step, when you ask for a
build. This page explains proxies, certificates and the limits that protect your API key and your
network address.

## Direct connection (default)

By default tye-mcp connects directly to tylellm.com on port 443. It does not use the proxy settings of
your computer unless you ask for it. If the computer has a proxy setting and a build cannot connect,
the error names that proxy and says how to use it.

## HTTPS proxy

Set TYE_PROXY in the AI app config, or the "HTTPS proxy" field of the extension or the plugin.

| Value | What tye-mcp does |
|---|---|
| empty or `off` | Connects directly. |
| `env` | Uses the HTTPS_PROXY variable (or https_proxy). Hosts in NO_PROXY connect directly. |
| `system` | Uses the proxy settings of the computer: the variables first, then the Windows or macOS settings. |
| `http://host:port` | Uses this proxy. The port is required. |
| `http://user:password@host:port` | Uses this proxy with a user name and password. |

Notes:

- Use the `http://` address of the proxy, even for secure sites. tye-mcp asks the proxy for a tunnel
  (CONNECT). The connection to ty\e stays encrypted end to end. The proxy sees the name and port
  (tylellm.com:443), the program name and version (User-Agent tye-mcp/0.2.0) and encrypted data. It
  also sees your proxy user name if you set one.
- An `https://` proxy address is not supported. Some guides, for example the Claude Code network
  page, show `https://` proxy addresses. For tye-mcp, use the proxy's `http://` address instead.
- PAC files, automatic proxy discovery (WPAD), SOCKS, NTLM and Kerberos are not supported.
- tye-mcp never shows the proxy user name or password. Logs and errors show only `http://host:port`.

## Certificates

tye-mcp checks the certificate of tylellm.com on every connection. There is no setting to turn this
off.

If the check fails, tye-mcp stops before it sends anything. The error starts with `[UNREACHABLE]` and
says "The key was not sent."

### If an error says that a connection is intercepted

Something between your computer and tylellm.com is reading secure connections.

- On a home or public network, do not add certificates. Use another network.
- On a managed work network, ask your IT team. Only they can give you the right root certificate.

### TYE_CA_FILE: only for a managed work network

Some companies inspect secure connections with their own root certificate. Then set TYE_CA_FILE (the
"Extra CA certificates" field) to a PEM file with that root certificate.

Rules:

- Use only a root certificate that your IT team gives you.
- Never use a certificate from a website, an e-mail, a chat or an AI answer.
- On a home or public network, never add a certificate. Use another network.

Whoever holds the certificate you add can read your key. A proxy that inspects TLS and that your
computer trusts can read the key too.

The file adds to the trusted certificates of Python. It must be a PEM file of 1 MiB or less, with at
least one certificate. The log line shows `tls: +N CA` when it loaded.

OpenSSL also reads the variables SSL_CERT_FILE and SSL_CERT_DIR. tye-mcp does not set them, but they
change which certificates Python trusts.

### Missing certificate list

- macOS with python.org Python: run Install Certificates.command in the Python folder under
  Applications. Or use Homebrew Python. See [python.md](python.md).
- Linux: install or update the ca-certificates package.
- Windows: run Windows Update, then try again.

## IPv6 and slow networks

tye-mcp tries the addresses of tylellm.com in the order your system gives them. It waits up to 15
seconds for each address. A broken IPv6 route can make a build slow, or end it with `[UNREACHABLE]`.
If that happens, try another network.

ty\e runs in one region in Asia. From far regions, a build can take a few seconds longer. The build
budget (55 seconds by default) includes this time.

## Shared addresses and the block

ty\e counts failed requests per API key when it accepts the key. If many requests made with your key
fail, ty\e blocks that key for a while. Requests with a refused, malformed or missing key are counted
per network address.

If many requests from your network address fail, ty\e blocks that address for a while. The block also
stops the ty\e web app on that network. It affects everyone who shares the address, for example an
office, a school or a mobile network. tye-mcp pauses its own builds before this can happen from your
computer. It cannot see other computers.

A block of the address gives the error `[ADDRESS_BLOCKED]` with a time. A block of the key gives
`[KEY_BLOCKED]` with a time. Do not retry before that time.

## Limits on your computer

tye-mcp keeps these limits for all AI apps on your computer that use the same state folder:

- one build at a time;
- at least 3 seconds between builds;
- at most 20 builds in any 10 minutes;
- a pause of 10 minutes after 3 failed builds in a row, or after 5 failures among the last 10;
- a longer pause each time it pauses again without a success in between: the pause doubles, up to 5
  hours;
- failed requests at most 40% of the requests in the last 24 hours (10 failures are always
  allowed);
- a stop after 30 failed builds in a row, for up to 7 days ([errors.md](errors.md#paused_local));
- after ty\e refuses a key (401 or 403), that key is not sent again for 10 minutes;
- after 3 failed connections in a row, a wait of 60 seconds;
- a reply of at most 32 MiB, at least 1 GB of free disk space, and at most 2 GiB of STEP files a
  day.

A recipe with check errors is never sent. The guide, the checker and the list still work during a
pause.

The state folder is in [configuration.md](configuration.md). On Windows, the app-package build of
Claude Desktop may keep its own copy of the limits. See
[troubleshooting/windows.md](troubleshooting/windows.md).

An AI app can run more than one tye-mcp at once: Claude Desktop ran two in a check on 2026-12-20.
They use the same state folder, so they keep the limits together, and one build at a time holds for
both. Each waits at most 5 seconds for the lock of the state folder. If one waits longer, its log
says `state.lock is busy for more than 5 s; continuing without it`. That one change of the limits is
then made without the lock, so a change that the other tye-mcp made at the same moment can be lost.
At that moment either tye-mcp can also read the limits as empty and save them. That resets the
local limits file: a pause, the refused keys, the count of failed builds and the build counts start
again from zero. Both then work with the reset limits. No build is lost and no file is damaged. A
fix is planned for 0.2.1. On Windows, one of them
can also keep its limits in memory until it starts again. Its log then says
`limits are kept in memory for this process only`. Until it starts again, it shares neither the
limits nor the one build at a time. The wait of more than 5 seconds was seen only in tests where two
processes changed the limits without a pause, on a busy computer.
