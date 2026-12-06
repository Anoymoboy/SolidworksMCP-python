"""Lids over openings (``flow_lids``): requests, the outward check, and fake COM.

The fakes follow the 2026-12-06 probe (com-api-pitfalls #88): the face's
outer loop is copied into a sketch on the face and extruded outward; the lid
must merge into the one body and grow the part outward.
"""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import flow_lids as fl
from solidworks_mcp.adapters.solidworks import io as sw_io
from solidworks_mcp.adapters.solidworks import part_features, sketch_edits

# ---- pure helpers ------------------------------------------------------------------


def test_lids_request() -> None:
    assert fl.lids_request([[10, 0, 0], (10, 200, 0)], 3) == {
        "points": [[10.0, 0.0, 0.0], [10.0, 200.0, 0.0]],
        "thickness_mm": 3.0,
    }
    for args, message in (
        (([], 3), "face_points_mm must be one or more"),
        (("x", 3), "face_points_mm must be one or more"),
        (([[1, 2]], 3), "face_points_mm\\[0\\]"),
        (([[1, 2, 3]], 0), "thickness_mm must be from"),
        (([[1, 2, 3]], True), "thickness_mm must be from"),
        (([[1, 2, 3]], float("nan")), "thickness_mm must be from"),
    ):
        with pytest.raises(ValueError, match=message):
            fl.lids_request(*args)


def test_grew_outward() -> None:
    before = [-15, 0, -15, 15, 200, 15]
    assert fl.grew_outward(before, [-15, -3, -15, 15, 200, 15], (0, -1, 0))
    assert not fl.grew_outward(before, before, (0, -1, 0))
    assert fl.grew_outward(before, [-15, 0, -15, 15, 203, 15], (0, 1, 0))
    assert not fl.grew_outward(before, [-15, -3, -15, 15, 200, 15], (0, 1, 0))


# ---- fake COM ----------------------------------------------------------------------


class _Loop:
    def __init__(self, outer: bool) -> None:
        self.outer = outer

    def IsOuter(self) -> bool:  # noqa: N802
        return self.outer

    def GetEdges(self) -> tuple[Any, ...]:  # noqa: N802
        return (_Entity(), _Entity()) if self.outer else (_Entity(),)


class _Entity:
    def __init__(self) -> None:
        self.selected: list[bool] = []

    def Select4(self, append: bool, data: Any) -> bool:  # noqa: N802
        self.selected.append(append)
        return True


class _Face(_Entity):
    def __init__(
        self, normal: tuple[float, ...] = (0, -1, 0), openings: int = 1
    ) -> None:
        super().__init__()
        self.normal, self.openings = normal, openings

    def Normal(self) -> tuple[float, ...]:  # noqa: N802
        return self.normal

    def GetLoops(self) -> tuple[_Loop, ...]:  # noqa: N802
        return (_Loop(True),) + tuple(_Loop(False) for _ in range(self.openings))


class _Body:
    def __init__(self, box: list[float], volume_mm3: float) -> None:
        self.box, self.volume = box, volume_mm3

    def GetBodyBox(self) -> list[float]:  # noqa: N802
        return [v / 1000.0 for v in self.box]

    def GetMassProperties(self, density: float) -> list[float]:  # noqa: N802
        return [0, 0, 0, self.volume / 1e9]


class _Manager:
    def __init__(self, copies: bool = True) -> None:
        self.calls: list[str] = []
        self.copies = copies

    def InsertSketch(self, update: bool) -> None:  # noqa: N802
        self.calls.append("sketch")

    def SketchUseEdge3(self, chain: bool, inner: bool) -> bool:  # noqa: N802
        self.calls.append("use")
        return self.copies


class _Model:
    def __init__(self) -> None:
        self.bodies = [_Body([-15, 0, -15, 15, 200, 15], 125663.706)]
        self.SketchManager = _Manager()

    def GetBodies2(self, kind: int, visible: bool) -> list[_Body]:  # noqa: N802
        return self.bodies

    def ClearSelection2(self, everything: bool) -> bool:  # noqa: N802
        return True

    def GetType(self) -> int:  # noqa: N802
        return 1


