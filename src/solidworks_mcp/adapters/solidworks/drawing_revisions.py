"""Revision tables on a drawing sheet (add-revision-tables).

Measured live on SOLIDWORKS 2025 (``spikes/drawings/probe_revisions.py``;
``com-api-pitfalls.md`` #67):

- ``ISheet.InsertRevisionTable2(True, 0, 0, 1, template, 1, True)`` with the
  installed ``standard revision block.sldrevtbt`` makes the table;
  ``ISheet.RevisionTable`` finds it afterwards. Two header rows: a title and
  the column titles (ZONE, REV., DESCRIPTION, DATE, APPROVED).
- ``IRevisionTableAnnotation.AddRevision(letter)`` appends a row with the
  letter and today's date and returns its id (``GetRowNumberForId``); an
  empty letter takes the next one. A letter already used is accepted again,
  so it is refused here first.
- Cells read with ``ITableAnnotation.Text(row, col)`` and are written with
  a property put on ``Text``. ``CurrentRevision`` is not reliable: the last
  row's letter is reported instead.
"""

from __future__ import annotations

import datetime
import glob
import os
from typing import Any

from . import drawing_views as _dv

#: The installed template, under the SOLIDWORKS folder.
TEMPLATE = os.path.join("lang", "english", "standard revision block.sldrevtbt")
#: Column titles to reply keys.
COLUMNS = {
    "rev.": "revision",
    "rev": "revision",
    "revision": "revision",
    "description": "description",
    "date": "date",
    "approved": "approved",
    "zone": "zone",
}

# ---- pure helpers ------------------------------------------------------------------


def revision_request(
    description: Any, revision: Any, date: Any, approved: Any
) -> dict[str, str | None]:
    """The checked revision: description, letter, ISO date and approver.

    Raises:
        ValueError: For a blank description, a bad letter or date.
    """
    if not isinstance(description, str) or not description.strip():
        raise ValueError("description must say what changed, e.g. 'Hole moved'.")
    letter = None
    if revision is not None:
        if (
            not isinstance(revision, str)
            or not revision.strip()
            or len(revision.strip()) > 4
        ):
            raise ValueError("revision must be a short label such as 'B' or '02'.")
        letter = revision.strip()
    day = None
    if date is not None:
        try:
            day = datetime.date.fromisoformat(str(date).strip()).isoformat()
        except ValueError as exc:
            raise ValueError("date must be YYYY-MM-DD, e.g. 2026-12-05.") from exc
    who = None
    if approved is not None:
        if not isinstance(approved, str):
            raise ValueError("approved must be text, e.g. initials.")
        who = approved.strip() or None
    return {
        "description": description.strip(),
        "revision": letter,
        "date": day,
        "approved": who,
    }


def column_keys(titles: list[str]) -> list[str]:
    """Reply keys for the column titles (unknown titles lower-cased)."""
    return [
        COLUMNS.get(t.strip().casefold(), t.strip().casefold() or f"column{i + 1}")
        for i, t in enumerate(titles)
    ]


def rows_from(cells: list[list[str]], headers: int) -> dict[str, Any]:
    """The revisions in a table's cells, keyed by column, and the last one."""
    if len(cells) < max(headers, 1):
        return {"revisions": [], "current": None, "count": 0}
    keys = column_keys(cells[max(headers, 1) - 1])
    revisions = [
        {k: (v.strip() or None) for k, v in zip(keys, row, strict=False)}
        for row in cells[max(headers, 1) :]
    ]
    current = next(
        (r.get("revision") for r in reversed(revisions) if r.get("revision")), None
    )
    return {"revisions": revisions, "current": current, "count": len(revisions)}


def already_used(letter: str) -> str:
    """The message for a revision letter already in the table."""
    return (
        f"Revision {letter!r} is already in the table: give the next letter or "
        "leave revision out (list_revisions shows them)."
    )


# ---- COM side ---------------------------------------------------------------------


