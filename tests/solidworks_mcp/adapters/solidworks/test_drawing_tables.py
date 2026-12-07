"""General tables (``drawing_tables``), pure and over fake COM.

The fakes follow the 2026-12-06 probe (com-api-pitfalls #96):
``InsertGeneralTableAnnotation`` returns the table; its cells are put and
read through ``Invoke`` on the ``Text`` DISPID.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import drawing_tables as dt
from solidworks_mcp.adapters.solidworks import drawing_views as dv
from solidworks_mcp.adapters.solidworks import io


def test_table_request() -> None:
    made = dt.table_request([["Item", "Qty"], ["Bolt", 4], ["Nut", None]], [30, 250])
    assert made == {
        "cells": [["Item", "Qty"], ["Bolt", "4"], ["Nut", ""]],
        "rows": 3,
        "columns": 2,
        "position": [30.0, 250.0],
    }
    for args, message in (
        (([], [0, 0]), "rows must be a list"),
        (([[]], [0, 0]), r"rows\[0\] must be a list"),
        (([["a", True]], [0, 0]), r"rows\[0\]\[1\] must be text"),
        (([["a"], ["b", "c"]], [0, 0]), "same number of cells"),
        (([["a"] * 50] * 41, [0, 0]), "at most 2000 cells"),
        (([["a"]], [0]), "position_mm must be"),
        (([["a"]], [-1, 0]), "position_mm must be"),
    ):
        with pytest.raises(ValueError, match=message):
            dt.table_request(*args)


class _Table:
    def __init__(self, rows: int, cols: int, doc: _Doc) -> None:
        self.RowCount, self.ColumnCount = rows + doc.extra_rows, cols
        self.cells: dict[tuple[int, int], str] = {}
        self.doc = doc


class _Doc:
    def __init__(self) -> None:
        self.refuse = False
        self.extra_rows = 0
        self.garble = False
        self.calls: list[Any] = []
        self.table: _Table | None = None

        def insert(anchor, x, y, kind, template, rows, cols):  # noqa: ANN001, ANN202
            self.calls.append((round(x * 1000, 3), round(y * 1000, 3), rows, cols))
            if self.refuse:
                return None
            self.table = _Table(rows, cols, self)
            return self.table

        self.Extension = SimpleNamespace(InsertGeneralTableAnnotation=insert)

    def ClearSelection2(self, everything: bool) -> bool:  # noqa: N802
        return True


class _Mixin(dt.SolidWorksDrawingTablesMixin):
    def __init__(self) -> None:
        self.currentModel = _Doc()

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror the adapter
            return default

    def _drawing_op(self, name: str, fn: Any) -> Any:
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
        except Exception as exc:  # noqa: BLE001 - mirror the adapter
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))


@pytest.fixture
def drawing(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(dv, "_model", lambda adapter: adapter.currentModel)

    def text(adapter: Any, table: _Table, row: int, col: int, value: Any = None) -> Any:
        if value is None:
            return table.cells.get((row, col))
        table.cells[(row, col)] = "?" if table.doc.garble else value
        return None

    monkeypatch.setattr(dt, "_text", text)
    return _Mixin()


@pytest.mark.asyncio
async def test_a_table(drawing: _Mixin) -> None:
    made = await drawing.add_general_table([["Item", "Qty"], ["Bolt", 4]], [30, 250])

    assert made.data == {
        "rows": 2,
        "columns": 2,
        "position_mm": [30.0, 250.0],
        "cells": [["Item", "Qty"], ["Bolt", "4"]],
    }
    assert drawing.currentModel.calls == [(30.0, 250.0, 2, 2)]


@pytest.mark.asyncio
async def test_table_refusals(drawing: _Mixin) -> None:
    doc = drawing.currentModel
    bad = await drawing.add_general_table([], [0, 0])
    doc.refuse = True
    refused = await drawing.add_general_table([["a"]], [0, 0])
    doc.refuse, doc.extra_rows = False, 1
    wrong_size = await drawing.add_general_table([["a"]], [0, 0])
    doc.extra_rows, doc.garble = 0, True
    garbled = await drawing.add_general_table([["a"]], [0, 0])

    assert "rows must be" in (bad.error or "")
    assert "did not add the table" in (refused.error or "")
    assert "made a 2 x 1 table, not 1 x 1" in (wrong_size.error or "")
    assert "The table reads [['?']]" in (garbled.error or "")


def test_text_uses_invoke(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys

    calls: list[Any] = []
    monkeypatch.setitem(
        sys.modules,
        "pythoncom",
        SimpleNamespace(DISPATCH_PROPERTYPUT=4, DISPATCH_PROPERTYGET=2),
    )
    table = SimpleNamespace(
        _oleobj_=SimpleNamespace(Invoke=lambda *a: calls.append(a) or "x")
    )
    adapter = _Mixin()

    dt._text(adapter, table, 1, 2, "Bolt")
    got = dt._text(adapter, table, 1, 2)

    assert calls == [(dt._TEXT, 0, 4, 0, 1, 2, "Bolt"), (dt._TEXT, 0, 2, 1, 1, 2)]
    assert got == "x"
