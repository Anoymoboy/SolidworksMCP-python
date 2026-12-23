# docs/readme-install Specification

## Purpose
The README takes a first-time user from nothing to an MCP client connected
to SolidWorks, with one install path and one config per client.
## Requirements
### Requirement: One install path

The README SHALL give one install path: what is needed, cloning this
repository and running `install.ps1`, then how to tell that it worked. No
page SHALL tell a reader to install or start the server with
`uvx solidworks-mcp-python`: that PyPI package is the original project's.

#### Scenario: A first-time user installs the server

- **WHEN** a user with Windows and SolidWorks follows the Quick start section
- **THEN** they clone the repository and run `install.ps1`, which runs setup
- **AND** the section says how to tell that it worked

#### Scenario: A user wants the details

- **WHEN** a user follows the README's link to the docs Installation page
- **THEN** it gives the same clone and `install.ps1` steps, and every setup
  option

### Requirement: One config per client, all launching the server the same way

The README SHALL have one collapsible entry for each of Claude Desktop,
Claude Code, VS Code and LM Studio. Each entry SHALL say where the config
lives, give one config or command, and say how to confirm the client
connected. Every entry SHALL launch the clone's
`.venv\Scripts\solidworks-mcp.exe` with the arguments `--year <year>`, and
the README SHALL say that the year is the installed SolidWorks release.

#### Scenario: A user sets up Claude Desktop

- **WHEN** a user opens the Claude Desktop entry
- **THEN** they see where `claude_desktop_config.json` lives (classic and
  packaged installs), one JSON block to add, and how to confirm the server
  is connected

#### Scenario: The launch is the same for every client

- **WHEN** the four entries are compared
- **THEN** each starts `<repo>\.venv\Scripts\solidworks-mcp.exe --year 2026`

### Requirement: Troubleshooting lives in the docs

Launcher internals and error explanations SHALL be on the docs Installation
page under Troubleshooting, and the README SHALL link there instead of
including them.

#### Scenario: A tool call fails with `invalid_union`

- **WHEN** a user follows the README's troubleshooting link
- **THEN** the docs page explains the error, its cause and the fix

### Requirement: Only tested SolidWorks versions are claimed

The README SHALL name only SolidWorks versions the server has been tested
on as supported. Any other version SHALL be described as untested.

#### Scenario: The version badge

- **WHEN** a visitor reads the README's badges
- **THEN** the SolidWorks badge says it was tested on 2026, not a range

