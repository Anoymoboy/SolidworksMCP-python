"""Unit tests for a gauge table on an existing part, over a fake part and table files.

The fake Base-Flange applies a gauge as SOLIDWORKS does: 2 mm, R2 from the
table. With ``excel_broken`` it lists the gauge but loses the body and reads
K -1, as an ``.xls`` table does without a working Excel; the direct route
then sets the thickness and radius itself.
"""

from __future__ import annotations

import sys
import zipfile
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import sheet_metal_gauge as sg
from solidworks_mcp.adapters.solidworks.sheet_metal_gauge import (
    SolidWorksSheetMetalGaugeMixin,
    check_gauge_inputs,
    parse_gauge_rows,
    read_gauge,
)

_ROWS = [
    ["Type:", "Aluminum Gauge Table"],
    ["K-Factor", 0.5],
    ["Unit:", "millimeters"],
    [None, None],
    [],
    ["Gauge No.", "Gauge (Thickness)", "Available Bend Radius"],
    ["Gauge 10", 3, "3.0; 4.0; 5.0"],
    ["Gauge 14", "2", "2.0; 3.0; x"],
    ["Gauge 99", "", ""],
    ["Gauge 0"],
]


# ---- reading tables -------------------------------------------------------------------


def test_parse_gauge_rows() -> None:
    gauge = parse_gauge_rows(_ROWS, "Gauge 14")
    assert gauge == {
        "thickness_mm": 2.0,
        "radii_mm": [2.0, 3.0],
        "k_factor": 0.5,
        "gauges": ["Gauge 10", "Gauge 14", "Gauge 99", "Gauge 0"],
    }


def test_parse_gauge_rows_in_inches_and_without_a_k_factor() -> None:
    rows = [
        ["Unit:", "inches"],
        ["K-Factor", "n/a"],
        ["Gauge No."],
        ["10", "0.1", "0.2"],
    ]
    gauge = parse_gauge_rows(rows, "10")
    assert gauge["thickness_mm"] == pytest.approx(2.54)
    assert gauge["radii_mm"] == [pytest.approx(5.08)]
    assert gauge["k_factor"] is None
    assert (
        parse_gauge_rows([["K-Factor", 2], ["Gauge No."], ["A", 1]], "A")["k_factor"]
        is None
    )


@pytest.mark.parametrize(
    ("rows", "gauge", "message"),
    [
        ([["Type:", "Bend allowance"]], "A", "no 'Gauge No.' rows"),
        (_ROWS, "Gauge 12", "it lists Gauge 10, Gauge 14"),
        (_ROWS, "Gauge 99", "gives no thickness for Gauge 99"),
    ],
)
def test_parse_gauge_rows_refusals(rows, gauge, message) -> None:
    with pytest.raises(ValueError, match=message):
        parse_gauge_rows(rows, gauge)


