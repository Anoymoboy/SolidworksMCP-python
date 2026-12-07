r"""Probe: a linear spring in a Motion Analysis study (add-motion-torques-dampers).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_motion_damper.py <folder>

The spring probe's slider (k 10 N/m, stretched 10 mm, free length 60 mm)
with a linear damper (``CreateDefinition(83)``) between the same faces,
c = C N.s/m; no gravity; 2 s.

Hand: m = 0.1872 kg, omega_n = 7.309 rad/s, zeta = c / (2 m omega_n);
c = 0.5 gives zeta = 0.1827, omega_d = 7.186 rad/s, the swing
x(t) = 10 e^(-zeta omega_n t) (cos omega_d t + zeta omega_n / omega_d sin omega_d t).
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
            top = sel.face_at_point(sel.component_faces(comps[fixed]), [0, 30, 10])
            bottom = sel.face_at_point(sel.component_faces(moving), [0, 0, 10])
            spring = tryp("CreateDefinition(79)", lambda: study.CreateDefinition(79))
            spring = _sw_type_info.flagged(spring, "ISimulationLinearSpringFeatureData")
            flag(a, spring, "SetEndPoints", "GetEndPoints")
            for n in ("SpringConstant", "FreeLength"):
                p("  spring", n, a._attempt(lambda n=n: getattr(spring, n)))
            tryp("  SetEndPoints", lambda: spring.SetEndPoints(top.handle, bottom.handle))
            for n in ("SpringConstant", "FreeLength"):
                p("  spring after ends", n, a._attempt(lambda n=n: getattr(spring, n)))
            k = float(os.environ.get("K", "10"))
            tryp("  set k", lambda: setattr(spring, "SpringConstant", k))
            length = a._attempt(lambda: spring.FreeLength)
            if length is not None:
                tryp("  set free length", lambda: setattr(spring, "FreeLength", float(os.environ.get("FREE", "0.06"))))
            for n in ("SpringConstant", "FreeLength"):
                p("  spring set", n, a._attempt(lambda n=n: getattr(spring, n)))
            before = study.GetMotionFeaturesCount()
            feat = tryp("CreateFeature", lambda: study.CreateFeature(spring))
            p("  feature", a._attempt(lambda: feat.Name), before, study.GetMotionFeaturesCount())
            damper = tryp("CreateDefinition(83)", lambda: study.CreateDefinition(83))
            damper = _sw_type_info.flagged(damper, "ISimulationDamperFeatureData")
            flag(a, damper, "SetEndPoints")
            for n in ("Type", "DampingConstant", "ExponentOfDamperForceExpression"):
                p("  damper", n, a._attempt(lambda n=n: getattr(damper, n)))
            tryp("  SetEndPoints", lambda: damper.SetEndPoints(top.handle, bottom.handle))
            tryp("  c", lambda: setattr(damper, "DampingConstant", float(os.environ.get("C", "0.5"))))
            for n in ("DampingConstant", "ExponentOfDamperForceExpression"):
                p("  damper set", n, a._attempt(lambda n=n: getattr(damper, n)))
            before = study.GetMotionFeaturesCount()
            feat = tryp("CreateFeature damper", lambda: study.CreateFeature(damper))
            p("  feature", a._attempt(lambda: feat.Name), before, study.GetMotionFeaturesCount())
            study.SetDuration(2.0)
            p("calculate", tryp("Calculate", lambda: study.Calculate()))
            for i in range(0, 51, 2):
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
