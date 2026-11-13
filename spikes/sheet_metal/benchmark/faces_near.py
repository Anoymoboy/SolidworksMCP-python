"""Print faces whose box lies within a model-mm region: python faces_near.py xmin xmax zmin zmax"""
import sys
import pythoncom
from win32com.client import dynamic
from solidworks_mcp.adapters import sw_type_info as sti
def f(o,*n):
    sti.flag_members(o,*n); return o
pythoncom.CoInitialize()
sw = dynamic.Dispatch(pythoncom.GetActiveObject("SldWorks.Application").QueryInterface(pythoncom.IID_IDispatch))
model = f(__import__("docpick").pick(sw), "GetBodies2", "GetTitle")
print(model.GetTitle())
x0,x1,z0,z1 = map(float, sys.argv[1:5])
body = f(model.GetBodies2(0, True)[0], "GetFaces")
for face in body.GetFaces():
    f(face, "GetBox", "GetArea")
    b = [round(v*1000,3) for v in face.GetBox()]
    if b[0] >= x0 and b[3] <= x1 and b[2] >= z0 and b[5] <= z1:
        try: n = [round(v,3) for v in face.Normal]
        except Exception: n = "curved"
        print(n, b, round(face.GetArea()*1e6,2))
