"""General tables on drawings (add-general-table).

Measured live on SOLIDWORKS 2025
(``spikes/drawings/probe_table_sheets_scale.py``; ``com-api-pitfalls.md``
#96): ``IModelDocExtension.InsertGeneralTableAnnotation(True, x, y, 1, "",
3, 2)`` (sheet metres, anchor top left, no template) made a 3 x 2 table.
``ITableAnnotation.Text(row, col)`` takes arguments, so it is put and read
through ``Invoke`` with its DISPID (131108); each cell read back as written.
"""

from __future__ import annotations

import math
from typing import Any

#: ``ITableAnnotation.Text`` DISPID.
_TEXT = 131108
#: ``swBOMConfigurationAnchorType_e`` top left.
_TOP_LEFT = 1
#: The largest table made.
MAX_CELLS = 2000

# ---- pure helpers ------------------------------------------------------------------


def table_request(rows: Any, position_mm: Any) -> dict[str, Any]:
    """The checked cell texts (rows of equal length) and sheet position.

    Raises:
        ValueError: For ragged or empty rows, bad texts or position.
    """
    if not isinstance(rows, (list, tuple)) or not rows:
        raise ValueError("rows must be a list of rows, each a list of cell texts.")
    cells: list[list[str]] = []
    for i, row in enumerate(rows):
        if not isinstance(row, (list, tuple)) or not row:
            raise ValueError(f"rows[{i}] must be a list of cell texts.")
        out = []
        for j, cell in enumerate(row):
            if cell is None:
                out.append("")
            elif isinstance(cell, bool) or not isinstance(cell, (str, int, float)):
                raise ValueError(f"rows[{i}][{j}] must be text or a number.")
            else:
                out.append(str(cell))
        cells.append(out)
    width = len(cells[0])
    if any(len(r) != width for r in cells):
        raise ValueError("Every row must have the same number of cells.")
    if len(cells) * width > MAX_CELLS:
        raise ValueError(f"A table holds at most {MAX_CELLS} cells.")
    if (
        not isinstance(position_mm, (list, tuple))
        or len(position_mm) != 2
        or not all(
            isinstance(v, (int, float))
            and not isinstance(v, bool)
            and math.isfinite(v)
            and v >= 0
            for v in position_mm
        )
    ):
        raise ValueError("position_mm must be the sheet point [x, y] in mm.")
    return {
        "cells": cells,
        "rows": len(cells),
        "columns": width,
        "position": [float(v) for v in position_mm],
    }


# ---- COM side ---------------------------------------------------------------------


def _text(adapter: Any, table: Any, row: int, col: int, value: Any = None) -> Any:
    """Read (or, with ``value``, write) a cell through ``Invoke``."""
    import pythoncom

    ole = table._oleobj_
    if value is None:
        return adapter._attempt(
            lambda: ole.Invoke(_TEXT, 0, pythoncom.DISPATCH_PROPERTYGET, 1, row, col)
        )
    return adapter._attempt(
        lambda: ole.Invoke(_TEXT, 0, pythoncom.DISPATCH_PROPERTYPUT, 0, row, col, value)
    )


class SolidWorksDrawingTablesMixin:
    """General tables on drawings; every cell read back."""

    currentModel: Any
    _attempt: Any
    _drawing_op: Any

    async def add_general_table(
        self, rows: list[list[Any]], position_mm: list[float]
    ) -> Any:
        """See ``SolidWorksAdapter.add_general_table``."""
        from .simulation import _invalid

        try:
            request = table_request(rows, position_mm)
        except ValueError as exc:
            return _invalid(str(exc))

        def _add() -> dict[str, Any]:
            from .com_utils import flag
            from .drawing_views import _model
            from .io import _sw_type_info

            model = _model(self)
            ext = model.Extension
            flag(self, ext, "InsertGeneralTableAnnotation")
            x, y = request["position"]
            table = self._attempt(
                lambda: ext.InsertGeneralTableAnnotation(
                    True,
                    x / 1000.0,
                    y / 1000.0,
                    _TOP_LEFT,
                    "",
                    request["rows"],
                    request["columns"],
                )
            )
            if table is None:
                raise RuntimeError("SOLIDWORKS did not add the table.")
            table = _sw_type_info.flagged(table, "ITableAnnotation")
            size = (
                self._attempt(lambda: int(table.RowCount)),
                self._attempt(lambda: int(table.ColumnCount)),
            )
            if size != (request["rows"], request["columns"]):
                raise RuntimeError(
                    f"SOLIDWORKS made a {size[0]} x {size[1]} table, not "
                    f"{request['rows']} x {request['columns']}."
                )
            for r, row in enumerate(request["cells"]):
                for c, text in enumerate(row):
                    if text:
                        _text(self, table, r, c, text)
            read = [
                [str(_text(self, table, r, c) or "") for c in range(request["columns"])]
                for r in range(request["rows"])
            ]
            if read != request["cells"]:
                raise RuntimeError(f"The table reads {read}, not {request['cells']}.")
            return {
                "rows": request["rows"],
                "columns": request["columns"],
                "position_mm": request["position"],
                "cells": read,
            }

        return self._drawing_op("add_general_table", _add)
