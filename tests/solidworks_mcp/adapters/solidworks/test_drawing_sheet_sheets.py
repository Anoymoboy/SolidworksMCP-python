"""Multi-sheet drawings (``drawing_sheet`` sheet operations), pure and over fake COM.

The fakes follow the 2026-12-05 probe (com-api-pitfalls #66): ``NewSheet4``
adds a sheet (``Sheet<n>`` when unnamed, False for a name in use) and makes
it current; ``ActivateSheet`` returns False for an unknown sheet; a sheet is
deleted by selecting it (``"SHEET"``) and ``DeleteSelection2``.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import drawing_sheet as ds
from solidworks_mcp.adapters.solidworks import drawing_views as dv
from solidworks_mcp.adapters.solidworks import io

A_SIZE = [0.0, 13.0, 2.0, 1.0, 0.0, 0.2794, 0.2159]

# ---- pure helpers ------------------------------------------------------------------


def test_names_and_requests() -> None:
    assert ds.sheet_name(" Parts ") == "Parts"
    for bad in ("", " ", None, 2):
        with pytest.raises(ValueError, match="name must be a sheet's name"):
            ds.sheet_name(bad)
    assert ds.new_sheet_request(None, None, None) == {}
    assert ds.new_sheet_request("A4", "1:2", "first") == {
        "paper": 6,
        "scale": (1.0, 2.0),
        "first_angle": True,
    }
    with pytest.raises(ValueError, match="update_sheet_format after"):
        ds.new_sheet_request("custom", None, None)
    with pytest.raises(ValueError, match="paper_size must be one of"):
        ds.new_sheet_request("Z9", None, None)


def test_new_sheet_arguments() -> None:
    same = ds.new_sheet_arguments(A_SIZE, {})
    assert same == {
        "paper": 0,
        "format": 0,
        "s1": 2.0,
        "s2": 1.0,
        "first_angle": False,
        "width_m": 0.0,
        "height_m": 0.0,
    }
    custom = ds.new_sheet_arguments([12.0, 13.0, 1.0, 1.0, 1.0, 0.5, 0.3], {})
    assert custom["format"] == ds.NO_FORMAT and custom["width_m"] == 0.5
    assert custom["first_angle"] is True
    a4 = ds.new_sheet_arguments(A_SIZE, {"paper": 6, "scale": (1.0, 2.0)})
    assert (a4["paper"], a4["format"], a4["s2"]) == (6, 6, 2.0)


def test_match_sheet() -> None:
    assert ds.match_sheet("parts", ["Sheet1", "Parts"]) == "Parts"
    with pytest.raises(LookupError, match="it has: Sheet1. Use list_sheets"):
        ds.match_sheet("Nope", ["Sheet1"])


# ---- fake COM ----------------------------------------------------------------------


class _View:
    def __init__(self, name: str) -> None:
        self.name = name

    def GetName2(self) -> str:  # noqa: N802
        return self.name


class _Sheet:
    def __init__(self, name: str, props: list[float], views: list[str]) -> None:
        self.name, self.props, self.views = name, props, views

    def GetName(self) -> str:  # noqa: N802
        return self.name

    def GetProperties2(self) -> list[float]:  # noqa: N802
        return self.props

    def GetTemplateName(self) -> str:  # noqa: N802
        return "*.drt"

    def GetViews(self) -> Any:  # noqa: N802
        return [_View(v) for v in self.views] or None


class _Ext:
    def __init__(self, doc: _Drawing) -> None:
        self.doc = doc

    def SelectByID2(self, name: str, kind: str, *rest: Any) -> bool:  # noqa: N802
        self.doc.selected = name if self.doc.selectable else None
        return self.doc.selectable

    def DeleteSelection2(self, options: int) -> bool:  # noqa: N802
        if self.doc.selected and not self.doc.stuck:
            self.doc.sheets = [
                s for s in self.doc.sheets if s.name != self.doc.selected
            ]
            if self.doc.current == self.doc.selected:
                self.doc.current = self.doc.sheets[0].name
        return True


class _Drawing:
    def __init__(self) -> None:
        self.sheets = [_Sheet("Sheet1", list(A_SIZE), ["Drawing View1"])]
        self.current = "Sheet1"
        self.made = 1
        self.selected: str | None = None
        self.selectable = True
        self.stuck = False
        self.refuse = False
        self.activates = True
        self.calls: list[Any] = []
        self.Extension = _Ext(self)

    def GetSheetNames(self) -> list[str]:  # noqa: N802
        return [s.name for s in self.sheets]

    def Sheet(self, name: str) -> Any:  # noqa: N802
        return next((s for s in self.sheets if s.name == name), None)

    def GetCurrentSheet(self) -> Any:  # noqa: N802
        return self.Sheet(self.current)

    def NewSheet4(
        self,
        name: str,
        paper: int,
        fmt: int,
        s1: float,
        s2: float,
        first: bool,
        *rest: Any,
    ) -> bool:  # noqa: N802, E501
        self.calls.append(("new", name, paper, fmt, s1, s2, first))
        if self.refuse or name in self.GetSheetNames():
            return False
        self.made += 1
        sheet = _Sheet(
            name or f"Sheet{self.made}",
            [float(paper), float(fmt), s1, s2, float(first), 0.297, 0.21],
            [],
        )  # noqa: E501
        self.sheets.append(sheet)
        self.current = sheet.name
        return True

    def ActivateSheet(self, name: str) -> bool:  # noqa: N802
        if name in self.GetSheetNames() and self.activates:
            self.current = name
            return True
        return False

    def ClearSelection2(self, all_: bool) -> None:  # noqa: N802
        self.selected = None


class _Mixin(ds.SolidWorksDrawingSheetMixin):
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
def drawing(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 3)
    monkeypatch.setattr(dv, "_null", lambda: None)
    return _Mixin()


@pytest.mark.asyncio
async def test_list_and_add_sheets(drawing: _Mixin) -> None:
    doc = drawing.currentModel

    listed = await drawing.list_sheets()
    named = await drawing.add_sheet("Parts", "A4", "1:2")
    unnamed = await drawing.add_sheet()

    assert listed.data["count"] == 1 and listed.data["current"] == "Sheet1"
    assert listed.data["sheets"][0]["views"] == ["Drawing View1"]
    assert listed.data["sheets"][0]["paper_size"] == "A"
    assert named.data["sheet"]["name"] == "Parts" and named.data["current"] == "Parts"
    assert named.data["sheet"]["paper_size"] == "A4"
    assert named.data["sheet"]["scale"] == "1:2" and named.data["sheet"]["views"] == []
    assert ("new", "Parts", 6, 6, 1.0, 2.0, False) in doc.calls
    assert unnamed.data["sheet"]["name"] == "Sheet3"
    assert ("new", "", 6, 6, 1.0, 2.0, False) in doc.calls  # the current sheet's


@pytest.mark.asyncio
async def test_add_refusals(drawing: _Mixin) -> None:
    doc = drawing.currentModel

    bad_name = await drawing.add_sheet(" ")
    custom = await drawing.add_sheet(paper_size="custom")
    taken = await drawing.add_sheet("sheet1")
    doc.refuse = True
    refused = await drawing.add_sheet("Parts")

    assert "name must be a sheet's name" in (bad_name.error or "")
    assert "update_sheet_format after" in (custom.error or "")
    assert "already has a sheet named 'sheet1'" in (taken.error or "")
    assert "did not add the sheet" in (refused.error or "")


@pytest.mark.asyncio
async def test_activate_and_delete(drawing: _Mixin) -> None:
    await drawing.add_sheet("Parts")

    back = await drawing.activate_sheet("sheet1")
    deleted = await drawing.delete_sheet("Parts")
    only = await drawing.delete_sheet("Sheet1")

    assert back.data["current"] == "Sheet1"
    assert deleted.data["deleted"] == "Parts" and deleted.data["count"] == 1
    assert deleted.data["views_removed"] == []
    assert "keeps at least one sheet" in (only.error or "")


@pytest.mark.asyncio
async def test_activate_and_delete_refusals(drawing: _Mixin) -> None:
    doc = drawing.currentModel
    await drawing.add_sheet("Parts")

    unknown = await drawing.activate_sheet("Nope")
    bad = await drawing.activate_sheet("")
    doc.activates = False
    refused = await drawing.activate_sheet("Sheet1")
    doc.activates = True
    doc.ActivateSheet = lambda name: True  # says yes, stays put
    ignored = await drawing.activate_sheet("Sheet1")
    bad_delete = await drawing.delete_sheet("")
    gone = await drawing.delete_sheet("Nope")
    doc.selectable = False
    unselected = await drawing.delete_sheet("Parts")
    doc.selectable = True
    doc.stuck = True
    kept = await drawing.delete_sheet("Parts")

    assert "No sheet named 'Nope'" in (unknown.error or "")
    assert "name must be a sheet's name" in (bad.error or "")
    assert "did not activate sheet 'Sheet1'" in (refused.error or "")
    assert "did not activate sheet 'Sheet1'" in (ignored.error or "")
    assert "name must be a sheet's name" in (bad_delete.error or "")
    assert "No sheet named 'Nope'" in (gone.error or "")
    assert "did not select sheet 'Parts'" in (unselected.error or "")
    assert "did not delete sheet 'Parts'" in (kept.error or "")


@pytest.mark.asyncio
async def test_sheets_that_cannot_be_read(drawing: _Mixin) -> None:
    doc = drawing.currentModel
    doc.sheets.append(_Sheet("Odd", [1.0], []))  # too few properties
    doc.sheets.append(_Sheet("Gone", list(A_SIZE), []))
    found = doc.Sheet
    doc.Sheet = lambda name: None if name == "Gone" else found(name)

    listed = await drawing.list_sheets()

    sheets = {s["name"]: s for s in listed.data["sheets"]}
    assert sheets["Odd"] == {"name": "Odd", "current": False, "views": []}
    assert sheets["Gone"] == {"name": "Gone", "current": False}
    assert sheets["Sheet1"]["paper_size"] == "A"
