"""A gauge table on an existing sheet metal part (complete-sheet-metal-topics phase 8).

Measured on SOLIDWORKS 2025 (``spikes/sheet_metal/probe_gauge_flat.py``;
pitfall #51):

- The part's Base-Flange takes a gauge table after it is built:
  ``IBaseFlangeFeatureData.UseGaugeTable``, ``GaugeTablePath``,
  ``ThicknessTableName`` and ``TableRadius`` through ``ModifyDefinition``.
  Gauge 14 of the aluminium metric sample made a 3 mm part 2 mm thick, R2.
  The bends keep the part's own calculation (K 0.4 stayed), so the table's
  K-factor is then set on every bend, as ``set_sheet_metal_bend_parameters``
  does.
- ``GetTableRadii`` needs the gauge name; called bare it raises "Parameter
  not optional".
- An ``.xls`` table is read through Excel. Without a working Excel, SOLIDWORKS
  lists the gauges but not their values: the part's K reads -1 and the body
  disappears (sheet metal benchmark C2001, ``benchmark-findings.md``). The tool then reads the
  table itself and sets the thickness and radius directly.

A gauge table sheet: ``K-Factor`` and ``Unit:`` rows at the top, then a
``Gauge No.`` header row and one row per gauge: name, thickness, and the
available radii separated by ``;``.
"""

from __future__ import annotations

import math
import os
import zipfile
from typing import Any, cast

import defusedxml.ElementTree as ElementTree

from ..base import AdapterResult
from .features import _null_callout
from .sheet_metal import (
    _BASE_FLANGE_TYPE,
    _BEND_TYPES,
    _SHEET_METAL_TYPE,
    SolidWorksSheetMetalMixin,
    _error,
    _flag,
)

_UNITS_MM = {
    "millimeters": 1.0,
    "millimetres": 1.0,
    "mm": 1.0,
    "inches": 25.4,
    "in": 25.4,
}
_XLSX = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
#: Most bytes read from one part of an .xlsx file. A gauge table is a few kB;
#: a small file can expand to gigabytes, and its header may lie about it.
_MAX_XML = 20 * 1024 * 1024


def check_gauge_inputs(
    gauge_table_path: str, gauge: str, bend_radius_mm: float | None
) -> str | None:
    """Return a problem with ``apply_gauge_table`` inputs, or ``None``."""
    if not str(gauge_table_path or "").strip():
        return "gauge_table_path needs a gauge table file"
    if not str(gauge or "").strip():
        return "gauge needs a gauge name from the table, e.g. 'Gauge 14'"
    if bend_radius_mm is not None and not (
        math.isfinite(bend_radius_mm) and bend_radius_mm > 0
    ):
        return "bend_radius_mm must be more than 0"
    return None


def _number(value: Any) -> float | None:
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def parse_gauge_rows(rows: list[list[Any]], gauge: str) -> dict[str, Any]:
    """The gauge's thickness, radii and the table's K-factor, in mm, from its rows."""
    k_factor = None
    scale = 1.0
    gauges: dict[str, tuple[float | None, list[float]]] = {}
    in_table = False
    for row in rows:
        cells = [str(c).strip() if c is not None else "" for c in row]
        if not cells or not cells[0]:
            continue
        label = cells[0].lower()
        value = cells[1] if len(cells) > 1 else ""
        if label.startswith("k-factor"):
            k_factor = _number(value)
        elif label.startswith("unit"):
            scale = _UNITS_MM.get(value.lower(), 1.0)
        elif label.startswith("gauge no"):
            in_table = True
        elif in_table:
            radii = [
                r
                for r in (
                    _number(p) for p in (cells[2] if len(cells) > 2 else "").split(";")
                )
                if r is not None
            ]
            thickness = _number(value)
            gauges[cells[0]] = (
                None if thickness is None else thickness * scale,
                [r * scale for r in radii],
            )
    if not gauges:
        raise ValueError(
            "The gauge table has no 'Gauge No.' rows this tool can read; only "
            "K-factor gauge tables can be read without Excel"
        )
    if gauge not in gauges:
        raise ValueError(
            f"{gauge!r} is not in the gauge table; it lists {', '.join(gauges)}"
        )
    thickness, radii = gauges[gauge]
    if thickness is None:
        raise ValueError(f"The gauge table gives no thickness for {gauge}")
    return {
        "thickness_mm": round(thickness, 6),
        "radii_mm": [round(r, 6) for r in radii],
        "k_factor": k_factor if k_factor is not None and 0 < k_factor < 1 else None,
        "gauges": list(gauges),
    }


