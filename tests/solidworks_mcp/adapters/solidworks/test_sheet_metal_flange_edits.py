"""Unit tests for edge flange profile edits and per-flange radius, over a fake part.

The fake flange sits on a 100 mm edge from x = 50 to x = -50 (so its start,
the lower end along x, is x = -50); its profile sketch's x is the model's x
and its y runs up the flange: a rectangle 100 wide and 38 tall.
"""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import sheet_metal_flange_edits as fe
from solidworks_mcp.adapters.solidworks.sheet_metal_flange_edits import (
    FlangeProfileEditor,
    SolidWorksSheetMetalFlangeEditMixin,
    check_bend_radius_inputs,
    check_edit_inputs,
    check_offsets,
    check_profile,
)

_RECT = [((-0.05, 0.0), (0.05, 0.0)), ((0.05, 0.0), (0.05, 0.038)),
         ((0.05, 0.038), (-0.05, 0.038)), ((-0.05, 0.038), (-0.05, 0.0))]  # fmt: skip


class _Point:
    def __init__(self, x, y):
        self.X, self.Y = x, y


class _Segment:
    def __init__(self, sketch, a, b, kind=0):
        self.sketch = sketch
        self.a, self.b = _Point(*a), _Point(*b)
        self.kind = kind

    def GetType(self):
        return self.kind

    def GetStartPoint2(self):
        return self.a

    def GetEndPoint2(self):
        return self.b

    def Select4(self, append, data):
        self.sketch.model.selected_segments.append(self)
        return True


class _Sketch:
    def __init__(self, model):
        self.model = model
        self.ModelToSketchTransform = "xform"
        self.segments = [_Segment(self, a, b) for a, b in _RECT]

    def GetSketchSegments(self):
        return list(self.segments)


class _Sub:
    def __init__(self, type_name, model, nxt=None):
        self.type_name = type_name
        self.model = model
        self.nxt = nxt
        self.sketch = _Sketch(model)

    def GetTypeName2(self):
        return self.type_name

    def GetNextSubFeature(self):
        return self.nxt

    def GetSpecificFeature2(self):
        return self.sketch

    def Select2(self, append, mark):
        return True


class _Vertex:
    def __init__(self, point):
        self.point = point

    def GetPoint(self):
        return self.point


class _Data:
    def __init__(self, feature):
        self.feature = feature
        self.edge_count = 1
        self.Edges = (
            SimpleNamespace(
                GetStartVertex=lambda: _Vertex((0.05, 0.0, -0.03)),
                GetEndVertex=lambda: _Vertex((-0.05, 0.0, -0.03)),
            ),
        )
        self.OffsetDistance = 0.04
        self.UseDefaultBendRelief = True
        self.AutoReliefType = 1
        self.UseReliefRatio = True
        self.ReliefWidth = 0.001
        self.ReliefDepth = 0.001
        self.UseDefaultBendRadius = True
        self.BendRadius = 0.002
        self.UseDefaultBendAllowance = False
        self.allowance: Any = "part allowance"
        self.released = 0

    def AccessSelections(self, model, component):
        self.feature.model.log.append("access")

    def ReleaseSelectionAccess(self):
        self.released += 1

    def GetEdgeCount(self):
        return self.edge_count

    def GetCustomBendAllowance(self):
        return self.allowance

    def SetCustomBendAllowance(self, allowance):
        self.allowance = allowance


class _Flange:
    def __init__(self, model, name="Edge-Flange1", type_name="EdgeFlange"):
        self.model = model
        self.Name = name
        self.type_name = type_name
        self.data = _Data(self)
        self.profile = _Sub("ProfileFeature", model)
        self.first = _Sub("SketchBend", model, self.profile)
        self.error = 0
        self.modify_ok = True
        self.fail_after: Any = None

    def GetTypeName2(self):
        return self.type_name

    def GetDefinition(self):
        return self.data

    def GetFirstSubFeature(self):
        return self.first

    def ModifyDefinition(self, data, model, callout):
        self.model.log.append("modify")
        if self.fail_after is not None:
            self.fail_after -= 1
            if self.fail_after < 0:
                self.error = 0
        return self.modify_ok

    def GetErrorCode2(self, warning):
        return self.error


