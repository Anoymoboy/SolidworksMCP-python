r"""Probe: wrap a sketch onto a cylinder.

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\features\probe_wrap.py

A cylinder r 20 mm, 60 mm long along z (a circle on Front). A 10 x 10 mm
square on Top Plane, centred over the cylinder's middle. The cylinder face
is selected at (0, 20, 30) mm. ``IFeatureManager.InsertWrapFeature2(type,
thickness, reverse, method, mesh)`` for each type 0, 1, 2 (undone between),
the volume read: hand emboss 10 * 0.5 rad * (22^2 - 20^2)/2 = 210 mm^3,
deboss 190, scribe 0.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob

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


async def volume(a):
    r = await a.get_mass_properties()
    return round(r.data.volume, 3) if r.is_success else r.error


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    title = None
    try:
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_circle(0, 0, 20)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=60))).is_success
        m = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, m, "GetTitle", "ClearSelection2", "ForceRebuild3", "EditUndo2", "GetPartBox")
        title = m.GetTitle()
        p("box", tryp("", lambda: m.Extension.GetBox(False) if False else None))
        base = await volume(a)
        p("cylinder volume", base, "hand", round(3.141592653589793 * 400 * 60, 3))
        r = await a.get_model_info()
        p("info", str(r.data)[:300])

        for ycentre in (-30.0, 30.0):
            assert (await a.create_sketch("Top")).is_success
            assert (await a.add_rectangle(-5, ycentre - 5, 5, ycentre + 5)).is_success
            assert (await a.exit_sketch()).is_success
            sketch = a._last_sketch_name if hasattr(a, "_last_sketch_name") else None
            p("sketch", sketch, "y centre", ycentre)
            ext = m.Extension
            flag(a, ext, "SelectByID2")
            fm = m.FeatureManager
            flag(a, fm, "InsertWrapFeature2")
            for wrap_type in (0, 1, 2):
                for marks in ((0, 0), (1, 2), (4, 1)):
                    m.ClearSelection2(True)
                    m.ForceRebuild3(True)
                    s1 = ext.SelectByID2(sketch, "SKETCH", 0, 0, 0, False, marks[0], null(), 0)
                    s2 = ext.SelectByID2("", "FACE", 0.0, 0.02, abs(ycentre) / 1000, True, marks[1], null(), 0)
                    feat = tryp(
                        f"  type {wrap_type} marks {marks} sel {s1},{s2} wrap",
                        lambda: fm.InsertWrapFeature2(wrap_type, 0.002, False, 0, 10),
                    )
                    if feat is not None:
                        p("    name", a._attempt(lambda: feat.Name), "volume", await volume(a), "base", base)
                        tryp("    undo", lambda: m.EditUndo2(1))
                        p("    after undo", await volume(a))
                        break
    finally:
        if title:
            p("close", a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))


if __name__ == "__main__":
    asyncio.run(main())
