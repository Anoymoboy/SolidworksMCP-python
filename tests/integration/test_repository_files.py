"""Release and helper files act for this repository, and only on what they own.

The PyPI and MCP-registry names belong to the original project, so a release
here is a GitHub Release. The helper scripts must not touch a client's config
(``solidworks-mcp setup`` does that, with a backup) or hand out a real token.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name

REPO = Path(__file__).resolve().parents[2]


def _read(name: str) -> str:
    return (REPO / name).read_text(encoding="utf-8")


def test_a_release_publishes_to_github_only() -> None:
    workflow = _read(".github/workflows/release.yml")
    jobs = workflow[workflow.index("\njobs:") :]

    assert re.findall(r"^  ([\w-]+):$", jobs, re.M) == ["build", "github-release"]
    assert "gh-action-pypi-publish" not in workflow
    assert "mcp-publisher" not in workflow
    assert not (REPO / "server.json").exists()


def test_the_site_links_to_this_repository() -> None:
    social = _read("mkdocs.yml").split("  social:")[1].split("  generator:")[0]

    assert re.findall(r"link: (\S+)", social) == [
        "https://github.com/Anoymoboy/SolidworksMCP-python"
    ]


def test_the_lock_file_follows_pyproject() -> None:
    """Otherwise ``uv sync --locked`` stops; ``uv lock`` brings it up to date."""
    project = tomllib.loads(_read("pyproject.toml"))["project"]
    packages = tomllib.loads(_read("uv.lock"))["package"]
    locked = next(p for p in packages if p["name"] == project["name"])

    groups = {"": project["dependencies"], **project["optional-dependencies"]}
    wanted = {
        (canonicalize_name(need.name), extra, need.specifier)
        for extra, needs in groups.items()
        for need in map(Requirement, needs)
    }
    found = {
        (
            canonicalize_name(entry["name"]),
            "".join(re.findall(r"extra == '([^']+)'", entry.get("marker", ""))),
            SpecifierSet(entry.get("specifier", "")),
        )
        for entry in locked["metadata"]["requires-dist"]
    }

    assert wanted == found


def test_no_helper_script_writes_a_client_config() -> None:
    writers = [
        script.name
        for script in (REPO / "scripts").glob("*.ps1")
        if re.search(r"mcp\.json|claude_desktop_config", script.read_text("utf-8"))
    ]

    assert writers == []


def test_the_local_ci_container_gets_no_real_token() -> None:
    script = _read("scripts/run-ci-local.ps1")

    assert not re.search(r"\$env:(?:GH_TOKEN|GITHUB\w*)|gh auth token", script)
    assert ".env" in _read(".dockerignore").splitlines()