class _Model:
    def __init__(self):
        self.flange = _Flange(self)
        self.features = [_Flange(self, "Base-Flange1", "SMBaseFlange"), self.flange]
        self.log: list[Any] = []
        self.selected_segments: list[Any] = []
        self.line_ok = True
        self.volume: Any = 19342.0
        self.SketchManager = SimpleNamespace(CreateLine=self._line)
        self.fail_redraws = 0

    def _sketch(self):
        return self.flange.profile.sketch

    def _line(self, x0, y0, z0, x1, y1, z1):
        if not self.line_ok:
            return None
        sketch = self._sketch()
        sketch.segments.append(_Segment(sketch, (x0, y0), (x1, y1)))
        return SimpleNamespace()

    def ClearSelection2(self, _all):
        self.selected_segments = []

    def EditSketch(self):
        self.log.append("edit-sketch")

    def EditDelete(self):
        sketch = self._sketch()
        sketch.segments = [
            s for s in sketch.segments if s not in self.selected_segments
        ]
        return True

    def InsertSketch2(self, _rebuild):
        self.log.append("exit-sketch")

    def SetAddToDB(self, _on):
        pass

    def ForceRebuild3(self, _top):
        if self.fail_redraws:
            self.fail_redraws -= 1
            self.flange.error = 1
        else:
            self.flange.error = 0
        return True


class _Maths:
    """Sketch coordinates are the model's x and y."""

    def CreatePoint(self, array):
        values = list(getattr(array, "value", array))
        return SimpleNamespace(
            MultiplyTransform=lambda _t: SimpleNamespace(
                ArrayData=(values[0], values[1], 0.0)
            )
        )


class _Harness(SolidWorksSheetMetalFlangeEditMixin):
    def __init__(self, model: Any = None) -> None:
        self.currentModel = model
        self.swApp = SimpleNamespace(GetMathUtility=lambda: _Maths())
        self.params = {"bend_radius_mm": 2.0, "bend_count": 1}

    def _handle_com_operation(self, name, operation, *args):
        try:
            data = operation(*args)
        except Exception as e:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {e}"
            )
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)

    def _attempt(self, operation, default=None):
        try:
            return operation()
        except Exception:
            return default

    def _sm_require_part(self, operation):
        if self.currentModel is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        return None

    def _sm_parameters(self):
        return self.params

    def _sm_fold_if_flat(self):
        return False

    def _sm_top_features(self):
        return self.currentModel.features

    def _sm_volume(self):
        return self.currentModel.volume

    def _sm_bend_allowance(self, spec):
        return SimpleNamespace(spec=spec)


def _lines(model):
    return [
        (
            (round(s.a.X * 1000, 3), round(s.a.Y * 1000, 3)),
            (round(s.b.X * 1000, 3), round(s.b.Y * 1000, 3)),
        )
        for s in model._sketch().segments
    ]


# ---- checks ---------------------------------------------------------------------


def test_check_offsets() -> None:
    assert check_offsets(None, None) is None
    assert check_offsets(0, 5) is None
    assert check_offsets(-1, None) == "start_offset_mm must be 0 or more"
    assert check_offsets(None, math.inf) == "end_offset_mm must be 0 or more"


@pytest.mark.parametrize(
    ("profile", "fragment"),
    [
        ([[0, 0], [10, 0], [5, 5]], None),
        ([[0, 0], [10, 0]], "3 or more"),
        ([[0, 0], [10, 0], [5]], "3 or more"),
        ([[0, 0], [10, 0], [5, math.nan]], "needs numbers"),
        ([[0, 0], [10, 0], [5, -1]], "must be 0 or more"),
        ([[0, 0], [10, 5], [5, 5]], "one side on the edge"),
        ([[5, 5], [0, 0], [10, 0]], None),  # the side may close the outline
    ],
)
def test_check_profile(profile, fragment) -> None:
    problem = check_profile(profile)
    assert problem is None if fragment is None else fragment in problem


