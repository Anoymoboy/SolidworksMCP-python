"""Apply a gauge table to Base-Flange1: python apply_gauge.py <table> <gauge> <radius_in> [list]"""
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
m = f(docpick.pick(sw), "FeatureByName", "ForceRebuild3", "GetTitle")
table, gauge, radius_in = sys.argv[1], sys.argv[2], float(sys.argv[3])
feat = f(m.FeatureByName("Base-Flange1"), "GetDefinition", "ModifyDefinition")
d = f(feat.GetDefinition(), "AccessSelections", "ReleaseSelectionAccess", "GetTableThicknesses", "GetTableRadii")
d.AccessSelections(m, NULL)
d.UseGaugeTable = True
d.GaugeTablePath = table
print("gauges:", list(d.GetTableThicknesses() or ()))
d.ThicknessTableName = gauge
try:
    print("radii (in):", [round(r / 0.0254, 4) for r in (d.GetTableRadii(gauge) or ())])
except Exception as e:
    print("radii: unreadable", str(e)[:60])
if sys.argv[4:5] == ["list"]:
    d.ReleaseSelectionAccess()
    raise SystemExit
d.TableRadius = radius_in * 0.0254
print("modify:", feat.ModifyDefinition(d, m, NULL))
m.ForceRebuild3(False)
d = feat.GetDefinition()
print("now: gauge table", d.UseGaugeTable, d.GaugeTablePath, d.ThicknessTableName,
      "thickness in", round(d.Thickness / 0.0254, 5), "table thickness", round(d.TableThickness / 0.0254, 5),
      "radius in", round(d.TableRadius / 0.0254, 4), "useDefaultBA", d.UseDefaultBendAllowance,
      "tableK", d.TableKFactor)
