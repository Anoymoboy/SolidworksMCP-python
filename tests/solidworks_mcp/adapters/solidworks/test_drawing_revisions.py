"""Revision tables (``drawing_revisions``), pure and over fake COM.

The fakes follow the 2026-12-05 probe (com-api-pitfalls #67): the table has
two header rows (title, then column titles); ``AddRevision`` appends a row
with the letter (the next one when empty) and a date, and returns its id.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import drawing_revisions as dr
from solidworks_mcp.adapters.solidworks import io

TITLES = ["ZONE", "REV.", "DESCRIPTION", "DATE", "APPROVED"]

# ---- pure helpers ------------------------------------------------------------------


def test_revision_requests() -> None:
    assert dr.revision_request(" Hole moved ", None, None, None) == {
        "description": "Hole moved",
        "revision": None,
        "date": None,
        "approved": None,
    }
    full = dr.revision_request("X", " B ", "2026-12-05", " MS ")
    assert (full["revision"], full["date"], full["approved"]) == (
        "B",
        "2026-12-05",
        "MS",
    )
    assert dr.revision_request("X", None, None, " ")["approved"] is None
    for bad in ("", " ", None):
        with pytest.raises(ValueError, match="description must say what changed"):
            dr.revision_request(bad, None, None, None)
    for bad in ("", "TOOLONG", 2):
        with pytest.raises(ValueError, match="revision must be a short label"):
            dr.revision_request("X", bad, None, None)
    with pytest.raises(ValueError, match="date must be YYYY-MM-DD"):
        dr.revision_request("X", None, "5/12/2026", None)
    with pytest.raises(ValueError, match="approved must be text"):
        dr.revision_request("X", None, None, 7)


def test_rows_and_messages() -> None:
    assert dr.column_keys(["REV.", "Description", "", "Checked"]) == [
        "revision",
        "description",
        "column3",
        "checked",
    ]
    cells = [
        ["REVISIONS", "", "", "", ""],
        TITLES,
        ["", "A", "Initial release", "12/5/2026", ""],
        ["", "B", "Hole moved", "12/6/2026", "MS"],
    ]
    table = dr.rows_from(cells, 2)
    assert table["count"] == 2 and table["current"] == "B"
    assert table["revisions"][0] == {
        "zone": None,
        "revision": "A",
        "description": "Initial release",
        "date": "12/5/2026",
        "approved": None,
    }
    assert dr.rows_from(cells[:2], 2) == {"revisions": [], "current": None, "count": 0}
    assert dr.rows_from([], 2)["count"] == 0
    assert dr.rows_from([["", "", ""], ["", "", ""]], 1)["current"] is None
    assert "Revision 'B' is already in the table" in dr.already_used("B")


# ---- fake COM ----------------------------------------------------------------------


class _Table:
    def __init__(self) -> None:
        self.cells = [["REVISIONS", "", "", "", ""], list(TITLES)]
        self.ids: list[int] = []
        self.add_ok = True

    @property
    def RowCount(self) -> int:  # noqa: N802
        return len(self.cells)

    @property
    def ColumnCount(self) -> int:  # noqa: N802
        return 5

    def GetHeaderCount(self) -> int:  # noqa: N802
        return 2

    def Text(self, row: int, col: int) -> str:  # noqa: N802
        return self.cells[row][col]

    def AddRevision(self, letter: str) -> int:  # noqa: N802
        if not self.add_ok:
            return -1
        letter = letter or chr(ord("A") + len(self.cells) - 2)
        self.cells.append(["", letter, "", "12/5/2026", ""])
        self.ids.append(len(self.ids) + 1)
        return self.ids[-1]

    def GetRowNumberForId(self, ident: int) -> int:  # noqa: N802
        return -1 if ident < 0 else ident + 1


class _Sheet:
    def __init__(self) -> None:
        self.RevisionTable: Any = None
        self.made = True
        self.calls: list[Any] = []

    def GetName(self) -> str:  # noqa: N802
        return "Sheet1"

    def InsertRevisionTable2(self, *args: Any) -> Any:  # noqa: N802
        self.calls.append(args)
        if self.made:
            self.RevisionTable = _Table()
        return self.RevisionTable


class _Drawing:
    def __init__(self) -> None:
        self.sheet = _Sheet()

    def GetCurrentSheet(self) -> Any:  # noqa: N802
        return self.sheet


class _App:
    def __init__(self, path: str | None) -> None:
        self.path = path

    def GetExecutablePath(self) -> Any:  # noqa: N802
        return self.path


class _Mixin(dr.SolidWorksDrawingRevisionsMixin):
    def __init__(self, exe: str | None) -> None:
        self.currentModel = _Drawing()
        self.swApp = _App(exe)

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
def install(tmp_path: Any) -> str:
    folder = tmp_path / "lang" / "english"
    folder.mkdir(parents=True)
    (folder / "standard revision block.sldrevtbt").write_text("template")
    return str(tmp_path)


@pytest.fixture
def drawing(monkeypatch: pytest.MonkeyPatch, install: str) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 3)
    puts: list[Any] = []

    def put(adapter: Any, table: Any, row: int, col: int, text: str) -> None:
        puts.append((row, col, text))
        table.cells[row][col] = text

    monkeypatch.setattr(dr, "put_cell", put)
    mixin = _Mixin(install)
    mixin.puts = puts  # type: ignore[attr-defined]
    return mixin


@pytest.mark.asyncio
async def test_two_revisions(drawing: _Mixin) -> None:
    empty = await drawing.list_revisions()
    first = await drawing.add_revision("Initial release", "A")
    second = await drawing.add_revision("Hole moved", date="2026-12-06", approved="MS")
    listed = await drawing.list_revisions()

    assert empty.data == {"revisions": [], "current": None, "count": 0, "table": False}
    assert first.data["table_created"] is True
    assert first.data["added"]["description"] == "Initial release"
    assert second.data["table_created"] is False
    assert second.data["added"] == {
        "zone": None,
        "revision": "B",
        "description": "Hole moved",
        "date": "2026-12-06",
        "approved": "MS",
    }
    assert listed.data["current"] == "B" and listed.data["table"] is True
    assert drawing.puts[0] == (2, 2, "Initial release")
    template = drawing.currentModel.sheet.calls[0][4]
    assert template.endswith("standard revision block.sldrevtbt")


@pytest.mark.asyncio
async def test_revision_refusals(drawing: _Mixin) -> None:
    sheet = drawing.currentModel.sheet

    bad = await drawing.add_revision(" ")
    await drawing.add_revision("Initial release")
    used = await drawing.add_revision("Again", "a")
    sheet.RevisionTable.add_ok = False
    refused = await drawing.add_revision("Lost")
    sheet.RevisionTable.add_ok = True
    sheet.RevisionTable.GetRowNumberForId = lambda ident: 2  # an old row
    sheet.RevisionTable.AddRevision = lambda letter: 9  # adds nothing
    silent = await drawing.add_revision("Silent")

    assert "description must say what changed" in (bad.error or "")
    assert "Revision 'a' is already in the table" in (used.error or "")
    assert "did not add the revision" in (refused.error or "")
    assert "did not add the revision" in (silent.error or "")


@pytest.mark.asyncio
async def test_the_table_is_not_made(drawing: _Mixin) -> None:
    drawing.currentModel.sheet.made = False

    result = await drawing.add_revision("First")

    assert "did not insert the revision table" in (result.error or "")


@pytest.mark.asyncio
async def test_template_search(
    monkeypatch: pytest.MonkeyPatch, install: str, tmp_path: Any
) -> None:
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    nowhere = _Mixin(None)
    monkeypatch.setattr(dr.glob, "glob", lambda pattern: [install])
    assert dr.template_path(nowhere).startswith(install)
    monkeypatch.setattr(dr.glob, "glob", lambda pattern: [str(tmp_path / "none")])
    with pytest.raises(FileNotFoundError, match="was not found"):
        dr.template_path(nowhere)


def test_put_cell_uses_a_property_put(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    import types

    # pythoncom is Windows-only; the call needs just the constant.
    monkeypatch.setitem(
        sys.modules, "pythoncom", types.SimpleNamespace(DISPATCH_PROPERTYPUT=4)
    )
    calls: list[Any] = []

    class _Ole:
        def GetIDsOfNames(self, name: str) -> int:  # noqa: N802
            return 42

        def Invoke(self, *args: Any) -> None:  # noqa: N802
            calls.append(args)

    class _T:
        _oleobj_ = _Ole()

    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    mixin = _Mixin(None)
    dr.put_cell(mixin, _T(), 3, 2, "Hole moved")

    assert calls == [(42, 0, 4, 0, 3, 2, "Hole moved")]
