r"""Read each force's components in the named studies (in-process, read-only).

    .venv\Scripts\python.exe -I -u spikes\simulation\probe_beam_forces.py "Static 1" "Spike Frame D"
"""

import asyncio
import sys

sys.path.insert(0, "src")

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter  # noqa: E402
from solidworks_mcp.adapters.solidworks import simulation as S  # noqa: E402


def probe(sess):
    import pythoncom
    from win32com.client import VARIANT

    for name in sys.argv[1:]:
        st = sess.study(name)
        lbc = sess.flag(st.LoadsAndRestraintsManager, "GetLoadsAndRestraints")
        print("==", name, flush=True)
        for i in range(int(lbc.Count)):
            it = lbc.GetLoadsAndRestraints(i, S._out_int())
            nm = sess._try(lambda it=it: it.Name)
            if not str(nm).startswith("Force"):
                continue
            sess.flag(it, "GetForceComponentValues2")
            bs = [VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0) for _ in range(3)]
            ds = [S._out_double() for _ in range(3)]
            r = sess._try(lambda it=it: it.GetForceComponentValues2(*bs, *ds), "X")
            print(" ", nm, "unit", sess._try(lambda it=it: it.Unit), "comps", [b.value for b in bs], [round(d.value, 4) for d in ds], r, flush=True)
    return "ok"


async def main():
    ad = PyWin32Adapter({})
    await ad.connect()
    from solidworks_mcp.adapters.sw_type_info import flag_doc

    ad.currentModel = ad.swApp.ActiveDoc
    flag_doc(ad.currentModel, 1)
    try:
        r = ad._sim("probe", probe)
        print(r.status, r.error)
    finally:
        await ad.disconnect()


asyncio.run(main())
