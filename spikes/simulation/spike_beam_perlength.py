r"""Spike: what a per-unit-length beam force really applies (throwaway).

One study per variant, fixtures at A and B, a single load on beam 2, solve,
print the summed vertical reaction.
"""

import asyncio
import sys

sys.path.insert(0, "src")

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter  # noqa: E402
from solidworks_mcp.adapters.solidworks import simulation as S  # noqa: E402

TAG = sys.argv[1]


def run_variant(sess, label, fy, per_len, unit=None, nu=False):
    ad = sess._adapter
    v = S._variant
    model = sess.flag(ad.currentModel, "FeatureByName", "ClearSelection2")
    top = model.FeatureByName("Top Plane")
    f2 = sess.resolve_faces([[1323.3333, 60, -10]])[0][0]
    beam2 = sess.flag(f2, "GetBody").GetBody()
    mgr = sess.manager()
    st = sess.flag(mgr.CreateNewStudy3(f"{TAG} {label}", 0, 0, S._out_int()), "RunAnalysis", "CreateMesh")
    mgr.ActiveStudy = int(mgr.StudyCount) - 1
    comp = sess.flag(sess.flag(st.SolidManager, "GetComponentAt").GetComponentAt(0, S._out_int()), "GetSolidBodyAt")
    bm = sess.flag(st.BeamManager, "GetBeamBodyAt", "GetJointGroup")
    names = []
    for k in range(int(comp.SolidBodyCount)):
        sb = sess.flag(comp.GetSolidBodyAt(k, S._out_int()), "ConvertToBeamBody")
        names.append(str(sb.SolidBodyName))
        sb.ConvertToBeamBody()
    for j, n in enumerate(names):
        if "Imported1" in n:
            b = sess.flag(bm.GetBeamBodyAt(j, S._out_int()), "BeamBeginEdit", "BeamEndEdit")
            b.BeamBeginEdit()
            b.BeamType = 1
            b.BeamEndEdit()
    joints = sess.flag(bm.GetJointGroup(S._out_int()), "JointsBeginEdit", "JointsEndEdit", "CalculateJoints")
    joints.JointsBeginEdit()
    joints.IncludeAllSelectedBeam = True
    joints.CalculateJoints()
    joints.JointsEndEdit()
    ext = sess.flag(model.Extension, "SelectByID2")
    selmgr = sess.flag(model.SelectionManager, "GetSelectedObject6")
    lbc = sess.flag(st.LoadsAndRestraintsManager, "AddRestraint", "AddForce3")
    for x, y, z in ((0, 2000, 0), (0, 0, 0)):
        model.ClearSelection2(True)
        ext.SelectByID2("", "SIMELEMENT", x / 1000, y / 1000, z / 1000, False, 0, v("dispatch", None), 0)
        j = selmgr.GetSelectedObject6(1, -1)
        model.ClearSelection2(True)
        lbc.AddRestraint(0, v("entities", [j]), v("dispatch", None), S._out_int())
    e = S._out_int()
    f = lbc.AddForce3(
        0, 2, 2, 0, 0, 0, v("doubles", []), v("doubles", []), nu, nu, 0, 0, 4, 0.0,
        v("doubles", [0.0, 0.0, fy, 0.0, 0.0, 0.0]), False, False, v("entities", [beam2]),
        v("dispatch", top), per_len, e,
    )
    if unit is not None and f is not None:
        sess.flag(f, "ForceBeginEdit", "ForceEndEdit")
        f.ForceBeginEdit()
        f.Unit = unit
        f.ForceEndEdit()
    S._mesh(sess, st, "high", None)
    code = st.RunAnalysis()
    st = sess.study(f"{TAG} {label}")
    res = sess.flag(st.Results, "GetReactionForcesAndMoments")
    rf = res.GetReactionForcesAndMoments(0, v("dispatch", None), 0, S._out_int())
    print(label, "add", S._code(e), "run", code, "unit", sess._try(lambda: f.Unit), "reaction", S.reaction_totals(rf), flush=True)


VARIANTS = {
    "perlen500": dict(fy=-500.0, per_len=True),
    "total2000": dict(fy=-2000.0, per_len=False),
    "perlen500nu": dict(fy=-500.0, per_len=True, nu=True),
    "perlen0.5": dict(fy=-0.5, per_len=True),
}


def spike(sess):
    run_variant(sess, sys.argv[2], **VARIANTS[sys.argv[2]])
    return "ok"


async def main():
    ad = PyWin32Adapter({})
    await ad.connect()
    from solidworks_mcp.adapters.sw_type_info import flag_doc

    ad.currentModel = ad.swApp.ActiveDoc
    flag_doc(ad.currentModel, 1)
    try:
        r = ad._sim("spike", spike)
        print(r.status, r.error)
    finally:
        await ad.disconnect()


asyncio.run(main())