def _xlsx(path, rows: list[list[Any]], shared: bool = True) -> str:
    """A minimal one-sheet workbook: strings shared (or inline), numbers as values."""
    strings: list[str] = []
    xml_rows = []
    for r, row in enumerate(rows, start=1):
        cells = []
        for c, value in enumerate(row):
            ref = f"{'ABC'[c]}{r}"
            if value is None:
                cells.append(f'<c r="{ref}"/>')
            elif isinstance(value, str) and shared:
                strings.append(value)
                cells.append(f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>')
            elif isinstance(value, str):
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{value}</t></is></c>')
            else:
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
        xml_rows.append(f'<row r="{r}">{"".join(cells)}</row>')
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    file = str(path)
    with zipfile.ZipFile(file, "w") as book:
        book.writestr(
            "xl/worksheets/sheet1.xml",
            f"<worksheet {ns}><sheetData>{''.join(xml_rows)}</sheetData></worksheet>",
        )
        if shared:
            items = "".join(f"<si><t>{s}</t></si>" for s in strings)
            book.writestr("xl/sharedStrings.xml", f"<sst {ns}>{items}</sst>")
    return file


@pytest.mark.parametrize("shared", [True, False])
def test_read_gauge_from_an_xlsx_without_excel(tmp_path, shared) -> None:
    path = _xlsx(tmp_path / "table.xlsx", _ROWS[:8], shared)
    gauge = read_gauge(path, "Gauge 10")
    assert (gauge["thickness_mm"], gauge["radii_mm"]) == (3.0, [3.0, 4.0, 5.0])


@pytest.mark.parametrize("part", ["xl/sharedStrings.xml", "xl/worksheets/sheet1.xml"])
def test_an_xlsx_that_expands_without_limit_is_refused(
    tmp_path, monkeypatch, part
) -> None:
    """A small file must not be able to fill the server's memory."""
    monkeypatch.setattr(sg, "_MAX_XML", 1024 * 1024)
    path = _xlsx(tmp_path / "table.xlsx", _ROWS[:8], shared=part.endswith("s.xml"))
    assert read_gauge(path, "Gauge 10")["thickness_mm"] == 3.0
    big = tmp_path / "big.xlsx"
    with (
        zipfile.ZipFile(path) as good,
        zipfile.ZipFile(big, "w", zipfile.ZIP_DEFLATED) as bad,
    ):
        for name in good.namelist():
            padding = b" " * (2 * 1024 * 1024) if name == part else b""
            bad.writestr(name, good.read(name) + padding)
    assert big.stat().st_size < 10_000
    with pytest.raises(ValueError, match=f"too large to read: {part} is over 1 MB"):
        read_gauge(str(big), "Gauge 10")


def test_read_gauge_from_an_xls_through_xlrd(tmp_path, monkeypatch) -> None:
    path = tmp_path / "table.xls"
    path.write_bytes(b"xls")
    sheet = SimpleNamespace(nrows=len(_ROWS), row_values=lambda i: _ROWS[i])
    fake = SimpleNamespace(
        open_workbook=lambda p: SimpleNamespace(sheet_by_index=lambda i: sheet)
    )
    monkeypatch.setitem(sys.modules, "xlrd", fake)
    assert read_gauge(str(path), "Gauge 14")["thickness_mm"] == 2.0


def test_reading_an_xls_without_xlrd_says_what_to_do(tmp_path, monkeypatch) -> None:
    path = tmp_path / "table.XLS"
    path.write_bytes(b"xls")
    monkeypatch.setitem(sys.modules, "xlrd", None)
    with pytest.raises(RuntimeError, match="needs the 'xlrd' package"):
        read_gauge(str(path), "Gauge 14")


def test_read_gauge_needs_the_file(tmp_path) -> None:
    with pytest.raises(LookupError, match="No gauge table file at"):
        read_gauge(str(tmp_path / "none.xlsx"), "Gauge 14")


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        (("t.xlsx", "Gauge 14", None), None),
        (("t.xlsx", "Gauge 14", 2.0), None),
        (("", "Gauge 14", None), "gauge_table_path needs a gauge table file"),
        (
            ("t.xlsx", " ", None),
            "gauge needs a gauge name from the table, e.g. 'Gauge 14'",
        ),
        (("t.xlsx", "Gauge 14", 0), "bend_radius_mm must be more than 0"),
    ],
)
def test_check_gauge_inputs(args, problem) -> None:
    assert check_gauge_inputs(*args) == problem


# ---- applying a gauge -------------------------------------------------------------------


class _Data:
    def __init__(self):
        self.UseGaugeTable = False
        self.GaugeTablePath = ""
        self.ThicknessTableName = ""
        self.TableRadius = 0.0
        self.Thickness = 0.003
        self.BendRadius = 0.003
        self.released = 0

    def AccessSelections(self, model, component):
        pass

    def ReleaseSelectionAccess(self):
        self.released += 1


