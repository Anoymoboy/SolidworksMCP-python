r"""Probe: list and replace document references (add-reference-repair, task 1.1).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\references\probe_references.py

Two parts (a 40 x 30 x 20 block and a 30 x 30 x 10 plate) and an assembly
holding the block, all saved to a scratch folder and closed. Then:
GetDocumentDependencies2 on the closed assembly; the block file renamed
(a broken reference); ReplaceReferencedDocument(asm, block, plate) on the
closed assembly; dependencies again; the assembly opened and its component
read; IModelDoc2.GetDependencies2 on the open document. Only documents the
probe opened are closed; the scratch folder is the probe's own.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import os
import shutil
import tempfile

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _component_pairs, _sw_type_info

SCRATCH = os.path.join(tempfile.gettempdir(), "sw_probe_refs")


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


async def part(a, path, w, h, d):
    assert (await a.create_part(template=template())).is_success
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(0, 0, w, h)).is_success
    assert (await a.exit_sketch()).is_success
    assert (await a.create_extrusion(ExtrusionParameters(depth=d))).is_success
    assert (await a.save_file(path)).is_success


def close_all_mine(a):
    docs = a._attempt(lambda: a.swApp.GetDocuments(), default=None) or []
    for doc in docs:
        d = _sw_type_info.flagged(doc, "IModelDoc2")
        flag(a, d, "GetTitle", "GetPathName")
        path = a._attempt(lambda d=d: d.GetPathName()) or ""
        t = a._attempt(lambda d=d: d.GetTitle())
        if SCRATCH.lower() in path.lower() or (t and t.startswith(("Assem", "Part"))) and not path:
            p("close", t, a._attempt(lambda t=t: a.swApp.CloseDoc(t), default="X"))


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    try:
        shutil.rmtree(SCRATCH, ignore_errors=True)
        os.makedirs(SCRATCH)
        block = os.path.join(SCRATCH, "ref_block.SLDPRT")
        plate = os.path.join(SCRATCH, "ref_plate.SLDPRT")
        asm = os.path.join(SCRATCH, "ref_asm.SLDASM")
        await part(a, block, 40, 30, 20)
        await part(a, plate, 30, 30, 10)
        assert (await a.create_assembly()).is_success
        assert (await a.insert_component(block, 0.0, 0.0, 0.0)).is_success
        r = await a.save_file(asm)
        p("save asm", r.is_success, r.error)
        close_all_mine(a)
        app = a.swApp
        flag(a, app, "GetDocumentDependencies2", "ReplaceReferencedDocument", "OpenDoc6")
        tryp("deps (closed, traverse, search, ro)", lambda: app.GetDocumentDependencies2(asm, True, True, False))
        tryp("deps (closed, no traverse, no search)", lambda: app.GetDocumentDependencies2(asm, False, False, False))
        moved = os.path.join(SCRATCH, "ref_block_moved.SLDPRT")
        os.rename(block, moved)
        tryp("deps after rename (search)", lambda: app.GetDocumentDependencies2(asm, False, True, False))
        tryp("deps after rename (no search)", lambda: app.GetDocumentDependencies2(asm, False, False, False))
        tryp("ReplaceReferencedDocument(asm, block, plate)", lambda: app.ReplaceReferencedDocument(asm, block, plate))
        tryp("deps after replace", lambda: app.GetDocumentDependencies2(asm, False, False, False))
        tryp("ReplaceReferencedDocument(asm, nothing, plate)", lambda: app.ReplaceReferencedDocument(asm, os.path.join(SCRATCH, "nope.SLDPRT"), plate))
        r = await a.open_model(asm) if hasattr(a, "open_model") else None
        p("open asm", None if r is None else (r.is_success, r.error))
        asmdoc = _sw_type_info.flagged(a.currentModel, "IAssemblyDoc")
        for name, comp in _component_pairs(a, asmdoc):
            comp = _sw_type_info.flagged(comp, "IComponent2")
            flag(a, comp, "GetPathName")
            p("  component", name, a._attempt(lambda: comp.GetPathName()))
        m = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, m, "GetDependencies2")
        tryp("open GetDependencies2(False, False, False)", lambda: m.GetDependencies2(False, False, False))
        tryp("ReplaceReferencedDocument while open", lambda: app.ReplaceReferencedDocument(asm, plate, moved))
    finally:
        close_all_mine(a)
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
