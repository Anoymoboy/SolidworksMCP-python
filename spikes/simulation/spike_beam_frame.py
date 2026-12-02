r"""Spike: solve simulation benchmark "Beam frame 2" through the Simulation API (throwaway).

    .venv\Scripts\python.exe -I -u spikes\simulation\spike_beam_frame.py <study name>

Never delete a study that has fixtures from here: DeleteStudy hangs.
"""

import sys

import pythoncom
from win32com.client import VARIANT, dynamic

pythoncom.CoInitialize()
NULL = VARIANT(pythoncom.VT_DISPATCH, None)


def out():
    return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, -1)


def outd():
    return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_R8, 0.0)


def arr(items):
    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, items)


def dbl(items):
    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, items)


def fl(o, *names):
    for n in names:
        o._FlagAsMethod(n)
    return o


app = fl(dynamic.Dispatch(pythoncom.GetActiveObject("SldWorks.Application").QueryInterface(pythoncom.IID_IDispatch)), "GetAddInObject")
model = fl(app.ActiveDoc, "ClearSelection2", "FeatureByName")
ext = fl(model.Extension, "SelectByID2")
sel = fl(model.SelectionManager, "GetSelectedObject6")
cw = app.GetAddInObject("SldWorks.Simulation").CosmosWorks
mgr = fl(cw.ActiveDoc.StudyManager, "GetStudy", "CreateNewStudy3")
def pick(kind, x, y, z):
    print("  pick", kind, x, y, z, flush=True)
    model.ClearSelection2(True)
    ok = ext.SelectByID2("", kind, x / 1000, y / 1000, z / 1000, False, 0, NULL, 0)
    obj = sel.GetSelectedObject6(1, -1) if ok else None
    model.ClearSelection2(True)
    return obj


a_face = pick("FACE", 0, 2000, 0)
b_face = pick("FACE", 0, 0, 0)
top = model.FeatureByName("Top Plane")
beam3 = pick("FACE", 4010, -60, 100).GetBody()
beam2 = pick("FACE", 1323, 60, -10).GetBody()
c_face = pick("FACE", 4000, 0, 300)
print("picked all", flush=True)
NAME = sys.argv[1]
err = out()
st = fl(mgr.CreateNewStudy3(NAME, 0, 0, err), "RunAnalysis", "CreateMesh")
mgr.ActiveStudy = mgr.StudyCount - 1
print("create", err.value)


comp = fl(fl(st.SolidManager, "GetComponentAt").GetComponentAt(0, out()), "GetSolidBodyAt")
bm = fl(st.BeamManager, "GetBeamBodyAt", "GetJointGroup")
names = []
for k in range(comp.SolidBodyCount):
    body = fl(comp.GetSolidBodyAt(k, out()), "ConvertToBeamBody")
    names.append(body.SolidBodyName)
    body.ConvertToBeamBody()
print("beams", names)
for j, name in enumerate(names):
    b = fl(bm.GetBeamBodyAt(j, out()), "BeamBeginEdit", "BeamEndEdit")
    b.BeamBeginEdit()
    if "Imported1" in name:  # the cable
        b.BeamType = 1
    else:
        b.BeamTorsionalConstantUnit = 0  # SI? check readback
        b.BeamTorsionalConstant = 27800e-12
        b.BeamShearY = 1.0
        b.BeamShearZ = 1.0
    print(" end edit", name, b.BeamEndEdit(), "type", b.BeamType, "J", b.BeamTorsionalConstant, "unit", b.BeamTorsionalConstantUnit, "sy", b.BeamShearY)
joints = fl(bm.GetJointGroup(out()), "JointsBeginEdit", "JointsEndEdit", "CalculateJoints")
joints.JointsBeginEdit()
joints.IncludeAllSelectedBeam = True
joints.CalculateJoints()
print("joints", joints.JointsEndEdit())

lbc = fl(st.LoadsAndRestraintsManager, "AddRestraint", "AddForce3", "AddGravity")
e = out()
print("fix", lbc.AddRestraint(0, arr([a_face, b_face]), NULL, e) is not None, e.value)

def beam_force(bodies, fy, per_length):
    e = out()
    f = lbc.AddForce3(
        0, 2, 2, 0, 0, 0, dbl([]), dbl([]), False, False, 0, 0, 4, 0.0,
        dbl([0.0, 0.0, fy, 0.0, 0.0, 0.0]), False, False, arr(bodies), top, per_length, e,
    )
    return f is not None, e.value


print("3400 on beam 3", beam_force([beam3], -3400.0, False))
print("500/m on beam 2", beam_force([beam2], -500.0, True))
print("C face", c_face is not None)
e = out()
f = lbc.AddForce3(
    0, 1, 2, 0, 0, 0, dbl([]), dbl([]), False, False, 0, 0, 4, 0.0,
    dbl([0.0, 0.0, -250.0, 0.0, 0.0, 0.0]), False, False, arr([c_face]), top, False, e,
)
print("250 at C (joint sel)", f is not None, e.value)
e = out()
g = fl(lbc.AddGravity(top, e), "GetGravitationalAcclerationValues", "SetGravitationalAcclerationValues", "GravityBeginEdit", "GravityEndEdit")
print("gravity", g is not None, e.value)
x, y, z = outd(), outd(), outd()
g.GetGravitationalAcclerationValues(x, y, z)
print(" grav vals", x.value, y.value, z.value, "unit", g.Unit, "rev normal", g.ReverseDirectionNormalToPlane2)

mesh = fl(st.Mesh, "GetDefaultElementSizeAndTolerance")
el, tol = outd(), outd()
mesh.GetDefaultElementSizeAndTolerance(0, el, tol)
print("mesh", st.CreateMesh(0, el.value, tol.value), mesh.NodeCount, mesh.ElementCount, "type", mesh.MeshType)
print("run", st.RunAnalysis())
res = fl(st.Results, "GetMinMaxDisplacement", "GetReactionForcesAndMoments", "GetBeamMinMaxStress")
for c, n in ((1, "uy"), (3, "ures")):
    print(n, res.GetMinMaxDisplacement(c, 1, NULL, 0, out()))
r = res.GetReactionForcesAndMoments(0, NULL, 0, out())
vals = list(r or [])
print("reactions n", len(vals), "sumY", sum(vals[i + 2] for i in range(0, len(vals), 9)) if vals else None)
for comp_ in range(4):
    print("beam stress", comp_, res.GetBeamMinMaxStress(comp_, 1, 3, out()))
