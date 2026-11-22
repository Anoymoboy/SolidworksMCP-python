"""Read-only: Sketch123's picture: pixel size, origin, size, pixel->sketch mapping; save the pixels as PNG."""
from __future__ import annotations
import asyncio, sys
import pythoncom
from win32com.client import VARIANT
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import as_list
from solidworks_mcp.adapters.solidworks.weldments import _flag

OUT = sys.argv[1]

def bref(vt):
    return VARIANT(pythoncom.VT_BYREF | vt, 0)

async def main():
    a = PyWin32Adapter({}); await a.connect()
    m = _flag(a.swApp, "ActiveDoc").ActiveDoc()
    f = _flag(m, "FeatureByName").FeatureByName("123")
    sk = _flag(f.GetSpecificFeature2() if False else _flag(f, "GetSpecificFeature2").GetSpecificFeature2(), "GetSketchPictures")
    pic = as_list(sk.GetSketchPictures())[0]
    pic = _flag(pic, "GetOrigin", "GetSize", "GetPixelmapSize", "GetPixelmap", "GetPointOnSketchFromPixel")
    x, y = bref(pythoncom.VT_R8), bref(pythoncom.VT_R8)
    pic.GetOrigin(x, y); print("origin m", x.value, y.value)
    w, h = bref(pythoncom.VT_R8), bref(pythoncom.VT_R8)
    pic.GetSize(w, h); print("size m", w.value, h.value)
    pw, ph = bref(pythoncom.VT_I4), bref(pythoncom.VT_I4)
    pic.GetPixelmapSize(pw, ph); print("pixels", pw.value, ph.value)
    print("angle", pic.Angle, "flipped", pic.Flipped)
    for px, py in ((0, 0), (pw.value - 1, 0), (0, ph.value - 1)):
        print("pix", px, py, "->", [round(v*1000, 3) for v in pic.GetPointOnSketchFromPixel(px, py).ArrayData])
    data = pic.GetPixelmap()
    print("data len", len(data), "first", list(data[:8]))
    t = sk.ModelToSketchTransform
    print("model->sketch", [round(v, 5) for v in t.ArrayData])
    import struct
    from PIL import Image
    W, H = pw.value, ph.value
    raw = bytes(int(v) & 255 for v in data)
    n = len(raw) // (W * H)
    print("bytes per pixel", n)
    mode = {4: "RGBA", 3: "RGB"}.get(n)
    Image.frombytes(mode, (W, H), bytes(raw[: W * H * n])).save(OUT)

asyncio.run(main())
