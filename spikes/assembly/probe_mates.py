r"""Probe: list, edit and delete mates (add-mate-editing, task 1.1).

One case per process, in process through the adapter:

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\assembly\probe_mates.py <case>

Two 40 x 30 x 20 mm blocks are saved to a scratch folder and inserted into an
assembly (the first is fixed); block 2 gets a coincident Top Plane mate and a
15 mm distance mate between the Front Planes, or (case angle) a 30 degree
angle mate between the Right Planes. Only documents the probe opened are
closed, without saving.

Cases: list, edit, angle, delete.
"""

# ruff: noqa: B023 - each lambda runs at once, inside its own loop pass

from __future__ import annotations

import asyncio
import glob
import os
import sys
import tempfile

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _component_transforms, _sw_type_info

CASES = ("list", "edit", "angle", "delete")
SCRATCH = os.path.join(tempfile.gettempdir(), "sw_probe_mates")


def p(*a):
    print(*a, flush=True)


def template():
    found = sorted(
        glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT")
    )
    return found[-1] if found else None


def tryp(label, fn):
    try:
        got = fn()
        p(label, got)
        return got
    except Exception as exc:  # noqa: BLE001 - a probe reports every failure
        p(label, "raised", repr(exc)[:300])
        return None


async def assembly(a, angle=False):
    os.makedirs(SCRATCH, exist_ok=True)
    path = os.path.join(SCRATCH, "mate_block.SLDPRT")
    assert (await a.create_part(template=template())).is_success
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(0, 0, 40, 30)).is_success
    assert (await a.exit_sketch()).is_success
    assert (await a.create_extrusion(ExtrusionParameters(depth=20))).is_success
    assert (await a.save_file(path)).is_success
    assert (await a.create_assembly()).is_success
    assert (await a.insert_component(path, 0.0, 0.0, 0.0)).is_success
    assert (await a.insert_component(path, 0.08, 0.0, 0.05)).is_success
    names = (await a.list_components()).data
    p("components", names)
    first, second = names[0], names[1]
    r = await a.add_mate(first, second, "Top Plane", "Top Plane", "coincident")
    p("coincident", r.is_success, r.error)
    if angle:
        r = await a.add_mate(
            first, second, "Right Plane", "Right Plane", "angle", angle=30
        )
    else:
        r = await a.add_mate(
            first, second, "Front Plane", "Front Plane", "distance", distance=15
        )
    p("second mate", r.is_success, r.data, r.error)
    return first, second


def mates(a, label):
    model = a.currentModel
    feat = a._attempt(lambda: model.FirstFeature())
    found = []
    while feat is not None:
        f = _sw_type_info.flagged(feat, "IFeature")
        flag(a, f, "GetTypeName2", "GetNextFeature", "GetFirstSubFeature")
        if a._attempt(lambda f=f: f.GetTypeName2()) == "MateGroup":
            sub = a._attempt(lambda f=f: f.GetFirstSubFeature())
            while sub is not None:
                s = _sw_type_info.flagged(sub, "IFeature")
                flag(
                    a,
                    s,
                    "GetTypeName2",
                    "GetNextSubFeature",
                    "GetSpecificFeature2",
                    "IsSuppressed2",
                )
                found.append(s)
                sub = a._attempt(lambda s=s: s.GetNextSubFeature())
        feat = a._attempt(lambda f=f: f.GetNextFeature())
    p(f"[{label}] {len(found)} mates")
    for s in found:
        name = a._attempt(lambda s=s: s.Name)
        kind = a._attempt(lambda s=s: s.GetTypeName2())
        sup = a._attempt(lambda s=s: s.IsSuppressed2(1, None))
        mate = _sw_type_info.flagged(
            a._attempt(lambda s=s: s.GetSpecificFeature2()), "IMate2"
        )
        flag(a, mate, "GetMateEntityCount", "MateEntity")
        info = {
            "type": a._attempt(lambda: mate.Type),
            "alignment": a._attempt(lambda: mate.Alignment),
            "flipped": a._attempt(lambda: mate.Flipped),
            "count": a._attempt(lambda: mate.GetMateEntityCount()),
        }
        comps = []
        for i in range(info["count"] or 0):
            ent = a._attempt(lambda i=i: mate.MateEntity(i))
            comp = a._attempt(lambda e=ent: e.ReferenceComponent)
            comps.append(a._attempt(lambda c=comp: c.Name2))
        info["components"] = comps
        dd = a._attempt(lambda: mate.DisplayDimension)
        if dd is not None:
            d = _sw_type_info.flagged(dd, "IDisplayDimension")
            flag(a, d, "GetDimension2")
            dim = a._attempt(lambda: d.GetDimension2(0))
            info["dim"] = a._attempt(lambda: (dim.FullName, dim.SystemValue))
        p("  ", name, kind, "suppressed", sup, info)
    return found


