"""The install steps, settings and tool counts in the docs match the program.

These pages are written by hand, so each check here holds one kind of claim to
the code it describes: how the server is installed and started, the
environment variables it reads, and how many tools it has.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections import Counter
from pathlib import Path

import pytest
import typer
from fastmcp import FastMCP

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter
from solidworks_mcp.config import SolidWorksMCPConfig
from solidworks_mcp.server import cli
from solidworks_mcp.tools import register_tools
from solidworks_mcp.tools.support_levels import SUPPORT_LEVELS, SupportLevel
from solidworks_mcp.tools.tool_boundary import tool_family

REPO = Path(__file__).resolve().parents[2]
READMES = ("README.md", "README.es-ES.md")


def _read(page: str) -> str:
    return (REPO / page).read_text(encoding="utf-8")


def _pages(*folders: str) -> list[str]:
    return sorted(
        path.relative_to(REPO).as_posix()
        for folder in folders
        for path in (REPO / folder).rglob("*.md")
    )


@pytest.fixture(scope="module")
def tool_counts() -> Counter[str]:
    """Registered tools per family, the module that defines them."""

    async def collect() -> Counter[str]:
        mcp = FastMCP("docs-match-code")
        await register_tools(mcp, MockSolidWorksAdapter({}), {})
        return Counter(tool_family(tool.fn) for tool in await mcp.list_tools())

    return asyncio.run(collect())


# --- installing and starting the server -------------------------------------


@pytest.mark.parametrize("page", [*READMES, *_pages("docs")])
def test_no_page_starts_the_original_projects_package(page: str) -> None:
    """``solidworks-mcp-python`` on PyPI is another project's release."""
    commands = re.findall(
        r"(?:uvx|pip install|pipx install|uv tool install) +solidworks-mcp[\w-]*"
        r'|"command": "uvx"',
        _read(page),
    )

    assert commands == [], page


@pytest.mark.parametrize("page", [*READMES, *_pages("docs/getting-started")])
def test_setup_pages_give_only_options_the_server_has(page: str) -> None:
    """An option after ``solidworks-mcp.exe`` or in a client's args must exist."""
    app = typer.Typer()
    app.command()(cli)
    options = {
        option for param in typer.main.get_command(app).params for option in param.opts
    }
    text = _read(page)
    given: set[str] = set()
    for args in re.findall(r"solidworks-mcp\.exe((?: +--?[\w-]+(?: \d+)?)+)", text):
        given.update(re.findall(r"--[\w-]+", args))
    for entry in re.findall(r'solidworks-mcp\.exe",\s*"args": (\[[^\]]*\])', text):
        given.update(arg for arg in json.loads(entry) if arg.startswith("--"))

    assert given <= options, page
    assert "--real" not in text, f"{page}: the server has no --real option"


# --- settings ---------------------------------------------------------------


@pytest.mark.parametrize("page", [*READMES, *_pages("docs")])
def test_every_setting_in_the_docs_is_read_by_the_program(page: str) -> None:
    """A variable is read by name, or sets the config field it is named after."""
    fields = {f"SOLIDWORKS_MCP_{f.upper()}" for f in SolidWorksMCPConfig.model_fields}
    code = "\n".join(
        path.read_text(encoding="utf-8")
        for folder in ("src", "tests")
        for path in (REPO / folder).rglob("*.py")
        if path != Path(__file__)
    )
    named = set(re.findall(r"SOLIDWORKS_MCP_[A-Z][A-Z_]*[A-Z]", _read(page)))

    assert sorted(n for n in named - fields if n not in code) == [], page


# --- tool counts ------------------------------------------------------------

#: Overview categories that aren't named after one module.
_CATEGORY_FAMILIES = {
    "configurations": ("configurations", "design_tables"),
    "server": ("server_admin",),
}


def _expected(category: str, counts: Counter[str]) -> int:
    family = category.lower().removesuffix(" tools").replace(" ", "_")
    return sum(counts[name] for name in _CATEGORY_FAMILIES.get(family, (family,)))


def test_the_overview_counts_every_category(tool_counts: Counter[str]) -> None:
    text = _read("docs/user-guide/tools-overview.md")
    cards = re.findall(
        r"^- :[^*\n]*\*\*([^*]+)\*\*\n(?:(?!^- ).*\n)*?"
        r" +\[\*\*(\d+) tools? available",
        text,
        re.M,
    )
    rows = re.findall(r"^\| \*\*([^*]+)\*\* \| (\d+) \|", text, re.M)

    for listed in (cards, rows):
        assert {name: int(n) for name, n in listed} == {
            name: _expected(name, tool_counts) for name, _ in listed
        }
        assert sum(int(n) for _, n in listed) == tool_counts.total()


