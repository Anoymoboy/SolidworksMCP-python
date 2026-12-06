r"""Probe: the motion_study module end to end (add-motion-study).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_motion_module.py <folder>

Discs as in ``probe_motion_motor.py`` plus a free block: the motor case turns
the mated disc at 60 rpm for 1 s (360 deg; 1 rev/s), and gravity drops the
free block (1 225.8 mm at 0.5 s).
"""

from __future__ import annotations

import asyncio
import glob
import os
import sys

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info
from solidworks_mcp.adapters.solidworks.motion_study import SolidWorksMotionStudyMixin


class Adapter(SolidWorksMotionStudyMixin, PyWin32Adapter):
    pass


def p(*a):
    print(*a, flush=True)


def template():
    found = sorted(glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT"))
    return found[-1] if found else None


async def main(folder):
    os.makedirs(folder, exist_ok=True)
    a = Adapter({})
    await a.connect()
    titles = []
    try:
        disc = os.path.join(folder, "motion_disc.SLDPRT")
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_circle(0, 0, 20)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=10))).is_success
        assert (await a.save_file(disc)).is_success
        model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, model, "GetTitle")
        titles.append(model.GetTitle())
        assert (await a.create_assembly()).is_success
        asm = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, asm, "GetTitle")
        titles.insert(0, asm.GetTitle())
        assert (await a.insert_component(disc, 0.0, 0.0, 0.0)).is_success
        assert (await a.insert_component(disc, 0.1, 0.0, 0.0)).is_success
        assert (await a.insert_component(disc, 0.0, 0.2, 0.0)).is_success
        fixed, spun, dropped = sorted((await a.list_components()).data)
        p("components", fixed, spun, dropped)
        p("concentric", (await a.add_mate(fixed, spun, mate_type="concentric", face_a=[20, 0, 5], face_b=[20, 0, 5])).error)
        p("coincident", (await a.add_mate(fixed, spun, "Front Plane", "Front Plane", "coincident")).error)

        r = await a.create_motion_study("Spin", 1.0, "-y")
        p("create", r.is_success, r.error, r.data)
        r = await a.add_motion_motor(spun, [20, 0, 5], 60)
        p("motor", r.is_success, r.error, r.data)
        r = await a.add_motion_motor(spun, [0, 0, 10], 60)
        p("motor on a flat face", r.is_success, r.error)
        r = await a.run_motion_study()
        p("run", r.is_success, r.error, r.data)
        r = await a.get_motion_results([spun, dropped, fixed], max_samples=6)
        p("results", r.is_success, r.error)
        for name, got in ((r.data or {}).get("components") or {}).items():
            p(" ", name, {k: v for k, v in got.items() if k != "frames"})
            for row in got["frames"]:
                p("    ", row)
    finally:
        if not os.environ.get("KEEP"):
            for t in titles:
                p("close", t, a._attempt(lambda t=t: a.swApp.CloseDoc(t), default="X"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