class _Base:
    def __init__(self, model):
        self.model = model
        self.Name = "Base-Flange1"
        self.data = _Data()

    def GetDefinition(self):
        return self.data

    def ModifyDefinition(self, data, model, callout):
        m = self.model
        m.modifies.append(dict(vars(data)))
        if m.refuse_at == len(m.modifies):
            return False
        if data.UseGaugeTable:
            m.thickness, m.radius = 2.0, 2.0
            m.k = -1 if m.excel_broken else m.k
            m.bodies = 0 if m.excel_broken else 1
        else:
            m.thickness, m.radius = data.Thickness * 1000, data.BendRadius * 1000
            m.bodies = 0 if m.direct_loses_body else 1
        return True


class _Model:
    def __init__(self):
        self.base = _Base(self)
        self.thickness, self.radius, self.k = 3.0, 3.0, 0.4
        self.bodies = 1
        self.excel_broken = False
        self.direct_loses_body = False
        self.refuse_at: Any = None
        self.modifies: list[dict] = []
        self.FeatureManager = SimpleNamespace(CreateDefinition=lambda kind: None)

    def GetBodies2(self, kind, visible):
        return [object()] * self.bodies

    def ForceRebuild3(self, top):
        return True


class _Harness(SolidWorksSheetMetalGaugeMixin):
    def __init__(self, model: Any = None, base: Any = "base") -> None:
        self.currentModel = model
        self.base = model.base if (model is not None and base == "base") else base
        self.table_k: Any = 0.5
        self.allowances: list[tuple] = []

    def _handle_com_operation(self, name, operation, *args):
        try:
            data = operation(*args)
        except Exception as e:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {e}"
            )
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)

    def _attempt(self, operation, default=None):
        try:
            return operation()
        except Exception:
            return default

    def _sm_require_part(self, operation):
        if self.currentModel is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        return None

    def _sm_parameters(self):
        m = self.currentModel
        return {
            "thickness_mm": m.thickness,
            "bend_radius_mm": m.radius,
            "k_factor": m.k,
        }

    def _sm_fold_if_flat(self):
        return False

    def _sm_first(self, type_name):
        return self.base

    def _sm_check_gauge(self, manager, path, gauge, radius):
        if gauge == "Gauge 99":
            raise ValueError("'Gauge 99' is not in the gauge table; it lists Gauge 14")
        return self.table_k

    def _sm_volume(self):
        return 100.0 * self.currentModel.thickness

    def _sm_features(self):
        return [
            SimpleNamespace(kind=k) for k in ("SheetMetal", "SMBaseFlange", "OneBend")
        ]

    def _sm_type(self, feature):
        return feature.kind

    def _sm_set_allowance(self, feature, spec):
        self.allowances.append((feature.kind, spec))
        self.currentModel.k = spec["k_factor"]


@pytest.mark.asyncio
async def test_a_gauge_on_an_existing_part_takes_the_table_k() -> None:
    model = _Model()

    result = await _Harness(model).apply_gauge_table("alu.xlsx", "Gauge 14", 2.0)

    data = result.data
    assert data["route"] == "gauge_table"
    assert (data["thickness_mm"], data["bend_radius_mm"], data["k_factor"]) == (
        2.0,
        2.0,
        0.5,
    )
    assert data["bends_changed"] == 1
    assert data["body_count"] == 1
    assert (data["volume_before_mm3"], data["volume_after_mm3"]) == (300.0, 200.0)
    applied = model.modifies[0]
    assert (applied["UseGaugeTable"], applied["ThicknessTableName"]) == (
        True,
        "Gauge 14",
    )
    assert applied["TableRadius"] == pytest.approx(0.002)


@pytest.mark.asyncio
async def test_a_gauge_without_a_radius_or_k_keeps_the_rest() -> None:
    model = _Model()
    harness = _Harness(model)
    harness.table_k = None

    result = await harness.apply_gauge_table("bt.xlsx", "Gauge 14")

    assert result.data["bends_changed"] == 0
    assert model.modifies[0]["TableRadius"] == 0.0
    assert harness.allowances == []


