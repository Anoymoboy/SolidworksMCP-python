r"""Probe: a 3D section view (the model cut on screen).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\display\probe_section_view.py OUT_DIR

A 40 x 30 x 20 mm block. IModelViewManager.CreateSectionViewData, the first
plane set to Front/Right Plane with an offset, CreateSectionView, then
GetSectionViewData read back, a picture saved, and RemoveSectionView.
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

OUT = sys.argv[1] if len(sys.argv) > 1 else "."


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


def describe(a, data):
    if data is None:
        return None
    d = _sw_type_info.flagged(data, "ISectionViewData")
    out = {}
    for prop in ("FirstOffset", "FirstReverseDirection", "SectionedBodies", "GraphicsOnlySection", "ShowSectionCap", "SecondPlane", "FirstRotationX"):
        out[prop] = a._attempt(lambda: getattr(d, prop), default="ERR")
    fp = a._attempt(lambda: d.FirstPlane, default="ERR")
    out["FirstPlane"] = a._attempt(lambda: _sw_type_info.flagged(fp, "IFeature").Name, default=repr(fp)[:60])
    return out


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    title = None
    try:
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(0, 0, 40, 30)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=20))).is_success
        m = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, m, "GetTitle", "FeatureByName", "ShowNamedView2", "ViewZoomtofit2", "SaveAs3")
        title = m.GetTitle()
        mvm = _sw_type_info.flagged(m.ModelViewManager, "IModelViewManager")
        flag(a, mvm, "CreateSectionViewData", "CreateSectionView", "GetSectionViewData", "RemoveSectionView")
        tryp("data before", lambda: describe(a, mvm.GetSectionViewData("")))
        m.ShowNamedView2("*Isometric", 7)
        m.ViewZoomtofit2()
        for plane, offset in (("Right Plane", 0.02),):
            data = tryp("CreateSectionViewData", lambda: mvm.CreateSectionViewData())
            if data is None:
                return
            d = _sw_type_info.flagged(data, "ISectionViewData")
            feat = m.FeatureByName(plane)
            tryp(f"FirstPlane = {plane}", lambda: setattr(d, "FirstPlane", feat))
            tryp(f"FirstOffset = {offset}", lambda: setattr(d, "FirstOffset", offset))
            tryp("  set data", lambda: describe(a, d))
            tryp("CreateSectionView", lambda: mvm.CreateSectionView(d))
            for vn in ("", "*Isometric", a._attempt(lambda: m.ActiveView.Title, default="?"), "Section View 1"):
                tryp(f"GetSectionViewData({vn!r})", lambda: describe(a, mvm.GetSectionViewData(vn)))
            tryp("ActiveView", lambda: m.ActiveView)
            path = os.path.join(OUT, f"section_{plane.split()[0].lower()}.png")
            tryp("save image", lambda: m.Extension.SaveAs3(path, 0, 1, None, None, None, None) if False else None)
            r = await a.export_image({"file_path": path, "format_type": "png", "width": 800, "height": 600}) if hasattr(a, "export_image") else None
            p("  export_image", None if r is None else (r.is_success, r.error))
            tryp("RemoveSectionView", lambda: mvm.RemoveSectionView())
            tryp("after remove ''", lambda: describe(a, mvm.GetSectionViewData("")))
    finally:
        if title:
            p("close", a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
