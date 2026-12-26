"""Unit tests for the closed corner builder, over the fake sheet metal part.

The fake part comes from ``test_sheet_metal``; here it also has faces (by
rounded mm point) and ``InsertSheetMetalClosedCorner``, which builds a
``CornerFeat`` whose data records every edit.
"""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.adapters.solidworks import sheet_metal_features as smf
from solidworks_mcp.adapters.solidworks.sheet_metal_features import (
    SolidWorksSheetMetalFeaturesMixin,
    check_closed_corner_inputs,
)

from .test_sheet_metal import _Feature, _Harness, _Model


class _CornerData:
    """IClosedCornerFeatureData with SOLIDWORKS' defaults (overlap, 0.2 mm)."""

    def __init__(self) -> None:
        self.CornerType = 2
        self.GapDistance = 0.0002
        self.OverlapUnderlapRatio = 0.5
        self.OpenBendRegion = False
        self.access: list[Any] = []
        self.released = 0

    def AccessSelections(self, model, component):
        self.access.append(component)
        return True

    def ReleaseSelectionAccess(self):
        self.released += 1


class _Face:
    def __init__(self, plane: bool = True, selectable: bool = True) -> None:
        self.plane = plane
        self.selectable = selectable

    def GetSurface(self):
        return SimpleNamespace(IsPlane=lambda: self.plane)


class _CornerModel(_Model):
    def __init__(self) -> None:
        super().__init__(sheet_metal=True)
        self.faces: dict[tuple, _Face] = {}
        self.corner_builds = True
        self.corner_data = _CornerData()
        self.volume = 8.0e-6

    def InsertSheetMetalClosedCorner(self):
        if self.corner_builds:
            corner = _Feature(self, "Closed Corner1", "CornerFeat", self.corner_data)
            corner.modify_ok = self.modify_ok
            self.features.insert(-1, corner)
            self.volume += 0.05e-6


class _FacePicker:
    """Stands in for _BodyEntityPicker: faces by rounded mm point."""

    def __init__(self, adapter) -> None:
        self.model = adapter.currentModel

    def nearest(self, getter, point):
        assert getter == "GetFaces"
        face = self.model.faces.get(tuple(round(v * 1000) for v in point))
        return None if face is None else (face, 0.0)

    def select(self, entity, append, mark=0):
        self.model.selection_log.append((entity, append, mark))
        return entity.selectable


class _CornerHarness(SolidWorksSheetMetalFeaturesMixin, _Harness):
    """The features mixin plus the fake adapter members."""


@pytest.fixture(autouse=True)
def _fakes(monkeypatch) -> None:
    monkeypatch.setattr(smf, "_BodyEntityPicker", _FacePicker)
    monkeypatch.setattr(smf, "_null_callout", lambda: None)
    monkeypatch.setattr(sm, "_null_callout", lambda: None)


def _corner_model(*points: tuple, **face_kwargs: Any) -> _CornerModel:
    model = _CornerModel()
    for point in points or ((29, 16, 10),):
        model.faces[point] = _Face(**face_kwargs)
    return model


# ---- inputs -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        (([], "butt", 0.1, None), "Give at least one face point"),
        (([[0, 0]], "butt", 0.1, None), "Each face point needs x, y and z"),
        (([[0, 0, 0]], "mitre", 0.1, None), "corner_type must be one of"),
        (([[0, 0, 0]], "butt", -1, None), "gap_mm must be 0 or more"),
        (([[0, 0, 0]], "butt", 0.1, 0.5), "overlap and underlap corners only"),
        (([[0, 0, 0]], "overlap", 0.1, 0), "more than 0 and at most 1"),
        (([[0, 0, 0]], "underlap", 0.1, 1.5), "more than 0 and at most 1"),
    ],
)
def test_closed_corner_inputs_are_checked(args, problem) -> None:
    assert problem in check_closed_corner_inputs(*args)


def test_good_closed_corner_inputs_pass() -> None:
    assert check_closed_corner_inputs([[0, 0, 0]], "underlap", 0, 1) is None
    assert check_closed_corner_inputs([[0, 0, 0]], "butt", 0.1, None) is None


