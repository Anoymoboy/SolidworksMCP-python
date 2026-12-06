r"""Probe: part, body and face colours (add-appearance, task 1.1).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\appearance\probe_appearance.py

Two separate 20 x 20 x 10 mm blocks in one sketch (two bodies). The part is
coloured red, the second body blue, the first body's top face green, each
written as a plain tuple and as a typed VT_ARRAY | VT_R8, read back, and
read again after a rebuild. Only documents the probe opened are closed,
without saving.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info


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

    ole = obj._oleobj_
    arr = w.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [float(v) for v in values])
    return ole.Invoke(ole.GetIDsOfNames(name), 0, pythoncom.DISPATCH_PROPERTYPUT, 0, arr)


def rnd(v):
    return None if v is None else [round(x, 3) for x in v]


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    title = None
    try:
        assert (await a.create_part(template=template())).is_success
        model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, model, "GetTitle", "ForceRebuild3", "GraphicsRedraw2")
        title = model.GetTitle()
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(0, 0, 20, 20)).is_success
        assert (await a.add_rectangle(40, 0, 60, 20)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=10))).is_success
        part = _sw_type_info.flagged(a.currentModel, "IPartDoc")
        flag(a, part, "GetBodies2")
        bodies = list(part.GetBodies2(0, True))
        p("bodies", len(bodies))
        b1 = _sw_type_info.flagged(bodies[0], "IBody2")
        b2 = _sw_type_info.flagged(bodies[1], "IBody2")
        flag(a, b1, "GetFaces", "RemoveMaterialProperty", "GetMaterialPropertyValues2")
        flag(a, b2, "GetFaces", "RemoveMaterialProperty", "GetMaterialPropertyValues2")
        tryp("part before", lambda: rnd(model.MaterialPropertyValues))
        tryp("body1 before", lambda: rnd(b1.MaterialPropertyValues2))
        red = [1, 0, 0, 1, 1, 0.5, 0.4, 0, 0]
        tryp("part = red (tuple)", lambda: setattr(model, "MaterialPropertyValues", tuple(red)))
        tryp("part after tuple", lambda: rnd(model.MaterialPropertyValues))
        tryp("part = red (typed)", lambda: put(model, "MaterialPropertyValues", red))
        tryp("part after typed", lambda: rnd(model.MaterialPropertyValues))
        blue = [0, 0, 1, 1, 1, 0.5, 0.4, 0.3, 0]
        tryp("body2 = blue (typed)", lambda: put(b2, "MaterialPropertyValues2", blue))
        tryp("body2 after", lambda: rnd(b2.MaterialPropertyValues2))
        tryp("body1 after", lambda: rnd(b1.MaterialPropertyValues2))
        from solidworks_mcp.adapters.solidworks.part_features import resolve_faces

        top = tryp("resolve_faces (10, 10, 10)", lambda: resolve_faces(a, [[10.0, 10.0, 10.0]])[0])
        top = _sw_type_info.flagged(top, "IFace2")
        flag(a, top, "GetBody")
        green = [0, 1, 0, 1, 1, 0.5, 0.4, 0, 0]
        tryp("face = green (typed)", lambda: put(top, "MaterialPropertyValues", green))
        tryp("face after", lambda: rnd(top.MaterialPropertyValues))
        tryp("ForceRebuild3", lambda: model.ForceRebuild3(False))
        bodies = list(part.GetBodies2(0, True))
        b1 = _sw_type_info.flagged(bodies[0], "IBody2")
        b2 = _sw_type_info.flagged(bodies[1], "IBody2")
        tryp("after rebuild: part", lambda: rnd(model.MaterialPropertyValues))
        tryp("after rebuild: body1", lambda: rnd(b1.MaterialPropertyValues2))
        tryp("after rebuild: body2", lambda: rnd(b2.MaterialPropertyValues2))
        top = _sw_type_info.flagged(resolve_faces(a, [[10.0, 10.0, 10.0]])[0], "IFace2")
        tryp("after rebuild: top face", lambda: rnd(top.MaterialPropertyValues))
        side = _sw_type_info.flagged(resolve_faces(a, [[10.0, 0.0, 5.0]])[0], "IFace2")
        tryp("after rebuild: side face of body at origin", lambda: rnd(side.MaterialPropertyValues))
        flag(a, top, "RemoveMaterialProperty2")
        tryp("top RemoveMaterialProperty2(1, None)", lambda: top.RemoveMaterialProperty2(1, None))
        tryp("top after remove", lambda: rnd(top.MaterialPropertyValues))
        flag(a, model, "ClearSelection2")
        tryp("model.MaterialPropertyValues read", lambda: rnd(model.MaterialPropertyValues))
        flag(a, b2, "RemoveMaterialProperty")
        tryp("body2 RemoveMaterialProperty(1, None)", lambda: b2.RemoveMaterialProperty(1, None))
        tryp("body2 after remove", lambda: rnd(b2.MaterialPropertyValues2))
    finally:
        if title:
            p("close", title, a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
