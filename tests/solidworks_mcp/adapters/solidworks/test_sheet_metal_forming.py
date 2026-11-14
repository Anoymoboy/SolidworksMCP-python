"""Unit tests for forming tools and their patterns, over a fake sheet metal part.

The fake part comes from ``test_sheet_metal``. Here it also has faces and edges,
``SelectByID2`` with the face it picks, ``InsertFormToolFeature`` (adds a
``FormToolInstance`` when a face is picked) and ``FeatureLinearPattern5`` (adds
a pattern when the form feature is on mark 4 and an edge on mark 1).
"""

from __future__ import annotations

import os
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.adapters.solidworks import sheet_metal_folds as smf
from solidworks_mcp.adapters.solidworks import sheet_metal_forming as smt
from solidworks_mcp.adapters.solidworks.sheet_metal_forming import (
    SolidWorksSheetMetalFormingMixin,
    check_forming_tool_inputs,
    check_pattern_inputs,
    library_tools,
    resolve_tool,
)

from .test_sheet_metal import _Feature, _Harness, _Manager, _Model
from .test_sheet_metal_folds import _Face


class _PickFace(_Face):
    def __init__(self, at: tuple[float, float, float]) -> None:
        super().__init__("plane")
        self.at = at

    def GetClosestPointOn(self, x, y, z):
        return self.at


class _Line:
    def __init__(self, start, end, line=True, no_vertex=False) -> None:
        self.start, self.end, self.line, self.no_vertex = start, end, line, no_vertex

    def GetCurve(self):
        return SimpleNamespace(IsLine=lambda: self.line)

    def GetStartVertex(self):
        return None if self.no_vertex else SimpleNamespace(GetPoint=lambda: self.start)

    def GetEndVertex(self):
        return SimpleNamespace(GetPoint=lambda: self.end)


class _FormManager(_Manager):
    def InsertFormToolFeature(self, *args):
        model = self.model
        self.calls.append(("InsertFormToolFeature", args))
        if model.partial:
            model.features.insert(-1, _Feature(model, "Stray1", "Stray"))
        if not (model.forms_build and model.picked_face is not None):
            return None
        feature = _Feature(model, "louver1", "FormToolInstance")
        model.features.insert(-1, feature)
        model.volume = (model.volume or 0) + 2.138094e-7
        return feature

    def FeatureLinearPattern5(self, *args):
        model = self.model
        self.calls.append(("FeatureLinearPattern5", args))
        picks = model.selection_log[model.cleared_at :]
        marks = sorted(m for _e, m in picks)
        if model.partial:
            model.features.insert(-1, _Feature(model, "Stray2", "Stray"))
        if not model.patterns_build or marks != [1, 4]:
            return None
        pattern = _Feature(model, "LPattern1", "LPattern")
        if model.pattern_adds:
            model.features.insert(-1, pattern)
        return pattern


class _FormModel(_Model):
    def __init__(self) -> None:
        super().__init__(sheet_metal=True)
        self.FeatureManager = _FormManager(self)
        self.faces = {(10, 0, 5): _PickFace((0.010, 0.0, 0.005))}
        self.lines = [
            _Line((0, 0, 0), (0, 0, 0.08), line=False),
            _Line((0, 0, 0), (0, 0, 0.08), no_vertex=True),
            _Line((0, 0, 0), (0, 0, 0)),
            _Line((-0.075, 0, 0.04), (0.075, 0, 0.04)),
        ]
        self.picked_face: Any = None
        self.pick_lands: Any = self.faces[(10, 0, 5)]
        self.select_ok = True
        self.forms_build = True
        self.patterns_build = True
        self.pattern_adds = True
        self.partial = False
        self.Extension.SelectByID2 = self._select_by_id
        self.SelectionManager = SimpleNamespace(
            GetSelectedObject6=lambda _i, _m: self.picked_face
        )

    def _select_by_id(self, name, kind, x, y, z, append, mark, callout, option):
        self.picked_face = self.pick_lands if self.select_ok else None
        return self.select_ok

    def ClearSelection2(self, _all):
        super().ClearSelection2(_all)
        self.picked_face = None

    def GetBodies2(self, _kind, _visible):
        return (SimpleNamespace(),)


