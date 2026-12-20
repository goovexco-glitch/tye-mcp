# Error codes

Every error result of a tye-mcp tool starts with a code in square brackets, for example
`[RATE_LIMITED]`. The codes are stable; see [VERSIONING.md](VERSIONING.md). The text after the code is
in English. Your AI app can explain it in your language.

This page is for people. The AI app reads a shorter list in the recipe guide (topic errors).

## Tool error codes

| Code | What happened | What to do |
|---|---|---|
| RECIPE_INVALID | The recipe has errors. The checker found them, or ty\e answered 400, 413 or 422 with a list of fields. A sheet-metal feature with `dxf` true also gives this code, because the reply is not a STEP file. | Fix what the message names, check the recipe again, then build. |
| BUILD_FAILED | ty\e could not build the recipe (HTTP 422 with a build message). The checker had passed, so the cause is most likely the geometry. | Fix the feature that the message points to. Do not build the same recipe again and again. |
| OP_NOT_ALLOWED | ty\e refused one operation for this account (HTTP 403 that names a tier or an authorised organisation). The key is fine. | Remove the operation that the message names. |
| ACCOUNT_NOT_ELIGIBLE | The key is real, but the account has no API access now (HTTP 403 about the plan). The ty\e API needs a Pro or Max plan, or an organisation account with API access (Business, Science or Security). | The same key works again once access is restored. No new key is needed. tye-mcp waits 10 minutes before it sends that key again. |
| AUTH_EXPIRED | ty\e did not accept the key (HTTP 401). The key is wrong or was regenerated, or the account is not active. This is never about the plan. | Enter the current key from ty\e Settings > API. tye-mcp does not send the refused key again for 10 minutes. A changed key is used at once. |
| NO_KEY | No API key is set. | Set the key in the settings of your AI app; see the install page. The AI app never needs to see the key; do not paste it into the chat. |
| KEY_FORMAT | The key does not look like a ty\e key (it starts with gx_), or the key file cannot be read. | Check the key file: one line, only the key. On Windows, check that Notepad did not add .txt to the name. |
| BUSY | Another build is running on your computer, ty\e is busy (HTTP 503), or the checker has too much work. | Wait for the other build, then try again. |
| RATE_LIMITED | Builds came too fast: the local gap or the 10-minute limit, or a rate limit of ty\e (HTTP 429). | Wait for the time in the message. |
| QUOTA_DAILY | The daily limit of your plan is reached (HTTP 429). Later builds are refused until the time in the message. | Wait until the time in the message. |
| ADDRESS_BLOCKED | ty\e blocked requests from your network address (HTTP 429). See [ADDRESS_BLOCKED](#address_blocked). | Do not retry before the time in the message. |
| KEY_BLOCKED | ty\e blocked your API key for a while (HTTP 429), because many requests made with it failed. See [KEY_BLOCKED](#key_blocked). | Do not retry before the time in the message. Fix the cause first. |
| CONFIG_INVALID | A setting is wrong: the ty\e address, the proxy, the CA file or the output folder. | Fix the setting that the message names. See [configuration.md](configuration.md). |
| INVALID_ARGUMENT | The tool was called with wrong arguments, an unknown guide topic, a build inside a JSON-RPC batch, or a batch of checks over 512 KiB. | The AI app must change the call. The same call gives the same answer. |
| INSTALL_BROKEN | A file of the installed package is missing (a guide file). | Install tye-mcp again. |
| PAUSED_LOCAL | tye-mcp paused building on your computer after failed builds. See [PAUSED_LOCAL](#paused_local). | Wait for the time in the message, and fix the cause. |
| UNREACHABLE | tye-mcp could not reach ty\e: name lookup, connection, proxy or certificate. The key was not sent. See [UNREACHABLE](#unreachable). | Check the network. See [network.md](network.md). |
| TIMEOUT | The build took longer than the build budget (55 seconds by default). | Simplify the recipe. Raise TYE_BUILD_TIMEOUT_S only if your AI app waits longer. |
| OUTPUT_UNWRITABLE | tye-mcp could not write to the output folder. When the folder check fails, nothing is sent. | See the message, then [troubleshooting](troubleshooting/windows.md) for your system. Or choose another folder. |
| DISK_LIMIT | Less than 1 GB of disk space is free, or tye-mcp already saved 2 GiB of STEP files today. | Free some disk space, or wait until tomorrow. |
| UPSTREAM_ERROR | ty\e answered with another error (for example HTTP 500 or 507), or the reply was not a STEP file, or it was too big. | Try again later. If it stays, report it ([../SUPPORT.md](../SUPPORT.md)). |

## PAUSED_LOCAL

tye-mcp pauses its own builds to help keep your API key and your network address from being blocked.
It cannot see other programs that use the key or other computers. There are three kinds of pause:

- **Failures in a row.** After 3 failed builds in a row, or 5 failures among the last 10, building
  pauses for 10 minutes. Each further pause without a success in between doubles, up to 5 hours.
- **Error budget.** Failed requests must stay at or below 40% of the requests in the last 24 hours.
  Building opens again as old requests leave that window.
- **Long-run stop.** After 30 failed builds in a row, building stops. The stop ends 7 days after the
  last failure. A success resets the count.

The guide and the checker still work during a pause. Use the time to fix the recipe, the key or the
plan.

A person can end the long-run stop early, after fixing the cause. Delete the file `longrun.json` in
the state folder:

- Windows: `%LOCALAPPDATA%\tye-mcp\longrun.json`
- macOS: `~/Library/Application Support/tye-mcp/longrun.json`
- Linux: `~/.local/state/tye-mcp/longrun.json`, or `$XDG_STATE_HOME/tye-mcp/longrun.json` when
  XDG_STATE_HOME is set to an absolute path

If you set TYE_STATE_DIR, the file is in that folder. The log line names the state folder. On
Windows, Claude Desktop may keep it inside its package folder; see
[troubleshooting/windows.md](troubleshooting/windows.md).

Delete the file yourself. Do not ask an AI app to do it.

## ADDRESS_BLOCKED

ty\e counts failed requests per API key when it accepts the key. Requests with a refused, malformed or
missing key, and the ty\e web app, are counted per network address.

If many requests from your network address fail, ty\e blocks that address for a while. The block also
stops the ty\e web app on that network. It affects everyone who shares the address, for example an
office, a school or a mobile network. tye-mcp pauses its own builds before this can happen from your
computer. It cannot see other computers.

Do not retry before the time in the message.

## KEY_BLOCKED

If many requests made with your API key fail, ty\e blocks that key for a while. The block is on the
key, not on your network address. Failed requests of other programs that use the same key count too.

tye-mcp pauses its builds until the time in the message. The pause is kept in the state folder, so
other AI apps on your computer that use the same state folder wait too. Do not retry before that time.
Fix the cause first, for example the recipe that keeps failing.

## UNREACHABLE

The message names the cause. In every case the key was not sent, and the failure does not count as a
failed build.

| Cause | What to do |
|---|---|
| Name lookup (DNS) failed | Check the internet connection, the VPN or the DNS settings. |
| Connection refused or no route | A firewall or a network that needs a proxy can cause this. See [network.md](network.md). |
| No answer within 15 seconds | Check the firewall and the proxy. |
| The proxy asks for a sign-in | Put the user name and password in the proxy address: `http://user:password@host:port`. |
| The proxy refused the connection | Ask your IT team, or check the proxy address. |
| Date and time | Check the date and time of your computer. |
| Intercepted connection | On a home or public network, do not add certificates; use another network. On a managed work network, see [network.md](network.md). |
| Missing certificate list | macOS: run Install Certificates.command, or use Homebrew Python. Linux: install ca-certificates. Windows: run Windows Update. |
| Wrong certificate name | The certificate does not match tylellm.com. Use another network. |

After 3 such failures in a row, tye-mcp waits 60 seconds before the next try.

## Checker codes (tye_check_recipe)

tye_check_recipe checks a recipe on your computer. It never uses the network. Errors must be fixed
before a build. Warnings may be fine.

| Code | Kind | Meaning |
|---|---|---|
| C-ACTION | error | The action of the recipe block must be solid. |
| C-AXIS | error | An axis is not "x", "y" or "z". |
| C-BLOCK | error | The recipe text needs exactly one tye-cmd block. |
| C-BOOL-2 | error | A boolean (fuse, cut, common) needs two inputs. |
| C-EMPTY | error | The recipe has no features. |
| C-FEAT | error | A feature is not a JSON object. |
| C-FORMULA | error | A formula uses a name that is not in vars. |
| C-GEN-AXIS | error | A generator does not take an axis. |
| C-HOLESTD-CBORE | error | A counterbore for a size without data. Use hole with cboreDia and cboreDepth. |
| C-HOLESTD-CSK | error | A countersink needs cskDia. |
| C-HOLESTD-SIZE | error | The size is not in the ISO table. |
| C-HOLESTD-TYPE | error | Unknown holeStd type. |
| C-IMPELLER-FIT | error | The impeller blades do not fit on the hub. |
| C-INPUT-FWD | error | An input names a feature that is not built yet. |
| C-INPUT-RANGE | error | An input index is out of range. |
| C-INPUT-TYPE | error | An input does not name a feature. |
| C-INPUTS | error | inputs is not an array. |
| C-JSON | error | The block is not valid JSON. |
| C-MAX | error | More than 300 features. |
| C-MOD-FIRST | error | A modifier cannot be the first feature. |
| C-MOD-NOINPUT | error | A modifier must name its input. |
| C-MOD-SEL | error | A face or edge id needs inputs. |
| C-NOPICK | error | Fillet, chamfer or shell needs picked faces or edges, which /cad/step does not have. |
| C-NUM | error | A value is NaN or Infinity. |
| C-OP | error | A feature has no op name. |
| C-OP-IMPORT | error | import cannot be used in a recipe. |
| C-OP-UNKNOWN | error | The op is not known. |
| C-PARAMS | error | params is not an object. |
| C-PATTERN-CUT | error | A pattern of a hole or cut copies the drilled body. |
| C-PATTERN-TIP | error | A pattern cannot use "tip". |
| C-PLANE | error | Unknown extrude plane. |
| C-POINTS | error | A profile needs 3 or more [x, y] points. |
| C-POS-SIZE | error | A size or count is 0 or less. |
| C-REQ | error | A required parameter is missing. |
| C-SELECTOR | error | A face or edge id cannot be used here. |
| C-SHEET-BENDS | error | N sheet-metal panels need N-1 bends. |
| C-SHEET-DXF | error | sheetMetal with dxf true returns DXF, not STEP. |
| C-SIZE | error | The request body is over 512 KiB. |
| C-TAP-PLANE | error | A tapped holeStd on onPlane with cx or cy is built at the plane origin. |
| C-TAP-TOP | error | A tapped holeStd cannot be placed by top. |
| C-VARS | error or warning | vars is not an object (error), or a vars value is not a number (warning). |
| C-VARS-KEY | error | A vars name is not a plain identifier while formulas are used. |
| C-CORNER-R | warning | cornerR was cut to fit. |
| C-CUT-SIGN | warning | cutExtrude on onPlane with a positive depth may remove nothing. |
| C-EXTRA-KEY | warning | A feature key that is not sent (only op, params, inputs and label are sent). |
| C-HEAVY | warning | This op can take minutes in ty\e and may pass the build budget. |
| C-LARGE | warning | A value is over 10000 mm. Lengths are millimetres. |
| C-MBD | warning | mbd in the block is not sent. |
| C-MOD-TIP | warning | A modifier acts on the previous feature. |
| C-OP-UNDOC | warning | The op is not in the guide. |
| C-PARAM-UNKNOWN | warning | The op does not read this parameter; it is often a misspelling. |
| C-PATTERN-REWRITE | warning | ty\e turns a patterned hole about the world Z axis. |
| C-POS | warning | A value should be greater than 0. |
| C-REQ-HINT | warning | A parameter that the guide normally gives is missing. |
| C-TORUS-RT | warning | The torus tube radius is given only as r1. |
| C-UNUSED | warning | A body is not used by any later feature. It may come out as a separate body. |
