"""Design tables (``design_tables``), pure and over fake COM.

The fakes follow the 2026-12-05 probe (com-api-pitfalls #69): the table is
written through ``IDesignTable.Worksheet`` (row 2 the parameters from column
B, rows 3+ a configuration and its values); closing the table makes a
configuration per row; ``GetEntryText`` reads it back with row 0 the header;
the table is deleted by selecting its feature.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import design_tables as dt
from solidworks_mcp.adapters.solidworks import io

DEPTH = "D1@Boss-Extrude1"

# ---- pure helpers ------------------------------------------------------------------


def test_parameter_names() -> None:
    assert dt.parameter_names([" D1@A ", "D2@A"]) == ["D1@A", "D2@A"]
    for bad in ([], None, "D1@A"):
        with pytest.raises(ValueError, match="parameters must list dimension"):
            dt.parameter_names(bad)
    with pytest.raises(ValueError, match="must be a dimension full name"):
        dt.parameter_names(["D1@A", " "])
    with pytest.raises(ValueError, match="listed once"):
        dt.parameter_names(["D1@A", "d1@a"])


def test_design_rows() -> None:
    rows = dt.design_rows([{"configuration": " Short ", "values": [10]}], 1)
    assert rows == [{"configuration": "Short", "values": [10.0]}]
    with pytest.raises(ValueError, match="add_rows must list rows"):
        dt.design_rows([], 1, "add_rows")
    with pytest.raises(ValueError, match="must be an object"):
        dt.design_rows(["Short"], 1)
    with pytest.raises(ValueError, match="needs 2 value"):
        dt.design_rows([{"configuration": "A", "values": [1]}], 2)
    with pytest.raises(ValueError, match="must be a number in mm"):
        dt.design_rows([{"configuration": "A", "values": ["x"]}], 1)
    with pytest.raises(ValueError, match="one row"):
        dt.design_rows(
            [
                {"configuration": "A", "values": [1]},
                {"configuration": "a", "values": [2]},
            ],
            1,
        )
    with pytest.raises(ValueError, match="configuration must be"):
        dt.design_rows([{"configuration": "", "values": [1]}], 1)


def test_cell_edits_and_table_from() -> None:
    assert dt.cell_edits(None) == {}
    assert dt.cell_edits({" Long ": {f" {DEPTH} ": 40}}) == {"Long": {DEPTH: 40.0}}
    with pytest.raises(ValueError, match="cells must map configurations"):
        dt.cell_edits([1])
    with pytest.raises(ValueError, match=r"cells\['Long'\] must map parameters"):
        dt.cell_edits({"Long": {}})
    with pytest.raises(ValueError, match="must be a number"):
        dt.cell_edits({"Long": {DEPTH: True}})
    entries = [
        ["", DEPTH, ""],
        ["Short", "10", ""],
        ["", "", ""],
        ["Long", "30"],
    ]
    assert dt.table_from(entries) == {
        "parameters": [DEPTH],
        "rows": [
            {"configuration": "Short", "values": {DEPTH: "10"}},
            {"configuration": "Long", "values": {DEPTH: "30"}},
        ],
    }
    assert dt.table_from([]) == {"parameters": [], "rows": []}
    assert dt.match_name("long", ["Short", "Long"]) == "Long"
    assert dt.match_name("x", ["Short"]) is None
    assert "reads 30.0 mm, not 40 mm" in dt.mismatch("Long", DEPTH, 40, 30.0)


# ---- fake COM ----------------------------------------------------------------------


class _Cell:
    def __init__(self, sheet: _Sheet, row: int, col: int) -> None:
        self.sheet, self.row, self.col = sheet, row, col

    @property
    def Value(self) -> Any:  # noqa: N802
        return self.sheet.cells.get((self.row, self.col))

    @Value.setter
    def Value(self, value: Any) -> None:  # noqa: N802
        self.sheet.cells[(self.row, self.col)] = value


class _Sheet:
    def __init__(self) -> None:
        self.cells: dict[tuple[int, int], Any] = {
            (1, 1): "Design Table for: Part1",
            (3, 1): "First Instance",
        }

    def Cells(self, row: int, col: int) -> _Cell:  # noqa: N802
        return _Cell(self, row, col)


class _Table:
    def __init__(self, doc: _Part) -> None:
        self.doc = doc
        self.sheet = _Sheet()
        self.editing = False

    def Attach(self) -> bool:  # noqa: N802
        return True

    def Detach(self) -> None:  # noqa: N802
        pass

    def _rows(self) -> list[int]:
        return sorted(
            r
            for (r, c) in self.sheet.cells
            if c == 1 and r >= 3 and self.sheet.cells[(r, c)]
        )

    def GetRowCount(self) -> int:  # noqa: N802
        return len(self._rows())

    def GetColumnCount(self) -> int:  # noqa: N802
        return max([c for (r, c) in self.sheet.cells if r == 2] or [1]) - 1

    def GetEntryText(self, row: int, col: int) -> str:  # noqa: N802
        sheet_row = 2 if row == 0 else self._rows()[row - 1]
        value = self.sheet.cells.get((sheet_row, col + 1))
        return (
            ""
            if value is None
            else (f"{value:g}" if isinstance(value, float | int) else str(value))
        )

    def EditTable2(self, flag: bool) -> bool:  # noqa: N802
        self.editing = True
        return True

    @property
    def Worksheet(self) -> Any:  # noqa: N802
        return self.sheet if self.editing and self.doc.excel else None


class _Dim:
    def __init__(self, doc: _Part, name: str) -> None:
        self.doc, self.name = doc, name

    @property
    def SystemValue(self) -> float:  # noqa: N802
        return self.doc.values[self.doc.active].get(self.name, 0.01)


class _Feature:
    def __init__(self, name: str, kind: str, subs: list[Any] | None = None) -> None:
        self.Name, self.kind, self.subs = name, kind, subs or []
        self.next: Any = None
        self.next_sub: Any = None
        self.selectable = True

    def GetTypeName2(self) -> str:  # noqa: N802
        return self.kind

    def GetNextFeature(self) -> Any:  # noqa: N802
        return self.next

    def GetFirstSubFeature(self) -> Any:  # noqa: N802
        return self.subs[0] if self.subs else None

    def GetNextSubFeature(self) -> Any:  # noqa: N802
        return self.next_sub

    def Select2(self, append: bool, mark: int) -> bool:  # noqa: N802
        return self.selectable


class _Ext:
    def __init__(self, doc: _Part) -> None:
        self.doc = doc

    def DeleteSelection2(self, options: int) -> bool:  # noqa: N802
        if not self.doc.stuck:
            self.doc.folder.subs = []
        return True


class _Config:
    def __init__(self, doc: _Part) -> None:
        self.doc = doc

    @property
    def Name(self) -> str:  # noqa: N802
        return self.doc.active


class _Manager:
    def __init__(self, doc: _Part) -> None:
        self.ActiveConfiguration = _Config(doc)


class _Part:
    def __init__(self) -> None:
        self.names = ["Default"]
        self.active = "Default"
        self.values: dict[str, dict[str, float]] = {"Default": {DEPTH: 0.01}}
        self.table: _Table | None = None
        self.folder = _Feature("Tables", "ConfigTableFolder")
        self.excel = True
        self.stuck = False
        self.skip = ""  # a row SOLIDWORKS leaves out
        self.off = 0.0  # a value read back wrong
        self.Extension = _Ext(self)
        self.ConfigurationManager = _Manager(self)

    def FirstFeature(self) -> Any:  # noqa: N802
        origin = _Feature("Origin", "OriginProfileFeature")
        origin.next = self.folder
        return origin

    def InsertFamilyTableNew(self) -> None:  # noqa: N802
        self.table = _Table(self)
        self.folder.subs = [_Feature("Excel Design Table", "DesignTableFeature")]

    def GetDesignTable(self) -> Any:  # noqa: N802
        return self.table

    def CloseFamilyTable(self) -> None:  # noqa: N802
        table = self.table
        assert table is not None
        table.editing = False
        params = {
            c: v for (r, c), v in table.sheet.cells.items() if r == 2 and c >= 2 and v
        }
        for row in table._rows():
            name = table.sheet.cells[(row, 1)]
            if name in ("First Instance", self.skip):
                continue
            if name not in self.names:
                self.names.append(name)
                self.values[name] = {}
            for col, param in params.items():
                value = table.sheet.cells.get((row, col))
                if value is not None:
                    self.values[name][param] = float(value) / 1000.0 + self.off

    def EditRebuild3(self) -> bool:  # noqa: N802
        return True

    def GetConfigurationNames(self) -> list[str]:  # noqa: N802
        return list(self.names)

    def ShowConfiguration2(self, name: str) -> bool:  # noqa: N802
        self.active = name
        return True

    def Parameter(self, name: str) -> Any:  # noqa: N802
        return _Dim(self, name) if name == DEPTH else None

    def ClearSelection2(self, all_: bool) -> None:  # noqa: N802
        pass


class _Mixin(dt.SolidWorksDesignTablesMixin):
    def __init__(self) -> None:
        self.currentModel = _Part()

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror the adapter
            return default

    def _configuration_op(self, name: str, fn: Any) -> Any:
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
    return _Mixin()


ROWS = [
    {"configuration": "Short", "values": [10]},
    {"configuration": "Medium", "values": [20]},
    {"configuration": "Long", "values": [30]},
]


@pytest.mark.asyncio
async def test_create_read_edit_delete(part: _Mixin) -> None:
    doc = part.currentModel

    empty = await part.read_design_table()
    made = await part.create_design_table([DEPTH], ROWS)
    read = await part.read_design_table()
    edited = await part.edit_design_table(
        {"long": {DEPTH: 40}}, [{"configuration": "XL", "values": [50]}]
    )
    deleted = await part.delete_design_table()

    assert empty.data == {"exists": False, "parameters": [], "rows": []}
    assert made.data["values"] == {
        "Short": {DEPTH: 10.0},
        "Medium": {DEPTH: 20.0},
        "Long": {DEPTH: 30.0},
    }
    assert made.data["table"]["parameters"] == [DEPTH]
    assert made.data["configurations"] == ["Default", "Short", "Medium", "Long"]
    assert doc.active == "Default"  # put back after reading
    assert read.data["exists"] is True and len(read.data["rows"]) == 3
    assert edited.data["values"] == {"Long": {DEPTH: 40.0}, "XL": {DEPTH: 50.0}}
    assert doc.table.sheet.cells[(6, 1)] == "XL"  # appended after Long
    assert deleted.data == {
        "deleted": True,
        "configurations": ["Default", "Short", "Medium", "Long", "XL"],
    }


@pytest.mark.asyncio
async def test_create_refusals(part: _Mixin) -> None:
    doc = part.currentModel

    bad = await part.create_design_table([], ROWS)
    unknown = await part.create_design_table(
        ["D9@Nothing"], [{"configuration": "A", "values": [1]}]
    )
    doc.excel = False
    no_excel = await part.create_design_table([DEPTH], ROWS)
    doc.excel = True
    doc.folder.subs = []
    doc.skip = "Long"
    missing = await part.create_design_table([DEPTH], ROWS)
    doc.folder.subs = []
    doc.skip, doc.off = "", 0.001
    wrong = await part.create_design_table(
        [DEPTH], [{"configuration": "Odd", "values": [12]}]
    )
    doc.off = 0.0
    again = await part.create_design_table([DEPTH], ROWS)

    assert "parameters must list" in (bad.error or "")
    assert "Dimension 'D9@Nothing' not found" in (unknown.error or "")
    assert "need Microsoft Excel installed and licensed" in (no_excel.error or "")
    assert "did not make configuration(s) 'Long'" in (missing.error or "")
    assert "reads 13.0 mm, not 12 mm" in (wrong.error or "")
    assert "already has a design table" in (again.error or "")


@pytest.mark.asyncio
async def test_edit_and_delete_refusals(part: _Mixin) -> None:
    doc = part.currentModel

    nothing = await part.edit_design_table()
    no_table = await part.edit_design_table({"Long": {DEPTH: 1}})
    gone = await part.delete_design_table()
    await part.create_design_table([DEPTH], ROWS)
    row = await part.edit_design_table({"Huge": {DEPTH: 1}})
    param = await part.edit_design_table({"Long": {"D2@X": 1}})
    dup = await part.edit_design_table(
        add_rows=[{"configuration": "short", "values": [1]}]
    )
    count = await part.edit_design_table(
        add_rows=[{"configuration": "New", "values": [1, 2]}]
    )
    bad_cells = await part.edit_design_table({"Long": 5})  # type: ignore[dict-item]
    doc.folder.subs[0].selectable = False
    unselected = await part.delete_design_table()
    doc.folder.subs[0].selectable = True
    doc.stuck = True
    kept = await part.delete_design_table()

    assert "Give cells to change or add_rows" in (nothing.error or "")
    assert "has no design table" in (no_table.error or "")
    assert "has no design table" in (gone.error or "")
    assert "No row 'Huge' in the design table; it has: Short, Medium, Long" in (
        row.error or ""
    )
    assert "No parameter 'D2@X' in the design table" in (param.error or "")
    assert "already has a row 'short'" in (dup.error or "")
    assert "needs 1 value(s)" in (count.error or "")
    assert "must map parameters" in (bad_cells.error or "")
    assert "did not select the design table" in (unselected.error or "")
    assert "did not delete the design table" in (kept.error or "")


@pytest.mark.asyncio
async def test_a_missing_table_object(part: _Mixin) -> None:
    doc = part.currentModel
    doc.folder.subs = [_Feature("Excel Design Table", "DesignTableFeature")]

    result = await part.read_design_table()

    assert "has no design table" in (result.error or "")


@pytest.mark.asyncio
async def test_the_table_after_another_feature(part: _Mixin) -> None:
    doc = part.currentModel
    await part.create_design_table([DEPTH], ROWS)
    table = doc.folder.subs[0]
    other = _Feature("General Table", "GeneralTableFeature")
    other.next_sub = table
    doc.folder.subs = [other]

    result = await part.read_design_table()

    assert result.data["exists"] is True
