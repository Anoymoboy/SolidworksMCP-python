r"""Probe: importing STEP, IGES and Parasolid files (add-model-import, task 1.1).

One case per process, in process through the adapter:

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\import\probe_import.py <case>

A 60 x 40 x 10 mm block (24000 mm^3) is exported to a scratch folder and
closed; the case imports it back and reads the volume. The 3D Interconnect
preference is restored afterwards. Only documents the probe opened are
closed, without saving.

Cases: loadfile, opendoc, shell, formats, on (3D Interconnect left on).
"""

# ruff: noqa: B023 - each lambda runs at once, inside its own loop pass

from __future__ import annotations

import asyncio
import glob
import os
import sys
import tempfile
import time

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import part_features as pf
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _byref_int, _sw_type_info

CASES = ("loadfile", "opendoc", "shell", "formats", "on")
SCRATCH = os.path.join(tempfile.gettempdir(), "sw_probe_import")
INTERCONNECT = 691


def p(*a):
    print(*a, flush=True)


def template():
    found = sorted(
        glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT")
    )
    return found[-1] if found else None


def tryp(label, fn):
    try:
        got = fn()
        p(label, got)
        return got
    except Exception as exc:  # noqa: BLE001 - a probe reports every failure
        p(label, "raised", repr(exc)[:300])
        return None


async def export(a, ext):
    os.makedirs(SCRATCH, exist_ok=True)
    assert (await a.create_part(template=template())).is_success
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(0, 0, 60, 40)).is_success
    assert (await a.exit_sketch()).is_success
    assert (await a.create_extrusion(ExtrusionParameters(depth=10))).is_success
    path = os.path.join(SCRATCH, f"import_block.{ext}")
    if os.path.exists(path):
        os.remove(path)
    if ext == "x_t":
        doc = a.currentModel
        flag(a, doc, "SaveAs")
        p("SaveAs x_t", a._attempt(lambda: doc.SaveAs(path)), os.path.exists(path))
    else:
        fmt = {"step": "step", "igs": "iges"}[ext]
        r = await a.export_file(path, fmt)
        p("export", ext, r.is_success, r.error, os.path.exists(path))
    title = a._attempt(lambda: a.currentModel.GetTitle())
    a._attempt(lambda: a.swApp.CloseDoc(title))
    a.currentModel = None
    return path


def read(a, doc, label):
    doc = _sw_type_info.flagged(doc, "IModelDoc2")
    flag(a, doc, "GetType", "GetTitle", "GetPathName")
    kind = a._attempt(lambda: doc.GetType())
    p(
        f"[{label}] type",
        kind,
        "title",
        a._attempt(lambda: doc.GetTitle()),
        "path",
        a._attempt(lambda: doc.GetPathName()),
    )
    a.currentModel = doc
    if kind == 1:
        snap = a._attempt(lambda: pf.snapshot(a))
        p(f"[{label}] snapshot", snap, "hand volume 24000, box [60, 40, 10]")


def interconnect(a, value=None):
    app = a.swApp
    flag(a, app, "GetUserPreferenceToggle", "SetUserPreferenceToggle")
    if value is not None:
        a._attempt(lambda: app.SetUserPreferenceToggle(INTERCONNECT, value))
    return a._attempt(lambda: app.GetUserPreferenceToggle(INTERCONNECT))


async def case_loadfile(a, ext="step"):
    path = await export(a, ext)
    app = a.swApp
    flag(a, app, "LoadFile4", "GetImportFileData")
    data = tryp("GetImportFileData", lambda: app.GetImportFileData(path))
    errs = _byref_int()
    if data is None:
        import pythoncom
        import win32com.client as w

        data = w.VARIANT(pythoncom.VT_DISPATCH, None)
        p("  no import data: passing a null dispatch")
    doc = tryp("LoadFile4", lambda: app.LoadFile4(path, "r", data, errs))
    p("  errors", getattr(errs, "value", errs))
    if doc is not None:
        read(a, doc, f"loadfile {ext}")


async def case_opendoc(a):
    path = await export(a, "step")
    app = a.swApp
    flag(a, app, "OpenDoc6")
    import pythoncom

    errs, warns = _byref_int(), _byref_int()
    doc = tryp(
        "OpenDoc6(type 1, silent)", lambda: app.OpenDoc6(path, 1, 1, "", errs, warns)
    )
    p(
        "  errors",
        getattr(errs, "value", errs),
        "warnings",
        getattr(warns, "value", warns),
    )
    if doc is not None:
        read(a, doc, "opendoc")
    del pythoncom


async def case_shell(a):
    import win32api

    path = await export(a, "step")
    app = a.swApp
    flag(a, app, "GetDocumentCount")
    n = a._attempt(lambda: app.GetDocumentCount())
    start = time.monotonic()
    win32api.ShellExecute(0, "open", path, None, None, 1)
    while time.monotonic() - start < 60:
        time.sleep(0.5)
        if a._attempt(lambda: app.GetDocumentCount()) > n:
            break
    time.sleep(0.5)
    p("shell open took", round(time.monotonic() - start, 1), "s")
    read(a, a._attempt(lambda: app.ActiveDoc), "shell")


async def case_formats(a):
    for ext in ("x_t",):
        await case_loadfile(a, ext)
        for title in open_titles(a):
            if "import_block" in title.lower():
                a._attempt(lambda t=title: a.swApp.CloseDoc(t))


async def case_on(a):
    interconnect(a, True)
    await case_loadfile(a)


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


async def main(case):
    a = PyWin32Adapter({})
    await a.connect()
    before = set(open_titles(a))
    p("already open (left alone)", sorted(before))
    was = interconnect(a)
    p("3D Interconnect was", was)
    interconnect(a, False)
    try:
        await globals()[f"case_{case}"](a)
    finally:
        interconnect(a, bool(was))
        p("3D Interconnect restored", interconnect(a))
        for title in open_titles(a):
            if title not in before:
                p(
                    "close",
                    title,
                    a._attempt(lambda t=title: a.swApp.CloseDoc(t), default="X"),
                )
        await a.disconnect()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(f"usage: probe_import.py {{{'|'.join(CASES)}}}")
    asyncio.run(main(sys.argv[1]))