# ---- add_closed_corner ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_closed_corner_sets_and_reads_back_its_data() -> None:
    model = _corner_model((29, 16, 10), (-29, 16, 10))

    result = await _CornerHarness(model).add_closed_corner(
        [[29, 16, 10], [-29, 16, 10]], "underlap", 0.1, 1.0, True
    )

    assert result.is_success, result.error
    data = result.data
    assert data["features"] == ["Closed Corner1"]
    assert data["faces"] == 2
    assert (data["corner_type"], data["gap_mm"]) == ("underlap", 0.1)
    assert data["overlap_ratio"] == 1.0
    assert data["open_bend_region"] is True
    assert data["volume_after_mm3"] > data["volume_before_mm3"]
    appends = [append for _, append, _ in model.selection_log]
    assert appends == [False, True]
    assert model.corner_data.access == [None]
    assert model.corner_data.released == 0  # ModifyDefinition commits it


@pytest.mark.asyncio
async def test_default_corner_is_an_overlap_with_its_own_ratio() -> None:
    model = _corner_model()

    result = await _CornerHarness(model).add_closed_corner([[29, 16, 10]])

    assert result.data["corner_type"] == "overlap"
    assert result.data["gap_mm"] == pytest.approx(0.1)
    assert result.data["overlap_ratio"] == 0.5  # untouched
    assert result.data["open_bend_region"] is False


@pytest.mark.asyncio
async def test_unknown_corner_type_reads_back_as_other() -> None:
    model = _corner_model()
    harness = _CornerHarness(model)

    settings = harness._sm_corner_settings(SimpleNamespace(CornerType=7))

    assert settings["corner_type"] == "other"
    assert settings["gap_mm"] is None
    assert harness._sm_corner_settings(SimpleNamespace())["corner_type"] is None


@pytest.mark.asyncio
async def test_a_refused_edit_releases_and_removes_the_corner() -> None:
    model = _corner_model()
    model.modify_ok = False

    result = await _CornerHarness(model).add_closed_corner([[29, 16, 10]], "overlap")

    assert not result.is_success
    assert "did not accept the overlap corner" in result.error
    assert model.corner_data.released == 1
    assert model.deleted == ["Closed Corner1"]


@pytest.mark.asyncio
async def test_an_edit_that_raises_still_releases_the_selections() -> None:
    model = _corner_model()

    class _Raising(_CornerData):
        def __setattr__(self, name, value):
            if name == "CornerType" and hasattr(self, "released"):
                raise RuntimeError("COM refused CornerType")
            super().__setattr__(name, value)

    model.corner_data = _Raising()

    result = await _CornerHarness(model).add_closed_corner([[29, 16, 10]])

    assert "COM refused CornerType" in result.error
    assert model.corner_data.released == 1


@pytest.mark.asyncio
async def test_corner_failures_name_the_cause() -> None:
    nothing = _corner_model()
    nothing.corner_builds = False
    built_nothing = await _CornerHarness(nothing).add_closed_corner([[29, 16, 10]])
    assert "built no closed corner" in built_nothing.error
    assert "separate features" in built_nothing.error

    no_face = await _CornerHarness(_corner_model()).add_closed_corner([[0, 0, 50]])
    assert "No face passes through (0, 0, 50) mm" in no_face.error

    curved = await _CornerHarness(_corner_model(plane=False)).add_closed_corner(
        [[29, 16, 10]]
    )
    assert "is curved" in curved.error

    stuck = await _CornerHarness(_corner_model(selectable=False)).add_closed_corner(
        [[29, 16, 10]]
    )
    assert "Could not select the flange end face" in stuck.error


@pytest.mark.asyncio
async def test_a_flat_part_is_folded_first() -> None:
    model = _corner_model()
    model.features[-1].suppressed = False  # flattened

    result = await _CornerHarness(model).add_closed_corner([[29, 16, 10]])

    assert result.data["folded_first"] is True


