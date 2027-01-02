"""List, edit and delete mates (``mates``), pure and over fake COM.

The fakes follow the 2026-12-05 probe (com-api-pitfalls #65): the mates are
the ``MateGroup`` feature's sub-features; ``IMate2`` gives the type,
alignment, flip, components and the dimension a distance or angle is set
through.
"""

from __future__ import annotations

import math
import re
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import configurations as cf
from solidworks_mcp.adapters.solidworks import io
from solidworks_mcp.adapters.solidworks import mates as mt

# ---- pure helpers ------------------------------------------------------------------


def test_inputs() -> None:
    assert mt.mate_name(" Distance1 ") == "Distance1"
    for bad in ("", " ", None, 3):
        with pytest.raises(ValueError, match="name must be a mate's name"):
            mt.mate_name(bad)
    assert mt.edit_request(30, None, False) == (30.0, None, False)
    assert mt.edit_request(0, None, True) == (0.0, None, True)
    assert mt.edit_request(None, 60, False) == (None, 60.0, False)
    assert mt.edit_request(None, None, True) == (None, None, True)
    with pytest.raises(ValueError, match="nothing to change"):
        mt.edit_request(None, None, False)
    with pytest.raises(ValueError, match="not both"):
        mt.edit_request(1, 2, False)
    for bad in (-1, True, "5", float("inf")):
        with pytest.raises(ValueError, match="distance_mm must be zero or more"):
            mt.edit_request(bad, None, False)
    with pytest.raises(ValueError, match="angle_deg must be a positive number"):
        mt.edit_request(None, 0, False)
    with pytest.raises(ValueError, match="at most 180"):
        mt.edit_request(None, 181, False)


def test_describe_and_messages() -> None:
    raw = {
        "name": "Distance1",
        "type": 5,
        "alignment": 1,
        "flipped": False,
        "components": ["a-1", "a-2"],
        "value": 0.015,
        "suppressed": False,
    }
    assert mt.describe(raw) == {
        "name": "Distance1",
        "type": "distance",
        "alignment": "anti_aligned",
        "flipped": False,
        "components": ["a-1", "a-2"],
        "distance_mm": 15.0,
        "angle_deg": None,
        "limits": None,
        "suppressed": False,
    }
    angle = mt.describe({"type": 6, "value": math.pi / 6, "alignment": 9})
    assert angle["angle_deg"] == 30.0 and angle["alignment"] == 9
    assert angle["components"] == []
    assert mt.describe({"type": 99})["type"] == "type 99"
    assert mt.describe({"type": 5})["distance_mm"] is None
    assert "it has: none. Use list_mates" in mt.unknown_mate("X", [])
    assert mt.wrong_kind("Angle1", "angle", "distance") == (
        "'Angle1' is an angle mate: only a distance mate takes distance_mm."
    )
    assert "takes angle_deg" in mt.wrong_kind("D", "distance", "angle")
    assert mt.moved({"a": 1, "b": 2}, {"a": 1, "b": 3, "c": 4}) == ["b"]


# ---- fake COM ----------------------------------------------------------------------


#: The fake assembly's active configuration (a mate value can differ per one).
_ACTIVE = ["Default"]


class _Dim:
    def __init__(self, value: float) -> None:
        self.base = value
        self.by_config: dict[str, float] = {}
        self.calls: list[Any] = []
        self.ignore_named = False
        self.status = 0
        self.takes: Any = lambda value: value

    @property
    def SystemValue(self) -> float:  # noqa: N802
        return self.by_config.get(_ACTIVE[0], self.base)

    @SystemValue.setter
    def SystemValue(self, value: float) -> None:  # noqa: N802
        self.base = value

    def SetSystemValue3(self, value: float, where: int, configs: Any) -> int:  # noqa: N802
        self.calls.append((round(value, 6), where))
        if self.status:
            return self.status
        if where == 2:
            self.base, self.by_config = self.takes(value), {}
        elif where == 1:
            self.by_config[_ACTIVE[0]] = value
        elif not self.ignore_named:
            for config in configs:
                self.by_config[config] = value
        return 0


