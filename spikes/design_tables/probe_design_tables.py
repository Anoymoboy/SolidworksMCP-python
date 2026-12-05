r"""Probe: design tables (add-design-tables, task 1.1).

One case per process, in process through the adapter:

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\design_tables\probe_design_tables.py <case>

A 60 x 40 mm rectangle on the Front Plane extruded 10 mm (24 000 mm3; the
depth is ``D1@Boss-Extrude1``) is built with the adapter's own tools; the
design table calls are made raw and printed as SOLIDWORKS returns them. Only
documents the probe opened are closed, without saving.

Cases: new, fill, excel, edit, delete.
"""

from __future__ import annotations

import asyncio
import glob
import os
import sys
import tempfile

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info

CASES = ("new", "fill", "excel", "edit", "delete")
DEPTH = "D1@Boss-Extrude1"
SCRATCH = os.path.join(tempfile.gettempdir(), "sw_probe_design_tables")


def p(*a):
    print(*a, flush=True)


def template():
    found = sorted(glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT"))
    return found[-1] if found else None


def tryp(label, fn):
    try:
        got = fn()
        p(label, got)
        return got
    except Exception as exc:  # noqa: BLE001 - a probe reports every failure
        p(label, "raised", repr(exc)[:300])
        return None


def model(a):
    m = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
    flag(
        a,
        m,
        "InsertFamilyTableNew",
        "InsertFamilyTableOpen",
        "InsertFamilyTableEdit",
        "CloseFamilyTable",
        "GetDesignTable",
        "DeleteDesignTable",
        "GetConfigurationNames",
        "ShowConfiguration2",
        "EditRebuild3",
        "Parameter",
    )
    return m


def table(a):
    t = a._attempt(lambda: model(a).GetDesignTable(), default=None)
    if t is None:
        return None
    t = _sw_type_info.flagged(t, "IDesignTable")
    flag(
        a,
        t,
        "Attach",
        "Detach",
        "GetRowCount",
        "GetColumnCount",
        "GetTotalRowCount",
        "GetTotalColumnCount",
        "GetHeaderText",
        "GetEntryText",
        "SetEntryText",
        "AddRow",
        "UpdateTable",
        "UpdateModel",
        "GetTitle",
        "IsActive",
        "GetStartRowNumber",
        "GetStartColumnNumber",
    )
    return t


def dump(a, label):
    t = table(a)
    p(f"[{label}] table", t is not None)
    if t is None:
        return
    tryp("  Attach", lambda: t.Attach())
    rows = tryp("  GetRowCount", lambda: t.GetRowCount())
    cols = tryp("  GetColumnCount", lambda: t.GetColumnCount())
    tryp("  GetTotalRowCount", lambda: t.GetTotalRowCount())
    tryp("  GetTotalColumnCount", lambda: t.GetTotalColumnCount())
    tryp("  GetStartRowNumber", lambda: t.GetStartRowNumber())
    tryp("  GetStartColumnNumber", lambda: t.GetStartColumnNumber())
    tryp("  GetTitle", lambda: t.GetTitle())
    tryp("  Updatable", lambda: t.Updatable)
    tryp("  AutoAddNewConfigs", lambda: t.AutoAddNewConfigs)
    tryp("  LinkToFile", lambda: t.LinkToFile)
    tryp("  FileName", lambda: t.FileName)
    for c in range(0, (cols or 0) + 1):
        tryp(f"  GetHeaderText({c})", lambda c=c: t.GetHeaderText(c))
    for r in range(0, (rows or 0) + 1):
        cells = []
        for c in range(0, (cols or 0) + 1):
            cells.append(a._attempt(lambda r=r, c=c: t.GetEntryText(r, c), default="!"))
        p(f"  row {r}:", cells)
    tryp("  Detach", lambda: t.Detach())


async def volume(a):
    r = await a.get_body_mass_properties()
    return round(sum(b.get("volume_mm3") or 0 for b in (r.data or {}).get("bodies", [])), 2)


async def state(a, label):
    m = model(a)
    names = a._attempt(lambda: list(m.GetConfigurationNames() or []), default=None)
    p(f"[{label}] configurations {names}")
    for name in names or []:
        a._attempt(lambda n=name: m.ShowConfiguration2(n))
        d = a._attempt(lambda: _sw_type_info.flagged(m.Parameter(DEPTH), "IDimension"))
        p(f"   {name}: depth {a._attempt(lambda: round(d.SystemValue * 1000, 4))} mm, volume {await volume(a)}")


async def block(a):
    assert (await a.create_part(template=template())).is_success
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(0, 0, 60, 40)).is_success
    assert (await a.exit_sketch()).is_success
    r = await a.create_extrusion(ExtrusionParameters(depth=10))
    assert r.is_success, r.error


