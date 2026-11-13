"""Unit tests for the Unfold and Fold builders, over the fake sheet metal part.

The fake part comes from ``test_sheet_metal``. Here it also has faces (by
rounded mm point) that know their surface and owning feature, a bend
feature, and the two insert calls, which add an Unfold or Fold feature
when the selection is what SOLIDWORKS needs (fixed face on mark 1).
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.adapters.solidworks import sheet_metal_folds as smf
from solidworks_mcp.adapters.solidworks.sheet_metal_folds import (
    SolidWorksSheetMetalFoldMixin,
    check_fold_inputs,
)

from .test_sheet_metal import _Feature, _Harness, _Model


class _Surface:
    def __init__(self, kind: str) -> None:
        self.kind = kind

    def IsPlane(self):
        return self.kind == "plane"

    def IsCylinder(self):
        return self.kind == "cylinder"


class _Face:
    def __init__(self, kind: str, feature: Any = None, selectable: bool = True) -> None:
        self.kind = kind
        self.feature = feature
        self.selectable = selectable

    def GetSurface(self):
        return _Surface(self.kind)

    def GetFeature(self):
        return self.feature


class _FoldsData:
    def __init__(self, bends: list[Any]) -> None:
        self.Bends = tuple(bends)
        self.accessed = 0
        self.released = 0

    def AccessSelections(self, model, component):
        self.accessed += 1
        return True

    def ReleaseSelectionAccess(self):
        self.released += 1


class _FoldModel(_Model):
    def __init__(self, flat: bool = False) -> None:
        super().__init__(sheet_metal=True, flat=flat)
        self.bend = _Feature(self, "BaseBend1", "SketchBend")
        self.features.insert(-1, self.bend)
        self.faces: dict[tuple, _Face] = {
            (50, 2, 30): _Face("plane"),
            (99, 1, 30): _Face("cylinder", self.bend),
            (99, 9, 30): _Face("cylinder", None),
            (0, 0, 9): _Face("other"),
        }
        self.builds = True
        self.inserted: list[tuple[str, list]] = []
        self.box: Any = (0.0, 0.0, 0.0, 0.1467, 0.002, 0.06)

    def _insert(self, kind: str, type_name: str) -> None:
        picks = self.selection_log[self.cleared_at :]
        self.inserted.append((kind, picks))
        fixed = [e for e, mark in picks if isinstance(e, _Face) and mark == 1]
        if self.builds and fixed:
            count = sum(1 for f in self.features if f.type_name == type_name) + 1
            data = _FoldsData([self.bend])
            self.features.insert(-1, _Feature(self, f"{kind}{count}", type_name, data))

    def InsertSheetMetalUnfold(self):
        self._insert("Unfold", "UnFold")

    def InsertSheetMetalFold(self):
        self._insert("Fold", "Fold")

    def GetBodies2(self, _kind, _visible):
        if self.box is None:
            return ()
        return (SimpleNamespace(GetBodyBox=lambda: self.box),)


class _FacePicker:
    def __init__(self, adapter) -> None:
        self.model = adapter.currentModel

    def nearest(self, getter, point):
        assert getter == "GetFaces"
        face = self.model.faces.get(tuple(round(v * 1000) for v in point))
        return None if face is None else (face, 0.0)

    def select(self, entity, append, mark=0):
        self.model.selection_log.append((entity, mark))
        return entity.selectable


class _FoldHarness(SolidWorksSheetMetalFoldMixin, _Harness):
    """The fold mixin plus the fake adapter members."""


@pytest.fixture(autouse=True)
def _fakes(monkeypatch) -> None:
    monkeypatch.setattr(smf, "_BodyEntityPicker", _FacePicker)
    monkeypatch.setattr(smf, "_null_callout", lambda: None)
    monkeypatch.setattr(sm, "_null_callout", lambda: None)
    monkeypatch.setattr(
        smf, "_feature_count", lambda adapter: len(adapter.currentModel.features)
    )


# ---- inputs -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        (([0, 0],), "fixed_face_point_mm must be"),
        (([0, 0, 0], []), "bend_points_mm needs"),
        (([0, 0, 0], [[0, 0]]), "bend_points_mm needs"),
        (([0, 0, 0], None, []), "bend_names needs"),
        (([0, 0, 0], None, [" "]), "bend_names needs"),
    ],
)
def test_fold_inputs_are_checked(args, problem) -> None:
    assert problem in check_fold_inputs(*args)


def test_good_fold_inputs_pass() -> None:
    assert check_fold_inputs([0, 0, 0]) is None
    assert check_fold_inputs([0, 0, 0], [[1, 2, 3]], ["BaseBend1"]) is None


# ---- add_unfold ---------------------------------------------------------------------


@pytest.mark.asyncio
async def test_unfold_selects_the_fixed_face_on_mark_1_and_the_bends_on_mark_0() -> (
    None
):
    model = _FoldModel()
    result = await _FoldHarness(model).add_unfold(
        [50, 2, 30], [[99, 1, 30], [99, 1, 30]]
    )
    assert result.is_success, result.error
    data = result.data
    assert data["features"] == ["Unfold1"] and data["bends"] == ["BaseBend1"]
    assert data["body_box_mm"] == [0.0, 0.0, 0.0, 146.7, 2.0, 60.0]
    kind, picks = model.inserted[0]
    assert kind == "Unfold"
    assert [(e if isinstance(e, str) else type(e).__name__, m) for e, m in picks] == [
        ("_Face", 1),
        ("BaseBend1", 0),
    ]


@pytest.mark.asyncio
async def test_unfold_without_points_takes_every_bend_and_folds_a_flat_part_first() -> (
    None
):
    model = _FoldModel(flat=True)
    result = await _FoldHarness(model).add_unfold([50, 2, 30])
    assert result.is_success, result.error
    assert result.data["bends"] == ["BaseBend1"] and result.data["folded_first"] is True


@pytest.mark.asyncio
async def test_unfold_errors() -> None:
    harness = _FoldHarness(_FoldModel())
    assert (
        "not a bend; give a point"
        in (await harness.add_unfold([50, 2, 30], [[50, 2, 30]])).error
    )
    assert (
        "belongs to no bend"
        in (await harness.add_unfold([50, 2, 30], [[99, 9, 30]])).error
    )
    assert (
        "No face passes through (1, 1, 1) mm"
        in (await harness.add_unfold([1, 1, 1])).error
    )
    assert (
        "the fixed face must be flat" in (await harness.add_unfold([99, 1, 30])).error
    )
    assert "fixed_face_point_mm must be" in (await harness.add_unfold([1, 1])).error
    model = _FoldModel()
    model.features.remove(model.bend)
    assert (
        "no bends to unfold"
        in (await _FoldHarness(model).add_unfold([50, 2, 30])).error
    )
    model = _FoldModel()
    model.builds = False
    assert (
        "built no UnFold" in (await _FoldHarness(model).add_unfold([50, 2, 30])).error
    )
    assert (
        "needs an active part"
        in (await _FoldHarness(_Model(doc_type=2)).add_unfold([0, 0, 0])).error
    )


@pytest.mark.asyncio
async def test_unselectable_faces_and_bends_are_reported() -> None:
    model = _FoldModel()
    model.faces[(50, 2, 30)].selectable = False
    assert (
        "Could not select the fixed face"
        in (await _FoldHarness(model).add_unfold([50, 2, 30])).error
    )
    model = _FoldModel()
    model.selectable = False
    assert (
        "Could not select the bend BaseBend1"
        in (await _FoldHarness(model).add_unfold([50, 2, 30])).error
    )


@pytest.mark.asyncio
async def test_a_part_without_a_body_has_no_box() -> None:
    model = _FoldModel()
    model.box = None
    assert (await _FoldHarness(model).add_unfold([50, 2, 30])).data[
        "body_box_mm"
    ] is None


# ---- add_fold -----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fold_refolds_the_newest_unfolds_bends() -> None:
    model = _FoldModel()
    harness = _FoldHarness(model)
    assert (await harness.add_unfold([50, 2, 30])).is_success
    result = await harness.add_fold([50, 2, 30])
    assert result.is_success, result.error
    assert result.data["features"] == ["Fold1"] and result.data["bends"] == [
        "BaseBend1"
    ]
    unfold = next(f for f in model.features if f.type_name == "UnFold")
    assert (unfold.definition.accessed, unfold.definition.released) == (1, 1)
    kind, picks = model.inserted[-1]
    assert kind == "Fold" and [m for _e, m in picks] == [1, 0]


@pytest.mark.asyncio
async def test_fold_by_name_and_its_errors() -> None:
    harness = _FoldHarness(_FoldModel())
    assert "has no Unfold to fold back" in (await harness.add_fold([50, 2, 30])).error
    named = await harness.add_fold([50, 2, 30], ["BaseBend1"])
    assert named.is_success, named.error
    assert (
        "'Nope' is not a bend of the part; its bends: BaseBend1"
        in (await harness.add_fold([50, 2, 30], ["Nope"])).error
    )
    model = _FoldModel()
    model.builds = False
    message = (await _FoldHarness(model).add_fold([50, 2, 30], ["BaseBend1"])).error
    assert "built no Fold" in message and "that are unfolded" in message
    assert "bend_names needs" in (await harness.add_fold([0, 0, 0], [])).error
    assert (
        "needs an active part"
        in (await _FoldHarness(_Model(doc_type=2)).add_fold([0, 0, 0])).error
    )


@pytest.mark.asyncio
async def test_a_part_without_bends_names_none() -> None:
    model = _FoldModel()
    model.features.remove(model.bend)
    message = (await _FoldHarness(model).add_fold([50, 2, 30], ["BaseBend1"])).error
    assert "its bends: none" in message
