"""Read fills' curvature control and optimize from their definitions; try setting them."""
import asyncio, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from solidworks_mcp.adapters.solidworks.features import _null_callout

def area(m, name):
    for b in as_list(_flag(m, "GetBodies2").GetBodies2(1, False)):
        if b.Name == name:
            return round(sum(_flag(f, "GetArea").GetArea() for f in as_list(_flag(b, "GetFaces").GetFaces())) * 1e6, 4)

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    for name in sys.argv[1:2]:
        f = _flag(_flag(m, "FeatureByName").FeatureByName(name), "GetDefinition", "ModifyDefinition")
        d = _flag(f.GetDefinition(), "AccessSelections", "GetCurvatureControl", "SetCurvatureControl", "GetPatchBoundaryCount", "GetPatchBoundary")
        print(name, "access", d.AccessSelections(m, _null_callout()))
        from solidworks_mcp.adapters.solidworks.surface_extras import _byref
        import pythoncom, win32com.client as wc
        types = wc.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_VARIANT, None)
        edges = as_list(d.GetPatchBoundary(types))
        print("  edges", len(edges), "controls", [d.GetCurvatureControl(e) for e in edges], "optimize", d.OptimizeSurface)
        control = int(sys.argv[2]) if len(sys.argv) > 2 else 1
        print("  set", d.SetCurvatureControl(edges[0], control, True))
        d.OptimizeSurface = True
        print("  modify", f.ModifyDefinition(d, m, _null_callout()))
        _flag(m, "ForceRebuild3").ForceRebuild3(True)
        d2 = _flag(_flag(m.FeatureByName(name), "GetDefinition").GetDefinition(), "AccessSelections", "GetCurvatureControl", "GetPatchBoundary")
        d2.AccessSelections(m, _null_callout())
        edges2 = as_list(d2.GetPatchBoundary(wc.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_VARIANT, None)))
        print("  after", [d2.GetCurvatureControl(e) for e in edges2], "optimize", d2.OptimizeSurface, "area", area(m, name))
asyncio.run(main())
