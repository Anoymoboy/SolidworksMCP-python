r"""Probe: Parasolid and 3MF export (add-export-formats, task 1.1).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\export\probe_export_formats.py

A 60 x 40 x 10 mm block is exported with SaveAs3 to .x_t, .x_b and .3mf in a
scratch folder; each file is inspected (size, header, the 3MF package and its
mesh) and the Parasolid files are imported back. Only documents the probe
opened are closed, without saving.
"""

# ruff: noqa: B023 - each lambda runs at once, inside its own loop pass

from __future__ import annotations

import asyncio
import glob
import os
import tempfile
import zipfile

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info

SCRATCH = os.path.join(tempfile.gettempdir(), "sw_probe_export")


def p(*a):
    print(*a, flush=True)


def template():
    found = sorted(
        glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT")
    )
    return found[-1] if found else None


def open_titles(a):
    docs = a._attempt(lambda: a.swApp.GetDocuments(), default=None) or []
    titles = []
    for doc in docs:
        doc = _sw_type_info.flagged(doc, "IModelDoc2")
        flag(a, doc, "GetTitle")
        title = a._attempt(lambda d=doc: d.GetTitle())
        if title:
            titles.append(str(title))
    return titles


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    before = set(open_titles(a))
    try:
        os.makedirs(SCRATCH, exist_ok=True)
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(0, 0, 60, 40)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=10))).is_success
        doc = a.currentModel
        flag(a, doc, "SaveAs3")
        for ext in ("x_t", "x_b", "3mf", "sat"):
            path = os.path.join(SCRATCH, f"export_block.{ext}")
            if os.path.exists(path):
                os.remove(path)
            ok = a._attempt(lambda: doc.SaveAs3(path, 0, 2))
            size = os.path.getsize(path) if os.path.exists(path) else None
            p(ext, "SaveAs3", ok, "size", size)
            if ext in ("x_t", "sat") and size:
                with open(path, "rb") as f:
                    p("   head", f.read(160))
            if ext == "3mf" and size:
                with zipfile.ZipFile(path) as z:
                    p("   parts", z.namelist())
                    model = next(n for n in z.namelist() if n.endswith(".model"))
                    text = z.read(model).decode("utf-8", "replace")
                    p("   model head", text[:600])
                    p(
                        "   triangles",
                        text.count("<triangle "),
                        "vertices",
                        text.count("<vertex "),
                    )
        model_title = a._attempt(lambda: doc.GetTitle())
        a._attempt(lambda: a.swApp.CloseDoc(model_title))
        a.currentModel = None
        for ext in ("x_t", "x_b"):
            r = await a.import_model(os.path.join(SCRATCH, f"export_block.{ext}"))
            p("import", ext, r.is_success, r.data, r.error)
            if r.is_success:
                await a.close_model(False)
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
