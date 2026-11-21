"""Probe: composite curve from sketch segments selected with Select4 (marks 0/1), one sketch and two."""
from __future__ import annotations
import asyncio, itertools
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from probe_select_kinds import selinfo
from probe_knit_fill import sdata
from probe_fillet_curves import tree

def segs(m, name):
    f = _flag(m, "FeatureByName").FeatureByName(name)
    sk = _flag(f, "GetSpecificFeature2").GetSpecificFeature2()
    return as_list(_flag(sk, "GetSketchSegments").GetSketchSegments())

async def main():
    a = PyWin32Adapter({}); await a.connect(); app = a.swApp
    for split, mark in itertools.product((False, True), (0, 1)):
        assert (await a.create_part()).is_success
        await a.create_3d_sketch(); await a.add_3d_line([0, 0, 0], [50, 0, 0])
        if split:
            await a.exit_sketch(); await a.create_3d_sketch()
        await a.add_3d_line([50, 0, 0], [50, 40, 20]); await a.exit_sketch()
        m = _flag(a.currentModel, "ClearSelection2", "InsertCompositeCurve")
        m.ClearSelection2(True)
        names = ["3DSketch1"] + (["3DSketch2"] if split else [])
        for n in names:
            for s in segs(m, n):
                _flag(s, "Select4").Select4(True, sdata(m, mark))
        r = m.InsertCompositeCurve()
        print(f"split={split} mark={mark}", selinfo(m), r, tree(m)[-1])
        app.CloseAllDocuments(True)

if __name__ == "__main__":
    asyncio.run(main())
