r"""Probe: exploded views per configuration (add-explode-configurations).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\assembly\probe_explode_configurations.py

Two 40 x 30 x 20 mm blocks in an assembly (the second at x = 80 mm), a second
configuration "Spread". Questions: are exploded views per configuration, what
do GetExplodedViewNames2(config) / GetExplodedViewConfigurationName return,
can one configuration hold two exploded views and which one do steps go to,
and does ShowExploded2 on another configuration's view switch to it.
Only documents the probe opened are closed, without saving.
"""

# ruff: noqa: B023 - each lambda runs at once, inside its own loop pass

from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from probe_explode import (  # noqa: E402
    assembly,
    null,
    open_titles,
    p,
    positions,
    step_xforms,
    tryp,
)

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter  # noqa: E402
from solidworks_mcp.adapters.solidworks.com_utils import flag  # noqa: E402
from solidworks_mcp.adapters.solidworks.io import (  # noqa: E402
    _byref_int,
    _sw_type_info,
)


def docs(a):
    model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
    asm = _sw_type_info.flagged(a.currentModel, "IAssemblyDoc")
    flag(
        a,
        asm,
        "CreateExplodedView",
        "ShowExploded2",
        "GetExplodedViewNames2",
        "GetExplodedViewCount2",
        "GetExplodedViewConfigurationName",
    )
    flag(
        a,
        model,
        "GetActiveConfiguration",
        "ClearSelection2",
        "IsExploded",
        "GetTitle",
        "EditRebuild3",
        "ShowConfiguration2",
        "GetConfigurationNames",
        "GetConfigurationByName",
    )
    cfg = _sw_type_info.flagged(model.GetActiveConfiguration(), "IConfiguration")
    flag(
        a,
        cfg,
        "AddExplodeStep2",
        "GetNumberOfExplodeSteps",
        "GetExplodeStep",
        "DeleteExplodeStep",
    )
    return model, asm, cfg


def survey(a, label):
    model, asm, cfg = docs(a)
    p(f"--- {label}: active", a._attempt(lambda: cfg.Name))
    for name in list(model.GetConfigurationNames() or []):
        views = tryp(
            f"  GetExplodedViewNames2({name})",
            lambda n=name: asm.GetExplodedViewNames2(n),
        )
        tryp(
            f"  GetExplodedViewCount2({name})",
            lambda n=name: asm.GetExplodedViewCount2(n),
        )
        for view in list(views or []) if not isinstance(views, str) else [views]:
            tryp(
                f"    GetExplodedViewConfigurationName({view})",
                lambda v=view: asm.GetExplodedViewConfigurationName(v),
            )
        other = _sw_type_info.flagged(
            a._attempt(lambda n=name: model.GetConfigurationByName(n)),
            "IConfiguration",
        )
        flag(a, other, "GetNumberOfExplodeSteps")
        tryp(
            f"  steps of {name} (by name)",
            lambda o=other: o.GetNumberOfExplodeSteps(),
        )
    tryp("  IsExploded", lambda: model.IsExploded())
    step_xforms(a, cfg, f"{label} active steps")


def add_step(a, moving, plane, dist):
    model, _asm, cfg = docs(a)
    title = str(model.GetTitle()).rsplit(".", 1)[0]
    ext = model.Extension
    flag(a, ext, "SelectByID2")
    model.ClearSelection2(True)
    ext.SelectByID2(f"{moving}@{title}", "COMPONENT", 0, 0, 0, False, 1, null(), 0)
    ext.SelectByID2(plane, "PLANE", 0, 0, 0, True, 2, null(), 0)
    err = _byref_int()
    got = tryp(
        f"AddExplodeStep2({dist}, {plane})",
        lambda: cfg.AddExplodeStep2(dist, 2, False, 0.0, 0, False, False, False, err),
    )
    p("   error", getattr(err, "value", err), type(got).__name__)
    model.ClearSelection2(True)
    model.EditRebuild3()


