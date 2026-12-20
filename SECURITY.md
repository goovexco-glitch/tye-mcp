# Security policy

## Supported versions

| Version | Security fixes |
|---|---|
| 0.2.x | yes |
| 0.1.x | no (private builds, never published) |

Security fixes go into the latest MINOR version. They also go into the previous MINOR version for 90
days after a newer one comes out. See [docs/VERSIONING.md](docs/VERSIONING.md).

## Report a problem privately

Send security problems to security@tylellm.com, the address that the public ty\e security page names.
Please do not open a public issue for a security problem.

- Describe the problem and how to repeat it.
- Name the tye-mcp version, the OS and the AI app.
- Add the output of `--diagnose` (see SUPPORT.md) if it helps. It does not show a key that is set
  as the key. It does show the folder settings, so never put the key into a folder setting.
- Never send a real API key, an IP address or a private part. If a key may have leaked, open ty\e
  Settings > API and click Regenerate.

We aim to reply. We will tell you what we found and when a fix ships.

## Scope

This policy covers this client: the tye-mcp server, its launcher, its packages and its documents.
The ty\e servers and the ty\e web app fall under https://tylellm.com/security.

## Threat model in short

- **What tye-mcp protects.** Your API key, the files on your computer, and your network address.
- **The key.** It goes only to the configured ty\e address over verified TLS (TLS 1.2 or newer). Any
  other host needs an explicit setting. Certificate checks cannot be turned off. tye-mcp never writes
  the key to a file or a log.
- **The AI app.** tye-mcp treats tool arguments as untrusted data. It checks them, and it never runs
  commands. Texts from ty\e are passed on as quoted data, not as instructions.
- **Files.** tye-mcp writes only to the output folder and the state folder. File names are cleaned
  and stay ASCII.
- **Your key and your network address.** Local limits are meant to stop an AI app in a loop before
  ty\e blocks your key or your address. They cannot see other programs that use the key or other
  computers.
- **Not covered.** A computer that is already compromised. A proxy or a root certificate that you
  trust and that reads TLS traffic. An AI app that leaks tool results.

## Verify a download

See [docs/VERIFY.md](docs/VERIFY.md) for checksums and for rebuilding from source.
