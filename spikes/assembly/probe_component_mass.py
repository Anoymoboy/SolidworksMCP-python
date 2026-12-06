r"""Probe: mass properties per assembly component (add-component-mass, task 1.1).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\assembly\probe_component_mass.py

A 40 x 30 x 20 mm block (24 000 mm3) at the origin and a 30 x 30 x 10 mm
plate (9 000 mm3) at x = 80 mm in an assembly. Each component's mass is
read three ways: the assembly's IMassProperty2 with the component as
SelectedItems, IComponent2.GetModelDoc2's own CreateMassProperty, and
IComponent2.GetBodies3 into the assembly's mass property. Only documents
the probe opened are closed, without saving.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import os
import tempfile

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _component_pairs, _sw_type_info

SCRATCH = os.path.join(tempfile.gettempdir(), "sw_probe_mass")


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


def darr(items):
    import pythoncom
    import win32com.client as w

    return w.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, list(items))


def summary(mp):
    return {
        "mass": round(mp.Mass, 6),
        "volume_mm3": round(mp.Volume * 1e9, 3),
        "com_mm": [round(c * 1000, 3) for c in mp.CenterOfMass],
        "density": round(mp.Density, 3),
    }


async def part(a, name, w, h, d):
    path = os.path.join(SCRATCH, name)
    assert (await a.create_part(template=template())).is_success
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(0, 0, w, h)).is_success
    assert (await a.exit_sketch()).is_success
    assert (await a.create_extrusion(ExtrusionParameters(depth=d))).is_success
    assert (await a.save_file(path)).is_success
    return path


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    try:
        os.makedirs(SCRATCH, exist_ok=True)
        block = await part(a, "mass_block.SLDPRT", 40, 30, 20)
        plate = await part(a, "mass_plate.SLDPRT", 30, 30, 10)
        r = await a.set_material("Plain Carbon Steel") if hasattr(a, "set_material") else None
        p("set plate material", None if r is None else (r.is_success, r.error))
        assert (await a.save_file(plate)).is_success
        assert (await a.create_assembly()).is_success
        assert (await a.insert_component(block, 0.0, 0.0, 0.0)).is_success
        assert (await a.insert_component(plate, 0.08, 0.0, 0.0)).is_success
        asm = _sw_type_info.flagged(a.currentModel, "IAssemblyDoc")
        model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        ext = model.Extension
        flag(a, ext, "CreateMassProperty2", "CreateMassProperty")
        whole = tryp("assembly CreateMassProperty2", lambda: ext.CreateMassProperty2())
        if whole is not None:
            p("  whole", summary(whole))
        for name, comp in _component_pairs(a, asm):
            p("== component", name)
            comp = _sw_type_info.flagged(comp, "IComponent2")
            flag(a, comp, "GetModelDoc2", "GetBodies3", "GetMaterialPropertyName2", "GetPathName")
            tryp("  path", lambda: comp.GetPathName())
            tryp("  material", lambda: comp.GetMaterialPropertyName2("", None))
            mp = ext.CreateMassProperty2()
            mp = _sw_type_info.flagged(mp, "IMassProperty2")
            flag(a, mp, "Recalculate")
            tryp("  SelectedItems = [comp]", lambda: setattr(mp, "SelectedItems", darr([comp])))
            tryp("  Recalculate", lambda: mp.Recalculate())
            tryp("  by component", lambda: summary(mp))
            doc = tryp("  GetModelDoc2", lambda: comp.GetModelDoc2())
            if doc is not None:
                doc = _sw_type_info.flagged(doc, "IModelDoc2")
                own = doc.Extension
                flag(a, own, "CreateMassProperty2")
                tryp("  own doc", lambda: summary(own.CreateMassProperty2()))
            bodies = tryp("  GetBodies3(0)", lambda: comp.GetBodies3(0))
            if bodies:
                mp2 = ext.CreateMassProperty2()
                flag(a, mp2, "Recalculate")
                tryp("  SelectedItems = bodies", lambda: setattr(mp2, "SelectedItems", darr(bodies[0] if isinstance(bodies[0], tuple) else bodies)))
                tryp("  Recalculate", lambda: mp2.Recalculate())
                tryp("  by bodies", lambda: summary(mp2))
    finally:
        docs = a._attempt(lambda: a.swApp.GetDocuments(), default=None) or []
        for doc in docs:
            d = _sw_type_info.flagged(doc, "IModelDoc2")
            flag(a, d, "GetTitle")
            t = a._attempt(lambda d=d: d.GetTitle())
            if t and ("mass_" in t or t.startswith("Assem")):
                p("close", t, a._attempt(lambda t=t: a.swApp.CloseDoc(t), default="X"))
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
