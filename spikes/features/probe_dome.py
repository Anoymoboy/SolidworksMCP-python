r"""Probe: dome on a face (add-dome, task 1.1).

    $env:PYTHONPATH = "src;spikes\sketch_edits"
    .venv\Scripts\python.exe -u spikes\features\probe_dome.py <case>

A cylinder, diameter 40 x 20 mm (circle on the Front Plane, extruded +z).
Its top face (0, 0, 20) is selected as an entity and IModelDoc2.InsertDome
is called. Hand volumes added: spherical cap height 10 on radius 20:
pi*10*(3*400+100)/6 = 6806.8 mm3; elliptic height 10: 2/3*pi*400*10 =
8377.6 mm3; reversed (into the part) removes the cap.
Cases: cap, elliptic, reverse, unselected. Only the probe's part is closed.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import sys

from probe_sketch_edits import p, template, tryp

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import part_features as pf
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info

CASES = ("cap", "elliptic", "reverse", "unselected", "byid", "fm")


def null():
    import pythoncom
    import win32com.client as w

    return w.VARIANT(pythoncom.VT_DISPATCH, None)


async def main(case):
    a = PyWin32Adapter({})
    await a.connect()
    title = None
    try:
        assert (await a.create_part(template=template())).is_success
        model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, model, "GetTitle", "InsertDome", "ClearSelection2", "FeatureByPositionReverse")
        title = model.GetTitle()
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_circle(0, 0, 20)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=20))).is_success
        p("cylinder", pf.snapshot(a))
        model.ClearSelection2(True)
        if case in ("byid", "fm"):
            ext = model.Extension
            flag(a, ext, "SelectByID2")
            tryp("SelectByID2 FACE (0, 0, 0.02)", lambda: ext.SelectByID2("", "FACE", 0.0, 0.0, 0.02, False, 0, null(), 0))
        elif case != "unselected":
            face = pf.resolve_faces(a, [[0.0, 0.0, 20.0]])[0]
            ent = _sw_type_info.flagged(face, "IEntity")
            flag(a, ent, "Select4")
            tryp("select top face", lambda: ent.Select4(False, null()))
        if case == "fm":
            fm = model.FeatureManager
            got = tryp("FeatureManager.InsertDome(0.01, False, False)", lambda: fm.InsertDome(0.01, False, False))
            tryp("FeatureManager.InsertDome2?", lambda: fm.InsertDome2(0.01, False, False))
            p("after", pf.snapshot(a))
            return
        h, rev, ell = {"byid": (0.010, False, False), "cap": (0.010, False, False), "elliptic": (0.010, False, True), "reverse": (0.010, True, False), "unselected": (0.010, False, False)}[case]
        got = tryp(f"InsertDome({h}, {rev}, {ell})", lambda: model.InsertDome(h, rev, ell))
        p("  returned", type(got).__name__)
        last = a._attempt(lambda: model.FeatureByPositionReverse(0))
        p("  last feature", a._attempt(lambda: last.Name), a._attempt(lambda: last.GetTypeName2()))
        p("after", pf.snapshot(a))
    finally:
        if title:
            p("close", title, a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))
        await a.disconnect()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(f"usage: probe_dome.py {{{'|'.join(CASES)}}}")
    asyncio.run(main(sys.argv[1]))
