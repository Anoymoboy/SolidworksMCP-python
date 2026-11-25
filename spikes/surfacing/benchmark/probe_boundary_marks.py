"""Task 1.1: the recorded route. Curve i of direction d is selected with mark
d_bit | (i + 1) << 13; its face for tangency/curvature with | 256; its
direction-vector plane with | 128. Then SetNetBlendCurveData with a signed
draft, and InsertNetBlend2.
"""
import asyncio, math, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

EDGE1 = [28.3851, 243.9537, 16.8857]

def area(m, name):
    for b in as_list(_flag(m, "GetBodies2").GetBodies2(1, False)):
        if b.Name == name:
            return round(sum(_flag(f, "GetArea").GetArea() for f in as_list(_flag(b, "GetFaces").GetFaces())) * 1e6, 4)

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc(); a.currentModel = m
    _flag(m, "ClearSelection2", "ForceRebuild3")
    before = {n for n, _ in a._sf_tree(m)}
    m.ClearSelection2(True)
    ext = _flag(m.Extension, "SelectByRay", "SelectByID2")
    from solidworks_mcp.adapters.solidworks.features import _null_callout
    if "--ray" in sys.argv:
        print(ext.SelectByRay(-2.63877551020408E-02, 0.216718792411065, 1.86239728543993E-02, 0, 0, -1, 8.79003531416355E-04, 1, False, 8193, 0))
        print(ext.SelectByID2("Sketch17", "SKETCH", 0, 0, 0, True, 16385, _null_callout(), 0))
        print(ext.SelectByRay(0.133577106097238, 0.105403986469876, 3.21863031607757E-02, 0, 0, -1, 8.79003531416355E-04, 2, True, 8449, 0))
        print(ext.SelectByID2("Front Plane", "PLANE", 0, 0, 0, True, 16513, _null_callout(), 0))
    else:
        edge = a._sf_pick(m, "edge", EDGE1)
        a._sf_select_entity(m, edge, 1 | 1 << 13)
        a._sf_select_feature(m, "Sketch17", 1 | 2 << 13, append=True)
        _flag(edge, "GetTwoAdjacentFaces2")
        face = [f for f in as_list(edge.GetTwoAdjacentFaces2()) if f is not None][0]
        a._sf_select_entity(m, face, 1 | 1 << 13 | 256)
        a._sf_select_feature(m, "Front Plane", 1 | 2 << 13 | 128, append=True)
    sm = _flag(m.SelectionManager, "GetSelectedObjectCount2", "GetSelectedObjectMark", "GetSelectedObjectType3")
    n = sm.GetSelectedObjectCount2(-1)
    print("selected", n, [(sm.GetSelectedObjectType3(i, -1), sm.GetSelectedObjectMark(i)) for i in range(1, n + 1)])
    if "--dry" in sys.argv:
        return
    if "--swb" in sys.argv:
        from solidworks_mcp.adapters.solidworks.surface_extras import _byref
        app = _flag(a.swApp, "RunMacro2")
        err = _byref("int")
        print("run", app.RunMacro2(sys.argv[sys.argv.index("--swb") + 1], "", "main", 0, err), err.value)
        new = [n for n, _ in a._sf_tree(m) if n not in before]
        print("new", new, "area", area(m, new[-1]) if new else None)
        return
    fm = _flag(m.FeatureManager, "SetNetBlendCurveData", "SetNetBlendDirectionData", "InsertNetBlend2")
    import pythoncom, win32com.client as wc
    if "--typed" in sys.argv:
        from win32com.client import gencache
        mod = gencache.GetModuleForTypelib("{83A33D31-27C5-11CE-BFD4-00400513BB57}", 0, 33, 0)
        fm = mod.IFeatureManager(m.FeatureManager._oleobj_)
    i2 = (lambda v: wc.VARIANT(pythoncom.VT_I2, v)) if "--i2" in sys.argv else (lambda v: v)
    print("curve", fm.SetNetBlendCurveData(i2(0), i2(0), i2(4), 0.0, 2.0, False),
          fm.SetNetBlendCurveData(i2(0), i2(1), i2(2), -math.radians(15), 0.5, False))
    fm.SetNetBlendDirectionData(i2(0), i2(32), i2(0), False, False)
    fm.SetNetBlendDirectionData(i2(1), i2(32), i2(0), False, False)
    fm.InsertNetBlend2(2, 2, 0, False, 0.0001, False, True, True, True, False, -1, -1, False, -1, False, False, -1, False, -1, True, False)
    new = [n for n, _ in a._sf_tree(m) if n not in before]
    print("new", new, "area", area(m, new[-1]) if new else None)
asyncio.run(main())
