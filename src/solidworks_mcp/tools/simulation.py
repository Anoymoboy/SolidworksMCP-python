"""Simulation tools: SOLIDWORKS Simulation linear static studies on the active part.

Set up, run and read a static study - material, fixtures, loads, mesh, solve,
results - with faces named by `list_faces` ids or points on them. Units are N,
MPa (N/mm2) and mm. Every tool calls a real adapter method
(``adapters/solidworks/simulation.py``); the mock adapter's numbers are a
simple estimate for tests, not engineering results.
"""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP
from pydantic import Field

from ..adapters.base import AdapterResult, SolidWorksAdapter
from ..adapters.solidworks import simulation as _sim
from .input_compat import CompatInput
from .tool_boundary import (
    normalize_input,
    require_capability,
    require_success,
    with_tool_boundary,
)

_STUDY_FIELD = Field(
    default=None,
    description="Study name; the active study when omitted (create_study makes "
    "its study active)",
)
_FACES_DESCRIPTION = (
    "Faces to act on: each a face_id from list_faces (e.g. 'pr1:...') or a "
    "point [x, y, z] in mm on the face. All must resolve, or nothing is added."
)


class CreateStudyInput(CompatInput):
    """Input schema for creating a study.

    Attributes:
        name (str): Study name.
        study_type (str): Analysis type (static).
    """

    name: str = Field(description="Name for the new study, e.g. 'Static 1'")
    study_type: str = Field(
        default="static", description="Analysis type: 'static' (linear static)"
    )

    def model_post_init(self, __context: Any) -> None:
        self.name = _sim.validate_study_name(self.name)
        self.study_type = _sim.normalize_study_type(self.study_type)


class SetStudyMaterialInput(CompatInput):
    """Input schema for a study's material.

    Attributes:
        material_name (str): Exact library material name.
        database (str | None): Material library.
        study (str | None): Study name.
    """

    material_name: str = Field(
        min_length=1,
        description="Exact library name, e.g. 'AISI 1020' or 'Cast Carbon Steel'; "
        "find it with list_available_materials",
    )
    database: str | None = Field(
        default=None,
        description="Material library; every library is searched when omitted",
    )
    study: str | None = _STUDY_FIELD


class AddFixtureInput(CompatInput):
    """Input schema for a fixture.

    Attributes:
        faces (list[str | list[float]]): Face ids or mm points.
        fixture_type (str): Fixture type (fixed or immovable).
        study (str | None): Study name.
    """

    faces: list[str | list[float]] = Field(description=_FACES_DESCRIPTION)
    fixture_type: str = Field(
        default="fixed",
        description="'fixed' (default): no translation or rotation; 'immovable': "
        "no translation, rotation free. They differ only on shells (sheet metal, "
        "surfaces); use the one the problem names",
    )
    study: str | None = _STUDY_FIELD

    def model_post_init(self, __context: Any) -> None:
        self.faces = _sim.validate_faces(self.faces)
        self.fixture_type = _sim.normalize_fixture_type(self.fixture_type)


class AddLoadInput(CompatInput):
    """Input schema for a load.

    Attributes:
        faces (list[str | list[float]]): Face ids or mm points.
        load_type (str): force or pressure.
        value (float): N (force, total) or MPa (pressure).
        direction (str): normal, or a reference plane's name (force only).
        reverse (bool): Flip the direction.
        study (str | None): Study name.
    """

    faces: list[str | list[float]] = Field(description=_FACES_DESCRIPTION)
    load_type: str = Field(
        description="'force' (total newtons over all the faces) or 'pressure' "
        "(MPa = N/mm2 on each face)"
    )
    value: float = Field(
        description="Positive size of the load: N for a force, MPa for a pressure"
    )
    direction: str = Field(
        default="normal",
        description="'normal' pushes into each face; for a force, a reference "
        "plane's name (e.g. 'Top Plane') acts along that plane's normal",
    )
    reverse: bool = Field(
        default=False, description="Flip the direction (pull instead of push)"
    )
    study: str | None = _STUDY_FIELD

    def model_post_init(self, __context: Any) -> None:
        self.faces = _sim.validate_faces(self.faces)
        self.load_type, self.value, self.direction = _sim.normalize_load(
            self.load_type, self.value, self.direction
        )


