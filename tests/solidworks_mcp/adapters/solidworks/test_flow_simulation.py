"""Flow Simulation projects (``flow_simulation``), pure and over a fake API.

The fakes follow the 2026-12-06 probe (com-api-pitfalls #84): the documented
API's methods are called and its properties read; parameters are found by
``Type``; faces are taken from the selection; a solve needs the rebuild first.
"""

from __future__ import annotations

import sys
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import flow_simulation as fs
from solidworks_mcp.adapters.solidworks import part_features

PATH = r"C:\work\pipe.SLDPRT"

# ---- pure helpers ------------------------------------------------------------------


def test_call_reads_properties_and_calls_methods() -> None:
    class _Obj:
        Name = "P"

        def Twice(self, x: int) -> int:  # noqa: N802
            return 2 * x

    assert fs.call(_Obj(), "Name") == "P"
    assert fs.call(_Obj(), "Twice", 4) == 8


def test_requests() -> None:
    assert fs.project_name(" Pipe ") == "Pipe"
    assert fs.product_year("33.1.0") == "2025"
    assert fs.boundary_request("Inlet Velocity", 1) == {
        "condition": "inlet_velocity",
        "code": 2,
        "param": 19,
        "unit": "m/s",
        "role": "inlet",
        "value": 1.0,
        "temperature_k": None,
    }
    assert (
        fs.boundary_request("environment_pressure", 1e5, 350)["temperature_k"] == 350.0
    )
    assert fs.goal_request("volume-flow")["calculate"] is None
    assert fs.goal_request("velocity")["calculate"] == "average"
    assert fs.goal_request("static pressure", "Bulk Average")["calculate"] == (
        "bulk_average"
    )
    for fn, args, message in (
        (fs.project_name, (3,), "name must be"),
        (fs.product_year, ("x",), "Cannot tell the SOLIDWORKS version"),
        (fs.boundary_request, ("suction", 1), "condition must be one of"),
        (fs.boundary_request, ("inlet_velocity", True), "above 0 \\(m/s\\)"),
        (fs.boundary_request, ("static_pressure", 0), "above 0 \\(Pa\\)"),
        (fs.boundary_request, ("static_pressure", float("nan")), "above 0"),
        (fs.boundary_request, ("inlet_velocity", 1, 0), "from 1 to 5000 K"),
        (fs.boundary_request, ("inlet_velocity", 1, True), "from 1 to 5000 K"),
        (fs.goal_request, ("vorticity",), "parameter must be one of"),
        (fs.goal_request, ("mass_flow", "average"), "leave calculate out"),
        (fs.goal_request, ("velocity", "median"), "calculate must be one of"),
        (fs.template_path, (5, "2025"), "template must be"),
    ):
        with pytest.raises(ValueError, match=message):
            fn(*args)


def test_template_path() -> None:
    folder = r"C:\ProgramData\COSMOS Applications\Flow Simulation 2025\template"
    assert fs.template_path(None, "2025") == folder + r"\internal_water.fwp"
    assert fs.template_path("air.fwp", "2025") == folder + r"\air.fwp"
    assert fs.template_path(r"D:\t\gas", "2025") == r"D:\t\gas.fwp"


def test_units_and_missing() -> None:
    assert fs.unit_of("SG Volume Flow Rate 3") == "m^3/s"
    assert fs.unit_of("SG Mass Flow Rate 1") == "kg/s"
    assert fs.unit_of("SG Average Static Pressure 1") == "Pa"
    assert fs.unit_of("SG Av Velocity 2") == "m/s"
    assert fs.unit_of("SG Av Temperature (Fluid) 1") == "K"
    assert fs.unit_of("Equation Goal 1") is None
    assert fs.missing_for_run(["inlet_velocity", "environment_pressure"], 1) == []
    missing = fs.missing_for_run(["inlet_velocity"], 0)
    assert "a pressure opening" in missing[0] and "a goal" in missing[1]


def test_nik_dispatches_the_documented_api(monkeypatch: pytest.MonkeyPatch) -> None:
    client = SimpleNamespace(Dispatch=lambda name: f"dispatch {name}")
    monkeypatch.setitem(sys.modules, "win32com", SimpleNamespace(client=client))
    monkeypatch.setitem(sys.modules, "win32com.client", client)

    assert fs._nik() == "dispatch NIKCommonApi2.BaseApiObject"


