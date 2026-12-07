r"""Probe: weld symbols, datum targets and layers (add-drawing-annotations-2).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\drawings\probe_weld_datum_layers.py <folder>

The 60 x 40 x 10 mm plate with an r 5 mm hole; a 1:1 drawing with its front
view. The top edge (model (30, 40, 10)) picked through the dimension tools'
edge selection, then:

- ``IModelDoc2.InsertWeldSymbol3`` -> ``IWeldSymbol.SetText(True, "5",
  "<AWLD-FILL>", "50", "", 0)``, ``GetText`` 0..9 read, the view's
  ``GetWeldSymbolCount``;
- the bottom edge, ``InsertDatumTargetSymbol("A1", ...)``, the view's
  ``GetDatumTargetSymCount``;
- ``GetLayerManager``: ``AddLayer("Welds", "weld notes", 255, 0, 0)``,
  ``GetLayerList``, ``GetLayer("Welds")`` read, ``SetCurrentLayer``.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import os
import sys

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import drawing_views as dv
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info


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
    a = PyWin32Adapter({})
    await a.connect()
    titles = []
    try:
        path = os.path.join(folder, "weld_plate.SLDPRT")
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(0, 0, 60, 40)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=10))).is_success
        assert (await a.save_file(path)).is_success
        m = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, m, "GetTitle")
        titles.append(m.GetTitle())
        assert (await a.create_drawing()).is_success
        d = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, d, "GetTitle")
        titles.insert(0, d.GetTitle())
        r = await a.create_drawing_view({"model_path": path, "orientation": "front", "position_x": 150, "position_y": 150})
        p("view", r.is_success, r.error)
        p("scale", (await a.set_sheet_scale(1, 1)).is_success)
        name = dv.names(a)[0]

        def probe():
            frame = a._view_frame(name)
            found = frame["view"]
            v = _sw_type_info.flagged(found, "IView")
            flag(a, v, "GetWeldSymbolCount", "GetDatumTargetSymCount", "GetWeldSymbols")
            model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
            flag(a, model, "InsertWeldSymbol3", "InsertDatumTargetSymbol", "GetLayerManager", "ClearSelection2")

            p("welds before", a._attempt(lambda: v.GetWeldSymbolCount()))
            p("selected", a._select_points(frame, [[30, 40, 10]]))
            weld = tryp("InsertWeldSymbol3", lambda: model.InsertWeldSymbol3())
            if weld is not None:
                weld = _sw_type_info.flagged(weld, "IWeldSymbol")
                flag(a, weld, "SetText", "GetText", "SetFieldWeld", "GetFieldWeld", "SetPeripheral", "GetPeripheral", "GetAnnotation")
                tryp("SetText", lambda: weld.SetText(True, "5", "<AWLD-FILL>", "50", "", 0))
                tryp("SetFieldWeld", lambda: weld.SetFieldWeld(True))
                tryp("SetPeripheral", lambda: weld.SetPeripheral(True))
                for i in range(12):
                    p("  GetText", i, a._attempt(lambda i=i: weld.GetText(i)))
                p("  field", a._attempt(lambda: weld.GetFieldWeld()), "all round", a._attempt(lambda: weld.GetPeripheral()))
                an = a._attempt(lambda: weld.GetAnnotation())
                p("  annotation", an is not None)
            model.ClearSelection2(True)
            p("welds after", a._attempt(lambda: v.GetWeldSymbolCount()))

            p("targets before", a._attempt(lambda: v.GetDatumTargetSymCount()))
            p("selected", a._select_points(frame, [[30, 0, 10]]))
            ok = tryp("InsertDatumTargetSymbol", lambda: model.InsertDatumTargetSymbol("A1", "", "", 0, False, 0.0, 0.0, "", "", True, 1, 0, False, False, True))
            model.ClearSelection2(True)
            p("targets after", a._attempt(lambda: v.GetDatumTargetSymCount()))
            syms = a._attempt(lambda: v.GetDatumTargetSyms()) or ()
            for s in syms:
                s = _sw_type_info.flagged(s, "IDatumTargetSym")
                flag(a, s, "GetDatum", "GetAreaStyle", "GetTargetAreaSize")
                p("  datum", tryp("", lambda: s.GetDatum(0)), tryp("", lambda: s.GetDatum(1)))

            mgr = tryp("GetLayerManager", lambda: model.GetLayerManager())
            if mgr is not None:
                mgr = _sw_type_info.flagged(mgr, "ILayerMgr")
                flag(a, mgr, "AddLayer", "GetLayerList", "GetLayer", "SetCurrentLayer", "GetCurrentLayer", "GetCount", "DeleteLayer")
                p("  count", a._attempt(lambda: mgr.GetCount()), "list", a._attempt(lambda: mgr.GetLayerList()))
                tryp("  AddLayer", lambda: mgr.AddLayer("Welds", "weld notes", 255, 0, 0))
                p("  list", a._attempt(lambda: mgr.GetLayerList()), "current", a._attempt(lambda: mgr.GetCurrentLayer()))
                layer = tryp("  GetLayer", lambda: mgr.GetLayer("Welds"))
                if layer is not None:
                    layer = _sw_type_info.flagged(layer, "ILayer")
                    for n in ("Name", "Description", "Color", "Style", "Width", "Visible", "Printable"):
                        p("    ", n, a._attempt(lambda n=n: getattr(layer, n)))
                    tryp("  hide", lambda: setattr(layer, "Visible", False))
                    p("    visible now", a._attempt(lambda: layer.Visible))
                tryp("  SetCurrentLayer", lambda: mgr.SetCurrentLayer("Welds"))
                p("  current", a._attempt(lambda: mgr.GetCurrentLayer()))
                tryp("  AddLayer dup", lambda: mgr.AddLayer("Welds", "again", 0, 0, 0))

        r = a._handle_com_operation("probe", probe)
        p("probe", r.is_success, r.error)
    finally:
        if not os.environ.get("KEEP"):
            for t in titles:
                p("close", t, a._attempt(lambda t=t: a.swApp.CloseDoc(t), default="X"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
