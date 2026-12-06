"""The 3-point arc (``sketch_arcs``), pure and over fake COM.

The fakes follow the 2026-12-06 probe (com-api-pitfalls #82):
``Create3PointArc`` returns an arc whose length is read back and compared
with the hand value.
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import io
from solidworks_mcp.adapters.solidworks import sketch_arcs as sa
from solidworks_mcp.adapters.solidworks import sketch_edits as se
from solidworks_mcp.adapters.solidworks.sketch_edits import SolidWorksSketchEditsMixin


def test_arc_through() -> None:
    half = sa.arc_through([-20, 0], [20, 0], [0, 20])
    assert half["center_mm"] == [0.0, 0.0] and half["radius_mm"] == 20.0
    assert half["length_mm"] == pytest.approx(20 * math.pi)
    big = sa.arc_through([-20, 0], [20, 0], [0, -20])
    assert big["length_mm"] == pytest.approx(20 * math.pi)
    quarter = sa.arc_through([20, 0], [0, 20], [20 * math.cos(0.5), 20 * math.sin(0.5)])
    assert quarter["length_mm"] == pytest.approx(10 * math.pi)
    long_way = sa.arc_through([20, 0], [0, 20], [-20, 0])
    assert long_way["length_mm"] == pytest.approx(30 * math.pi)
    for bad in (([0, 0], [10, 0], [20, 0]), ([0, 0], [0, 0], [0, 0])):
        with pytest.raises(ValueError, match="not on one line"):
            sa.arc_through(*bad)
    with pytest.raises(ValueError, match="end_mm must be a sketch point"):
        sa.arc_through([0, 0], [1], [2, 2])


class _Manager:
    def __init__(self) -> None:
        self.refuse = False
        self.length: float | None = None
        self.calls: list[Any] = []

    def Create3PointArc(self, *args: float) -> Any:  # noqa: N802
        self.calls.append(tuple(round(a * 1000, 3) for a in args))
        return None if self.refuse else object()


class _Mixin(sa.SolidWorksSketchArcsMixin, SolidWorksSketchEditsMixin):
    def __init__(self) -> None:
        self.currentModel: Any = object()
        self.currentSketchManager: Any = _Manager()
        self.registered: list[str] = []

    def _register_sketch_entity(self, prefix: str, entity: Any) -> str:
        self.registered.append(prefix)
        return f"{prefix}_{len(self.registered)}"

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
def sketch(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    made = _Mixin()

    def describe(adapter: Any, raw: Any) -> dict[str, Any]:
        length = made.currentSketchManager.length
        return {"length_mm": 62.8319 if length is None else length}

    monkeypatch.setattr(se, "describe", describe)
    return made


@pytest.mark.asyncio
async def test_a_half_circle(sketch: _Mixin) -> None:
    made = await sketch.add_arc_3_point([-20, 0], [20, 0], [0, 20])

    assert made.data["id"] == "Arc_1" and made.data["radius_mm"] == 20.0
    assert sketch.currentSketchManager.calls == [
        (-20.0, 0.0, 0.0, 20.0, 0.0, 0.0, 0.0, 20.0, 0.0)
    ]


@pytest.mark.asyncio
async def test_refusals(sketch: _Mixin) -> None:
    manager = sketch.currentSketchManager

    line = await sketch.add_arc_3_point([0, 0], [10, 0], [20, 0])
    manager.refuse = True
    refused = await sketch.add_arc_3_point([-20, 0], [20, 0], [0, 20])
    manager.refuse, manager.length = False, 10.0
    wrong = await sketch.add_arc_3_point([-20, 0], [20, 0], [0, 20])
    sketch.currentSketchManager = None
    closed = await sketch.add_arc_3_point([-20, 0], [20, 0], [0, 20])

    assert "not on one line" in (line.error or "")
    assert "did not add the arc" in (refused.error or "")
    assert "added an arc 10.0 mm long" in (wrong.error or "")
    assert "No active sketch" in (closed.error or "")
