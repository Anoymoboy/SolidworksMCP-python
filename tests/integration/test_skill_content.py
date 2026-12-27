"""The agent skill and the server instructions name only real tools (spec: agents/usage-skill).

Every backticked snake_case name in the skill files and the instructions must
be a registered tool, an input field of one, an ``error_type``, or one of the
response keys listed below. A tool renamed or removed therefore fails here,
naming the file. A tool that can't run yet (its description starts "Not
available yet") may be named only in ``references/errors-and-limits.md``,
which lists them as such; nowhere else may the skill send an agent to one.

The README and the pages in ``docs/user-guide`` and ``docs/getting-started``
are held to the same rule for names that look like tools: ones that start with
the first word of a registered tool (``create_``, ``sketch_``, ...).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
from fastmcp import FastMCP

from solidworks_mcp.skills import SERVER_INSTRUCTIONS, SKILL_DIR, SKILL_NAME
from solidworks_mcp.tools import register_tools
from solidworks_mcp.tools.error_classifier import (
    DEFAULT_RULES,
    INTERNAL,
    INVALID_INPUT,
    NOT_SUPPORTED,
    OPERATION_FAILED,
)
from solidworks_mcp.tools.support_levels import SUPPORT_LEVELS, SupportLevel

_LIMITS_FILE = "references/errors-and-limits.md"
_NAME = re.compile(r"`([a-z][a-z0-9]*(?:_[a-z0-9]+)+)`")
#: Response keys the skill quotes; they are not input fields or tools.
_RESPONSE_KEYS = {
    # list_faces (face fields and a point_source value)
    "adjacent_faces",
    "area_mm2",
    "axis_point_mm",
    "box_center",
    "box_mm",
    "face_id",
    "half_angle_deg",
    "loop_count",
    "point_on_face_mm",
    "point_source",
    "radius_mm",
    # list_studies
    "fixture_count",
    "load_count",
    # create_study / list_studies / get_study_results
    "body_treatment",
    "reaction_force_n",
    # frequency and buckling results
    "angular_rad_s",
    "critical_load_factor",
    "cumulative_mass_participation",
    "frequency_hz",
    "load_factor",
    "mass_participation",
    "period_s",
    # assembly studies: contacts and connectors (and a contact_type value)
    "axial_n",
    "bending_n_m",
    "connector_count",
    "connector_forces",
    "contact_set_count",
    "no_penetration",
    "shear_n",
    "torque_n_m",
    # set_study_beams / add_load on beams / add_gravity / beam results
    "applied_total_n",
    "beam_stress_mpa",
    "joints_recalculated",
    "von_mises_mpa",
    "von_mises_scope",
    "worst_case",
    # setup controls: mesh_study, remove_study_item, assembly results
    "component_stress",
    "mesh_controls",
    "remeshed_for_new_geometry",
    "mesh_settings_kept",
    "results_stale",
    # drawings: the view outline, the title block reply, the completeness findings
    "outline_mm",
    "not_shown",
    "empty_title_field",
    "model_dimension_not_shown",
    "no_views",
    "view_off_sheet",
    "view_without_dimensions",
    # configurations and equations
    "global_variable",
    # part features: the measured change
    "volume_delta_mm3",
    # every tool: input fields the tool does not have
    "ignored_fields",
    # other tools
    "area_m2",
    "center_mm",
    "direction_flipped",
    "distance_m",
    "error_type",
    "length_m",
    "length_mm",
    "measured_change",
    "system_value",
    "usage_instructions",
    "vba_code",
}

_REPO = Path(__file__).resolve().parents[2]
_READER_PAGES = sorted(
    p.relative_to(_REPO).as_posix()
    for p in (
        _REPO / "README.md",
        *(_REPO / "docs" / "user-guide").rglob("*.md"),
        *(_REPO / "docs" / "getting-started").rglob("*.md"),
    )
)
#: A name in backticks, alone or as a call, and a call in a code example.
_NAMED_OR_CALLED = re.compile(
    r"`([a-z][a-z0-9]*(?:_[a-z0-9]+)+)(?:\([^`]*\))?`"
    r"|await (?:adapter\.)?([a-z][a-z0-9]*(?:_[a-z0-9]+)+)\("
)
#: Names on those pages that start like a tool but aren't one.
_NOT_TOOLS = {
    # response keys and values
    "delete_and_fill",
    "delete_and_patch",
    "fully_defined",
    "fully_reversed",
    "load_code",
    "mesh_control",
    "move_mm",
    "open_butt",
    "open_count",
    "open_edge_count",
    "read_back",
    "read_without_excel",
    "scale_decimal",
    "sketch_mm",
    "split_line",
    # Python functions in the scripting examples
    "create_adapter",
    "export_session",
    "generate_script",
    "get_soc_checkpoint",
    "list_soc_checkpoints",
}

_SKILL_FILES = sorted(
    p.relative_to(SKILL_DIR).as_posix() for p in SKILL_DIR.rglob("*.md")
)


def _field_names(schema: dict[str, Any]) -> set[str]:
    names: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            names.update(node.get("properties", {}))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(schema)
    return names


@pytest.fixture(scope="module")
def tools_by_name() -> dict[str, Any]:
    import asyncio

    from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

    async def collect() -> dict[str, Any]:
        mcp = FastMCP("skill-content")
        await register_tools(mcp, MockSolidWorksAdapter({}), {})
        return {t.name: t for t in await mcp.list_tools()}

    return asyncio.run(collect())


@pytest.fixture(scope="module")
def known_names(tools_by_name: dict[str, Any]) -> set[str]:
    fields: set[str] = set()
    for tool in tools_by_name.values():
        fields |= _field_names(tool.parameters or {})
    error_types = {rule.error_type for rule in DEFAULT_RULES} | {
        INTERNAL,
        INVALID_INPUT,
        NOT_SUPPORTED,
        OPERATION_FAILED,
    }
    return set(tools_by_name) | fields | error_types | _RESPONSE_KEYS


def _unknown(text: str, known: set[str]) -> list[str]:
    return sorted({n for n in _NAME.findall(text) if n not in known})


def _not_a_tool(text: str, tools: set[str], known: set[str]) -> list[str]:
    first_words = {name.split("_")[0] for name in tools}
    named = {a or b for a, b in _NAMED_OR_CALLED.findall(text)}
    return sorted(
        n for n in named - known - _NOT_TOOLS if n.split("_")[0] in first_words
    )


@pytest.mark.parametrize("page", _READER_PAGES)
def test_every_tool_named_in_the_reader_docs_is_real(
    page: str, tools_by_name: dict[str, Any], known_names: set[str]
) -> None:
    text = (_REPO / page).read_text(encoding="utf-8")

    assert _not_a_tool(text, set(tools_by_name), known_names) == [], page


def test_the_reader_docs_check_reports_a_missing_tool() -> None:
    text = "`create_part`, `create_extrude(depth=5)`, `body_count`\nawait add_hole2_x("

    assert _not_a_tool(text, {"create_part", "add_hole"}, {"create_part"}) == [
        "add_hole2_x",
        "create_extrude",
    ]


def test_the_skill_counts_the_planned_tools() -> None:
    planned = sum(s.level is SupportLevel.PLANNED for s in SUPPORT_LEVELS.values())

    assert f"- {planned} tools are planned" in (SKILL_DIR / "SKILL.md").read_text(
        encoding="utf-8"
    )
    assert f"\n{planned} tools are registered but nothing implements them" in (
        SKILL_DIR / _LIMITS_FILE
    ).read_text(encoding="utf-8")


def test_the_skill_does_not_contradict_its_own_tools() -> None:
    """Advice the tools outgrew: shells, face mates, patterned cuts, flow and heat."""

    def text(name: str) -> str:
        page = (SKILL_DIR / name).read_text(encoding="utf-8")
        return " ".join(page.split())

    vba = text("references/vba-fallback.md")
    assert "generate_vba_part_modeling" not in vba  # add_shell, add_fillet
    assert "generate_vba_assembly_mates" not in vba  # add_mate
    assert "Don't use `pattern_circular` on a cut" not in text(
        "references/workflows.md"
    )
    simulation = text("references/simulation.md")
    assert "no external flow, heat transfer" not in simulation
    assert "steady-state thermal studies only" not in simulation
    assert "on this machine" not in simulation


def test_the_skill_files_are_found() -> None:
    assert "SKILL.md" in _SKILL_FILES
    assert _LIMITS_FILE in _SKILL_FILES


@pytest.mark.parametrize("name", _SKILL_FILES)
def test_every_name_in_the_skill_is_real(name: str, known_names: set[str]) -> None:
    text = (SKILL_DIR / name).read_text(encoding="utf-8")

    assert _unknown(text, known_names) == [], name


def test_every_name_in_the_instructions_is_real(known_names: set[str]) -> None:
    assert _unknown(SERVER_INSTRUCTIONS, known_names) == []


@pytest.mark.parametrize("name", [n for n in _SKILL_FILES if n != _LIMITS_FILE])
def test_the_skill_sends_agents_only_to_tools_that_run(
    name: str, tools_by_name: dict[str, Any]
) -> None:
    unavailable = {
        tool_name
        for tool_name, tool in tools_by_name.items()
        if "Not available yet" in (tool.description or "")
    }
    text = (SKILL_DIR / name).read_text(encoding="utf-8")

    assert sorted(set(_NAME.findall(text)) & unavailable) == [], name


def test_the_instructions_send_agents_only_to_tools_that_run(
    tools_by_name: dict[str, Any],
) -> None:
    named = set(_NAME.findall(SERVER_INSTRUCTIONS))

    assert all(
        "Not available yet" not in (tools_by_name[n].description or "")
        for n in named & set(tools_by_name)
    )


def test_skill_md_has_frontmatter_and_stays_short() -> None:
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    front = re.match(r"---\n(.*?)\n---\n", text, re.DOTALL)

    assert front is not None
    assert f"name: {SKILL_NAME}" in front.group(1)
    assert re.search(r"^description: \S.{40,}", front.group(1), re.MULTILINE)
    assert len(text.splitlines()) < 500


def test_the_instructions_stay_short() -> None:
    assert len(SERVER_INSTRUCTIONS) <= 1500


def test_the_unknown_name_check_reports_a_missing_tool() -> None:
    assert _unknown("Call `create_widget` then `create_part`.", {"create_part"}) == [
        "create_widget"
    ]


def test_the_weldment_section_names_the_benchmark_tools() -> None:
    """The usage-skill spec: the weldments section covers benchmark-style frames."""
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    for tool in (
        "create_3d_sketch",
        "add_structural_member",
        "add_3d_arc",
        "get_sketch_lengths",
        "trim_members_to_plane",
        "miter_corner",
        "get_body_mass_properties",
    ):
        assert f"`{tool}`" in text, tool


def test_the_surfacing_section_names_its_tools() -> None:
    """The usage-skill spec: the skill covers surfacing."""
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert "## Surfacing" in text
    for tool in (
        "create_boundary_boss",
        "create_boundary_cut",
        "create_boundary_surface",
        "create_extruded_surface",
        "create_curve_through_points",
        "list_surface_bodies",
    ):
        assert f"`{tool}`" in text, tool


def test_the_simulation_section_teaches_the_frame_workflow() -> None:
    """The usage-skill spec: frames as beams, trusses, blocks, per length, gravity."""
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    for tool in ("set_study_beams", "add_gravity", "add_load", "get_study_results"):
        assert f"`{tool}`" in text, tool
    for phrase in ("truss", "merge_result: false", "per_length", "beam_stress_mpa"):
        assert phrase in text, phrase


def test_the_simulation_section_teaches_frequency_and_buckling() -> None:
    """The usage-skill spec: both study types, the pre-stress load, the checks."""
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    for phrase in (
        'study_type: "frequency"',
        '"buckling"',
        "`modes`",
        "pre-stresses",
        "`critical_load_factor`",
        "frequency_hz",
        "P_cr",
    ):
        assert phrase in text, phrase


def test_the_simulation_section_teaches_assemblies() -> None:
    """The usage-skill spec: component faces, contacts, bolts, pins, forces."""
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    for tool in (
        "add_contact_set",
        "add_bolt_connector",
        "add_pin_connector",
        "list_faces",
        "set_study_material",
    ):
        assert f"`{tool}`" in text, tool
    for phrase in ('"component"', "no_penetration", "connector_forces", "axial_n"):
        assert phrase in text, phrase