# ---- fake Flow Simulation API ------------------------------------------------------


class _Param:
    def __init__(self, kind: int, value: float = 0.0, code: int = 0) -> None:
        self.Type = kind
        self.Value = value
        self.LongValue = 0
        self.code = code
        self.drift = 0.0

    def SetValue(self, value: float) -> int:  # noqa: N802
        self.Value = value + self.drift
        return self.code

    def SetLongValue(self, value: int) -> int:  # noqa: N802
        self.LongValue = value
        return self.code


class _Enum:
    def __init__(self, items: list[Any]) -> None:
        self.items = list(items)
        self.i = 0

    def Reset(self) -> None:  # noqa: N802
        self.i = 0

    def Next(self) -> Any:  # noqa: N802
        if self.i >= len(self.items):
            return None
        self.i += 1
        return self.items[self.i - 1]


class _Listing:
    def __init__(self, params: dict[int, _Param] | None) -> None:
        self.params = params

    def EnumParameters(self) -> Any:  # noqa: N802
        return None if self.params is None else _Enum(list(self.params.values()))


class _Topology:
    def __init__(self, taken: int = 1) -> None:
        self.taken = taken
        self.codes: list[int] = []

    def UpdateReferenciesFromSelection(self, code: int) -> int:  # noqa: N802
        self.codes.append(code)
        return self.taken

    def GetReferencesNames(self) -> tuple[str, ...]:  # noqa: N802
        return ("Revolve1//Face<5>",)


class _Goal:
    def __init__(self) -> None:
        self.codes = [0, 0]
        self.set: list[tuple[str, int]] = []

    def SetParameter(self, code: int) -> int:  # noqa: N802
        self.set.append(("parameter", code))
        return self.codes[0]

    def SetValueToCalculate(self, code: int) -> int:  # noqa: N802
        self.set.append(("calculate", code))
        return self.codes[1]


class _Feature:
    def __init__(self, kind: int) -> None:
        self.Type = kind
        self.Name = ""
        kinds = {2: (41, 19, 18, 17, 9, 24, 25, 10), 3: (42, 21, 22)}.get(kind)
        self.params: dict[int, _Param] | None = (
            {p: _Param(p) for p in kinds} if kinds else None
        )
        self.topology = _Topology()
        self.goal: _Goal | None = _Goal() if kind == 12 else None
        self.listing: Any = "auto"

    def GetInterface(self, name: str) -> Any:  # noqa: N802
        if name == "IParametrizedFeature":
            return _Listing(self.params) if self.listing == "auto" else self.listing
        if name == "ITopologyBasedFeature":
            return self.topology
        return self.goal


class _Handler:
    def __init__(self, project: _Project) -> None:
        self.project = project

    def LoadLastResults(self) -> None:  # noqa: N802
        return None

    def GetGoalsCalculationResults2(self) -> Any:  # noqa: N802
        if self.project.results is None:
            raise RuntimeError("no results")
        return _Results([_GoalResult(*row) for row in self.project.results])


class _GoalResult:
    def __init__(self, name: str, value: float, service: bool) -> None:
        self.row = (name, value, service)

    def GetGoalName(self) -> str:  # noqa: N802
        return self.row[0]

    def GetLastCalculatedValue(self) -> float:  # noqa: N802
        return self.row[1]

    def IsServiceGoal(self) -> bool:  # noqa: N802
        return self.row[2]


class _Results:
    def __init__(self, goals: list[_GoalResult]) -> None:
        self.goals = goals

    def GetGoalsEnum(self) -> _Enum:  # noqa: N802
        return _Enum(self.goals)


class _StrParam:
    def __init__(self, kind: int, value: str = "") -> None:
        self.Type, self.value = kind, value

    def SetStringValue(self, value: str) -> int:  # noqa: N802
        if not value.startswith("Pre-Defined\\Metals\\"):
            return 2
        self.value = value
        return 0

    def GetStringValue(self) -> tuple[int, str]:  # noqa: N802
        return (0, self.value)


class _Material:
    def __init__(self) -> None:
        self.params: list[Any] | None = [_StrParam(32), _Param(33)]

    def EnumParameters(self) -> _Enum | None:  # noqa: N802
        return None if self.params is None else _Enum(self.params)


