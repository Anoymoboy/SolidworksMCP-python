r"""Probe: library appearances (.p2m) on a part, body and face (add-appearance-textures).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\appearance\probe_render_material.py

A 40 x 30 x 20 mm block. Questions: does CreateRenderMaterial take a .p2m
path; what AddEntity accepts (the model, a body, a face); how the two out
ids of AddDisplayStateSpecificRenderMaterial come back under late binding;
what GetRenderMaterials2 reads back (FileName, entities, ids); does
DeleteDisplayStateSpecificRenderMaterial take it off. Only documents the
probe opened are closed, without saving.
"""

# ruff: noqa: B023

from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "assembly"))

from probe_explode import open_titles, p, template, tryp  # noqa: E402

from solidworks_mcp.adapters.base import ExtrusionParameters  # noqa: E402
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter  # noqa: E402
from solidworks_mcp.adapters.solidworks.com_utils import flag  # noqa: E402
from solidworks_mcp.adapters.solidworks.io import _sw_type_info  # noqa: E402
from solidworks_mcp.adapters.solidworks.part_features import resolve_faces  # noqa: E402

LIB = r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\data\graphics\Materials"
BRUSHED = os.path.join(LIB, r"metal\aluminum\brushed aluminum.p2m")
BRASS = os.path.join(LIB, r"metal\brass\brushed brass.p2m")


def rm_flag(a, rm):
    flag(
        a,
        rm,
        "AddEntity",
        "GetEntities",
        "GetEntitiesCount",
        "GetMaterialIds",
        "RemoveAllEntities",
    )
    return rm


def show(a, ext, label):
    for opt in (1, 2):
        mats = tryp(
            f"[{label}] GetRenderMaterials2({opt}, None)",
            lambda: ext.GetRenderMaterials2(opt, None),
        )
        for m in list(mats or []):
            m = rm_flag(a, _sw_type_info.flagged(m, "IRenderMaterial"))
            p(
                "   FileName",
                a._attempt(lambda: m.FileName, default="X"),
                "| TextureFilename",
                a._attempt(lambda: m.TextureFilename, default="X"),
                "| count",
                a._attempt(lambda: m.GetEntitiesCount(), default="X"),
                "| ids",
                a._attempt(lambda: m.GetMaterialIds(), default="X"),
                "| ents",
                a._attempt(
                    lambda: [type(e).__name__ for e in (m.GetEntities() or [])],
                    default="X",
                ),
                "| MappingType",
                a._attempt(lambda: m.MappingType, default="X"),
            )


