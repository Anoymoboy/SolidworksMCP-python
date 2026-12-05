r"""Probe: revision tables (add-revision-tables, task 1.1).

One case per process, in process through the adapter:

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\drawings\probe_revisions.py <case>

A new empty drawing; only documents the probe opened are closed, without
saving.

Cases: table, add.
"""

# ruff: noqa: B023 - each lambda runs at once, inside its own loop pass

from __future__ import annotations

import asyncio
import glob
import sys

import pythoncom

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import drawing_sheet as ds
from solidworks_mcp.adapters.solidworks import drawing_views as dv
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info

CASES = ("table", "add")
TEMPLATE = glob.glob(
    r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\lang\english\standard revision block.sldrevtbt"
)


def p(*a):
    print(*a, flush=True)


def tryp(label, fn):
    try:
        got = fn()
        p(label, got)
        return got
    except Exception as exc:  # noqa: BLE001 - a probe reports every failure
        p(label, "raised", repr(exc)[:300])
        return None


def cells(a, table, label):
    t = _sw_type_info.flagged(table, "ITableAnnotation")
    flag(a, t, "GetHeaderCount", "GetColumnTitle2")
    rows = a._attempt(lambda: t.RowCount)
    cols = a._attempt(lambda: t.ColumnCount)
    p(
        f"[{label}] rows",
        rows,
        "cols",
        cols,
        "headers",
        a._attempt(lambda: t.GetHeaderCount()),
    )
    for r in range(rows or 0):
        p("   ", r, [a._attempt(lambda c=c: t.Text(r, c)) for c in range(cols or 0)])
    return t


def put(t, r, c, text):
    ole = t._oleobj_
    return ole.Invoke(
        ole.GetIDsOfNames("Text"), 0, pythoncom.DISPATCH_PROPERTYPUT, 0, r, c, text
    )


def revision_property(a):
    m = dv._model(a)
    mgr = a._attempt(lambda: m.Extension.CustomPropertyManager(""))
    flag(a, mgr, "Get6")
    return a._attempt(lambda: mgr.Get6("Revision", False, "", "", False, False))


async def setup(a):
    assert (await a.create_drawing()).is_success
    p("template", TEMPLATE)
    sheet = ds._sheet(a)
    sheet = _sw_type_info.flagged(sheet, "ISheet")
    flag(a, sheet, "InsertRevisionTable2")
    p("RevisionTable before", a._attempt(lambda: sheet.RevisionTable))
    table = tryp(
        "InsertRevisionTable2",
        lambda: sheet.InsertRevisionTable2(True, 0.0, 0.0, 1, TEMPLATE[0], 1, True),
    )
    p("RevisionTable after", a._attempt(lambda: sheet.RevisionTable))
    return sheet, table


async def case_table(a):
    sheet, table = await setup(a)
    if table is not None:
        cells(a, table, "empty table")
        rt = _sw_type_info.flagged(table, "IRevisionTableAnnotation")
        p("CurrentRevision", a._attempt(lambda: rt.CurrentRevision))


async def case_add(a):
    sheet, table = await setup(a)
    rt = _sw_type_info.flagged(table, "IRevisionTableAnnotation")
    flag(
        a,
        rt,
        "AddRevision",
        "GetRowNumberForId",
        "GetIdForRowNumber",
        "GetRevisionForId",
    )
    first = tryp("AddRevision('A')", lambda: rt.AddRevision("A"))
    t = cells(a, table, "after A")
    row = tryp("GetRowNumberForId", lambda: rt.GetRowNumberForId(first))
    if row is not None:
        tryp("put DESCRIPTION", lambda: put(t, row, 2, "Initial release"))
    second = tryp("AddRevision('')", lambda: rt.AddRevision(""))
    third = tryp("AddRevision('B')", lambda: rt.AddRevision("B"))
    p("ids", first, second, third)
    cells(a, table, "after B")
    p("CurrentRevision", a._attempt(lambda: rt.CurrentRevision))
    p("Revision property", revision_property(a))
    table2 = a._attempt(lambda: sheet.RevisionTable)
    p("sheet.RevisionTable again", table2 is not None)
    dup = tryp("AddRevision('B') again", lambda: rt.AddRevision("B"))
    p("dup id", dup)
    cells(a, table, "after dup")


def open_titles(a):
    docs = a._attempt(lambda: a.swApp.GetDocuments(), default=None) or []
    titles = []
    for doc in docs:
        doc = _sw_type_info.flagged(doc, "IModelDoc2")
        flag(a, doc, "GetTitle")
        title = a._attempt(lambda d=doc: d.GetTitle())
        if title:
            titles.append(str(title))
    return titles


async def main(case):
    a = PyWin32Adapter({})
    await a.connect()
    before = set(open_titles(a))
    p("already open (left alone)", sorted(before))
    try:
        await globals()[f"case_{case}"](a)
    finally:
        for title in open_titles(a):
            if title not in before:
                p(
                    "close",
                    title,
                    a._attempt(lambda t=title: a.swApp.CloseDoc(t), default="X"),
                )
        await a.disconnect()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(f"usage: probe_revisions.py {{{'|'.join(CASES)}}}")
    asyncio.run(main(sys.argv[1]))
