r"""Probe: flex a bar, and the faces a scribe wrap adds.

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\features\probe_flex.py

Flex: a 100 x 10 x 10 mm bar along x (a rectangle on Front from (0, 0) to
(100, 10), 10 deep). The body is selected (mark 1, then 0), then
``IFeatureManager.InsertFlexFeature(rot xyz, tan xyz, rad xyz, angle,
pivot xyz, type, left trim, right trim, hard edges)`` for each type 0..3,
undone between; the volume and the part box read.

Scribe: a cylinder r 20 with a 10 x 10 square wrapped as type 2; the
cylinder's face count before and after.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import math

import pythoncom
import win32com.client as win32

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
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


def null():
    return win32.VARIANT(pythoncom.VT_DISPATCH, None)


async def state(a):
    from solidworks_mcp.adapters.solidworks.part_features import snapshot

    return snapshot(a)


async def faces(a):
    from solidworks_mcp.adapters.solidworks.face_selection import FaceEdgeSelector

    return len(FaceEdgeSelector(a).faces())


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    titles = []
    try:
        # ---- scribe faces
        if False:
            pass
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_circle(0, 0, 20)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=60))).is_success
        m = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, m, "GetTitle", "ClearSelection2", "ForceRebuild3", "EditUndo2")
        titles.append(m.GetTitle())
        assert (await a.create_sketch("Top")).is_success
        assert (await a.add_rectangle(-5, -35, 5, -25)).is_success
        assert (await a.exit_sketch()).is_success
        sketch = a._last_sketch_name
        p("faces before", await faces(a))
        ext = m.Extension
        flag(a, ext, "SelectByID2")
        fm = m.FeatureManager
        flag(a, fm, "InsertWrapFeature2", "InsertFlexFeature")
        m.ClearSelection2(True)
        m.ForceRebuild3(True)
        ext.SelectByID2(sketch, "SKETCH", 0, 0, 0, False, 4, null(), 0)
        ext.SelectByID2("", "FACE", 0.0, 0.02, 0.03, True, 1, null(), 0)
        tryp("scribe", lambda: fm.InsertWrapFeature2(2, 0.002, False, 0, 10))
        p("faces after scribe", await faces(a), await state(a))

        # ---- flex
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(0, 0, 100, 10)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=10))).is_success
        m = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, m, "GetTitle", "ClearSelection2", "ForceRebuild3", "EditUndo2")
        titles.insert(0, m.GetTitle())
        base = await state(a)
        p("bar", base)
        ext = m.Extension
        flag(a, ext, "SelectByID2")
        fm = m.FeatureManager
        flag(a, fm, "InsertFlexFeature")
        for kind, angle, trims in (
            (0, math.pi / 2, (-0.05, 0.05)),
            (0, math.pi / 2, (0.05, 0.05)),
            (1, math.pi / 2, (-0.05, 0.05)),
            (1, math.pi / 2, (0.05, 0.05)),
            (3, 0.05, (0.05, 0.05)),
        ):
            for mark in (1,):
                m.ClearSelection2(True)
                sel = ext.SelectByID2("", "SOLIDBODY", 0.05, 0.005, 0.005, False, mark, null(), 0)
                if not sel:
                    sel = ext.SelectByID2("", "FACE", 0.05, 0.01, 0.005, False, mark, null(), 0)
                feat = tryp(
                    f"flex type {kind} angle {angle} trims {trims} sel {sel}",
                    lambda: fm.InsertFlexFeature(
                        0.0, 0.0, 0.0,  # rotation of the triad
                        0.0, 0.0, 0.0,  # translation of the triad
                        0.0, 0.0, 0.0,  # ?
                        angle,
                        0.05, 0.005, 0.005,  # pivot at the bar's centre
                        kind,
                        *trims,  # trim planes
                        False,
                    ),
                )
                if feat is not None:
                    p("   ", a._attempt(lambda: feat.Name), await state(a))
                    tryp("    undo", lambda: m.EditUndo2(1))
                    p("    after undo", await state(a))
                    break
    finally:
        for t in titles:
            p("close", t, a._attempt(lambda t=t: a.swApp.CloseDoc(t), default="X"))


if __name__ == "__main__":
    asyncio.run(main())