class _Picker:
    def __init__(self, adapter) -> None:
        self.model = adapter.currentModel

    def nearest(self, getter, point):
        face = self.model.faces.get(tuple(round(v * 1000) for v in point))
        return None if face is None else (face, 0.0)

    def entities(self, getter):
        return self.model.lines

    def select(self, entity, append, mark=0):
        self.model.selection_log.append((entity, mark))
        return self.model.select_ok


class _FormHarness(SolidWorksSheetMetalFormingMixin, _Harness):
    """The forming mixin plus the fake adapter members."""


@pytest.fixture(autouse=True)
def _fakes(monkeypatch, tmp_path) -> None:
    for module in (smt, smf, sm):
        monkeypatch.setattr(module, "_BodyEntityPicker", _Picker)
    monkeypatch.setattr(smt, "_null_callout", lambda: None)
    monkeypatch.setattr(sm, "_null_callout", lambda: None)
    library = tmp_path / "SOLIDWORKS 2025" / "forming tools" / "louvers"
    library.mkdir(parents=True)
    (library / "louver.sldftp").write_text("")
    monkeypatch.setattr(
        smt, "LIBRARY_GLOB", str(tmp_path / "SOLIDWORKS *" / "forming tools")
    )


# ---- inputs and the library ---------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        ((" ", [0, 0, 0]), "tool needs a forming tool name"),
        (("louver", [0, 0]), "face_point_mm must be"),
        (("louver", [0, 0, 0], float("nan")), "rotation_deg must be"),
    ],
)
def test_forming_inputs_are_checked(args, problem) -> None:
    assert problem in check_forming_tool_inputs(*args)


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        (("", [1, 0, 0], 30, 3), "feature_name needs"),
        (("louver1", [0, 0, 0], 30, 3), "direction must be a non-zero"),
        (("louver1", [1, 0], 30, 3), "direction must be a non-zero"),
        (("louver1", [1, 0, 0], 0, 3), "spacing_mm must be more than 0"),
        (("louver1", [1, 0, 0], 30, 1), "count must be 2 or more"),
    ],
)
def test_pattern_inputs_are_checked(args, problem) -> None:
    assert problem in check_pattern_inputs(*args)


def test_good_inputs_pass() -> None:
    assert check_forming_tool_inputs("louver", [0, 0, 0], 90) is None
    assert check_pattern_inputs("louver1", [1, 0, 0], 30, 3) is None


def test_the_library_is_listed_and_names_resolve(tmp_path) -> None:
    tools = library_tools()
    assert list(tools) == ["louver"]
    assert resolve_tool("Louver") == tools["louver"]
    assert resolve_tool("louver.sldftp") == tools["louver"]
    assert resolve_tool(tools["louver"]) == tools["louver"]
    with pytest.raises(LookupError, match="its tools: louver"):
        resolve_tool("dimple")
    with pytest.raises(LookupError, match="is not a forming tool"):
        resolve_tool(os.path.join(str(tmp_path), "bracket.sldprt"))
    with pytest.raises(LookupError, match="is not a forming tool"):
        resolve_tool("bracket.sldprt")
    with pytest.raises(LookupError, match="No forming tool file at"):
        resolve_tool(os.path.join(str(tmp_path), "gone.sldftp"))


