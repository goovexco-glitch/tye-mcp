# Questions and answers

## Who can use tye-mcp?

Anyone with a ty\e API key. The ty\e API needs a Pro or Max plan, or an organisation account with API
access (Business, Science or Security). tye-mcp works wherever ty\e plans are sold. Prices are shown
in Thai baht (THB).

## What does it cost?

tye-mcp itself is free. Builds use your ty\e account. Whether builds count toward the daily limits of
your plan is not confirmed yet. This answer will be updated.

## Which AI apps can use it?

Any AI app that can start a local MCP server: Claude Desktop, Claude Code, Cursor, VS Code, Gemini
CLI, Codex and others. See [install/other-hosts.md](install/other-hosts.md). Only Claude Desktop on
Windows 11 has been tested with tye-mcp 0.2.0 so far. The others are not tested yet; see
[compatibility.md](compatibility.md).

ChatGPT and Claude on the web or on a phone cannot start programs on your computer, so they cannot
use tye-mcp. On the ChatGPT desktop app, see the Codex snippet (not tested).

## Does it work offline?

Partly. The guide (tye_recipe_guide), the checker (tye_check_recipe) and the list of builds
(tye_list_builds) work offline. A build (tye_build_step) needs the internet, because ty\e builds the
part.

## Can I give sizes in inches?

Yes. The AI app converts them to millimetres (1 in = 25.4 mm). Lengths that tye-mcp sends to ty\e
(/cad/step) are always millimetres, with decimals down to 0.001 mm (1 micrometre), and the STEP files
carry millimetre units. CAD programs convert them on import. For inch screws, the AI app uses a plain
hole with the diameter in millimetres.

## Can a part have a name in Thai, Chinese or another script?

Yes. File names stay in Latin letters, so every program can open them. A name in another script
becomes a short code, for example `part_1a2b3c4d`. For a readable name, ask for Latin letters.

## How do I open the file?

In ty\e, use Import STEP in the CAD workspace (File > Import STEP...) and pick the file. It opens as
one solid feature. The drawing and the feature tree work, but its dimensions are not editable. It
replaces the part that is open, and ty\e keeps a copy for your other devices. Do not drag the file
onto the window: that shows only a display mesh and attaches the file to the chat.

Any CAD program that reads STEP (AP214) can open the file too.

## Where does my data go?

Only to https://tylellm.com/cad/step, and only when you ask for a build. See [DATA.md](DATA.md).

## We share one network. Can tye-mcp get it blocked?

ty\e counts failed requests per API key when it accepts the key. If many requests made with your key
fail, ty\e blocks that key for a while, not your network address.

Requests with a refused, malformed or missing key are counted per network address. If many requests
from your network address fail, ty\e blocks that address for a while. The block also stops the ty\e
web app on that network. It affects everyone who shares the address, for example an office, a school
or a mobile network. tye-mcp pauses its own builds before this can happen from your computer. It
cannot see other computers. See [network.md](network.md).

## Is my copy genuine?

Get tye-mcp only from these places:

- the GitHub repository https://github.com/goovexco-glitch/tye-mcp and its releases,
- the PyPI project tye-mcp linked from that repository (https://pypi.org/project/tye-mcp/),
- the MCP Registry name com.tylellm/tye-mcp,
- and links on https://tylellm.com.

tye-mcp 0.2.0 is on GitHub, on PyPI and in the MCP Registry. GooveXCo publishes the PyPI project
https://pypi.org/project/tye-mcp/ from this repository. Its wheel and sdist are the same files as on
the GitHub release page. GooveXCo also publishes the MCP Registry entry com.tylellm/tye-mcp from
server.json in this repository
(https://registry.modelcontextprotocol.io/v0.1/servers/com.tylellm%2Ftye-mcp/versions/latest). The
entry names the same PyPI package and the same .mcpb file, with its SHA-256 checksum.

Check the SHA-256 checksum of a download before you install (docs/VERIFY.md). See
[VERIFY.md](VERIFY.md).

## Which languages does it speak?

These documents are in English. You can ask your AI app in any language. Tool names, error codes and
file paths stay in English.

## How do I remove it?

Remove the extension or the plugin in your AI app, or delete its config entry. Then delete the data
folders if you want. The steps are in [DATA.md](DATA.md) and in the
[quick start](../QUICKSTART.md#remove-tye-mcp-and-its-data).
