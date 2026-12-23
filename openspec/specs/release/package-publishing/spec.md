# release/package-publishing Specification

## Purpose
A tagged version of this server reaches users as a GitHub Release; they
install it from a clone with `install.ps1`. It is not on PyPI or the MCP
Registry: the name `solidworks-mcp-python` there is the original project's.
## Requirements
### Requirement: A version tag makes a GitHub Release

Pushing a tag `v<version>` SHALL create a GitHub Release with that version's
CHANGELOG section and the built files, and SHALL publish nothing anywhere
else. If the tag differs from the version in `pyproject.toml` or the
package's `__version__`, no release SHALL be made.

#### Scenario: Versions disagree

- **WHEN** the tag is `v1.5.0` and `pyproject.toml` still says `1.4.0`
- **THEN** the release fails before building, and nothing is published

### Requirement: The installed command starts the server

The installed `solidworks-mcp` command SHALL start the stdio server, and
`solidworks-mcp setup` SHALL run the guided client setup. `--help` SHALL
list each option with a one-line description and no internal text.

#### Scenario: Help on a fresh machine

- **WHEN** a user runs `.\.venv\Scripts\solidworks-mcp.exe --help`
- **THEN** the output lists `--config`, `--mode`, `--host`, `--port`,
  `--debug` and `--mock`, each with one line of help
- **AND** it contains no `typer.Option` text

### Requirement: The PyPI page shows the README intact

The package description SHALL be the README with every relative image
source and relative link made absolute: images to their raw file on
GitHub, other links to the file on GitHub.

#### Scenario: A demo GIF on PyPI

- **WHEN** the README shows `docs/assets/....gif`
- **THEN** the package description shows it from
  `https://raw.githubusercontent.com/Anoymoboy/SolidworksMCP-python/main/docs/assets/....gif`

