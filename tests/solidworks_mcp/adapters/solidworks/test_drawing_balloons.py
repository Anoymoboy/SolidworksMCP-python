"""Auto balloons (``drawing_balloons``), pure and over fake COM.

The fakes follow the 2026-12-05 probe (com-api-pitfalls #62): with the view
active and selected, ``AutoBalloon5`` adds one note per component whose
``IsBomBalloon()`` is true and whose text is the item number.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import drawing_balloons as db
from solidworks_mcp.adapters.solidworks import drawing_views as dv
from solidworks_mcp.adapters.solidworks import io

# ---- pure helpers ------------------------------------------------------------------


def test_layouts() -> None:
    assert db.layout_code(" Circular ") == 2
    assert [db.layout_code(w) for w in db.LAYOUTS] == [1, 2, 3, 4, 5, 6]
    for bad in ("round", "", None):
        with pytest.raises(ValueError, match="layout must be one of: square, circular"):
            db.layout_code(bad)


def test_new_items_is_a_multiset_difference() -> None:
    assert db.new_items([], ["1", "2"]) == ["1", "2"]
    assert db.new_items(["1"], ["1", "1", "2"]) == ["1", "2"]
    assert db.new_items(["1", "2"], ["2", "1"]) == []
    assert "added no balloons to view 'V1'" in db.none_added("V1")


# ---- fake COM ----------------------------------------------------------------------


class _Note:
    def __init__(self, text: str, balloon: bool, after: _Note | None) -> None:
        self.text, self.balloon, self.after = text, balloon, after

    def IsBomBalloon(self) -> bool:  # noqa: N802
        return self.balloon

    def GetText(self) -> str:  # noqa: N802
        return self.text

    def GetNext(self) -> Any:  # noqa: N802
        return self.after


class _View:
    def __init__(self) -> None:
        self.Name = "Drawing View1"
        self.Type = 7
        self.notes: list[tuple[str, bool]] = [("A note", False)]

    def GetName2(self) -> str:  # noqa: N802
        return self.Name

    def GetFirstNote(self) -> Any:  # noqa: N802
        chain = None
        for text, balloon in reversed(self.notes):
            chain = _Note(text, balloon, chain)
        return chain


class _Options:
    def __init__(self) -> None:
        self.Layout = 0
        self.IgnoreMultiple = None


class _Ext:
    def __init__(self, doc: _Drawing) -> None:
        self.doc = doc

    def SelectByID2(self, name: str, kind: str, *rest: Any) -> bool:  # noqa: N802
        self.doc.calls.append(("select", name, kind))
        return True


class _Drawing:
    def __init__(self) -> None:
        self.view = _View()
        self.calls: list[Any] = []
        self.components = 2
        self.no_options = False
        self.Extension = _Ext(self)

    def ActivateView(self, name: str) -> bool:  # noqa: N802
        self.calls.append(("activate", name))
        return True

    def CreateAutoBalloonOptions(self) -> Any:  # noqa: N802
        return None if self.no_options else _Options()

    def AutoBalloon5(self, options: _Options) -> Any:  # noqa: N802
        self.calls.append(("balloon", options.Layout, options.IgnoreMultiple))
        have = {t for t, b in self.view.notes if b}
        for i in range(self.components):
            if str(i + 1) not in have:
                self.view.notes.append((str(i + 1), True))
        return ()

    def ClearSelection2(self, all_: bool) -> None:  # noqa: N802
        self.calls.append("clear")


class _Mixin(db.SolidWorksDrawingBalloonsMixin):
    def __init__(self) -> None:
        self.currentModel = _Drawing()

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
def sheet(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 3)
    monkeypatch.setattr(io, "_view_names", lambda adapter, drawing: [drawing.view.Name])
    monkeypatch.setattr(
        io,
        "_resolve_drawing_view",
        lambda adapter, drawing, name: (
            drawing.view if name.lower() == drawing.view.Name.lower() else None
        ),
    )
    monkeypatch.setattr(dv, "_null", lambda: None)
    return _Mixin()


@pytest.mark.asyncio
async def test_balloons_every_component(sheet: _Mixin) -> None:
    doc = sheet.currentModel

    result = await sheet.add_balloons("drawing view1", " Circular ", False)

    assert result.data == {
        "view": "Drawing View1",
        "layout": "circular",
        "balloons": [{"item": "1"}, {"item": "2"}],
        "count": 2,
        "balloons_in_view": 2,
    }
    assert ("balloon", 2, False) in doc.calls
    assert ("select", "Drawing View1", "DRAWINGVIEW") in doc.calls
    assert ("activate", "Drawing View1") in doc.calls


@pytest.mark.asyncio
async def test_a_second_pass_adds_only_new_components(sheet: _Mixin) -> None:
    doc = sheet.currentModel
    await sheet.add_balloons("Drawing View1")
    doc.components = 3

    more = await sheet.add_balloons("Drawing View1")
    again = await sheet.add_balloons("Drawing View1")

    assert (
        more.data["balloons"] == [{"item": "3"}] and more.data["balloons_in_view"] == 3
    )
    assert "added no balloons to view 'Drawing View1'" in (again.error or "")


@pytest.mark.asyncio
async def test_balloon_refusals(sheet: _Mixin) -> None:
    doc = sheet.currentModel

    bad_view = await sheet.add_balloons(" ")
    bad_layout = await sheet.add_balloons("Drawing View1", "round")
    unknown = await sheet.add_balloons("Nope")
    doc.no_options = True
    no_options = await sheet.add_balloons("Drawing View1")

    assert "view must be a drawing view's name" in (bad_view.error or "")
    assert "layout must be one of" in (bad_layout.error or "")
    assert (unknown.error or "").startswith("No view named 'Nope' on the sheet")
    assert "SOLIDWORKS gave no balloon options" in (no_options.error or "")