class _Holder:
    """A settings object whose parameters come through GetInterface."""

    def __init__(self, params: dict[int, Any] | None) -> None:
        self.params = params

    def GetInterface(self, name: str) -> Any:  # noqa: N802
        return _Listing(self.params)


class _Project:
    def __init__(self, name: str) -> None:
        self.Name = name
        self.GlobalInitialConditions = _Holder(
            {9: _Param(9, 101325.0), 10: _Param(10, 293.2)}
            | {k: _Param(k) for k in (11, 12, 13)}
        )
        mesh = _Param(7)
        mesh.LongValue = 3
        self.GlobalMeshSettings = _Holder({7: mesh})
        self.EnableHeatTransferInSolids = False
        self.material = _Material()
        self.features: list[_Feature] = []
        self.add_ok = True
        self.solves = True
        self.why = ""
        self.results: list[tuple[str, float, bool]] | None = None
        self.next: list[_Feature] = []

    @property
    def DefaultSolidMaterial(self) -> _Material | None:  # noqa: N802
        """Only there while conduction is on, as live."""
        return self.material if self.EnableHeatTransferInSolids else None

    def CreateTemporaryFeature(self, kind: int) -> _Feature:  # noqa: N802
        return self.next.pop(0) if self.next else _Feature(kind)

    def AddTemporaryFeature(self, feature: _Feature) -> bool:  # noqa: N802
        if not self.add_ok:
            return False
        count = len(self.features) + 1
        feature.Name = f"{'Boundary' if feature.Type == 2 else 'SG Goal'} {count}"
        self.features.append(feature)
        return True

    def EnumFeatures(self) -> _Enum:  # noqa: N802
        return _Enum(self.features)

    def Solve2(self, *args: bool) -> bool:  # noqa: N802
        if self.solves:
            self.results = [
                ("SG Average Static Pressure 1", 101325.697, False),
                ("Serv Press", 101325.3, True),
            ]
        return self.solves

    def GetLastRebuildError(self) -> str:  # noqa: N802
        return self.why

    def CreateResultHandler(self) -> _Handler:  # noqa: N802
        return _Handler(self)


class _Doc:
    def __init__(self, path: str = PATH) -> None:
        self.path = path
        self.projects: dict[str, _Project] = {}
        self.active: _Project | None = None
        self.calls: list[Any] = []
        self.make_none = False
        self.ActiveConfiguration = SimpleNamespace(ActivateProject=self._activate)

    def _activate(self, name: str, new_window: bool) -> _Project:
        self.active = self.projects[name]
        return self.active

    def GetPathName(self) -> str:  # noqa: N802
        return self.path

    def GetProjectNames(self) -> tuple[str, ...]:  # noqa: N802
        return tuple(self.projects)

    def GetActiveProject(self) -> _Project | None:  # noqa: N802
        return self.active

    def CreateProjectFromTemplate(self, path: str, name: str) -> Any:  # noqa: N802
        self.calls.append(("template", path, name))
        if self.make_none:
            return None
        self.projects[name] = self.active = _Project(name)
        return self.active

    def Save(self) -> bool:  # noqa: N802
        self.calls.append("save")
        return True

    def Rebuild(self, *flags: bool) -> bool:  # noqa: N802
        self.calls.append(("rebuild", flags))
        return True


class _Api:
    def __init__(self, doc: _Doc, loads: bool = True) -> None:
        self.doc = doc
        self.loads = loads
        self.years: list[str] = []

    def LoadProductAPI2(self, product: str, year: str) -> bool:  # noqa: N802
        self.years.append(year)
        return self.loads

    def Attach2RunningObject(self) -> Any:  # noqa: N802
        return _App(self.doc)


class _App:
    def __init__(self, doc: _Doc) -> None:
        self.doc = doc

    def ActiveDocument(self) -> _Doc:  # noqa: N802
        return self.doc


class _Model:
    def __init__(self, path: str = PATH, doc_type: int = 1) -> None:
        self.path = path
        self.doc_type = doc_type
        self.cleared = 0

    def GetPathName(self) -> str:  # noqa: N802
        return self.path

    def GetType(self) -> int:  # noqa: N802
        return self.doc_type

    def ClearSelection2(self, all_: bool) -> bool:  # noqa: N802
        self.cleared += 1
        return True


