r"""Probe: linear and circular component patterns (add-component-patterns, task 1.1).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\assembly\probe_component_pattern.py <case>

A 40 x 30 x 20 mm block inserted at the origin of an assembly (centred: x
-20..20, y -15..15, z -10..10). Its top-back edge (0, 15, 10) runs along x.
Cases try selection marks for FeatureLinearPattern5: dir1comp2, dir2comp1,
dir1comp4; and circular about an edge along z (20, 15, 0). After each the
components and their origins are read. Only documents the probe opened are
closed, without saving.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import math
import os
import sys
import tempfile

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import (
    _component_pairs,
    _component_transforms,
    _sw_type_info,
)

SCRATCH = os.path.join(tempfile.gettempdir(), "sw_probe_cpattern")
CASES = ("dir1comp2", "dir2comp1", "dir1comp4", "circular")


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


def null():
    import pythoncom
    import win32com.client as w

    return w.VARIANT(pythoncom.VT_DISPATCH, None)


def state(a, label):
    asm = _sw_type_info.flagged(a.currentModel, "IAssemblyDoc")
    names = [n for n, _ in _component_pairs(a, asm)]
    p(f"[{label}] {len(names)} components:", names)
    for n, m in _component_transforms(a, asm).items():
        p("   ", n, [round(v * 1000, 3) for v in m[9:12]])
    model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
    flag(a, model, "FirstFeature")
    f = a._attempt(lambda: model.FirstFeature())
    feats = []
    while f is not None:
        f = _sw_type_info.flagged(f, "IFeature")
        flag(a, f, "GetTypeName2", "GetNextFeature")
        feats.append((a._attempt(lambda: f.Name), a._attempt(lambda: f.GetTypeName2())))
        f = a._attempt(lambda: f.GetNextFeature())
    p("   features", [x for x in feats if x[1] not in ("CommentsFolder", "FavoriteFolder", "HistoryFolder", "SelectionSetFolder", "SensorFolder", "DocsFolder", "DetailCabinet", "SurfaceBodyFolder", "SolidBodyFolder", "EnvFolder", "InkMarkupFolder", "EqnFolder", "MaterialFolder", "MateGroup", "OriginProfileFeature", "RefPlane")])


async def main(case):
    a = PyWin32Adapter({})
    await a.connect()
    try:
        os.makedirs(SCRATCH, exist_ok=True)
        block = os.path.join(SCRATCH, "cp_block.SLDPRT")
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(0, 0, 40, 30)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=20))).is_success
        assert (await a.save_file(block)).is_success
        assert (await a.create_assembly()).is_success
        assert (await a.insert_component(block, 0.0, 0.0, 0.0)).is_success
        state(a, "start")
        model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        ext = model.Extension
        flag(a, ext, "SelectByID2")
        flag(a, model, "ClearSelection2")
        asm = _sw_type_info.flagged(a.currentModel, "IAssemblyDoc")
        comp = _component_pairs(a, asm)[0][1]
        comp = _sw_type_info.flagged(comp, "IComponent2")
        flag(a, comp, "Select4")
        model.ClearSelection2(True)
        sm = model.SelectionManager
        flag(a, sm, "CreateSelectData", "GetSelectedObjectCount2", "GetSelectedObjectMark")

        def select_comp(mark):
            data = sm.CreateSelectData()
            data.Mark = mark
            return tryp(f"select component mark {mark}", lambda: comp.Select4(True, data, False))

        def select_edge(pt, mark):
            x, y, z = (v / 1000 for v in pt)
            return tryp(f"select edge {pt} mark {mark}", lambda: ext.SelectByID2("", "EDGE", x, y, z, True, mark, null(), 0))

        fm = _sw_type_info.flagged(model.FeatureManager, "IFeatureManager")
        flag(a, fm, "FeatureLinearPattern5", "FeatureCircularPattern5")
        if case == "circular":
            select_comp(1)
            select_edge((20, 15, 0), 2)
            p("selected", sm.GetSelectedObjectCount2(-1), [sm.GetSelectedObjectMark(i) for i in range(1, sm.GetSelectedObjectCount2(-1) + 1)])
            tryp("FeatureCircularPattern5(4, 2pi)", lambda: fm.FeatureCircularPattern5(4, 2 * math.pi, False, "", False, True, False, False, False, False, 0, 0.0, "", False))
        else:
            dmark, cmark = {"dir1comp2": (1, 2), "dir2comp1": (2, 1), "dir1comp4": (1, 4)}[case]
            if dmark < cmark:
                select_edge((0, 15, 10), dmark)
                select_comp(cmark)
            else:
                select_comp(cmark)
                select_edge((0, 15, 10), dmark)
            p("selected", sm.GetSelectedObjectCount2(-1), [sm.GetSelectedObjectMark(i) for i in range(1, sm.GetSelectedObjectCount2(-1) + 1)])
            tryp("FeatureLinearPattern5(3, 0.06)", lambda: fm.FeatureLinearPattern5(3, 0.06, 1, 0.0, False, False, "", "", False, False, False, False, False, False, False, False, False, False, 0.0, 0.0, False, False))
        model.ClearSelection2(True)
        state(a, "after")
    finally:
        docs = a._attempt(lambda: a.swApp.GetDocuments(), default=None) or []
        for doc in docs:
            d = _sw_type_info.flagged(doc, "IModelDoc2")
            flag(a, d, "GetTitle")
            t = a._attempt(lambda d=d: d.GetTitle())
            if t and ("cp_block" in t or t.startswith("Assem")):
                p("close", t, a._attempt(lambda t=t: a.swApp.CloseDoc(t), default="X"))
        await a.disconnect()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(f"usage: probe_component_pattern.py {{{'|'.join(CASES)}}}")
    asyncio.run(main(sys.argv[1]))