class _Display:
    def __init__(self, dim: _Dim | None) -> None:
        self.dim = dim

    def GetDimension2(self, index: int) -> Any:  # noqa: N802
        return self.dim


class _Comp:
    def __init__(self, name: str) -> None:
        self.Name2 = name


class _Entity:
    def __init__(self, name: str) -> None:
        self.ReferenceComponent = _Comp(name)


class _Mate:
    def __init__(self, kind: int, value: float | None) -> None:
        self.Type = kind
        self.Alignment = 0
        self.Flipped = False
        self.dim = None if value is None else _Dim(value)
        self.DisplayDimension = None if value is None else _Display(self.dim)

    def GetMateEntityCount(self) -> int:  # noqa: N802
        return 2

    def MateEntity(self, index: int) -> Any:  # noqa: N802
        return _Entity(f"block-{index + 1}")


class _Definition:
    def __init__(self, alignment: int) -> None:
        self.MateAlignment = alignment


class _Feature:
    def __init__(self, doc: _Assembly, name: str, kind: str, mate: Any = None) -> None:
        self.doc, self.Name, self.kind, self.mate = doc, name, kind, mate
        self.subs: list[_Feature] = []
        self.selectable = True
        self.definition = True
        self.accept = True

    def GetDefinition(self) -> Any:  # noqa: N802
        return _Definition(self.mate.Alignment) if self.definition else None

    def ModifyDefinition(self, data: Any, model: Any, component: Any) -> bool:  # noqa: N802
        assert component == "<null dispatch>"  # never None: a type mismatch
        if self.accept == "raise":
            raise RuntimeError("Type mismatch.")
        if self.accept:
            self.mate.Alignment = data.MateAlignment
        return self.accept

    def GetTypeName2(self) -> str:  # noqa: N802
        return self.kind

    def GetNextFeature(self) -> Any:  # noqa: N802
        tree = self.doc.tree
        i = tree.index(self)
        return tree[i + 1] if i + 1 < len(tree) else None

    def GetFirstSubFeature(self) -> Any:  # noqa: N802
        return self.subs[0] if self.subs else None

    def GetNextSubFeature(self) -> Any:  # noqa: N802
        group = self.doc.group.subs
        i = group.index(self)
        return group[i + 1] if i + 1 < len(group) else None

    def GetSpecificFeature2(self) -> Any:  # noqa: N802
        return self.mate

    def IsSuppressed2(self, kind: int, configs: Any) -> Any:  # noqa: N802
        return (False,)

    def Select2(self, append: bool, mark: int) -> bool:  # noqa: N802
        self.doc.selected = self
        return self.selectable


class _Config:
    @property
    def Name(self) -> str:  # noqa: N802
        return _ACTIVE[0]


class _Manager:
    ActiveConfiguration = _Config()


class _Assembly:
    ConfigurationManager = _Manager()

    def __init__(self) -> None:
        self.group = _Feature(self, "Mates", "MateGroup")
        self.tree = [_Feature(self, "Origin", "OriginProfileFeature"), self.group]
        self.distance = _Mate(5, 0.015)
        self.angle = _Mate(6, math.pi / 6)
        self.group.subs = [
            _Feature(self, "Coincident1", "MateCoincident", _Mate(0, None)),
            _Feature(self, "Distance1", "MateDistanceDim", self.distance),
            _Feature(self, "Angle1", "MatePlanarAngleDim", self.angle),
        ]
        self.selected: Any = None
        self.rebuild_ok = True
        self.keep = False
        self.position = 5.0

        self.configs = ["Default", "PoseB"]
        self.show_ok = True

    def GetConfigurationNames(self) -> list[str]:  # noqa: N802
        return list(self.configs)

    def ShowConfiguration2(self, name: str) -> bool:  # noqa: N802
        if self.show_ok and name in self.configs:
            _ACTIVE[0] = name
            return True
        return False

    def FirstFeature(self) -> Any:  # noqa: N802
        return self.tree[0]

    def EditRebuild3(self) -> bool:  # noqa: N802
        if self.rebuild_ok:
            self.position = self.distance.dim.SystemValue * 1000 - 10
        return self.rebuild_ok

    def ClearSelection2(self, all_: bool) -> None:  # noqa: N802
        self.selected = None

    def EditDelete(self) -> None:  # noqa: N802
        if self.selected is not None and not self.keep:
            self.group.subs.remove(self.selected)