def template_path(adapter: Any) -> str:
    """The installed revision table template.

    Raises:
        FileNotFoundError: When it can't be found.
    """
    from .com_utils import flag

    roots = []
    flag(adapter, adapter.swApp, "GetExecutablePath")
    exe = adapter._attempt(lambda: adapter.swApp.GetExecutablePath(), default=None)
    if exe:
        roots.append(str(exe))
    roots += sorted(glob.glob(r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS*"))
    for root in roots:
        candidate = os.path.join(root, TEMPLATE)
        if os.path.isfile(candidate):
            return candidate
    raise FileNotFoundError(
        "The revision table template (standard revision block.sldrevtbt) was not "
        "found under the SOLIDWORKS folder."
    )


def _current_sheet(adapter: Any) -> Any:
    from .com_utils import flag
    from .drawing_sheet import _sheet
    from .io import _sw_type_info

    sheet = _sw_type_info.flagged(_sheet(adapter), "ISheet")
    flag(adapter, sheet, "InsertRevisionTable2")
    return sheet


def read_table(adapter: Any, table: Any) -> dict[str, Any]:
    """A revision table's rows."""
    from .com_utils import flag
    from .io import _sw_type_info

    t = _sw_type_info.flagged(table, "ITableAnnotation")
    flag(adapter, t, "GetHeaderCount")
    rows = adapter._attempt(lambda: int(t.RowCount), default=0) or 0
    cols = adapter._attempt(lambda: int(t.ColumnCount), default=0) or 0
    headers = adapter._attempt(lambda: int(t.GetHeaderCount()), default=1) or 1
    cells = [
        [
            str(adapter._attempt(lambda r=r, c=c: t.Text(r, c), default="") or "")
            for c in range(cols)
        ]
        for r in range(rows)
    ]
    return rows_from(cells, headers)


def put_cell(adapter: Any, table: Any, row: int, col: int, text: str) -> None:
    """Write a cell (late binding cannot assign an indexed property)."""
    import pythoncom

    from .io import _sw_type_info

    ole = _sw_type_info.flagged(table, "ITableAnnotation")._oleobj_
    adapter._attempt(
        lambda: ole.Invoke(
            ole.GetIDsOfNames("Text"),
            0,
            pythoncom.DISPATCH_PROPERTYPUT,
            0,
            row,
            col,
            text,
        )
    )


class SolidWorksDrawingRevisionsMixin:
    """The current sheet's revision table."""

    currentModel: Any
    swApp: Any
    _attempt: Any
    _handle_com_operation: Any

    def _revision_op(self, operation: str, fn: Any) -> Any:
        return _dv.SolidWorksDrawingViewsMixin._drawing_op(self, operation, fn)

    async def list_revisions(self) -> Any:
        """See ``SolidWorksAdapter.list_revisions``."""

        def _list() -> dict[str, Any]:
            sheet = _current_sheet(self)
            table = self._attempt(lambda: sheet.RevisionTable, default=None)
            if table is None:
                return {"revisions": [], "current": None, "count": 0, "table": False}
            return {**read_table(self, table), "table": True}

        return self._revision_op("list_revisions", _list)

    async def add_revision(
        self,
        description: str,
        revision: str | None = None,
        date: str | None = None,
        approved: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_revision``."""
        from .simulation import _invalid

        try:
            request = revision_request(description, revision, date, approved)
        except ValueError as exc:
            return _invalid(str(exc))

        def _add() -> dict[str, Any]:
            from .com_utils import flag
            from .io import _sw_type_info

            sheet = _current_sheet(self)
            table = self._attempt(lambda: sheet.RevisionTable, default=None)
            created = table is None
            if created:
                template = template_path(self)
                table = self._attempt(
                    lambda: sheet.InsertRevisionTable2(
                        True, 0.0, 0.0, 1, template, 1, True
                    ),
                    default=None,
                )
                if table is None:
                    raise RuntimeError("SOLIDWORKS did not insert the revision table.")
            before = read_table(self, table)
            letter = request["revision"]
            if letter and any(
                (r.get("revision") or "").casefold() == letter.casefold()
                for r in before["revisions"]
            ):
                raise ValueError(already_used(letter))
            rt = _sw_type_info.flagged(table, "IRevisionTableAnnotation")
            flag(self, rt, "AddRevision", "GetRowNumberForId")
            ident = self._attempt(lambda: rt.AddRevision(letter or ""), default=None)
            row = (
                None
                if ident is None
                else self._attempt(
                    lambda: int(rt.GetRowNumberForId(ident)), default=None
                )
            )
            if row is None or row < 0:
                raise RuntimeError("SOLIDWORKS did not add the revision.")
            t = _sw_type_info.flagged(table, "ITableAnnotation")
            flag(self, t, "GetHeaderCount")
            headers = self._attempt(lambda: int(t.GetHeaderCount()), default=1) or 1
            titles = [
                str(self._attempt(lambda c=c: t.Text(headers - 1, c), default="") or "")
                for c in range(
                    self._attempt(lambda: int(t.ColumnCount), default=0) or 0
                )
            ]
            keys = column_keys(titles)
            for key in ("description", "date", "approved"):
                if request[key] and key in keys:
                    put_cell(self, table, row, keys.index(key), str(request[key]))
            after = read_table(self, table)
            if after["count"] != before["count"] + 1:
                raise RuntimeError("SOLIDWORKS did not add the revision.")
            return {
                **after,
                "added": after["revisions"][-1],  # rows append at the bottom
                "table_created": created,
            }

        return self._revision_op("add_revision", _add)
