"""Design tables: a family of part configurations from rows (add-design-tables).

Measured live on SOLIDWORKS 2025 with Excel licensed
(``spikes/design_tables/probe_design_tables.py``; ``com-api-pitfalls.md``
#69):

- ``InsertFamilyTableNew``, then ``GetDesignTable().EditTable2(False)``
  opens the embedded workbook and ``IDesignTable.Worksheet`` is its Excel
  worksheet: row 2 holds the parameter names from column B, rows 3+ a
  configuration name in column A and its values (mm). ``CloseFamilyTable``
  and a rebuild make a configuration per row. Filling the table with
  ``SetEntryText``, or inserting a workbook with ``InsertFamilyTableOpen``,
  does not work.
- Edits open it the same way. Removing a row makes SOLIDWORKS ask, in a
  modal dialog, whether to delete the configuration: rows are never removed.
- ``GetEntryText(row, col)`` reads the table back: row 0 the parameter names
  (from column 1), rows 1+ the configurations.
- ``DeleteDesignTable`` does nothing; selecting the ``DesignTableFeature``
  and ``DeleteSelection2(0)`` deletes it and keeps the configurations.
  ``GetDesignTable`` still returns a stale object afterwards, so the
  feature tree says whether there is a table.
"""

from __future__ import annotations

import math
from typing import Any

from . import configurations as _cf

#: Worksheet rows and columns (Excel, 1-based).
HEADER_ROW = 2
FIRST_ROW = 3
NAME_COLUMN = 1
#: The longest a sheet is read for configuration rows.
MAX_ROWS = 500

# ---- pure helpers ------------------------------------------------------------------


def parameter_names(value: Any) -> list[str]:
    """Dimension full names, stripped and distinct.

    Raises:
        ValueError: For an empty list, a blank name or a repeat.
    """
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError(
            "parameters must list dimension full names, e.g. ['D1@Boss-Extrude1'] "
            "(list_model_dimensions gives them)."
        )
    names = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValueError("Each parameter must be a dimension full name.")
        names.append(item.strip())
    folded = [n.casefold() for n in names]
    if len(set(folded)) != len(folded):
        raise ValueError("Each parameter may be listed once.")
    return names


