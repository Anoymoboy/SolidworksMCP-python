"""Probe: trim via GetPreTrimmedBodies pieces."""
from __future__ import annotations
import asyncio, itertools
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag
from probe_basic import sheets
from probe_select_kinds import selinfo
from probe_knit_fill import sdata
from probe_trim_extend import crossing, body_named

async def main():
    a = PyWin32Adapter({}); await a.connect()
    app = a.swApp
    for tool_mark, target_mark, piece_mark in itertools.product((1, 0), (None, 2, 0), (2, 0, 1, 4)):
        m = await crossing(a)
        fm = _flag(m.FeatureManager, "PreTrimSurface", "PostTrimSurface", "GetPreTrimmedBodies")
        tool = body_named(m, "Surface-Extrude1"); target = body_named(m, "Surface-Plane1")
        _flag(tool, "Select2").Select2(False, sdata(m, tool_mark))
        if target_mark is not None:
            _flag(target, "Select2").Select2(True, sdata(m, target_mark))
        pre = fm.PreTrimSurface(False, False, False, False)
        pieces = as_list(fm.GetPreTrimmedBodies(target)) if pre else []
        boxes = []
        for p in pieces:
            p = _flag(p, "GetBodyBox", "Select2")
            boxes.append([round(v * 1000) for v in p.GetBodyBox()])
        keep = None
        for p, bx in zip(pieces, boxes):
            if bx[0] >= -1:  # x >= 0 piece
                keep = p
        sel_ok = keep.Select2(True, sdata(m, piece_mark)) if keep is not None else None
        feat = fm.PostTrimSurface(True) if pre else None
        print(f"tool={tool_mark} target={target_mark} piece={piece_mark} pre={pre} pieces={boxes} sel={sel_ok} feat={feat is not None}", sheets(m))
        app.CloseAllDocuments(True)
        if feat is not None:
            break

if __name__ == "__main__":
    asyncio.run(main())
