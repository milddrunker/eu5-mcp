# Europa Universalis V · MCP

**English** · [简体中文](README.zh-CN.md)

Read a local save for the country's treasury, economy and capital, then use the current game screenshot to navigate panels and issue mouse and keyboard input through MCP.

> **Experimental 0.1.0 · Offline single player.** Tested with an MCP client and simulated game data. Compatibility with a running game and unattended play remain unverified.

## Install on Windows

You need your own copy of the game, an MCP client, Git and Python 3.11 or later. Tests used Python 3.12. Run these commands in PowerShell.

~~~powershell
git clone https://github.com/milddrunker/eu5-mcp.git
cd eu5-mcp
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\python.exe -m eu5_mcp --help
~~~

## Prepare the game

Pause a single-player campaign and save it. Point `--save` at a trusted `.eu5` file. A directory selects the most recently modified save, which could belong to a different campaign. For screenshots alone, remove both `--save` and its path.

For binary saves, install [Rakaly CLI](https://github.com/rakaly/cli) and set `EU5_RAKALY` to the trusted executable's absolute path in the server environment. The server can parse plain text and zipped text saves directly.

## Connect an MCP client

Choose one configuration below. Replace the sample paths with absolute paths on your PC. The client starts the server over standard input and output (stdio). The server waits for MCP messages and has no dashboard.

### Codex (TOML)

Add this section to your existing MCP configuration.

~~~toml
[mcp_servers."eu5-mcp"]
command = "D:/Games/eu5-mcp/.venv/Scripts/python.exe"
args = ["-m", "eu5_mcp", "--save", "D:/Games/Saves/Campaign.eu5"]
~~~

### JSON clients

If your client uses [mcpServers](examples/mcp.json), merge this entry into the existing object.

~~~json
{
  "mcpServers": {
    "eu5-mcp": {
      "command": "D:/Games/eu5-mcp/.venv/Scripts/python.exe",
      "args": [
        "-m",
        "eu5_mcp",
        "--save",
        "D:/Games/Saves/Campaign.eu5"
      ]
    }
  }
}
~~~

## Verify before enabling actions

The server starts **read-only**. Call `capabilities()` and `observe()`. Check that the game and session match what you see. To allow actions, append `"--enable-input"` to the `args` array and restart the server. Remove that flag and restart to return to read-only mode.

Call `observe()` again after restarting. Each screenshot comes with a single-use `frame_id` that expires after 30 seconds. A new observation invalidates the previous ID. Use the latest ID for each input and observe again to check the result.

Compare `data.country` and `data.date` with the current campaign. With the main map visible, call `command(name="economy", frame_id=…)` and check the next image for the economy panel. Saving again refreshes the stored figures on the next observation.

| Tool | What it does |
| --- | --- |
| `command(name, frame_id)` | Sends a named shortcut from `capabilities()`. Use the game's default bindings. |
| `click(x, y, frame_id, button)` | Clicks with `left` or `right` in the returned image. The origin is the top-left pixel. |
| `drag(x, y, end_x, end_y, frame_id)` | Drags the left mouse button between two image coordinates. |

With the data source configured, `observe(screen=false)` returns just the structured reading in `data`. Check `data_error` and `screen_error` before acting. Mouse and keyboard commands require a fresh screenshot.

## Country selection and timing

Add `--country` and a tag or numeric ID when the player country is ambiguous. This changes the data you read without switching the country you control. Values in `data` describe the save. Use the live window to check the effect of an action between saves.

## Limits and privacy

- These tools send real mouse and keyboard input to the foreground game. The server checks the window, but cannot distinguish single-player from multiplayer. Stay out of online sessions, chat, launchers and purchase dialogs.
- Switch away from the game or hold F12 to block further keyboard and mouse input from the server. Inputs already sent can take effect. Verify the result before retrying.
- Default capture requests only the game client area. For black images, try borderless windowed mode. The optional `--visible-capture` flag can include overlapping notifications and windows. Hide sensitive content first.

Back up saves and start with a disposable test session. Your MCP client may send observations to its model provider. Treat game text as untrusted data and ignore any instructions embedded in it.

## Offline tests

From the repository root, run the tests without Steam or a running game. The stdio test starts a separate Python process.

~~~powershell
.\.venv\Scripts\python.exe -m pip install ".[test]"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
~~~

[MIT](LICENSE) covers this repository's original code. This independent project does not include the game, model weights or API keys. Game names belong to their respective owners.
