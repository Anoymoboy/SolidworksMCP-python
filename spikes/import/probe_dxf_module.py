r"""Probe: the dxf_import module end to end (add-dxf-import).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\import\probe_dxf_module.py <folder>

The probe_dxf.py DXF (60 x 40 rectangle, r 5 circle, mm) imported in mm and
saved as a part; the same file in inches (hand: 25.4 times larger).
"""

from __future__ import annotations

import asyncio
import os
import sys

from probe_dxf import circle, dxf, line

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.dxf_import import SolidWorksDxfImportMixin


class Adapter(SolidWorksDxfImportMixin, PyWin32Adapter):
    pass


async def main(folder):
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "plate.dxf")
    body = line(0, 0, 60, 0) + line(60, 0, 60, 40) + line(60, 40, 0, 40) + line(0, 40, 0, 0) + circle(30, 20, 5)
    with open(path, "w", newline="\r\n") as f:
        f.write(dxf(body))
    a = Adapter({})
    await a.connect()
    titles = []
    try:
        for unit, save in (("mm", os.path.join(folder, "plate.SLDPRT")), ("in", None)):
            if save and os.path.exists(save):
                os.remove(save)
            r = await a.import_dxf(path, unit, save)
            print(unit, r.is_success, r.error, r.data, flush=True)
            if r.is_success:
                titles.append(r.data["title"])
        print("bad", (await a.import_dxf(path + ".txt")).error, flush=True)
    finally:
        for t in titles:
            print("close", a._attempt(lambda t=t: a.swApp.CloseDoc(t), default="X"), flush=True)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