class _Adapter(fs.SolidWorksFlowSimulationMixin):
    def __init__(self, model: Any = "default") -> None:
        self.swApp = SimpleNamespace(RevisionNumber=lambda: "33.1.0")
        self.currentModel = _Model() if model == "default" else model

    def _handle_com_operation(self, name, operation, *args):  # noqa: ANN001, ANN202
        try:
            return AdapterResult(
                status=AdapterResultStatus.SUCCESS, data=operation(*args)
            )
        except Exception as e:  # noqa: BLE001 - mirror the real adapter
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {e}"
            )

    def _attempt(self, operation, default=None):  # noqa: ANN001, ANN202
        try:
            return operation()
        except Exception:  # noqa: BLE001
            return default

    def _get_attr_or_call(self, obj, name):  # noqa: ANN001, ANN202
        value = getattr(obj, name)
        return value() if callable(value) else value


@pytest.fixture
def doc(monkeypatch: pytest.MonkeyPatch) -> _Doc:
    made = _Doc()
    api = _Api(made)
    monkeypatch.setattr(fs, "_nik", lambda: api)
    monkeypatch.setattr(fs.os.path, "isfile", lambda path: "missing" not in path)
    monkeypatch.setattr(part_features, "resolve_faces", lambda adapter, items: items)
    selected: list[Any] = []
    monkeypatch.setattr(
        part_features,
        "select_entities",
        lambda adapter, handles, mark, append: selected.append(handles),
    )
    made.api = api  # type: ignore[attr-defined]
    made.selected = selected  # type: ignore[attr-defined]
    return made


async def _pipe(adapter: _Adapter, doc: _Doc) -> _Project:
    assert (await adapter.create_flow_project("Pipe")).is_success
    assert (
        await adapter.add_flow_boundary([[2, 0, 1]], "inlet_velocity", 0.01)
    ).is_success
    assert (
        await adapter.add_flow_boundary([[2, 200, 1]], "environment_pressure", 101325)
    ).is_success
    assert (await adapter.add_flow_goal([[2, 0, 1]], "static_pressure")).is_success
    return doc.projects["Pipe"]


# ---- create_flow_project ------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_flow_project(doc: _Doc) -> None:
    adapter = _Adapter()
    made = await adapter.create_flow_project(" Pipe ")
    again = await adapter.create_flow_project("Pipe")
    missing = await adapter.create_flow_project("Gas", template="missing")
    blank = await adapter.create_flow_project("")
    doc.make_none = True
    none = await adapter.create_flow_project("Other")

    assert made.data == {
        "project": "Pipe",
        "template": r"C:\ProgramData\COSMOS Applications\Flow Simulation 2025"
        r"\template\internal_water.fwp",
        "projects": ["Pipe"],
    }
    assert doc.api.years[0] == "2025"  # type: ignore[attr-defined]
    assert again.error == "The part already has a flow project named 'Pipe'."
    assert missing.error.startswith("No Flow Simulation template at")
    assert "name must be" in blank.error
    assert none.error == "Flow Simulation did not create project 'Other'."


@pytest.mark.asyncio
async def test_the_part_must_be_saved_active_and_flow_must_load(
    doc: _Doc, monkeypatch: pytest.MonkeyPatch
) -> None:
    unsaved = await _Adapter(_Model(path="")).create_flow_project("P")
    other = await _Adapter(_Model(path=r"C:\work\other.SLDPRT")).create_flow_project(
        "P"
    )
    doc.api.loads = False  # type: ignore[attr-defined]
    no_flow = await _Adapter().create_flow_project("P")

    def _broken() -> Any:
        raise OSError("not registered")

    monkeypatch.setattr(fs, "_nik", _broken)
    no_api = await _Adapter().create_flow_project("P")

    assert unsaved.error.startswith("Save the part first")
    assert other.error.startswith("The active SOLIDWORKS document is not other.SLDPRT")
    assert no_flow.error.startswith("SOLIDWORKS Flow Simulation is not available")
    assert no_api.error == no_flow.error


