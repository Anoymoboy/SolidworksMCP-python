"""Probe: trim (Pre/PostTrimSurface marks), extend, offset, untrim, move face, delete face."""
from __future__ import annotations
import asyncio, traceback, itertools
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from probe_basic import sel, sheets, solids
from probe_select_kinds import NULL, selinfo
from probe_knit_fill import bodies, sdata

EXTRU = (False, False, False, False, 0.0, 0.0, False, False, False, False, False, False, False, False)

def extrude(m, d1, both=False):
    fm = _flag(m.FeatureManager, "FeatureExtruRefSurface3")
    return fm.FeatureExtruRefSurface3(True, False, 6 if both else 0, 0.0, 0, 0, d1, d1 if both else 0.0, *EXTRU)

async def crossing(a):
    """Planar 100x100 square on Top (y=0) + extruded line surface along Y crossing it (both directions)."""
    assert (await a.create_part()).is_success
    await a.create_sketch("Top"); await a.add_rectangle(-50, -50, 50, 50); await a.exit_sketch()
    await a.create_sketch("Front"); await a.add_line(0, -30, 0, 30); await a.exit_sketch()
    m = _flag(a.currentModel, "ClearSelection2", "InsertPlanarRefSurface")
    sel(m, "Sketch1"); m.InsertPlanarRefSurface(); m.ClearSelection2(True)
    sel(m, "Sketch2"); extrude(m, 0.06, both=True); m.ClearSelection2(True)
    return m

def body_named(m, name):
    for b in bodies(m):
        if _flag(b, "Name").Name if False else b.Name == name:
            return b

def face_at(m, body, pt):
    b = _flag(body, "GetFaces")
    for f in as_list(b.GetFaces()):
        f = _flag(f, "GetClosestPointOn", "Select4", "GetArea")
        c = f.GetClosestPointOn(*pt)
        if c and sum((c[i] - pt[i]) ** 2 for i in range(3)) < 1e-10:
            return f

async def main():
    a = PyWin32Adapter({}); await a.connect()
    app = a.swApp
    names = None
    # --- trim: standard trim, tool = vertical surface (mark?), keep piece at x>0
    for tool_mark, piece_mark, remove in itertools.product((1, 0), (1, 2, 0), (False, True)):
        m = await crossing(a)
        print("bodies", sheets(m))
        fm = _flag(m.FeatureManager, "PreTrimSurface", "PostTrimSurface", "GetPreTrimmedBodies")
        tool = body_named(m, "Surface-Extrude1"); target = body_named(m, "Surface-Plane1")
        _flag(tool, "Select2").Select2(False, sdata(m, tool_mark))
        try:
            ok = fm.PreTrimSurface(False, False, False, remove)
        except Exception as ex:
            print("pre err", ex); ok = None
        # pieces: the plane piece at x=+25 (keep)
        f = None
        for b in bodies(m):
            f = face_at(m, b, (0.025, 0.0, 0.0)) or f
        okp = f.Select4(True, sdata(m, piece_mark)) if f else None
        try:
            feat = fm.PostTrimSurface(True)
        except Exception as ex:
            print("post err", ex); feat = None
        print(f"trim tool_mark={tool_mark} piece_mark={piece_mark} remove={remove} pre={ok} piece={okp} feat={feat is not None}", sheets(m))
        app.CloseAllDocuments(True)
        if feat is not None:
            break

    # --- extend: planar square, select its +X edge, extend 10 mm
    for target in ("edge", "face"):
        assert (await a.create_part()).is_success
        await a.create_sketch("Top"); await a.add_rectangle(0, 0, 40, 30); await a.exit_sketch()
        m = _flag(a.currentModel, "ClearSelection2", "InsertPlanarRefSurface", "InsertExtendSurface",
                  "InsertOffsetSurface", "InsertDeleteFace2")
        sel(m, "Sketch1"); m.InsertPlanarRefSurface(); m.ClearSelection2(True)
        b = bodies(m)[0]
        if target == "edge":
            for e in as_list(_flag(b, "GetEdges").GetEdges()):
                e = _flag(e, "GetStartVertex", "GetEndVertex", "Select4")
                ps = [_flag(v, "GetPoint").GetPoint() for v in (e.GetStartVertex(), e.GetEndVertex())]
                if all(abs(p[0] - 0.04) < 1e-6 for p in ps):
                    e.Select4(False, sdata(m, 0))
        else:
            _flag(as_list(_flag(b, "GetFaces").GetFaces())[0], "Select4").Select4(False, sdata(m, 0))
        print("extend", target, selinfo(m))
        try:
            r = m.InsertExtendSurface(True, 0, 0.01)
            print("  extend ->", r, sheets(m))
        except Exception: traceback.print_exc()
        app.CloseAllDocuments(True)

    # --- offset 5 mm, delete face, untrim, move face on a planar square
    assert (await a.create_part()).is_success
    await a.create_sketch("Top"); await a.add_rectangle(0, 0, 40, 30); await a.exit_sketch()
    await a.create_sketch("Top"); await a.add_circle(20, 15, 5); await a.exit_sketch()
    m = _flag(a.currentModel, "ClearSelection2", "InsertPlanarRefSurface", "InsertOffsetSurface", "InsertDeleteFace2")
    sel(m, "Sketch1"); sel(m, "Sketch2", 0, True); m.InsertPlanarRefSurface(); m.ClearSelection2(True)
    print("plate with hole", sheets(m))
    face = as_list(_flag(bodies(m)[0], "GetFaces").GetFaces())[0]
    _flag(face, "Select4").Select4(False, sdata(m, 0))
    try:
        r = m.InsertOffsetSurface(0.005, False); print("offset ->", r, sheets(m))
    except Exception: traceback.print_exc()
    m.ClearSelection2(True)
    fm = _flag(m.FeatureManager, "InsertUntrimSurface2", "InsertMoveFace3")
    face = face_at(m, body_named(m, "Surface-Plane1"), (0.005, 0.0, -0.005)) or as_list(_flag(body_named(m, "Surface-Plane1"), "GetFaces").GetFaces())[0]
    for mark in (0, 1):
        m.ClearSelection2(True)
        face.Select4(False, sdata(m, mark))
        try:
            # FaceUntrimType 0=all edges? EdgeUntrimType, Distance, Merge, TrimOpposite
            f = fm.InsertUntrimSurface2(0, 0, 0.0, True, False)
            print("untrim mark", mark, f is not None, sheets(m))
            if f is not None: break
        except Exception: traceback.print_exc()
    app.CloseAllDocuments(True)

if __name__ == "__main__":
    asyncio.run(main())
