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
from solidworks_mcp.adapters.solidworks import features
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
    assert _volume_changed(100.0, 90.0)
    assert _volume_changed(100.0, 110.0)
    assert not _volume_changed(100.0, 100.0005)
    assert not _volume_changed(100.0, 99.9995)


def test_a_small_feature_on_a_large_part_is_a_change() -> None:
    """An 8 mm hole through a 300 x 300 x 15 plate is 0.06 % of its volume."""
    assert _volume_changed(1_350_000.0, 1_349_246.0)
    # Rounding on a part of a cubic metre is not one.
    assert not _volume_changed(1e9, 1e9 + 0.5)


_PATTERN_AND_MIRROR = pytest.mark.parametrize(
    ("method", "impl", "args"),
    [
        ("pattern_circular", "_pattern_circular_impl", (["Cut1"], "Axis1", 2)),
        ("mirror_feature", "_mirror_feature_impl", (["Cut1"], "Right Plane")),
    ],
)


@pytest.mark.asyncio
@_PATTERN_AND_MIRROR
async def test_one_more_small_hole_is_a_success(
    monkeypatch, method, impl, args
) -> None:
    adapter = _build_adapter(monkeypatch)
    adapter.currentModel = MagicMock()
    adapter.get_mass_properties = _volumes(1_349_246.0, 1_348_492.0)
    monkeypatch.setattr(
        features,
        impl,
        lambda *_a: AdapterResult(
            status=AdapterResultStatus.SUCCESS, data={"name": "New1"}
        ),
    )

    result = await getattr(adapter, method)(*args)

    assert result.is_success, result.error
    assert result.data["change"] == "removed"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "removed", "sentence"),
    [
        ("New1", True, "The empty feature 'New1' was removed."),
        ("New1", False, "The empty feature 'New1' is still in the tree"),
        (None, True, "The empty feature is still in the tree"),
    ],
)
@_PATTERN_AND_MIRROR
async def test_a_feature_that_changed_nothing_is_taken_out(
    monkeypatch, method, impl, args, name, removed, sentence
) -> None:
    """Left behind, it would be doubled by the next try."""
    adapter = _build_adapter(monkeypatch)
    adapter.currentModel = MagicMock()
    adapter.get_mass_properties = _volumes(1000.0, 1000.0)
    deleted: list[str] = []

    def _delete(_adapter: object, feature: str) -> AdapterResult:
        deleted.append(feature)
        status = AdapterResultStatus.SUCCESS if removed else AdapterResultStatus.ERROR
        return AdapterResult(status=status)

    monkeypatch.setattr(features, "_delete_feature_impl", _delete)
    monkeypatch.setattr(
        features,
        impl,
        lambda *_a: AdapterResult(
            status=AdapterResultStatus.SUCCESS, data={"name": name}
        ),
    )

    result = await getattr(adapter, method)(*args)

    assert result.is_error
    assert sentence in (result.error or "")
    assert deleted == ([name] if name else [])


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
