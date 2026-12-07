r"""Probe: a bounding box reference feature.

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\references\probe_bounding_box.py

A 40 x 30 x 20 mm block. ``IFeatureManager.InsertGlobalBoundingBox(type,
hidden, surfaces, status)`` for type 0 and 1; the new feature, its
feature data and the custom properties SOLIDWORKS adds are printed.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _byref_int, _sw_type_info


def p(*a):
    print(*a, flush=True)


def tryp(label, fn):
    try:
        got = fn()
        p(label, got)
        return got
    except Exception as exc:  # noqa: BLE001
        p(label, "raised", repr(exc)[:300])
        return None


def template():
    found = sorted(glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT"))
    return found[-1] if found else None


def props(a, m, cfg=""):
    mgr = m.Extension.CustomPropertyManager(cfg)
    flag(a, mgr, "GetNames", "Get6", "Get4", "Get")
    names = a._attempt(lambda: mgr.GetNames(), default=None) or []
    out = {}
    for n in names:
        from solidworks_mcp.adapters.solidworks.documentation import _read_custom_property
        got = _read_custom_property(a, mgr, n)
        out[n] = got
    return out


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    title = None
    try:
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        import math
        c, sn = math.cos(math.radians(30)), math.sin(math.radians(30))
        pts = [(0, 0), (40 * c, 40 * sn), (40 * c - 10 * sn, 40 * sn + 10 * c), (-10 * sn, 10 * c)]
        for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
            assert (await a.add_line(x1, y1, x2, y2)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=5))).is_success
        m = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, m, "GetTitle", "ForceRebuild3", "EditUndo2", "ClearSelection2")
        title = m.GetTitle()
        p("props before", props(a, m))
        fm = _sw_type_info.flagged(m.FeatureManager, "IFeatureManager")
        flag(a, fm, "InsertGlobalBoundingBox")
        flag(a, m.Extension, "SelectByID2")
        from solidworks_mcp.adapters.solidworks.features import _null_callout
        for kind, plane in ((1, None), (0, "Top Plane"), (0, "Front Plane")):
            m.ClearSelection2(True)
            if plane:
                p("select", plane, m.Extension.SelectByID2(plane, "PLANE", 0, 0, 0, False, 0, _null_callout(), 0))
            got = tryp(f"InsertGlobalBoundingBox({kind}, False, False, 0)",
                       lambda: (fm.InsertGlobalBoundingBox(kind, False, False, st := _byref_int()), st.value))
            if got is None:
                continue
            feat = got[0] if isinstance(got, tuple) else got
            p("  status", got[1:] if isinstance(got, tuple) else None)
            if feat is None:
                continue
            feat = _sw_type_info.flagged(feat, "IFeature")
            flag(a, feat, "GetTypeName2", "GetDefinition", "GetBox")
            tryp("  name", lambda: feat.Name)
            tryp("  type", lambda: feat.GetTypeName2())
            tryp("  box", lambda: feat.GetBox())
            data = tryp("  definition", lambda: feat.GetDefinition())
            if data is not None:
                data = _sw_type_info.flagged(data, "IBoundingBoxFeatureData")
                for prop in ("IncludeHiddenBodies", "IncludeSurfaces", "PlanarEntity", "ReferenceFaceOrPlane"):
                    tryp(f"  data.{prop}", lambda: getattr(data, prop))
            m.ForceRebuild3(True)
            p("  props after", props(a, m))
            cfg = m.ConfigurationManager.ActiveConfiguration.Name
            p("  config props", cfg, props(a, m, cfg))
            again = tryp("  second insert", lambda: (fm.InsertGlobalBoundingBox(1, False, False, st := _byref_int()), st.value))
            if again and again[0] is not None:
                p("  second made", _sw_type_info.flagged(again[0], "IFeature").Name)
                tryp("  undo2", lambda: m.EditUndo2(1))
            tryp("  undo", lambda: m.EditUndo2(1))
    finally:
        if title:
            p("close", a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