def positions(a, label):
    asm = _sw_type_info.flagged(a.currentModel, "IAssemblyDoc")
    t = _component_transforms(a, asm)
    for name, m in t.items():
        p(f"  [{label}] {name} origin mm", [round(v * 1000, 3) for v in m[9:12]])
    return t


async def case_list(a):
    await assembly(a)
    positions(a, "start")
    mates(a, "list")


async def case_edit(a):
    await assembly(a)
    positions(a, "before")
    found = mates(a, "before")
    dist = next(
        s
        for s in found
        if "Distance" in (a._attempt(lambda s=s: s.GetTypeName2()) or "")
    )
    mate = _sw_type_info.flagged(dist.GetSpecificFeature2(), "IMate2")
    dd = _sw_type_info.flagged(mate.DisplayDimension, "IDisplayDimension")
    flag(a, dd, "GetDimension2")
    dim = _sw_type_info.flagged(dd.GetDimension2(0), "IDimension")
    flag(a, dim, "SetSystemValue3")
    tryp(
        "SetSystemValue3(0.030, 2 all configs)",
        lambda: dim.SetSystemValue3(0.030, 2, None),
    )
    flag(a, a.currentModel, "EditRebuild3")
    tryp("EditRebuild3", lambda: a.currentModel.EditRebuild3())
    positions(a, "after 30")
    mates(a, "after 30")
    tryp("Flipped = True", lambda: setattr(mate, "Flipped", True))
    tryp("EditRebuild3", lambda: a.currentModel.EditRebuild3())
    positions(a, "after flip")
    mates(a, "after flip")


async def case_angle(a):
    await assembly(a, angle=True)
    positions(a, "before")
    found = mates(a, "angle")
    ang = next(
        s for s in found if "Angle" in (a._attempt(lambda s=s: s.GetTypeName2()) or "")
    )
    mate = _sw_type_info.flagged(ang.GetSpecificFeature2(), "IMate2")
    dd = _sw_type_info.flagged(mate.DisplayDimension, "IDisplayDimension")
    flag(a, dd, "GetDimension2")
    dim = _sw_type_info.flagged(dd.GetDimension2(0), "IDimension")
    flag(a, dim, "SetSystemValue3")
    import math

    tryp(
        "SetSystemValue3(60 deg)",
        lambda: dim.SetSystemValue3(math.radians(60), 2, None),
    )
    tryp("EditRebuild3", lambda: a.currentModel.EditRebuild3())
    positions(a, "after 60")
    mates(a, "after 60")


async def case_delete(a):
    first, second = await assembly(a)
    found = mates(a, "before")
    name = a._attempt(lambda: found[-1].Name)
    p("deleting", name)
    r = await a.delete_feature(name)
    p("delete_feature", r.is_success, r.data, r.error)
    positions(a, "after delete")
    mates(a, "after delete")


def open_titles(a):
    docs = a._attempt(lambda: a.swApp.GetDocuments(), default=None) or []
    titles = []
    for doc in docs:
        doc = _sw_type_info.flagged(doc, "IModelDoc2")
        flag(a, doc, "GetTitle")
        title = a._attempt(lambda d=doc: d.GetTitle())
        if title:
            titles.append(str(title))
    return titles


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
        sys.exit(f"usage: probe_mates.py {{{'|'.join(CASES)}}}")
    asyncio.run(main(sys.argv[1]))