async def run(a):
    names = await assembly(a)
    moving = names[-1]
    model, asm, cfg = docs(a)
    p("start config", a._attempt(lambda: cfg.Name))
    # View in Default
    tryp("CreateExplodedView (Default)", lambda: asm.CreateExplodedView())
    _m, _a, cfg = docs(a)
    for s in ("Chain1",):
        tryp(f"DeleteExplodeStep({s})", lambda: cfg.DeleteExplodeStep(s))
    tryp("ShowExploded2 True", lambda: asm.ShowExploded2(True, ""))
    add_step(a, moving, "Right Plane", 0.030)
    positions(a, "Default view1 exploded")
    survey(a, "after Default view1")
    # Second view in the same configuration
    tryp("CreateExplodedView again (Default)", lambda: asm.CreateExplodedView())
    survey(a, "after second CreateExplodedView")
    _m, _a, cfg = docs(a)
    step_xforms(a, cfg, "steps now")
    add_step(a, moving, "Top Plane", 0.020)
    positions(a, "after step on 2nd view")
    survey(a, "after step on 2nd view")
    for view in ("Exploded View1", "Exploded View2"):
        tryp(f"ShowExploded2(True, {view})", lambda v=view: asm.ShowExploded2(True, v))
        _m, _a, cfg = docs(a)
        step_xforms(a, cfg, f"shown {view}")
        positions(a, f"shown {view}")
    for view in ("Exploded View1", "Exploded View2"):
        feat = a._attempt(lambda v=view: model.FeatureByName(v), default=None)
        p(f"FeatureByName({view})", type(feat).__name__)
        if feat is not None:
            feat = _sw_type_info.flagged(feat, "IFeature")
            flag(a, feat, "GetTypeName2", "GetSpecificFeature2")
            tryp("   type", lambda f=feat: f.GetTypeName2())
            tryp("   specific", lambda f=feat: type(f.GetSpecificFeature2()).__name__)
    # Second configuration
    manager = _sw_type_info.flagged(model.ConfigurationManager, "IConfigurationManager")
    flag(a, manager, "AddConfiguration2")
    tryp(
        "AddConfiguration2(Spread)",
        lambda: manager.AddConfiguration2("Spread", "", "", 0, "", "", True),
    )
    survey(a, "in Spread")
    tryp("CreateExplodedView (Spread)", lambda: asm.CreateExplodedView())
    _m, _a, cfg = docs(a)
    step_xforms(a, cfg, "Spread after create")
    for s in ("Chain1",):
        tryp(f"DeleteExplodeStep({s})", lambda: cfg.DeleteExplodeStep(s))
    tryp("ShowExploded2 True ''", lambda: asm.ShowExploded2(True, ""))
    add_step(a, moving, "Front Plane", 0.040)
    positions(a, "Spread exploded")
    survey(a, "after Spread step")
    # Show a Default view while Spread is active
    tryp(
        "ShowExploded2(True, Exploded View1) from Spread",
        lambda: asm.ShowExploded2(True, "Exploded View1"),
    )
    survey(a, "after showing Default's view from Spread")
    positions(a, "after showing Default's view from Spread")
    tryp(
        "ShowExploded2(False, Exploded View3)",
        lambda: asm.ShowExploded2(False, "Exploded View3"),
    )
    tryp("IsExploded", lambda: model.IsExploded())
    tryp(
        "ShowExploded2(False, Exploded View1)",
        lambda: asm.ShowExploded2(False, "Exploded View1"),
    )
    tryp("IsExploded", lambda: model.IsExploded())
    positions(a, "after collapsing View1")
    tryp("ShowConfiguration2(Default)", lambda: model.ShowConfiguration2("Default"))
    survey(a, "back in Default")
    tryp(
        "ShowExploded2(True, Exploded View3) from Default",
        lambda: asm.ShowExploded2(True, "Exploded View3"),
    )
    survey(a, "after showing Spread's view from Default")
    positions(a, "after showing Spread's view from Default")


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    before = set(open_titles(a))
    try:
        await run(a)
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
    asyncio.run(main())
