# Data facts: what tye-mcp sends and stores

This page lists facts about the data of tye-mcp. The ty\e privacy notice covers what ty\e does with
the data it receives: https://tylellm.com/privacy

## What is sent, and when

tye-mcp sends data only when your AI app calls tye_build_step. It sends it to one address:
https://tylellm.com/cad/step. The other three tools never use the network.

A build sends:

- the recipe: `features` (each with `op`, `params`, `inputs` and `label` only), `name` (the base file
  name) and `vars` (only when the recipe has them);
- your API key, in the `Authorization` header;
- the User-Agent `tye-mcp/0.2.0`;
- standard HTTP headers for the content type;
- your IP address, as part of the connection.

It does not send the chat, file paths or anything else on your computer. There is no telemetry.

With a proxy (TYE_PROXY), the proxy sees the name and port (tylellm.com:443) and the program name and
version (User-Agent tye-mcp/0.2.0). It also sees your proxy user name if you set one, the time and the
amount of data. It does not see the recipe or the key, because the connection stays encrypted. A
proxy that inspects TLS and that your computer trusts can read everything, including the key. See
[network.md](network.md).

## Your API key

Your API key stays on your computer. tye-mcp sends it only to https://tylellm.com, and only when you
ask for a build. The AI app never needs to see the key; do not paste it into the chat. If someone
else may have your key, open ty\e Settings > API and click Regenerate. The old key stops working at
once.

tye-mcp never writes the key to a file. Where the key is kept depends on how you installed tye-mcp:

- Claude Desktop extension: in the extension settings, stored the way Claude Desktop stores sensitive
  settings.
- Claude Code plugin: in your system's secure credential store.
- Other AI apps: in the key file that you created, or in the secret store of the app.

After ty\e refuses a key, tye-mcp uses a salted fingerprint of it for 10 minutes. The next build after
that removes it. The fingerprint is not the key and cannot be turned back into it.

## What your AI app sees

Your AI app sees the tool results, including the file path, which can contain your user name. Your
AI app may send them to its own provider. The results also hold the file size, a checksum, the ty\e
address and error texts. They never hold the key.

## What is stored on your computer

| What | Where | Why |
|---|---|---|
| STEP files | The output folder (default: tye-parts in your Documents folder) | Your parts |
| `.tye-mcp-builds.jsonl` | The output folder | The list for tye_list_builds: time, name, size and checksum |
| `limits.json`, `ledger.json`, `longrun.json` and lock files | The state folder | Counters and timestamps for the limits, and the key fingerprint after a refused key |

The state folder is `%LOCALAPPDATA%\tye-mcp` on Windows, `~/Library/Application Support/tye-mcp` on
macOS and `~/.local/state/tye-mcp` on Linux, unless TYE_STATE_DIR is set. On Linux, an absolute
XDG_STATE_HOME gives `$XDG_STATE_HOME/tye-mcp`. On Windows, Claude Desktop may keep a second state
folder inside its package folder. The log line names the folder in use; see
[troubleshooting/windows.md](troubleshooting/windows.md).

If OneDrive, iCloud or another service syncs the output folder, the STEP files and the list go there
too. To avoid this, choose an output folder outside the synced folders.

## What ty\e keeps

When you open a file with Import STEP in ty\e, ty\e keeps a copy in your ty\e account for your other
devices. The ty\e privacy notice covers what ty\e keeps from a build request.

## Delete your data

1. **STEP files.** Delete the output folder, or single files in it. Delete `.tye-mcp-builds.jsonl`
   too.
2. **State folder.** Delete the state folder. tye-mcp creates it again at the next build.
3. **Key.** Remove the key from the settings of your AI app, or delete the key file
   (`~/.tye/api_key`).
4. **Key leak.** If someone else may have your key, open ty\e Settings > API and click Regenerate.
5. **Data at ty\e.** See the ty\e privacy notice: https://tylellm.com/privacy
