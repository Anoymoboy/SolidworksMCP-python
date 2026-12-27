"""ClosestDistance out parameters, sampled motion and recovery."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter
from solidworks_mcp.adapters.solidworks import io
from solidworks_mcp.adapters.solidworks.mates import SolidWorksMatesMixin

pytestmark = pytest.mark.asyncio


def ok(**data: Any) -> AdapterResult:
    return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)


async def test_closest_distance(monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = SolidWorksMatesMixin()
    adapter.currentModel = SimpleNamespace()
    monkeypatch.setattr(io, "_doc_type", lambda _: 2)
    monkeypatch.setattr(io, "_byref_variant", SimpleNamespace)
    adapter._component_named = lambda name: (name, name)
    adapter._handle_com_operation = lambda name, fn: ok(**fn())
    adapter.check_interference = AsyncMock(
        return_value=ok(interference_count=0, interferences=[])
    )

    def closest(a: str, b: str, p: Any, q: Any) -> float:
        assert a == "a"
        p.value = [0, 0, 0.01]
        q.value = [0, 0, 0.04] if b == "b" else [0, 0, 0.05]
        return q.value[2] - p.value[2]

    adapter.currentModel.ClosestDistance = closest
    gap = (await adapter.measure_clearance("a", ["c", "b"])).data
    assert gap["clearance_mm"] == pytest.approx(30)
    assert gap["components"] == ["a", "b"]
    assert gap["point_a_mm"] == [0, 0, 10]
    assert gap["point_b_mm"] == [0, 0, 40]
    adapter.currentModel.ClosestDistance = lambda *_: -1
    with pytest.raises(RuntimeError, match="Clearance unavailable"):
        await adapter.measure_clearance("a", "b")
    adapter.currentModel.ClosestDistance = lambda *_: 0.1
    monkeypatch.setattr(io, "_byref_variant", lambda: SimpleNamespace(value=None))
    with pytest.raises(RuntimeError, match="Missing closest"):
        await adapter.measure_clearance("a", "b")
    adapter.check_interference.return_value = ok(
        interference_count=1, interferences=[{"components": ["a", "b"]}]
    )
    overlap = (await adapter.measure_clearance("a", "b")).data
    assert (
        overlap["touching_or_overlapping"] and "check_interference" in overlap["hint"]
    )
    adapter.check_interference.return_value = ok(interference_count=1, interferences=[])
    assert "Incomplete" in (await adapter.measure_clearance("a", "b")).error
    assert "distinct" in (await adapter.measure_clearance("a", "A")).error
    assert "steps" in (await adapter.sweep_mate("Distance1", 1, 2, 101)).error


async def blocks(kind: str = "distance") -> tuple[Any, str, str, str]:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_assembly()
    for z in [0, 50, 120]:
        await adapter.insert_component("block.sldprt", 0, 0, z)
    a, b, c = (await adapter.list_components()).data
    await adapter.add_mate(a, b, mate_type=kind, distance=30, angle=90)
    return adapter, a, b, c


async def test_sweep_and_restore() -> None:
    adapter, a, b, c = await blocks()
    gap = (await adapter.measure_clearance(a, [c, b])).data
    assert gap["clearance_mm"] == 30 and gap["components"] == [a, b]
    result = await adapter.sweep_mate("distance1", 30, -10, 5, [a, b], [(a, b)])
    assert result.is_success, result.error
    data = result.data
    assert [s["clearances"][0]["clearance_mm"] for s in data["steps"]] == [
        30,
        20,
        10,
        0,
        0,
    ]
    assert data["first_collision"] == 0 and data["worst"]["step"] == 4
    assert data["steps"][-1]["pairs"] == [[a, b]]
    assert data["restored"] and data["restored_value"] == 30
    assert data["contact_counted"] is True
    # Parts that slide on each other touch all the time: with contact left
    # out, the touching pose (0) is no collision and the overlap (-10) is one.
    sliding = (
        await adapter.sweep_mate(
            "Distance1", 30, -10, 5, [a, b], [(a, b)], count_contact=False
        )
    ).data
    assert [s["interference_count"] for s in sliding["steps"]] == [0, 0, 0, 0, 1]
    assert sliding["first_collision"] == -10 and sliding["contact_counted"] is False
    assert sliding["steps"][3]["clearances"][0]["touching_or_overlapping"] is True
    assert (await adapter.measure_clearance(a, b)).data == gap
    filtered = (await adapter.sweep_mate("Distance1", 10, 0, 2, [a, c], [(a, b)])).data
    assert filtered["first_collision"] is None
    adapter._mates.append({"components": ["missing", b]})
    assert (await adapter.measure_clearance(a, c)).data["clearance_mm"] == 100


async def test_angle_and_invalid_requests() -> None:
    adapter, a, b, c = await blocks("angle")
    data = (await adapter.sweep_mate("Angle1", 90, 5, 3)).data
    assert data["unit"] == "deg" and data["restored_value"] == 90
    assert data["first_collision"] == 47.5 and data["worst"] is None
    for args in [
        ("Angle1", 0, 90, 2),
        ("Angle1", 10, 90, 1),
        ("missing", 10, 90, 2),
        ("Angle1", 10, 90, 2, [a]),
        ("Angle1", 10, 90, 2, None, [(a, a)]),
    ]:
        assert not (await adapter.sweep_mate(*args)).is_success
    assert not (await adapter.measure_clearance(a, [])).is_success
    assert not (await adapter.measure_clearance(c, "missing")).is_success
    await adapter.add_mate(a, b, mate_type="coincident")
    assert not (await adapter.sweep_mate("Coincident1", 1, 2, 2)).is_success
    await adapter.create_part()
    assert not (await adapter.measure_clearance(a, b)).is_success


async def test_restore_even_after_failed_inspection() -> None:
    adapter, a, b, _ = await blocks()
    adapter.check_interference = AsyncMock(
        return_value=AdapterResult(
            status=AdapterResultStatus.ERROR, error="lost inspection"
        )
    )
    result = await adapter.sweep_mate("Distance1", -5, 5, 2)
    assert "lost inspection" in result.error
    assert (await adapter.measure_clearance(a, b)).data["clearance_mm"] == 30
    adapter.edit_mate = AsyncMock(return_value=ok(mate={"flipped": False}))
    result = await adapter.sweep_mate("Distance1", 10, 20, 2)
    assert "read back" in result.error
    adapter.edit_mate = AsyncMock(
        return_value=AdapterResult(status=AdapterResultStatus.ERROR, error="stuck")
    )
    assert (
        "restoration failed" in (await adapter.sweep_mate("Distance1", 10, 20, 2)).error
    )
    assert not (await adapter.sweep_mate("Distance1", 0, 1, False)).is_success


async def test_a_clash_inside_a_sub_assembly_counts_for_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SOLIDWORKS names the part inside: Arm-1/Pin-1, never Arm-1."""
    adapter, a, b, c = await blocks()

    async def sweep(pair: list[str]) -> dict[str, Any]:
        adapter.check_interference = AsyncMock(
            return_value=ok(interference_count=1, interferences=[{"components": pair}])
        )
        return (await adapter.sweep_mate("Distance1", 30, 20, 2, [a, b])).data

    clash = await sweep([f"{a}/pin-1", b])
    other = await sweep([f"{c}/pin-1", b])

    assert clash["first_collision"] == 30
    assert clash["steps"][0]["pairs"] == [[f"{a}/pin-1", b]]
    assert other["first_collision"] is None

    measured = SolidWorksMatesMixin()
    measured.currentModel = SimpleNamespace(ClosestDistance=lambda *_: 0.03)
    monkeypatch.setattr(io, "_doc_type", lambda _: 2)
    measured._component_named = lambda name: (name, name)
    measured._handle_com_operation = lambda name, fn: ok(**fn())
    measured.check_interference = AsyncMock(
        return_value=ok(
            interference_count=1, interferences=[{"components": ["Arm-1/Pin-1", "B-1"]}]
        )
    )
    gap = (await measured.measure_clearance("Arm-1", "B-1")).data
    assert gap["clearance_mm"] == 0.0 and gap["touching_or_overlapping"]


async def test_mock_interference_refuses_an_unknown_name() -> None:
    adapter, a, *_ = await blocks()

    for options in ({}, {"coincident": True}):
        unknown = await adapter.check_interference({**options, "components": ["Arm"]})
        known = await adapter.check_interference({**options, "components": [a.upper()]})
        assert f"No component named 'Arm'; the assembly has: {a}" in unknown.error
        assert known.data["scope"] == [a]
