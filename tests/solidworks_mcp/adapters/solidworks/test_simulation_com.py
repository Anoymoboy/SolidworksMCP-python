"""The COM side of the static simulation module, over fake Simulation objects.

The fakes follow what the task 1.1 probe measured on SOLIDWORKS 2025
(com-api-pitfalls #37): ``ActiveStudy`` is an index (-1 for none), a fixture
exposes ``RestraintType`` and a load does not, ``MeshState`` goes 0 -> 1 on
meshing, ``Results`` is None until a run, and Simulation's ByRef outs are
VARIANTs read through ``.value``.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import documentation as doc
from solidworks_mcp.adapters.solidworks import face_selection as fs
from solidworks_mcp.adapters.solidworks import simulation as sim

# ---- fakes -----------------------------------------------------------------


class _Out:
    def __init__(self, value: Any) -> None:
        self.value = value


class _Restraint:
    RestraintType = 0


class _Force:
    ForceType = 1


class _Pressure:
    PressureType = 0

    def __init__(self, end_code: int = 0) -> None:
        self.Value = 0.0
        self.edits: list[str] = []
        self._end = end_code

    def PressureBeginEdit(self) -> None:  # noqa: N802
        self.edits.append("begin")

    def PressureEndEdit(self) -> int:  # noqa: N802
        self.edits.append("end")
        return self._end


class _Lbc:
    def __init__(self) -> None:
        self.items: list[Any] = []
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self.err = 0
        self.refuse = False
        self.pressure_end = 0

    @property
    def Count(self) -> int:  # noqa: N802
        return len(self.items)

    def GetLoadsAndRestraints(self, i: int, err: Any) -> Any:  # noqa: N802
        return self.items[i] if i != 99 else None

    def _add(self, name: str, item: Any, args: tuple[Any, ...]) -> Any:
        self.calls.append((name, args))
        args[-1].value = self.err
        if self.refuse:
            return None
        self.items.append(item)
        return item

    def AddRestraint(self, *args: Any) -> Any:  # noqa: N802
        return self._add("AddRestraint", _Restraint(), args)

    def AddForce3(self, *args: Any) -> Any:  # noqa: N802
        return self._add("AddForce3", _Force(), args)

    def AddPressure(self, *args: Any) -> Any:  # noqa: N802
        return self._add("AddPressure", _Pressure(self.pressure_end), args)


class _Mesh:
    def __init__(self) -> None:
        self.Quality = 1
        self.MeshState = 0
        self.NodeCount = 0
        self.ElementCount = 0

    def GetDefaultElementSizeAndTolerance(self, unit: int, el: Any, tol: Any) -> None:  # noqa: N802
        el.value, tol.value = 2.155, 0.1078


class _Results:
    def __init__(self, broken: bool = False, fos: bool = True) -> None:
        self.broken, self.fos = broken, fos

    def GetMinMaxDisplacement(self, comp: int, *_a: Any) -> Any:  # noqa: N802
        if self.broken:
            raise RuntimeError("no results")
        return (4, -0.0047488, 1, 0.0) if comp == 0 else (1, 0.0, 4, 0.0047498)

    def GetMinMaxStress(self, *_a: Any) -> Any:  # noqa: N802
        return (8601, 5.3862, 7, 14.1954)

    def GetMinMaxFactorOfSafety(self, *args: Any) -> Any:  # noqa: N802
        if not self.fos:
            raise RuntimeError("fos")
        assert args[2] == sim.FOS_CRITERION_AUTOMATIC
        return [15.5398, 40.9557]


class _Body:
    def __init__(self, ok: bool = True) -> None:
        self.ok = ok
        self.applied: list[tuple[str, str]] = []

    def SetLibraryMaterial(self, path: str, name: str) -> bool:  # noqa: N802
        self.applied.append((path, name))
        return self.ok


class _Component:
    def __init__(self, bodies: list[_Body]) -> None:
        self.bodies = bodies

    @property
    def SolidBodyCount(self) -> int:  # noqa: N802
        return len(self.bodies) + 1  # one index that returns nothing

    def GetSolidBodyAt(self, j: int, err: Any) -> Any:  # noqa: N802
        return self.bodies[j] if j < len(self.bodies) else None


class _SolidManager:
    def __init__(self, bodies: list[_Body]) -> None:
        self.ComponentCount = 2  # the second returns nothing
        self.comp = _Component(bodies)

    def GetComponentAt(self, i: int, err: Any) -> Any:  # noqa: N802
        return self.comp if i == 0 else None


class _Study:
    def __init__(self, name: str, analysis: int = 0) -> None:
        self.Name = name
        self.AnalysisType = analysis
        self.LoadsAndRestraintsManager = _Lbc()
        self.Mesh = _Mesh()
        self.Results: Any = None
        self.SolidManager = _SolidManager([_Body()])
        self.mesh_code = 0
        self.run_code = 0
        self.mesh_calls: list[tuple[Any, ...]] = []

    def CreateMesh(self, unit: int, size: float, tol: float) -> int:  # noqa: N802
        self.mesh_calls.append((unit, size, tol))
        if self.mesh_code == 0:
            self.Mesh.MeshState = 1
            self.Mesh.NodeCount, self.Mesh.ElementCount = 11769, 7294
        return self.mesh_code

    def RunAnalysis(self) -> int:  # noqa: N802
        if self.run_code == 0:
            self.Results = _Results()
        return self.run_code


class _Manager:
    def __init__(self) -> None:
        self.studies: list[_Study] = []
        self.ActiveStudy = -1
        self.create_err = 0
        self.refuse = False

    @property
    def StudyCount(self) -> int:  # noqa: N802
        return len(self.studies)

    def GetStudy(self, i: int) -> _Study:  # noqa: N802
        return self.studies[i]

    def DeleteStudy(self, name: str) -> int:  # noqa: N802
        self.deleted = [*getattr(self, "deleted", []), name]
        self.studies = [s for s in self.studies if s.Name != name]
        self.ActiveStudy = -1  # the adapter re-activates whatever it creates
        return 0

    def CreateNewStudy3(self, name: str, kind: int, mesh: int, err: Any) -> Any:  # noqa: N802
        err.value = self.create_err
        if self.refuse:
            return None
        self.studies.append(_Study(name))
        return self.studies[-1]


class _App:
    def __init__(
        self, loaded: bool = True, loadable: bool = True, doc: bool = True
    ) -> None:
        self.manager = _Manager()
        cosmos = SimpleNamespace(
            ActiveDoc=SimpleNamespace(StudyManager=self.manager) if doc else None
        )
        self.addin = SimpleNamespace(CosmosWorks=cosmos)
        self.loaded, self.loadable = loaded, loadable
        self.load_calls: list[str] = []

    def GetAddInObject(self, progid: str) -> Any:  # noqa: N802
        assert progid == "SldWorks.Simulation"
        return self.addin if self.loaded else None

    def LoadAddIn(self, path: str) -> int:  # noqa: N802
        self.load_calls.append(path)
        self.loaded = self.loadable
        return 0 if self.loadable else 1

    def GetExecutablePath(self) -> str:  # noqa: N802
        return r"C:\SW\SLDWORKS.exe"


class _Model:
    def __init__(self, doc_type: int = 1) -> None:
        self.doc_type = doc_type
        self.material = ""
        self.set_calls: list[tuple[str, str, str]] = []
        self.planes = {"Top Plane": SimpleNamespace(Name="Top Plane")}

    def GetType(self) -> int:  # noqa: N802
        return self.doc_type

    def ForceRebuild3(self, top_only: bool) -> bool:  # noqa: N802
        self.rebuilds = getattr(self, "rebuilds", 0) + 1
        return True

    def GetMaterialPropertyName2(self, config: str, database: Any) -> str:  # noqa: N802
        return self.material

    def SetMaterialPropertyName2(self, config: str, db: str, name: str) -> None:  # noqa: N802
        self.set_calls.append((config, db, name))
        if name != "Ignored":  # SolidWorks ignores names its library lacks
            self.material = name

    def FeatureByName(self, name: str) -> Any:  # noqa: N802
        return self.planes.get(name)


class _Adapter(sim.SolidWorksSimulationMixin):
    def __init__(self, app: _App | None = None, model: Any = "default") -> None:
        self.swApp = app or _App()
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


_FACES = [SimpleNamespace(name="end0"), SimpleNamespace(name="end1")]


@pytest.fixture(autouse=True)
def _plain(monkeypatch: pytest.MonkeyPatch) -> None:
    """Plain stand-ins for VARIANTs, the material library and face resolution."""

    def variant(kind: str, value: Any) -> Any:
        return _Out(value) if kind.startswith("out") else value

    monkeypatch.setattr(sim, "_variant", variant)
    monkeypatch.setattr(doc, "material_library_folders", lambda adapter, app: ["lib"])
    monkeypatch.setattr(
        doc, "library_files", lambda folders: ["lib/solidworks materials.sldmat"]
    )
    monkeypatch.setattr(
        doc,
        "find_library_material",
        lambda files, name, database=None: (
            (files[0], "solidworks materials") if name != "Unobtainium" else None
        ),
    )
    monkeypatch.setattr(
        doc,
        "material_properties",
        lambda path, name: {
            "elastic_modulus_mpa": 210000.0,
            "poisson_ratio": 0.28,
            "yield_strength_mpa": 220.594,
        },
    )

    def resolve(self: sim.SimulationSession, items: list[Any]) -> Any:
        if any(i == "pr1:gone" for i in items):
            raise LookupError("That face no longer exists in the active part.")
        handles = [_FACES[0] if i == "pr1:a" else _FACES[1] for i in items]
        return handles, [
            {"face_id": str(i), "surface": "plane", "area_mm2": 100.0} for i in items
        ]

    monkeypatch.setattr(sim.SimulationSession, "resolve_faces", resolve)


async def _ready(adapter: _Adapter) -> _Study:
    assert (await adapter.create_study("S")).is_success
    assert (await adapter.set_study_material("Plain Carbon Steel")).is_success
    assert (await adapter.add_fixture(["pr1:a"])).is_success
    assert (await adapter.add_load(["pr1:b"], "force", 1000)).is_success
    return adapter.swApp.manager.studies[0]


# ---- create_study / list_studies -------------------------------------------


@pytest.mark.asyncio
async def test_create_study_loads_the_add_in_on_demand() -> None:
    app = _App(loaded=False)
    adapter = _Adapter(app)

    result = await adapter.create_study(" S ")

    assert result.is_success, result.error
    assert result.data == {"name": "S", "study_type": "static", "material": None}
    assert app.load_calls == [r"C:\SW\Simulation\cosworks.dll"]
    assert app.manager.ActiveStudy == 0
    assert adapter.currentModel.rebuilds == 1  # Simulation needs a rebuilt body


@pytest.mark.asyncio
async def test_create_study_errors() -> None:
    adapter = _Adapter()
    await adapter.create_study("S")
    assert "already exists" in ((await adapter.create_study("S")).error or "")
    assert "study name is required" in ((await adapter.create_study("")).error or "")
    assert "study_type" in ((await adapter.create_study("T", "thermal")).error or "")

    adapter.swApp.manager.create_err = 3
    refused = await adapter.create_study("T")
    assert "did not create the study (error 3)" in (refused.error or "")
    adapter.swApp.manager.create_err, adapter.swApp.manager.refuse = 0, True
    assert "did not create" in ((await adapter.create_study("U")).error or "")


@pytest.mark.asyncio
async def test_create_study_keeps_an_already_active_new_study() -> None:
    adapter = _Adapter()
    adapter.swApp.manager.ActiveStudy = 0  # SolidWorks already activated it
    assert (await adapter.create_study("S")).is_success
    assert adapter.swApp.manager.ActiveStudy == 0


@pytest.mark.asyncio
async def test_simulation_unavailable() -> None:
    no_load = await _Adapter(_App(loaded=False, loadable=False)).create_study("S")
    assert (no_load.error or "").startswith(sim.UNAVAILABLE_PREFIX)
    no_doc = await _Adapter(_App(doc=False)).create_study("S")
    assert (no_doc.error or "").startswith(sim.UNAVAILABLE_PREFIX)


@pytest.mark.asyncio
async def test_needs_a_part() -> None:
    assert (await _Adapter(model=None).create_study("S")).error == "No active model"
    assembly = _Adapter(model=_Model(doc_type=2))
    for method, args in (
        ("create_study", ("S",)),
        ("set_study_material", ("AISI 1020",)),
        ("add_fixture", (["pr1:a"],)),
        ("add_load", (["pr1:a"], "force", 1.0)),
        ("mesh_study", ()),
        ("run_study", ()),
        ("get_study_results", ()),
        ("list_studies", ()),
    ):
        result = await getattr(assembly, method)(*args)
        assert "requires an active part document" in (result.error or ""), method


@pytest.mark.asyncio
async def test_list_studies_without_the_add_in_does_not_load_it() -> None:
    app = _App(loaded=False)

    result = await _Adapter(app).list_studies()

    assert result.data == {
        "studies": [],
        "active_study": None,
        "simulation_loaded": False,
    }
    assert app.load_calls == []


@pytest.mark.asyncio
async def test_list_studies_reports_each_step() -> None:
    adapter = _Adapter()
    study = await _ready(adapter)
    adapter.swApp.manager.studies.append(_Study("Freq", analysis=1))

    data = (await adapter.list_studies()).data
    entry, other = data["studies"]
    assert data["active_study"] == "S" and data["simulation_loaded"]
    assert entry["material"] == "Plain Carbon Steel"
    assert (entry["fixture_count"], entry["load_count"]) == (1, 1)
    assert not entry["meshed"] and not entry["has_results"]
    assert other["study_type"] == "frequency" and not other["active"]

    await adapter.run_study()
    after = (await adapter.list_studies()).data["studies"][0]
    assert after["meshed"] and after["has_results"] and after["node_count"] == 11769
    assert study.Mesh.MeshState == 1


# ---- material, fixtures, loads -------------------------------------------------


@pytest.mark.asyncio
async def test_an_empty_study_is_recreated_to_inherit_the_part_material() -> None:
    adapter = _Adapter()
    await adapter.create_study("Other")
    await adapter.create_study("S")
    old = adapter.swApp.manager.studies[1]

    result = await adapter.set_study_material("Plain Carbon Steel")

    assert result.data == {
        "study": "S",
        "material": "Plain Carbon Steel",
        "database": "SOLIDWORKS Materials",
        "elastic_modulus_mpa": 210000.0,
        "poisson_ratio": 0.28,
        "yield_strength_mpa": 220.594,
    }
    manager = adapter.swApp.manager
    assert manager.deleted == ["S"]
    assert [s.Name for s in manager.studies] == ["Other", "S"]
    assert manager.studies[1] is not old and manager.ActiveStudy == 1
    assert old.SolidManager.comp.bodies[0].applied == []  # never called
    assert adapter.currentModel.set_calls == [
        ("", "SOLIDWORKS Materials", "Plain Carbon Steel")
    ]


@pytest.mark.asyncio
async def test_a_set_up_study_gets_the_material_on_its_bodies() -> None:
    adapter = _Adapter()
    await adapter.create_study("S")
    await adapter.add_fixture(["pr1:a"])

    result = await adapter.set_study_material("AISI 1020")

    study = adapter.swApp.manager.studies[0]
    assert result.is_success and not getattr(adapter.swApp.manager, "deleted", [])
    assert study.SolidManager.comp.bodies[0].applied == [
        ("lib/solidworks materials.sldmat", "AISI 1020")
    ]


@pytest.mark.asyncio
async def test_recreating_an_earlier_study_makes_it_active() -> None:
    adapter = _Adapter()
    await adapter.create_study("S")
    await adapter.create_study("Other")  # now active (index 1)

    assert (await adapter.set_study_material("AISI 1020", study="S")).is_success

    manager = adapter.swApp.manager
    assert [s.Name for s in manager.studies] == ["Other", "S"]
    assert manager.ActiveStudy == 1  # the re-created S


@pytest.mark.asyncio
async def test_recreate_failure_is_reported() -> None:
    adapter = _Adapter()
    await adapter.create_study("S")
    adapter.swApp.manager.refuse = True
    failed = await adapter.set_study_material("AISI 1020")
    assert "did not re-create study 'S'" in (failed.error or "")


@pytest.mark.asyncio
async def test_set_study_material_custom_library_and_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    adapter = _Adapter()
    await adapter.create_study("S")
    monkeypatch.setattr(
        doc,
        "find_library_material",
        lambda files, name, database=None: ("c.sldmat", "Custom"),
    )
    monkeypatch.setattr(doc, "material_properties", lambda path, name: None)
    custom = await adapter.set_study_material("Mine")
    assert (
        custom.data["database"] == "Custom"
        and custom.data["elastic_modulus_mpa"] is None
    )

    assert "material_name is required" in (
        (await adapter.set_study_material(" ")).error or ""
    )
    monkeypatch.setattr(
        doc, "find_library_material", lambda files, name, database=None: None
    )
    missing = await adapter.set_study_material("Unobtainium", "Custom")
    assert "list_available_materials" in (missing.error or "")


@pytest.mark.asyncio
async def test_set_study_material_refusals() -> None:
    adapter = _Adapter()
    await adapter.create_study("S")
    ignored = await adapter.set_study_material("Ignored")
    assert "did not apply 'Ignored' to the part" in (ignored.error or "")

    await adapter.add_fixture(["pr1:a"])
    study = adapter.swApp.manager.studies[0]
    study.SolidManager.comp.bodies[0].ok = False
    refused = await adapter.set_study_material("AISI 1020")
    assert "Simulation refused to change study 'S'" in (refused.error or "")
    assert "Create a new study" in (refused.error or "")
    study.SolidManager.comp.bodies.clear()
    no_body = await adapter.set_study_material("AISI 1020")
    assert "refused to change study" in (no_body.error or "")


@pytest.mark.asyncio
async def test_add_fixture_sends_the_faces_as_one_restraint() -> None:
    adapter = _Adapter()
    await adapter.create_study("S")

    result = await adapter.add_fixture(["pr1:a", "pr1:b"])

    assert result.data["name"] == "Fixed-1" and result.data["fixture_type"] == "fixed"
    lbc = adapter.swApp.manager.studies[0].LoadsAndRestraintsManager
    name, args = lbc.calls[0]
    assert (
        name == "AddRestraint"
        and args[0] == 0
        and args[1] == _FACES
        and args[2] is None
    )


@pytest.mark.asyncio
async def test_add_fixture_immovable_sends_restraint_type_1() -> None:
    adapter = _Adapter()
    await adapter.create_study("S")
    await adapter.add_fixture(["pr1:a"])

    result = await adapter.add_fixture(["pr1:b"], "Immovable")

    assert result.data["fixture_type"] == "immovable"
    assert result.data["name"] == "Immovable-2"
    lbc = adapter.swApp.manager.studies[0].LoadsAndRestraintsManager
    assert [args[0] for _name, args in lbc.calls] == [0, 1]


@pytest.mark.asyncio
async def test_add_fixture_errors() -> None:
    adapter = _Adapter()
    assert "call create_study first" in (
        (await adapter.add_fixture(["pr1:a"])).error or ""
    )
    await adapter.create_study("S")
    assert "fixture_type" in (
        (await adapter.add_fixture(["pr1:a"], "roller")).error or ""
    )
    assert "non-empty list" in ((await adapter.add_fixture([])).error or "")
    gone = await adapter.add_fixture(["pr1:gone"])
    assert "no longer exists" in (gone.error or "")
    lbc = adapter.swApp.manager.studies[0].LoadsAndRestraintsManager
    assert lbc.calls == []  # nothing added for a bad face
    lbc.err = 2
    assert "did not add the fixture (error 2)" in (
        (await adapter.add_fixture(["pr1:a"])).error or ""
    )
    unknown = await adapter.add_fixture(["pr1:a"], study="Nope")
    assert "No study named 'Nope' (studies: S)" in (unknown.error or "")


@pytest.mark.asyncio
async def test_add_load_arguments_follow_the_live_conventions() -> None:
    adapter = _Adapter()
    await adapter.create_study("S")
    lbc = adapter.swApp.manager.studies[0].LoadsAndRestraintsManager

    normal = await adapter.add_load(["pr1:b"], "force", 1000)
    plane = await adapter.add_load(["pr1:b"], "force", 100, "Top Plane", True)
    pressure = await adapter.add_load(["pr1:b"], "pressure", 10, reverse=True)

    assert normal.data["units"] == "N" and normal.data["name"] == "Force-1"
    assert plane.data["direction"] == "Top Plane" and plane.data["reverse"] is True
    assert pressure.data["units"] == "MPa" and pressure.data["name"] == "Pressure-3"

    (_, n_args), (_, p_args), (_, pr_args) = lbc.calls
    assert n_args[0] == 1 and n_args[2] == -1 and n_args[13] == 1000.0
    assert n_args[14] == [1.0] * 6 and n_args[17] == _FACES[1:] and n_args[18] is None
    assert p_args[0] == 0 and p_args[2] == 2 and p_args[12] == 4
    assert p_args[14] == [0.0, 0.0, -100.0]  # reverse negates
    assert p_args[18] is adapter.currentModel.planes["Top Plane"]
    assert pr_args[0] == 0
    pressure_obj = lbc.items[2]
    assert pressure_obj.Value == -10e6 and pressure_obj.edits == ["begin", "end"]


@pytest.mark.asyncio
async def test_add_load_errors() -> None:
    adapter = _Adapter()
    await adapter.create_study("S")
    lbc = adapter.swApp.manager.studies[0].LoadsAndRestraintsManager
    assert "positive number" in (
        (await adapter.add_load(["pr1:a"], "force", -1)).error or ""
    )
    plane = await adapter.add_load(["pr1:a"], "force", 1, "Side Plane")
    assert "No reference plane named 'Side Plane'" in (plane.error or "")
    lbc.err = 5
    refused = await adapter.add_load(["pr1:a"], "force", 1)
    assert "did not add the force (error 5)" in (refused.error or "")
    lbc.err, lbc.refuse = 0, True
    assert "did not add the pressure" in (
        (await adapter.add_load(["pr1:a"], "pressure", 1)).error or ""
    )
    lbc.refuse, lbc.pressure_end = False, 7
    assert "refused the pressure value" in (
        (await adapter.add_load(["pr1:a"], "pressure", 1)).error or ""
    )


# ---- mesh, run, results ----------------------------------------------------------


@pytest.mark.asyncio
async def test_mesh_study_default_and_given_size() -> None:
    adapter = _Adapter()
    await adapter.create_study("S")
    study = adapter.swApp.manager.studies[0]

    default = await adapter.mesh_study()
    sized = await adapter.mesh_study("draft", 4.0)

    assert default.data == {
        "study": "S",
        "quality": "high",
        "element_size_mm": 2.155,
        "node_count": 11769,
        "element_count": 7294,
    }
    assert sized.data["quality"] == "draft" and study.Mesh.Quality == 0
    assert study.mesh_calls == [(0, 2.155, 0.1078), (0, 4.0, 0.2)]


@pytest.mark.asyncio
async def test_mesh_study_errors() -> None:
    adapter = _Adapter()
    await adapter.create_study("S")
    assert "quality" in ((await adapter.mesh_study("fine")).error or "")
    assert "element_size_mm" in ((await adapter.mesh_study("high", 0)).error or "")
    adapter.swApp.manager.studies[0].mesh_code = 3
    failed = await adapter.mesh_study()
    assert "Meshing failed: ElementSizeTooSmall (3)" in (failed.error or "")


@pytest.mark.asyncio
async def test_run_and_results() -> None:
    adapter = _Adapter()
    study = await _ready(adapter)

    run = await adapter.run_study()
    assert run.data["meshed_with_defaults"] is True and run.data["study"] == "S"
    again = await adapter.run_study("S")
    assert again.data["meshed_with_defaults"] is False

    results = (await adapter.get_study_results()).data
    assert results["displacement_mm"]["max_resultant"] == {
        "value": 0.0047498,
        "node": 4,
    }
    assert results["von_mises_mpa"]["max"]["value"] == 14.1954
    assert results["factor_of_safety"] == {"min": 15.5398, "criterion": "automatic"}

    study.Results = _Results(fos=False)
    assert (await adapter.get_study_results()).data["factor_of_safety"]["min"] is None


@pytest.mark.asyncio
async def test_run_and_results_errors() -> None:
    adapter = _Adapter()
    await adapter.create_study("S")
    incomplete = await adapter.run_study()
    assert "needs a material" in (incomplete.error or "")
    assert "a fixture (add_fixture)" in (incomplete.error or "")
    no_results = await adapter.get_study_results()
    assert "call run_study first" in (no_results.error or "")

    study = adapter.swApp.manager.studies[0]
    study.Results = _Results(broken=True)
    assert "call run_study first" in ((await adapter.get_study_results()).error or "")

    adapter2 = _Adapter()
    study2 = await _ready(adapter2)
    study2.run_code = 22
    refused = await adapter2.run_study()
    assert (refused.error or "").startswith(sim.UNAVAILABLE_PREFIX)
    assert "AuthorizationFailed (22)" in (refused.error or "")
    study2.run_code = 24
    failed = await adapter2.run_study()
    assert "The solve failed: AnalysisFailed (24)" in (failed.error or "")
    study2.run_code = 19
    unset = await adapter2.run_study()
    assert "MaterialNotDefined (19)" in (unset.error or "")
    assert "call set_study_material" in (unset.error or "")


@pytest.mark.asyncio
async def test_studies_skip_missing_and_follow_the_active_index() -> None:
    adapter = _Adapter()
    await adapter.create_study("A")
    await adapter.create_study("B")  # now active (index 1)
    manager = adapter.swApp.manager
    real_get = manager.GetStudy
    manager.GetStudy = lambda i: None if i == 5 else real_get(i)  # type: ignore[method-assign]
    manager.studies.extend([_Study("pad")] * 4)  # index 5 comes back as nothing

    sess = sim.SimulationSession(adapter)
    # six studies (A, B and four pads); index 5 returns nothing and is skipped
    assert [i for i, _s in sess.studies()] == [0, 1, 2, 3, 4]
    assert sess.study(None).Name == "B"


@pytest.mark.asyncio
async def test_counts_skip_missing_items() -> None:
    adapter = _Adapter()
    study = await _ready(adapter)
    lbc = study.LoadsAndRestraintsManager
    lbc.items.extend([None] * 98)  # index 99 comes back as nothing
    lbc.items.append(_Force())
    fixtures, loads = sim.SimulationSession(adapter).counts(study)
    assert (fixtures, loads) == (1, 99 - 98 + 1)


# ---- the real face resolution ----------------------------------------------------


def test_resolve_faces_ids_points_and_misses(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()  # use the real resolve_faces (and re-patch the rest)
    monkeypatch.setattr(sim, "_variant", lambda kind, value: value)
    face_a, face_b = object(), object()

    class _Inspector:
        def __init__(self, adapter: Any) -> None: ...

        def resolve(self, face_id: str) -> Any:
            if face_id == "pr1:gone":
                raise LookupError("That face no longer exists in the active part.")
            return face_a

        def summary(self, face: Any) -> dict[str, Any]:
            return {"face_id": "pr1:x", "surface": "plane", "area_mm2": 1.0}

    class _Selector:
        calls = 0

        def __init__(self, adapter: Any) -> None: ...

        def faces(self) -> list[Any]:
            _Selector.calls += 1
            return ["listed"]

        def face_at_point(self, faces: list[Any], point: list[float]) -> Any:
            if point == [9.0, 9.0, 9.0]:
                raise LookupError("No face found")
            return SimpleNamespace(handle=face_b)

    monkeypatch.setattr(fs, "FaceInspector", _Inspector)
    monkeypatch.setattr(fs, "FaceEdgeSelector", _Selector)
    sess = sim.SimulationSession(_Adapter())

    handles, summaries = sess.resolve_faces(["pr1:a", [1.0, 2.0, 3.0], [4.0, 5.0, 6.0]])
    assert handles == [face_a, face_b, face_b] and len(summaries) == 3
    assert _Selector.calls == 1  # the faces are listed once for all points
    with pytest.raises(LookupError, match="is not a face of the active part"):
        sess.resolve_faces([[9.0, 9.0, 9.0]])
    with pytest.raises(LookupError, match="no longer exists"):
        sess.resolve_faces(["pr1:gone"])


def test_variant_builds_pywin32_variants() -> None:
    pytest.importorskip("pythoncom")
    import importlib

    real = importlib.reload(sim)
    try:
        assert real._out_int().value == -1
        assert real._out_double().value == 0.0
        assert list(real._variant("doubles", [1.0]).value) == [1.0]
        assert real._code(real._out_int()) == -1
        assert real._code(5) == 5
    finally:
        importlib.reload(sim)