@pytest.mark.asyncio
async def test_closed_corner_guards() -> None:
    bad = await _CornerHarness(_corner_model()).add_closed_corner([[0, 0, 0]], "x")
    assert "corner_type" in bad.error
    assert (await _CornerHarness().add_closed_corner([[0, 0, 0]])).error == (
        "No active model"
    )
    plain = await _CornerHarness(_Model()).add_closed_corner([[0, 0, 0]])
    assert "not sheet metal" in plain.error


# ---- sketched bend and jog: helpers ---------------------------------------------------


def test_sketched_bend_inputs_are_checked() -> None:
    good = ([0, 0, 0], [[0, -20, 0], [0, 20, 0]], [-25, 0, 0], 90, "material_inside")
    assert smf.check_sketched_bend_inputs(*good, None) is None
    face, line, fixed, angle, position = good
    cases = [
        (([0, 0], line, fixed, angle, position, None), "face_point_mm needs"),
        ((face, line, [0], angle, position, None), "fixed_point_mm needs"),
        ((face, [[0, 0, 0]], fixed, angle, position, None), "needs two"),
        ((face, [[0, 0, 0], [0, 0]], fixed, angle, position, None), "needs two"),
        ((face, [[1, 1, 1], [1, 1, 1]], fixed, angle, position, None), "must differ"),
        ((face, line, fixed, 180, position, None), "less than 180"),
        ((face, line, fixed, angle, "middle", None), "position must be one of"),
        ((face, line, fixed, angle, position, 0), "bend_radius_mm"),
    ]
    for args, problem in cases:
        assert problem in smf.check_sketched_bend_inputs(*args)


def test_jog_inputs_are_checked() -> None:
    assert smf.check_jog_inputs(10, "outside", 90) is None
    assert "offset_mm" in smf.check_jog_inputs(0, "outside", 90)
    assert "offset_reference" in smf.check_jog_inputs(10, "middle", 90)
    assert "at most 90" in smf.check_jog_inputs(10, "inside", 120)


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"bend_allowance_type": "k_factor", "k_factor": 0.5}, 4.712389),
        ({"bend_allowance_type": "bend_allowance", "bend_allowance_mm": 3.0}, 3.0),
        ({"bend_allowance_type": "bend_deduction", "bend_deduction_mm": 3.5}, 4.5),
    ],
)
def test_bend_allowance_from_the_part_calculation(params, expected) -> None:
    params = {"thickness_mm": 2.0, **params}
    assert smf.bend_allowance_mm(params, 2, 90) == pytest.approx(expected)


def test_a_bend_table_part_cannot_be_jogged() -> None:
    params = {"thickness_mm": 2.0, "bend_allowance_type": "bend_table"}
    with pytest.raises(ValueError, match="this part uses bend_table"):
        smf.bend_allowance_mm(params, 2, 90)


@pytest.mark.parametrize(
    ("reference", "spacing"),
    [
        ("outside", 4 + 4.712389),  # m = 10 - T - 2R
        ("inside", 6 + 4.712389),
        ("overall", 2 + 4.712389),
    ],
)
def test_jog_line_spacing(reference, spacing) -> None:
    assert smf.jog_line_spacing(10, reference, 2, 2, 90, 4.712389) == (
        pytest.approx(spacing)
    )


def test_jog_line_spacing_at_45_degrees_matches_the_live_part() -> None:
    # SW 2025 built this jog 10.000 mm high (2026-11-12): lines 14.013 apart.
    allowance = smf.bend_allowance_mm(
        {"thickness_mm": 2, "bend_allowance_type": "k_factor", "k_factor": 0.5}, 2, 45
    )
    spacing = smf.jog_line_spacing(10, "outside", 2, 2, 45, allowance)
    assert spacing == pytest.approx(14.013049, abs=1e-6)


def test_a_jog_too_low_for_its_bends_is_refused() -> None:
    with pytest.raises(ValueError, match="at least 6.000 mm"):
        smf.jog_line_spacing(3, "outside", 2, 2, 90, 4.7)
    assert smf.jog_line_spacing(6, "outside", 2, 2, 90, 4.7) == pytest.approx(4.7)