@pytest.mark.asyncio
async def test_without_excel_the_table_is_read_directly(monkeypatch) -> None:
    model = _Model()
    model.excel_broken = True
    monkeypatch.setattr(
        sg,
        "read_gauge",
        lambda path, gauge: {
            "thickness_mm": 2.5,
            "radii_mm": [3.0, 4.0],
            "k_factor": 0.45,
        },
    )

    result = await _Harness(model).apply_gauge_table("c2001.xls", "Gauge 12")

    data = result.data
    assert data["route"] == "read_without_excel"
    assert (data["thickness_mm"], data["bend_radius_mm"]) == (2.5, 3.0)
    assert data["k_factor"] == 0.45
    direct = model.modifies[1]
    assert direct["UseGaugeTable"] is False
    assert direct["Thickness"] == pytest.approx(0.0025)


@pytest.mark.asyncio
async def test_without_excel_a_given_radius_wins(monkeypatch) -> None:
    model = _Model()
    model.excel_broken = True
    monkeypatch.setattr(
        sg,
        "read_gauge",
        lambda path, gauge: {"thickness_mm": 2.5, "radii_mm": [], "k_factor": None},
    )

    result = await _Harness(model).apply_gauge_table("c2001.xls", "Gauge 12", 4.0)

    assert result.data["bend_radius_mm"] == 4.0
    assert result.data["bends_changed"] == 0


@pytest.mark.asyncio
async def test_without_excel_and_without_a_radius_it_is_refused_and_put_back(
    monkeypatch,
) -> None:
    model = _Model()
    model.excel_broken = True
    monkeypatch.setattr(
        sg,
        "read_gauge",
        lambda path, gauge: {"thickness_mm": 2.5, "radii_mm": [], "k_factor": None},
    )

    result = await _Harness(model).apply_gauge_table("c2001.xls", "Gauge 12")

    assert "lists no bend radius for Gauge 12" in result.error
    restored = model.modifies[-1]
    assert (restored["UseGaugeTable"], restored["Thickness"]) == (False, 0.003)


@pytest.mark.asyncio
async def test_a_part_that_loses_its_body_is_put_back(monkeypatch) -> None:
    model = _Model()
    model.excel_broken = True
    model.direct_loses_body = True
    monkeypatch.setattr(
        sg,
        "read_gauge",
        lambda path, gauge: {"thickness_mm": 2.5, "radii_mm": [3.0], "k_factor": None},
    )

    result = await _Harness(model).apply_gauge_table("c2001.xls", "Gauge 12")

    assert "lost its body with Gauge 12" in result.error
    assert len(model.modifies) == 3  # the gauge, the direct values, the old values


@pytest.mark.asyncio
async def test_a_refused_modify_releases_and_is_an_error() -> None:
    model = _Model()
    model.refuse_at = 1

    result = await _Harness(model).apply_gauge_table("alu.xlsx", "Gauge 14")

    assert "did not accept the gauge on the Base-Flange" in result.error
    assert model.base.data.released >= 1


@pytest.mark.asyncio
async def test_apply_gauge_table_guards() -> None:
    assert (
        await _Harness().apply_gauge_table("t.xlsx", "Gauge 14")
    ).error == "No active model"
    assert (
        "gauge needs"
        in (await _Harness(_Model()).apply_gauge_table("t.xlsx", "")).error
    )
    no_base = await _Harness(_Model(), base=None).apply_gauge_table(
        "t.xlsx", "Gauge 14"
    )
    assert "has no Base-Flange to take a gauge table" in no_base.error
    unknown = await _Harness(_Model()).apply_gauge_table("t.xlsx", "Gauge 99")
    assert "it lists Gauge 14" in unknown.error
