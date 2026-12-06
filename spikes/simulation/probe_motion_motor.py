r"""Probe: a rotary motor in a Motion Analysis study (add-motion-study).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_motion_motor.py <folder>

Two discs (r 20 mm, 10 mm thick, Front Plane circle extruded along z) in an
assembly; the first fixed, the second mated concentric (cylinder faces) and
coincident (Front Planes), so it can only turn about z. A rotary motor
(``CreateDefinition(78)``) on the free disc's cylinder, ``ConstantSpeedMotor``
SPEED, 1 s calculated; the disc's angle read from ``IComponent2.Transform2``
at frames along the way.

Hand: an angle growing linearly; SPEED rpm gives 6 SPEED deg/s.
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
        path = os.path.join(folder, "motion_disc.SLDPRT")
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_circle(0, 0, 20)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=10))).is_success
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
        assert (await a.insert_component(path, 0.1, 0.0, 0.0)).is_success
        names = (await a.list_components()).data
        fixed, free = names[0], names[1]
        r = await a.add_mate(fixed, free, mate_type="concentric", face_a=[20, 0, 5], face_b=[20, 0, 5])
        p("concentric", r.is_success, r.error)
        r = await a.add_mate(fixed, free, "Front Plane", "Front Plane", "coincident")
        p("coincident", r.is_success, r.error)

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
            disc = comps[free]
            sel = FaceEdgeSelector(a)
            face = sel.face_at_point(sel.component_faces(disc), [20, 0, 5])
            p("face", face.handle is not None)
            motor = tryp("CreateDefinition(78)", lambda: study.CreateDefinition(78))
            motor = _sw_type_info.flagged(motor, "ISimulationMotorFeatureData")
            flag(a, motor, "ConstantSpeedMotor")
            for n in ("MotorType", "MotionType", "DriveType", "Velocity", "Magnitude", "ReverseDirection"):
                p("  motor", n, a._attempt(lambda n=n: getattr(motor, n)))
            tryp("  Location", lambda: setattr(motor, "Location", face.handle))
            p("  location set", a._attempt(lambda: motor.Location) is not None)
            if os.environ.get("DIRREF"):
                tryp("  DirectionReference", lambda: setattr(motor, "DirectionReference", face.handle))
                p("  dirref set", a._attempt(lambda: motor.DirectionReference) is not None)
            if os.environ.get("EDGE"):
                edges = [e for e in sel.component_edges(disc)] if hasattr(sel, "component_edges") else []
                p("  edges", len(edges))
            if os.environ.get("RELATIVE"):
                tryp("  RelativeComponent", lambda: setattr(motor, "RelativeComponent", comps[fixed]))
            speed = float(os.environ.get("SPEED", "60"))
            tryp("  ConstantSpeedMotor", lambda: motor.ConstantSpeedMotor(speed))
            for n in ("MotionType", "Velocity", "Magnitude"):
                p("  motor after", n, a._attempt(lambda n=n: getattr(motor, n)))
            feat = tryp("CreateFeature", lambda: study.CreateFeature(motor))
            p("  feature", a._attempt(lambda: feat.Name))
            study.SetDuration(1.0)
            p("calculate", tryp("Calculate", lambda: study.Calculate()))
            for t in (0.0, 0.12, 0.24, 0.48, 1.0):
                study.SetTime(t + 1e-4)
                p("  t", t, free, angle_deg(disc, a), fixed, angle_deg(comps[fixed], a))

        a._handle_com_operation("motion", motion)
    finally:
        if not os.environ.get("KEEP"):
            for t in titles:
                p("close", t, a._attempt(lambda: a.swApp.CloseDoc(t), default="X"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
