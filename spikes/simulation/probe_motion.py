r"""Probe: a Motion Analysis study (add-motion-study).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_motion.py <folder>

Two 40 x 30 x 20 mm steel blocks in an assembly: the first fixed (inserted
first), the second free. The motion study manager
(``IModelDocExtension.GetMotionStudyManager``) and its first study are read;
the study set to Motion Analysis (``StudyType`` 4) - the Motion add-in
(``cmotionsw.dll``) loaded if that is refused - gravity added
(``CreateDefinition(74)`` then ``CreateFeature``), 0.5 s calculated, and the
free block's centre of mass, velocity and the time read.

Hand: free fall from rest, y drops g t^2 / 2 = 1.2258 m and vy = -4.903 m/s
at 0.5 s.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import os
import sys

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


def invoke(obj, name, *args):
    """Call ``name`` on a dispatch with no type info, by its DISPID."""
    import pythoncom

    ole = obj._oleobj_
    dispid = ole.GetIDsOfNames(name)
    return ole.Invoke(dispid, 0, pythoncom.DISPATCH_METHOD, True, *args)


_TLBS = {}
_PATHS = {
    "motion": r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\swmotionstudy.tlb",
    "sw": r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\sldworks.tlb",
}


def _info(iface):
    import pythoncom

    for key, path in _PATHS.items():
        if key not in _TLBS:
            _TLBS[key] = pythoncom.LoadTypeLib(path)
        tl = _TLBS[key]
        for i in range(tl.GetTypeInfoCount()):
            if tl.GetDocumentation(i)[0] == iface:
                return tl.GetTypeInfo(i)
    raise LookupError(iface)


def typed(obj, iface, name, *args, kind="method"):
    """Invoke ``iface.name`` on ``obj`` by its type-library DISPID."""
    import pythoncom

    ti = _info(iface)
    dispid = ti.GetIDsOfNames(name)
    dispid = dispid[0] if isinstance(dispid, tuple) else dispid
    ole = getattr(obj, "_oleobj_", obj)
    flags = {
        "method": pythoncom.DISPATCH_METHOD,
        "get": pythoncom.DISPATCH_PROPERTYGET,
        "put": pythoncom.DISPATCH_PROPERTYPUT,
    }[kind]
    return ole.Invoke(dispid, 0, flags, kind != "put", *args)


def typed_call(obj, iface, name, *args):
    return typed(obj, iface, name, *args)


def template():
    found = sorted(glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT"))
    return found[-1] if found else None


async def main(folder):
    os.makedirs(folder, exist_ok=True)
    a = PyWin32Adapter({})
    await a.connect()
    titles = []
    try:
        path = os.path.join(folder, "motion_block.SLDPRT")
        assert (await a.create_part(template=template())).is_success
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(0, 0, 40, 30)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=20))).is_success
        assert (await a.set_material("Plain Carbon Steel")).is_success
        assert (await a.save_file(path)).is_success
        part = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, part, "GetTitle")
        titles.append(part.GetTitle())
        assert (await a.create_assembly()).is_success
        asm = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, asm, "GetTitle")
        titles.insert(0, asm.GetTitle())
        assert (await a.insert_component(path, 0.0, 0.0, 0.0)).is_success
        assert (await a.insert_component(path, 0.1, 0.0, 0.0)).is_success
        names = (await a.list_components()).data
        p("components", names)

        def motion():
            ext = asm.Extension
            flag(a, ext, "GetMotionStudyManager")
            mgr = ext.GetMotionStudyManager()
            p("manager", mgr is not None)
            mgr = _sw_type_info.flagged(mgr, "IMotionStudyManager")
            flag(a, mgr, "GetMotionStudyNames", "GetMotionStudy", "GetMotionStudyCount", "CreateMotionStudy")
            p("count", tryp("count", lambda: mgr.GetMotionStudyCount()))
            study_names = tryp("names", lambda: mgr.GetMotionStudyNames())
            study = mgr.GetMotionStudy(study_names[0]) if study_names else mgr.CreateMotionStudy()
            study = _sw_type_info.flagged(study, "IMotionStudy")
            flag(a, study, "Activate", "CreateDefinition", "CreateFeature", "Calculate", "SetDuration", "GetDuration", "GetResults", "GetSupportedStudyTypes", "GetMotionFeatures", "GetMotionFeaturesCount", "GetProperties", "SetTime", "GetTime")
            tryp("activate", lambda: study.Activate())
            p("type", tryp("type", lambda: study.StudyType))
            tryp("supported", lambda: study.GetSupportedStudyTypes(None))
            tryp("set type 4", lambda: setattr(study, "StudyType", 4))
            if tryp("type now", lambda: study.StudyType) != 4:
                exe = a.swApp.GetExecutablePath() if callable(getattr(a.swApp, "GetExecutablePath", None)) else a.swApp.GetExecutablePath
                dll = os.path.join(os.path.dirname(exe) if str(exe).lower().endswith(".exe") else str(exe), "cmotionsw.dll")
                flag(a, a.swApp, "LoadAddIn")
                tryp("load addin " + dll, lambda: a.swApp.LoadAddIn(dll))
                tryp("set type 4 again", lambda: setattr(study, "StudyType", 4))
                tryp("type now", lambda: study.StudyType)
            gravity = tryp("CreateDefinition(74)", lambda: study.CreateDefinition(74))
            if gravity is not None:
                gravity = _sw_type_info.flagged(gravity, "ISimulationGravityFeatureData")
                if os.environ.get("AXIS"):
                    tryp("  set axis", lambda: setattr(gravity, "Axis", int(os.environ["AXIS"])))
                for n in ("Axis", "Strength", "ReverseDirection", "DirectionReference"):
                    p("  gravity", n, a._attempt(lambda n=n: getattr(gravity, n)))
                feat = tryp("CreateFeature(gravity)", lambda: study.CreateFeature(gravity))
                p("  feature", a._attempt(lambda: feat.Name))
            tryp("SetDuration", lambda: study.SetDuration(float(os.environ.get("DUR", "0.5"))))
            p("duration", tryp("GetDuration", lambda: study.GetDuration()))
            props = tryp("props", lambda: study.GetProperties(4))
            if props is not None:
                props = _sw_type_info.flagged(props, "IMotionStudyProperties")
                tryp("frame rate", lambda: typed_call(props, "IMotionStudyProperties", "GetFrameRate"))
            for st in (1, 4):
                pr = a._attempt(lambda: study.GetProperties(st))
                p("props", st, pr is not None)
                if pr is None:
                    continue
                tryp("   get frame rate", lambda: typed(pr, "IMotionStudyProperties", "GetFrameRate"))
                if os.environ.get("FPS"):
                    tryp("   set frame rate", lambda: typed(pr, "IMotionStudyProperties", "SetFrameRate", float(os.environ["FPS"])))
                    tryp("   frame rate now", lambda: typed(pr, "IMotionStudyProperties", "GetFrameRate"))
                for n in ("MaxStepSize", "MinStepSize", "ErrorTolerance", "IntegratorType"):
                    tryp(f"   cosmos {n}", lambda n=n: typed(pr, "ICosmosMotionStudyProperties", n, kind="get"))
            p("calculate", tryp("Calculate", lambda: study.Calculate()))
            res = tryp("GetResults(4)", lambda: study.GetResults(4))
            if res is None:
                return
            tryp("out of date", lambda: typed_call(res, "IMotionStudyResults", "IsOutOfDate"))
            tryp("plot count", lambda: typed_call(res, "ICosmosMotionStudyResults", "GetPlotCount"))
            assembly = _sw_type_info.flagged(asm, "IAssemblyDoc")
            flag(a, assembly, "GetComponents")
            comps = [_sw_type_info.flagged(c, "IComponent2") for c in assembly.GetComponents(True)]
            free = [c for c in comps if c.Name2.endswith("-2")][0]
            import pythoncom
            from win32com.client import VARIANT

            def plot(kind, component):
                cr = "ICosmosMotionStudyResults"
                pf = typed_call(res, cr, "CreatePlotFeatureData")
                xa = typed_call(res, cr, "CreatePlotXAxisFeatureData")
                ya = typed_call(res, cr, "CreatePlotYAxisFeatureData")
                ax = "IMotionPlotAxisFeatureData"
                tryp("   x type", lambda: typed(xa, ax, "Type", 0, kind="put"))
                tryp("   y type", lambda: typed(ya, ax, "Type", kind, kind="put"))
                tryp("   y component", lambda: typed(ya, ax, "Component", component, kind="put"))
                tryp("   y entities", lambda: typed(ya, ax, "Entities", VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, [free]), kind="put"))
                p("   read y", a._attempt(lambda: typed(ya, ax, "Type", kind="get")), a._attempt(lambda: typed(ya, ax, "Component", kind="get")), a._attempt(lambda: typed(ya, ax, "Entities", kind="get")))
                feat = tryp("   InsertPlotFeature", lambda: typed_call(res, cr, "InsertPlotFeature", pf, xa, ya))
                out = tryp("   GetValues", lambda: typed_call(res, cr, "GetValues", pf, xa, ya))
                if out is not None:
                    xs = tryp("   out x", lambda: typed_call(out, "IMotionPlotFeatureOutput", "GetXAxis"))
                    ys = tryp("   out y", lambda: typed_call(out, "IMotionPlotFeatureOutput", "GetYAxis", ya))
                    return xs, ys
                return None

            if os.environ.get("PLOTS"):
                p("CM position Y", plot(2, 1))
            for t in [float(v) for v in os.environ.get("TIMES", "0,0.1,0.25,0.4,0.5").split(",")]:
                tryp(f"SetTime {t}", lambda: study.SetTime(t))
                p("   GetTime", a._attempt(lambda: study.GetTime()))
                for c in comps:
                    xf = a._attempt(lambda: c.Transform2)
                    data = a._attempt(lambda: list(xf.ArrayData)) if xf is not None else None
                    p("   ", c.Name2, None if data is None else [round(v * 1000, 4) for v in data[9:12]])
            tryp("plot count", lambda: typed_call(res, "ICosmosMotionStudyResults", "GetPlotCount"))
            cosmos = tryp("cosmos results", lambda: _sw_type_info.flagged(study.GetResults(4), "ICosmosMotionStudyResults"))
            p("features", tryp("count", lambda: study.GetMotionFeaturesCount()))

        a._handle_com_operation("motion", motion)
    finally:
        if not os.environ.get("KEEP"):
            for t in titles:
                p("close", t, a._attempt(lambda: a.swApp.CloseDoc(t), default="X"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