def _xlsx_part(book: zipfile.ZipFile, name: str) -> bytes:
    """One part of an ``.xlsx`` file, refused above ``_MAX_XML`` bytes."""
    with book.open(name) as part:
        data = part.read(_MAX_XML + 1)
    if len(data) > _MAX_XML:
        raise ValueError(
            f"The gauge table is too large to read: {name} is over "
            f"{_MAX_XML // (1024 * 1024)} MB. Save only the gauge table sheet."
        )
    return data


def _xlsx_rows(path: str) -> list[list[Any]]:
    """The first sheet's rows of an ``.xlsx`` file, with the standard library."""
    with zipfile.ZipFile(path) as book:
        names = book.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            root = ElementTree.fromstring(_xlsx_part(book, "xl/sharedStrings.xml"))
            shared = ["".join(si.itertext()) for si in root.findall(f"{_XLSX}si")]
        sheet = ElementTree.fromstring(_xlsx_part(book, "xl/worksheets/sheet1.xml"))
    rows = []
    for row in sheet.iter(f"{_XLSX}row"):
        cells = []
        for cell in row.findall(f"{_XLSX}c"):
            value = cell.find(f"{_XLSX}v")
            text = None if value is None else value.text
            if cell.get("t") == "s" and text is not None:
                text = shared[int(text)]
            elif cell.get("t") == "inlineStr":
                text = "".join(cell.itertext())
            cells.append(text)
        rows.append(cells)
    return rows


def _xls_rows(path: str) -> list[list[Any]]:
    """The first sheet's rows of an ``.xls`` file, through ``xlrd``."""
    try:
        import xlrd  # type: ignore[import-not-found,import-untyped,unused-ignore]
    except ImportError as exc:
        raise RuntimeError(
            "Reading an .xls gauge table without Excel needs the 'xlrd' package; "
            "install it, or save the table as .xlsx"
        ) from exc
    sheet = xlrd.open_workbook(path).sheet_by_index(0)
    return [sheet.row_values(i) for i in range(sheet.nrows)]


def read_gauge(path: str, gauge: str) -> dict[str, Any]:
    """Read ``gauge`` from a gauge table file without SOLIDWORKS or Excel."""
    if not os.path.isfile(path):
        raise LookupError(f"No gauge table file at {path!r}")
    reader = _xls_rows if path.lower().endswith(".xls") else _xlsx_rows
    return parse_gauge_rows(reader(path), gauge)


