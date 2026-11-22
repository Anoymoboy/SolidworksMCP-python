"""Smoke the new adapter reads on the benchmark part (left open by the Q1-Q4 run)."""
import asyncio
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.weldments import _flag

async def main():
    a = PyWin32Adapter({}); await a.connect()
    app = _flag(a.swApp, "ActivateDoc3")
    import pythoncom, win32com.client as w
    err = w.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)
    a.currentModel = app.ActivateDoc3("Imported_surface_and_sketch_picture.SLDPRT", False, 0, err)
    r = await a.list_edges(samples=3, limit=5)
    print("edges", r.is_success, r.error, r.data and {k: r.data[k] for k in ("edge_count", "returned")})
    for e in (r.data or {}).get("edges", [])[:5]:
        print("  ", e["body"], e["curve"], e["start_mm"], e["mid_mm"], e["end_mm"], e["length_mm"], e["open"])
    r = await a.trace_sketch_picture("123", side="bottom", pixel_box=[105, 0, 1090, 420], max_points=5)
    print("trace", r.is_success, r.error)
    if r.data:
        print("  ", {k: r.data[k] for k in ("pixels", "size_mm", "mm_per_pixel", "count")})
        for p in r.data["points_mm"]: print("   ", p)
    r = await a.list_faces(limit=3)
    print("faces", r.is_success, r.error, [(f["body"], f["body_kind"], f["area_mm2"]) for f in (r.data or {}).get("faces", [])])
asyncio.run(main())
