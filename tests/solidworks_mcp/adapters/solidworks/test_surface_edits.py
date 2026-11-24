"""Unit tests for the surfacing edits mixin (phase 2) against fake COM objects."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks.surface_edits import (
    SolidWorksSurfaceEditsMixin,
    check_extend,
    check_offset,
    check_percent,
    check_trim,
    facing_view,
)

from .test_surfacing import _Body, _calls, _Edge, _Face, _FeatureManager, _Model

# ---- pure helpers -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("normal", "view"),
    [
        ([0, 1, 0], 5),
        ([0, -0.9, 0.1], 6),
        ([0.2, 0, 0.9], 1),
        ([0, 0, -1], 2),
        ([-1, 0, 0], 3),
        ([0.7, 0.1, 0], 4),
        (None, 7),
        ([0, 0, 0], 7),
        ([1], 7),
    ],
)
def test_facing_view(normal, view) -> None:
    assert facing_view(normal) == view


def test_trim_inputs() -> None:
    assert check_trim("Right Plane", None, [[0, 0, 0]]) is None
    assert check_trim(None, ["A", "B"], [[0, 0, 0]]) is None
    assert "not both" in check_trim(None, None, [[0, 0, 0]])
    assert "not both" in check_trim("T", ["A", "B"], [[0, 0, 0]])
    assert "mutual_surfaces" in check_trim(None, ["A"], [[0, 0, 0]])
    assert "pieces_mm" in check_trim("T", None, [])


def test_extend_offset_and_percent_inputs() -> None:
    assert check_extend([[0, 0, 0]], None, 5, "linear") is None
    assert check_extend(None, [0, 0, 0], 5, "same_surface") is None
    assert "edge_points_mm (those edges)" in check_extend(None, None, 5, "linear")
    assert "face_point_mm must be" in check_extend(None, [1], 5, "linear")
    assert "edge_points_mm point 1" in check_extend([[1]], None, 5, "linear")
    assert "distance_mm" in check_extend([[0, 0, 0]], None, 0, "linear")
    assert "extend_type must be one of" in check_extend([[0, 0, 0]], None, 5, "x")
    assert check_offset(0) is None
    for bad in (-1, True, "1", float("inf")):
        assert "distance_mm must be 0 or more" in check_offset(bad)
    assert check_percent(100) is None
    assert "distance_pct" in check_percent(101)
    assert "distance_pct" in check_percent(False)


# ---- fake COM ---------------------------------------------------------------------------


class _Sheet(_Body):
    """A surface body that can be selected."""

    def __init__(self, model: _EditModel, name: str, faces, edges) -> None:  # noqa: ANN001
        super().__init__(name, faces, edges)
        self.model = model

    def Select2(self, append: bool, data: Any) -> bool:
        self.model.picked.append((self.Name, data.Mark))
        return self.model.select_ok


class _CurvedFace(_Face):
    def __init__(self, area: float, near: list[float], normal: list[float]) -> None:
        super().__init__(area, near)
        self.normal = normal

    def GetSurface(self) -> Any:
        return SimpleNamespace(EvaluateAtPoint=lambda *p: [*self.normal, 9, 9, 9])


class _Knit:
    def __init__(self, model: _EditModel) -> None:
        self.model = model
        self.UseTryToFormSolid = False

    def AccessSelections(self, model: Any, component: Any) -> bool:
        return True


class _EditManager(_FeatureManager):
    def InsertSewRefSurface(self, *args) -> Any:
        return self.model.build(
            "InsertSewRefSurface", args, "Surface-Knit1", "Sew", 2000
        )

    def InsertFillSurface2(self, *args) -> Any:
        return self.model.build(
            "InsertFillSurface2", args, "Surface-Fill1", "Fill", 400
        )

    def FeatureBossThicken(self, *args) -> Any:
        self.model.solids.append(_Body("Thicken1", [], [], volume_mm3=12880.53))
        return self.model.build("FeatureBossThicken", args, "Thicken1", "Thicken")

    def PreTrimSurface(self, *args) -> bool:
        self.model.calls.append(("PreTrimSurface", args))
        return self.model.pre_ok

    def PostTrimSurface(self, *args) -> Any:
        return self.model.build("PostTrimSurface", args, "Surface-Trim1", "Trim", 5000)

    def InsertUntrimSurface2(self, *args) -> Any:
        return self.model.build(
            "InsertUntrimSurface2", args, "Surface-Untrim1", "Un", 1
        )


class _EditModel(_Model):
    def __init__(self) -> None:
        super().__init__()
        self.FeatureManager = _EditManager(self)
        self.picked: list[tuple[str, int]] = []
        self.pre_ok = True
        self.knit = _Knit(self)
        self.modify_ok = True
        self.Extension = SimpleNamespace(
            SelectByID2=lambda *args: self.calls.append(("SelectByID2", args)) or False
        )
        self.add("Right Plane", "RefPlane")

    def sheet(self, name: str, face: _Face | None = None) -> _Sheet:
        body = _Sheet(self, name, [face or _Face(100)], [_Edge(1)] * 4)
        self.sheets.append(body)
        return body

    def add(self, name: str, kind: str, area: float | None = None) -> None:
        super().add(name, kind, area)
        if kind == "Sew":
            feature = self.tree[-1]
            feature.GetDefinition = lambda: self.knit
            feature.ModifyDefinition = self._modify

    def _modify(self, data: Any, model: Any, component: Any) -> bool:
        self.calls.append(("ModifyDefinition", (data.UseTryToFormSolid,)))
        if self.modify_ok:
            self.solids.append(_Body("Surface-Knit1", [], [], volume_mm3=8000))
        return self.modify_ok

    def ShowNamedView2(self, name: str, view: int) -> None:
        self.calls.append(("ShowNamedView2", (view,)))

    def ViewZoomtofit2(self) -> None:
        return None

    def InsertExtendSurface(self, *args) -> Any:
        return self.build("InsertExtendSurface", args, "Surface-Extend1", "Ext", 1500)

    def InsertOffsetSurface(self, *args) -> Any:
        return self.build("InsertOffsetSurface", args, "Surface-Offset1", "Off", 1500)


class _Harness(SolidWorksSurfaceEditsMixin):
    """The mixin plus the PyWin32Adapter members it relies on."""

    def __init__(self, model: _EditModel) -> None:
        self.currentModel = model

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


# ---- knit, fill, thicken --------------------------------------------------------------


@pytest.mark.asyncio
async def test_knit_selects_bodies_on_mark_1() -> None:
    model = _EditModel()
    model.sheet("A")
    model.sheet("B")
    result = await _Harness(model).knit_surfaces(["A", "B"], gap_tolerance_mm=0.1)

    assert result.data["feature"] == "Surface-Knit1"
    assert model.picked == [("A", 1), ("B", 1)]
    assert _calls(model, "InsertSewRefSurface") == [
        (False, False, True, 0.0001, 0.0001)
    ]
    assert _calls(model, "ModifyDefinition") == []


@pytest.mark.asyncio
async def test_knit_to_a_solid_sets_the_flag_afterwards() -> None:
    model = _EditModel()
    model.sheet("A")
    model.sheet("B")
    result = await _Harness(model).knit_surfaces(["A", "B"], create_solid=True)

    assert _calls(model, "ModifyDefinition") == [(True,)]
    assert result.data["solid_bodies"] == [
        {"name": "Surface-Knit1", "volume_mm3": 8000.0}
    ]

    model = _EditModel()
    model.sheet("A")
    model.sheet("B")
    model.modify_ok = False
    result = await _Harness(model).knit_surfaces(["A", "B"], create_solid=True)
    assert "could not make a solid" in result.error


@pytest.mark.asyncio
async def test_knit_errors() -> None:
    model = _EditModel()
    model.sheet("A")
    harness = _Harness(model)
    assert (
        "surface_names needs at least 2" in (await harness.knit_surfaces(["A"])).error
    )
    assert (
        "gap_tolerance_mm"
        in (await harness.knit_surfaces(["A", "B"], gap_tolerance_mm=0)).error
    )
    missing = await harness.knit_surfaces(["A", "Z"])
    assert missing.error == "No surface body named 'Z'; surface bodies: ['A']"

    model.select_ok = False
    model.sheet("B")
    assert (
        "Could not select the surface body"
        in (await harness.knit_surfaces(["A", "B"])).error
    )

    model = _EditModel()
    model.sheet("A")
    model.sheet("B")
    model.builds = False
    assert (
        "they must share edges"
        in (await _Harness(model).knit_surfaces(["A", "B"])).error
    )
    model.builds = False
    assert (
        "close a volume"
        in (await _Harness(model).knit_surfaces(["A", "B"], create_solid=True)).error
    )


@pytest.mark.asyncio
async def test_fill_selects_edges_on_mark_1() -> None:
    model = _EditModel()
    edge = _Edge(1, near=[10, 20, 0])
    model.sheets.append(_Sheet(model, "Box", [], [edge]))
    result = await _Harness(model).create_filled_surface([[10, 20, 0]])

    assert result.data["feature"] == "Surface-Fill1"
    assert edge.selected == 1
    assert _calls(model, "InsertFillSurface2") == [(1, 0, None, None, None, None)]
    assert "edge_points_mm" in (await _Harness(model).create_filled_surface([])).error


@pytest.mark.asyncio
async def test_fill_refuses_options_the_api_cannot_set() -> None:
    model = _EditModel()
    harness = _Harness(model)
    tangent = await harness.create_filled_surface([[10, 20, 0]], "tangent")
    optimized = await harness.create_filled_surface(
        [[10, 20, 0]], optimize_surface=True
    )
    bad = await harness.create_filled_surface([[10, 20, 0]], "smooth")
    assert "cannot be set through the SOLIDWORKS API" in tangent.error
    assert "cannot be set through the SOLIDWORKS API" in optimized.error
    assert "curvature_control must be one of" in bad.error
    assert _calls(model, "InsertFillSurface2") == []


@pytest.mark.asyncio
async def test_thicken() -> None:
    model = _EditModel()
    model.sheet("Surface-Extrude1")
    result = await _Harness(model).thicken_surface("Surface-Extrude1", 2, "both")

    assert result.data["solid_bodies"] == [{"name": "Thicken1", "volume_mm3": 12880.53}]
    assert model.picked == [("Surface-Extrude1", 1)]
    assert _calls(model, "FeatureBossThicken") == [
        (0.002, 2, 0, False, True, True, True)
    ]

    model = _EditModel()
    model.sheet("Knit")
    await _Harness(model).thicken_surface("Knit", 0, fill_volume=True)
    assert _calls(model, "FeatureBossThicken")[0][:4] == (0.0, 0, 0, True)


@pytest.mark.asyncio
async def test_thicken_errors() -> None:
    harness = _Harness(_EditModel())
    assert (
        "side must be one of" in (await harness.thicken_surface("S", 2, "inside")).error
    )
    assert "thickness_mm" in (await harness.thicken_surface("S", 0)).error
    model = _EditModel()
    model.sheet("Knit")
    model.builds = False
    assert (
        "fill_volume needs a closed"
        in (await _Harness(model).thicken_surface("Knit", 0, fill_volume=True)).error
    )


# ---- trim, untrim -----------------------------------------------------------------------


def _trim_model() -> _EditModel:
    model = _EditModel()
    model.sheet("Surface-Plane1", _CurvedFace(10000, [25, 0, 10], [0, -1, 0]))
    model.sheet("Surface-Extrude1", _CurvedFace(3600, [0, 15, 10], [1, 0, 0]))
    return model


@pytest.mark.asyncio
async def test_standard_trim_faces_each_piece_then_picks_it() -> None:
    model = _trim_model()
    result = await _Harness(model).trim_surface(
        [[25, 0, 10]], trim_tool="Surface-Extrude1", keep_pieces=False
    )

    assert result.data["feature"] == "Surface-Trim1"
    assert model.picked == [("Surface-Extrude1", 0)]
    assert _calls(model, "PreTrimSurface") == [(False, True, False, True)]
    assert _calls(model, "ShowNamedView2") == [(6,)]  # bottom: normal -y
    (pick,) = _calls(model, "SelectByID2")
    assert pick[:5] == ("", "SURFACEBODY", 0.025, 0.0, 0.01)
    assert _calls(model, "PostTrimSurface") == [(True,)]


@pytest.mark.asyncio
async def test_a_plane_as_tool_and_a_mutual_trim() -> None:
    model = _trim_model()
    assert (
        await _Harness(model).trim_surface([[25, 0, 10]], trim_tool="Right Plane")
    ).is_success
    assert model.selected == [("Right Plane", 0, True)]

    model = _trim_model()
    result = await _Harness(model).trim_surface(
        [[25, 0, 10], [0, 15, 10]],
        mutual_surfaces=["Surface-Plane1", "Surface-Extrude1"],
    )
    assert result.is_success
    assert model.picked == [("Surface-Plane1", 0), ("Surface-Extrude1", 0)]
    assert _calls(model, "PreTrimSurface") == [(True, True, False, False)]
    assert _calls(model, "ShowNamedView2") == [(6,), (4,)]


@pytest.mark.asyncio
async def test_trim_errors() -> None:
    harness = _Harness(_trim_model())
    assert "not both" in (await harness.trim_surface([[0, 0, 0]])).error
    off = await harness.trim_surface([[25, 5, 10]], trim_tool="Right Plane")
    assert off.error.startswith("No face passes through [25, 5, 10] mm")

    model = _trim_model()
    model.pre_ok = False
    assert (
        "could not prepare the trim"
        in (
            await _Harness(model).trim_surface([[25, 0, 10]], trim_tool="Right Plane")
        ).error
    )

    model = _trim_model()
    model.builds = False
    assert (
        "removing the pieces"
        in (
            await _Harness(model).trim_surface(
                [[25, 0, 10]], trim_tool="Right Plane", keep_pieces=False
            )
        ).error
    )


@pytest.mark.asyncio
async def test_a_face_without_a_surface_falls_back_to_isometric() -> None:
    model = _EditModel()
    model.sheet("P", _Face(100, near=[0, 0, 0]))
    await _Harness(model).trim_surface([[0, 0, 0]], trim_tool="Right Plane")
    assert _calls(model, "ShowNamedView2") == [(7,)]


@pytest.mark.asyncio
async def test_untrim() -> None:
    model = _trim_model()
    result = await _Harness(model).untrim_surface([25, 0, 10], "external", 100)
    assert result.data["feature"] == "Surface-Untrim1"
    assert _calls(model, "InsertUntrimSurface2") == [(2, 0, 100.0, True, False)]

    harness = _Harness(_trim_model())
    assert (
        "edges must be one of"
        in (await harness.untrim_surface([0, 0, 0], "outer")).error
    )
    assert "distance_pct" in (await harness.untrim_surface([0, 0, 0], "all", -1)).error

    model = _trim_model()
    model.builds = False
    hinted = await _Harness(model).untrim_surface([25, 0, 10])
    assert "outer edges grow only with distance_pct above 0" in hinted.error
    model.builds = False
    plain = await _Harness(model).untrim_surface([25, 0, 10], "internal")
    assert plain.error.endswith("(internal edges)")


# ---- extend, offset ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_extend_edges_or_a_face() -> None:
    model = _EditModel()
    edge = _Edge(1, near=[40, 0, -15])
    model.sheets.append(
        _Sheet(model, "Plate", [_Face(1200, near=[20, 0, -15])], [edge])
    )

    result = await _Harness(model).extend_surface(10, edge_points_mm=[[40, 0, -15]])
    assert result.data["feature"] == "Surface-Extend1"
    assert edge.selected == 0
    assert _calls(model, "InsertExtendSurface") == [(False, 0, 0.01)]

    model.builds = False
    face = await _Harness(model).extend_surface(
        5, face_point_mm=[20, 0, -15], extend_type="linear"
    )
    assert "every edge of the face at [20, 0, -15]" in face.error
    assert _calls(model, "InsertExtendSurface")[-1] == (True, 0, 0.005)
    assert (
        "edge_points_mm (those edges)"
        in (await _Harness(model).extend_surface(5)).error
    )


@pytest.mark.asyncio
async def test_offset() -> None:
    model = _EditModel()
    model.sheets.append(_Sheet(model, "Plate", [_Face(1200, near=[20, 0, -15])], []))
    result = await _Harness(model).offset_surface([[20, 0, -15]], 5, reverse=True)
    assert result.data["feature"] == "Surface-Offset1"
    assert _calls(model, "InsertOffsetSurface") == [(0.005, True)]
    assert (
        "distance_mm"
        in (await _Harness(model).offset_surface([[20, 0, -15]], -1)).error
    )
