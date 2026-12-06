r"""Probe: a linear spring in a Motion Analysis study (add-motion-forces).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_motion_force.py <folder>

Two 40 x 30 x 20 mm Plain Carbon Steel blocks, the second 100 mm up and
sliding along y only (coincident Front and Right Planes). A force
(``CreateDefinition(75)``) on the slider's top face, its direction from the
same face (normal, +y), action only, constant FORCE N; no gravity; 1 s.

Hand: y(t) = y0 + F t^2 / (2 m), m = 0.1872 kg; 1 N gives 2 671 mm at 1 s.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import math
import os
import sys

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.face_selection import FaceEdgeSelector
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


def angle_deg(comp, a):
    data = list(a._attempt(lambda: comp.Transform2.ArrayData) or [])
    if len(data) < 12:
        return None
    return round(math.degrees(math.atan2(data[1], data[0])), 3), [round(v * 1000, 3) for v in data[9:12]]


async def main(folder):
    os.makedirs(folder, exist_ok=True)
    a = PyWin32Adapter({})
    await a.connect()
    titles = []
    try:
        path = os.path.join(folder, "motion_block.SLDPRT")
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(-20, 0, 20, 30)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=20))).is_success
        assert (await a.set_material("Plain Carbon Steel")).is_success
        assert (await a.save_file(path)).is_success
        part = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, part, "GetTitle")
        titles.append(part.GetTitle())
        assert (await a.create_assembly()).is_success
        asm = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, asm, "GetTitle")
        titles.insert(0, asm.GetTitle())
        assert (await a.insert_component(path, 0.0, 0.0, 0.0)).is_success
        assert (await a.insert_component(path, 0.0, 100.0, 0.0)).is_success
        fixed, free = sorted((await a.list_components()).data)
        for plane in ("Front Plane", "Right Plane"):
            r = await a.add_mate(fixed, free, plane, plane, "coincident")
            p("coincident", plane, r.is_success, r.error)

        def motion():
            ext = asm.Extension
            flag(a, ext, "GetMotionStudyManager")
            mgr = _sw_type_info.flagged(ext.GetMotionStudyManager(), "IMotionStudyManager")
            flag(a, mgr, "GetMotionStudyNames", "GetMotionStudy")
            study = _sw_type_info.flagged(mgr.GetMotionStudy(mgr.GetMotionStudyNames()[0]), "IMotionStudy")
            flag(a, study, "Activate", "CreateDefinition", "CreateFeature", "Calculate", "SetDuration", "SetTime", "GetMotionFeaturesCount")
            study.Activate()
            study.StudyType = 4
            p("type", study.StudyType)
            assembly = _sw_type_info.flagged(asm, "IAssemblyDoc")
            flag(a, assembly, "GetComponents")
            comps = {(_sw_type_info.flagged(c, "IComponent2")).Name2: _sw_type_info.flagged(c, "IComponent2") for c in assembly.GetComponents(True)}
            moving = comps[free]
            p("start y", angle_deg(moving, a))
            sel = FaceEdgeSelector(a)
            face = sel.face_at_point(sel.component_faces(moving), [0, 30, 10])
            force = tryp("CreateDefinition(75)", lambda: study.CreateDefinition(75))
            force = _sw_type_info.flagged(force, "ISimulationForceFeatureData")
            for n in ("ForceType", "ActionType", "ForceFunctionType", "FunctionConstantValue", "ReverseDirection"):
                p("  force", n, a._attempt(lambda n=n: getattr(force, n)))
            tryp("  ActionLocation", lambda: setattr(force, "ActionLocation", face.handle))
            tryp("  ActionDirection", lambda: setattr(force, "ActionDirection", face.handle))
            tryp("  ActionType", lambda: setattr(force, "ActionType", 0))
            tryp("  ForceFunctionType", lambda: setattr(force, "ForceFunctionType", 0))
            tryp("  value", lambda: setattr(force, "FunctionConstantValue", float(os.environ.get("FORCE", "1"))))
            if os.environ.get("REVERSE"):
                tryp("  reverse", lambda: setattr(force, "ReverseDirection", True))
            for n in ("ActionType", "ForceFunctionType", "FunctionConstantValue", "ReverseDirection"):
                p("  force set", n, a._attempt(lambda n=n: getattr(force, n)))
            p("  location", a._attempt(lambda: force.ActionLocation) is not None, "direction", a._attempt(lambda: force.ActionDirection) is not None)
            before = study.GetMotionFeaturesCount()
            feat = tryp("CreateFeature", lambda: study.CreateFeature(force))
            p("  feature", a._attempt(lambda: feat.Name), before, study.GetMotionFeaturesCount())
            study.SetDuration(1.0)
            p("calculate", tryp("Calculate", lambda: study.Calculate()))
            for i in range(0, 26, 5):
                t = i * 0.04
                study.SetTime(t + 1e-4)
                data = list(moving.Transform2.ArrayData)
                p("  t", round(t, 2), "y", round(data[10] * 1000, 4))

        a._handle_com_operation("motion", motion)
    finally:
        if not os.environ.get("KEEP"):
            for t in titles:
                p("close", t, a._attempt(lambda: a.swApp.CloseDoc(t), default="X"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
