"""Probe (weldment-full-benchmark-gaps D4): why get_cut_list_properties and
manage_cut_list disagree on the benchmark's E part.

1. Open E_Q21.SLDPRT (automatic cut list on, 9 folders) and call both tools.
2. Show what ``_get_attr_or_call(model, "FirstFeature")`` returns.
3. Open E.SLDPRT (automatic off, no folders) and call both tools.

    $env:PYTHONPATH = "src"
    .venv\\Scripts\\python.exe spikes\\weldments\\probe_benchmark_cut_list.py
"""

from __future__ import annotations

import asyncio

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter

BENCHMARK = r"C:\Users\user\Documents\SolidWorks\weldment benchmark"


async def both(adapter: PyWin32Adapter, path: str) -> None:
    opened = await adapter.open_model(path)
    print("OPEN", path, opened.status)
    model = adapter.currentModel
    first = adapter._attempt(
        lambda: adapter._get_attr_or_call(model, "FirstFeature"), default="<raised>"
    )
    print("  FirstFeature via _get_attr_or_call:", type(first).__name__, first)
    props = await adapter.get_cut_list_properties()
    print("  get_cut_list_properties:", props.status, props.error,
          len((props.data or {}).get("cut_lists", [])))
    managed = await adapter.manage_cut_list()
    print("  manage_cut_list:", managed.status, managed.error,
          len((managed.data or {}).get("folders", [])))
    await adapter.close_model(False)


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    await both(adapter, rf"{BENCHMARK}\E_Q21.SLDPRT")
    await both(adapter, rf"{BENCHMARK}\E.SLDPRT")


asyncio.run(main())
