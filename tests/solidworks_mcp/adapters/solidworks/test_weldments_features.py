"""Unit tests for weldment Trim/Extend, end caps and gussets, over a fake part.

The fake part comes from ``test_weldments``. Here it also has member faces,
keyed by rounded mm point, and the three feature calls, which record their
arguments.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import features as feat
from solidworks_mcp.adapters.solidworks import weldments as wm
from solidworks_mcp.adapters.solidworks.weldments import (
    check_end_cap_inputs,
    check_gusset_inputs,
    check_trim_inputs,
)

from .test_weldments import _FeatureManager, _Harness, _Model


class _Face:
    def __init__(self, body: Any, selectable: bool = True) -> None:
        self.body = body
        self.selectable = selectable

    def GetBody(self):
        return self.body


class _Features(_FeatureManager):
    def __init__(self, model: _Model) -> None:
        super().__init__(model)
        self.builds = True

    def _record(self, name: str, *args: Any) -> Any:
        self.calls.append((name, args))
        if not self.builds:
            return None
        self.model.bodies.append(object())
        self.model.volume += 100.0
        return SimpleNamespace(Name=f"{name}1")

    def InsertWeldmentTrimFeature2(self, *args):
        return self._record("Trim/Extend", *args)

    def InsertEndCapFeature3(self, *args):
        return self._record("End cap", *args)

    def InsertGussetFeature2(self, *args):
        return self._record("Gusset", *args)


class _WeldmentModel(_Model):
    def __init__(self, weldment: bool = True) -> None:
        super().__init__()
        self.FeatureManager = _Features(self)
        self.weldment = weldment
        self.bodies = [object(), object()]
        self.faces: dict[tuple, _Face] = {}
        self.volume = 1000.0
        self.rebuilds = 0
        self.selected: list[tuple] = []

    def ForceRebuild3(self, _top_only):
        self.rebuilds += 1
        return True


class _Picker:
    """Stands in for _BodyEntityPicker: faces by rounded mm point."""

    def __init__(self, adapter) -> None:
        self.model = adapter.currentModel

    def nearest(self, getter, point):
        assert getter == "GetFaces"
        face = self.model.faces.get(tuple(round(v * 1000) for v in point))
        return None if face is None else (face, 0.0)

    def select(self, entity, append, mark=0):
        self.model.selected.append((entity, append, mark))
        return entity.selectable


class _FeatureHarness(_Harness):
    def _sm_volume(self):
        return self.currentModel.volume


@pytest.fixture(autouse=True)
def _picker(monkeypatch) -> None:
    monkeypatch.setattr(feat, "_BodyEntityPicker", _Picker)
    monkeypatch.setattr(wm, "_dispatch_array", list)


def _part(*points: tuple, weldment: bool = True, **face_kwargs: Any) -> _WeldmentModel:
    model = _WeldmentModel(weldment)
    for point in points:
        model.faces[point] = _Face(SimpleNamespace(point=point), **face_kwargs)
    return model


# ---- inputs -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        (("butt", [[0, 0, 0]], [[1, 1, 1]], "bodies", 0), "corner_type must be one of"),
        (("end_trim", [[0, 0, 0]], [[1, 1, 1]], "edge", 0), "'bodies' or 'face'"),
        (("end_trim", [], [[1, 1, 1]], "bodies", 0), "trim_points_mm needs at least"),
        (("end_trim", [[0, 0, 0]], [[1, 1]], "bodies", 0), "needs x, y and z"),
        (("end_butt1", [[0, 0, 0]], [[1, 1, 1]], "bodies", -1), "must not be negative"),
        (
            ("end_trim", [[0, 0, 0]], [[1, 1, 1]], "bodies", 2),
            "ignores a gap on an end trim",
        ),
        (("end_miter", [[0, 0, 0]], [[1, 1, 1]], "face", 0), "boundary 'bodies'"),
        (
            ("end_butt2", [[0, 0, 0], [2, 2, 2]], [[1, 1, 1]], "bodies", 0),
            "give one point in trim_points_mm",
        ),
        (
            ("end_trim", [[0, 0, 0]], [[1, 1, 1], [2, 2, 2]], "face", 0),
            "A face boundary takes one point",
        ),
    ],
)
def test_trim_inputs_are_checked(args, problem) -> None:
    assert problem in check_trim_inputs(*args)


def test_good_trim_inputs_pass() -> None:
    assert (
        check_trim_inputs("end_trim", [[0, 0, 0]], [[1, 1, 1], [2, 2, 2]], "bodies", 0)
        is None
    )
    assert check_trim_inputs("end_butt1", [[0, 0, 0]], [[1, 1, 1]], "bodies", 2) is None


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        (([0, 0], 5, "outward", None, 0.5, None), "face_point_mm needs"),
        (([0, 0, 0], 0, "outward", None, 0.5, None), "thickness_mm must be more"),
        (([0, 0, 0], 5, "up", None, 0.5, None), "'outward' or 'inward'"),
        (([0, 0, 0], 5, "outward", -1, 0.5, None), "offset_mm must not be negative"),
        (([0, 0, 0], 5, "outward", None, 1.0, None), "between 0 and 1"),
        (([0, 0, 0], 5, "outward", None, 0.5, 0), "chamfer_mm must be more than 0"),
    ],
)
def test_end_cap_inputs_are_checked(args, problem) -> None:
    assert problem in check_end_cap_inputs(*args)


_TWO = [[0, 0, 0], [1, 1, 1]]


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        (
            ([[0, 0, 0]], "triangular", 50, 50, None, 5, "both", "mid"),
            "two [x, y, z] points",
        ),
        (
            (_TWO, "round", 50, 50, None, 5, "both", "mid"),
            "'triangular' or 'polygonal'",
        ),
        ((_TWO, "triangular", 0, 50, None, 5, "both", "mid"), "must be more than 0"),
        ((_TWO, "polygonal", 50, 50, None, 5, "both", "mid"), "needs polygon_edge_mm"),
        ((_TWO, "polygonal", 50, 40, 40, 5, "both", "mid"), "shorter than both legs"),
        ((_TWO, "triangular", 50, 50, 20, 5, "both", "mid"), "polygonal profile only"),
        (
            (_TWO, "triangular", 50, 50, None, 5, "middle", "mid"),
            "thickness_side must be",
        ),
        ((_TWO, "triangular", 50, 50, None, 5, "both", "top"), "location must be"),
    ],
)
def test_gusset_inputs_are_checked(args, problem) -> None:
    assert problem in check_gusset_inputs(*args)


# ---- Trim/Extend --------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_butt_joint_passes_bodies_and_the_gap_option() -> None:
    model = _part((200, 25, 0), (25, 150, 0))
    harness = _FeatureHarness(model)
    result = await harness.trim_extend_members(
        "end_butt1", [[200, 25, 0]], [[25, 150, 0]], gap_mm=2
    )
    assert result.is_success, result.error
    assert result.data["feature"] == "Trim/Extend1"
    assert result.data["volume_before_mm3"] == 1000.0
    assert result.data["volume_mm3"] == 1100.0
    assert result.data["body_count"] == 3
    assert result.data["members"][0]["length_mm"] == 550.8
    name, (end_cond, options, gap, to_trim, limits) = model.FeatureManager.calls[0]
    assert (end_cond, options, gap) == (2, 8, pytest.approx(0.002))
    assert to_trim[0].point == (200, 25, 0) and limits[0].point == (25, 150, 0)
    assert model.rebuilds == 1


@pytest.mark.asyncio
async def test_an_end_trim_against_a_face_passes_the_face() -> None:
    model = _part((200, 25, 0), (25, 150, 0))
    harness = _FeatureHarness(model)
    result = await harness.trim_extend_members(
        "end_trim", [[200, 25, 0]], [[25, 150, 0]], boundary="face"
    )
    assert result.is_success, result.error
    _, (end_cond, options, _gap, _trim, limits) = model.FeatureManager.calls[0]
    assert (end_cond, options) == (0, 0)
    assert isinstance(limits[0], _Face)


@pytest.mark.asyncio
async def test_trim_refuses_a_part_that_is_not_a_weldment() -> None:
    result = await _FeatureHarness(_part(weldment=False)).trim_extend_members(
        "end_trim", [[0, 0, 0]], [[1, 1, 1]]
    )
    assert "is not a weldment" in result.error


@pytest.mark.asyncio
async def test_trim_names_a_point_on_no_face() -> None:
    result = await _FeatureHarness(_part((1, 1, 1))).trim_extend_members(
        "end_trim", [[0, 0, 0]], [[1, 1, 1]]
    )
    assert "No member face passes through (0, 0, 0) mm" in result.error


@pytest.mark.asyncio
async def test_trim_that_builds_nothing_says_why() -> None:
    model = _part((0, 0, 0), (1, 1, 1))
    model.FeatureManager.builds = False
    result = await _FeatureHarness(model).trim_extend_members(
        "end_trim", [[0, 0, 0]], [[1, 1, 1]]
    )
    assert "built no Trim/Extend" in result.error


@pytest.mark.asyncio
async def test_trim_checks_inputs_and_part_first() -> None:
    harness = _FeatureHarness(_Model(doc_type=2))
    assert (
        "needs an active part"
        in (
            await harness.trim_extend_members("end_trim", [[0, 0, 0]], [[1, 1, 1]])
        ).error
    )
    harness = _FeatureHarness(_part())
    assert (
        "corner_type must be one of"
        in (await harness.trim_extend_members("x", [[0, 0, 0]], [[1, 1, 1]])).error
    )


# ---- end cap --------------------------------------------------------------------


@pytest.mark.asyncio
async def test_an_end_cap_selects_the_face_and_passes_metres() -> None:
    model = _part((300, 0, 20))
    harness = _FeatureHarness(model)
    result = await harness.add_end_cap([300, 0, 20], 5, "inward", 3, 0.5, 2)
    assert result.is_success, result.error
    assert result.data["feature"] == "End cap1"
    assert result.data["direction"] == "inward"
    assert model.selected[0][1:] == (False, 0)
    _, args = model.FeatureManager.calls[0]
    assert args == (
        pytest.approx(0.005),
        True,
        True,
        pytest.approx(0.003),
        0.5,
        pytest.approx(0.002),
        True,
        0.0,
        False,
        1,
    )


@pytest.mark.asyncio
async def test_an_end_cap_without_offset_uses_the_ratio() -> None:
    model = _part((300, 0, 20))
    await _FeatureHarness(model).add_end_cap([300, 0, 20], 5)
    _, args = model.FeatureManager.calls[0]
    assert args[1:4] == (False, False, 0.0) and args[9] == 0


@pytest.mark.asyncio
async def test_end_cap_errors() -> None:
    harness = _FeatureHarness(_Model(doc_type=3))
    assert "needs an active part" in (await harness.add_end_cap([0, 0, 0], 5)).error
    harness = _FeatureHarness(_part((0, 0, 0)))
    assert (
        "thickness_mm must be more" in (await harness.add_end_cap([0, 0, 0], 0)).error
    )

    unselectable = _part((0, 0, 0), selectable=False)
    result = await _FeatureHarness(unselectable).add_end_cap([0, 0, 0], 5)
    assert "Could not select" in result.error

    model = _part((0, 0, 0))
    model.FeatureManager.builds = False
    result = await _FeatureHarness(model).add_end_cap([0, 0, 0], 5)
    assert "built no end cap" in result.error


# ---- gusset -------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_gusset_passes_its_faces_and_profile() -> None:
    model = _part((100, 25, 0), (25, 100, 0))
    harness = _FeatureHarness(model)
    result = await harness.add_gusset(
        [[100, 25, 0], [25, 100, 0]], 50, 40, 5, "polygonal", 20, "side2", "end"
    )
    assert result.is_success, result.error
    assert result.data["feature"] == "Gusset1"
    assert result.data["profile"] == "polygonal"
    _, args = model.FeatureManager.calls[0]
    assert args[:7] == (
        pytest.approx(0.005),
        2,
        2,
        True,
        pytest.approx(0.05),
        pytest.approx(0.04),
        pytest.approx(0.02),
    )
    assert [f.body.point for f in args[15]] == [(100, 25, 0), (25, 100, 0)]


@pytest.mark.asyncio
async def test_gusset_errors() -> None:
    harness = _FeatureHarness(_Model(doc_type=2))
    assert "needs an active part" in (await harness.add_gusset(_TWO, 50, 50, 5)).error
    harness = _FeatureHarness(_part())
    assert (
        "two [x, y, z] points"
        in (await harness.add_gusset([[0, 0, 0]], 50, 50, 5)).error
    )

    model = _part((0, 0, 0), (1, 1, 1))
    model.FeatureManager.builds = False
    result = await _FeatureHarness(model).add_gusset(_TWO, 50, 50, 5)
    assert "built no gusset" in result.error