def test_far_line_moves_away_from_the_fixed_point() -> None:
    line = [[0, -20, 0], [0, 20, 0]]
    assert smf.far_line(line, [-25, 5, 0], 8) == [[8, -20, 0], [8, 20, 0]]
    assert smf.far_line(line, [25, 0, 0], 8) == [[-8, -20, 0], [-8, 20, 0]]
    assert smf.far_line(line, [0, 30, 0], 8) is None


# ---- sketched bend and jog: COM sequence -------------------------------------------------


class _BendFace(_Face):
    def GetClosestPointOn(self, x, y, z):
        return (x, y, z)


class _AnyPoint(dict):
    """Every point is on one flat face."""

    def __init__(self) -> None:
        super().__init__()
        self.face = _BendFace()

    def get(self, key, default=None):
        return self.face


class _BendModel(_CornerModel):
    """A plate whose top face is at every point; bends build SM3dBend features."""

    def __init__(self) -> None:
        super().__init__()
        self.faces = _AnyPoint()
        self.sketching = False
        self.bend_calls: list[tuple] = []
        self.id_picks: list[tuple] = []
        self.bends_build = [True, True]
        self.id_pick_ok = True
        self.Extension = SimpleNamespace(
            CreateMassProperty=lambda: SimpleNamespace(Volume=self.volume),
            SelectByID2=self._select_by_id,
        )
        self.FeatureManager.InsertSheetMetal3dBend = self._bend
        #: What the point pick of the fixed face (selection 2) lands on.
        self.in_view = self.faces.face
        self.SelectionManager = SimpleNamespace(
            GetSelectedObject6=lambda index, _mark: self.in_view if index == 2 else None
        )

    def _select_by_id(self, name, kind, x, y, z, append, mark, callout, option):
        self.id_picks.append((name, kind, round(x * 1000, 3), append, mark))
        return self.id_pick_ok

    def InsertSketch2(self, _rebuild):
        if self.sketching:
            count = sum(f.type_name == "ProfileFeature" for f in self.features) + 1
            sketch = _Feature(self, f"Sketch{count}", "ProfileFeature")
            self.features.insert(-1, sketch)
        self.sketching = not self.sketching

    def _bend(self, *args):
        self.bend_calls.append(args)
        if not self.bends_build.pop(0):
            return None
        count = sum(f.type_name == "SM3dBend" for f in self.features) + 1
        feature = _Feature(self, f"Sketched Bend{count}", "SM3dBend")
        self.features.insert(-1, feature)
        return feature


_LINE = [[0, -20, 0], [0, 20, 0]]


@pytest.mark.asyncio
async def test_sketched_bend_sketches_selects_and_bends() -> None:
    model = _BendModel()

    result = await _CornerHarness(model).add_sketched_bend(
        [0, 0, 0], _LINE, [-25, 0, 0], 90, "material_inside", 3.0, True
    )

    assert result.is_success, result.error
    assert result.data["features"] == ["Sketched Bend1"]
    assert result.data["volume_after_mm3"] == result.data["volume_before_mm3"]
    angle, default_radius, radius, flip, position, allowance = model.bend_calls[0]
    assert angle == pytest.approx(math.pi / 2)
    assert (default_radius, radius, flip, position) == (False, 0.003, True, 1)
    assert allowance.KFactor == 0.5
    assert model.id_picks == [
        ("Sketch2", "SKETCH", 0.0, False, 0),
        ("", "FACE", -25.0, True, 0),
    ]
    assert model.SketchManager.lines == [(0.0, -0.02, 0, 0.0, 0.02, 0)]


@pytest.mark.asyncio
async def test_a_sketched_bend_that_builds_nothing_deletes_its_sketch() -> None:
    model = _BendModel()
    model.bends_build = [False]

    result = await _CornerHarness(model).add_sketched_bend(
        [0, 0, 0], _LINE, [-25, 0, 0]
    )

    assert "built no sketched bend" in result.error
    assert model.deleted == ["Sketch2"]
    assert model.bend_calls[0][1:5] == (True, 0.0, False, 0)  # part radius, centreline

    unpicked = _BendModel()
    unpicked.id_pick_ok = False
    failed = await _CornerHarness(unpicked).add_sketched_bend(
        [0, 0, 0], _LINE, [-25, 0, 0]
    )
    assert "built no sketched bend" in failed.error
    assert unpicked.bend_calls == []


