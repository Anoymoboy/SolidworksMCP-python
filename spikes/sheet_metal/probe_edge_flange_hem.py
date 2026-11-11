"""Probe (task 1.1): which call sequence builds an edge flange and a hem?

Builds a fresh 60 x 40 x 2 mm base-flange plate, then tries the design's D5
candidates one at a time, printing each result. Throwaway script.
"""

from __future__ import annotations

import sys
import time

import pythoncom
from win32com.client import VARIANT, dynamic

TEMPLATE = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2025\templates\Part.PRTDOT"
NULL = VARIANT(pythoncom.VT_DISPATCH, None)


def p(*a):
    print(*a, flush=True)


def flag(o, *n):
    o._FlagAsMethod(*n)
    return o


def plate(sw):
    m = sw.NewDocument(TEMPLATE, 0, 0, 0)
    flag(m, "ClearSelection2", "ForceRebuild3", "FirstFeature", "EditUndo2", "GetTitle")
    ext = flag(m.Extension, "SelectByID2")
    sm = flag(m.SketchManager, "InsertSketch", "CreateCornerRectangle")
    fm = flag(m.FeatureManager, "CreateDefinition", "CreateFeature", "CreateCustomBendAllowance", "InsertSheetMetalHem2")
    ext.SelectByID2("Front Plane", "PLANE", 0, 0, 0, False, 0, NULL, 0)
    sm.InsertSketch(True)
    sm.CreateCornerRectangle(-0.03, -0.02, 0, 0.03, 0.02, 0)
    sm.InsertSketch(True)
    ext.SelectByID2("Sketch1", "SKETCH", 0, 0, 0, False, 0, NULL, 0)
    d = flag(fm.CreateDefinition(34), "Initialize")
    cba = fm.CreateCustomBendAllowance()
    cba.Type = 2
    cba.KFactor = 0.5
    d.Initialize(False, True, cba, False, 1, True, 0.5, 0.0, 0.0)
    d.Thickness = 0.002
    d.BendRadius = 0.002
    f = fm.CreateFeature(d)
    p("base flange", None if f is None else f.Name)
    m.ForceRebuild3(True)
    return m, ext, fm


def count(m):
    n = 0
    f = m.FirstFeature()
    while f is not None:
        n += 1
        f = flag(f, "GetNextFeature").GetNextFeature()
    return n


def bbox_z(m):
    # find which z holds the plate (thickness direction)
    flag(m, "GetPartBox")
    try:
        return m.GetPartBox(True)
    except Exception as e:
        return f"err {e}"


def select_edge(m, ext, x, y, zs):
    for z in zs:
        m.ClearSelection2(True)
        if ext.SelectByID2("", "EDGE", x, y, z, False, 0, NULL, 0):
            return z
    return None


def main():
    pythoncom.CoInitialize()
    sw = flag(dynamic.Dispatch(pythoncom.GetActiveObject("SldWorks.Application").QueryInterface(pythoncom.IID_IDispatch)), "NewDocument")
    sw.Visible = True
    which = sys.argv[1] if len(sys.argv) > 1 else "a"
    m, ext, fm = plate(sw)
    p("partbox", bbox_z(m))
    zs = (0.0, -0.002, 0.002)
    sel = flag(m.SelectionManager, "GetSelectedObject6", "GetSelectedObjectCount2")
    n0 = count(m)
    if which in ("a", "b"):
        z = select_edge(m, ext, 0.0, 0.02, zs)
        p("edge z", z, "selcount", sel.GetSelectedObjectCount2(-1))
        edge = sel.GetSelectedObject6(1, -1)
        d = flag(fm.CreateDefinition(37), "AddEdges", "GetEdgeCount")
        p("count after CreateDefinition with preselection", d.GetEdgeCount())
        if which == "b" or d.GetEdgeCount() == 0:
            try:
                r = d.AddEdges(VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, [edge]))
                p("AddEdges ->", r, d.GetEdgeCount())
            except Exception as e:
                p("AddEdges err", e)
            if d.GetEdgeCount() == 0:
                try:
                    d.Edge = edge
                    p("Edge prop ->", d.GetEdgeCount())
                except Exception as e:
                    p("Edge prop err", e)
        for prop, val in (("BendAngle", 1.5707963267948966), ("OffsetDistance", 0.015)):
            try:
                setattr(d, prop, val)
            except Exception as e:
                p("set", prop, "err", e)
        p("props", d.BendAngle, d.OffsetDistance, getattr(d, "OffsetType", None), getattr(d, "PositionType", None))
        t0 = time.time()
        f = fm.CreateFeature(d)
        p("edge flange", None if f is None else f.Name, "secs", round(time.time() - t0, 2), "features", n0, "->", count(m))
    if which == "hem":
        for y in (-0.02,):
            z = select_edge(m, ext, 0.0, y, (-0.002,))
            p("hem edge z", z, "sel", sel.GetSelectedObjectCount2(-1))
            for hem_type, pos in ((1, 2), (1, 1)):
                select_edge(m, ext, 0.0, y, (z,))
                cba = fm.CreateCustomBendAllowance()
                cba.Type = 2
                cba.KFactor = 0.5
                f = fm.InsertSheetMetalHem2(hem_type, pos, False, 0.006, 0.0005, 0.0, 0.001, 0.0, cba, True, 1, 0, True, 0.5, 0.0, 0.0)
                p("hem", hem_type, pos, None if f is None else f.Name, "features", count(m))
                if f is not None:
                    break


if __name__ == "__main__":
    main()
