"""Probe: face normal via EvaluateAtPoint; pick in the standard view facing that normal."""
from __future__ import annotations
import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.features import _null_callout
from solidworks_mcp.adapters.solidworks.weldments import _flag
from probe_trim5 import setup
from probe_trim8 import boxes

VIEWS = {(0, 0, 1): 1, (0, 0, -1): 2, (-1, 0, 0): 3, (1, 0, 0): 4, (0, 1, 0): 5, (0, -1, 0): 6}

async def main():
    a = PyWin32Adapter({}); await a.connect(); app = a.swApp
    m = await setup(a, "mid")
    for pt in ((0.025, 0, 0.01), (0, 0.015, 0.01)):
        face = a._sf_pick(m, "face", [v * 1000 for v in pt])
        face = _flag(face, "GetSurface")
        s = _flag(face.GetSurface(), "EvaluateAtPoint", "IsPlane")
        print("eval", [round(v, 4) for v in as_list(s.EvaluateAtPoint(*pt))][:9], "plane", s.IsPlane(), [round(v,3) for v in s.PlaneParams][:6], "face.Normal", list(face.Normal))
    app.CloseAllDocuments(True)
    for remove, xx, sign in ((False, 25, 1), (True, 25, 1), (False, -25, 1), (False, -25, -1)):
        m = await setup(a, "mid")
        m = _flag(m, "ClearSelection2", "ShowNamedView2", "ViewZoomtofit2"); m.ClearSelection2(True)
        a._sf_select_body(m, a._sf_sheet_body(m, "Surface-Extrude1"), 0)
        fm = _flag(m.FeatureManager, "PreTrimSurface", "PostTrimSurface")
        fm.PreTrimSurface(False, True, False, remove)
        m.ShowNamedView2("", VIEWS[(0, sign, 0)]); m.ViewZoomtofit2()
        _flag(m.Extension, "SelectByID2").SelectByID2("", "SURFACEBODY", xx / 1000, 0, 0.01, True, 0, _null_callout(), 0)
        f = fm.PostTrimSurface(True)
        print("trim", remove, xx, sign, f is not None, boxes(m))
        app.CloseAllDocuments(True)

if __name__ == "__main__":
    asyncio.run(main())
