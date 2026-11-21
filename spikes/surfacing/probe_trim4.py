"""Probe: does the picked point choose the kept/removed piece?"""
from __future__ import annotations
import asyncio, itertools
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from probe_select_kinds import NULL, selinfo
from probe_knit_fill import sdata, bodies
from probe_trim_extend import crossing, body_named

def boxes(m):
    return [(b.Name, [round(v * 1000) for v in _flag(b, "GetBodyBox").GetBodyBox()]) for b in bodies(m)]

async def main():
    a = PyWin32Adapter({}); await a.connect()
    app = a.swApp
    for x, remove, how in itertools.product((0.025, -0.025), (False, True), ("byid", "pre_bodies")):
        m = await crossing(a)
        _flag(m, "ShowNamedView2", "ViewZoomtofit2", "ForceRebuild3"); m.ShowNamedView2("*Isometric", 7); m.ViewZoomtofit2()
        fm = _flag(m.FeatureManager, "PreTrimSurface", "PostTrimSurface", "GetPreTrimmedBodies")
        ext = _flag(m.Extension, "SelectByID2")
        tool = body_named(m, "Surface-Extrude1"); target = body_named(m, "Surface-Plane1")
        _flag(tool, "Select2").Select2(False, sdata(m, 0))
        pre = fm.PreTrimSurface(False, True, False, remove)
        if how == "byid":
            ok = ext.SelectByID2("", "SURFACEBODY", x, 0.0, 0.01, True, 0, NULL, 0)
        else:
            pieces = as_list(fm.GetPreTrimmedBodies(target)) + as_list(fm.GetPreTrimmedBodies(tool))
            ok = len(pieces)
        info = selinfo(m)
        feat = fm.PostTrimSurface(True)
        print(f"x={x} remove={remove} how={how} pick={ok} sel={info} feat={feat is not None}", boxes(m))
        app.CloseAllDocuments(True)

if __name__ == "__main__":
    asyncio.run(main())
