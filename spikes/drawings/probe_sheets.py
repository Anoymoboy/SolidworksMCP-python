r"""Probe: multi-sheet drawings (add-drawing-sheets, task 1.1).

One case per process, in process through the adapter:

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\drawings\probe_sheets.py <case>

A 60 x 40 x 10 mm plate is saved to a scratch folder; a new drawing gets a
front view on its first sheet. Only documents the probe opened are closed,
without saving.

Cases: add, delete.
"""

# ruff: noqa: B023 - each lambda runs at once, inside its own loop pass

from __future__ import annotations

import asyncio
import glob
import os
import sys
import tempfile

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import drawing_sheet as ds
from solidworks_mcp.adapters.solidworks import drawing_views as dv
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info

CASES = ("add", "delete")
SCRATCH = os.path.join(tempfile.gettempdir(), "sw_probe_sheets")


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


async def drawing(a):
    os.makedirs(SCRATCH, exist_ok=True)
    path = os.path.join(SCRATCH, "sheet_plate.SLDPRT")
    assert (await a.create_part(template=template())).is_success
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(0, 0, 60, 40)).is_success
    assert (await a.exit_sketch()).is_success
    assert (await a.create_extrusion(ExtrusionParameters(depth=10))).is_success
    assert (await a.save_file(path)).is_success
    assert (await a.create_drawing()).is_success
    r = await a.create_drawing_view(
        {
            "model_path": path,
            "orientation": "front",
            "position_x": 120,
            "position_y": 150,
        }
    )
    p("front view", r.is_success, r.data and r.data.get("name"))
    return path


def state(a, label):
    d = dv._drawing(a)
    flag(a, d, "GetSheetNames", "GetCurrentSheet", "GetViews", "Sheet")
    names = a._attempt(lambda: list(d.GetSheetNames()))
    cur = a._attempt(lambda: ds._sheet(a).GetName())
    p(f"[{label}] sheets", names, "current", cur)
    for n in names or []:
        sh = a._attempt(lambda: d.Sheet(n))
        if sh is None:
            p("   Sheet(", n, ") None")
            continue
        sh = _sw_type_info.flagged(sh, "ISheet")
        flag(a, sh, "GetProperties2", "GetTemplateName", "GetViews")
        props = a._attempt(lambda: [float(v) for v in sh.GetProperties2()])
        views = a._attempt(lambda: sh.GetViews())
        vnames = []
        for v in views or []:
            v = _sw_type_info.flagged(v, "IView")
            flag(a, v, "GetName2")
            vnames.append(a._attempt(lambda v=v: v.GetName2()))
        p(
            "   ",
            n,
            ds.describe_sheet(props, a._attempt(lambda: sh.GetTemplateName()))
            if props
            else props,
            "views",
            vnames,
        )
    p("   io view names", dv.names(a))


async def case_add(a):
    await drawing(a)
    state(a, "start")
    d = dv._drawing(a)
    flag(a, d, "NewSheet4", "ActivateSheet")
    a4 = ds.PAPER_SIZES["a4"]
    got = tryp(
        "NewSheet4('Parts', A4, A4 format, 1, 2, False)",
        lambda: d.NewSheet4(
            "Parts",
            a4,
            a4,
            1.0,
            2.0,
            False,
            "",
            0.0,
            0.0,
            "Default",
            0.0,
            0.0,
            0.0,
            0.0,
            0,
            0,
        ),
    )
    state(a, "after named (is it current?)")
    got = tryp(
        "NewSheet4('', A3)",
        lambda: d.NewSheet4(
            "",
            ds.PAPER_SIZES["a3"],
            ds.PAPER_SIZES["a3"],
            1.0,
            1.0,
            False,
            "",
            0.0,
            0.0,
            "Default",
            0.0,
            0.0,
            0.0,
            0.0,
            0,
            0,
        ),
    )
    state(a, "after unnamed")
    tryp(
        "NewSheet4('Parts') again",
        lambda: d.NewSheet4(
            "Parts",
            a4,
            a4,
            1.0,
            1.0,
            False,
            "",
            0.0,
            0.0,
            "Default",
            0.0,
            0.0,
            0.0,
            0.0,
            0,
            0,
        ),
    )
    state(a, "after duplicate")
    tryp("ActivateSheet('Sheet1')", lambda: d.ActivateSheet("Sheet1"))
    tryp("ActivateSheet('Nope')", lambda: d.ActivateSheet("Nope"))
    state(a, "after activate")
    p("read_sheet", ds.read_sheet(a)["sheet"])
    return got


async def case_delete(a):
    path = await drawing(a)
    d = dv._drawing(a)
    flag(a, d, "NewSheet4", "ActivateSheet")
    a4 = ds.PAPER_SIZES["a4"]
    d.NewSheet4(
        "Parts",
        a4,
        a4,
        1.0,
        1.0,
        False,
        "",
        0.0,
        0.0,
        "Default",
        0.0,
        0.0,
        0.0,
        0.0,
        0,
        0,
    )
    r = await a.create_drawing_view(
        {"model_path": path, "orientation": "top", "position_x": 100, "position_y": 100}
    )
    p("view on Parts", r.is_success, r.data and r.data.get("name"))
    state(a, "two sheets")
    m = dv._model(a)
    tryp("ActivateSheet('Sheet1')", lambda: d.ActivateSheet("Sheet1"))
    m.ClearSelection2(True)
    tryp(
        "select Parts SHEET",
        lambda: m.Extension.SelectByID2(
            "Parts", "SHEET", 0, 0, 0, False, 0, dv._null(), 0
        ),
    )
    tryp("EditDelete", lambda: m.EditDelete())
    state(a, "after EditDelete Parts")
    m.ClearSelection2(True)
    tryp(
        "select Parts SHEET",
        lambda: m.Extension.SelectByID2(
            "Parts", "SHEET", 0, 0, 0, False, 0, dv._null(), 0
        ),
    )
    flag(a, m.Extension, "DeleteSelection2")
    tryp("DeleteSelection2(0)", lambda: m.Extension.DeleteSelection2(0))
    state(a, "after DeleteSelection2 Parts")
    m.ClearSelection2(True)
    tryp(
        "select Sheet1 SHEET",
        lambda: m.Extension.SelectByID2(
            "Sheet1", "SHEET", 0, 0, 0, False, 0, dv._null(), 0
        ),
    )
    tryp("DeleteSelection2(0) last", lambda: m.Extension.DeleteSelection2(0))
    state(a, "after delete last")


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
    try:
        await globals()[f"case_{case}"](a)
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
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(f"usage: probe_sheets.py {{{'|'.join(CASES)}}}")
    asyncio.run(main(sys.argv[1]))
