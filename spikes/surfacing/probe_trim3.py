"""Probe: trim as in the SW sample: tool selected (mark 0), PreTrimSurface, piece picked by SelectByID2 SURFACEBODY at a point."""
from __future__ import annotations
import asyncio, itertools
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.weldments import _flag
from probe_basic import sheets
from probe_select_kinds import NULL, selinfo
from probe_knit_fill import sdata
from probe_trim_extend import crossing, body_named

async def main():
    a = PyWin32Adapter({}); await a.connect()
    app = a.swApp
    for split, remove in itertools.product((True, False), (False, True)):
        m = await crossing(a)
        fm = _flag(m.FeatureManager, "PreTrimSurface", "PostTrimSurface")
        ext = _flag(m.Extension, "SelectByID2")
        _flag(m, "ShowNamedView2", "ViewZoomtofit2", "ForceRebuild3"); m.ShowNamedView2("*Isometric", 7); m.ViewZoomtofit2(); m.ForceRebuild3(True)
        tool = body_named(m, "Surface-Extrude1")
        _flag(tool, "Select2").Select2(False, sdata(m, 0))
        pre = fm.PreTrimSurface(False, split, False, remove)
        ok = ext.SelectByID2("", "SURFACEBODY", 0.025, 0.0, 0.01, True, 0, NULL, 0)
        info = selinfo(m)
        feat = fm.PostTrimSurface(True)
        print(f"split={split} remove={remove} pre={pre} pick={ok} sel={info} feat={feat is not None}", sheets(m))
        app.CloseAllDocuments(True)
    # mutual trim: both selected, pick the plane's +x piece and the extrude's +y piece
    m = await crossing(a)
    fm = _flag(m.FeatureManager, "PreTrimSurface", "PostTrimSurface")
    ext = _flag(m.Extension, "SelectByID2")
    _flag(m, "ShowNamedView2", "ViewZoomtofit2"); m.ShowNamedView2("*Isometric", 7); m.ViewZoomtofit2()
    for n in ("Surface-Extrude1", "Surface-Plane1"):
        _flag(body_named(m, n), "Select2").Select2(True, sdata(m, 0))
    pre = fm.PreTrimSurface(True, True, False, False)
    p1 = ext.SelectByID2("", "SURFACEBODY", 0.025, 0.0, 0.01, True, 0, NULL, 0)
    p2 = ext.SelectByID2("", "SURFACEBODY", 0.0, 0.015, 0.0, True, 0, NULL, 0)
    feat = fm.PostTrimSurface(True)
    print("mutual", pre, p1, p2, feat is not None, sheets(m))
    app.CloseAllDocuments(True)

if __name__ == "__main__":
    asyncio.run(main())