@pytest.mark.parametrize(
    ("kwargs", "fragment"),
    [
        ({"length_mm": 30}, None),
        ({"start_offset_mm": 10}, None),
        ({"relief_type": "tear"}, None),
        ({"relief_type": "obround", "relief_width_mm": 3}, None),
        ({}, "Nothing to change"),
        ({"end_offset_mm": -2}, "end_offset_mm must be 0 or more"),
        ({"length_mm": 0}, "length_mm must be more than 0"),
        ({"profile_mm": [[0, 0], [1, 0], [0, 1]], "length_mm": 5}, "without offsets"),
        ({"profile_mm": [[0, 0], [1, 0]]}, "3 or more"),
        ({"profile_mm": [[0, 0], [1, 0], [0, 1]]}, None),
        ({"relief_type": "round"}, "relief_type must be one of"),
        ({"relief_width_mm": 3}, "need relief_type rectangular or obround"),
        ({"relief_type": "tear", "relief_depth_mm": 3}, "need relief_type"),
        (
            {"relief_type": "rectangular", "relief_depth_mm": 0},
            "relief_depth_mm must be more than 0",
        ),
    ],
)
def test_check_edit_inputs(kwargs, fragment) -> None:
    problem = check_edit_inputs(**kwargs)
    assert problem is None if fragment is None else fragment in problem


def test_check_bend_radius_inputs() -> None:
    assert check_bend_radius_inputs(5) is None
    assert check_bend_radius_inputs(0) == "radius_mm must be more than 0"
    assert check_bend_radius_inputs(math.nan) == "radius_mm must be more than 0"


# ---- the editor -----------------------------------------------------------------


def test_offsets_move_the_profile_ends_from_the_edge_start() -> None:
    model = _Model()
    editor = FlangeProfileEditor(_Harness(model))

    shape = editor.reshape(model.flange, 10, 20)

    assert shape["edge_mm"] == [
        pytest.approx([-50, 0, -30]),
        pytest.approx([50, 0, -30]),
    ]
    assert shape["edge_length_mm"] == pytest.approx(100)
    assert sorted({x for line in _lines(model) for x, _y in line}) == [-40.0, 30.0]
    assert [p[0] for p in shape["profile_mm"]] == pytest.approx([10, 80, 80, 10])
    assert model.flange.data.released == 1  # the edge read gave its access back


def test_one_offset_moves_one_side_and_a_reversed_sketch_still_measures_from_start() -> (
    None
):
    model = _Model()
    harness = _Harness(model)
    # Sketch x runs the other way: model x -50 is sketch x +50.
    harness.swApp = SimpleNamespace(
        GetMathUtility=lambda: SimpleNamespace(
            CreatePoint=lambda array: SimpleNamespace(
                MultiplyTransform=lambda _t, v=list(getattr(array, "value", array)): (
                    SimpleNamespace(ArrayData=(-v[0], v[1], 0.0))
                )
            )
        )
    )

    FlangeProfileEditor(harness).reshape(model.flange, start_offset_mm=10)

    assert sorted({x for line in _lines(model) for x, _y in line}) == [-50.0, 40.0]


def test_a_new_outline_is_drawn_in_edge_coordinates() -> None:
    model = _Model()
    editor = FlangeProfileEditor(_Harness(model))

    shape = editor.reshape(
        model.flange, profile_mm=[[0, 0], [100, 0], [85, 38], [15, 38]]
    )

    assert _lines(model)[0] == ((-50.0, 0.0), (50.0, 0.0))
    assert _lines(model)[2] == ((35.0, 38.0), (-35.0, 38.0))
    assert shape["profile_mm"][2] == pytest.approx([85, 38])


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"start_offset_mm": 60, "end_offset_mm": 50}, "less than the edge's length"),
        ({"profile_mm": [[0, 0], [120, 0], [50, 10]]}, "u must lie along the edge"),
        ({"profile_mm": [[-1, 0], [50, 0], [50, 10]]}, "u must lie along the edge"),
    ],
)
def test_reshape_refusals_change_nothing(kwargs, message) -> None:
    model = _Model()
    with pytest.raises(ValueError, match=message):
        FlangeProfileEditor(_Harness(model)).reshape(model.flange, **kwargs)
    assert _lines(model) == [
        (
            (round(a[0] * 1000, 3), round(a[1] * 1000, 3)),
            (round(b[0] * 1000, 3), round(b[1] * 1000, 3)),
        )
        for a, b in _RECT
    ]