@pytest.mark.asyncio
async def test_documents_it_works_on(doc: _Doc) -> None:
    none = await _Adapter(model=None).run_flow_project()
    drawing = await _Adapter(_Model(doc_type=3)).get_flow_results()
    goal = await _Adapter(_Model(doc_type=3)).add_flow_goal(["f"], "velocity")
    boundary = await _Adapter(model=None).add_flow_boundary(["f"], "inlet_velocity", 1)
    project = await _Adapter(model=None).create_flow_project("P")

    assert none.error == "No active model" == boundary.error == project.error
    assert drawing.error == (
        "get_flow_results works on a part or an assembly (active document type is 3)."
    )
    assert "add_flow_goal works on a part or an assembly" in goal.error


@pytest.mark.asyncio
async def test_an_assembly_takes_component_faces(
    doc: _Doc, monkeypatch: pytest.MonkeyPatch
) -> None:
    from solidworks_mcp.adapters.solidworks import simulation_assembly

    monkeypatch.setattr(simulation_assembly, "is_assembly", lambda adapter: True)
    monkeypatch.setattr(
        simulation_assembly,
        "resolve_component_items",
        lambda adapter, items: ([f"face of {i['component']}" for i in items], []),
    )
    adapter = _Adapter(_Model(doc_type=2))
    await adapter.create_flow_project("Valve")
    item = {"component": "pipe-1", "point_mm": [2, 0, 1]}
    made = await adapter.add_flow_boundary([item], "inlet_velocity", 0.01)
    bare = await adapter.add_flow_goal([[2, 0, 1]], "static_pressure")

    assert made.data["faces"] == ["Revolve1//Face<5>"]
    assert doc.selected == [["face of pipe-1"]]  # type: ignore[attr-defined]
    assert "component" in bare.error


# ---- boundaries and goals ------------------------------------------------------------


@pytest.mark.asyncio
async def test_add_flow_boundary(doc: _Doc) -> None:
    adapter = _Adapter()
    none_yet = await adapter.add_flow_boundary([[2, 0, 1]], "inlet_velocity", 0.01)
    await adapter.create_flow_project("Pipe")
    made = await adapter.add_flow_boundary([[2, 0, 1]], "Inlet Velocity", 0.01, "Pipe")
    gone = await adapter.add_flow_boundary([[2, 0, 1]], "inlet_velocity", 1, "Nope")
    bad = await adapter.add_flow_boundary([], "inlet_velocity", 1)
    kind = await adapter.add_flow_boundary([[1, 1, 1]], "inlet_velocity", -1)

    assert "has no flow project" in none_yet.error
    assert made.data == {
        "project": "Pipe",
        "name": "Boundary 1",
        "condition": "inlet_velocity",
        "value": 0.01,
        "unit": "m/s",
        "faces": ["Revolve1//Face<5>"],
    }
    feature = doc.projects["Pipe"].features[0]
    assert feature.params[41].LongValue == 2 and feature.topology.codes == [0]
    assert doc.selected == [[[2, 0, 1]]]  # type: ignore[attr-defined]
    assert adapter.currentModel.cleared == 1
    assert gone.error == "No flow project named 'Nope'; the part has: Pipe."
    assert "faces must be" in bad.error and "above 0" in kind.error


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("break_it", "message"),
    [
        (lambda f, p: setattr(f.params[41], "code", 3), "refused a inlet_velocity"),
        (lambda f, p: f.params.pop(41), "refused a inlet_velocity"),
        (lambda f, p: f.params.pop(19), "refused 0.01 m/s"),
        (lambda f, p: setattr(f.params[19], "drift", 1.0), "set 1.01, not 0.01 m/s"),
        (
            lambda f, p: setattr(f.topology, "taken", 0),
            "did not take the selected faces",
        ),
        (
            lambda f, p: setattr(p, "add_ok", False),
            "did not add the boundary condition",
        ),
    ],
)
async def test_add_flow_boundary_failures(
    doc: _Doc, break_it: Any, message: str
) -> None:
    adapter = _Adapter()
    await adapter.create_flow_project("Pipe")
    project = doc.projects["Pipe"]
    feature = _Feature(2)
    break_it(feature, project)
    project.next.append(feature)

    result = await adapter.add_flow_boundary([[2, 0, 1]], "inlet_velocity", 0.01)

    assert message in result.error


