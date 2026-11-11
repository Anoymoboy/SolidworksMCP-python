<#
.SYNOPSIS
    Switch Claude Code between the original SolidWorks MCP server and this dev copy.

.DESCRIPTION
    Only one server should drive SolidWorks at a time, so this registers exactly
    one of them in Claude Code's user-scope MCP config:

      original  -> "solidworks"      : uvx solidworks-mcp-python (published PyPI release)
      dev       -> "solidworks-dev"  : this repo's .venv\Scripts\solidworks-mcp.exe

    Start a new Claude Code session after switching so it picks up the change.

.EXAMPLE
    sw-mode            # show which server is active
    sw-mode dev        # use this repo's code
    sw-mode original   # back to the published release
#>
param(
    [Parameter(Position = 0)]
    [ValidateSet("original", "dev", "status")]
    [string]$Mode = "status"
)

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$devExe = Join-Path $repoRoot ".venv\Scripts\solidworks-mcp.exe"

$uvx = (Get-Command uvx -ErrorAction SilentlyContinue).Source
if (-not $uvx) { $uvx = Join-Path $env:USERPROFILE ".local\bin\uvx.exe" }

$claude = (Get-Command claude -ErrorAction SilentlyContinue).Source
if (-not $claude) { $claude = Join-Path $env:USERPROFILE ".local\bin\claude.exe" }
if (-not (Test-Path $claude)) { throw "Claude Code CLI not found (looked for $claude)." }

function Invoke-Claude {
    # Windows PowerShell turns a native command's stderr into an error record,
    # which "Stop" makes fatal; judge success by the exit code instead.
    $ErrorActionPreference = "Continue"
    & $claude @args 2>&1 | Out-Null
    return ($LASTEXITCODE -eq 0)
}

function Get-Registered {
    # 'claude mcp get' exits non-zero when the server isn't registered.
    $result = @{}
    foreach ($name in "solidworks", "solidworks-dev") {
        $result[$name] = Invoke-Claude mcp get $name
    }
    return $result
}

function Remove-Server([string]$name) {
    Invoke-Claude mcp remove --scope user $name | Out-Null
}

function Show-Status {
    $reg = Get-Registered
    $active = @($reg.Keys | Where-Object { $reg[$_] })
    switch ($active.Count) {
        0 { Write-Host "No SolidWorks MCP server is registered in Claude Code." -ForegroundColor Yellow }
        1 {
            $label = if ($active[0] -eq "solidworks") { "original (published release)" } else { "dev (this repo)" }
            Write-Host "Active: $label  [$($active[0])]" -ForegroundColor Green
        }
        default { Write-Host "Both servers are registered - run 'sw-mode original' or 'sw-mode dev' to pick one." -ForegroundColor Yellow }
    }
}

switch ($Mode) {
    "status" { Show-Status; return }

    "dev" {
        if (-not (Test-Path $devExe)) {
            throw "Dev server not installed: $devExe`nRun 'uv sync --extra dev --extra test --extra ui' in $repoRoot first."
        }
        Remove-Server "solidworks"
        Remove-Server "solidworks-dev"
        if (-not (Invoke-Claude mcp add --scope user solidworks-dev -- $devExe)) { throw "Registering solidworks-dev failed." }
    }

    "original" {
        if (-not (Test-Path $uvx)) { throw "uvx not found (looked for $uvx)." }
        Remove-Server "solidworks-dev"
        Remove-Server "solidworks"
        if (-not (Invoke-Claude mcp add --scope user solidworks -- $uvx solidworks-mcp-python)) { throw "Registering solidworks failed." }
    }
}

Show-Status
Write-Host "Start a new Claude Code session to use it." -ForegroundColor Cyan
