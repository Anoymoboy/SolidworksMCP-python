"""Sheet metal feasibility spike: can pywin32 (late bound) drive the sheet metal API?

Builds a 60 x 40 mm, 2 mm plate as a base flange, reads the Sheet-Metal
feature's parameters, adds an edge flange and a hem on edges picked by
coordinates, toggles the flat pattern, and converts a plain block to sheet
metal. Each step is logged, so a failure shows exactly which call broke.

Throwaway script: run with the dev venv's python while SOLIDWORKS is open.
"""

from __future__ import annotations

import json
import sys
import time
import traceback
from pathlib import Path

import pythoncom
from win32com.client import VARIANT, dynamic

TEMPLATE = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2025\templates\Part.PRTDOT"
SWCONST = r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\swconst.tlb"
OUT = Path(__file__).with_name("spike_result.json")
NULL = VARIANT(pythoncom.VT_DISPATCH, None)
log: list[dict] = []


def step(name, fn, fatal=True):
    t0 = time.time()
    try:
        value = fn()
        rec = {"step": name, "ok": True, "secs": round(time.time() - t0, 2), "value": repr(value)[:300]}
        print(f"[ OK ] {name}: {rec['value']}")
        log.append(rec)
        time.sleep(0.5)
        return value
    except Exception as exc:  # spike: record
        rec = {"step": name, "ok": False, "error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()}
        print(f"[FAIL] {name}: {rec['error']}")
        log.append(rec)
        if fatal:
            dump()
            sys.exit(1)
        return None


def dump(extra=None):
    OUT.write_text(json.dumps({"log": log, **(extra or {})}, indent=2), encoding="utf-8")


def enum_values(names):
    tlb = pythoncom.LoadTypeLib(SWCONST)
    found = {}
    for i in range(tlb.GetTypeInfoCount()):
        ti = tlb.GetTypeInfo(i)
        attr = ti.GetTypeAttr()
        for v in range(attr.cVars):
            vd = ti.GetVarDesc(v)
            n = ti.GetNames(vd.memid)[0]
            if n in names:
                found[n] = vd.value
    return found


def feats(model):
    out = []
    f = model.FirstFeature()
    while f is not None:
        f._FlagAsMethod("GetTypeName2", "GetNextFeature", "GetDefinition")
        out.append(f)
        f = f.GetNextFeature()
    return out


def feat_of_type(model, type_name):
    for f in feats(model):
        if f.GetTypeName2() == type_name:
            return f
    return None


def main():
    pythoncom.CoInitialize()
    enums = step("enum values", lambda: enum_values({
        "swFmBaseFlange", "swFmEdgeFlange", "swFmSketchedBend", "swFmSheetMetal",
        "swFmFlatPattern", "swFmHem", "swFmConvertToSheetMetal", "swFmSMConvertToSheetMetal",
    }), fatal=False) or {}
    sw = dynamic.Dispatch(pythoncom.GetActiveObject("SldWorks.Application").QueryInterface(pythoncom.IID_IDispatch))
    sw._FlagAsMethod("NewDocument", "CloseDoc")
    model = step("new part", lambda: sw.NewDocument(TEMPLATE, 0, 0, 0))
    model._FlagAsMethod("ClearSelection2", "FirstFeature", "ForceRebuild3", "GetTitle", "EditSuppress2", "EditUnsuppress2", "InsertSheetMetalUnfold", "InsertSheetMetalFold", "GetBendState", "SetBendState")
    ext = model.Extension
    ext._FlagAsMethod("SelectByID2")
    sm = model.SketchManager
    sm._FlagAsMethod("InsertSketch", "CreateCornerRectangle", "CreateCenterRectangle")
    fm = model.FeatureManager
    fm._FlagAsMethod("InsertSheetMetalBaseFlange2", "CreateDefinition", "CreateFeature", "InsertSheetMetalHem2", "InsertConvertToSheetMetal2", "FeatureExtrusion3", "CreateCustomBendAllowance")

    # 1. Base flange from a closed rectangle on Front Plane: 60 x 40, t=2, r=2.
    step("select front", lambda: ext.SelectByID2("Front Plane", "PLANE", 0, 0, 0, False, 0, NULL, 0))
    step("sketch", lambda: sm.InsertSketch(True))
    step("rect", lambda: sm.CreateCornerRectangle(-0.03, -0.02, 0, 0.03, 0.02, 0))
    step("close sketch", lambda: sm.InsertSketch(True))
    step("select sketch", lambda: ext.SelectByID2("Sketch1", "SKETCH", 0, 0, 0, False, 0, NULL, 0))
    base = step("InsertSheetMetalBaseFlange2", lambda: fm.InsertSheetMetalBaseFlange2(
        0.002, False, 0.002, 0.02, 0.01, False, 0, 0, 1, NULL,
        False, 1, 0.0001, 0.0001, 0.5, True, True, True, True), fatal=False)
    if base is None:
        # retry with a null dispatch for the custom bend allowance
        step("select sketch again", lambda: ext.SelectByID2("Sketch1", "SKETCH", 0, 0, 0, False, 0, NULL, 0))
        base = step("InsertSheetMetalBaseFlange2 (NULL cba)", lambda: fm.InsertSheetMetalBaseFlange2(
            0.002, False, 0.002, 0.02, 0.01, False, 0, 0, 1, NULL,
            False, 1, 0.0001, 0.0001, 0.5, True, True, True, True))
    print("enums", enums)
    if base is None:
        def cd_base():
            ext.SelectByID2("Sketch1", "SKETCH", 0, 0, 0, False, 0, NULL, 0)
            d = fm.CreateDefinition(enums["swFmBaseFlange"])
            d._FlagAsMethod("Initialize")
            cba = fm.CreateCustomBendAllowance()
            cba.Type = 2  # swBendAllowanceKFactor? (recorded below)
            cba.KFactor = 0.5
            d.Initialize(False, True, cba, False, 1, True, 0.5, 0.0, 0.0)
            d.Thickness = 0.002
            d.BendRadius = 0.002
            f = fm.CreateFeature(d)
            return None if f is None else f.Name
        base = step("base flange via CreateDefinition", cd_base, fatal=False)
    step("rebuild", lambda: model.ForceRebuild3(True))
    tree = step("feature types", lambda: [(f.Name, f.GetTypeName2()) for f in feats(model)])

    # 2. Read Sheet-Metal parameters.
    smf = feat_of_type(model, "SheetMetal")
    def read_sm():
        d = smf.GetDefinition()
        d._FlagAsMethod("GetCustomBendAllowance")
        cba = d.GetCustomBendAllowance()
        return {"thickness": d.Thickness, "bend_radius": d.BendRadius, "kfactor_prop": getattr(d, "KFactor", None),
                "allowance_type": d.BendAllowanceType,
                "cba": None if cba is None else {"type": cba.Type, "kfactor": cba.KFactor}}
    params = step("read SheetMetal data", read_sm, fatal=False)

    # 3. Edge flange via CreateDefinition on the top front edge (+Y edge of the plate face).
    def edge_flange():
        model.ClearSelection2(True)
        ok = None
        for z in (0.0, 0.002, -0.002):
            ok = ext.SelectByID2("", "EDGE", 0, 0.02, z, False, 0, NULL, 0)
            if ok:
                break
        sel = model.SelectionManager
        sel._FlagAsMethod("GetSelectedObject6")
        edge = sel.GetSelectedObject6(1, -1)
        d = fm.CreateDefinition(enums.get("swFmEdgeFlange"))
        d._FlagAsMethod("AddEdges", "GetEdgeCount")
        d.Edges = VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, [edge])
        d.BendAngle = 1.5707963267948966
        d.OffsetDistance = 0.015  # flange length
        model.ClearSelection2(True)
        f = fm.CreateFeature(d)
        return {"selected": ok, "z": z, "edge_count": d.GetEdgeCount(), "feature": None if f is None else f.Name}
    step("edge flange via CreateDefinition", edge_flange, fatal=False)
    step("rebuild 2", lambda: model.ForceRebuild3(True))

    # 4. Hem on the bottom edge.
    def hem():
        model.ClearSelection2(True)
        for z in (0.0, 0.002, -0.002):
            if ext.SelectByID2("", "EDGE", 0, -0.02, z, False, 0, NULL, 0):
                break
        f = fm.InsertSheetMetalHem2(0, 2, False, 0.006, 0.001, 0, 0.001, 0.0001, NULL, True, 1, 0, True, 0.5, 0.0001, 0.0001)
        return None if f is None else f.Name
    step("hem InsertSheetMetalHem2", hem, fatal=False)

    step("feature types after", lambda: [(f.Name, f.GetTypeName2()) for f in feats(model)], fatal=False)

    # 5. Flatten / fold via Flat-Pattern suppression.
    def flatten(sup):
        fp = feat_of_type(model, "FlatPattern")
        model.ClearSelection2(True)
        ext.SelectByID2(fp.Name, "BODYFEATURE", 0, 0, 0, False, 0, NULL, 0)
        r = model.EditUnsuppress2() if not sup else model.EditSuppress2()
        fp._FlagAsMethod("IsSuppressed2")
        return {"ret": r, "bend_state": model.GetBendState(), "suppressed": fp.IsSuppressed2(1, None)}
    step("unsuppress flat pattern (flatten)", lambda: flatten(False), fatal=False)
    step("suppress flat pattern (fold)", lambda: flatten(True), fatal=False)

    # 6. Convert a block to sheet metal in a new part.
    def convert():
        m2 = sw.NewDocument(TEMPLATE, 0, 0, 0)
        m2._FlagAsMethod("ClearSelection2", "FirstFeature")
        e2 = m2.Extension; e2._FlagAsMethod("SelectByID2")
        s2 = m2.SketchManager; s2._FlagAsMethod("InsertSketch", "CreateCornerRectangle")
        f2 = m2.FeatureManager; f2._FlagAsMethod("FeatureExtrusion3", "InsertConvertToSheetMetal2")
        e2.SelectByID2("Top Plane", "PLANE", 0, 0, 0, False, 0, NULL, 0)
        s2.InsertSketch(True); s2.CreateCornerRectangle(-0.02, -0.02, 0, 0.02, 0.02, 0); s2.InsertSketch(True)
        ext3 = f2.FeatureExtrusion3(True, False, False, 0, 0, 0.02, 0, False, False, False, False, 0, 0, False, False, False, False, True, True, True, 0, 0, False)
        m2.ClearSelection2(True)
        ok = e2.SelectByID2("", "FACE", 0, 0.02, 0, False, 0, NULL, 0)  # top face = fixed face
        r = f2.InsertConvertToSheetMetal2(0.002, False, True, 0.002, 0.0005, 1, 0.5, 1, 0.5, False)
        types = [f.GetTypeName2() for f in feats(m2)]
        return {"extrude": None if ext3 is None else ext3.Name, "face_sel": ok, "ret": r, "types": types}
    step("convert to sheet metal", convert, fatal=False)
    dump({"enums": enums, "tree": [list(map(str,t)) for t in (tree or [])][-12:], "params": params})


if __name__ == "__main__":
    main()
