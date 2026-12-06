r"""Probe: surface finish symbols (add-surface-finish, task 1.1).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\drawings\probe_surface_finish.py

A 60 x 40 x 10 mm plate in a 1:1 drawing with a front view; a symbol is put
on the plate's top edge (model point 30, 40, 10) with the edge selected, and
one with nothing selected; each is read back from the view's annotations.
Only documents the probe opened are closed, without saving.
"""

# ruff: noqa: B023 - each lambda runs at once, inside its own loop pass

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

SCRATCH = os.path.join(tempfile.gettempdir(), "sw_probe_finish")


def p(*a):
    print(*a, flush=True)


def template():
    found = sorted(
        glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT")
    )
    return found[-1] if found else None


def tryp(label, fn):
    try:
        got = fn()
        p(label, got)
        return got
    except Exception as exc:  # noqa: BLE001 - a probe reports every failure
        p(label, "raised", repr(exc)[:300])
        return None


def symbols(a, view, label):
    flag(a, view, "GetAnnotations")
    anns = a._attempt(lambda: list(view.GetAnnotations() or []), default=[])
    p(f"[{label}] {len(anns)} annotations")
    for ann in anns:
        ann = _sw_type_info.flagged(ann, "IAnnotation")
        flag(
            a,
            ann,
            "GetType",
            "GetSpecificAnnotation",
            "GetPosition",
            "IsDangling",
            "GetAttachedEntityTypes",
        )
        kind = a._attempt(lambda: ann.GetType())
        if kind != 7:
            continue
        sym = _sw_type_info.flagged(ann.GetSpecificAnnotation(), "ISFSymbol")
        flag(
            a,
            sym,
            "GetSymbol",
            "GetText",
            "GetTextCount",
            "GetTextAtIndex",
            "IsAttached",
            "GetDirectionOfLay",
            "GetLeaderCount",
        )
        texts = {i: a._attempt(lambda i=i: sym.GetText(i)) for i in range(0, 12)}
        p(
            "   symbol",
            a._attempt(lambda: sym.GetSymbol()),
            "attached",
            a._attempt(lambda: sym.IsAttached()),
            "lay",
            a._attempt(lambda: sym.GetDirectionOfLay()),
            "leaders",
            a._attempt(lambda: sym.GetLeaderCount()),
            "position",
            a._attempt(lambda: [round(v * 1000, 2) for v in ann.GetPosition()]),
            "dangling",
            a._attempt(lambda: ann.IsDangling()),
            "attached types",
            a._attempt(lambda: ann.GetAttachedEntityTypes()),
        )
        p("   texts", texts)
        p(
            "   text count",
            a._attempt(lambda: sym.GetTextCount()),
            [
                a._attempt(lambda i=i: sym.GetTextAtIndex(i))
                for i in range(a._attempt(lambda: sym.GetTextCount(), default=0) or 0)
            ],
        )


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    try:
        os.makedirs(SCRATCH, exist_ok=True)
        path = os.path.join(SCRATCH, "finish_plate.SLDPRT")
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(0, 0, 60, 40)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=10))).is_success
        assert (await a.save_file(path)).is_success
        assert (await a.create_drawing()).is_success
        r = await a.create_drawing_view(
            {
                "model_path": path,
                "orientation": "front",
                "position_x": 120,
                "position_y": 150,
            }
        )
        await a.set_sheet_scale(1, 1)
        name = r.data["name"]
        frame = a._view_frame(name)
        sheet, selected = a._select_points(frame, [[30.0, 40.0, 10.0]])
        p("edge on sheet", sheet, "selected", selected)
        model = dv._model(a)
        ext = model.Extension
        flag(a, ext, "InsertSurfaceFinishSymbol3")
        x, y = sheet[0][0] / 1000, (sheet[0][1] + 15) / 1000
        got = tryp(
            "InsertSurfaceFinishSymbol3(machining required, Ra 3.2, milled)",
            lambda: ext.InsertSurfaceFinishSymbol3(
                1, 0, x, y, 0, 0, 0, "0.5", "", "Milled", "2.5", "3.2", "1.6", ""
            ),
        )
        p("  returned", type(got).__name__)
        model.ClearSelection2(True)
        got2 = tryp(
            "InsertSurfaceFinishSymbol3(basic, nothing selected)",
            lambda: ext.InsertSurfaceFinishSymbol3(
                0, 0, 0.25, 0.10, 0, 0, 0, "", "", "", "", "6.3", "", ""
            ),
        )
        p("  returned", type(got2).__name__)
        symbols(a, dv.view(a, name), "front view")
        sheet_view = _sw_type_info.flagged(dv._drawing(a).GetFirstView(), "IView")
        symbols(a, sheet_view, "sheet")
    finally:
        docs = a._attempt(lambda: a.swApp.GetDocuments(), default=None) or []
        for doc in docs:
            d = _sw_type_info.flagged(doc, "IModelDoc2")
            flag(a, d, "GetTitle")
            t = a._attempt(lambda d=d: d.GetTitle())
            if t and ("finish_plate" in t or t.startswith("Draw")):
                p("close", t, a._attempt(lambda t=t: a.swApp.CloseDoc(t), default="X"))
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
