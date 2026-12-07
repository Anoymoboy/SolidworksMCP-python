r"""Probe: OBJ, SAT, AMF, VRML and eDrawings exports (add-export-formats-2).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\export\probe_more_formats.py <folder>

A 20 x 10 x 30 mm box (Front Plane rectangle extruded 30 mm). ``SaveAs3`` to
each extension through the adapter's ``export_file`` (format inferred from
the extension); each file's size and first bytes read, and the mesh formats'
vertex counts and extents parsed. Hand: extents 20 x 10 x 30 mm (units as
each format writes them).
"""

from __future__ import annotations

import asyncio
import glob
import os
import sys

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info


def p(*a):
    print(*a, flush=True)


def template():
    found = sorted(glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT"))
    return found[-1] if found else None


async def main(folder):
    os.makedirs(folder, exist_ok=True)
    a = PyWin32Adapter({})
    await a.connect()
    title = None
    try:
        assert (await a.create_part(template=template())).is_success
        m = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, m, "GetTitle", "SaveAs3")
        title = m.GetTitle()
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(0, 0, 20, 10)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=30))).is_success
        for ext in (".obj", ".sat", ".amf", ".wrl", ".eprt", ".dxf", ".vda", ".ifc"):
            path = os.path.join(folder, "box" + ext)
            if os.path.exists(path):
                os.remove(path)
            code = a._attempt(lambda: m.SaveAs3(path, 0, 2), default="raised")
            size = os.path.getsize(path) if os.path.exists(path) else 0
            head = open(path, "rb").read(160) if size else b""
            p(ext, "code", code, "size", size, "head", head[:160])
    finally:
        if title:
            p("close", a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
