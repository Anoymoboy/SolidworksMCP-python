r"""Probe: mirror a component (add-component-patterns, task 1.2).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\assembly\probe_mirror_component.py

A 40 x 30 x 20 mm block inserted with its centre at x = 50 mm. It is
mirrored about the assembly's Right Plane (x = 0) with
IAssemblyDoc.MirrorComponents3 as a copy (ComponentsToInstance, no new
files): hand, the copy's centre at x = -50 mm. Only documents the probe
opened are closed, without saving.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import os

from probe_component_pattern import SCRATCH, p, state, template, tryp

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _component_pairs, _sw_type_info


def darr(items):
    import pythoncom
    import win32com.client as w

    return w.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, list(items))


def iarr(items):
    import pythoncom
    import win32com.client as w

    return w.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_I4, list(items))


def empty():
    import pythoncom
    import win32com.client as w

    return w.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, [])


async def main():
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
        assert (await a.insert_component(block, 50.0, 0.0, 0.0)).is_success
        state(a, "start")
        model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        asm = _sw_type_info.flagged(a.currentModel, "IAssemblyDoc")
        flag(a, model, "FeatureByName", "ClearSelection2")
        flag(a, asm, "MirrorComponents3")
        plane = tryp("FeatureByName Right Plane", lambda: model.FeatureByName("Right Plane"))
        comp = _sw_type_info.flagged(_component_pairs(a, asm)[0][1], "IComponent2")
        got = tryp(
            "MirrorComponents3(copy)",
            lambda: asm.MirrorComponents3(plane, darr([comp]), iarr([0]), False, empty(), False, None, 0, "", "", 0, False, False, False),
        )
        p("  returned", got if got is None else (type(got).__name__, len(got) if isinstance(got, tuple) else got))
        state(a, "after copy")
        from solidworks_mcp.adapters.solidworks import component_mass as cm

        ext = model.Extension
        flag(a, ext, "CreateMassProperty2")
        for name, c in _component_pairs(a, asm):
            c = _sw_type_info.flagged(c, "IComponent2")
            props = cm.measure(a, ext, [c])
            p("  centre of mass", name, [round(v * 1000, 3) for v in props.CenterOfMass])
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
    asyncio.run(main())
