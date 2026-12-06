r"""Probe: move, align and scale drawing views (add-view-layout, task 1.1).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\drawings\probe_view_layout.py

A 60 x 40 x 10 mm plate in a 1:1 drawing: a front view and a projected view
to its right. Each view's Position, outline and alignment are read before
and after moving, aligning and rescaling. Only documents the probe opened
are closed, without saving.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import os
import tempfile

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import drawing_views as dv
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info

SCRATCH = os.path.join(tempfile.gettempdir(), "sw_probe_layout")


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
    except Exception as exc:  # noqa: BLE001
        p(label, "raised", repr(exc)[:300])
        return None


def put(obj, name, values):
    import pythoncom
    import win32com.client as w

    disp = obj._oleobj_
    dispid = disp.GetIDsOfNames(name)
    arr = w.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, list(values))
    return disp.Invoke(dispid, 0, pythoncom.DISPATCH_PROPERTYPUT, 0, arr)


def show(a, name, label):
    v = dv.view(a, name)
    flag(a, v, "GetAlignment", "GetOutline")
    info = dv.read(a, v)
    pos = a._attempt(lambda: [round(c * 1000, 3) for c in v.Position])
    p(f"[{label}] {name}: Position {pos} centre {info['position_mm']} outline {info['outline_mm']} "
      f"scale {info['scale']} align {a._attempt(lambda: v.GetAlignment())} "
      f"usesheet {a._attempt(lambda: v.UseSheetScale)}")
    return v


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    try:
        os.makedirs(SCRATCH, exist_ok=True)
        path = os.path.join(SCRATCH, "layout_plate.SLDPRT")
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(0, 0, 60, 40)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=10))).is_success
        assert (await a.save_file(path)).is_success
        assert (await a.create_drawing()).is_success
        r = await a.create_drawing_view(
            {"model_path": path, "orientation": "front", "position_x": 120, "position_y": 150}
        )
        await a.set_sheet_scale(1, 1)
        front = r.data["name"]
        r2 = await a.create_projected_view(front, "right")
        p("projected", r2.is_success, r2.error)
        right = r2.data["name"]
        r3 = await a.create_projected_view(front, "below")
        below = r3.data["name"]
        for n in (front, right, below):
            show(a, n, "start")

        fv = show(a, front, "front")
        tryp("set front Position (0.100, 0.160)", lambda: put(fv, "Position", (0.100, 0.160)))
        dv._model(a).GraphicsRedraw2() if False else None
        for n in (front, right, below):
            show(a, n, "after moving front")

        rv = show(a, right, "right")
        tryp("set right Position (0.230, 0.100) aligned", lambda: put(rv, "Position", (0.230, 0.100)))
        show(a, right, "after moving aligned right")
        flag(a, rv, "RemoveAlignment", "AlignHorizontalTo", "AlignWithView", "AlignVerticalTo")
        tryp("RemoveAlignment", lambda: rv.RemoveAlignment())
        tryp("set right Position (0.230, 0.100) free", lambda: put(rv, "Position", (0.230, 0.100)))
        show(a, right, "after free move")
        tryp(f"AlignHorizontalTo({front!r})", lambda: rv.AlignHorizontalTo(front))
        show(a, right, "after AlignHorizontalTo")
        tryp("RemoveAlignment", lambda: rv.RemoveAlignment())
        tryp("set right Position (0.230, 0.090) free", lambda: put(rv, "Position", (0.250, 0.060)))
        for t in (0, 1, 2, 3, 4, 5):
            tryp(f"AlignWithView({t}, front)", lambda t=t: rv.AlignWithView(t, fv))
            show(a, right, f"after AlignWithView {t}")
            tryp("RemoveAlignment", lambda: rv.RemoveAlignment())
            tryp("set right Position back", lambda: put(rv, "Position", (0.250, 0.060)))

        bv = show(a, below, "below")
        tryp("UseSheetScale = False", lambda: setattr(bv, "UseSheetScale", False))
        tryp("ScaleRatio = (2, 1)", lambda: put(bv, "ScaleRatio", (2.0, 1.0)))
        show(a, below, "after scale 2:1")
        tryp("ScaleDecimal = 0.5", lambda: setattr(bv, "ScaleDecimal", 0.5))
        show(a, below, "after ScaleDecimal 0.5")
        tryp("UseSheetScale = True", lambda: setattr(bv, "UseSheetScale", True))
        show(a, below, "after UseSheetScale True")
        flag(a, dv._model(a), "EditRebuild3")
        tryp("EditRebuild3", lambda: dv._model(a).EditRebuild3())
        for n in (front, right, below):
            show(a, n, "end")
    finally:
        docs = a._attempt(lambda: a.swApp.GetDocuments(), default=None) or []
        for doc in docs:
            d = _sw_type_info.flagged(doc, "IModelDoc2")
            flag(a, d, "GetTitle")
            t = a._attempt(lambda d=d: d.GetTitle())
            if t and ("layout_plate" in t or t.startswith("Draw")):
                p("close", t, a._attempt(lambda t=t: a.swApp.CloseDoc(t), default="X"))
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
