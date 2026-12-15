"""Component configurations (``component_configuration``), pure and over fake COM.

The fakes follow the 2026-12-14 probe (com-api-pitfalls #120): a component's
``GetModelDoc2`` lists its file's configurations, ``ReferencedConfiguration``
reads and switches the one it shows, and an unknown name is quietly ignored.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import component_configuration as cc
from solidworks_mcp.adapters.solidworks import component_transform as ct
from solidworks_mcp.adapters.solidworks import io


def test_requests_and_picking() -> None:
    assert cc.configuration_request(None) is None
    assert cc.configuration_request(" Long ") == "Long"
    for bad in ("  ", 3):
        with pytest.raises(ValueError, match="configuration must name one"):
            cc.configuration_request(bad)
    assert cc.pick_configuration(["Default", "Long"], "long", "block") == "Long"
    with pytest.raises(
        ValueError, match="block has no configuration named 'X'; it has: Default."
    ):
        cc.pick_configuration(["Default"], "X", "block")
    with pytest.raises(ValueError, match="it has: none"):
        cc.pick_configuration([], "X", "block")


class _Doc:
    def __init__(self, names: Any) -> None:
        self.names = names

    def GetConfigurationNames(self) -> Any:  # noqa: N802
        return self.names


class _Comp:
    def __init__(self, doc: Any, shows: str = "Default", obeys: bool = True) -> None:
        self.doc, self._shows, self.obeys = doc, shows, obeys

    def GetModelDoc2(self) -> Any:  # noqa: N802
        return self.doc

    @property
    def ReferencedConfiguration(self) -> str:  # noqa: N802
        return self._shows

    @ReferencedConfiguration.setter
    def ReferencedConfiguration(self, value: str) -> None:  # noqa: N802
        if self.obeys:
            self._shows = value


class _Asm:
    def __init__(self) -> None:
        self.rebuilds = 0
        doc = _Doc(("Default", "Long"))
        self.pairs: list[tuple[str, Any]] = [
            ("block-1", _Comp(doc)),
            ("stubborn-1", _Comp(doc, obeys=False)),
            ("light-1", _Comp(None)),
        ]

    def EditRebuild3(self) -> bool:  # noqa: N802
        self.rebuilds += 1
        return True


class _Mixin(
    cc.SolidWorksComponentConfigurationMixin, ct.SolidWorksComponentTransformMixin
):
    def __init__(self) -> None:
        self.currentModel: Any = _Asm()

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
def assembly(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 2)
    monkeypatch.setattr(io, "_component_pairs", lambda adapter, asm: asm.pairs)
    return _Mixin()


@pytest.mark.asyncio
async def test_switch_a_component(assembly: _Mixin) -> None:
    switched = await assembly.set_component_configuration("BLOCK-1", "long")

    assert switched.data == {
        "component": "block-1",
        "configuration": "Long",
        "previous": "Default",
        "configurations": ["Default", "Long"],
    }
    assert assembly.currentModel.rebuilds == 1


@pytest.mark.asyncio
async def test_refusals(assembly: _Mixin, monkeypatch: pytest.MonkeyPatch) -> None:
    blank = await assembly.set_component_configuration(" ", "Long")
    no_config = await assembly.set_component_configuration("block-1", None)  # type: ignore[arg-type]
    bad_config = await assembly.set_component_configuration("block-1", " ")
    unknown = await assembly.set_component_configuration("block-1", "Short")
    stubborn = await assembly.set_component_configuration("stubborn-1", "Long")
    light = await assembly.set_component_configuration("light-1", "Long")
    ghost = await assembly.set_component_configuration("ghost-1", "Long")
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)
    part = await assembly.set_component_configuration("block-1", "Long")

    assert blank.error == "component is required."
    assert no_config.error == "configuration is required."
    assert "configuration must name one" in (bad_config.error or "")
    assert unknown.error == (
        "block-1 has no configuration named 'Short'; it has: Default, Long."
    )
    assert stubborn.error == (
        "SOLIDWORKS did not switch stubborn-1 to 'Long': it shows 'Default'."
    )
    assert "light-1's file is not loaded" in (light.error or "")
    assert "No component named 'ghost-1'" in (ghost.error or "")
    assert "needs an active assembly" in (part.error or "")


def test_shown_and_doc_configurations() -> None:
    adapter = _Mixin()
    assert cc.shown(adapter, _Comp(None, shows="")) is None
    assert cc.doc_configurations(adapter, _Doc(None)) == []