def test_a_profile_that_does_not_rebuild_is_put_back() -> None:
    model = _Model()
    model.fail_redraws = 1
    before = _lines(model)

    with pytest.raises(RuntimeError, match="the flange is unchanged"):
        FlangeProfileEditor(_Harness(model)).reshape(model.flange, 10, 20)

    assert _lines(model) == before


def test_a_part_without_a_body_counts_as_failed() -> None:
    model = _Model()
    model.volume = None
    assert FlangeProfileEditor(_Harness(model)).failed(model.flange) is True
    model.volume = 1.0
    model.flange.error = 1
    model.flange.GetErrorCode2 = lambda warning: setattr(warning, "value", True) or 1
    assert (
        FlangeProfileEditor(_Harness(model)).failed(model.flange) is False
    )  # a warning


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda m: setattr(m.flange.data, "edge_count", 2), "runs along 2 edges"),
        (
            lambda m: setattr(
                m.flange.data,
                "Edges",
                (
                    SimpleNamespace(
                        GetStartVertex=lambda: _Vertex(None),
                        GetEndVertex=lambda: _Vertex(None),
                    ),
                ),
            ),
            "Could not read the edge",
        ),
        (lambda m: setattr(m.flange.data, "Edges", None), "Could not read the edge"),
        (
            lambda m: setattr(m.flange.profile, "type_name", "Other"),
            "has no profile sketch",
        ),
        (
            lambda m: setattr(m.flange.profile.sketch.segments[1], "kind", 1),
            "has curves",
        ),
        (
            lambda m: setattr(m, "line_ok", False),
            "could not draw the flange's new profile",
        ),
    ],
)
def test_editor_failures(change, message) -> None:
    model = _Model()
    change(model)
    with pytest.raises((ValueError, RuntimeError), match=message):
        FlangeProfileEditor(_Harness(model)).reshape(model.flange, 10, 20)


def test_modify_releases_access_when_refused() -> None:
    model = _Model()
    model.flange.modify_ok = False
    with pytest.raises(RuntimeError, match="did not accept the length on Edge-Flange1"):
        FlangeProfileEditor(_Harness(model)).modify(
            model.flange, lambda d: None, "length"
        )
    assert model.flange.data.released == 1


# ---- edit_flange_profile ----------------------------------------------------------


@pytest.mark.asyncio
async def test_edit_flange_profile_offsets_length_and_relief() -> None:
    model = _Model()

    result = await _Harness(model).edit_flange_profile(
        "Edge-Flange1",
        start_offset_mm=10,
        end_offset_mm=20,
        length_mm=30,
        relief_type="rectangular",
        relief_width_mm=3,
        relief_depth_mm=4,
    )

    data = result.data
    assert data["features"] == ["Edge-Flange1"]
    assert data["length_mm"] == pytest.approx(30)
    assert data["relief_type"] == "rectangular"
    assert (data["relief_width_mm"], data["relief_depth_mm"]) == pytest.approx((3, 4))
    assert model.flange.data.UseReliefRatio is False
    assert [p[0] for p in data["profile_mm"]] == pytest.approx([10, 80, 80, 10])


@pytest.mark.asyncio
async def test_edit_flange_profile_tear_relief_and_state_read_back() -> None:
    model = _Model()
    model.flange.data.UseDefaultBendRadius = False

    result = await _Harness(model).edit_flange_profile(
        "Edge-Flange1", relief_type="tear"
    )

    assert result.data["relief_type"] == "tear"
    assert model.flange.data.UseReliefRatio is True  # a tear relief has no size
    assert result.data["bend_radius_mm"] == pytest.approx(2)
    assert "profile_mm" not in result.data
    model.flange.data.AutoReliefType = 9
    assert _Harness._sm_flange_state(model.flange.data)["relief_type"] == "other"


@pytest.mark.asyncio
async def test_a_refused_length_puts_the_new_profile_back() -> None:
    model = _Model()
    model.flange.modify_ok = False
    before = _lines(model)

    result = await _Harness(model).edit_flange_profile(
        "Edge-Flange1", start_offset_mm=10, length_mm=30
    )

    assert "did not accept the length or relief" in result.error
    assert _lines(model) == before