def _number(value: Any, where: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise ValueError(f"{where} must be a number in mm (got {value!r}).")
    return float(value)


def design_rows(value: Any, count: int, label: str = "rows") -> list[dict[str, Any]]:
    """Rows of ``{"configuration": name, "values": [mm, ...]}``, checked.

    Raises:
        ValueError: For a bad name, a wrong number of values, a non-number or
            a repeated configuration.
    """
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError(
            f"{label} must list rows such as "
            '{"configuration": "Short", "values": [10]}.'
        )
    rows = []
    for item in value:
        if not isinstance(item, dict):
            raise ValueError(
                f"Each of {label} must be an object with configuration and values."
            )
        name = _cf.config_name(item.get("configuration"), "configuration")
        values = item.get("values")
        if not isinstance(values, (list, tuple)) or len(values) != count:
            raise ValueError(f"Row {name!r} needs {count} value(s), one per parameter.")
        rows.append(
            {
                "configuration": name,
                "values": [_number(v, f"Row {name!r}'s values") for v in values],
            }
        )
    folded = [r["configuration"].casefold() for r in rows]
    if len(set(folded)) != len(folded):
        raise ValueError("Each configuration may have one row.")
    return rows


def cell_edits(value: Any) -> dict[str, dict[str, float]]:
    """``{configuration: {parameter: mm}}``, checked (may be empty).

    Raises:
        ValueError: For a bad shape or a non-number.
    """
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(
            'cells must map configurations to values, e.g. {"Long": '
            '{"D1@Boss-Extrude1": 40}}.'
        )
    out: dict[str, dict[str, float]] = {}
    for config, row in value.items():
        name = _cf.config_name(config, "configuration")
        if not isinstance(row, dict) or not row:
            raise ValueError(f"cells[{name!r}] must map parameters to values.")
        out[name] = {
            str(p).strip(): _number(v, f"cells[{name!r}][{p!r}]")
            for p, v in row.items()
        }
    return out


def table_from(entries: list[list[str]]) -> dict[str, Any]:
    """The table as read: ``parameters`` and ``rows`` (blank rows and columns dropped)."""
    if not entries:
        return {"parameters": [], "rows": []}
    header = [str(c).strip() for c in entries[0]]
    columns = [i for i, h in enumerate(header) if i > 0 and h]
    parameters = [header[i] for i in columns]
    rows = []
    for line in entries[1:]:
        name = str(line[0]).strip() if line else ""
        if not name:
            continue
        rows.append(
            {
                "configuration": name,
                "values": {
                    header[i]: (str(line[i]).strip() if i < len(line) else "")
                    for i in columns
                },
            }
        )
    return {"parameters": parameters, "rows": rows}


def match_name(name: str, names: list[str]) -> str | None:
    """``name`` as ``names`` spells it (case ignored), or None."""
    return next((n for n in names if n.casefold() == name.casefold()), None)


def mismatch(config: str, parameter: str, wanted: float, got: float | None) -> str:
    """The message for a value that does not read back as written."""
    return (
        f"{parameter} in {config!r} reads {got!r} mm, not {wanted:g} mm: check the "
        "value is one the part can take."
    )


NO_TABLE = "The part has no design table: make one with create_design_table."
HAS_TABLE = (
    "The part already has a design table: change it with edit_design_table, or "
    "delete it first."
)
NO_EXCEL = (
    "SOLIDWORKS could not open the design table in Excel: design tables need "
    "Microsoft Excel installed and licensed on this machine."
)

# ---- COM side ---------------------------------------------------------------------


def table_feature(adapter: Any) -> Any:
    """The part's ``DesignTableFeature``, or None."""
    from .com_utils import flag
    from .io import _sw_type_info

    model = _cf._model(adapter)
    flag(adapter, model, "FirstFeature")
    feature = adapter._attempt(lambda: model.FirstFeature(), default=None)
    while feature is not None:
        feature = _sw_type_info.flagged(feature, "IFeature")
        flag(adapter, feature, "GetTypeName2", "GetNextFeature", "GetFirstSubFeature")
        sub = adapter._attempt(lambda f=feature: f.GetFirstSubFeature(), default=None)
        while sub is not None:
            sub = _sw_type_info.flagged(sub, "IFeature")
            flag(adapter, sub, "GetTypeName2", "GetNextSubFeature", "Select2")
            if adapter._attempt(lambda s=sub: s.GetTypeName2()) == "DesignTableFeature":
                return sub
            sub = adapter._attempt(lambda s=sub: s.GetNextSubFeature(), default=None)
        feature = adapter._attempt(lambda f=feature: f.GetNextFeature(), default=None)
    return None


def _table(adapter: Any) -> Any:
    from .com_utils import flag
    from .io import _sw_type_info

    model = _cf._model(adapter)
    flag(adapter, model, "GetDesignTable", "InsertFamilyTableNew", "CloseFamilyTable")
    raw = adapter._attempt(lambda: model.GetDesignTable(), default=None)
    if raw is None:
        raise RuntimeError(NO_TABLE)
    table = _sw_type_info.flagged(raw, "IDesignTable")
    flag(
        adapter,
        table,
        "Attach",
        "Detach",
        "GetRowCount",
        "GetColumnCount",
        "GetEntryText",
        "EditTable2",
    )
    return table


def read_table(adapter: Any) -> dict[str, Any]:
    """The design table as SOLIDWORKS holds it."""
    table = _table(adapter)
    adapter._attempt(lambda: table.Attach())
    try:
        rows = adapter._attempt(lambda: int(table.GetRowCount()), default=0) or 0
        cols = adapter._attempt(lambda: int(table.GetColumnCount()), default=0) or 0
        entries = [
            [
                str(
                    adapter._attempt(
                        lambda r=r, c=c: table.GetEntryText(r, c), default=""
                    )
                    or ""
                )
                for c in range(cols + 1)
            ]
            for r in range(max(rows, 0) + 1)
        ]
    finally:
        adapter._attempt(lambda: table.Detach())
    return table_from(entries)


def open_sheet(adapter: Any) -> Any:
    """The design table's worksheet, opened for editing.

    Raises:
        RuntimeError: When Excel gives no worksheet.
    """
    table = _table(adapter)
    adapter._attempt(lambda: table.EditTable2(False))
    sheet = adapter._attempt(lambda: table.Worksheet, default=None)
    if sheet is None:
        close_sheet(adapter)
        raise RuntimeError(NO_EXCEL)
    return sheet


def close_sheet(adapter: Any) -> None:
    """Close the table's edit session and rebuild, so the rows take effect."""
    model = _cf._model(adapter)
    adapter._attempt(lambda: model.CloseFamilyTable())
    adapter._attempt(lambda: model.EditRebuild3())


def cell(sheet: Any, row: int, col: int) -> Any:
    """A worksheet cell's value (Excel, 1-based)."""
    return sheet.Cells(row, col).Value


def put(sheet: Any, row: int, col: int, value: Any) -> None:
    """Write a worksheet cell (Excel, 1-based)."""
    sheet.Cells(row, col).Value = value


def sheet_layout(adapter: Any, sheet: Any) -> tuple[list[str], dict[str, int]]:
    """The sheet's parameter names (columns from B) and configuration rows."""
    params = []
    col = NAME_COLUMN + 1
    while True:
        text = adapter._attempt(lambda c=col: cell(sheet, HEADER_ROW, c), default=None)
        if not text:
            break
        params.append(str(text).strip())
        col += 1
    rows: dict[str, int] = {}
    for row in range(FIRST_ROW, FIRST_ROW + MAX_ROWS):
        name = adapter._attempt(lambda r=row: cell(sheet, r, NAME_COLUMN), default=None)
        if not name:
            break
        rows[str(name).strip()] = row
    return params, rows


def write_rows(
    adapter: Any, sheet: Any, start: int, rows: list[dict[str, Any]]
) -> None:
    """Write configuration rows from worksheet row ``start``."""
    for offset, row in enumerate(rows):
        adapter._attempt(
            lambda o=offset, r=row: put(
                sheet, start + o, NAME_COLUMN, r["configuration"]
            )
        )
        for i, value in enumerate(row["values"]):
            adapter._attempt(
                lambda o=offset, i=i, v=value: put(
                    sheet, start + o, NAME_COLUMN + 1 + i, v
                )
            )


def read_values(
    adapter: Any, wanted: dict[str, dict[str, float]]
) -> dict[str, dict[str, float | None]]:
    """Each configuration's dimensions, read by activating it; checked.

    Raises:
        RuntimeError: For a value that does not read back as written.
    """
    active = _cf.active_config(adapter)
    values: dict[str, dict[str, float | None]] = {c: {} for c in wanted}
    params = sorted({p for row in wanted.values() for p in row})
    for param in params:
        configs = [c for c in wanted if param in wanted[c]]
        found = _cf.read_in(adapter, param, configs, active)
        for config in configs:
            values[config][param] = found[config]
    for config, row in wanted.items():
        for param, value in row.items():
            if not _cf.same_value(values[config][param], value):
                raise RuntimeError(
                    mismatch(config, param, value, values[config][param])
                )
    return values


class SolidWorksDesignTablesMixin:
    """Create, read, edit and delete a part's design table."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any
    _configuration_op: Any

    async def create_design_table(
        self, parameters: list[str], rows: list[dict[str, Any]]
    ) -> Any:
        """See ``SolidWorksAdapter.create_design_table``."""
        from .simulation import _invalid

        try:
            params = parameter_names(parameters)
            checked = design_rows(rows, len(params))
        except ValueError as exc:
            return _invalid(str(exc))

        def _create() -> dict[str, Any]:
            if table_feature(self) is not None:
                raise ValueError(HAS_TABLE)
            for param in params:
                _cf.dimension(self, param)  # LookupError names a missing one
            model = _cf._model(self)
            from .com_utils import flag

            flag(self, model, "InsertFamilyTableNew", "CloseFamilyTable")
            self._attempt(lambda: model.InsertFamilyTableNew())
            sheet = open_sheet(self)
            for i, param in enumerate(params):
                self._attempt(
                    lambda i=i, p=param: put(sheet, HEADER_ROW, NAME_COLUMN + 1 + i, p)
                )
            write_rows(self, sheet, FIRST_ROW, checked)
            close_sheet(self)
            names = _cf.config_names(self)
            missing = [
                r["configuration"]
                for r in checked
                if match_name(r["configuration"], names) is None
            ]
            if missing:
                raise RuntimeError(
                    "SOLIDWORKS did not make configuration(s) "
                    f"{', '.join(repr(m) for m in missing)} from the design table."
                )
            wanted = {
                match_name(r["configuration"], names) or r["configuration"]: dict(
                    zip(params, r["values"], strict=True)
                )
                for r in checked
            }
            return {
                "table": read_table(self),
                "values": read_values(self, wanted),
                "configurations": names,
            }

        return self._configuration_op("create_design_table", _create)

    async def read_design_table(self) -> Any:
        """See ``SolidWorksAdapter.read_design_table``."""

        def _read() -> dict[str, Any]:
            if table_feature(self) is None:
                return {"exists": False, "parameters": [], "rows": []}
            return {"exists": True, **read_table(self)}

        return self._configuration_op("read_design_table", _read)

    async def edit_design_table(
        self,
        cells: dict[str, dict[str, float]] | None = None,
        add_rows: list[dict[str, Any]] | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.edit_design_table``."""
        from .simulation import _invalid

        try:
            edits = cell_edits(cells)
            if not edits and not add_rows:
                raise ValueError("Give cells to change or add_rows: nothing to edit.")
        except ValueError as exc:
            return _invalid(str(exc))

        def _edit() -> dict[str, Any]:
            if table_feature(self) is None:
                raise ValueError(NO_TABLE)
            sheet = open_sheet(self)
            try:
                params, rows = sheet_layout(self, sheet)
                new = design_rows(add_rows, len(params), "add_rows") if add_rows else []
                plan: list[tuple[int, int, float]] = []
                wanted: dict[str, dict[str, float]] = {}
                for config, row in edits.items():
                    found = match_name(config, list(rows))
                    if found is None:
                        raise ValueError(
                            f"No row {config!r} in the design table; it has: "
                            f"{', '.join(rows) or 'none'}."
                        )
                    for param, value in row.items():
                        column = match_name(param, params)
                        if column is None:
                            raise ValueError(
                                f"No parameter {param!r} in the design table; it has: "
                                f"{', '.join(params)}."
                            )
                        plan.append(
                            (rows[found], NAME_COLUMN + 1 + params.index(column), value)
                        )
                        wanted.setdefault(found, {})[column] = value
                for row in new:
                    if match_name(row["configuration"], list(rows)) is not None:
                        raise ValueError(
                            f"The design table already has a row {row['configuration']!r}: "
                            "change it with cells."
                        )
                    wanted[row["configuration"]] = dict(
                        zip(params, row["values"], strict=True)
                    )
            except ValueError:
                close_sheet(self)
                raise
            for row_number, col, value in plan:
                self._attempt(lambda r=row_number, c=col, v=value: put(sheet, r, c, v))
            write_rows(self, sheet, FIRST_ROW + len(rows), new)
            close_sheet(self)
            names = _cf.config_names(self)
            wanted = {match_name(c, names) or c: v for c, v in wanted.items()}
            return {
                "table": read_table(self),
                "values": read_values(self, wanted),
                "configurations": names,
            }

        return self._configuration_op("edit_design_table", _edit)

    async def delete_design_table(self) -> Any:
        """See ``SolidWorksAdapter.delete_design_table``."""

        def _delete() -> dict[str, Any]:
            from .com_utils import flag

            feature = table_feature(self)
            if feature is None:
                raise ValueError(NO_TABLE)
            model = _cf._model(self)
            flag(self, model, "ClearSelection2")
            flag(self, model.Extension, "DeleteSelection2")
            self._attempt(lambda: model.ClearSelection2(True))
            if not self._attempt(lambda: feature.Select2(False, 0), default=False):
                raise RuntimeError("SOLIDWORKS did not select the design table.")
            self._attempt(lambda: model.Extension.DeleteSelection2(0))
            self._attempt(lambda: model.ClearSelection2(True))
            if table_feature(self) is not None:
                raise RuntimeError("SOLIDWORKS did not delete the design table.")
            return {"deleted": True, "configurations": _cf.config_names(self)}

        return self._configuration_op("delete_design_table", _delete)
