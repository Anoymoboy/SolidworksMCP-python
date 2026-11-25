"""Surfacing benchmark H1001 Q11: set B, find the MAX level, measure the cavity below/above it.

usage: h1001_fill.py B_MM
cavity = (revolve+fillets, Shell1 suppressed) - (shelled bottle); split at MAX with a temp box.
"""
import asyncio, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from solidworks_mcp.adapters.solidworks.surface_faces import _array
from solidworks_mcp.adapters.solidworks.surface_extras import _byref

def vol(body):
    return _flag(body, "GetMassProperties").GetMassProperties(1.0)[3] * 1e9

async def main():
    b_mm = float(sys.argv[1])
    a = PyWin32Adapter({}); await a.connect()
    app = a.swApp
    m = _flag(app, "ActiveDoc").ActiveDoc()
    _flag(m, "Parameter", "ForceRebuild3", "GetBodies2", "FeatureByName", "EditSuppress2", "EditUnsuppress2", "ClearSelection2")
    dim = _flag(m.Parameter("B@Sketch1"), "SetSystemValue3")
    dim.SetSystemValue3(b_mm / 1000, 1, None)
    m.ForceRebuild3(True)
    # MAX level: top end of the waist line (x = -B/2) in Sketch1
    sk = _flag(_flag(m.FeatureByName("Sketch1"), "GetSpecificFeature2").GetSpecificFeature2(), "GetSketchSegments")
    ymax = None
    for s in as_list(sk.GetSketchSegments()):
        s = _flag(s, "GetType", "GetStartPoint2", "GetEndPoint2")
        if s.GetType() != 0:
            continue
        p, q = s.GetStartPoint2(), s.GetEndPoint2()
        if abs(p.X - q.X) < 1e-9 and abs(p.X * 1000 + b_mm / 2) < 1e-6:
            ymax = max(p.Y, q.Y)
    print("B", b_mm, "MAX y", round(ymax * 1000, 4))
    mod = _flag(app.GetModeler(), "CreateBodyFromBox3")
    def split(body):
        lo = _flag(mod.CreateBodyFromBox3(_array([0, ymax / 2 - 0.5, 0, 0, 1, 0, 0.2, ymax + 1.0, 0.2])), "Copy")
        # box centred so its top is at ymax: centre y = (ymax - 1.0)/2... compute explicitly
        return lo
    def below(body):
        h = ymax + 0.05  # box from y=-0.05 to ymax
        box = mod.CreateBodyFromBox3(_array([0, -0.05, 0, 0, 1, 0, 0.3, 0.3, ymax + 0.05]))
        res = as_list(_flag(_flag(body, "Copy").Copy(), "Operations2").Operations2(15901, box, _byref("int")))  # SWBODYINTERSECT
        return sum(vol(r) for r in res if r is not None)
    shelled = as_list(m.GetBodies2(0, False))[0]
    v_shell, v_shell_lo = vol(shelled), below(shelled)
    f = _flag(m.FeatureByName("Shell1"), "Select2")
    m.ClearSelection2(True); f.Select2(False, 0); m.EditSuppress2(); m.ForceRebuild3(True)
    full = as_list(m.GetBodies2(0, False))[0]
    v_full, v_full_lo = vol(full), below(full)
    m.ClearSelection2(True); _flag(m.FeatureByName("Shell1"), "Select2").Select2(False, 0); m.EditUnsuppress2(); m.ForceRebuild3(True)
    fluid = v_full_lo - v_shell_lo
    cavity = v_full - v_shell
    print(f"cavity {cavity:.4f} fluid {fluid:.4f} mm3 (= {fluid/1000:.4f} g)  V1 {cavity - fluid:.4f}")
asyncio.run(main())