class _Mixin(mt.SolidWorksMatesMixin):
    def __init__(self) -> None:
        self.currentModel = _Assembly()

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror the adapter
            return default

    def _handle_com_operation(self, name: str, fn: Any) -> Any:
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
        except Exception as exc:  # noqa: BLE001 - mirror the adapter
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {exc}"
            )


@pytest.fixture
def asm(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 2)
    monkeypatch.setattr(mt, "_null", lambda: "<null dispatch>")
    monkeypatch.setattr(cf, "_names_variant", lambda names: list(names))
    _ACTIVE[0] = "Default"
    monkeypatch.setattr(
        io,
        "_component_transforms",
        lambda adapter, assembly: {
            "block-1": (0.0,),
            "block-2": (round(adapter.currentModel.position, 6),),
        },
    )
    return _Mixin()


def test_newest_mate_name(asm: _Mixin) -> None:
    """add_mate names the mate it made: the last one in the mate group."""
    assert mt.newest_mate_name(asm) == "Angle1"
    asm.currentModel.group.subs.clear()
    assert mt.newest_mate_name(asm) is None


@pytest.mark.asyncio
async def test_list_mates(asm: _Mixin) -> None:
    result = await asm.list_mates()

    assert result.data["count"] == 3
    coincident, distance, angle = result.data["mates"]
    assert coincident["type"] == "coincident" and coincident["distance_mm"] is None
    assert distance["distance_mm"] == 15.0 and distance["suppressed"] is False
    assert distance["components"] == ["block-1", "block-2"]
    assert angle["angle_deg"] == pytest.approx(30.0)


@pytest.mark.asyncio
async def test_no_mate_group(asm: _Mixin) -> None:
    asm.currentModel.tree = asm.currentModel.tree[:1]

    result = await asm.list_mates()

    assert result.data == {"mates": [], "count": 0}


@pytest.mark.asyncio
async def test_edit_a_distance_an_angle_and_a_flip(asm: _Mixin) -> None:
    doc = asm.currentModel

    distance = await asm.edit_mate("distance1", distance_mm=30)
    angle = await asm.edit_mate("Angle1", angle_deg=60)
    flipped = await asm.edit_mate("Coincident1", flip=True)

    assert distance.data["mate"]["distance_mm"] == 30.0
    assert distance.data["before"]["distance_mm"] == 15.0
    assert distance.data["moved_components"] == ["block-2"]
    assert doc.distance.dim.calls == [(0.03, 2)]
    assert angle.data["mate"]["angle_deg"] == pytest.approx(60.0)
    assert angle.data["moved_components"] == []
    # a coincident mate turns over through its alignment, not Flipped
    assert flipped.data["mate"]["alignment"] == "anti_aligned"
    assert flipped.data["before"]["alignment"] == "aligned"
    back = await asm.edit_mate("Coincident1", flip=True)
    assert back.data["mate"]["alignment"] == "aligned"
    side = await asm.edit_mate("Angle1", flip=True)
    assert side.data["mate"]["flipped"] is True


def test_mate_scope() -> None:
    assert mt.mate_scope(None, False) == ("all", [])
    assert mt.mate_scope(None, True) == ("all", [])
    assert mt.mate_scope("all", True) == ("all", [])
    assert mt.mate_scope("this", False) == ("this", [])
    assert mt.mate_scope(["PoseB", "PoseB"], False) == ("named", ["PoseB"])
    with pytest.raises(ValueError, match="flip turns the mate over in every"):
        mt.mate_scope("this", True)
    with pytest.raises(ValueError, match="configurations must be"):
        mt.mate_scope(3, False)


