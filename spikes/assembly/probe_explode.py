r"""Probe: exploded views (add-exploded-views, task 1.1).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\assembly\probe_explode.py <case>

Two 40 x 30 x 20 mm blocks in an assembly, the second at x = 80 mm, no
mates. Only documents the probe opened are closed, without saving.

Cases: step (CreateExplodedView first; one step along each axis), plane
(no CreateExplodedView; the component and an assembly plane selected with
mark 0), marks (component mark 1, plane mark 2).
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
from solidworks_mcp.adapters.solidworks.io import (
    _byref_int,
    _component_pairs,
    _component_transforms,
    _sw_type_info,
)

CASES = ("step", "plane", "marks", "created", "created_marks", "clean", "normals")
SCRATCH = os.path.join(tempfile.gettempdir(), "sw_probe_explode")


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


def null():
    import pythoncom
    import win32com.client as w

    return w.VARIANT(pythoncom.VT_DISPATCH, None)


async def assembly(a):
    os.makedirs(SCRATCH, exist_ok=True)
    path = os.path.join(SCRATCH, "explode_block.SLDPRT")
    assert (await a.create_part(template=template())).is_success
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(0, 0, 40, 30)).is_success
    assert (await a.exit_sketch()).is_success
    assert (await a.create_extrusion(ExtrusionParameters(depth=20))).is_success
    assert (await a.save_file(path)).is_success
    assert (await a.create_assembly()).is_success
    assert (await a.insert_component(path, 0.0, 0.0, 0.0)).is_success
    assert (await a.insert_component(path, 0.08, 0.0, 0.0)).is_success
    return (await a.list_components()).data


def positions(a, label):
    asm = _sw_type_info.flagged(a.currentModel, "IAssemblyDoc")
    for name, m in _component_transforms(a, asm).items():
        p(f"  [{label}] {name}", [round(v * 1000, 3) for v in m[9:12]])


def steps(a, cfg, label):
    n = tryp(
        f"[{label}] GetNumberOfExplodeSteps", lambda: cfg.GetNumberOfExplodeSteps()
    )
    for i in range(n or 0):
        s = _sw_type_info.flagged(cfg.GetExplodeStep(i), "IExplodeStep")
        flag(a, s, "GetNumOfComponents", "GetComponentName", "GetExplodeDirection")
        names = [
            a._attempt(lambda j=j: s.GetComponentName(j))
            for j in range(a._attempt(lambda: s.GetNumOfComponents(), default=0) or 0)
        ]
        p(
            "   step",
            a._attempt(lambda: s.Name),
            "type",
            a._attempt(lambda: s.ExplodeStepType),
            "distance",
            a._attempt(lambda: s.ExplodeDistance),
            "reverse",
            a._attempt(lambda: s.ReverseTranslationDirection),
            "components",
            names,
            "direction",
            a._attempt(lambda: s.GetExplodeDirection()),
        )


async def case_step(a):
    names = await assembly(a)
    p("components", names)
    model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
    asm = _sw_type_info.flagged(a.currentModel, "IAssemblyDoc")
    flag(
        a,
        asm,
        "CreateExplodedView",
        "ShowExploded2",
        "GetExplodedViewNames2",
        "GetExplodedViewCount2",
    )
    flag(
        a,
        model,
        "GetActiveConfiguration",
        "ClearSelection2",
        "IsExploded",
        "EditRebuild3",
    )
    positions(a, "start")
    tryp("CreateExplodedView", lambda: asm.CreateExplodedView())
    tryp("GetExplodedViewCount2", lambda: asm.GetExplodedViewCount2(""))
    cfg = _sw_type_info.flagged(model.GetActiveConfiguration(), "IConfiguration")
    flag(
        a,
        cfg,
        "AddExplodeStep2",
        "GetNumberOfExplodeSteps",
        "GetExplodeStep",
        "DeleteExplodeStep",
    )
    pairs = _component_pairs(a, asm)
    second = pairs[-1][1]
    flag(a, second, "Select4")
    for index, dist in ((0, 0.030), (1, 0.020), (2, 0.040)):
        model.ClearSelection2(True)
        tryp(f"select {pairs[-1][0]}", lambda: second.Select4(False, null(), False))
        err = _byref_int()
        tryp(
            f"AddExplodeStep2({dist}, dir {index})",
            lambda: cfg.AddExplodeStep2(
                dist, index, False, 0.0, 0, False, False, False, err
            ),
        )
        p("   error", getattr(err, "value", err))
        positions(a, f"after step dir {index}")
    model.ClearSelection2(True)
    steps(a, cfg, "steps")
    tryp("IsExploded", lambda: model.IsExploded())
    tryp("GetExplodedViewNames2", lambda: asm.GetExplodedViewNames2(""))
    tryp("ShowExploded2(False)", lambda: asm.ShowExploded2(False, ""))
    tryp("IsExploded", lambda: model.IsExploded())
    positions(a, "collapsed")
    tryp("ShowExploded2(True)", lambda: asm.ShowExploded2(True, ""))
    tryp("IsExploded", lambda: model.IsExploded())
    positions(a, "exploded")
    tryp(
        "DeleteExplodeStep(Explode Step2)",
        lambda: cfg.DeleteExplodeStep("Explode Step2"),
    )
    steps(a, cfg, "after delete")
    positions(a, "after delete")


async def _plane_steps(a, comp_mark, plane_mark, create=False):
    names = await assembly(a)
    model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
    asm = _sw_type_info.flagged(a.currentModel, "IAssemblyDoc")
    flag(
        a,
        asm,
        "ShowExploded2",
        "GetExplodedViewNames2",
        "GetExplodedViewCount2",
        "CreateExplodedView",
    )
    flag(
        a, model, "GetActiveConfiguration", "ClearSelection2", "IsExploded", "GetTitle"
    )
    title = str(model.GetTitle()).rsplit(".", 1)[0]
    positions(a, "start")
    if create:
        tryp("CreateExplodedView", lambda: asm.CreateExplodedView())
    cfg = _sw_type_info.flagged(model.GetActiveConfiguration(), "IConfiguration")
    flag(
        a,
        cfg,
        "AddExplodeStep2",
        "GetNumberOfExplodeSteps",
        "GetExplodeStep",
        "DeleteExplodeStep",
    )
    ext = model.Extension
    flag(a, ext, "SelectByID2")
    moving = names[-1]
    for plane, dist in (
        ("Right Plane", 0.030),
        ("Top Plane", 0.020),
        ("Front Plane", 0.040),
    ):
        model.ClearSelection2(True)
        tryp(
            f"select {moving} mark {comp_mark}",
            lambda: ext.SelectByID2(
                f"{moving}@{title}", "COMPONENT", 0, 0, 0, False, comp_mark, null(), 0
            ),
        )
        tryp(
            f"select {plane} mark {plane_mark}",
            lambda pl=plane: ext.SelectByID2(
                pl, "PLANE", 0, 0, 0, True, plane_mark, null(), 0
            ),
        )
        err = _byref_int()
        got = tryp(
            f"AddExplodeStep2({dist})",
            lambda d=dist: cfg.AddExplodeStep2(
                d, 0, False, 0.0, 0, False, False, False, err
            ),
        )
        p("   returned", type(got).__name__, "error", getattr(err, "value", err))
        positions(a, f"after {plane}")
    model.ClearSelection2(True)
    steps(a, cfg, "steps")
    tryp("GetExplodedViewNames2", lambda: asm.GetExplodedViewNames2(""))
    tryp("IsExploded", lambda: model.IsExploded())
    tryp("ShowExploded2(False, '')", lambda: asm.ShowExploded2(False, ""))
    positions(a, "collapsed")
    tryp("ShowExploded2(True, '')", lambda: asm.ShowExploded2(True, ""))
    positions(a, "exploded")
    n = a._attempt(lambda: cfg.GetNumberOfExplodeSteps(), default=0)
    if n:
        first = _sw_type_info.flagged(cfg.GetExplodeStep(n - 1), "IExplodeStep")
        name = a._attempt(lambda: first.Name)
        tryp(f"DeleteExplodeStep({name})", lambda: cfg.DeleteExplodeStep(name))
        steps(a, cfg, "after delete")
        positions(a, "after delete")


async def case_plane(a):
    await _plane_steps(a, 0, 0)


async def case_marks(a):
    await _plane_steps(a, 1, 2)


async def case_created(a):
    await _plane_steps(a, 0, 0, create=True)


async def case_created_marks(a):
    await _plane_steps(a, 1, 2, create=True)


def step_xforms(a, cfg, label):
    n = a._attempt(lambda: cfg.GetNumberOfExplodeSteps(), default=0) or 0
    for i in range(n):
        s = _sw_type_info.flagged(cfg.GetExplodeStep(i), "IExplodeStep")
        flag(
            a,
            s,
            "GetComponentXform",
            "GetExplodeDirection",
            "GetNumOfComponents",
            "GetComponentName",
        )
        xf = a._attempt(lambda: s.GetComponentXform())
        d = _byref_int()
        ent = a._attempt(lambda: s.GetExplodeDirection(d))
        names = [
            a._attempt(lambda j=j: s.GetComponentName(j))
            for j in range(a._attempt(lambda: s.GetNumOfComponents(), default=0) or 0)
        ]
        p(
            f"  [{label}] {a._attempt(lambda: s.Name)} {names} dist {a._attempt(lambda: s.ExplodeDistance)}",
            "xform",
            None if xf is None else [round(float(v), 4) for v in list(xf)[:13]],
            "dir entity",
            type(ent).__name__,
            "dir index",
            getattr(d, "value", d),
        )


async def case_normals(a, index=2):
    names = await assembly(a)
    model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
    asm = _sw_type_info.flagged(a.currentModel, "IAssemblyDoc")
    flag(a, asm, "ShowExploded2", "CreateExplodedView")
    flag(
        a,
        model,
        "GetActiveConfiguration",
        "ClearSelection2",
        "GetTitle",
        "EditRebuild3",
    )
    title = str(model.GetTitle()).rsplit(".", 1)[0]
    cfg = _sw_type_info.flagged(model.GetActiveConfiguration(), "IConfiguration")
    flag(
        a,
        cfg,
        "AddExplodeStep2",
        "GetNumberOfExplodeSteps",
        "GetExplodeStep",
        "DeleteExplodeStep",
    )
    asm.CreateExplodedView()
    cfg.DeleteExplodeStep("Chain1")
    positions(a, "start")
    ext = model.Extension
    flag(a, ext, "SelectByID2")
    moving = names[-1]
    for plane, dist, rev in (
        ("Right Plane", 0.030, False),
        ("Top Plane", 0.020, False),
        ("Front Plane", 0.040, True),
    ):
        model.ClearSelection2(True)
        ext.SelectByID2(f"{moving}@{title}", "COMPONENT", 0, 0, 0, False, 1, null(), 0)
        ext.SelectByID2(plane, "PLANE", 0, 0, 0, True, 2, null(), 0)
        err = _byref_int()
        tryp(
            f"AddExplodeStep2({dist}, {plane}, index {index}, reverse {rev})",
            lambda d=dist, r=rev: cfg.AddExplodeStep2(
                d, index, r, 0.0, 0, False, False, False, err
            ),
        )
        p("   error", getattr(err, "value", err))
        model.ClearSelection2(True)
        model.EditRebuild3()
        positions(a, f"after {plane}")
    step_xforms(a, cfg, "steps")


async def case_clean(a):
    names = await assembly(a)
    model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
    asm = _sw_type_info.flagged(a.currentModel, "IAssemblyDoc")
    flag(a, asm, "ShowExploded2", "CreateExplodedView")
    flag(
        a,
        model,
        "GetActiveConfiguration",
        "ClearSelection2",
        "IsExploded",
        "GetTitle",
        "EditRebuild3",
    )
    title = str(model.GetTitle()).rsplit(".", 1)[0]
    cfg = _sw_type_info.flagged(model.GetActiveConfiguration(), "IConfiguration")
    flag(
        a,
        cfg,
        "AddExplodeStep2",
        "GetNumberOfExplodeSteps",
        "GetExplodeStep",
        "DeleteExplodeStep",
    )
    positions(a, "start")
    tryp("CreateExplodedView", lambda: asm.CreateExplodedView())
    step_xforms(a, cfg, "after create")
    positions(a, "after create")
    tryp("DeleteExplodeStep(Chain1)", lambda: cfg.DeleteExplodeStep("Chain1"))
    positions(a, "after deleting Chain1")
    ext = model.Extension
    flag(a, ext, "SelectByID2")
    moving = names[-1]
    for plane, dist in (("Right Plane", 0.030), ("Top Plane", 0.020)):
        model.ClearSelection2(True)
        ext.SelectByID2(f"{moving}@{title}", "COMPONENT", 0, 0, 0, False, 1, null(), 0)
        ext.SelectByID2(plane, "PLANE", 0, 0, 0, True, 2, null(), 0)
        err = _byref_int()
        got = tryp(
            f"AddExplodeStep2({dist}, {plane})",
            lambda d=dist: cfg.AddExplodeStep2(
                d, 0, False, 0.0, 0, False, False, False, err
            ),
        )
        p("   error", getattr(err, "value", err), type(got).__name__)
        model.ClearSelection2(True)
        tryp("EditRebuild3", lambda: model.EditRebuild3())
        positions(a, f"after {plane}")
        step_xforms(a, cfg, f"after {plane}")
    tryp("ShowExploded2(False)", lambda: asm.ShowExploded2(False, "Exploded View1"))
    tryp("IsExploded", lambda: model.IsExploded())
    positions(a, "collapsed (named)")
    tryp("ShowExploded2(True)", lambda: asm.ShowExploded2(True, "Exploded View1"))
    tryp("IsExploded", lambda: model.IsExploded())
    positions(a, "exploded (named)")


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
        sys.exit(f"usage: probe_explode.py {{{'|'.join(CASES)}}}")
    asyncio.run(main(sys.argv[1]))
