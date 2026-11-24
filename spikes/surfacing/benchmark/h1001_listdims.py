"""Why list_model_dimensions found nothing on Part-H1001: walk the features by hand."""
import asyncio, sys
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.weldments import _flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info as _ti

async def main():
    a = PyWin32Adapter({}); await a.connect()
    app = a.swApp
    m = _flag(app, "OpenDoc6", "ActivateDoc3")
    import pythoncom
    path = sys.argv[1]
    doc = app.OpenDoc6(path, 1, 1, "", pythoncom.Missing, pythoncom.Missing)
    model = _flag(app, "ActiveDoc").ActiveDoc()
    a.currentModel = model
    r = await a.list_model_dimensions()
    print("adapter:", r.status, len(r.data or []), r.error)
    f = _ti.flagged(model, "IModelDoc2").FirstFeature()
    n = 0
    while f is not None and n < 200:
        n += 1
        f = _ti.flagged(f, "IFeature")
        d = f.GetFirstDisplayDimension()
        if d is not None:
            print("  dims on", f.Name)
        f = f.GetNextFeature()
    print("walked", n)
asyncio.run(main())