@pytest.mark.asyncio
async def test_a_value_for_one_configuration(asm: _Mixin) -> None:
    doc = asm.currentModel

    this = await asm.edit_mate("Distance1", distance_mm=30, configurations="this")
    named = await asm.edit_mate("Distance1", distance_mm=60, configurations=["poseb"])
    angle = await asm.edit_mate("Angle1", angle_deg=45, configurations="PoseB")

    assert this.data["scope"] == "this" and this.data["values"] == {"Default": 30.0}
    assert this.data["active"] == "Default"
    assert doc.distance.dim.calls == [(0.03, 1), (0.06, 3)]
    assert named.data["values"] == {"PoseB": 60.0}
    assert named.data["mate"]["distance_mm"] == 30.0  # Default is still active
    assert doc.distance.dim.by_config == {"Default": 0.03, "PoseB": 0.06}
    assert angle.data["values"] == {"PoseB": pytest.approx(45.0)}
    assert _ACTIVE[0] == "Default"


@pytest.mark.asyncio
async def test_a_value_for_one_configuration_refused(asm: _Mixin) -> None:
    doc = asm.currentModel

    unknown = await asm.edit_mate("Distance1", distance_mm=30, configurations="Nope")
    flip = await asm.edit_mate("Distance1", flip=True, configurations="this")
    doc.distance.dim.ignore_named = True
    ignored = await asm.edit_mate("Distance1", distance_mm=30, configurations="PoseB")
    doc.distance.dim.ignore_named = False
    doc.rebuild_ok = False
    put_back = await asm.edit_mate("Distance1", distance_mm=30, configurations="PoseB")
    doc.rebuild_ok = True
    doc.show_ok = False
    stuck = await asm.edit_mate("Distance1", distance_mm=30, configurations="PoseB")

    assert "No configuration named 'Nope'" in (unknown.error or "")
    assert "flip turns the mate over" in (flip.error or "")
    assert "was set to 30.0 but reads back PoseB: 15.0." in (ignored.error or "")
    assert "could not be rebuilt" in (put_back.error or "")
    assert doc.distance.dim.by_config == {"PoseB": pytest.approx(0.015)}
    assert "did not activate configuration 'PoseB'" in (stuck.error or "")
    assert _ACTIVE[0] == "Default"


@pytest.mark.asyncio
async def test_a_value_in_the_active_configuration_put_back(asm: _Mixin) -> None:
    doc = asm.currentModel
    doc.rebuild_ok = False

    result = await asm.edit_mate("Distance1", distance_mm=30, configurations="this")

    assert "could not be rebuilt" in (result.error or "")
    assert doc.distance.dim.by_config == {"Default": pytest.approx(0.015)}


@pytest.mark.asyncio
async def test_a_flip_that_changes_nothing_is_an_error(asm: _Mixin) -> None:
    doc = asm.currentModel
    coincident = doc.group.subs[0]

    coincident.definition = False
    no_definition = await asm.edit_mate("Coincident1", flip=True)
    coincident.definition, coincident.accept = True, False
    refused = await asm.edit_mate("Coincident1", flip=True)
    coincident.accept = "raise"
    mismatch = await asm.edit_mate("Coincident1", flip=True)
    coincident.accept = True
    stuck = _Mate(2, None)  # perpendicular: Flipped does nothing
    doc.group.subs.append(_Feature(doc, "Perpendicular1", "MatePerpendicular", stuck))
    type(stuck).Flipped = property(lambda self: False, lambda self, v: None)
    try:
        unchanged = await asm.edit_mate("Perpendicular1", flip=True)
    finally:
        del type(stuck).Flipped
    doc.rebuild_ok = False
    put_back = await asm.edit_mate("Coincident1", flip=True)

    assert "gave no definition for the mate" in (no_definition.error or "")
    assert "refused the mate's new alignment" in (refused.error or "")
    assert "new alignment: Type mismatch." in (mismatch.error or "")
    assert "did not flip mate 'Perpendicular1'" in (unchanged.error or "")
    assert "could not be rebuilt" in (put_back.error or "")
    assert coincident.mate.Alignment == 0


