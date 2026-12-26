# Platform and Connectivity

This guide explains how to run SolidWorks MCP when your day-to-day workflow is Linux/WSL but real SolidWorks automation must run on Windows.

## Mental Model

- SolidWorks + COM bridge live on Windows.
- Your editor, tests, docs, and most development can run on Linux/WSL.
- Linux/WSL clients connect to the Windows-hosted MCP server in remote HTTP mode.

## Typical Setup Patterns

| Pattern | Works for tests/docs | Works for real SolidWorks automation |
| --- | --- | --- |
| Windows only | Yes | Yes |
| WSL/Linux only | Yes | No |
| WSL/Linux dev + Windows host server | Yes | Yes |
| Linux container only | Yes | No |

## Start Server on Windows Host

Remote mode needs a key, which every client sends. Without one (or with one shorter than 16 characters) the server says how to set it and stops.

=== "Windows (PowerShell)"
    ```powershell
    $env:SOLIDWORKS_MCP_API_KEY = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
    $env:SOLIDWORKS_MCP_API_KEY   # shows the key: the client needs it
    .\.venv\Scripts\python.exe -m solidworks_mcp.server --mode remote --host 0.0.0.0 --port 8000
    ```

The variable lasts as long as that PowerShell window. Allow the port in the Windows firewall for the network the client is on.

For local use on the Windows machine itself, clients start the server over stdio instead. Run `.\install.ps1`, and its setup step connects your clients (see the [Installation guide](../getting-started/installation.md)). Open SolidWorks before a client starts the server.

!!! warning "Mock mode"
    With `--mock`, the server answers with simulated data and never touches
    SolidWorks. Leave it out for live automation.

## Connect From Linux / WSL Client

Remote clients (including Linux/WSL machines) connect to `http://<windows-host-ip>:8000/mcp` and send the key with every request, as the header `Authorization: Bearer <key>`. For Claude Code:

```bash
claude mcp add --transport http --scope user solidworks http://<windows-host-ip>:8000/mcp --header "Authorization: Bearer <key>"
```

| Reply | Cause |
| --- | --- |
| 401 | The key is missing or wrong. |
| 404 | The address does not end in `/mcp`. |
| 421 | The client used a host name the server does not know. Start it with `SOLIDWORKS_MCP_ALLOWED_HOSTS=<name>` (several with commas), or use the IP address. |
| `rate_limited` | More than 60 tool calls in a minute. Raise `SOLIDWORKS_MCP_RATE_LIMIT_PER_MINUTE`. |

!!! warning "Trusted networks only"
    Anyone with the key can use every tool: run macros, and read, write and
    delete files as the Windows user the server runs as. The connection is plain
    HTTP, so the key can be read on the way. Don't open the port to the internet.
    [Security Architecture](architecture.md#4-security-architecture) lists what
    the server checks and how to leave tools out.

## Verify SolidWorks Is Actually Reachable

Run these checks on Windows where SolidWorks is installed.

=== "Windows (PowerShell)"
    ```powershell
    .\.venv\Scripts\python.exe -c "import win32com.client; print('win32com import OK')"
    .\.venv\Scripts\python.exe -c "import win32com.client as w; app=w.Dispatch('SldWorks.Application'); print('SldWorks COM dispatch OK')"
    ```

If COM dispatch fails:

1. Launch SolidWorks manually once, then try again.
2. Ensure you are using Windows Python (not WSL Python) for this check.
3. Reinstall/repair `pywin32` inside the active environment.

## Container Notes

Containers are useful for:

- Running tests in mock mode
- Linting and docs builds
- CI pipelines

Containers are not sufficient by themselves for real SolidWorks automation because COM and SolidWorks are Windows-native.

## Recommended Beginner Workflow

1. Install and open SolidWorks on Windows.
2. Install repo dependencies and run the server on Windows.
3. Develop and run most tests on Linux/WSL.
4. For real CAD verification, call the Windows-hosted server.
