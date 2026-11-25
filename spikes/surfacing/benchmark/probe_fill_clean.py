"""Task 1.2 redo: each fill option alone on the clean Q13 hole (delete fills between)."""
import asyncio
import pythoncom, win32com.client as wc
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

HOLE = [[29.683, 181.0471, 60.2345], [-28.1674, 187.6344, 41.0582], [28.3851, 243.9537, 16.8857], [88.011, 189.0097, 37.0047]]

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc(); a.currentModel = m
    _flag(m, "ClearSelection2", "EditDelete", "FeatureByName", "ForceRebuild3")

    def clean():
        for n in [n for n, k in a._sf_tree(m) if n.startswith("Surface-Fill") and k == "FillRefSurface"]:
            if n in ("Surface-Fill1", "Surface-Fill2"):
                continue  # the part's own
            m.ClearSelection2(True); _flag(m.FeatureByName(n), "Select2").Select2(False, 0); m.EditDelete()
        m.ForceRebuild3(True)

    for control, options in ((0, 0),):
        clean()
        before = {n for n, _ in a._sf_tree(m)}
        m.ClearSelection2(True)
        for p in HOLE:
            a._sf_select_entity(m, a._sf_pick(m, "edge", p), 1)
        controls = wc.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_I4, [control] * 4)
        _flag(m.FeatureManager, "InsertFillSurface2").InsertFillSurface2(1, options, None, controls, None, None)
        new = [n for n, _ in a._sf_tree(m) if n not in before]
        area = None
        for b in as_list(_flag(m, "GetBodies2").GetBodies2(1, False)):
            if b.Name in new:
                area = round(sum(_flag(f, "GetArea").GetArea() for f in as_list(_flag(b, "GetFaces").GetFaces())) * 1e6, 4)
        print("control", control, "options", options, new, area)
    pass  # keep the last fill
asyncio.run(main())