@pytest.mark.asyncio
async def test_a_sketched_bend_checks_which_face_the_pick_took() -> None:
    """A face in front of the fixed point is picked in its place by the view."""
    model = _BendModel()
    model.in_view = SimpleNamespace(GetClosestPointOn=lambda x, y, z: (x, y, z + 0.02))

    result = await _CornerHarness(model).add_sketched_bend(
        [0, 0, 0], _LINE, [-25, 0, 0]
    )

    assert "another face is in front of it in this view" in result.error
    assert model.bend_calls == []
    assert model.deleted == ["Sketch2"]


@pytest.mark.asyncio
async def test_a_bend_line_the_sketch_refuses_is_removed() -> None:
    model = _BendModel()
    model.line_ok = False

    result = await _CornerHarness(model).add_sketched_bend(
        [0, 0, 0], _LINE, [-25, 0, 0]
    )

    assert "could not draw the bend line" in result.error
    assert model.deleted == ["Sketch2"]


@pytest.mark.asyncio
async def test_a_face_that_cannot_be_selected_for_the_sketch() -> None:
    model = _BendModel()
    model.faces.face = _BendFace(selectable=False)

    result = await _CornerHarness(model).add_sketched_bend(
        [0, 0, 0], _LINE, [-25, 0, 0]
    )

    assert "Could not select the face" in result.error


@pytest.mark.asyncio
async def test_jog_is_two_opposite_bends_far_one_first() -> None:
    model = _BendModel()

    result = await _CornerHarness(model).add_jog([0, 0, 0], _LINE, [-25, 0, 0], 10)

    assert result.is_success, result.error
    data = result.data
    assert data["features"] == ["Sketched Bend1", "Sketched Bend2"]
    assert data["route"] == "two_sketched_bends"
    assert data["line_spacing_mm"] == pytest.approx(8.712389)
    assert data["second_line_mm"] == [[8.712389, -20.0, 0.0], [8.712389, 20.0, 0.0]]
    far, near = model.bend_calls
    assert (far[3], near[3]) == (True, False)  # the far bend is flipped
    assert far[4] == near[4] == 1  # both material inside
    sketched = model.SketchManager.lines
    assert sketched[0][0] == pytest.approx(0.008712389)
    assert sketched[1][0] == pytest.approx(0.0)


@pytest.mark.asyncio
async def test_a_failed_second_bend_removes_the_first() -> None:
    model = _BendModel()
    model.bends_build = [True, False]

    result = await _CornerHarness(model).add_jog(
        [0, 0, 0], _LINE, [-25, 0, 0], 10, flip_direction=True
    )

    assert "built no sketched bend" in result.error
    assert model.deleted == ["Sketch3", "Sketched Bend1"]


@pytest.mark.asyncio
async def test_jog_guards() -> None:
    harness = _CornerHarness(_BendModel())
    low = await harness.add_jog([0, 0, 0], _LINE, [-25, 0, 0], 3)
    assert "too small" in low.error
    on_line = await harness.add_jog([0, 0, 0], _LINE, [0, 5, 0], 10)
    assert on_line.error == "fixed_point_mm must not lie on the jog line"
    zero = await harness.add_jog([0, 0, 0], _LINE, [-25, 0, 0], 0)
    assert "offset_mm" in zero.error
    no_model = await _CornerHarness().add_jog([0, 0, 0], _LINE, [1, 0, 0], 5)
    assert no_model.error == "No active model"
    bad = await harness.add_sketched_bend([0, 0, 0], _LINE, [-25, 0, 0], 0)
    assert "angle_deg" in bad.error
    no_bend_model = await _CornerHarness().add_sketched_bend(
        [0, 0, 0], _LINE, [1, 0, 0]
    )
    assert no_bend_model.error == "No active model"
