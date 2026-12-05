r"""Probe: design tables (add-design-tables, task 1.1).

One case per process, in process through the adapter:

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\design_tables\probe_design_tables.py <case>

A 60 x 40 mm rectangle on the Front Plane extruded 10 mm (24 000 mm3; the
depth is ``D1@Boss-Extrude1``) is built with the adapter's own tools; the
design table calls are made raw and printed as SOLIDWORKS returns them. Only
documents the probe opened are closed, without saving.

Cases: new, fill, excel, edit, delete, sheet (cells written into
IDesignTable.Worksheet), sheetedit, sheetdelete, sheetdelete2 (select the
table feature and DeleteSelection2).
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

CASES = ("new", "fill", "excel", "edit", "delete", "sheet", "sheetedit", "sheetdelete", "sheetdelete2")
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
        "EditTable2",
        "GetEntryValue",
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


async def case_sheet(a):
    await block(a)
    m = model(a)
    tryp("InsertFamilyTableNew", lambda: m.InsertFamilyTableNew())
    t = table(a)
    p("table", t is not None)
    ws = tryp("Worksheet (as inserted)", lambda: t.Worksheet)
    if ws is None:
        tryp("EditTable2(False)", lambda: t.EditTable2(False))
        ws = tryp("Worksheet (editing)", lambda: t.Worksheet)
    if ws is not None:
        tryp("  A1", lambda: ws.Cells(1, 1).Value)
        tryp("  A2", lambda: ws.Cells(2, 1).Value)
        tryp("  B2 before", lambda: ws.Cells(2, 2).Value)
        tryp("  A3 before", lambda: ws.Cells(3, 1).Value)
        tryp("  B3 before", lambda: ws.Cells(3, 2).Value)
        tryp("  set B2", lambda: setattr(ws.Cells(2, 2), "Value", DEPTH))
        for i, (name, value) in enumerate((("Short", 10), ("Medium", 20), ("Long", 30))):
            tryp(f"  set A{3 + i}", lambda i=i, n=name: setattr(ws.Cells(3 + i, 1), "Value", n))
            tryp(f"  set B{3 + i}", lambda i=i, v=value: setattr(ws.Cells(3 + i, 2), "Value", v))
    tryp("CloseFamilyTable", lambda: m.CloseFamilyTable())
    tryp("EditRebuild3", lambda: m.EditRebuild3())
    dump(a, "after sheet")
    t = table(a)
    if t is not None:
        tryp("  Attach", lambda: t.Attach())
        for r in range(0, 6):
            p(f"  values row {r}:", [a._attempt(lambda r=r, c=c: t.GetEntryValue(r, c), default="!") for c in range(0, 3)])
        tryp("  Detach", lambda: t.Detach())
    await state(a, "configs")


async def case_sheetedit(a):
    await case_sheet(a)
    m = model(a)
    t = table(a)
    tryp("EditTable2(False)", lambda: t.EditTable2(False))
    ws = tryp("Worksheet", lambda: t.Worksheet)
    tryp("  A5", lambda: ws.Cells(5, 1).Value)
    tryp("  set B5 = 40 (Long)", lambda: setattr(ws.Cells(5, 2), "Value", 40))
    tryp("  set A6 = XL", lambda: setattr(ws.Cells(6, 1), "Value", "XL"))
    tryp("  set B6 = 50", lambda: setattr(ws.Cells(6, 2), "Value", 50))
    tryp("CloseFamilyTable", lambda: m.CloseFamilyTable())
    tryp("EditRebuild3", lambda: m.EditRebuild3())
    await state(a, "configs after edit")
    t = table(a)
    tryp("EditTable2(False)", lambda: t.EditTable2(False))
    ws = t.Worksheet
    tryp("  clear row 4 (Medium)", lambda: ws.Rows(4).Delete())
    tryp("CloseFamilyTable", lambda: m.CloseFamilyTable())
    tryp("EditRebuild3", lambda: m.EditRebuild3())
    await state(a, "configs after removing Medium's row")


async def case_sheetdelete(a):
    await case_sheet(a)
    tryp("DeleteDesignTable", lambda: model(a).DeleteDesignTable())
    p("table after delete", table(a) is not None)
    await state(a, "configs after delete")


def features(a):
    m = model(a)
    flag(a, m, "FirstFeature")
    out = []
    f = a._attempt(lambda: m.FirstFeature())
    while f is not None:
        f = _sw_type_info.flagged(f, "IFeature")
        flag(a, f, "GetTypeName2", "GetNextFeature", "GetFirstSubFeature", "GetNextSubFeature", "Select2")
        out.append((a._attempt(lambda f=f: f.Name), a._attempt(lambda f=f: f.GetTypeName2()), f))
        sub = a._attempt(lambda f=f: f.GetFirstSubFeature())
        while sub is not None:
            sub = _sw_type_info.flagged(sub, "IFeature")
            flag(a, sub, "GetTypeName2", "GetNextSubFeature", "Select2")
            out.append(("  " + str(a._attempt(lambda s=sub: s.Name)), a._attempt(lambda s=sub: s.GetTypeName2()), sub))
            sub = a._attempt(lambda s=sub: s.GetNextSubFeature())
        f = a._attempt(lambda f=f: f.GetNextFeature())
    return out


async def case_sheetdelete2(a):
    await case_sheet(a)
    found = features(a)
    target = next((f for n, k, f in found if "DesignTable" in str(k) or "Design Table" in str(n)), None)
    p("design table feature", target is not None)
    m = model(a)
    flag(a, m, "ClearSelection2")
    m.ClearSelection2(True)
    tryp("Select2", lambda: target.Select2(False, 0))
    flag(a, m.Extension, "DeleteSelection2")
    tryp("DeleteSelection2(0)", lambda: m.Extension.DeleteSelection2(0))
    p("table after delete", table(a) is not None)
    p("design table features left", [n for n, k, _ in features(a) if k == "DesignTableFeature"])
    t = table(a)
    if t is not None:
        tryp("  stale table Attach", lambda: t.Attach())
        tryp("  stale table GetRowCount", lambda: t.GetRowCount())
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