@pytest.mark.asyncio
async def test_edit_refusals(asm: _Mixin) -> None:
    doc = asm.currentModel

    nothing = await asm.edit_mate("Distance1")
    unknown = await asm.edit_mate("Nope", distance_mm=5)
    wrong = await asm.edit_mate("Angle1", distance_mm=5)
    wrong_angle = await asm.edit_mate("Distance1", angle_deg=5)
    doc.distance.DisplayDimension = None
    no_dim = await asm.edit_mate("Distance1", distance_mm=5)
    doc.distance.DisplayDimension = _Display(None)  # a display with no dimension
    no_dim_either = await asm.edit_mate("Distance1", distance_mm=5)
    doc.distance.DisplayDimension = _Display(doc.distance.dim)
    doc.rebuild_ok = False
    stuck = await asm.edit_mate("Distance1", distance_mm=50, flip=True)

    assert "nothing to change" in (nothing.error or "")
    assert "No mate named 'Nope'" in (unknown.error or "")
    assert "'Angle1' is an angle mate" in (wrong.error or "")
    assert "only an angle mate takes angle_deg" in (wrong_angle.error or "")
    assert "gave no dimension for mate 'Distance1'" in (no_dim.error or "")
    assert "gave no dimension for mate 'Distance1'" in (no_dim_either.error or "")
    assert "could not be rebuilt with mate 'Distance1' changed" in (stuck.error or "")
    assert doc.distance.dim.SystemValue == 0.015  # put back
    assert doc.distance.Flipped is False


@pytest.mark.asyncio
async def test_delete_mate(asm: _Mixin) -> None:
    doc = asm.currentModel

    deleted = await asm.delete_mate("Distance1")
    bad = await asm.delete_mate(" ")
    unknown = await asm.delete_mate("Distance1")
    doc.group.subs[0].selectable = False
    unselected = await asm.delete_mate("Coincident1")
    doc.group.subs[0].selectable = True
    doc.keep = True
    kept = await asm.delete_mate("Coincident1")

    assert deleted.data["deleted"] == "Distance1" and deleted.data["count"] == 2
    assert [m["name"] for m in deleted.data["mates"]] == ["Coincident1", "Angle1"]
    assert "name must be a mate's name" in (bad.error or "")
    assert "No mate named 'Distance1'" in (unknown.error or "")
    assert "did not select mate 'Coincident1'" in (unselected.error or "")
    assert "did not delete mate 'Coincident1'" in (kept.error or "")


@pytest.mark.asyncio
async def test_mates_need_an_assembly(
    asm: _Mixin, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)
    part = await asm.list_mates()
    asm.currentModel = None
    none = await asm.delete_mate("Distance1")

    assert part.error == "list_mates requires an active assembly document."
    assert none.error == "No active model"


def test_suppressed_flags() -> None:
    assert mt._suppressed((False, True)) is True
    assert mt._suppressed(()) is None
    assert mt._suppressed(None) is None
    assert mt._suppressed(1) is True


def test_limit_requests_and_readback() -> None:
    assert mt.limit_request("coincident", 0, 0, None) is None
    assert mt.limit_request("distance", 30, 0, [10, 50]) == pytest.approx((0.01, 0.05))
    assert mt.limit_request("angle", 0, 30, (10, 60)) == pytest.approx(
        (math.radians(10), math.radians(60))
    )
    for args, message in (
        (("lock", 0, 0, [0, 1]), "not a lock mate"),
        (("distance", 5, 0, [1]), "Give both the minimum and the maximum, in mm"),
        (("angle", 0, 5, ["a", "b"]), "in degrees"),
        (("distance", 5, 0, [-1, 10]), "zero or more and below the maximum"),
        (("distance", 5, 0, [10, 10]), "zero or more and below the maximum"),
        (("angle", 0, 90, [0, 200]), "at most 180 degrees"),
        (("distance", 60, 0, [10, 50]), "distance (60 mm) must lie between"),
    ):
        with pytest.raises(ValueError, match=re.escape(message)):
            mt.limit_request(*args)

    assert mt.limits_of("distance", 0.03, -0.02, 0.02) == {"min": 10.0, "max": 50.0}
    assert mt.limits_of(
        "angle", math.radians(30), math.radians(-20), math.radians(30)
    ) == {
        "min": 10.0,
        "max": 60.0,
    }
    assert mt.limits_of("coincident", 0.0, -1, 1) is None
    assert mt.limits_of("distance", None, -1, 1) is None
    assert mt.limits_of("distance", 0.03, None, 1) is None
    assert mt.limits_of("distance", 0.03, 0.0, 0.0) is None
    limited = mt.describe({"type": 5, "value": 0.03, "min_var": -0.02, "max_var": 0.02})
    assert limited["limits"] == {"min": 10.0, "max": 50.0}


