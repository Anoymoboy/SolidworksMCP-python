"""Spike: the weldment core path on SOLIDWORKS 2025, late bound.

1. 3D sketch: ``IModelDoc2.Insert3DSketch2`` then ``ISketchManager.CreateLine``
   with z, closed with ``Insert3DSketch2`` again. A 500 x 300 rectangle at
   z = 0 plus a 400 mm leg up from (0, 0, 0).
2. Weldment feature: ``IFeatureManager.InsertWeldmentFeature``.
3. Structural member: ``CreateStructuralMemberGroup`` with the rectangle's
   four lines (group 1) and the leg (group 2), then
   ``InsertStructuralWeldment5(path, connected, allow_protrusion, groups,
   configuration)`` with ANSI inch square tube 2 x 2 x 0.25.
4. Read back: body count, volume, cut list folders.

Run from the repo root with SolidWorks open and idle::

    $env:PYTHONPATH = "src"
    .venv\\Scripts\\python.exe spikes\\weldments\\spike_weldment.py
"""

from __future__ import annotations

import asyncio
import sys
import time

import pythoncom
import win32com.client as w32

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm

PROFILE = (
    r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2025\weldment profiles"
    r"\ansi inch\square tube.sldlfp"
)
CONFIG = "2 x 2 x 0.25"


def op(adapter, name, fn):
    r = adapter._handle_com_operation(name, fn)
    return r.data if r.is_success else {"error": r.error}


def dispatch_array(items):
    return w32.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, list(items))


def summary(adapter) -> dict:
    model = sm._flag(adapter.currentModel, "GetBodies2")
    bodies = model.GetBodies2(0, True) or ()
    types = [adapter._sm_type(f) for f in adapter._sm_features()]
    return {
        "bodies": len(bodies),
        "volume_mm3": adapter._sm_volume(),
        "types": types[-8:],
        "is_weldment": adapter._attempt(
            lambda: sm._flag(adapter.currentModel, "IsWeldment").IsWeldment()
        ),
    }


def sketch3d(adapter) -> dict:
    model = sm._flag(adapter.currentModel, "Insert3DSketch2", "ClearSelection2")
    sk = adapter.currentModel.SketchManager
    sm._flag(sk, "CreateLine", "AddToDB")
    model.ClearSelection2(True)
    model.Insert3DSketch2(True)
    sk.AddToDB = True
    pts = [(0, 0, 0), (0.5, 0, 0), (0.5, 0.3, 0), (0, 0.3, 0)]
    rect = []
    for i in range(4):
        a, b = pts[i], pts[(i + 1) % 4]
        rect.append(sk.CreateLine(*a, *b))
    leg = sk.CreateLine(0, 0, 0, 0, 0, 0.4)
    sk.AddToDB = False
    active = sm._flag(sk.ActiveSketch, "GetSketchSegments")
    segs = list(active.GetSketchSegments() or ())
    model.Insert3DSketch2(True)
    return {
        "rect_ok": [s is not None for s in rect],
        "leg_ok": leg is not None,
        "segments": len(segs),
        "rect": rect,
        "leg": leg,
    }


def weldment(adapter, rect, leg, connected: int) -> dict:
    fm = sm._flag(
        adapter.currentModel.FeatureManager,
        "InsertWeldmentFeature",
        "CreateStructuralMemberGroup",
        "InsertStructuralWeldment5",
    )
    info: dict = {}
    if not adapter._attempt(
        lambda: sm._flag(adapter.currentModel, "IsWeldment").IsWeldment()
    ):
        info["weldment_feature"] = fm.InsertWeldmentFeature() is not None
    g1 = fm.CreateStructuralMemberGroup()
    g1.Segments = dispatch_array(rect)
    g2 = fm.CreateStructuralMemberGroup()
    g2.Segments = dispatch_array([leg])
    feat = fm.InsertStructuralWeldment5(
        PROFILE, connected, True, dispatch_array([g1, g2]), CONFIG
    )
    info["member_feature"] = None if feat is None else feat.Name
    return info


async def main() -> None:
    connected = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    adapter = PyWin32Adapter({})
    await adapter.connect()
    assert (await adapter.create_part()).is_success
    s = op(adapter, "sketch3d", lambda: sketch3d(adapter))
    print("3D SKETCH:", {k: v for k, v in s.items() if k not in ("rect", "leg")})
    time.sleep(0.5)
    w = op(adapter, "weldment", lambda: weldment(adapter, s["rect"], s["leg"], connected))
    print("WELDMENT:", w)
    time.sleep(0.5)
    print("SUMMARY:", op(adapter, "s", lambda: summary(adapter)))
    cut = await adapter.get_cut_list_properties()
    print("CUT LIST:", cut.data if cut.is_success else cut.error)


if __name__ == "__main__":
    asyncio.run(main())