class SolidWorksSheetMetalGaugeMixin(SolidWorksSheetMetalMixin):
    """A gauge table on an existing part, for the PyWin32 adapter."""

    def _sm_body_total(self) -> int:
        model = _flag(self.currentModel, "GetBodies2")
        return len(self._attempt(lambda: model.GetBodies2(0, True)) or ())

    def _sm_modify_base(self, base: Any, change: Any) -> None:
        model = self.currentModel
        _flag(base, "GetDefinition", "ModifyDefinition")
        data = _flag(base.GetDefinition(), "AccessSelections", "ReleaseSelectionAccess")
        data.AccessSelections(model, _null_callout())
        modified = False
        try:
            change(data)
            modified = bool(base.ModifyDefinition(data, model, _null_callout()))
        finally:
            if not modified:
                self._attempt(lambda: data.ReleaseSelectionAccess())
        if not modified:
            raise RuntimeError("SOLIDWORKS did not accept the gauge on the Base-Flange")
        self._attempt(lambda: _flag(model, "ForceRebuild3").ForceRebuild3(True))

    def _sm_set_k(self, k_factor: float) -> int:
        spec = {"type": "k_factor", "k_factor": k_factor}
        changed = 0
        for feature in self._sm_features():
            kind = self._sm_type(feature)
            if kind == _SHEET_METAL_TYPE or kind in _BEND_TYPES:
                self._sm_set_allowance(feature, spec)
                changed += kind in _BEND_TYPES
        self._attempt(lambda: self.currentModel.ForceRebuild3(True))
        return changed

    async def apply_gauge_table(
        self,
        gauge_table_path: str,
        gauge: str,
        bend_radius_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Apply a gauge table and gauge to the part; see the base adapter."""
        guard = self._sm_require_part("apply_gauge_table")
        if guard is not None:
            return guard
        problem = check_gauge_inputs(gauge_table_path, gauge, bend_radius_mm)
        if problem:
            return _error(problem)

        def _build() -> dict[str, Any]:
            self._sm_parameters()
            folded = self._sm_fold_if_flat()
            base = self._sm_first(_BASE_FLANGE_TYPE)
            if base is None:
                raise LookupError(
                    "The part has no Base-Flange to take a gauge table (a part "
                    "converted from a solid has none)"
                )
            manager = _flag(self.currentModel.FeatureManager, "CreateDefinition")
            table_k = self._sm_check_gauge(
                manager, gauge_table_path, gauge, bend_radius_mm
            )
            volume_before = self._sm_volume()
            old = _flag(base, "GetDefinition").GetDefinition()
            previous = {
                name: self._attempt(lambda n=name: getattr(old, n))
                for name in (
                    "UseGaugeTable",
                    "GaugeTablePath",
                    "ThicknessTableName",
                    "TableRadius",
                    "Thickness",
                    "BendRadius",
                )
            }

            def use_table(data: Any) -> None:
                data.UseGaugeTable = True
                data.GaugeTablePath = gauge_table_path
                data.ThicknessTableName = gauge
                if bend_radius_mm is not None:
                    data.TableRadius = bend_radius_mm / 1000.0

            def restore(data: Any) -> None:
                for name, value in previous.items():
                    if value is not None:
                        setattr(data, name, value)

            route = "gauge_table"
            try:
                self._sm_modify_base(base, use_table)
                params = self._sm_parameters()
                if self._sm_body_total() == 0 or params.get("k_factor") == -1:
                    # SOLIDWORKS listed the gauges but could not read their values
                    # (an .xls table without a working Excel): read it ourselves.
                    read = read_gauge(gauge_table_path, gauge)
                    radius = bend_radius_mm or (read["radii_mm"] or [None])[0]
                    if radius is None:
                        raise ValueError(
                            f"The gauge table lists no bend radius for {gauge}"
                        )

                    def direct(data: Any) -> None:
                        data.UseGaugeTable = False
                        data.Thickness = read["thickness_mm"] / 1000.0
                        data.BendRadius = float(radius) / 1000.0

                    self._sm_modify_base(base, direct)
                    table_k = read["k_factor"]
                    route = "read_without_excel"
                bends = self._sm_set_k(table_k) if table_k is not None else 0
                if self._sm_body_total() == 0:
                    raise RuntimeError(f"The part lost its body with {gauge}")
            except Exception:
                self._attempt(lambda: self._sm_modify_base(base, restore))
                raise
            params = self._sm_parameters()
            return {
                "features": [str(base.Name)],
                "gauge_table_path": gauge_table_path,
                "gauge": gauge,
                "route": route,
                "thickness_mm": params["thickness_mm"],
                "bend_radius_mm": params["bend_radius_mm"],
                "k_factor": params.get("k_factor"),
                "bends_changed": bends,
                "body_count": self._sm_body_total(),
                "volume_before_mm3": volume_before,
                "volume_after_mm3": self._sm_volume(),
                "folded_first": folded,
                "parameters": params,
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("apply_gauge_table", _build),  # type: ignore[attr-defined]
        )
