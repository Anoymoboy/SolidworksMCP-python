r"""Probe: sketch fillet, chamfer and split (add-sketch-corners, task 1.1).

One case per process, in process through the adapter:

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\sketch_edits\probe_sketch_corners.py <case>

A 60 x 40 mm profile of four lines on the Front Plane; the corner at
(60, 40) between the right and top lines is edited, the profile extruded
10 mm and the volume compared with the hand value. Only documents the probe
opened are closed, without saving.

Cases: fillet, chamfer, chamfer2, order, angle, split.
"""

from __future__ import annotations

import asyncio
import glob
import math
import sys

from probe_sketch_edits import manager, open_titles, p, segments, select, tryp

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import part_features as pf
from solidworks_mcp.adapters.solidworks.com_utils import flag

CASES = ("fillet", "chamfer", "chamfer2", "order", "angle", "split")


def template():
    found = sorted(
        glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT")
    )
    return found[-1] if found else None


async def profile(a):
    assert (await a.create_part(template=template())).is_success
    assert (await a.create_sketch("Front")).is_success
    ids = []
    for line in ((0, 0, 60, 0), (60, 0, 60, 40), (60, 40, 0, 40), (0, 40, 0, 0)):
        ids.append((await a.add_line(*line)).data)
    p("ids", ids)
    segments(a, "before")
    m = manager(a)
    flag(a, m, "CreateFillet", "CreateChamfer", "SplitOpenSegment")
    return ids, m


async def extrude(a, hand):
    segments(a, "after edit")
    r = await a.exit_sketch()
    p("exit", r.is_success, r.error)
    r = await a.create_extrusion(ExtrusionParameters(depth=10))
    p("extrude", r.is_success, r.error)
    p("volume", pf.snapshot(a)["volume_mm3"], "hand", hand)


async def case_fillet(a):
    ids, m = await profile(a)
    select(a, ids[1], ids[2])
    got = tryp("CreateFillet(0.010, 1)", lambda: m.CreateFillet(0.010, 1))
    p("  returned", type(got).__name__)
    await extrude(a, round(24000 - (100 - 25 * math.pi) * 10, 3))


async def case_chamfer(a):
    ids, m = await profile(a)
    select(a, ids[1], ids[2])
    got = tryp(
        "CreateChamfer(0, 0.010, pi/4)", lambda: m.CreateChamfer(0, 0.010, math.pi / 4)
    )
    p("  returned", type(got).__name__)
    await extrude(a, 23500)


async def case_chamfer2(a):
    ids, m = await profile(a)
    select(a, ids[1], ids[2])
    got = tryp(
        "CreateChamfer(1, 0.010, 0.020)", lambda: m.CreateChamfer(1, 0.010, 0.020)
    )
    p("  returned", type(got).__name__)
    await extrude(a, 24000 - 1000)


async def case_order(a):
    ids, m = await profile(a)
    select(a, ids[2], ids[1])  # top first, then right
    tryp(
        "CreateChamfer(1, 0.010, 0.020) top first",
        lambda: m.CreateChamfer(1, 0.010, 0.020),
    )
    await extrude(a, 24000 - 1000)


async def case_angle(a):
    ids, m = await profile(a)
    select(a, ids[1], ids[2])
    tryp(
        "CreateChamfer(0, 0.010, 30 deg)",
        lambda: m.CreateChamfer(0, 0.010, math.radians(30)),
    )
    await extrude(a, round(24000 - 0.5 * 10 * 10 * math.tan(math.radians(30)) * 10, 3))


async def case_split(a):
    assert (await a.create_part(template=template())).is_success
    assert (await a.create_sketch("Top")).is_success
    line = (await a.add_line(0, 0, 60, 0)).data
    segments(a, "before")
    m = manager(a)
    flag(a, m, "SplitOpenSegment")
    a.currentModel.ClearSelection2(True)
    got = tryp(
        "SplitOpenSegment(sketch 0.030, 0, 0) unselected",
        lambda: m.SplitOpenSegment(0.030, 0.0, 0.0),
    )
    p("  returned", got)
    segments(a, "after unselected split")
    select(a, line)
    got = tryp(
        "SplitOpenSegment(sketch 0.045, 0, 0) selected",
        lambda: m.SplitOpenSegment(0.045, 0.0, 0.0),
    )
    p("  returned", got)
    segments(a, "after selected split")


async def main(case):
    a = PyWin32Adapter({})
    await a.connect()
    before = set(open_titles(a))
    p("already open (left alone)", sorted(before))
    try:
        await globals()[f"case_{case}"](a)
    finally:
        for title in open_titles(a):
            if title not in before:
                p(
                    "close",
                    title,
                    a._attempt(lambda t=title: a.swApp.CloseDoc(t), default="X"),
                )
        await a.disconnect()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(f"usage: probe_sketch_corners.py {{{'|'.join(CASES)}}}")
    asyncio.run(main(sys.argv[1]))
