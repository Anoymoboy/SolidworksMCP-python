"""insert_component with a configuration (the io adapter path)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from solidworks_mcp.adapters.solidworks import io as _io
from tests.solidworks_mcp.adapters.solidworks.test_io import _build_adapter


def _assembly(monkeypatch, shows: str | None):  # noqa: ANN001, ANN202
    adapter = _build_adapter(monkeypatch)
    adapter.currentModel = MagicMock()
    adapter.currentModel.GetType.return_value = 2
    adapter.swApp = MagicMock()
    adapter.swApp.OpenDoc6.return_value.GetConfigurationNames.return_value = (
        "Default",
        "Long",
    )
    monkeypatch.setattr(_io._sw_type_info, "flagged", lambda obj, *names: obj)
    snapshots = iter([["base-1"], ["base-1", "block-1"]])
    monkeypatch.setattr(_io, "_component_names", lambda _a, _asm: next(snapshots))
    monkeypatch.setattr(_io, "_place_inserted", lambda *a: None)
    pairs = [("block-1", SimpleNamespace(ReferencedConfiguration=shows))]
    if shows is None:
        pairs = []
    monkeypatch.setattr(_io, "_component_pairs", lambda _a, _asm: pairs)
    return adapter


@pytest.mark.asyncio
async def test_insert_a_configuration(monkeypatch) -> None:  # noqa: ANN001
    adapter = _assembly(monkeypatch, "Long")

    result = await adapter.insert_component(__file__, configuration="long")

    assert result.is_success, result.error
    assert result.data["configuration"] == "Long"
    adapter.currentModel.AddComponent4.assert_called_once_with(
        _io.os.path.abspath(__file__), "Long", 0.0, 0.0, 0.0
    )


@pytest.mark.asyncio
async def test_insert_without_one_reads_what_it_shows(monkeypatch) -> None:  # noqa: ANN001
    unread = await _assembly(monkeypatch, None).insert_component(__file__)

    assert unread.is_success and unread.data["configuration"] is None


@pytest.mark.asyncio
async def test_insert_refusals(monkeypatch) -> None:  # noqa: ANN001
    blank = await _assembly(monkeypatch, "Long").insert_component(
        __file__, configuration=" "
    )
    unknown = await _assembly(monkeypatch, "Long").insert_component(
        __file__, configuration="Short"
    )
    ignored = await _assembly(monkeypatch, "Default").insert_component(
        __file__, configuration="Long"
    )

    assert "configuration must name one" in (blank.error or "")
    assert "has no configuration named 'Short'; it has: Default, Long" in (
        unknown.error or ""
    )
    assert "block-1 was inserted showing 'Default', not 'Long'" in (ignored.error or "")
