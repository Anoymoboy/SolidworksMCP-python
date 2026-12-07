"""Renaming and reordering drawing sheets (``drawing_sheet``), over fake COM.

The fakes follow the 2026-12-06 probe (com-api-pitfalls #96):
``ISheet.SetName`` renames; ``IDrawingDoc.ReorderSheets`` takes a typed string
array (a plain list returns False).
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import drawing_sheet as ds
from tests.solidworks_mcp.adapters.solidworks import test_drawing_sheet_sheets as tss
from tests.solidworks_mcp.adapters.solidworks.test_drawing_sheet_sheets import (  # noqa: F401
    drawing,
)


class _Sheet(tss._Sheet):
    def SetName(self, name: str) -> bool:  # noqa: N802
        if not getattr(self, "stuck", False):
            self.name = name
        return True


@pytest.fixture
def two_sheets(drawing: tss._Mixin, monkeypatch: pytest.MonkeyPatch) -> tss._Mixin:  # noqa: F811
    doc = drawing.currentModel
    doc.sheets = [
        _Sheet("Sheet1", list(tss.A_SIZE), ["Drawing View1"]),
        _Sheet("Sheet2", list(tss.A_SIZE), []),
    ]
    doc.reorders = True

    def reorder(names: Any) -> bool:
        doc.order_arg = names
        if doc.reorders:
            doc.sheets = sorted(doc.sheets, key=lambda s: list(names).index(s.name))
        return doc.reorders

    doc.ReorderSheets = reorder
    monkeypatch.setattr(ds, "_strings", lambda values: tuple(values))
    return drawing


@pytest.mark.asyncio
async def test_rename(two_sheets: tss._Mixin) -> None:
    made = await two_sheets.rename_sheet("sheet2", "Details")
    dup = await two_sheets.rename_sheet("Sheet1", "details")
    same = await two_sheets.rename_sheet("Details", "Details")
    missing = await two_sheets.rename_sheet("Nope", "X")
    bad = await two_sheets.rename_sheet("Sheet1", " ")
    two_sheets.currentModel.sheets[0].stuck = True
    stuck = await two_sheets.rename_sheet("Sheet1", "Front")
    two_sheets.currentModel.Sheet = lambda name: None
    gone = await two_sheets.rename_sheet("Sheet1", "Front")

    assert made.data["renamed"] == "Sheet2" and made.data["name"] == "Details"
    assert [s["name"] for s in made.data["sheets"]] == ["Sheet1", "Details"]
    assert "already has a sheet named 'details'" in (dup.error or "")
    assert same.is_success
    assert "No sheet named 'Nope'" in (missing.error or "")
    assert "new_name must be" in (bad.error or "")
    assert "did not rename sheet 'Sheet1' to 'Front'" in (stuck.error or "")
    assert "gave no sheet 'Sheet1'" in (gone.error or "")


@pytest.mark.asyncio
async def test_reorder(two_sheets: tss._Mixin) -> None:
    doc = two_sheets.currentModel
    made = await two_sheets.reorder_sheets(["sheet2", "Sheet1"])
    short = await two_sheets.reorder_sheets(["Sheet1"])
    twice = await two_sheets.reorder_sheets(["Sheet1", "Sheet1"])
    empty = await two_sheets.reorder_sheets([])
    blank = await two_sheets.reorder_sheets(["Sheet1", ""])
    doc.reorders = False
    refused = await two_sheets.reorder_sheets(["Sheet1", "Sheet2"])

    assert [s["name"] for s in made.data["sheets"]] == ["Sheet2", "Sheet1"]
    assert doc.order_arg[0] == "Sheet1"  # the last call's names, typed
    assert "order must name every sheet once" in (short.error or "")
    assert "order must name every sheet once" in (twice.error or "")
    assert "order must list" in (empty.error or "")
    assert "order must be a sheet" in (blank.error or "")
    assert "did not reorder the sheets (ReorderSheets False)" in (refused.error or "")


def test_strings_is_a_typed_array(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    from types import SimpleNamespace

    made: list[Any] = []
    monkeypatch.setitem(
        sys.modules, "pythoncom", SimpleNamespace(VT_ARRAY=0x2000, VT_BSTR=8)
    )
    client = SimpleNamespace(VARIANT=lambda vt, value: made.append((vt, value)) or "v")
    monkeypatch.setitem(sys.modules, "win32com.client", client)
    monkeypatch.setitem(sys.modules, "win32com", SimpleNamespace(client=client))

    assert ds._strings(["a", "b"]) == "v"
    assert made == [(0x2008, ["a", "b"])]
