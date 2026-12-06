r"""Probe: print a drawing without dialogs (add-print, task 1.1).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\print\probe_print.py

A 60 x 40 x 10 mm plate in a two-sheet drawing, printed to the local
"Microsoft Print to PDF" printer with IModelDocExtension.PrintOut4 and a
print file name, so nothing reaches paper. The print specification is read
first; the output file's size and page count are read after. Only
documents the probe opened are closed, without saving.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import os
import re
import tempfile
import time

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info

SCRATCH = os.path.join(tempfile.gettempdir(), "sw_probe_print")
PRINTER = "Microsoft Print to PDF"


def p(*a):
    print(*a, flush=True)


def template():
    found = sorted(glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT"))
    return found[-1] if found else None


def tryp(label, fn):
    try:
        got = fn()
        p(label, got)
        return got
    except Exception as exc:  # noqa: BLE001
        p(label, "raised", repr(exc)[:300])
        return None


def pages(path):
    data = open(path, "rb").read()
    return len(re.findall(rb"/Type\s*/Page[^s]", data))


def wait_for(path, seconds=30):
    end = time.time() + seconds
    while time.time() < end:
        if os.path.exists(path) and os.path.getsize(path) > 0:
            time.sleep(1)
            return os.path.getsize(path)
        time.sleep(0.5)
    return None


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    try:
        os.makedirs(SCRATCH, exist_ok=True)
        for f in glob.glob(os.path.join(SCRATCH, "*.pdf")):
            os.remove(f)
        path = os.path.join(SCRATCH, "print_plate.SLDPRT")
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(0, 0, 60, 40)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=10))).is_success
        assert (await a.save_file(path)).is_success
        assert (await a.create_drawing()).is_success
        r = await a.create_drawing_view({"model_path": path, "orientation": "front", "position_x": 120, "position_y": 150})
        p("view", r.is_success)
        r = await a.add_sheet() if hasattr(a, "add_sheet") else None
        p("add sheet", None if r is None else (r.is_success, r.error))
        model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        ext = model.Extension
        flag(a, ext, "GetPrintSpecification", "PrintOut4")
        spec = tryp("GetPrintSpecification", lambda: ext.GetPrintSpecification())
        spec = _sw_type_info.flagged(spec, "IPrintSpecification")
        flag(a, spec, "AddPrintRange", "ResetPrintRange", "RestoreDefaults")
        for n in ("NumberOfCopies", "Collate", "PrintRange", "SheetCount", "CurrentSheet", "ScaleMethod", "PrinterQueue", "PrintToFile", "PrintFile"):
            tryp(f"  {n}", lambda n=n: getattr(spec, n))
        out = os.path.join(SCRATCH, "all_sheets.pdf")
        t0 = time.time()
        tryp(f"PrintOut4({PRINTER!r}, {out!r}, spec)", lambda: ext.PrintOut4(PRINTER, out, spec))
        p("  returned after", round(time.time() - t0, 1), "s; file", wait_for(out), "pages", pages(out) if os.path.exists(out) else None)
        tryp("ResetPrintRange", lambda: spec.ResetPrintRange())
        tryp("AddPrintRange(1, 1)", lambda: spec.AddPrintRange(1, 1))
        tryp("  PrintRange", lambda: spec.PrintRange)
        out2 = os.path.join(SCRATCH, "sheet1.pdf")
        tryp("PrintOut4 sheet 1", lambda: ext.PrintOut4(PRINTER, out2, spec))
        p("  file", wait_for(out2), "pages", pages(out2) if os.path.exists(out2) else None)
        tryp("ResetPrintRange", lambda: spec.ResetPrintRange())
        tryp("AddPrintRange(1, 2)", lambda: spec.AddPrintRange(1, 2))
        tryp("  PrintRange", lambda: spec.PrintRange)
        out4 = os.path.join(SCRATCH, "both.pdf")
        tryp("PrintOut4 sheets 1-2", lambda: ext.PrintOut4(PRINTER, out4, spec))
        p("  file", wait_for(out4), "pages", pages(out4) if os.path.exists(out4) else None)
        tryp("ResetPrintRange", lambda: spec.ResetPrintRange())
        tryp("AddPrintRange(2, 2)", lambda: spec.AddPrintRange(2, 2))
        tryp("AddPrintRange(1, 1)", lambda: spec.AddPrintRange(1, 1))
        tryp("  PrintRange", lambda: spec.PrintRange)
        tryp("NumberOfCopies = 2", lambda: setattr(spec, "NumberOfCopies", 2))
        out5 = os.path.join(SCRATCH, "two_ranges_two_copies.pdf")
        tryp("PrintOut4 2,1 x2", lambda: ext.PrintOut4(PRINTER, out5, spec))
        p("  file", wait_for(out5), "pages", pages(out5) if os.path.exists(out5) else None)
        import win32print
        p("printers", [x[2] for x in win32print.EnumPrinters(win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS)])
        p("default printer", win32print.GetDefaultPrinter())
        out3 = os.path.join(SCRATCH, "bad_printer.pdf")
        tryp("PrintOut4 no such printer", lambda: ext.PrintOut4("No Such Printer 9", out3, spec))
        p("  file", wait_for(out3, 8))
    finally:
        docs = a._attempt(lambda: a.swApp.GetDocuments(), default=None) or []
        for doc in docs:
            d = _sw_type_info.flagged(doc, "IModelDoc2")
            flag(a, d, "GetTitle")
            t = a._attempt(lambda d=d: d.GetTitle())
            if t and ("print_plate" in t or t.startswith("Draw")):
                p("close", t, a._attempt(lambda t=t: a.swApp.CloseDoc(t), default="X"))
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
