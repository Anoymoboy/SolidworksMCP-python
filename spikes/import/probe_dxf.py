r"""Probe: import a DXF into a part sketch (add-dxf-import).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\import\probe_dxf.py <folder>

A DXF R12 written here: a 60 x 40 mm rectangle (four LINEs) and an r 5 mm
CIRCLE at (30, 20), $INSUNITS 4 (mm). ``ISldWorks.GetImportFileData`` ->
``IImportDxfDwgData``: its properties read, ``ImportMethod`` 2 (part sketch),
``LengthUnit`` and ``DocumentTemplate`` set; ``LoadFile4(path, "", data,
err)``; the new document's type, features and sketch segments read.

Hand: 4 lines and 1 circle; a 60 x 40 mm box.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import os
import sys

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _byref_int, _sw_type_info

END_OF_FILE = "E" + "OF"


def dxf(entities: str) -> str:
    head = "0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n4\n0\nENDSEC\n"
    return head + "0\nSECTION\n2\nENTITIES\n" + entities + "0\nENDSEC\n0\n" + END_OF_FILE + "\n"


def line(x1, y1, x2, y2):
    return f"0\nLINE\n8\n0\n10\n{x1}\n20\n{y1}\n30\n0\n11\n{x2}\n21\n{y2}\n31\n0\n"


def circle(x, y, r):
    return f"0\nCIRCLE\n8\n0\n10\n{x}\n20\n{y}\n30\n0\n40\n{r}\n"


def put(obj, dispid, *args):
    import pythoncom

    return obj._oleobj_.Invoke(dispid, 0, pythoncom.DISPATCH_PROPERTYPUT, 0, *args)


def get(obj, dispid, *args):
    import pythoncom

    return obj._oleobj_.Invoke(dispid, 0, pythoncom.DISPATCH_PROPERTYGET, 1, *args)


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


async def main(folder):
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "plate.dxf")
    body = (
        line(0, 0, 60, 0) + line(60, 0, 60, 40) + line(60, 40, 0, 40) + line(0, 40, 0, 0)
        + circle(30, 20, 5)
    )
    with open(path, "w", newline="\r\n") as f:
        f.write(dxf(body))
    a = PyWin32Adapter({})
    await a.connect()
    title = None
    try:
        app = a.swApp
        flag(a, app, "GetImportFileData", "LoadFile4")
        data = tryp("GetImportFileData", lambda: app.GetImportFileData(path))
        data = _sw_type_info.flagged(data, "IImportDxfDwgData")
        sheet = os.environ.get("SHEET", "")
        p("  method", tryp("", lambda: get(data, 1, sheet)), "unit", tryp("", lambda: get(data, 2, sheet)))
        tryp("put method 2", lambda: put(data, 1, sheet, 2))
        tryp("put unit", lambda: put(data, 2, sheet, int(os.environ.get("UNIT", "0"))))
        p("  method now", tryp("", lambda: get(data, 1, sheet)), "unit", tryp("", lambda: get(data, 2, sheet)))
        tryp("set template", lambda: setattr(data, "DocumentTemplate", template()))

        err = _byref_int()
        doc = tryp("LoadFile4", lambda: app.LoadFile4(path, "", data, err))
        p("err", getattr(err, "value", err))
        if doc is None:
            return
        doc = _sw_type_info.flagged(doc, "IModelDoc2")
        flag(a, doc, "GetTitle", "GetType", "FirstFeature")
        title = doc.GetTitle()
        p("title", title, "type", doc.GetType())
        f = doc.FirstFeature()
        while f is not None:
            f = _sw_type_info.flagged(f, "IFeature")
            flag(a, f, "GetTypeName2", "GetSpecificFeature2", "GetNextFeature")
            kind = f.GetTypeName2()
            p("  feature", f.Name, kind)
            if kind in ("ProfileFeature", "3DProfileFeature"):
                sk = _sw_type_info.flagged(f.GetSpecificFeature2(), "ISketch")
                flag(a, sk, "GetSketchSegments")
                segs = sk.GetSketchSegments() or ()
                kinds = {}
                for s in segs:
                    s = _sw_type_info.flagged(s, "ISketchSegment")
                    flag(a, s, "GetType", "GetLength")
                    t = s.GetType()
                    kinds[t] = kinds.get(t, 0) + 1
                p("sketch", f.Name, "segments", kinds)
            f = f.GetNextFeature()
    finally:
        if title and not os.environ.get("KEEP"):
            p("close", a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
