"""Symmetry and torque helpers (``simulation_setup``), pure and over fake COM.

The fakes follow the 2026-12-03 probe (com-api-pitfalls #57): a reference
axis through a cylinder is ``Select4`` on the face, then ``InsertAxis2(True)``;
the new axis is ``FeatureByPositionReverse(0)``.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import features
from solidworks_mcp.adapters.solidworks import simulation_setup as setup

# ---- pure helpers ------------------------------------------------------------------


def _cyl(face_id: str, point: list[float], axis: list[float]) -> dict[str, Any]:
    return {
        "face_id": face_id,
        "surface": "cylinder",
        "axis_point_mm": point,
        "axis": axis,
    }


def test_axis_name_and_request_checks() -> None:
    assert setup.normalize_axis_name(None) is None
    assert setup.normalize_axis_name(" Axis1 ") == "Axis1"
    for bad in ("  ", 3):
        with pytest.raises(ValueError, match="reference axis's name"):
            setup.normalize_axis_name(bad)
    setup.check_torque_request("force", False, None)
    setup.check_torque_request("torque", False, "Axis1")
    with pytest.raises(ValueError, match="a force does not take it"):
        setup.check_torque_request("force", False, "Axis1")
    with pytest.raises(ValueError, match="per_length applies to a force"):
        setup.check_torque_request("torque", True, None)


def test_torque_axis_of_coaxial_cylinders() -> None:
    faces = [
        _cyl("a", [200.0, 0.0, 0.0], [-1.0, 0.0, 0.0]),
        _cyl("b", [50.0, 0.0, 0.0], [2.0, 0.0, 0.0]),  # same line, either sense
    ]
    assert setup.torque_axis(faces) == {
        "axis_point_mm": [200.0, 0.0, 0.0],
        "axis_direction": [-1.0, 0.0, 0.0],
    }


@pytest.mark.parametrize(
    ("faces", "message"),
    [
        ([{"face_id": "p", "surface": "plane"}], "needs cylindrical faces or axis"),
        (
            [{"face_id": "c", "surface": "cylinder", "axis": None}],
            "axis of cylinder 'c' could not be read",
        ),
        (
            [
                _cyl("a", [0.0, 0.0, 0.0], [1.0, 0.0, 0.0]),
                _cyl("b", [0.0, 0.0, 0.0], [0.0, 1.0, 0.0]),
            ],
            "not coaxial",
        ),
        (
            [
                _cyl("a", [0.0, 0.0, 0.0], [1.0, 0.0, 0.0]),
                _cyl("b", [0.0, 5.0, 0.0], [1.0, 0.0, 0.0]),
            ],
            "'b' does not share the axis of 'a'",
        ),
        ([], "at least one face"),
        ([_cyl("z", [0.0, 0.0, 0.0], [0.0, 0.0, 0.0])], "direction is zero"),
    ],
)
def test_torque_axis_refusals(faces: list[dict[str, Any]], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        setup.torque_axis(faces)


def test_reference_axis_geometry() -> None:
    got = setup.reference_axis_geometry([0.0, 0.0, 0.0, 0.0, 0.0, 0.2])
    assert got == {"axis_point_mm": [0.0, 0.0, 0.0], "axis_direction": [0.0, 0.0, 1.0]}
    assert setup.reference_axis_geometry(None) is None
    assert setup.reference_axis_geometry(["x"]) is None
    assert setup.reference_axis_geometry([0.0] * 3) is None
    assert setup.reference_axis_geometry([0.1] * 6) is None  # zero length


def test_torque_payload() -> None:
    plain = setup.torque_payload(
        {"reverse": False}, "Axis1", True, {"axis_point_mm": [1]}
    )
    assert plain["axis"] == {
        "name": "Axis1",
        "created": True,
        "axis_point_mm": [1],
        "axis_direction": None,
        "sense": "right-hand about axis_direction",
    }
    turned = setup.torque_payload({"reverse": True}, "A", False, None)
    assert turned["axis"]["sense"].endswith("(reversed)")
    assert turned["axis"]["axis_point_mm"] is None


# ---- COM side ------------------------------------------------------------------------


class _Sess:
    def __init__(self) -> None:
        self._adapter = SimpleNamespace()

    def flag(self, obj: Any, *names: str) -> Any:
        return obj

    def _try(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror the adapter's _attempt
            return default


class _Face:
    def __init__(self, ok: bool = True) -> None:
        self.ok = ok
        self.selected: list[tuple[bool, Any]] = []

    def Select4(self, append: bool, data: Any) -> bool:  # noqa: N802
        self.selected.append((append, data))
        return self.ok


class _Doc:
    def __init__(self, newest: Any = "axis") -> None:
        self.calls: list[str] = []
        self.SelectionManager = SimpleNamespace(CreateSelectData=lambda: "data")
        self.newest = SimpleNamespace(Name="Axis1") if newest == "axis" else newest
        self.features: dict[str, Any] = {}

    def ClearSelection2(self, all_: bool) -> None:  # noqa: N802
        self.calls.append("clear")

    def InsertAxis2(self, auto: bool) -> bool:  # noqa: N802
        self.calls.append("insert")
        return True

    def FeatureByPositionReverse(self, i: int) -> Any:  # noqa: N802
        return self.newest

    def FeatureByName(self, name: str) -> Any:  # noqa: N802
        return self.features.get(name)


def _counts(monkeypatch: pytest.MonkeyPatch, *values: int | None) -> None:
    seq = iter(values)
    monkeypatch.setattr(features, "_feature_count", lambda adapter: next(seq))


def test_axis_through_face(monkeypatch: pytest.MonkeyPatch) -> None:
    _counts(monkeypatch, 19, 20)
    doc, face = _Doc(), _Face()

    feature, name = setup.axis_through_face(_Sess(), doc, face)

    assert name == "Axis1" and feature is doc.newest
    assert face.selected == [(False, "data")]
    assert doc.calls == ["clear", "insert", "clear"]


def test_axis_through_face_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    _counts(monkeypatch, 19)
    with pytest.raises(RuntimeError, match="could not be selected"):
        setup.axis_through_face(_Sess(), _Doc(), _Face(ok=False))
    for counts in ((19, 19), (None, 20)):
        _counts(monkeypatch, *counts)
        with pytest.raises(RuntimeError, match="did not create a reference axis"):
            setup.axis_through_face(_Sess(), _Doc(), _Face())
    for newest in (None, SimpleNamespace(Name="")):
        _counts(monkeypatch, 1, 2)
        with pytest.raises(RuntimeError, match="could not be read back"):
            setup.axis_through_face(_Sess(), _Doc(newest), _Face())


def _axis_feature(kind: str, params: Any) -> Any:
    spec = SimpleNamespace(GetRefAxisParams=lambda: params)
    return SimpleNamespace(
        GetTypeName2=lambda: kind, GetSpecificFeature2=lambda: spec, Name="A"
    )


def test_named_axis() -> None:
    doc = _Doc()
    doc.features = {
        "Axis1": _axis_feature("RefAxis", [0.0, 0.0, 0.0, 0.1, 0.0, 0.0]),
        "Plane1": _axis_feature("RefPlane", None),
        "Odd": SimpleNamespace(),  # nothing readable: taken as found
    }

    feature, geometry = setup.named_axis(_Sess(), doc, "Axis1")
    assert feature is doc.features["Axis1"]
    assert geometry == {
        "axis_point_mm": [0.0, 0.0, 0.0],
        "axis_direction": [1.0, 0.0, 0.0],
    }
    assert setup.named_axis(_Sess(), doc, "Odd") == (doc.features["Odd"], None)
    for name in ("Plane1", "Nope"):
        with pytest.raises(LookupError, match=f"No reference axis named '{name}'"):
            setup.named_axis(_Sess(), doc, name)


# ---- listing and removing study items ------------------------------------------------


def test_classify_items() -> None:
    assert setup.classify_item(2, 2, None) == ("fixture", "symmetry")
    assert setup.classify_item(2, 7, None) == ("fixture", "restraint 7")
    assert setup.classify_item(2, None, None) == ("fixture", "fixture")
    assert setup.classify_item(3, None, 2) == ("load", "torque")
    assert setup.classify_item(3, None, 0) == ("load", "force")
    assert setup.classify_item(3, None, 9) == ("load", "force 9")
    assert setup.classify_item(3, None, None) == ("load", "force")
    assert setup.classify_item(1, None, None) == ("load", "pressure")
    assert setup.classify_item(11, None, None) == ("load", "remote")
    assert setup.classify_item(34, None, None) == ("connector", "pin")
    assert setup.classify_item(99, None, None) == ("other", "type 99")
    assert setup.classify_item(None, None, None) == ("other", "type None")


def test_items_counts_and_lookup() -> None:
    item = setup.setup_item("Fixed-1", "fixture", "fixed", "1", 0)
    assert item == {
        "name": "Fixed-1",
        "kind": "fixture",
        "type": "fixed",
        "entity_count": 1,
        "suppressed": False,
    }
    assert (
        setup.setup_item("C", "mesh_control", "mesh_control", None, None)["suppressed"]
        is None
    )
    assert setup.setup_item("F", "load", "force", 1, 1)["suppressed"] is True
    items = [item, setup.setup_item("Force-1", "load", "force", 1, 0)]
    assert setup.kind_counts(items) == {
        "fixture": 1,
        "load": 1,
        "contact_set": 0,
        "connector": 0,
        "mesh_control": 0,
    }
    assert setup.kind_counts([{"kind": "other"}])["other"] == 1
    assert setup.find_item(items, "Force-1", "S") is items[1]
    assert setup.find_item(items, "force-1", "S") is items[1]
    with pytest.raises(LookupError, match=r"items: Fixed-1, Force-1\); nothing"):
        setup.find_item(items, "Force-9", "S")
    with pytest.raises(LookupError, match="items: none"):
        setup.find_item([], "X", "S")
    assert setup.validate_item_name(" Force-1 ") == "Force-1"
    for bad in ("", "  ", None, 3):
        with pytest.raises(ValueError, match="study item's name"):
            setup.validate_item_name(bad)
    assert setup.public([{"name": "A", "_owner": "lbc"}]) == [{"name": "A"}]


class _Item(SimpleNamespace):
    pass


class _Lbc:
    def __init__(self, items: list[Any]) -> None:
        self.items = items
        self.deleted: list[str] = []
        self.obeys = True

    @property
    def Count(self) -> int:  # noqa: N802
        return len(self.items)

    def GetLoadsAndRestraints(self, i: int, err: Any) -> Any:  # noqa: N802
        return self.items[i]

    def DeleteLoadsAndRestraints(self, name: str) -> None:  # noqa: N802
        self.deleted.append(name)
        if self.obeys:
            self.items = [o for o in self.items if o is None or o.Name != name]


class _Contacts:
    def __init__(self, sets: list[Any]) -> None:
        self.sets = sets
        self.deleted: list[str] = []

    @property
    def ContactSetCount(self) -> int:  # noqa: N802
        return len(self.sets)

    def GetContactSetAt(self, i: int) -> Any:  # noqa: N802
        return self.sets[i]

    def DeleteContactSet(self, name: str) -> None:  # noqa: N802
        self.deleted.append(name)
        self.sets = [c for c in self.sets if c is None or c.ContactName != name]


class _MeshControls:
    def __init__(self, controls: list[Any]) -> None:
        self.controls = controls
        self.deleted: list[str] = []

    @property
    def MeshControlCount(self) -> int:  # noqa: N802
        return len(self.controls)

    def GetMeshControlAt(self, i: int) -> Any:  # noqa: N802
        return self.controls[i]

    def DeleteMeshControl(self, name: str) -> None:  # noqa: N802
        self.deleted.append(name)
        self.controls = [c for c in self.controls if c is None or c.Name != name]


def _study(contacts: bool = True, results: Any = None) -> Any:
    lbc = _Lbc(
        [
            _Item(Name="Fixed-1", Type=2, RestraintType=0, EntityCount=1, State=0),
            None,
            _Item(Name="Torque-1", Type=3, ForceType=2, EntityCount=2, State=1),
            _Item(Name="Pin Connector-1", Type=34, EntityCount=2, State=0),
        ]
    )
    sets = _Contacts(
        [
            _Item(
                ContactName="Local Interaction-1",
                ContactSetType=0,
                State=0,
                SourceEntityCount=1,
                TargetEntityCount=2,
            ),
            None,
            _Item(ContactName="Odd-1", ContactSetType=9, State=0),
        ]
    )
    mesh = _MeshControls([_Item(Name="Control-1", EntityCount=1), None])
    return SimpleNamespace(
        Name="S",
        LoadsAndRestraintsManager=lbc,
        ContactManager=sets if contacts else None,
        Mesh=mesh,
        Results=results,
    )


@pytest.fixture
def _plain_outs(monkeypatch: pytest.MonkeyPatch) -> None:
    from solidworks_mcp.adapters.solidworks import simulation as sim

    monkeypatch.setattr(sim, "_out_int", lambda: None)


@pytest.mark.usefixtures("_plain_outs")
def test_read_setup_lists_every_kind() -> None:
    items = setup.public(setup.read_setup(_Sess(), _study()))

    assert [(i["name"], i["kind"], i["type"]) for i in items] == [
        ("Fixed-1", "fixture", "fixed"),
        ("Torque-1", "load", "torque"),
        ("Pin Connector-1", "connector", "pin"),
        ("Local Interaction-1", "contact_set", "no_penetration"),
        ("Odd-1", "contact_set", "contact"),
        ("Control-1", "mesh_control", "mesh_control"),
    ]
    assert items[1]["suppressed"] is True and items[3]["entity_count"] == 3
    assert items[4]["entity_count"] == 0
    part = setup.public(setup.read_setup(_Sess(), _study(contacts=False)))
    assert [i["kind"] for i in part] == ["fixture", "load", "connector", "mesh_control"]


@pytest.mark.usefixtures("_plain_outs")
def test_delete_item_uses_each_managers_call() -> None:
    study = _study()
    for item in setup.read_setup(_Sess(), study):
        setup.delete_item(_Sess(), study, item)
    assert study.LoadsAndRestraintsManager.deleted == [
        "Fixed-1",
        "Torque-1",
        "Pin Connector-1",
    ]
    assert study.ContactManager.deleted == ["Local Interaction-1", "Odd-1"]
    assert study.Mesh.deleted == ["Control-1"]


class _SetupAdapter(setup.SolidWorksSimulationSetupMixin):
    def __init__(self, study: Any) -> None:
        self.currentModel = object()
        self.target = study

    def _sim(self, operation: str, fn: Any) -> Any:
        from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus

        sess = _Sess()
        sess.study = lambda name: (  # type: ignore[attr-defined]
            self.target
            if name in (None, "S")
            else (_ for _ in ()).throw(LookupError(f"No study named {name!r}"))
        )
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn(sess))
        except Exception as exc:  # noqa: BLE001 - mirror the adapter
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {operation}: {exc}"
            )


@pytest.fixture
def _doc_ok(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
    from solidworks_mcp.adapters.solidworks import simulation_assembly as asm

    refused: list[str] = []

    def problem(adapter: Any, operation: str) -> Any:
        if refused:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        return None

    monkeypatch.setattr(asm, "study_doc_problem", problem)
    return refused


@pytest.mark.asyncio
@pytest.mark.usefixtures("_plain_outs")
async def test_list_and_remove_through_the_mixin(_doc_ok: list[str]) -> None:
    adapter = _SetupAdapter(_study(results=object()))

    listed = await adapter.list_study_setup()
    removed = await adapter.remove_study_item("torque-1")
    contact = await adapter.remove_study_item("Local Interaction-1", "S")

    assert listed.data["counts"]["contact_set"] == 2
    assert listed.data["study"] == "S"
    assert removed.data == {
        "study": "S",
        "removed": {"name": "Torque-1", "kind": "load", "type": "torque"},
        "counts": {
            "fixture": 1,
            "load": 0,
            "contact_set": 2,
            "connector": 1,
            "mesh_control": 1,
        },
        "results_stale": True,
    }
    assert contact.data["counts"]["contact_set"] == 1


@pytest.mark.asyncio
@pytest.mark.usefixtures("_plain_outs")
async def test_remove_refusals(_doc_ok: list[str]) -> None:
    study = _study()
    adapter = _SetupAdapter(study)

    unknown = await adapter.remove_study_item("Force-9")
    blank = await adapter.remove_study_item(" ")
    study.LoadsAndRestraintsManager.obeys = False
    stuck = await adapter.remove_study_item("Fixed-1")
    fresh = _SetupAdapter(_study())
    _doc_ok.append("refuse")
    no_doc = await fresh.list_study_setup()
    no_doc_remove = await fresh.remove_study_item("Fixed-1")

    assert "has no item named 'Force-9'" in (unknown.error or "")
    assert "Fixed-1, Torque-1" in (unknown.error or "")
    assert "study item's name" in (blank.error or "")
    assert "did not remove 'Fixed-1'" in (stuck.error or "")
    assert (
        no_doc.error == "No active model" and no_doc_remove.error == "No active model"
    )
