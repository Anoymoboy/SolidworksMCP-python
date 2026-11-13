"""Smoke: add_unfold / add_fold on the L channel, a cut between, a curved-edge flange.

Closes only the documents it opened.

    $env:PYTHONPATH = "src;spikes\\sheet_metal"
    .venv\\Scripts\\python.exe spikes\\sheet_metal\\smoke_phase3.py
"""

from __future__ import annotations

import asyncio

from fastmcp import FastMCP
from probe_unfold_fold import box, l_channel

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.tools.sheet_metal import register_sheet_metal_tools


def show(r):
    return r.data if r.is_success else r.error


async def main() -> None:
    a = PyWin32Adapter({})
    await a.connect()
    before = {d["title"] for d in (await a.list_open_documents()).data}
    mcp = FastMCP("p")
    await register_sheet_metal_tools(mcp, a, {})
    tools = {t.name: t.fn for t in await mcp.list_tools()}
    try:
        await l_channel(a, tools)
        print("UNFOLD bad bend point", show(await a.add_unfold([50, 2, 30], [[50, 2, 30]])))
        print("UNFOLD", show(await a.add_unfold([50, 2, 30], [[98.8284, 1.1716, 30]])))
        sk = await a.create_sketch("Top")
        await a.add_rectangle(95, -40, 120, -20)
        await a.exit_sketch()
        cut = await a.create_cut_extrude(
            ExtrusionParameters(depth=50, end_condition="ThroughAll", both_directions=True, sketch_name=sk.data)
        )
        print("CUT", cut.is_success, cut.error, box(a))
        print("FOLD", show(await a.add_fold([50, 2, 30])))
        print("FOLD again (nothing unfolded)", show(await a.add_fold([50, 2, 30], ["Nope"])))
    finally:
        for doc in (await a.list_open_documents()).data:
            if doc["title"] not in before:
                a.swApp.CloseDoc(doc["title"])


if __name__ == "__main__":
    asyncio.run(main())