class MeshStudyInput(CompatInput):
    """Input schema for meshing a study.

    Attributes:
        quality (str): high or draft.
        element_size_mm (float | None): Element size.
        study (str | None): Study name.
    """

    quality: str = Field(
        default="high", description="'high' (default, 10-node elements) or 'draft'"
    )
    element_size_mm: float | None = Field(
        default=None,
        description="Global element size in mm; SOLIDWORKS' default when omitted",
    )
    study: str | None = _STUDY_FIELD

    def model_post_init(self, __context: Any) -> None:
        self.quality = _sim.normalize_quality(self.quality)
        self.element_size_mm = _sim.validate_element_size(self.element_size_mm)


class StudyInput(CompatInput):
    """Input schema naming a study.

    Attributes:
        study (str | None): Study name.
    """

    study: str | None = _STUDY_FIELD


def _success(result: AdapterResult[Any], message: str) -> dict[str, Any]:
    return {
        "status": "success",
        "message": message,
        "data": result.data,
        "execution_time": result.execution_time,
    }


def _faces_text(data: dict[str, Any]) -> str:
    faces = data.get("faces") or []
    kinds = ", ".join(str(f.get("surface")) for f in faces)
    return f"{len(faces)} face(s) ({kinds})"


async def register_simulation_tools(
    mcp: FastMCP, adapter: SolidWorksAdapter, config: dict[str, Any]
) -> int:
    """Register the SOLIDWORKS Simulation tools with FastMCP.

    Args:
        mcp (FastMCP): The MCP server.
        adapter (SolidWorksAdapter): Adapter used by every tool.
        config (dict[str, Any]): Server configuration (unused).

    Returns:
        int: Number of tools registered.
    """
    mcp = with_tool_boundary(mcp)

    def _supports(method: str) -> None:
        require_capability(
            adapter,
            method,
            f"The active adapter does not support {method}; nothing was done.",
        )

    @mcp.tool()
    async def create_study(input_data: CreateStudyInput) -> dict[str, Any]:
        """Create a SOLIDWORKS Simulation linear static study on the active part and make it the active study.

        The first step of a simulation: then `set_study_material`, `add_fixture`,
        `add_load`, `mesh_study`, `run_study` and `get_study_results`; `list_studies`
        shows what a study has. Loads the Simulation add-in if it is not loaded (a
        few seconds the first time). Needs: an open part and a licence that includes
        Simulation. Changes: adds a study. Returns: `data` with `name`, `study_type`
        and `material` (the part's, or null).

        Args:
            input_data: The study. `name` is required; `study_type` is 'static'.

        Returns:
            dict[str, Any]: The study created.
        """
        input_data = normalize_input(input_data, CreateStudyInput)
        _supports("create_study")
        result = await adapter.create_study(input_data.name, input_data.study_type)
        require_success(result, context="Failed to create the study")
        return _success(result, f"Created static study {input_data.name!r}")

    @mcp.tool()
    async def set_study_material(input_data: SetStudyMaterialInput) -> dict[str, Any]:
        """Apply a library material to a simulation study's bodies and to the part, and report its strength data.

        Use it right after `create_study`, before `add_fixture` and `add_load`, when
        the part has no material or the problem names one. It also sets the part's
        material; a study keeps the material the part had when it was created, so
        `set_material` alone does not reach an existing study. Find exact names with
        `list_available_materials`. Needs: an open part with a study. Changes: the
        study's and the part's material. Returns: `data` with `material`,
        `database`, `elastic_modulus_mpa`, `poisson_ratio` and `yield_strength_mpa`.

        Args:
            input_data: The material. `material_name` is required; `database` and
                `study` (the active one) are optional.

        Returns:
            dict[str, Any]: The material applied.
        """
        input_data = normalize_input(input_data, SetStudyMaterialInput)
        _supports("set_study_material")
        result = await adapter.set_study_material(
            input_data.material_name, input_data.database, input_data.study
        )
        require_success(result, context="Failed to set the study material")
        data = result.data or {}
        return _success(
            result,
            f"Study {data.get('study')!r} uses {data.get('material')} "
            f"(E = {data.get('elastic_modulus_mpa')} MPa)",
        )

    @mcp.tool()
    async def add_fixture(input_data: AddFixtureInput) -> dict[str, Any]:
        """Restrain faces of the active part in a simulation study (a fixed or immovable fixture).

        Pick the faces with `list_faces` first (e.g. the bolt-hole cylinders) and pass
        their `face_id`s, or points on them in mm. `fixture_type` 'fixed' also stops
        rotation; 'immovable' stops translation only, which changes the answer on a
        shell model (sheet metal), so match the problem. Every face is checked before
        anything is added. Needs: an open part with a study. Changes: adds a fixture.
        Returns: `data` with `name`, `fixture_type` and `faces` (`face_id`, `surface`,
        `area_mm2` each) - check they are the faces you meant.

        Args:
            input_data: The fixture. `faces` is required; `fixture_type`
                ('fixed' or 'immovable') defaults to 'fixed' and `study` to the
                active one.

        Returns:
            dict[str, Any]: The fixture added.
        """
        input_data = normalize_input(input_data, AddFixtureInput)
        _supports("add_fixture")
        result = await adapter.add_fixture(
            input_data.faces, input_data.fixture_type, input_data.study
        )
        require_success(result, context="Failed to add the fixture")
        data = result.data or {}
        verb = "Made immovable" if data.get("fixture_type") == "immovable" else "Fixed"
        return _success(result, f"{verb} {_faces_text(data)}")

    @mcp.tool()
    async def add_load(input_data: AddLoadInput) -> dict[str, Any]:
        """Add a force (N) or a pressure (MPa) on faces of the active part in a simulation study.

        A force is the total over all the faces, pushing into each (`direction`
        'normal') or along a reference plane's normal (e.g. 'Top Plane' = +Y); a
        pressure pushes into each face. `reverse` pulls instead. Pick faces with
        `list_faces`. Needs: an open part with a study. Changes: adds a load.
        Returns: `data` with `name`, `load_type`, `value`, `units`, `direction`,
        `reverse` and `faces` (`face_id`, `surface`, `area_mm2`).

        Args:
            input_data: The load. `faces`, `load_type` and `value` are required;
                `direction` ('normal'), `reverse` (off) and `study` are optional.

        Returns:
            dict[str, Any]: The load added.
        """
        input_data = normalize_input(input_data, AddLoadInput)
        _supports("add_load")
        result = await adapter.add_load(
            input_data.faces,
            input_data.load_type,
            input_data.value,
            input_data.direction,
            input_data.reverse,
            input_data.study,
        )
        require_success(result, context="Failed to add the load")
        data = result.data or {}
        return _success(
            result,
            f"Added a {data.get('value')} {data.get('units')} {data.get('load_type')} "
            f"on {_faces_text(data)}",
        )

    @mcp.tool()
    async def mesh_study(input_data: MeshStudyInput | None = None) -> dict[str, Any]:
        """Mesh a simulation study's part with solid elements, at the default or a given element size.

        Optional: `run_study` meshes with the defaults (high quality, default size)
        when there is no mesh. Mesh explicitly to choose a size or draft quality, or
        to see node and element counts before solving. Needs: an open part with a
        study. Changes: the study's mesh. Returns: `data` with `quality`,
        `element_size_mm`, `node_count` and `element_count`.

        Args:
            input_data: Optional: `quality` ('high'), `element_size_mm` (default
                size) and `study` (the active one).

        Returns:
            dict[str, Any]: The mesh made.
        """
        input_data = normalize_input(input_data or MeshStudyInput(), MeshStudyInput)
        _supports("mesh_study")
        result = await adapter.mesh_study(
            input_data.quality, input_data.element_size_mm, input_data.study
        )
        require_success(result, context="Failed to mesh the study")
        data = result.data or {}
        return _success(
            result,
            f"Meshed {data.get('node_count')} nodes / {data.get('element_count')} "
            f"elements at {data.get('element_size_mm')} mm ({data.get('quality')})",
        )

    @mcp.tool()
    async def run_study(input_data: StudyInput | None = None) -> dict[str, Any]:
        """Solve a simulation study, meshing it first with the defaults if it has no mesh.

        Refuses a study without a material, a fixture or a load, naming what is
        missing. Then read the answer with `get_study_results`. Needs: an open part
        with a set-up study. Changes: the study's results. Returns: `data` with
        `study`, `solve_seconds` and `meshed_with_defaults`.

        Args:
            input_data: Optional: `study` (the active one).

        Returns:
            dict[str, Any]: The solve.
        """
        input_data = normalize_input(input_data or StudyInput(), StudyInput)
        _supports("run_study")
        result = await adapter.run_study(input_data.study)
        require_success(result, context="Failed to run the study")
        data = result.data or {}
        mesh = (
            " (meshed with the defaults first)"
            if data.get("meshed_with_defaults")
            else ""
        )
        return _success(
            result,
            f"Solved {data.get('study')!r} in {data.get('solve_seconds')} s{mesh}",
        )

    @mcp.tool()
    async def get_study_results(input_data: StudyInput | None = None) -> dict[str, Any]:
        """Read a solved simulation study's key results: displacement (mm), von Mises stress (MPa), factor of safety.

        Use it after `run_study`. Compare the numbers with a quick hand estimate
        before reporting them: a wrong face gives a plausible but wrong answer.
        Needs: an open part with a solved study. Read-only. Returns: `data` with
        `displacement_mm` (`max_resultant` and min/max of `ux`, `uy`, `uz`, each
        `{value, node}`), `von_mises_mpa` (`min`, `max`) and `factor_of_safety`
        (`min`, `criterion`).

        Args:
            input_data: Optional: `study` (the active one).

        Returns:
            dict[str, Any]: The results.
        """
        input_data = normalize_input(input_data or StudyInput(), StudyInput)
        _supports("get_study_results")
        result = await adapter.get_study_results(input_data.study)
        require_success(result, context="Failed to read the study results")
        data = result.data or {}
        top = (data.get("displacement_mm") or {}).get("max_resultant") or {}
        stress = ((data.get("von_mises_mpa") or {}).get("max") or {}).get("value")
        return _success(
            result,
            f"Max displacement {top.get('value')} mm; max von Mises {stress} MPa",
        )

    @mcp.tool()
    async def list_studies() -> dict[str, Any]:
        """List the active part's simulation studies and how far each is set up.

        Check a study before `run_study`: its material, fixture and load counts, mesh
        and whether it has results. Never loads the Simulation add-in (without it the
        list is empty and `simulation_loaded` is false). Needs: an open part.
        Read-only. Returns: `data` with `studies` (`name`, `study_type`, `active`,
        `material`, `fixture_count`, `load_count`, `meshed`, `node_count`,
        `element_count`, `has_results`), `active_study` and `simulation_loaded`.
        """
        _supports("list_studies")
        result = await adapter.list_studies()
        require_success(result, context="Failed to list the studies")
        data = result.data or {}
        return _success(
            result,
            f"{len(data.get('studies') or [])} study(ies); active: "
            f"{data.get('active_study')}",
        )

    return 8
