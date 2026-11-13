"""Unit tests for the weldment helpers and mixin, over a fake SOLIDWORKS part.

The fake part records what the mixin does: the 3D sketch it opens, the lines
it creates, the structural member groups and the member call. The profile
library is a real folder under ``tmp_path``.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import weldments as wm
from solidworks_mcp.adapters.solidworks.weldments import (
    SolidWorksWeldmentsMixin,
    branching_group,
    check_3d_line,
    check_groups,
    member_lengths,
    resolve_profile,
    walk_profile_library,
)

# ---- fakes ------------------------------------------------------------------------


class _Point:
    def __init__(self, x: float, y: float, z: float) -> None:
        self.X, self.Y, self.Z = x, y, z


class _Segment:
    def __init__(self, name: str, start=None, end=None) -> None:
        self.name = name
        self.start = start
        self.end = end

    def GetName(self):
        return self.name

    def GetStartPoint2(self):
        return None if self.start is None else _Point(*self.start)

    def GetEndPoint2(self):
        return None if self.end is None else _Point(*self.end)


class _Sketch:
    def __init__(self, name: str, is_3d: bool = True) -> None:
        self.Name = name
        self.is_3d = is_3d
        self.segments: list[_Segment] = []

    def Is3D(self):
        return self.is_3d

    def GetSketchSegments(self):
        return tuple(self.segments)


class _Manager:
    def __init__(self, model: _Model) -> None:
        self.model = model
        self.AddToDB = False
        self.ActiveSketch: _Sketch | None = None
        self.creates = True

    def CreateLine(self, *metres):
        if not self.creates:
            return None
        sketch = self.ActiveSketch
        n = len(sketch.segments) + 1
        segment = _Segment(f"Line{n}", metres[:3], metres[3:])
        sketch.segments.append(segment)
        return segment


class _Group:
    def __init__(self) -> None:
        self.Segments = None
        self.ApplyCornerTreatment = None


class _FeatureManager:
    def __init__(self, model: _Model) -> None:
        self.model = model
        self.weldment_builds = True
        self.member_builds = True
        self.calls: list[tuple] = []

    def InsertWeldmentFeature(self):
        if not self.weldment_builds:
            return None
        self.model.weldment = True
        return SimpleNamespace(Name="Weldment")

    def CreateStructuralMemberGroup(self):
        return _Group()

    def InsertStructuralWeldment5(self, path, connected, protrude, groups, config):
        self.calls.append((path, connected, protrude, groups, config))
        if not self.member_builds:
            return None
        self.model.bodies = [object()] * sum(len(g.Segments) for g in groups)
        return SimpleNamespace(Name="square tube 2 x 2 x 0.25(1)")


class _Model:
    def __init__(self, doc_type: int = 1) -> None:
        self.type = doc_type
        self.active: _Sketch | None = None
        self.SketchManager = _Manager(self)
        self.FeatureManager = _FeatureManager(self)
        self.sketches: dict[str, _Sketch] = {}
        self.weldment = False
        self.bodies: list[Any] = []
        self.undone = 0
        self.opens_sketch = True

    def GetActiveSketch2(self):
        return self.active

    def ClearSelection2(self, _all):
        return True

    def Insert3DSketch2(self, _update):
        if self.opens_sketch:
            sketch = _Sketch(f"3DSketch{len(self.sketches) + 1}")
            self.sketches[sketch.Name] = sketch
            self.SketchManager.ActiveSketch = sketch

    def FeatureByName(self, name):
        sketch = self.sketches.get(name)
        if sketch is None:
            return None
        return SimpleNamespace(GetSpecificFeature2=lambda: sketch)

    def IsWeldment(self):
        return self.weldment

    def GetBodies2(self, _kind, _visible):
        return tuple(self.bodies)

    def EditUndo2(self, count):
        self.undone += count


class _Harness(SolidWorksWeldmentsMixin):
    """The mixin plus the PyWin32Adapter members it relies on."""

    def __init__(self, model: Any, library: str = "", revision: str = "33.0.0") -> None:
        self.currentModel = model
        self.currentSketch = None
        self.currentSketchManager = None
        self._sketch_count = 0
        self._last_sketch_name = None
        self.registered: list[Any] = []
        self.reset = 0
        self.cut: AdapterResult[Any] = AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "cut_lists": [
                    {
                        "name": "TUBE<1>",
                        "body_count": 2,
                        "properties": {
                            "LENGTH": {"resolved": "550.8"},
                            "QUANTITY": {"resolved": "2"},
                            "DESCRIPTION": {"resolved": "TUBE"},
                        },
                    }
                ]
            },
        )
        sizes = {"square tube": ["2 x 2 x 0.25", "3 x 3 x 0.25"]}
        self.swApp = SimpleNamespace(
            GetUserPreferenceStringValue=lambda index: library if index == 29 else "",
            RevisionNumber=lambda: revision,
            GetConfigurationNames=lambda path: sizes.get(
                path.rsplit("\\", 1)[-1].rsplit("/", 1)[-1][: -len(".sldlfp")], []
            ),
        )

    def _handle_com_operation(self, name, operation, *args):
        try:
            data = operation(*args)
        except Exception as e:  # mirrors PyWin32Adapter._handle_com_operation
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {e}"
            )
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)

    def _attempt(self, operation, default=None):
        try:
            return operation()
        except Exception:
            return default

    def _require_doc_type(self, allowed, operation):
        if self.currentModel.type not in allowed:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"{operation} needs an active part document",
            )
        return None

    def _register_sketch_entity(self, prefix, entity):
        self.registered.append(entity)
        return f"{prefix}_{len(self.registered)}"

    def _reset_sketch_entity_registry(self):
        self.reset += 1

    def _sm_volume(self):
        return 1234.5

    async def get_cut_list_properties(self):
        return self.cut


@pytest.fixture(autouse=True)
def _plain_arrays(monkeypatch) -> None:
    monkeypatch.setattr(wm, "_dispatch_array", list)


@pytest.fixture
def library(tmp_path) -> str:
    """ansi inch/square tube.sldlfp (configured) and old/angle/<size> files."""
    (tmp_path / "ansi inch").mkdir()
    (tmp_path / "ansi inch" / "square tube.sldlfp").write_text("")
    (tmp_path / "ansi inch" / "single.sldlfp").write_text("")
    (tmp_path / "ansi inch" / "readme.txt").write_text("")
    (tmp_path / "old" / "angle").mkdir(parents=True)
    (tmp_path / "old" / "angle" / "1 x 1.sldlfp").write_text("")
    (tmp_path / "old" / "empty").mkdir()
    (tmp_path / "loose.sldlfp").write_text("")
    return str(tmp_path)


def _frame_sketch(model: _Model, with_leg: bool = True) -> _Sketch:
    sketch = _Sketch("3DSketch1")
    corners = [(0, 0, 0), (0.5, 0, 0), (0.5, 0.3, 0), (0, 0.3, 0)]
    for i in range(4):
        sketch.segments.append(
            _Segment(f"Line{i + 1}", corners[i], corners[(i + 1) % 4])
        )
    if with_leg:
        sketch.segments.append(_Segment("Line5", (0, 0, 0), (0, 0, 0.4)))
    model.sketches[sketch.Name] = sketch
    return sketch


# ---- pure helpers -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("start", "end", "problem"),
    [
        ([0, 0], [1, 0, 0], "start_mm must be [x, y, z]"),
        ([0, 0, 0], [1, 0], "end_mm must be [x, y, z]"),
        ([1, 2, 3], [1, 2, 3], "the same point"),
    ],
)
def test_3d_line_inputs_are_checked(start, end, problem) -> None:
    assert problem in check_3d_line(start, end)


def test_a_good_3d_line_passes() -> None:
    assert check_3d_line([0, 0, 0], [0, 0, 400]) is None


def test_walk_without_a_standard_lists_types_without_sizes(library) -> None:
    standards = walk_profile_library(library, lambda p: ["never read"])
    assert [s["name"] for s in standards] == ["ansi inch", "old"]
    ansi = {t["name"]: t for t in standards[0]["types"]}
    assert set(ansi) == {"single", "square tube"}
    assert ansi["square tube"]["sizes"] is None
    old = standards[1]["types"]
    assert old == [
        {
            "name": "angle",
            "path": old[0]["path"],
            "layout": "file_per_size",
            "sizes": ["1 x 1"],
        }
    ]


def test_walk_with_a_standard_reads_sizes_case_blind(library) -> None:
    standards = walk_profile_library(
        library, lambda p: ["2 x 2"], standard="ANSI Inch", profile_type="Square Tube"
    )
    assert len(standards) == 1
    assert standards[0]["types"][0]["sizes"] == ["2 x 2"]


def test_walk_names_the_standards_for_an_unknown_one(library) -> None:
    with pytest.raises(LookupError, match="it has: ansi inch, old"):
        walk_profile_library(library, list, standard="din")


def test_walk_names_the_types_for_an_unknown_one(library) -> None:
    with pytest.raises(LookupError, match="it has: single, square tube"):
        walk_profile_library(library, list, standard="ansi inch", profile_type="x")


def test_walk_of_an_empty_standard_says_nothing(tmp_path) -> None:
    (tmp_path / "bare").mkdir()
    with pytest.raises(LookupError, match="it has: nothing"):
        walk_profile_library(str(tmp_path), list, standard="bare", profile_type="x")
    with pytest.raises(LookupError, match="it has: nothing"):
        walk_profile_library(str(tmp_path / "bare"), list, standard="x")


def _std(*types: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"name": "s", "types": list(types)}]


_CONFIGURED = {
    "name": "tube",
    "path": "s/tube.sldlfp",
    "layout": "configurations",
    "sizes": ["2 x 2"],
}
_FILES = {
    "name": "angle",
    "path": "s/angle",
    "layout": "file_per_size",
    "sizes": ["1 x 1"],
}
_SINGLE = {
    "name": "one",
    "path": "s/one.sldlfp",
    "layout": "configurations",
    "sizes": [],
}


def test_resolve_a_configured_size() -> None:
    assert resolve_profile(_std(_CONFIGURED), "Tube", " 2 X 2 ") == (
        "s/tube.sldlfp",
        "2 x 2",
    )


def test_resolve_a_file_per_size() -> None:
    path, config = resolve_profile(_std(_FILES), "angle", "1 x 1")
    assert path.endswith("1 x 1.sldlfp") and config == ""


def test_resolve_a_single_size_profile() -> None:
    assert resolve_profile(_std(_SINGLE), "one", None) == ("s/one.sldlfp", "")


@pytest.mark.parametrize(
    ("types", "kind", "size", "problem"),
    [
        ((_CONFIGURED,), "pipe", "1", "it has: tube"),
        ((), "pipe", "1", "it has: nothing"),
        ((_SINGLE,), "one", "2 x 2", "has one size; leave size out"),
        ((_CONFIGURED,), "tube", None, "Give a size of 'tube': 2 x 2"),
        ((_CONFIGURED,), "tube", "9", "is not a size of 'tube'; sizes: 2 x 2"),
    ],
)
def test_resolve_names_what_exists(types, kind, size, problem) -> None:
    with pytest.raises(LookupError, match=problem):
        resolve_profile(_std(*types), kind, size)


@pytest.mark.parametrize(
    ("groups", "problem"),
    [
        ([], "at least one group"),
        ([{"segments": []}], "group 1 has no segments"),
        ([{"segments": ["Line1"]}, {"segments": ["Line1"]}], "more than one group"),
        (
            [{"segments": ["Line1"], "corner_treatment": "butt"}],
            "is not one of none, miter, butt1, butt2",
        ),
        (
            [
                {
                    "segments": ["Line1"],
                    "align_with_segment": "Line2",
                    "align_axis": "up",
                }
            ],
            "align_axis 'up' is not one of horizontal, vertical",
        ),
        (
            [{"segments": ["Line1"], "align_axis": "vertical"}],
            "align_axis needs align_with_segment",
        ),
        ([{"segments": ["Line1"], "gap_within_group_mm": -1}], "must not be negative"),
    ],
)
def test_groups_are_checked(groups, problem) -> None:
    assert problem in check_groups(groups)


def test_good_groups_pass() -> None:
    assert check_groups([{"segments": ["Line1"], "gap_other_groups_mm": None}]) is None


_ENDS = {
    "Line1": ((0, 0, 0), (500, 0, 0)),
    "Line2": ((500, 0, 0), (500, 300, 0)),
    "Line4": ((0, 300, 0), (0, 0, 0)),
    "Line5": ((0, 0, 0), (0, 0, 400)),
}


def test_a_t_in_one_group_branches() -> None:
    groups = [{"segments": ["Line2"]}, {"segments": ["Line1", "Line4", "Line5"]}]
    assert branching_group(groups, _ENDS) == 2


def test_a_chain_and_unknown_end_points_do_not_branch() -> None:
    groups = [{"segments": ["Line1", "Line2", "Arc1"]}, {"segments": ["Line5"]}]
    assert branching_group(groups, _ENDS) is None


def test_member_lengths_read_the_cut_list() -> None:
    folders = [
        {
            "name": "A<1>",
            "body_count": 3,
            "properties": {
                "LENGTH": {"resolved": "343,73"},
                "DESCRIPTION": {"resolved": "TUBE"},
            },
        },
        {
            "name": "B<2>",
            "body_count": 1,
            "properties": {"LENGTH": {"resolved": "n/a"}},
        },
        {"name": "C<3>", "body_count": 1},
    ]
    assert member_lengths(folders) == [
        {"folder": "A<1>", "quantity": 3, "length_mm": 343.73, "description": "TUBE"},
        {"folder": "B<2>", "quantity": 1, "length_mm": None, "description": None},
        {"folder": "C<3>", "quantity": 1, "length_mm": None, "description": None},
    ]


# ---- library root -------------------------------------------------------------------


def test_the_library_root_is_solidworks_setting(library) -> None:
    assert _Harness(_Model(), library=f"{library};other")._wm_library_root() == library


def test_the_library_root_falls_back_to_program_data(tmp_path, monkeypatch) -> None:
    folder = tmp_path / "SOLIDWORKS" / "SOLIDWORKS 2025" / "weldment profiles"
    folder.mkdir(parents=True)
    monkeypatch.setenv("ProgramData", str(tmp_path))
    harness = _Harness(_Model(), library=str(tmp_path / "missing"))
    assert harness._wm_library_root() == str(folder)


def test_no_library_folder_is_an_error(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ProgramData", str(tmp_path))
    harness = _Harness(_Model(), library="", revision="unknown")
    with pytest.raises(LookupError, match="No weldment profile folder found"):
        harness._wm_library_root()


# ---- 3D sketch ----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_create_3d_sketch_opens_one_and_sets_the_sketch_state() -> None:
    model = _Model()
    harness = _Harness(model)
    result = await harness.create_3d_sketch()
    assert result.data == "3DSketch1"
    assert harness.currentSketchManager is model.SketchManager
    assert model.SketchManager.AddToDB is True
    assert harness._sketch_count == 1 and harness._last_sketch_name == "3DSketch1"
    assert harness.reset == 1


@pytest.mark.asyncio
async def test_create_3d_sketch_needs_a_part() -> None:
    result = await _Harness(_Model(doc_type=3)).create_3d_sketch()
    assert "needs an active part document" in result.error


@pytest.mark.asyncio
async def test_create_3d_sketch_refuses_while_a_sketch_is_open() -> None:
    model = _Model()
    model.active = _Sketch("Sketch1")
    result = await _Harness(model).create_3d_sketch()
    assert "already open" in result.error


@pytest.mark.asyncio
async def test_create_3d_sketch_reports_no_sketch_opened() -> None:
    model = _Model()
    model.opens_sketch = False
    result = await _Harness(model).create_3d_sketch()
    assert "opened no 3D sketch" in result.error


@pytest.mark.asyncio
async def test_add_3d_line_creates_a_named_line_in_metres() -> None:
    model = _Model()
    harness = _Harness(model)
    await harness.create_3d_sketch()
    result = await harness.add_3d_line([0, 0, 0], [0, 0, 400])
    assert result.data == {
        "entity_id": "Line_1",
        "segment_name": "Line1",
        "sketch": "3DSketch1",
        "length_mm": 400.0,
    }
    segment = model.sketches["3DSketch1"].segments[0]
    assert segment.end == (0.0, 0.0, 0.4)


@pytest.mark.asyncio
async def test_add_3d_line_checks_its_points_first() -> None:
    result = await _Harness(_Model()).add_3d_line([0, 0, 0], [0, 0, 0])
    assert "the same point" in result.error


@pytest.mark.asyncio
async def test_add_3d_line_needs_a_sketch() -> None:
    result = await _Harness(_Model()).add_3d_line([0, 0, 0], [1, 0, 0])
    assert "call create_3d_sketch first" in result.error


@pytest.mark.asyncio
async def test_add_3d_line_refuses_a_2d_sketch() -> None:
    model = _Model()
    harness = _Harness(model)
    harness.currentSketchManager = model.SketchManager
    harness.currentSketch = _Sketch("Sketch1", is_3d=False)
    result = await harness.add_3d_line([0, 0, 0], [1, 0, 0])
    assert "The open sketch is 2D" in result.error


@pytest.mark.asyncio
async def test_add_3d_line_reports_a_line_not_created() -> None:
    model = _Model()
    harness = _Harness(model)
    await harness.create_3d_sketch()
    model.SketchManager.creates = False
    result = await harness.add_3d_line([0, 0, 0], [1, 0, 0])
    assert "did not create the line" in result.error


# ---- profile list -------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_weldment_profiles_returns_the_library(library) -> None:
    result = await _Harness(_Model(), library=library).list_weldment_profiles(
        "ansi inch", "square tube"
    )
    assert result.data["library"] == library
    assert result.data["standards"][0]["types"][0]["sizes"] == [
        "2 x 2 x 0.25",
        "3 x 3 x 0.25",
    ]


# ---- structural member --------------------------------------------------------------


def _member_args(**groups_kwargs: Any) -> tuple:
    groups = groups_kwargs.pop("groups", None) or [
        {"segments": ["Line1", "Line2", "Line3", "Line4"], **groups_kwargs},
        {"segments": ["Line5"], "gap_other_groups_mm": 10.0},
    ]
    return ("3DSketch1", "ansi inch", "square tube", "2 x 2 x 0.25", groups)


@pytest.mark.asyncio
async def test_add_structural_member_builds_the_frame(library) -> None:
    model = _Model()
    _frame_sketch(model)
    harness = _Harness(model, library=library)
    result = await harness.add_structural_member(
        *_member_args(gap_within_group_mm=5.0, rotation_deg=90.0)
    )
    assert result.is_success, result.error
    data = result.data
    assert data["feature"] == "square tube 2 x 2 x 0.25(1)"
    assert data["weldment_added"] is True
    assert data["body_count"] == 5
    assert data["volume_mm3"] == 1234.5
    assert data["size"] == "2 x 2 x 0.25"
    assert data["members"][0]["length_mm"] == 550.8
    path, connected, protrude, groups, config = model.FeatureManager.calls[0]
    assert path.endswith("square tube.sldlfp") and config == "2 x 2 x 0.25"
    assert (connected, protrude) == (1, True)
    frame, leg = groups
    assert [s.name for s in frame.Segments] == ["Line1", "Line2", "Line3", "Line4"]
    assert (frame.ApplyCornerTreatment, frame.CornerTreatmentType) == (True, 1)
    assert frame.GapWithinGroup == pytest.approx(0.005)
    assert frame.Angle == pytest.approx(1.5707963)
    assert leg.GapForOtherGroups == pytest.approx(0.010)
    assert not hasattr(leg, "Angle")


@pytest.mark.asyncio
async def test_no_corner_treatment_and_an_existing_weldment(library) -> None:
    model = _Model()
    model.weldment = True
    _frame_sketch(model, with_leg=False)
    harness = _Harness(model, library=library)
    harness.cut = AdapterResult(status=AdapterResultStatus.ERROR, error="no cut list")
    result = await harness.add_structural_member(
        *_member_args(
            groups=[{"segments": ["Line1", "Line2"], "corner_treatment": "none"}]
        )
    )
    assert result.data["weldment_added"] is False
    assert result.data["members"] == []
    group = model.FeatureManager.calls[0][3][0]
    assert group.ApplyCornerTreatment is False
    assert not hasattr(group, "CornerTreatmentType")


@pytest.mark.asyncio
async def test_add_structural_member_needs_a_part() -> None:
    result = await _Harness(_Model(doc_type=2)).add_structural_member(*_member_args())
    assert "needs an active part document" in result.error


@pytest.mark.asyncio
async def test_bad_groups_are_refused_before_solidworks() -> None:
    model = _Model()
    result = await _Harness(model).add_structural_member(
        *_member_args(groups=[{"segments": []}])
    )
    assert "group 1 has no segments" in result.error


@pytest.mark.asyncio
async def test_an_unknown_size_is_named(library) -> None:
    model = _Model()
    _frame_sketch(model)
    args = list(_member_args())
    args[3] = "9 x 9"
    result = await _Harness(model, library=library).add_structural_member(*args)
    assert "is not a size of 'square tube'" in result.error
    assert model.FeatureManager.calls == []


@pytest.mark.asyncio
async def test_an_unknown_segment_lists_the_sketch_segments(library) -> None:
    model = _Model()
    _frame_sketch(model, with_leg=False)
    result = await _Harness(model, library=library).add_structural_member(
        *_member_args()
    )
    assert (
        "'Line5' is not a segment of '3DSketch1'; it has: Line1, Line2" in result.error
    )


@pytest.mark.asyncio
async def test_a_missing_sketch_is_not_found(library) -> None:
    result = await _Harness(_Model(), library=library).add_structural_member(
        *_member_args()
    )
    assert "Sketch '3DSketch1' not found" in result.error


@pytest.mark.asyncio
async def test_an_empty_sketch_has_no_segments(library) -> None:
    model = _Model()
    model.sketches["3DSketch1"] = _Sketch("3DSketch1")
    result = await _Harness(model, library=library).add_structural_member(
        *_member_args()
    )
    assert "has no segments" in result.error


@pytest.mark.asyncio
async def test_a_branching_group_is_refused_before_the_weldment(library) -> None:
    model = _Model()
    _frame_sketch(model)
    groups = [{"segments": ["Line1", "Line2", "Line3", "Line4", "Line5"]}]
    result = await _Harness(model, library=library).add_structural_member(
        *_member_args(groups=groups)
    )
    assert "Group 1 branches" in result.error
    assert model.weldment is False


@pytest.mark.asyncio
async def test_segments_without_end_points_are_not_checked_for_branches(
    library,
) -> None:
    model = _Model()
    sketch = _Sketch("3DSketch1")
    sketch.segments = [_Segment("Arc1"), _Segment("Line1", (0, 0, 0), None)]
    sketch.segments.append(SimpleNamespace(GetName=lambda: None))
    weird = _Segment("Line2")
    weird.GetStartPoint2 = lambda: SimpleNamespace(X=0)
    weird.GetEndPoint2 = lambda: SimpleNamespace(X=0)
    sketch.segments.append(weird)
    model.sketches["3DSketch1"] = sketch
    result = await _Harness(model, library=library).add_structural_member(
        *_member_args(groups=[{"segments": ["Arc1", "Line1", "Line2"]}])
    )
    assert result.is_success, result.error


@pytest.mark.asyncio
async def test_a_weldment_feature_that_fails_is_reported(library) -> None:
    model = _Model()
    _frame_sketch(model)
    model.FeatureManager.weldment_builds = False
    result = await _Harness(model, library=library).add_structural_member(
        *_member_args()
    )
    assert "did not add the Weldment feature" in result.error


@pytest.mark.asyncio
async def test_a_member_that_fails_undoes_the_weldment_it_added(library) -> None:
    model = _Model()
    _frame_sketch(model)
    model.FeatureManager.member_builds = False
    result = await _Harness(model, library=library).add_structural_member(
        *_member_args()
    )
    assert "did not build the structural member" in result.error
    assert model.undone == 1


@pytest.mark.asyncio
async def test_a_member_that_fails_on_a_weldment_undoes_nothing(library) -> None:
    model = _Model()
    model.weldment = True
    _frame_sketch(model)
    model.FeatureManager.member_builds = False
    result = await _Harness(model, library=library).add_structural_member(
        *_member_args()
    )
    assert not result.is_success
    assert model.undone == 0


def test_dispatch_array_wraps_com_objects(monkeypatch) -> None:
    monkeypatch.undo()  # the real helper, not the autouse stand-in
    pythoncom = pytest.importorskip("pythoncom")
    variant = wm._dispatch_array([])
    assert variant.varianttype == pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH
