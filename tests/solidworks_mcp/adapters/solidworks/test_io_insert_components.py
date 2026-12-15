"""Batch insertion over a fake assembly that exposes transforms in metres."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from solidworks_mcp.adapters.solidworks import component_patterns, io, simulation
from tests.solidworks_mcp.adapters.solidworks.test_io import _IOHarness

_ITEM = {"file_path": __file__, "x_mm": 25, "y_mm": -6, "z_mm": 42}


@pytest.fixture
def batch(monkeypatch: pytest.MonkeyPatch) -> _IOHarness:
    model = MagicMock()
    adapter = _IOHarness(model)
    adapter.swApp = MagicMock()
    adapter.swApp.OpenDoc6.return_value.GetConfigurationNames.return_value = ["Long"]
    adapter.swApp.GetMathUtility.return_value.CreateTransform.side_effect = (
        lambda data: SimpleNamespace(ArrayData=data)
    )
    monkeypatch.setattr(io, "_doc_type", lambda a: 2)
    monkeypatch.setattr(io, "_as_com", lambda a, obj, n: obj)
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, *n: obj)
    monkeypatch.setattr(component_patterns, "_null", lambda: None)
    monkeypatch.setattr(simulation, "_variant", lambda kind, value: value)
    components = []
    model.GetComponents.return_value = components
    model.EditRebuild3.return_value = True
    model.selection_ok = True

    def insert(*args: object) -> MagicMock:
        comp = MagicMock()
        comp.Name2 = f"block-{len(components) + 1}"
        comp.ReferencedConfiguration = "Long"
        comp.IsFixed.return_value = not components
        comp.Select4.return_value = model.selection_ok
        components.append(comp)
        return comp

    model.AddComponent4.side_effect = insert
    model.FixComponent.side_effect = lambda: setattr(
        components[-1].IsFixed, "return_value", True
    )
    model.UnfixComponent.side_effect = lambda: setattr(
        components[-1].IsFixed, "return_value", False
    )
    return adapter


@pytest.mark.asyncio
async def test_single_rebuild_and_readback(batch: _IOHarness) -> None:
    model = batch.currentModel

    def rebuild() -> bool:
        model.GetComponents.return_value[1].Transform2.ArrayData[9] = 0.044
        return True

    model.EditRebuild3.side_effect = rebuild
    result = await batch.insert_components(
        [{**_ITEM, "fixed": False}, {**_ITEM, "configuration": "long", "fixed": True}]
    )
    assert result.is_success, result.error
    assert result.data["count"] == 2
    assert [r["position_mm"] for r in result.data["inserted"]] == [
        [25, -6, 42],
        [44, -6, 42],
    ]
    model.EditRebuild3.assert_called_once()
    model.FixComponent.assert_called_once()
    model.UnfixComponent.assert_called_once()


@pytest.mark.asyncio
async def test_stop_on_missing_file(batch: _IOHarness) -> None:
    result = await batch.insert_components(
        [_ITEM, {**_ITEM, "file_path": "missing.SLDPRT"}, _ITEM]
    )
    assert not result.is_success and "kept: block-1" in result.error
    assert result.data["failed_item"] == 2
    assert result.data["inserted"][0]["position_mm"] == [25, -6, 42]
    batch.currentModel.EditRebuild3.assert_called_once()
    batch.currentModel.AddComponent4.assert_called_once()


@pytest.mark.asyncio
async def test_guard(batch: _IOHarness, monkeypatch: pytest.MonkeyPatch) -> None:
    assert not (await batch.insert_components([])).is_success
    monkeypatch.setattr(io, "_doc_type", lambda a: 1)
    assert "active assembly" in (await batch.insert_components([_ITEM])).error


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        ("select", "Failed to select"),
        ("state", "Could not set fixed"),
        ("config", "did not show"),
        ("rebuild", "rebuild failed"),
        ("transform", "Cannot read placement"),
    ],
)
async def test_failure_keeps_inserted_name(
    batch: _IOHarness, failure: str, reason: str
) -> None:
    model = batch.currentModel
    model.selection_ok = failure != "select"
    model.EditRebuild3.return_value = failure != "rebuild"
    if failure == "state":
        model.UnfixComponent.side_effect = None
    if failure == "config":
        batch.swApp.OpenDoc6.return_value.GetConfigurationNames.return_value = ["Other"]
    if failure == "transform":
        batch.swApp.GetMathUtility.return_value.CreateTransform.side_effect = (
            lambda data: object()
        )
    result = await batch.insert_components(
        [
            {
                **_ITEM,
                "configuration": "Other" if failure == "config" else "Long",
                "fixed": False,
            },
            _ITEM,
        ]
    )
    assert not result.is_success and reason in result.error, result
    assert result.data["inserted"][0]["name"] == "block-1"
    model.EditRebuild3.assert_called_once()
