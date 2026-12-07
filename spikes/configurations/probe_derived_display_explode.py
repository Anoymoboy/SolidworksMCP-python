r"""Probe: derived configurations, display states and auto-explode.

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\configurations\probe_derived_display_explode.py <folder>

Part (a box): ``AddConfiguration2("Long", "", "", 0, "Default", "", True)``
(a derived child of Default): ``IsDerived``, ``GetParent().Name``,
``GetChildrenCount`` of Default. On the active configuration:
``GetDisplayStates``, ``CreateDisplayState("Painted")``,
``RenameDisplayState``, ``ApplyDisplayState`` and the model view's
``GetDisplayState``.

Assembly (two boxes, the second floating): ``IAssemblyDoc.AutoExplode()``,
then the active configuration's ``GetNumberOfExplodeSteps`` and the second
box's position.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import os
import sys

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


async def main(folder):
    os.makedirs(folder, exist_ok=True)
    a = PyWin32Adapter({})
    await a.connect()
    titles = []
    try:
        path = os.path.join(folder, "probe_box.SLDPRT")
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(0, 0, 40, 30)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=20))).is_success
        assert (await a.save_file(path)).is_success
        m = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, m, "GetTitle", "GetConfigurationByName", "GetActiveConfiguration", "ShowConfiguration2")
        titles.append(m.GetTitle())
        mgr = m.ConfigurationManager
        flag(a, mgr, "AddConfiguration2")
        child = tryp("AddConfiguration2 derived", lambda: mgr.AddConfiguration2("Long", "", "", 0, "Default", "a child", True))
        if child is not None:
            child = _sw_type_info.flagged(child, "IConfiguration")
            flag(a, child, "IsDerived", "GetParent", "GetChildrenCount")
            p("  IsDerived", tryp("", lambda: child.IsDerived()))
            parent = tryp("  GetParent", lambda: child.GetParent())
            p("  parent name", a._attempt(lambda: parent.Name))
        default = _sw_type_info.flagged(m.GetConfigurationByName("Default"), "IConfiguration")
        flag(a, default, "GetChildrenCount", "GetChildren", "IsDerived")
        p("Default children", tryp("", lambda: default.GetChildrenCount()), "derived", a._attempt(lambda: default.IsDerived()))

        active = _sw_type_info.flagged(m.GetActiveConfiguration(), "IConfiguration")
        flag(a, active, "GetDisplayStates", "CreateDisplayState", "RenameDisplayState", "ApplyDisplayState", "GetDisplayStatesCount", "DeleteDisplayState")
        p("active", a._attempt(lambda: active.Name))
        p("states", tryp("", lambda: active.GetDisplayStates()), tryp("", lambda: active.GetDisplayStatesCount()))
        tryp("CreateDisplayState", lambda: active.CreateDisplayState("Painted"))
        p("states", tryp("", lambda: active.GetDisplayStates()))
        tryp("RenameDisplayState", lambda: active.RenameDisplayState("Painted", "Blue"))
        p("states", tryp("", lambda: active.GetDisplayStates()))
        states = list(active.GetDisplayStates() or ())
        tryp("Apply first", lambda: active.ApplyDisplayState(states[-1]))
        view = a._attempt(lambda: m.ActiveView)
        if view is not None:
            view = _sw_type_info.flagged(view, "IModelView")
            flag(a, view, "GetDisplayState")
            p("view display state", tryp("", lambda: view.GetDisplayState()))

        assert (await a.create_assembly()).is_success
        asm = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, asm, "GetTitle", "GetActiveConfiguration")
        titles.insert(0, asm.GetTitle())
        assert (await a.insert_component(path, 0.0, 0.0, 0.0)).is_success
        assert (await a.insert_component(path, 0.0, 0.0, 30.0)).is_success
        names = sorted((await a.list_components()).data)
        r = await a.add_mate(names[0], names[1], "Front Plane", "Front Plane", "distance", distance=30)
        p("mate", r.is_success, r.error)
        doc = _sw_type_info.flagged(asm, "IAssemblyDoc")
        flag(a, doc, "AutoExplode")
        conf = _sw_type_info.flagged(asm.GetActiveConfiguration(), "IConfiguration")
        flag(a, conf, "GetNumberOfExplodeSteps")
        p("steps before", tryp("", lambda: conf.GetNumberOfExplodeSteps()))
        before = a._explode_positions()
        p("pos before", before)
        tryp("AutoExplode", lambda: doc.AutoExplode())
        flag(a, asm, "IsExploded", "EditRebuild3")
        p("exploded", a._attempt(lambda: asm.IsExploded()))
        p("pos after", a._explode_positions())
        p("steps after", tryp("", lambda: conf.GetNumberOfExplodeSteps()))
        p("list", await a.list_explode_steps())
    finally:
        if not os.environ.get("KEEP"):
            for t in titles:
                p("close", t, a._attempt(lambda t=t: a.swApp.CloseDoc(t), default="X"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
