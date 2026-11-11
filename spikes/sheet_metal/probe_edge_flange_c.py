"""Probe candidate (c): InsertSketchForEdgeFlange + InsertSheetMetalEdgeFlange2."""

from __future__ import annotations

import sys

import pythoncom
from win32com.client import VARIANT

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
from probe_edge_flange_hem import NULL, count, flag, p, plate, select_edge  # noqa: E402
from win32com.client import dynamic  # noqa: E402

SWCONST = r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\swconst.tlb"


def enums(prefix):
    tlb = pythoncom.LoadTypeLib(SWCONST)
    out = {}
    for i in range(tlb.GetTypeInfoCount()):
        ti = tlb.GetTypeInfo(i)
        a = ti.GetTypeAttr()
        for v in range(a.cVars):
            vd = ti.GetVarDesc(v)
            n = ti.GetNames(vd.memid)[0]
            if n.startswith(prefix):
                out[n] = vd.value
    return out


def main():
    pythoncom.CoInitialize()
    opts = enums("swInsertEdgeFlange")
    p("options", opts)
    sw = flag(dynamic.Dispatch(pythoncom.GetActiveObject("SldWorks.Application").QueryInterface(pythoncom.IID_IDispatch)), "NewDocument")
    m, ext, fm = plate(sw)
    flag(m, "InsertSketchForEdgeFlange", "EditSketch", "GetActiveSketch2", "InsertSketch2", "SetAddToDB", "SetDisplayWhenAdded")
    flag(fm, "InsertSheetMetalEdgeFlange2")
    sel = flag(m.SelectionManager, "GetSelectedObject6")
    n0 = count(m)
    select_edge(m, ext, 0.0, 0.02, (0.0,))
    edge = sel.GetSelectedObject6(1, -1)
    angle = 1.5707963267948966
    length = 0.015
    sk_feat = m.InsertSketchForEdgeFlange(edge, angle, False)
    p("sketch feature", None if sk_feat is None else sk_feat.Name)
    flag(sk_feat, "Select2")
    sk_feat.Select2(False, 0)
    m.EditSketch()
    sketch = m.GetActiveSketch2()
    flag(edge, "Select4")
    p("edge select4", edge.Select4(False, NULL))
    smgr = flag(m.SketchManager, "SketchUseEdge", "CreateLine", "InsertSketch")
    p("use edge", smgr.SketchUseEdge(False))
    flag(sketch, "GetSketchSegments")
    line = flag(sketch.GetSketchSegments()[0], "GetStartPoint2", "GetEndPoint2")
    a, b = line.GetStartPoint2(), line.GetEndPoint2()
    p("line", (a.X, a.Y, a.Z), (b.X, b.Y, b.Z))
    flag(m, "SetAddToDB", "SetDisplayWhenAdded")
    m.SetAddToDB(True); m.SetDisplayWhenAdded(False)
    smgr.CreateLine(a.X, a.Y, 0, a.X, a.Y + length, 0)
    smgr.CreateLine(a.X, a.Y + length, 0, b.X, b.Y + length, 0)
    smgr.CreateLine(b.X, b.Y + length, 0, b.X, b.Y, 0)
    m.SetDisplayWhenAdded(True); m.SetAddToDB(False)
    m.InsertSketch2(True)
    try:
        flag(sketch, "GetSketchSegments")
        segs = sketch.GetSketchSegments()
        p("segments in sketch", 0 if segs is None else len(segs))
    except Exception as e:
        p("segs err", e)
    o = opts.get("swInsertEdgeFlangeUseDefaultRadius", 1) + opts["swInsertEdgeFlangeUseDefaultRelief"]
    m.ClearSelection2(True)
    f = fm.InsertSheetMetalEdgeFlange2(
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, [edge]),
        VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, [sketch]),
        o, angle, 0.0, 1, length, 0, 0.0, 0.0, 0.0, 1, NULL,
    )
    vol = flag(m.Extension, "CreateMassProperty").CreateMassProperty().Volume * 1e9
    p("volume before", vol)
    p("edge flange", None if f is None else f.Name, "features", n0, "->", count(m))
    flag(m, "GetMassProperties")
    try:
        mp = m.Extension.GetMassProperties2(1, 0, False) if False else None
    except Exception:
        mp = None
    if f is not None:
        d = flag(f, "GetDefinition").GetDefinition()
        p("def", d.BendAngle, d.OffsetDistance, d.PositionType, d.OffsetType, d.GetEdgeCount)
        def vol():
            return flag(m.Extension, "CreateMassProperty").CreateMassProperty().Volume * 1e9
        p("volume after", vol(), "box", flag(m, "GetPartBox").GetPartBox(True))
        flag(f, "ModifyDefinition")
        d.OffsetDistance = length
        flag(d, "AccessSelections", "ReleaseSelectionAccess")
        ok = f.ModifyDefinition(d, m, NULL)
        m.ForceRebuild3(True)
        d2 = flag(f, "GetDefinition").GetDefinition()
        p("modify", ok, "offset now", d2.OffsetDistance, "volume", vol(), "box", m.GetPartBox(True))


if __name__ == "__main__":
    main()
