Do not ask the user for the ty\e API key and do not create the key file. Ask the user to create ~/.tye/api_key themselves in a text editor (docs/install/other-hosts.md), and use only its path.

# Install tye-mcp in Cline

tye-mcp is a local MCP server. It designs solid CAD parts with ty\e and saves them as STEP files.

tye-mcp is also on PyPI (https://pypi.org/project/tye-mcp/). GooveXCo publishes that project from
this repository. This guide uses the source form of step 3, because it needs only Python.

## 1. Check Python

Run `python3 --version` (Windows: `py -3 --version`). Python must be 3.10 or newer. If it does not
work, ask the user to install Python 3.10 or newer (docs/python.md), then stop.

## 2. The user creates the key file

Ask the user to do this themselves. Do not do it for them, and do not ask to see the key.

- Windows: create the folder `%USERPROFILE%\.tye`, then save the key with Notepad as
  `%USERPROFILE%\.tye\api_key` ("Save as type: All files").
- macOS or Linux: `mkdir -p ~/.tye`, then `nano ~/.tye/api_key`, then `chmod 600 ~/.tye/api_key`.

Wait until the user says that the file exists.

## 3. Add the server to cline_mcp_settings.json

Get `tye_mcp-0.2.0.tar.gz` and `SHA256SUMS` from https://github.com/goovexco-glitch/tye-mcp/releases
and check the file (docs/VERIFY.md). Unpack it with `tar -xf tye_mcp-0.2.0.tar.gz`. Keep the folder
`src/tye_mcp` as it is: the `guide` folder stays next to `tye_mcp_server.py`.

Find the full path of Python with `python3 -c "import sys; print(sys.executable)"` (Windows:
`py -3 -c "import sys; print(sys.executable)"`). Use it in place of FULL_PATH_TO_PYTHON, and the full
path of the unpacked folder tye_mcp-0.2.0 in place of FULL_PATH_TO. In JSON, write each backslash
twice, or use forward slashes. Merge this entry into "mcpServers":

```json
{
  "mcpServers": {
    "tye": {
      "command": "FULL_PATH_TO_PYTHON",
      "args": ["-I", "FULL_PATH_TO/src/tye_mcp/tye_mcp_server.py"],
      "env": {"TYE_API_KEY_FILE": "~/.tye/api_key"},
      "disabled": false,
      "autoApprove": []
    }
  }
}
```

## 4. Restart

Restart the MCP servers in Cline, or restart the editor.

## 5. Test

Call tye_recipe_guide with topic "overview". The answer starts with the heading "Overview". This
test sends nothing to ty\e. Then tell the user that tye_build_step sends the recipe and the key to
https://tylellm.com, and only when they ask for a build.
