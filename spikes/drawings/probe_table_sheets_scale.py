r"""Probe: a general table, sheet rename and reorder, and a scale body.

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\drawings\probe_table_sheets_scale.py <folder>

Part: a 20 x 10 x 30 mm box, ``IFeatureManager.InsertScale(1, True, 2, 2,
2)`` (about the origin, uniform x2): hand volume 6 000 -> 48 000 mm^3; then a
non-uniform (1, 2, 3) on a fresh box: 36 000.

Drawing: a second sheet added; ``IDrawingDoc.Sheet(name).SetName`` renames
sheet 2, ``ReorderSheets`` puts it first; ``GetSheetNames`` read.
``IModelDocExtension.InsertGeneralTableAnnotation(True, x, y, 1, "", 3, 2)``
on the sheet; ``Text(row, col)`` put through ``Invoke`` (a parameterised
property) and read back; ``RowCount`` / ``ColumnCount``.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import os
import sys

import pythoncom

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info

TEXT = 131108


def p(*a):
    print(*a, flush=True)


def tryp(label, fn):
    try:
        got = fn()
        p(label, got)
        return got
    except Exception as exc:  # noqa: BLE001
        p(label, "raised", repr(exc)[:300])
        return None


def template():
    found = sorted(glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT"))
    return found[-1] if found else None


async def box(a):
    assert (await a.create_part(template=template())).is_success
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(0, 0, 20, 10)).is_success
    assert (await a.exit_sketch()).is_success
    assert (await a.create_extrusion(ExtrusionParameters(depth=30))).is_success
    m = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
    flag(a, m, "GetTitle")
    return m


async def main(folder):
    os.makedirs(folder, exist_ok=True)
    a = PyWin32Adapter({})
    await a.connect()
    titles = []
    try:
        for factors in ((2, 2, 2), (1, 2, 3)):
            m = await box(a)
            titles.append(m.GetTitle())
            p("volume before", (await a.get_mass_properties()).data.volume)
            fm = m.FeatureManager
            flag(a, fm, "InsertScale")
            uniform = len(set(factors)) == 1
            feat = tryp(f"InsertScale {factors}", lambda: fm.InsertScale(1, uniform, *[float(f) for f in factors]))
            p("  name", a._attempt(lambda: feat.Name))
            p("volume after", (await a.get_mass_properties()).data.volume)

        assert (await a.create_drawing()).is_success
        d = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, d, "GetTitle")
        titles.insert(0, d.GetTitle())
        p("add sheet", (await a.add_sheet()).data["sheet"]["name"])
        drawing = _sw_type_info.flagged(a.currentModel, "IDrawingDoc")
        flag(a, drawing, "GetSheetNames", "ReorderSheets", "ActivateSheet")
        names = list(drawing.GetSheetNames())
        p("sheets", names)
        sheet = a._attempt(lambda: drawing.Sheet(names[1]))
        sheet = _sw_type_info.flagged(sheet, "ISheet")
        flag(a, sheet, "SetName", "GetName")
        tryp("SetName", lambda: sheet.SetName("Details"))
        p("sheets", list(drawing.GetSheetNames()))
        new_order = ["Details", names[0]]
        tryp("ReorderSheets", lambda: drawing.ReorderSheets(new_order))
        p("sheets", list(drawing.GetSheetNames()))

        ext = d.Extension
        flag(a, ext, "InsertGeneralTableAnnotation")
        table = tryp("InsertGeneralTableAnnotation", lambda: ext.InsertGeneralTableAnnotation(True, 0.05, 0.25, 1, "", 3, 2))
        if table is not None:
            table = _sw_type_info.flagged(table, "ITableAnnotation")
            p("rows", a._attempt(lambda: table.RowCount), "cols", a._attempt(lambda: table.ColumnCount))
            ole = table._oleobj_
            for r, c, text in ((0, 0, "Item"), (0, 1, "Qty"), (1, 0, "Bolt M6"), (1, 1, "4")):
                tryp(f"put {r},{c}", lambda: ole.Invoke(TEXT, 0, pythoncom.DISPATCH_PROPERTYPUT, 0, r, c, text))
            for r in range(3):
                p("row", r, [a._attempt(lambda c=c: ole.Invoke(TEXT, 0, pythoncom.DISPATCH_PROPERTYGET, 1, r, c)) for c in range(2)])
            an = a._attempt(lambda: table.GetAnnotation())
            p("annotation", an is not None)
    finally:
        if not os.environ.get("KEEP"):
            for t in titles:
                p("close", t, a._attempt(lambda t=t: a.swApp.CloseDoc(t), default="X"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