#: README table rows and the modules each one covers.
_README_ROWS = {
    "Parts and features": ("modeling", "part_features"),
    "Sketching": ("sketching",),
    "Drawings": ("drawing", "drawing_analysis", "drawing_automation"),
    "Simulation": ("simulation",),
    "Surfacing": ("surfacing",),
    "Sheet metal": ("sheet_metal",),
    "Weldments": ("weldments",),
    "Engineering data": ("engineering_data",),
    "Analysis and checks": ("analysis",),
    "Configurations and design tables": ("configurations", "design_tables"),
    "Files and exchange": ("file_management", "export"),
    "Macros, VBA and server": (
        "automation",
        "macro_recording",
        "server_admin",
        "template_management",
        "vba_generation",
    ),
    "SolidWorks API lookup": ("docs_discovery",),
}


def test_the_readme_table_counts_every_tool(tool_counts: Counter[str]) -> None:
    rows = re.findall(r"^\| \*\*([^*]+)\*\* \| (\d+) \|", _read("README.md"), re.M)

    assert {name: int(n) for name, n in rows} == {
        name: sum(tool_counts[family] for family in families)
        for name, families in _README_ROWS.items()
    }
    assert sum(int(n) for _, n in rows) == tool_counts.total()


@pytest.mark.parametrize(
    ("page", "pattern"),
    [
        ("README.md", r"MCP%20tools-(\d+)-"),
        ("README.md", r"\*\* (\d+) tools across"),
        ("mkdocs.yml", r"automation with (\d+) tools"),
        ("docs/index.md", r"\*\*(\d+) Tools\*\*"),
        ("docs/index.md", r"- (\d+) tools across"),
        ("docs/index.md", r"Registered (\d+) SolidWorks tools"),
        ("docs/index.md", r"all (\d+) registered tools"),
        ("docs/user-guide/tools-overview.md", r"provides (\d+) specialized tools"),
        ("docs/user-guide/tools-overview.md", r"\*\*Total: (\d+) Tools\*\*"),
        ("docs/getting-started/installation.md", r"Registered (\d+) SolidWorks tools"),
        ("docs/getting-started/quickstart.md", r"Registered (\d+) SolidWorks tools"),
        (
            "docs/getting-started/vscode-mcp-setup.md",
            r"Registered (\d+) SolidWorks tools",
        ),
        ("src/solidworks_mcp/__init__.py", r"^(\d+) tools for SolidWorks"),
        ("src/solidworks_mcp/server.py", r"This server provides (\d+) tools"),
    ],
)
def test_the_total_is_the_registered_total(
    page: str, pattern: str, tool_counts: Counter[str]
) -> None:
    found = re.findall(pattern, _read(page), re.M)

    assert found == [str(tool_counts.total())], page


def test_the_readme_counts_the_stable_tools() -> None:
    stable = sum(s.level is SupportLevel.STABLE for s in SUPPORT_LEVELS.values())
    text = _read("README.md")

    assert re.findall(r"real%20SolidWorks-(\d+)-", text) == [str(stable)]
    assert re.findall(r"(\d+) tools are marked \*stable\*", text) == [str(stable)]


# --- examples ---------------------------------------------------------------


def test_the_quickstart_bracket_cuts_its_holes_where_the_plate_is() -> None:
    """The Top Plane's sketch y is model -z, so holes drawn there missed it."""
    code = next(
        block
        for block in re.findall(
            r"```python\n(.*?)```",
            _read("docs/getting-started/quickstart.md"),
            re.DOTALL,
        )
        if "create_cut_extrude" in block
    )

    assert set(re.findall(r'create_sketch\("([^"]+)"\)', code)) == {"Front Plane"}
    centres = re.findall(r"add_circle\((\d+), (\d+), 2\.5\)", code)
    assert centres == [("10", "15"), ("40", "15")]
    for call in ("create_extrusion", "create_cut_extrude"):
        name = re.search(rf"(\w+) = await adapter\.{call}\(", code)
        assert name, f"{call}: its result is not kept"
        assert f"if not {name.group(1)}.is_success:" in code, call


def test_the_tutorial_gives_the_sketch_axes_their_signs() -> None:
    text = _read("docs/getting-started/tutorials/u-joint-assembly-build.md")
    rows = re.findall(
        r"^\| (Top|Front|Right) \| World (\S+) \| World (\S+) \|", text, re.M
    )

    assert rows == [("Top", "X", "-Z"), ("Front", "X", "Y"), ("Right", "-Z", "Y")]
