"""Display states (``display_states``), pure and over fake COM.

The fakes follow the 2026-12-06 probe (com-api-pitfalls #97):
``GetDisplayStates`` lists the active one first; ``CreateDisplayState``
adds one and makes it active; ``RenameDisplayState`` and
``ApplyDisplayState`` return True.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import display_states as ds
from solidworks_mcp.adapters.solidworks import io

FIRST = "<Default>_Display State 1"

# ---- pure helpers ------------------------------------------------------------------


def test_names_and_listing() -> None:
    assert ds.state_name(" Blue ") == "Blue"
    for bad in ("", "  ", None, 3):
        with pytest.raises(ValueError, match="new_name must be a display state name"):
            ds.state_name(bad, "new_name")
    assert ds.match_state("blue", ["Blue"]) == "Blue"
    assert ds.match_state("Blue", ["Blue"]) == "Blue"
    assert ds.match_state("Red", ["Blue"]) is None
    assert "the configuration has: none" in ds.unknown_state("X", [])
    assert ds.listing("Default", None) == {
        "configuration": "Default",
        "display_states": [],
        "active": None,
    }
    assert ds.listing("Default", "A")["display_states"] == ["A"]
    assert ds.listing("Default", ("B", "A"))["active"] == "B"


# ---- fake COM ----------------------------------------------------------------------


class _Config:
    Name = "Default"

    def __init__(self) -> None:
        self.states = [FIRST]
        self.inert = False  # every call returns True and does nothing

    def GetDisplayStates(self) -> tuple[str, ...]:  # noqa: N802
        return tuple(self.states)

    def CreateDisplayState(self, name: str) -> bool:  # noqa: N802
        if not self.inert:
            self.states.insert(0, name)
        return True

    def RenameDisplayState(self, old: str, new: str) -> bool:  # noqa: N802
        if not self.inert:
            self.states[self.states.index(old)] = new
        return True

    def ApplyDisplayState(self, name: str) -> bool:  # noqa: N802
        if not self.inert:
            self.states.remove(name)
            self.states.insert(0, name)
        return True


class _Doc:
    def __init__(self) -> None:
        self.config = _Config()

    def GetActiveConfiguration(self) -> _Config:  # noqa: N802
        return self.config


class _Mixin(ds.SolidWorksDisplayStatesMixin):
    def __init__(self) -> None:
        self.currentModel = _Doc()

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
def part(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)
    return _Mixin()


@pytest.mark.asyncio
async def test_add_rename_apply_and_list(part: _Mixin) -> None:
    added = await part.add_display_state("Painted")
    renamed = await part.rename_display_state("painted", "Blue")
    same = await part.rename_display_state("Blue", "BLUE")  # a case change
    applied = await part.apply_display_state(FIRST)
    listed = await part.list_display_states()

    assert added.data == {
        "name": "Painted",
        "configuration": "Default",
        "display_states": ["Painted", FIRST],
        "active": "Painted",
    }
    assert renamed.data["previous_name"] == "Painted"
    assert renamed.data["display_states"] == ["Blue", FIRST]
    assert same.data["name"] == "BLUE"
    assert applied.data["previous"] == "BLUE" and applied.data["active"] == FIRST
    assert listed.data["display_states"] == [FIRST, "BLUE"]


@pytest.mark.asyncio
async def test_refusals(part: _Mixin) -> None:
    config = part.currentModel.config
    await part.add_display_state("Blue")

    blank = await part.add_display_state(" ")
    blank_new = await part.rename_display_state("Blue", "")
    blank_apply = await part.apply_display_state("")
    exists = await part.add_display_state("blue")
    unknown = await part.rename_display_state("Red", "Green")
    taken = await part.rename_display_state("Blue", FIRST)
    not_there = await part.apply_display_state("Red")
    config.inert = True
    not_added = await part.add_display_state("Red")
    not_renamed = await part.rename_display_state("Blue", "Green")
    not_applied = await part.apply_display_state(FIRST)

    assert "name must be a display state name" in (blank.error or "")
    assert "new_name must be a display state name" in (blank_new.error or "")
    assert "name must be a display state name" in (blank_apply.error or "")
    assert "Display state 'blue' already exists" in (exists.error or "")
    assert "No display state named 'Red'" in (unknown.error or "")
    assert f"Display state '{FIRST}' already exists" in (taken.error or "")
    assert "No display state named 'Red'" in (not_there.error or "")
    assert "did not add display state 'Red'" in (not_added.error or "")
    assert "did not rename display state 'Blue' to 'Green'" in (not_renamed.error or "")
    assert f"did not apply display state '{FIRST}' (active: 'Blue')" in (
        not_applied.error or ""
    )


@pytest.mark.asyncio
async def test_needs_a_part_or_assembly(
    part: _Mixin, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 3)
    drawing = await part.list_display_states()
    part.currentModel = None
    none = await part.add_display_state("Blue")

    assert drawing.error == (
        "list_display_states: display states belong to parts and assemblies."
    )
    assert none.error == "No active model"
