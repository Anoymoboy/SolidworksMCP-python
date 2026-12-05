"""Patterns and mirrors of cuts: the volume falls, and that is a success.

``pattern_circular`` and ``mirror_feature`` measure the volume before and
after because SOLIDWORKS returns a feature even when it built nothing. A
pattern or mirror of a cut removes material, so the check accepts a change
either way and reports which (``change``).
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks.features import _volume_changed
from tests.solidworks_mcp.adapters.solidworks.test_features import _build_adapter


def _volumes(*values: float) -> AsyncMock:
    return AsyncMock(
        side_effect=[
            AdapterResult(
                status=AdapterResultStatus.SUCCESS, data=SimpleNamespace(volume=v)
            )
            for v in values
        ]
    )


def test_volume_changed_either_way() -> None:
    assert _volume_changed(100.0, 90.0, 1e-3)
    assert _volume_changed(100.0, 110.0, 1e-3)
    assert not _volume_changed(100.0, 100.05, 1e-3)
    assert not _volume_changed(100.0, 99.95, 1e-3)


@pytest.mark.asyncio
async def test_a_pattern_of_a_cut_removes_material(monkeypatch) -> None:  # noqa: ANN001
    adapter = _build_adapter(monkeypatch)
    adapter.currentModel = MagicMock()
    adapter.get_mass_properties = _volumes(36000.0, 34869.0)
    with patch(
        "solidworks_mcp.adapters.solidworks.features._pattern_circular_impl",
        return_value=AdapterResult(
            status=AdapterResultStatus.SUCCESS, data={"name": "CirPattern1"}
        ),
    ):
        result = await adapter.pattern_circular(["Cut-Extrude1"], "Axis1", 4)

    assert result.is_success, result.error
    assert result.data["change"] == "removed"
    assert result.data["volume_after"] == 34869.0


@pytest.mark.asyncio
async def test_a_mirror_of_a_cut_removes_material(monkeypatch) -> None:  # noqa: ANN001
    adapter = _build_adapter(monkeypatch)
    adapter.currentModel = MagicMock()
    adapter.get_mass_properties = _volumes(35717.3, 35434.5)
    with patch(
        "solidworks_mcp.adapters.solidworks.features._mirror_feature_impl",
        return_value=AdapterResult(
            status=AdapterResultStatus.SUCCESS, data={"name": "Mirror1"}
        ),
    ):
        result = await adapter.mirror_feature(
            ["Cut-Extrude1"], "Right Plane", mirror_bodies=False
        )

    assert result.is_success, result.error
    assert result.data["change"] == "removed"


@pytest.mark.asyncio
async def test_a_pattern_of_a_boss_adds_material(monkeypatch) -> None:  # noqa: ANN001
    adapter = _build_adapter(monkeypatch)
    adapter.currentModel = MagicMock()
    adapter.get_mass_properties = _volumes(100.0, 300.0)
    with patch(
        "solidworks_mcp.adapters.solidworks.features._pattern_circular_impl",
        return_value=AdapterResult(
            status=AdapterResultStatus.SUCCESS, data={"name": "CirPattern1"}
        ),
    ):
        result = await adapter.pattern_circular(["Boss-Extrude2"], "Axis1", 3)

    assert result.data["change"] == "added"
