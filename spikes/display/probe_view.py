r"""Probe: set the on-screen view (add-set-view).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\display\probe_view.py

A 40 x 30 x 20 mm block. Questions: what IModelView.Orientation3 reads after
ShowNamedView2 for each standard view, how Scale2 moves with zoom in and
zoom to fit, and which DisplayMode values stick. Only documents the probe
opened are closed, without saving.
"""

# ruff: noqa: B023 - each lambda runs at once, inside its own loop pass

from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "assembly"))

from probe_explode import open_titles, p, template, tryp  # noqa: E402

from solidworks_mcp.adapters.base import ExtrusionParameters  # noqa: E402
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter  # noqa: E402
from solidworks_mcp.adapters.solidworks.com_utils import flag  # noqa: E402
from solidworks_mcp.adapters.solidworks.io import _sw_type_info  # noqa: E402


def view(a):
    model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
    flag(
        a,
        model,
        "ShowNamedView2",
        "ViewZoomtofit2",
        "ViewZoomin",
        "ViewZoomout",
        "GraphicsRedraw2",
        "ViewDisplayShaded",
        "ViewDisplayWireframe",
        "ViewDisplayHiddenremoved",
        "ViewDisplayHiddengreyed",
    )
    mv = _sw_type_info.flagged(model.ActiveView, "IModelView")
    return model, mv


def read(a, label):
    _model, mv = view(a)
    t = a._attempt(lambda: mv.Orientation3, default=None)
    data = None
    if t is not None:
        t = _sw_type_info.flagged(t, "IMathTransform")
        data = a._attempt(lambda: [round(float(v), 4) for v in t.ArrayData][:13])
    p(
        f"[{label}] scale",
        a._attempt(lambda: round(float(mv.Scale2), 6)),
        "mode",
        a._attempt(lambda: mv.DisplayMode),
        "rot",
        data[:9] if data else None,
        "rest",
        data[9:] if data else None,
    )


async def run(a):
    assert (await a.create_part(template=template())).is_success
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(0, 0, 40, 30)).is_success
    assert (await a.exit_sketch()).is_success
    assert (await a.create_extrusion(ExtrusionParameters(depth=20))).is_success
    model, mv = view(a)
    read(a, "start")
    for name, code in (
        ("front", 1),
        ("back", 2),
        ("left", 3),
        ("right", 4),
        ("top", 5),
        ("bottom", 6),
        ("isometric", 7),
        ("dimetric", 8),
        ("trimetric", 9),
    ):
        tryp(f"ShowNamedView2({name})", lambda: model.ShowNamedView2("", code))
        read(a, name)
    tryp("ViewZoomtofit2", lambda: model.ViewZoomtofit2())
    read(a, "fit")
    for _ in range(3):
        tryp("ViewZoomin", lambda: model.ViewZoomin())
    read(a, "zoomed in x3")
    tryp("ViewZoomtofit2", lambda: model.ViewZoomtofit2())
    read(a, "fit again")
    tryp("Scale2 = half", lambda: setattr(mv, "Scale2", float(mv.Scale2) / 2))
    read(a, "scale halved")
    tryp("ViewZoomtofit2", lambda: model.ViewZoomtofit2())
    read(a, "fit after halving")
    for mode in range(1, 8):
        tryp(f"DisplayMode = {mode}", lambda: setattr(mv, "DisplayMode", mode))
        read(a, f"mode {mode}")
    for call in (
        "ViewDisplayWireframe",
        "ViewDisplayHiddengreyed",
        "ViewDisplayHiddenremoved",
        "ViewDisplayShaded",
    ):
        tryp(call, lambda: getattr(model, call)())
        read(a, call)
    ext = model.Extension
    flag(a, ext, "ViewDisplayRealView")
    flag(a, mv, "GetDisplayState")
    for name in ("DisplayMode",):
        tryp(f"model.Extension has {name}", lambda: getattr(ext, name))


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