def test_an_empty_library_says_so(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(smt, "LIBRARY_GLOB", str(tmp_path / "nowhere"))
    with pytest.raises(LookupError, match="none installed"):
        resolve_tool("louver")


# ---- insert_forming_tool ------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_louver_is_placed_at_the_picked_point() -> None:
    model = _FormModel()
    result = await _FormHarness(model).insert_forming_tool(
        "louver", [10, 0, 5], 90, True
    )
    assert result.is_success, result.error
    data = result.data
    assert data["features"] == ["louver1"] and data["body_count"] == 1
    assert data["tool_path"].endswith("louver.sldftp")
    assert (data["rotation_deg"], data["flip"]) == (90.0, True)
    args = model.FeatureManager.calls[-1][1]
    assert args[1] is True and args[2] == pytest.approx(1.5707963)
    assert args[3:] == ("", False, True, True, True, False)


@pytest.mark.asyncio
async def test_insert_errors() -> None:
    harness = _FormHarness(_FormModel())
    assert (
        "No face passes through"
        in (await harness.insert_forming_tool("louver", [1, 1, 1])).error
    )
    assert (
        "its tools: louver"
        in (await harness.insert_forming_tool("dimple", [10, 0, 5])).error
    )
    assert "tool needs" in (await harness.insert_forming_tool("", [10, 0, 5])).error
    model = _FormModel()
    model.select_ok = False
    assert (
        "Could not pick the face at"
        in (await _FormHarness(model).insert_forming_tool("louver", [10, 0, 5])).error
    )
    model = _FormModel()
    model.pick_lands = _PickFace((0.5, 0.5, 0.5))  # a face in front of it
    assert (
        "another face is in front"
        in (await _FormHarness(model).insert_forming_tool("louver", [10, 0, 5])).error
    )
    model = _FormModel()
    model.forms_build = False
    model.partial = True
    message = (
        await _FormHarness(model).insert_forming_tool("louver", [10, 0, 5])
    ).error
    assert "placed no forming tool" in message
    assert "Stray1" not in [f.Name for f in model.features]
    plain = _Model()
    assert (
        "not sheet metal"
        in (await _FormHarness(plain).insert_forming_tool("louver", [10, 0, 5])).error
    )
    assert (
        "needs an active part"
        in (
            await _FormHarness(_Model(doc_type=2)).insert_forming_tool(
                "louver", [0, 0, 0]
            )
        ).error
    )


# ---- pattern_forming_tool -----------------------------------------------------------


async def _with_louver() -> tuple[_FormModel, _FormHarness]:
    model = _FormModel()
    harness = _FormHarness(model)
    assert (await harness.insert_forming_tool("louver", [10, 0, 5])).is_success
    return model, harness


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("direction", "flip"), [([1, 0, 0], False), ([-2, 0, 0], True)]
)
async def test_a_row_runs_along_an_edge_flipped_to_the_direction(
    direction, flip
) -> None:
    model, harness = await _with_louver()
    result = await harness.pattern_forming_tool("louver1", direction, 30, 3)
    assert result.is_success, result.error
    data = result.data
    assert data["features"] == ["LPattern1"] and data["route"] == "linear_pattern"
    assert (data["seed"], data["count"], data["spacing_mm"]) == ("louver1", 3, 30.0)
    args = model.FeatureManager.calls[-1][1]
    assert args[:5] == (3, pytest.approx(0.03), 1, 0.01, flip)


@pytest.mark.asyncio
async def test_pattern_errors() -> None:
    model, harness = await _with_louver()
    assert (
        "its form tool features: louver1"
        in (await harness.pattern_forming_tool("louver9", [1, 0, 0], 30, 3)).error
    )
    assert (
        "No straight edge of the part runs along"
        in (await harness.pattern_forming_tool("louver1", [1, 0, 1], 30, 3)).error
    )
    assert (
        "count must be"
        in (await harness.pattern_forming_tool("louver1", [1, 0, 0], 30, 1)).error
    )
    model.patterns_build = False
    model.partial = True
    assert (
        "built no pattern of louver1"
        in (await harness.pattern_forming_tool("louver1", [1, 0, 0], 30, 3)).error
    )
    assert "Stray2" not in [f.Name for f in model.features]
    model, harness = await _with_louver()
    model.pattern_adds = False
    assert (
        "built no pattern"
        in (await harness.pattern_forming_tool("louver1", [1, 0, 0], 30, 3)).error
    )
    model, harness = await _with_louver()
    model.selectable = False
    assert (
        "Could not select louver1"
        in (await harness.pattern_forming_tool("louver1", [1, 0, 0], 30, 3)).error
    )
    model, harness = await _with_louver()
    model.select_ok = False
    assert (
        "Could not select the direction edge"
        in (await harness.pattern_forming_tool("louver1", [1, 0, 0], 30, 3)).error
    )
    assert (
        "needs an active part"
        in (
            await _FormHarness(_Model(doc_type=2)).pattern_forming_tool(
                "louver1", [1, 0, 0], 30, 3
            )
        ).error
    )
    plain = _FormHarness(_Model())
    assert (
        "not sheet metal"
        in (await plain.pattern_forming_tool("louver1", [1, 0, 0], 30, 3)).error
    )
    none = _FormHarness(_FormModel())
    assert (
        "features: none"
        in (await none.pattern_forming_tool("louver1", [1, 0, 0], 30, 3)).error
    )
