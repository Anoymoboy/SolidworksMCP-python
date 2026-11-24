"""surfacing benchmark A1001: open edges of every surface body (via the adapter's list_edges)."""
import asyncio, json
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter

async def main():
    a = PyWin32Adapter({}); await a.connect()
    from solidworks_mcp.adapters.solidworks.weldments import _flag
    a.currentModel = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    r = await a.list_edges(open_only=True, samples=7)
    for e in (r.data or {}).get("edges", []):
        print(e["body"], e["curve"], round(e["length_mm"], 3), e["start_mm"], e["end_mm"])
        print("   ", e.get("samples_mm"))
    if r.error: print(r.error)
asyncio.run(main())
