r"""Probe: override a part's mass and centre of mass.

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\mass\probe_mass_override.py

A 40 x 30 x 20 mm block (24 000 mm3). IMassProperty2.GetOverrideOptions,
set mass 1.234 kg and centre of mass (10, 20, 30) mm, SetOverrideOptions
for this configuration, then a fresh CreateMassProperty2 reads back. Then
the overrides are cleared again.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info


def p(*a):
    print(*a, flush=True)


def tryp(label, fn):
    try:
        got = fn()
        p(label, got)
        return got
    except Exception as exc:  # noqa: BLE001
        p(label, "raised", repr(exc)[:300])
        return None


def template():
    found = sorted(glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT"))
    return found[-1] if found else None


def fresh(a, ext):
    mp = _sw_type_info.flagged(ext.CreateMassProperty2(), "IMassProperty2")
    flag(a, mp, "GetOverrideOptions", "SetOverrideOptions", "Recalculate")
    return mp


def summary(mp):
    return {
        "mass": round(mp.Mass, 6),
        "volume_mm3": round(mp.Volume * 1e9, 3),
        "com_mm": [round(c * 1000, 3) for c in mp.CenterOfMass],
    }


async def main():
    a = PyWin32Adapter({})
    await a.connect()
    title = None
    try:
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(0, 0, 40, 30)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=20))).is_success
        m = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, m, "GetTitle", "ForceRebuild3", "GetActiveConfiguration")
        title = m.GetTitle()
        ext = m.Extension
        flag(a, ext, "CreateMassProperty2")
        mp = fresh(a, ext)
        p("before", summary(mp))
        opts = tryp("GetOverrideOptions", lambda: mp.GetOverrideOptions())
        if opts is None:
            return
        opts = _sw_type_info.flagged(opts, "IMassPropertyOverrideOptions")
        flag(a, opts, "SetOverrideMassValue", "GetOverrideMassValue",
             "SetOverrideCenterOfMassValue", "GetOverrideCenterOfMassValue")
        tryp("OverrideMass (before)", lambda: opts.OverrideMass)
        tryp("OverrideMass = True", lambda: setattr(opts, "OverrideMass", True))
        tryp("SetOverrideMassValue", lambda: opts.SetOverrideMassValue(1.234))
        tryp("OverrideCenterOfMass = True", lambda: setattr(opts, "OverrideCenterOfMass", True))
        import pythoncom
        import win32com.client as w
        arr = w.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [0.01, 0.02, 0.03])
        tryp("SetOverrideCenterOfMassValue(arr, '')", lambda: opts.SetOverrideCenterOfMassValue(arr, ""))
        tryp("GetOverrideCenterOfMassValue", lambda: opts.GetOverrideCenterOfMassValue())
        for cfg_opt in (1, 2):
            tryp(f"SetOverrideOptions(opts, {cfg_opt}, None)", lambda: mp.SetOverrideOptions(opts, cfg_opt, None))
            tryp("  same object", lambda: summary(mp))
            tryp("  fresh", lambda: summary(fresh(a, ext)))
            tryp("  fresh override mass", lambda: fresh(a, ext).GetOverrideOptions().OverrideMass)
        r = await a.get_mass_properties()
        p("get_mass_properties", r.is_success, str(r.data)[:300])
        m.ForceRebuild3(True)
        tryp("after rebuild", lambda: summary(fresh(a, ext)))
        # clear
        mp2 = fresh(a, ext)
        o2 = _sw_type_info.flagged(mp2.GetOverrideOptions(), "IMassPropertyOverrideOptions")
        tryp("clear mass", lambda: setattr(o2, "OverrideMass", False))
        tryp("clear com", lambda: setattr(o2, "OverrideCenterOfMass", False))
        tryp("o2.OverrideMass now", lambda: o2.OverrideMass)
        for c in (1, 2):
            tryp(f"SetOverrideOptions clear {c}", lambda: mp2.SetOverrideOptions(o2, c, None))
            tryp("  after clear", lambda: summary(fresh(a, ext)))
        mp3 = fresh(a, ext)
        o3 = _sw_type_info.flagged(mp3.GetOverrideOptions(), "IMassPropertyOverrideOptions")
        flag(a, o3, "SetOverrideMassValue")
        o3.OverrideCenterOfMass = False
        o3.OverrideMass = True
        tryp("mass 0.5", lambda: o3.SetOverrideMassValue(0.5))
        tryp("set 0.5", lambda: mp3.SetOverrideOptions(o3, 1, None))
        tryp("  after 0.5", lambda: summary(fresh(a, ext)))
        def opts_of(mp):
            o = _sw_type_info.flagged(mp.GetOverrideOptions(), "IMassPropertyOverrideOptions")
            flag(a, o, "SetOverrideMassValue", "GetOverrideMassValue")
            return o
        def state():
            mp = fresh(a, ext)
            o = opts_of(mp)
            return summary(mp), o.OverrideMass, o.OverrideCenterOfMass
        m.ForceRebuild3(True)
        tryp("start", state)
        # D: mass value 0 then off
        mp = fresh(a, ext); o = opts_of(mp)
        tryp("D SetOverrideMassValue(0)", lambda: o.SetOverrideMassValue(0.0))
        o.OverrideMass = False
        tryp("D flag after put", lambda: o.OverrideMass)
        tryp("D set", lambda: mp.SetOverrideOptions(o, 1, None))
        m.ForceRebuild3(True)
        tryp("D after", state)
        # E: Invoke put explicitly
        import pythoncom
        mp = fresh(a, ext); o = opts_of(mp)
        dispid = tryp("E dispid", lambda: o._oleobj_.GetIDsOfNames("OverrideMass"))
        tryp("E invoke put", lambda: o._oleobj_.Invoke(dispid, 0, pythoncom.DISPATCH_PROPERTYPUT, 0, False))
        tryp("E flag after put", lambda: o.OverrideMass)
        tryp("E set", lambda: mp.SetOverrideOptions(o, 1, None))
        m.ForceRebuild3(True)
        tryp("E after", state)
    finally:
        if title:
            p("close", a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