@pytest.fixture
def wrist(asm: _Mixin, monkeypatch: pytest.MonkeyPatch) -> Any:
    from unittest.mock import MagicMock

    top = MagicMock()
    top.GetTitle.return_value = "Arm"
    top.GetPathName.return_value = "Arm.SLDASM"
    child = asm.currentModel
    child.Visible = False
    child.GetPathName = lambda: "Wrist.SLDASM"
    child.GetTitle = lambda: "Wrist"
    child.Save3 = MagicMock(return_value=True)
    comp = MagicMock()
    comp.GetPathName.return_value = "Wrist.SLDASM"
    comp.GetModelDoc2.return_value = child
    comp.ReferencedConfiguration = "Default"
    asm.currentModel = top
    asm.swApp = MagicMock()
    asm.swApp.OpenDoc6.return_value = child
    asm.swApp.ActivateDoc3.side_effect = lambda title, *args: (
        top if title == "Arm.SLDASM" else child
    )
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, *names: obj)
    monkeypatch.setattr(io, "_find_components", lambda *args: {"Wrist-1": comp})
    return asm, top, child, comp


@pytest.mark.asyncio
async def test_hidden_child_then_visible_child(wrist: Any) -> None:
    asm, top, child, comp = wrist
    comp.GetModelDoc2.return_value = None
    listed = await asm.list_mates("Wrist-1")
    assert listed.data["count"] == 3
    asm.swApp.CloseDoc.assert_called_once_with("Wrist.SLDASM")
    child.Save3.assert_not_called()
    top.EditRebuild3.assert_not_called()
    child.Visible = True
    comp.GetModelDoc2.return_value = child
    deleted = await asm.delete_mate("Distance1", "Wrist-1")
    assert deleted.data["count"] == 2 and deleted.data["mated_in"] == "Wrist.SLDASM"
    child.Save3.assert_called_once()
    asm.swApp.CloseDoc.assert_called_once()
    top.EditRebuild3.assert_called_once()
    assert asm.currentModel is top


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        ("part", "saved subassembly"),
        ("open", "Could not open"),
        ("wrong", "Could not activate"),
        ("config", "Activate configuration"),
        ("save", "Could not save"),
        ("save bits", "Could not save .*error 1"),
        ("still dirty", "Could not save"),
        ("read", "identify the new mate"),
        ("restore", "restore Arm"),
        ("rebuild", "rebuild Arm"),
    ],
)
def test_scoped_edit_errors(wrist: Any, failure: str, reason: str) -> None:
    asm, top, child, comp = wrist
    if failure == "part":
        comp.GetPathName.return_value = "block.sldprt"
    if failure == "open":
        asm.swApp.OpenDoc6.return_value = None
    if failure == "wrong":
        child.GetPathName = lambda: "other.SLDASM"
    if failure == "config":
        comp.ReferencedConfiguration = "B"
    if failure == "save":
        child.Save3.return_value = False
    if failure == "still dirty":
        child.GetSaveFlag = lambda: True
    if failure == "save bits":

        def save(_options: Any, errors: Any, _warnings: Any) -> bool:
            errors.value = 1
            return True

        child.Save3.side_effect = save
    if failure == "restore":
        asm.swApp.ActivateDoc3.side_effect = [child, None]
    if failure == "rebuild":
        top.EditRebuild3.return_value = False
    with pytest.raises((RuntimeError, ValueError), match=reason):
        mt.scoped_mate(asm, "add_mate", "Wrist-1", dict)
    assert asm.currentModel is top
    asm.swApp.CloseDoc.assert_not_called()


