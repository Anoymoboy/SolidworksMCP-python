"""Place a forming tool on the face at a point: python place_louver.py <tool> x y z rot_deg [flip]"""
import sys

import pythoncom
import win32com.client as w
from win32com.client import dynamic

import docpick
from solidworks_mcp.adapters import sw_type_info as sti


def f(o, *n):
    if o is not None:
        sti.flag_members(o, *n)
    return o


NULL = w.VARIANT(pythoncom.VT_DISPATCH, None)
pythoncom.CoInitialize()
sw = dynamic.Dispatch(pythoncom.GetActiveObject("SldWorks.Application").QueryInterface(pythoncom.IID_IDispatch))
m = f(docpick.pick(sw), "ClearSelection2", "ForceRebuild3", "GetBodies2")
tool = sys.argv[1]
x, y, z, rot = (float(v) for v in sys.argv[2:6])
flip = len(sys.argv) > 6 and sys.argv[6] == "flip"
ext = f(m.Extension, "SelectByID2")
m.ClearSelection2(True)
print("select", ext.SelectByID2("", "FACE", x / 1000, y / 1000, z / 1000, False, 0, NULL, 0))
fm = f(m.FeatureManager, "InsertFormToolFeature")
feat = fm.InsertFormToolFeature(tool, flip, rot * 3.141592653589793 / 180, "", False, True, True, True, False)
print("feature:", None if feat is None else feat.Name)
m.ForceRebuild3(False)
print("bodies", len(m.GetBodies2(0, True) or ()))