async def case_new(a):
    await block(a)
    m = model(a)
    got = tryp("InsertFamilyTableNew", lambda: m.InsertFamilyTableNew())
    p("  returned", type(got).__name__)
    dump(a, "after new")
    tryp("CloseFamilyTable", lambda: m.CloseFamilyTable())
    dump(a, "after close")
    await state(a, "configs")


async def _fill(a, t):
    tryp("  Attach", lambda: t.Attach())
    tryp("  SetEntryText(0, 1, DEPTH)", lambda: t.SetEntryText(0, 1, DEPTH))
    for r, (name, value) in enumerate((("Short", "10"), ("Medium", "20"), ("Long", "30")), start=1):
        tryp(f"  SetEntryText({r}, 0, {name})", lambda r=r, n=name: t.SetEntryText(r, 0, n))
        tryp(f"  SetEntryText({r}, 1, {value})", lambda r=r, v=value: t.SetEntryText(r, 1, v))
    tryp("  header 1 now", lambda: t.GetHeaderText(1))
    tryp("  AutoAddNewConfigs = True", lambda: setattr(t, "AutoAddNewConfigs", True))
    tryp("  Updatable", lambda: t.Updatable)
    tryp("  UpdateModel", lambda: t.UpdateModel())
    tryp("  Detach", lambda: t.Detach())


async def case_fill(a):
    await block(a)
    m = model(a)
    tryp("InsertFamilyTableNew", lambda: m.InsertFamilyTableNew())
    tryp("CloseFamilyTable", lambda: m.CloseFamilyTable())
    t = table(a)
    p("table", t is not None)
    if t is not None:
        await _fill(a, t)
    m.EditRebuild3()
    dump(a, "after fill")
    await state(a, "configs")


def write_workbook(path, rows):
    import win32com.client as w

    xl = w.DispatchEx("Excel.Application")
    xl.Visible = False
    xl.DisplayAlerts = False
    try:
        wb = xl.Workbooks.Add()
        ws = wb.Worksheets(1)
        ws.Cells(1, 1).Value = "Design Table for: probe"
        ws.Cells(2, 2).Value = DEPTH
        for i, (name, value) in enumerate(rows):
            ws.Cells(3 + i, 1).Value = name
            ws.Cells(3 + i, 2).Value = value
        wb.SaveAs(path, 56)  # xlExcel8 (.xls)
        wb.Close(False)
    finally:
        xl.Quit()


async def case_excel(a):
    os.makedirs(SCRATCH, exist_ok=True)
    path = os.path.join(SCRATCH, "probe_table.xls")
    if os.path.exists(path):
        os.remove(path)
    tryp("write workbook", lambda: write_workbook(path, [("Short", 10), ("Medium", 20), ("Long", 30)]))
    p("  exists", os.path.exists(path))
    await block(a)
    m = model(a)
    tryp("InsertFamilyTableOpen", lambda: m.InsertFamilyTableOpen(path))
    tryp("CloseFamilyTable", lambda: m.CloseFamilyTable())
    m.EditRebuild3()
    dump(a, "after open")
    await state(a, "configs")


async def case_edit(a):
    await case_excel(a)
    t = table(a)
    if t is None:
        return
    tryp("Attach", lambda: t.Attach())
    rows = a._attempt(lambda: t.GetRowCount(), default=0)
    for r in range(0, rows + 1):
        if a._attempt(lambda r=r: t.GetEntryText(r, 0)) == "Long":
            tryp(f"  SetEntryText({r}, 1, 40)", lambda r=r: t.SetEntryText(r, 1, "40"))
    tryp("  AddRow XL", lambda: t.AddRow(["XL", "50"]))
    tryp("  AddRow Bad", lambda: t.AddRow(["Bad", "abc"]))
    tryp("  UpdateModel", lambda: t.UpdateModel())
    tryp("  Detach", lambda: t.Detach())
    model(a).EditRebuild3()
    dump(a, "after edit")
    await state(a, "configs after edit")


async def case_delete(a):
    await case_excel(a)
    tryp("DeleteDesignTable", lambda: model(a).DeleteDesignTable())
    p("table after delete", table(a) is not None)
    await state(a, "configs after delete")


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
                p("close", title, a._attempt(lambda t=title: a.swApp.CloseDoc(t), default="X"))
        await a.disconnect()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(f"usage: probe_design_tables.py {{{'|'.join(CASES)}}}")
    asyncio.run(main(sys.argv[1]))