@pytest.mark.asyncio
async def test_add_flow_goal(doc: _Doc) -> None:
    adapter = _Adapter()
    await adapter.create_flow_project("Pipe")
    project = doc.projects["Pipe"]
    average = await adapter.add_flow_goal([[2, 0, 1]], "static_pressure")
    flow = await adapter.add_flow_goal([[2, 200, 1]], "volume_flow", project="Pipe")
    bad = await adapter.add_flow_goal(["f"], "volume_flow", "average")

    refused, unset, absent, unadded = (_Feature(12) for _ in range(4))
    refused.goal.codes = [1, 0]
    unset.goal.codes = [0, 4]
    absent.goal = None
    project.next = [refused, unset, absent]
    errors = [
        (await adapter.add_flow_goal(["f"], "velocity", "maximum")).error
        for _ in range(3)
    ]
    project.add_ok = False
    project.next = [unadded]
    not_added = await adapter.add_flow_goal(["f"], "velocity")

    assert average.data == {
        "project": "Pipe",
        "name": "SG Goal 1",
        "parameter": "static_pressure",
        "calculate": "average",
        "unit": "Pa",
        "faces": ["Revolve1//Face<5>"],
    }
    assert project.features[0].goal.set == [("parameter", 3), ("calculate", 2)]
    assert flow.data["calculate"] is None
    assert project.features[1].goal.set == [("parameter", 17)]
    assert "leave calculate out" in bad.error
    assert errors == [
        "Flow Simulation refused a velocity goal.",
        "Flow Simulation refused the maximum of the goal.",
        "Flow Simulation refused a velocity goal.",
    ]
    assert not_added.error == "Flow Simulation did not add the goal."


# ---- run and results ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_run_and_read(doc: _Doc) -> None:
    adapter = _Adapter()
    project = await _pipe(adapter, doc)
    unread = await adapter.get_flow_results()
    ran = await adapter.run_flow_project("Pipe")
    read = await adapter.get_flow_results("Pipe")

    assert (
        unread.error == "The flow project has no results: run it with run_flow_project."
    )
    assert ran.data == {
        "project": "Pipe",
        "conditions": ["inlet_velocity", "environment_pressure"],
        "goals": [
            {"name": "SG Average Static Pressure 1", "value": 101325.697, "unit": "Pa"}
        ],
    }
    assert doc.calls[-2:] == ["save", ("rebuild", (True, True, False, True, False))]
    assert read.data == {
        "project": "Pipe",
        "goals": ran.data["goals"],
        "geometry_since_solve": "unknown",  # this fake part cannot be measured
        "freshness_note": read.data["freshness_note"],
    }
    assert project.Name == "Pipe"


@pytest.mark.asyncio
async def test_run_refusals(doc: _Doc) -> None:
    adapter = _Adapter()
    await adapter.create_flow_project("Pipe")
    await adapter.add_flow_boundary([[2, 0, 1]], "inlet_velocity", 0.01)
    short = await adapter.run_flow_project()
    project = doc.projects["Pipe"]
    unknown = _Feature(2)
    unknown.listing = None  # its parameters cannot be read
    project.features.append(unknown)
    await adapter.add_flow_boundary([[2, 200, 1]], "static_pressure", 101325)
    await adapter.add_flow_goal([[2, 0, 1]], "static_pressure")
    project.solves = False
    project.why = "Revolve1//Face<3> is out of the computational domain."
    failed = await adapter.run_flow_project()
    project.why = ""
    silent = await adapter.run_flow_project()

    assert short.error == (
        "The flow project needs a pressure opening (add_flow_boundary with "
        "environment_pressure, static_pressure or total_pressure): an internal "
        "flow needs one; and a goal (add_flow_goal): the results are read from "
        "goals."
    )
    assert failed.error == (
        "Flow Simulation did not solve the project: Revolve1//Face<3> is out of "
        "the computational domain."
    )
    assert silent.error == "Flow Simulation did not solve the project."


