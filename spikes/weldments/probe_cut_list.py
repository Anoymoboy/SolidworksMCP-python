"""Probe: cut list folders in a weldment part and the drawing cut list table.

1. A mitred 500 x 300 frame plus a 400 mm leg (3 cut list folders), saved.
2. The Solid Bodies folder: GetAutomaticCutList / GetAutomaticUpdate, set
   both, UpdateCutList.
3. Each CutListFolder: name, body count; rename one (IFeature.Name); add a
   custom property on one (CustomPropertyManager.Add3); ExcludeFromCutList
   on one, read back.
4. A drawing with a view of the part; IView.InsertWeldmentTable with the
   install's "cut list.sldwldtbt"; row/column count and cell text.

    $env:PYTHONPATH = "src"
    .venv\\Scripts\\python.exe spikes\\weldments\\probe_cut_list.py
"""

from __future__ import annotations

import asyncio
import os
import tempfile

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.io import _sw_type_info as sti
from solidworks_mcp.adapters.solidworks.weldments import _flag

RECT = [([0, 0, 0], [500, 0, 0]), ([500, 0, 0], [500, 300, 0]),
        ([500, 300, 0], [0, 300, 0]), ([0, 300, 0], [0, 0, 0])]


def folders(adapter):
    model = adapter.currentModel
    feat = _flag(model, "FirstFeature").FirstFeature()
    body_folder, cut = None, []
    while feat is not None:
        feat = sti.flagged(feat, "IFeature")
        if feat.GetTypeName2() == "SolidBodyFolder":
            body_folder = sti.flagged(feat.GetSpecificFeature2(), "IBodyFolder")
            sub = feat.GetFirstSubFeature()
            while sub is not None:
                sub = sti.flagged(sub, "IFeature")
                if sub.GetTypeName2() == "CutListFolder":
                    cut.append(sub)
                sub = sub.GetNextSubFeature()
        feat = feat.GetNextFeature()
    return body_folder, cut


def describe(cut):
    out = []
    for f in cut:
        bf = sti.flagged(f.GetSpecificFeature2(), "IBodyFolder")
        out.append((f.Name, bf.GetBodyCount(), f.ExcludeFromCutList))
    return out


def part_steps(adapter):
    body_folder, cut = folders(adapter)
    print("AUTO", body_folder.GetAutomaticCutList(), body_folder.GetAutomaticUpdate())
    print("SET AUTO OFF", body_folder.SetAutomaticCutList(False),
          body_folder.GetAutomaticCutList())
    print("SET AUTO ON", body_folder.SetAutomaticCutList(True),
          body_folder.GetAutomaticCutList())
    print("SET UPDATE ON", body_folder.SetAutomaticUpdate(True),
          body_folder.GetAutomaticUpdate())
    print("UPDATE", body_folder.UpdateCutList())
    print("FOLDERS", describe(cut))
    first = cut[0]
    first.Name = "Long rails"
    print("RENAMED", first.Name)
    mgr = sti.flagged(first.CustomPropertyManager, "ICustomPropertyManager")
    print("ADD3", mgr.Add3("FINISH", 30, "PAINT BLACK", 2))
    from solidworks_mcp.adapters.solidworks.documentation import _read_custom_property
    print("GET", _read_custom_property(adapter, mgr, "FINISH"))
    last = cut[-1]
    last.ExcludeFromCutList = True
    print("EXCLUDED", last.Name, last.ExcludeFromCutList)
    adapter.currentModel.ForceRebuild3(True)
    _, cut = folders(adapter)
    print("AFTER", describe(cut))


def read_table(table):
    ta = sti.flagged(table, "ITableAnnotation")
    rows, cols = ta.RowCount, ta.ColumnCount
    print("ROWS", rows, "COLS", cols)
    for r in range(rows):
        print("   ", [ta.Text(r, c) for c in range(cols)])


def table_steps(adapter, view_name, template):
    drawing = sti.flagged(adapter.currentModel, "IDrawingDoc")
    print("ACTIVATE", drawing.ActivateView(view_name))
    view = sti.flagged(drawing.ActiveDrawingView, "IView")
    config = view.ReferencedConfiguration
    print("VIEW", view.GetName2(), "CONFIG", config)
    for args in ((True, 0.0, 0.0, 1, "", template),
                 (False, 0.02, 0.2, 3, "", template),
                 (False, 0.02, 0.2, 1, config, template),
                 (False, 0.02, 0.2, 1, "Default", template),
                 (False, 0.02, 0.2, 1, "", "")):
        table = view.InsertWeldmentTable(*args)
        print("TRY", args[:5], "template" if args[5] else "no template", table is not None)
        if table is not None:
            read_table(table)


async def close_probe_docs(adapter, before) -> None:
    """Close this probe's documents: those under an mcp_cutlist_ folder, or,
    given ``before``, every document opened since."""
    for doc in (await adapter.list_open_documents()).data:
        ours = "mcp_cutlist_" in doc["path"] or (
            before is not None and doc["title"] not in before)
        if ours:
            adapter.swApp.CloseDoc(doc["title"])
            print("CLOSED", doc["title"])


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    await close_probe_docs(adapter, before=None)
    before = {d["title"] for d in (await adapter.list_open_documents()).data}
    folder = tempfile.mkdtemp(prefix="mcp_cutlist_")
    path = os.path.join(folder, os.path.basename(folder) + ".sldprt")
    assert (await adapter.create_part()).is_success
    await adapter.create_3d_sketch()
    for s, e in [*RECT, ([0, 0, 0], [0, 0, 400])]:
        await adapter.add_3d_line(s, e)
    await adapter.exit_sketch()
    m = await adapter.add_structural_member(
        "3DSketch1", "ansi inch", "square tube", "2 x 2 x 0.25",
        [{"segments": ["Line1", "Line2", "Line3", "Line4"]}, {"segments": ["Line5"]}])
    print("MEMBER", m.error or m.data["members"])
    r = adapter._handle_com_operation("part", lambda: part_steps(adapter))
    print("PART", r.error or "ok")
    print("SAVE", (await adapter.save_file(path)).error)
    d = await adapter.create_drawing()
    print("DRAWING", d.error)
    v = await adapter.create_drawing_view({"model_path": path, "orientation": "isometric"})
    print("VIEW", v.error or v.data)
    exe = adapter.swApp.GetExecutablePath()
    print("EXE", exe)
    template = r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\lang\english\cut list.sldwldtbt"
    print("TEMPLATE", template, os.path.exists(template))
    view_name = v.data.get("view_name") or v.data.get("name") if v.is_success else "Drawing View1"
    r = adapter._handle_com_operation("table", lambda: table_steps(adapter, view_name, template))
    print("TABLE STEP", r.error or "ok")
    print("FOLDER", folder)
    await close_probe_docs(adapter, before)


if __name__ == "__main__":
    asyncio.run(main())