def test_local_add_reads_new_feature(wrist: Any) -> None:
    asm, top, child, _ = wrist
    feature = child.group.subs.pop(1)

    def add() -> dict[str, Any]:
        assert asm.currentModel is child
        child.group.subs.append(feature)
        return {"mate_type": "distance"}

    result = mt.scoped_mate(asm, "add_mate", "Wrist-1", add)
    assert result["readback"]["distance_mm"] == 15
    assert result["name"] == "Distance1"
    assert asm.currentModel is top


@pytest.mark.asyncio
async def test_sweep_rebuilds_and_restores_active_only(asm: _Mixin) -> None:
    from unittest.mock import AsyncMock

    doc = asm.currentModel
    doc.distance.dim.by_config["PoseB"] = 0.08
    asm.list_components = AsyncMock(
        return_value=AdapterResult(
            status=AdapterResultStatus.SUCCESS, data=["block-1", "block-2"]
        )
    )
    observed = []

    async def inspect(options: dict[str, Any]) -> AdapterResult:
        assert options["coincident"]
        observed.append((doc.position, doc.distance.Flipped))
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"interference_count": 0, "interferences": []},
        )

    asm.check_interference = inspect
    result = await asm.sweep_mate("Distance1", 30, -10, 3)
    assert result.is_success, result.error
    assert observed == [(20, False), (0, False), (0, True)]
    assert result.data["restored_value"] == 15
    assert not doc.distance.Flipped
    assert doc.distance.dim.by_config == {"Default": 0.015, "PoseB": 0.08}
    assert doc.position == 5


@pytest.mark.asyncio
async def test_a_refused_value_is_an_error_and_keeps_every_pose(asm: _Mixin) -> None:
    """In the default scope a refused value was reported as "Set Distance1"."""
    doc = asm.currentModel
    dim = doc.distance.dim
    dim.by_config["PoseB"] = 0.08
    dim.status = 3
    doc.GetEquationMgr = lambda: SimpleNamespace(
        GetCount=lambda: 1,
        Equation=lambda i: '"D1@Distance1" = "Gap"',
        Value=lambda i: 15.0,
        GlobalVariable=lambda i: False,
    )

    driven = await asm.edit_mate("Distance1", distance_mm=40, flip=True)
    same = await asm.edit_mate("Distance1", distance_mm=15)

    assert "D1@Distance1 was set to 40.0 mm but reads back 15.0 mm" in driven.error
    assert 'equation 0 drives it: "D1@Distance1" = "Gap"' in driven.error
    assert "status 3" in driven.error and "status 3" in same.error
    assert not doc.distance.Flipped  # the flip was put back
    # Nothing was put back over the other configuration's value.
    assert dim.by_config == {"PoseB": 0.08}
    assert dim.calls == [(0.04, 2), (0.015, 2)]


@pytest.mark.asyncio
async def test_a_value_that_does_not_stay_is_an_error(asm: _Mixin) -> None:
    dim = asm.currentModel.distance.dim
    dim.takes = lambda value: dim.base  # an equation puts its value back
    kept = await asm.edit_mate("Distance1", distance_mm=40)
    kept_calls = list(dim.calls)
    dim.takes = lambda value: 0.02 if value == 0.04 else value
    moved = await asm.edit_mate("Distance1", distance_mm=40)

    assert (
        "reads back 15.0 mm" in kept.error and "an equation may drive it" in kept.error
    )
    assert kept_calls == [(0.04, 2)]
    assert "reads back 20.0 mm" in moved.error
    assert dim.SystemValue == 0.015  # put back

    angle = asm.currentModel.angle.dim
    angle.status = 2
    turned = await asm.edit_mate("Angle1", angle_deg=60)
    assert "was set to 60.0 deg but reads back 30.0 deg" in turned.error