# ---- get_flow_field -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_flow_field(doc: _Doc, monkeypatch: pytest.MonkeyPatch) -> None:
    from solidworks_mcp.adapters.solidworks import flow_field

    sent: list[tuple[str, str, dict]] = []
    monkeypatch.setattr(
        flow_field,
        "run_child",
        lambda part, year, request: (
            sent.append((part, year, request))
            or {"result_file": "1.fld", "quantities": {}, "points": []}
        ),
    )
    adapter = _Adapter()
    await _pipe(adapter, doc)
    read = await adapter.get_flow_field(["Velocity"], [[0, 150, 0]], "Pipe")
    bad = await adapter.get_flow_field(["swirl"])
    drawing = await _Adapter(_Model(doc_type=3)).get_flow_field()

    assert read.data == {
        "project": "Pipe",
        "result_file": "1.fld",
        "quantities": {},
        "points": [],
        "geometry_since_solve": "unknown",
        "freshness_note": read.data["freshness_note"],
    }
    assert "not solved in this session" in read.data["freshness_note"]
    assert sent == [
        (PATH, "2025", {"quantities": ["velocity"], "points_mm": [[0.0, 150.0, 0.0]]})
    ]
    assert "not 'swirl'" in bad.error
    assert "get_flow_field works on a part" in drawing.error


# ---- inlet temperature ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_an_inlet_temperature_is_set_and_read_back(doc: _Doc) -> None:
    adapter = _Adapter()
    await adapter.create_flow_project("Pipe")
    warm = await adapter.add_flow_boundary(
        [[2, 0, 1]], "inlet_velocity", 0.01, temperature_k=300
    )
    project = doc.projects["Pipe"]
    no_param = _Feature(2)
    no_param.params.pop(10)
    project.next.append(no_param)
    refused = await adapter.add_flow_boundary(
        [[2, 0, 1]], "inlet_velocity", 0.01, temperature_k=300
    )
    outlet = await adapter.add_flow_boundary(
        [[2, 200, 1]], "outlet_velocity", 0.01, temperature_k=300
    )
    plain = await adapter.add_flow_boundary([[2, 200, 1]], "static_pressure", 101325)

    assert warm.data["temperature_k"] == 300.0
    assert project.features[0].params[10].Value == 300.0
    assert refused.error == "Flow Simulation refused 300.0 K."
    assert "not outlets" in outlet.error
    assert "temperature_k" not in plain.data


# ---- are the results still of this model? ---------------------------------------------


@pytest.mark.asyncio
async def test_flow_results_of_the_old_geometry_are_not_returned(
    doc: _Doc, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    from solidworks_mcp.adapters.solidworks import flow_field, flow_plot
    from solidworks_mcp.adapters.solidworks import simulation_geometry as geo

    class _Plotting(_Adapter, flow_plot.SolidWorksFlowPlotMixin):
        pass

    asked: list[Any] = []
    monkeypatch.setattr(flow_field, "run_child", lambda *a: asked.append(a) or {})
    size = [1e-6]
    monkeypatch.setattr(
        geo,
        "geometry_mark",
        lambda adapter: {
            "part": {"volume_mm3": size[0]},
            "items": {
                "": {"place": [], "bodies": [[0.1, 0, 0, size[0], 1, 1, *[1] * 6]]}
            },
        },
    )
    adapter = _Plotting()
    adapter.currentModel.Extension = SimpleNamespace(NeedsRebuild2=0)
    await _pipe(adapter, doc)
    await adapter.run_flow_project("Pipe")
    fresh = await adapter.get_flow_results("Pipe")
    await adapter.add_flow_goal([[2, 0, 1]], "static_pressure")
    edited = await adapter.get_flow_results("Pipe")

    size[0] = 2e-6
    picture = tmp_path / "flow.png"
    stale = [
        await adapter.get_flow_results("Pipe"),
        await adapter.get_flow_field(["Velocity"], None, "Pipe"),
        await adapter.export_flow_plot(
            "velocity", "xy", 0.0, [0, 10, 0, 10], str(picture), project="Pipe"
        ),
    ]
    await adapter.run_flow_project("Pipe")
    again = await adapter.get_flow_results("Pipe")

    assert fresh.data["geometry_since_solve"] == "unchanged"
    assert "add_flow_goal changed the setup" in edited.data["freshness_note"]
    for refused in stale:
        assert "Flow project 'Pipe' results are out of date" in refused.error
        assert "Call run_flow_project" in refused.error
    assert asked == [] and not picture.exists()
    assert again.data["geometry_since_solve"] == "unchanged"