class _Adapter(fl.SolidWorksFlowLidsMixin):
    def __init__(self, model: Any = "default") -> None:
        self.currentModel = _Model() if model == "default" else model
        self.extrude: Any = "lid"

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

    async def create_extrusion(self, params: Any) -> AdapterResult:
        model = self.currentModel
        t = params.depth
        if self.extrude == "lid":
            box = model.bodies[0].box
            box[1] -= t
            model.bodies[0].volume += math.pi * 15**2 * t
        elif self.extrude == "apart":
            model.bodies.append(_Body([-5, -t, -5, 5, 0, 5], math.pi * 25 * t))
        elif self.extrude == "fail":
            return AdapterResult(status=AdapterResultStatus.ERROR, error="no sketch")
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=SimpleNamespace(name="Boss-Extrude1"),
        )


@pytest.fixture
def faces(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    found: dict[str, Any] = {"face": _Face()}
    monkeypatch.setattr(
        part_features, "resolve_faces", lambda adapter, items: [found["face"]]
    )
    monkeypatch.setattr(sw_io._sw_type_info, "flagged", lambda obj, *names: obj)
    monkeypatch.setattr(sketch_edits, "_null", lambda: None)  # no pythoncom on Linux
    return found


@pytest.mark.asyncio
async def test_a_lid_closes_an_opening(faces: dict[str, Any]) -> None:
    adapter = _Adapter()
    made = await adapter.add_flow_lids([[10, 0, 0]], 3)

    assert made.data == {
        "thickness_mm": 3.0,
        "lids": [
            {
                "face_point_mm": [10.0, 0.0, 0.0],
                "feature": "Boss-Extrude1",
                "volume_added_mm3": round(math.pi * 15**2 * 3, 3),
            }
        ],
    }
    assert adapter.currentModel.SketchManager.calls == ["sketch", "use", "sketch"]
    assert faces["face"].selected == [False]


@pytest.mark.asyncio
async def test_lid_refusals(faces: dict[str, Any]) -> None:
    bad = await _Adapter().add_flow_lids([], 3)
    none = await _Adapter(model=None).add_flow_lids([[1, 2, 3]])
    drawing_model = _Model()
    drawing_model.GetType = lambda: 3  # type: ignore[method-assign]
    drawing = await _Adapter(drawing_model).add_flow_lids([[1, 2, 3]])
    faces["face"] = _Face(normal=(0, 0, 0))
    curved = await _Adapter().add_flow_lids([[1, 2, 3]])
    faces["face"] = _Face(openings=0)
    closed = await _Adapter().add_flow_lids([[1, 2, 3]])

    assert "face_points_mm must be" in bad.error
    assert none.error == "No active model"
    assert drawing.error == "add_flow_lids works on a part."
    assert "is not flat" in curved.error
    assert "has no opening to close" in closed.error


@pytest.mark.asyncio
async def test_lids_that_go_wrong(faces: dict[str, Any]) -> None:
    apart = _Adapter()
    apart.extrude = "apart"
    separate = await apart.add_flow_lids([[10, 0, 0]])
    flat = _Adapter()
    flat.extrude = "nothing"
    unchanged = await flat.add_flow_lids([[10, 0, 0]])
    failing = _Adapter()
    failing.extrude = "fail"
    failed = await failing.add_flow_lids([[10, 0, 0]])
    uncopied = _Adapter()
    uncopied.currentModel.SketchManager.copies = False
    not_copied = await uncopied.add_flow_lids([[10, 0, 0]])

    assert "it made a separate body" in separate.error
    assert separate.data["lids"][0]["volume_added_mm3"] > 0
    assert "did not grow the part outward" in unchanged.error
    assert failed.error == "no sketch"
    assert "did not copy the outline" in not_copied.error


@pytest.mark.asyncio
async def test_unreadable_bodies_stop_it(
    faces: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = {"n": 0}

    def summary(adapter: Any) -> Any:
        calls["n"] += 1
        if calls["n"] in (1, 3):
            raise RuntimeError("no bodies")
        return (1, 1.0, [0, 0, 0, 1, 1, 1])

    monkeypatch.setattr(fl, "body_summary", summary)
    first = await _Adapter().add_flow_lids([[10, 0, 0]])
    second = await _Adapter().add_flow_lids([[10, 0, 0]])

    assert "no bodies" in first.error and "no bodies" in second.error
