r"""Spike: Beam frame 2 through the server's own adapter, in-process (throwaway).

    .venv\Scripts\python.exe -I -u spikes\simulation\spike_beam_adapter.py <study>

Faces come from the adapter's face lookup: SelectByID2 by coordinates hung
when called from a separate process once beams were edited.
"""

import asyncio
import sys

sys.path.insert(0, "src")

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter  # noqa: E402
from solidworks_mcp.adapters.solidworks import simulation as S  # noqa: E402

NAME = sys.argv[1]


def spike(sess):
    ad = sess._adapter
    v = S._variant
    faces, summ = sess.resolve_faces(
        [[1.1413, 2001.1413, 2.9319], [0, -56.4341, -3.0616], [4010, -60, 100], [1323.3333, 60, -10], [4003.0617, 56.4341, 300]]
    )
    a_face, b_face, f3, f2, c_face = faces
    for f in faces:
        sess.flag(f, "GetBody")
    bodies = {"beam3": f3.GetBody(), "beam2": f2.GetBody(), "cable": a_face.GetBody()}
    for k, b in bodies.items():
        print("body", k, sess._try(lambda b=b: b.Name), flush=True)
    model = sess.flag(ad.currentModel, "FeatureByName")
    top = model.FeatureByName("Top Plane")
    mgr = sess.manager()
    err = S._out_int()
    st = sess.flag(mgr.CreateNewStudy3(NAME, 0, 0, err), "RunAnalysis", "CreateMesh")
    mgr.ActiveStudy = int(mgr.StudyCount) - 1
    print("study", S._code(err), flush=True)
    sm = sess.flag(st.SolidManager, "GetComponentAt")
    comp = sess.flag(sm.GetComponentAt(0, S._out_int()), "GetSolidBodyAt")
    bm = sess.flag(st.BeamManager, "GetBeamBodyAt", "GetJointGroup")
    order = []
    for k in range(int(comp.SolidBodyCount)):
        sb = sess.flag(comp.GetSolidBodyAt(k, S._out_int()), "ConvertToBeamBody")
        order.append(str(sb.SolidBodyName))
        print(" convert", order[-1], sb.ConvertToBeamBody(), "beams", bm.BeamCount, flush=True)
    for j, name in enumerate(order):
        b = sess.flag(bm.GetBeamBodyAt(j, S._out_int()), "BeamBeginEdit", "BeamEndEdit")
        ole = b._oleobj_
        if j == 0:
            for cand in ("BeamBodyName", "Name", "BeamDistForMaxShearStress", "BeamDistMaxShearStress", "GetBeamBodyMaterial"):
                try:
                    print("  id", cand, ole.GetIDsOfNames(cand))
                except Exception as exc:  # noqa: BLE001
                    print("  id", cand, "X", exc.args[1])
        b.BeamBeginEdit()
        if "Imported1" in name:
            b.BeamType = 1
        else:
            b.BeamTorsionalConstant = 27800e-12
            b.BeamShearY = 1.0
            b.BeamShearZ = 1.0
        print(" beam", name, b.BeamEndEdit(), b.BeamType, b.BeamTorsionalConstant, b.BeamShearY, flush=True)
    joints = sess.flag(bm.GetJointGroup(S._out_int()), "JointsBeginEdit", "JointsEndEdit", "CalculateJoints")
    joints.JointsBeginEdit()
    joints.IncludeAllSelectedBeam = True
    joints.CalculateJoints()
    print("joints", joints.JointsEndEdit(), flush=True)
    lbc = sess.flag(st.LoadsAndRestraintsManager, "AddRestraint", "AddForce3", "AddGravity")
    ext = sess.flag(model.Extension, "SelectByID2")
    selmgr = sess.flag(model.SelectionManager, "GetSelectedObject6", "GetSelectedObjectType3", "GetSelectedObjectCount2")
    sess.flag(model, "ClearSelection2")
    joints_at = {}
    for label, (x, y, z) in {"A": (0, 2000, 0), "B": (0, 0, 0), "C": (4000, 0, 300), "C-": (4000, 0, -300)}.items():
        for kind in ("SIMELEMENT", "SIMULATION"):
            model.ClearSelection2(True)
            ok = ext.SelectByID2("", kind, x / 1000, y / 1000, z / 1000, False, 0, v("dispatch", None), 0)
            n = selmgr.GetSelectedObjectCount2(-1)
            obj = selmgr.GetSelectedObject6(1, -1) if n else None
            typ = selmgr.GetSelectedObjectType3(1, -1) if n else None
            print("select", label, kind, ok, n, typ, obj is not None, flush=True)
            if obj is not None and label not in joints_at:
                joints_at[label] = obj
    model.ClearSelection2(True)
    print("joints found", list(joints_at), flush=True)
    for label, ent in [(k, joints_at[k]) for k in ("A", "B") if k in joints_at] + [("A face", a_face)]:
        e = S._out_int()
        r = lbc.AddRestraint(0, v("entities", [ent]), v("dispatch", None), e)
        print("fixture", label, r is not None, S._code(e), flush=True)

    def force(sel_type, ents, fy, per_len):
        e = S._out_int()
        f = lbc.AddForce3(
            0, sel_type, 2, 0, 0, 0, v("doubles", []), v("doubles", []), False, False, 0, 0, 4, 0.0,
            v("doubles", [0.0, 0.0, fy, 0.0, 0.0, 0.0]), False, False, v("entities", ents),
            v("dispatch", top), per_len, e,
        )
        return f is not None, S._code(e)

    print("3400 beam3", force(2, [bodies["beam3"]], -3400.0, False), flush=True)
    print("500/m beam2", force(2, [bodies["beam2"]], -500.0, True), flush=True)
    if "C" in joints_at:
        print("250 at C joint sel1", force(1, [joints_at["C"]], -250.0, False), flush=True)
    print("250 at C sel1", force(1, [c_face], -250.0, False), flush=True)
    print("250 at C sel0", force(0, [c_face], -250.0, False), flush=True)
    e = S._out_int()
    g = lbc.AddGravity(v("dispatch", top), e)
    print("gravity", g is not None, S._code(e), flush=True)
    sess.flag(g, "GetGravitationalAcclerationValues")
    x, y, z = S._out_double(), S._out_double(), S._out_double()
    sess._try(lambda: g.GetGravitationalAcclerationValues(x, y, z))
    print(" g before", S._code(x), S._code(y), S._code(z), flush=True)
    sess.flag(g, "GravityBeginEdit", "GravityEndEdit", "SetGravitationalAcclerationValues")
    g.GravityBeginEdit()
    g.Unit = 0
    print(" set", sess._try(lambda: g.SetGravitationalAcclerationValues(0.0, 0.0, -9.81), "X"), flush=True)
    print(" end", g.GravityEndEdit(), flush=True)
    x, y, z = S._out_double(), S._out_double(), S._out_double()
    sess._try(lambda: g.GetGravitationalAcclerationValues(x, y, z))
    print(" g", S._code(x), S._code(y), S._code(z), "unit", sess._try(lambda: g.Unit), "rev", sess._try(lambda: g.ReverseDirectionNormalToPlane2), flush=True)
    m = S._mesh(sess, st, "high", None)
    print("mesh", m, "type", st.Mesh.MeshType, flush=True)
    print("run", st.RunAnalysis(), flush=True)
    st = sess.study(NAME)
    res = sess.flag(st.Results, "GetMinMaxDisplacement", "GetReactionForcesAndMoments", "GetBeamMinMaxStress", "GetMinMaxStress")
    null = v("dispatch", None)
    for c, n in ((1, "uy"), (3, "ures")):
        print(n, res.GetMinMaxDisplacement(c, 1, null, 0, S._out_int()), flush=True)
    rf = res.GetReactionForcesAndMoments(0, null, 0, S._out_int())
    print("reactions", S.reaction_totals(rf), len(list(rf or [])), flush=True)
    for comp_ in range(4):
        print("beam stress", comp_, sess._try(lambda c=comp_: res.GetBeamMinMaxStress(c, 1, 3, S._out_int())), flush=True)
    print("vm", sess._try(lambda: res.GetMinMaxStress(9, 0, 1, null, 3, S._out_int())))
    return "done"


async def main():
    ad = PyWin32Adapter({})
    await ad.connect()
    from solidworks_mcp.adapters.sw_type_info import flag_doc

    ad.currentModel = ad.swApp.ActiveDoc
    flag_doc(ad.currentModel, 1)
    print("doc", ad.currentModel.GetTitle(), flush=True)
    try:
        r = ad._sim("spike", spike)
        print(r.status, r.error)
    finally:
        await ad.disconnect()


asyncio.run(main())