@pytest.mark.asyncio
async def test_a_length_that_does_not_rebuild_is_an_error() -> None:
    model = _Model()
    model.fail_redraws = 1  # the rebuild after ModifyDefinition fails

    result = await _Harness(model).edit_flange_profile("Edge-Flange1", length_mm=300)

    assert "could not rebuild Edge-Flange1 with that length or relief" in result.error


@pytest.mark.asyncio
async def test_edit_flange_profile_guards() -> None:
    assert (
        await _Harness().edit_flange_profile("Edge-Flange1", length_mm=3)
    ).error == "No active model"
    assert (
        "Nothing to change"
        in (await _Harness(_Model()).edit_flange_profile("Edge-Flange1")).error
    )
    missing = await _Harness(_Model()).edit_flange_profile("Edge-Flange9", length_mm=3)
    assert (
        "No edge flange named 'Edge-Flange9'; the part's edge flanges: Edge-Flange1"
        in missing.error
    )
    empty = _Model()
    empty.features = []
    assert (
        "edge flanges: none"
        in (await _Harness(empty).edit_flange_profile("X", length_mm=3)).error
    )


# ---- set_bend_radius --------------------------------------------------------------


@pytest.mark.asyncio
async def test_set_bend_radius_with_its_own_k_factor() -> None:
    model = _Model()

    result = await _Harness(model).set_bend_radius("Edge-Flange1", 5, "k_factor", 0.4)

    data = model.flange.data
    assert (data.UseDefaultBendRadius, data.BendRadius) == (False, pytest.approx(0.005))
    assert data.UseDefaultBendAllowance is False
    assert data.allowance.spec == {"type": "k_factor", "k_factor": 0.4}
    assert result.data["bend_radius_mm"] == pytest.approx(5)
    assert result.data["bend_calculation"] == {"type": "k_factor", "k_factor": 0.4}
    assert result.data["part_bend_radius_mm"] == 2.0


@pytest.mark.asyncio
async def test_set_bend_radius_alone_keeps_the_calculation() -> None:
    model = _Model()

    result = await _Harness(model).set_bend_radius("Edge-Flange1", 5)

    assert model.flange.data.allowance == "part allowance"
    assert result.data["bend_calculation"] is None


@pytest.mark.asyncio
async def test_a_radius_that_does_not_rebuild_is_put_back() -> None:
    model = _Model()
    model.fail_redraws = 1

    result = await _Harness(model).set_bend_radius("Edge-Flange1", 50, "k_factor", 0.4)

    assert (
        "could not rebuild Edge-Flange1 at R50; the flange is unchanged" in result.error
    )
    data = model.flange.data
    assert (data.UseDefaultBendRadius, data.BendRadius) == (True, pytest.approx(0.002))
    assert data.allowance == "part allowance"  # set, then the old one back
    assert model.log.count("modify") == 2


@pytest.mark.asyncio
async def test_a_radius_restore_without_an_old_allowance() -> None:
    model = _Model()
    model.flange.data.allowance = None
    model.fail_redraws = 1

    result = await _Harness(model).set_bend_radius("Edge-Flange1", 50)

    assert "the flange is unchanged" in result.error
    assert model.flange.data.allowance is None


@pytest.mark.asyncio
async def test_set_bend_radius_guards() -> None:
    assert (
        await _Harness().set_bend_radius("Edge-Flange1", 5)
    ).error == "No active model"
    assert (
        "radius_mm must be more than 0"
        in (await _Harness(_Model()).set_bend_radius("E", 0)).error
    )
    bad = await _Harness(_Model()).set_bend_radius("Edge-Flange1", 5, "k_factor", 2)
    assert "k_factor" in bad.error
    assert (
        "No edge flange named"
        in (await _Harness(_Model()).set_bend_radius("X", 5)).error
    )


def test_relief_types_are_swsheetmetalrelieftypes() -> None:
    assert fe.RELIEF_TYPES == {"rectangular": 1, "tear": 2, "obround": 3}