async def run(a):
    import pythoncom
    import win32com.client as w

    assert (await a.create_part(template=template())).is_success
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(0, 0, 40, 30)).is_success
    assert (await a.exit_sketch()).is_success
    assert (await a.create_extrusion(ExtrusionParameters(depth=20))).is_success
    model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
    ext = model.Extension
    flag(
        a,
        ext,
        "CreateRenderMaterial",
        "AddDisplayStateSpecificRenderMaterial",
        "GetRenderMaterials2",
        "DeleteDisplayStateSpecificRenderMaterial",
        "GetRenderMaterialsCount2",
    )
    p("exists", os.path.exists(BRUSHED), os.path.exists(BRASS))
    show(a, ext, "start")

    # whole part
    rm = tryp("CreateRenderMaterial brushed", lambda: ext.CreateRenderMaterial(BRUSHED))
    rm = rm_flag(a, _sw_type_info.flagged(rm, "IRenderMaterial"))
    tryp("AddEntity(model)", lambda: rm.AddEntity(model))
    i1 = w.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    i2 = w.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    tryp(
        "Add part (byref)",
        lambda: ext.AddDisplayStateSpecificRenderMaterial(rm, 1, None, i1, i2),
    )
    p("ids", i1.value, i2.value)
    tryp("GraphicsRedraw2", lambda: model.GraphicsRedraw2())
    show(a, ext, "after part")
    tryp("count2", lambda: ext.GetRenderMaterialsCount2(1, None))

    # a face
    face = _sw_type_info.flagged(resolve_faces(a, [[20, 15, 20]])[0], "IFace2")
    rm2 = rm_flag(
        a, _sw_type_info.flagged(ext.CreateRenderMaterial(BRASS), "IRenderMaterial")
    )
    tryp("AddEntity(face)", lambda: rm2.AddEntity(face))
    j1 = w.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    j2 = w.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    tryp(
        "Add face",
        lambda: ext.AddDisplayStateSpecificRenderMaterial(rm2, 1, None, j1, j2),
    )
    p("face ids", j1.value, j2.value)
    show(a, ext, "after face")

    # a body
    flag(a, face, "GetBody")
    body = _sw_type_info.flagged(face.GetBody(), "IBody2")
    rm3 = rm_flag(
        a, _sw_type_info.flagged(ext.CreateRenderMaterial(BRASS), "IRenderMaterial")
    )
    tryp("AddEntity(body)", lambda: rm3.AddEntity(body))
    k1 = w.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    k2 = w.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    tryp(
        "Add body",
        lambda: ext.AddDisplayStateSpecificRenderMaterial(rm3, 1, None, k1, k2),
    )
    p("body ids", k1.value, k2.value)
    show(a, ext, "after body")

    tryp("rebuild", lambda: model.ForceRebuild3(False))
    show(a, ext, "after rebuild")

    # ids and entity kinds from a fresh read
    for m in list(ext.GetRenderMaterials2(1, None) or []):
        m = rm_flag(a, _sw_type_info.flagged(m, "IRenderMaterial"))
        o1 = w.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
        o2 = w.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
        got = tryp("GetMaterialIds byref", lambda: m.GetMaterialIds(o1, o2))
        p("   ids", o1.value, o2.value, got)
        for e in m.GetEntities() or []:
            f = _sw_type_info.flagged(e, "IFace2")
            b = _sw_type_info.flagged(e, "IBody2")
            d = _sw_type_info.flagged(e, "IModelDoc2")
            flag(a, f, "GetArea")
            flag(a, d, "GetTitle")
            p(
                "   entity area",
                a._attempt(lambda: f.GetArea(), default="X"),
                "body name",
                a._attempt(lambda: b.Name, default="X"),
                "title",
                a._attempt(lambda: d.GetTitle(), default="X"),
            )
    # applying the same appearance to the part twice
    rm4 = rm_flag(
        a, _sw_type_info.flagged(ext.CreateRenderMaterial(BRUSHED), "IRenderMaterial")
    )
    rm4.AddEntity(model)
    q1 = w.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    q2 = w.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    tryp(
        "Add part again",
        lambda: ext.AddDisplayStateSpecificRenderMaterial(rm4, 1, None, q1, q2),
    )
    p("again ids", q1.value, q2.value)
    show(a, ext, "after part twice")

    # bad path
    tryp(
        "CreateRenderMaterial missing",
        lambda: ext.CreateRenderMaterial(r"C:\nope\x.p2m"),
    )

    # delete face one
    tryp(
        "Delete face (ints)",
        lambda: ext.DeleteDisplayStateSpecificRenderMaterial(j1.value, j2.value),
    )
    tryp(
        "Delete brass (arrays, face ids)",
        lambda: ext.DeleteDisplayStateSpecificRenderMaterial(
            w.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_I4, [j1.value]),
            w.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_I4, [j2.value]),
        ),
    )
    show(a, ext, "after delete brass")
    ids = w.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_I4, [i1.value, q1.value])
    ids2 = w.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_I4, [i2.value, q2.value])
    tryp(
        "Delete part (arrays)",
        lambda: ext.DeleteDisplayStateSpecificRenderMaterial(ids, ids2),
    )
    show(a, ext, "after delete part")


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    before = set(open_titles(a))
    try:
        await run(a)
    finally:
        for title in open_titles(a):
            if title not in before:
                p(
                    "close",
                    title,
                    a._attempt(lambda t=title: a.swApp.CloseDoc(t), default="X"),
                )
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
