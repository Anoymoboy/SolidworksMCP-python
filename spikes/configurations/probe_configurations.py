r"""Probe: configurations and equations (add-configurations-equations, task 1.1).

One case per process, in process through the adapter:

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\configurations\probe_configurations.py <case>

A 60 x 40 mm rectangle on the Front Plane extruded 10 mm (volume 24 000 mm3;
the depth is ``D1@Boss-Extrude1``) is built with the adapter's own tools; the
new calls are made raw and printed as SOLIDWORKS returns them. Parts are
closed without saving.

- ``configs``: ``AddConfiguration2`` (copy, activation, option 128), the list
  and the active name after each step; copying a configuration that is not
  active; ``DeleteConfiguration2`` on the active one, another, and the last.
- ``dims``: ``SetSystemValue3`` on the depth with 1 (this), 2 (all) and 3
  (named), its return codes; ``GetSystemValue3(3, [name])``; the volume in
  each configuration.
- ``equations``: ``GetEquationMgr``; a global variable ``"Depth" = 25`` and
  ``"D1@Boss-Extrude1" = "Depth"`` (hand: 60 000 mm3); ``Value`` units;
  ``SetEquationAndConfigurationOption`` to 30 (72 000); a bad equation; the
  driver deleted.
"""

from __future__ import annotations

import asyncio
import glob
import os
import sys

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info

CASES = ("configs", "dims", "all", "equations", "eqforms", "eqedit", "eqbad")
DEPTH = "D1@Boss-Extrude1"


def p(*a):
    print(*a, flush=True)


def template(kind="Part.PRTDOT"):
    found = sorted(glob.glob(rf"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\{kind}"))
    return found[-1] if found else None


def tryp(label, fn):
    try:
        got = fn()
        p(label, got)
        return got
    except Exception as exc:  # noqa: BLE001 - a probe reports every failure
        p(label, "raised", repr(exc)[:300])
        return None


def names_variant(names):
    import pythoncom
    from win32com.client import VARIANT

    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BSTR, list(names))


def model(a):
    m = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
    flag(a, m, "GetConfigurationNames", "ShowConfiguration2", "DeleteConfiguration2", "EditRebuild3", "ForceRebuild3", "Parameter", "GetEquationMgr")
    return m


def configs(a):
    m = model(a)
    names = a._attempt(lambda: list(m.GetConfigurationNames() or []), default=None)
    mgr = _sw_type_info.flagged(m.ConfigurationManager, "IConfigurationManager")
    active = a._attempt(lambda: mgr.ActiveConfiguration.Name)
    return names, active


async def volume(a):
    r = await a.get_body_mass_properties()
    return round(sum(b.get("volume_mm3") or 0 for b in (r.data or {}).get("bodies", [])), 3)


async def state(a, label):
    names, active = configs(a)
    p(f"[{label}] configs {names} active {active!r} volume {await volume(a)}")


async def block(a):
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(0, 0, 60, 40)).is_success
    assert (await a.exit_sketch()).is_success
    r = await a.create_extrusion(ExtrusionParameters(depth=10))
    assert r.is_success, r.error


def add(a, name, options=0):
    m = model(a)
    mgr = _sw_type_info.flagged(m.ConfigurationManager, "IConfigurationManager")
    flag(a, mgr, "AddConfiguration2")
    got = tryp(f"  AddConfiguration2({name!r}, options {options})", lambda: mgr.AddConfiguration2(name, "", "", options, "", "", True))
    return got


async def case_configs(a):
    await block(a)
    m = model(a)
    await state(a, "start")
    add(a, "Long")
    await state(a, "after Long")
    add(a, "Quiet", 128)
    await state(a, "after Quiet (DontActivate)")
    p("  ShowConfiguration2(Default)", tryp("    show", lambda: m.ShowConfiguration2("Default")))
    await state(a, "Default shown")
    p("  ShowConfiguration2(Nope)", tryp("    show", lambda: m.ShowConfiguration2("Nope")))
    p("  DeleteConfiguration2(Default) while active", tryp("    delete", lambda: m.DeleteConfiguration2("Default")))
    await state(a, "after deleting the active")
    p("  DeleteConfiguration2(Quiet)", tryp("    delete", lambda: m.DeleteConfiguration2("Quiet")))
    await state(a, "after deleting Quiet")
    p("  DeleteConfiguration2(Nope)", tryp("    delete", lambda: m.DeleteConfiguration2("Nope")))
    tryp("  ShowConfiguration2(Long)", lambda: m.ShowConfiguration2("Long"))
    p("  DeleteConfiguration2(Default)", tryp("    delete", lambda: m.DeleteConfiguration2("Default")))
    await state(a, "only Long left")
    p("  DeleteConfiguration2(Long) the last", tryp("    delete", lambda: m.DeleteConfiguration2("Long")))
    await state(a, "end")


def dim(a):
    d = _sw_type_info.flagged(model(a).Parameter(DEPTH), "IDimension")
    flag(a, d, "SetSystemValue3", "GetSystemValue3")
    return d


async def case_dims(a):
    await block(a)
    m = model(a)
    add(a, "Long")
    await state(a, "Long active")
    empty = names_variant([])
    d = dim(a)
    tryp("  SetSystemValue3(0.020, 1 this, [])", lambda: d.SetSystemValue3(0.020, 1, empty))
    tryp("  EditRebuild3", lambda: m.EditRebuild3())
    await state(a, "Long at 20")
    for name in ("Default", "Long"):
        tryp(f"  GetSystemValue3(3, [{name}])", lambda n=name: dim(a).GetSystemValue3(3, names_variant([n])))
    tryp("  ShowConfiguration2(Default)", lambda: m.ShowConfiguration2("Default"))
    await state(a, "Default shown")
    tryp("  SystemValue in Default", lambda: dim(a).SystemValue)
    tryp("  SetSystemValue3(0.015, 2 all, [])", lambda: dim(a).SetSystemValue3(0.015, 2, empty))
    tryp("  EditRebuild3", lambda: m.EditRebuild3())
    for name in ("Default", "Long"):
        tryp(f"  GetSystemValue3(3, [{name}])", lambda n=name: dim(a).GetSystemValue3(3, names_variant([n])))
    tryp("  SetSystemValue3(0.030, 3, [Long]) from Default", lambda: dim(a).SetSystemValue3(0.030, 3, names_variant(["Long"])))
    tryp("  EditRebuild3", lambda: m.EditRebuild3())
    for name in ("Default", "Long"):
        tryp(f"  GetSystemValue3(3, [{name}])", lambda n=name: dim(a).GetSystemValue3(3, names_variant([n])))
    await state(a, "Default after Long set to 30")
    tryp("  SetSystemValue3(0.030, 3, [Nope])", lambda: dim(a).SetSystemValue3(0.030, 3, names_variant(["Nope"])))
    tryp("  GetSystemValue3(3, [Nope])", lambda: dim(a).GetSystemValue3(3, names_variant(["Nope"])))
    tryp("  ShowConfiguration2(Long)", lambda: m.ShowConfiguration2("Long"))
    await state(a, "Long shown")
    p("HAND: 10 -> 24000, 15 -> 36000, 20 -> 48000, 30 -> 72000")


async def case_all(a):
    """Does scope 2 (all) reach an inactive configuration, and when can it be read?"""
    await block(a)
    m = model(a)
    add(a, "Long")
    tryp("  ShowConfiguration2(Default)", lambda: m.ShowConfiguration2("Default"))
    empty = names_variant([])
    tryp("  SetSystemValue3(0.015, 2 all, [])", lambda: dim(a).SetSystemValue3(0.015, 2, empty))
    tryp("  GetSystemValue3(3, [Long]) before rebuild", lambda: dim(a).GetSystemValue3(3, names_variant(["Long"])))
    tryp("  EditRebuild3", lambda: m.EditRebuild3())
    tryp("  GetSystemValue3(3, [Long]) after rebuild", lambda: dim(a).GetSystemValue3(3, names_variant(["Long"])))
    tryp("  GetSystemValue3(2, []) all", lambda: dim(a).GetSystemValue3(2, empty))
    tryp("  GetSystemValue3(3, [Default, Long])", lambda: dim(a).GetSystemValue3(3, names_variant(["Default", "Long"])))
    tryp("  ShowConfiguration2(Long)", lambda: m.ShowConfiguration2("Long"))
    tryp("  SystemValue in Long", lambda: dim(a).SystemValue)
    await state(a, "Long shown, HAND 36000")
    tryp("  GetSystemValue3(3, [Default]) from Long", lambda: dim(a).GetSystemValue3(3, names_variant(["Default"])))
    tryp("  GetSystemValue3(3, [Long]) active", lambda: dim(a).GetSystemValue3(3, names_variant(["Long"])))


def eq_mgr(a):
    eq = _sw_type_info.flagged(model(a).GetEquationMgr(), "IEquationMgr")
    flag(a, eq, "Add2", "Add3", "Delete", "EvaluateAll", "GetCount", "SetEquationAndConfigurationOption", "Equation", "Value", "GlobalVariable")
    return eq


async def case_eqforms(a):
    """Which Add2/Add3 argument forms add an entry (all Add3(-1, .., 2, []) returned -1)."""
    import pythoncom
    from win32com.client import VARIANT

    await block(a)
    tryp("  GetCount property", lambda: eq_mgr(a).GetCount)
    forms = [
        ("Add2(-1, A=1, True)", lambda eq: eq.Add2(-1, '"A" = 1', True)),
        ("Add2(0, B=2, True)", lambda eq: eq.Add2(0, '"B" = 2', True)),
        ("Add3(count, C=3, True, 1, [])", lambda eq: eq.Add3(eq.GetCount(), '"C" = 3', True, 1, names_variant([]))),
        ("Add3(count, D=4, True, 2, [])", lambda eq: eq.Add3(eq.GetCount(), '"D" = 4', True, 2, names_variant([]))),
        ("Add3(count, E=5, True, 2, null)", lambda eq: eq.Add3(eq.GetCount(), '"E" = 5', True, 2, VARIANT(pythoncom.VT_DISPATCH, None))),
        ("Add3(count, F=6, True, 3, [Default])", lambda eq: eq.Add3(eq.GetCount(), '"F" = 6', True, 3, names_variant(["Default"]))),
        ("Add3(-1, G=7, True, 1, [Default])", lambda eq: eq.Add3(-1, '"G" = 7', True, 1, names_variant(["Default"]))),
    ]
    for label, call in forms:
        eq = eq_mgr(a)
        tryp(f"  {label}", lambda c=call, e=eq: c(e))
        tryp("    Status", lambda e=eq: e.Status)
        p("    list", equations(a, eq_mgr(a)))
    eq = eq_mgr(a)
    tryp('  Add2(count, "D1@Boss-Extrude1" = "A" * 25, True)', lambda: eq.Add2(eq.GetCount(), '"D1@Boss-Extrude1" = "A" * 25', True))
    tryp("    Status", lambda: eq.Status)
    tryp("  EvaluateAll", lambda: eq.EvaluateAll())
    tryp("  EditRebuild3", lambda: model(a).EditRebuild3())
    p("  list", equations(a, eq_mgr(a)), "volume", await volume(a), "HAND 60000")


async def case_eqedit(a):
    """Edit, bad text, Delete, and other ConfigNames forms for Add3."""
    import pythoncom
    from win32com.client import VARIANT

    await block(a)
    eq = eq_mgr(a)
    tryp("  Add2(-1, Depth = 25)", lambda: eq.Add2(-1, '"Depth" = 25', True))
    tryp('  Add2(-1, D1 = "Depth")', lambda: eq.Add2(-1, '"D1@Boss-Extrude1" = "Depth"', True))
    tryp("  EditRebuild3", lambda: model(a).EditRebuild3())
    p("  list", equations(a, eq_mgr(a)), "volume", await volume(a), "HAND 60000")
    # Edit: the indexed property put, then SetEquationAndConfigurationOption forms.
    dispid = a._attempt(lambda: eq._oleobj_.GetIDsOfNames("Equation"), default=None)
    p("  Equation dispid", dispid)
    tryp("  put Equation(0) = Depth = 30", lambda: eq._oleobj_.Invoke(dispid, 0, pythoncom.DISPATCH_PROPERTYPUT, 0, 0, '"Depth" = 30'))
    tryp("  EditRebuild3", lambda: model(a).EditRebuild3())
    p("  list", equations(a, eq_mgr(a)), "volume", await volume(a), "HAND 72000")
    variants = [
        ("None", lambda: None),
        ("plain list", lambda: ["Default"]),
        ("VT_ARRAY|VT_VARIANT", lambda: VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_VARIANT, ["Default"])),
        ("VT_ARRAY|VT_BSTR", lambda: names_variant(["Default"])),
        ("VT_EMPTY", lambda: VARIANT(pythoncom.VT_EMPTY, None)),
    ]
    for label, names in variants:
        eq = eq_mgr(a)
        tryp(f"  SetEquationAndConfigurationOption(0, Depth = 35, 1, {label})", lambda n=names, e=eq: e.SetEquationAndConfigurationOption(0, '"Depth" = 35', 1, n()))
        eq = eq_mgr(a)
        tryp(f"  Add3(-1, X = 1, True, 1, {label})", lambda n=names, e=eq: e.Add3(-1, '"X" = 1', True, 1, n()))
    tryp("  EditRebuild3", lambda: model(a).EditRebuild3())
    p("  list", equations(a, eq_mgr(a)), "volume", await volume(a))
    # Bad equations through Add2.
    for text in ('"D9@Nothing" = 5', '"Bad" = = 5', '"Loop1" = "Loop2"'):
        eq = eq_mgr(a)
        tryp(f"  Add2(-1, {text})", lambda t=text, e=eq: e.Add2(-1, t, True))
        tryp("    Status", lambda e=eq: e.Status)
        p("    list", equations(a, eq_mgr(a)))
    # Delete the driver.
    count, rows = equations(a, eq_mgr(a))
    driver = next((i for i, text, _v, _g in rows if text and "Boss-Extrude1" in text), None)
    tryp(f"  Delete({driver})", lambda: eq_mgr(a).Delete(driver))
    tryp("  EditRebuild3", lambda: model(a).EditRebuild3())
    p("  list after deleting the driver", equations(a, eq_mgr(a)), "volume", await volume(a))
    tryp("  depth now", lambda: dim(a).SystemValue)
    tryp("  Delete(99)", lambda: eq_mgr(a).Delete(99))


async def case_eqbad(a):
    """What a bad text put into Equation(i) does."""
    import pythoncom

    await block(a)
    eq = eq_mgr(a)
    eq.Add2(-1, '"Depth" = 25', True)
    eq.Add2(-1, '"D1@Boss-Extrude1" = "Depth"', True)
    model(a).EditRebuild3()
    dispid = eq._oleobj_.GetIDsOfNames("Equation")
    for i, text in ((0, '"Depth" = = 5'), (1, '"D1@Boss-Extrude1" = "Nothing"'), (0, '"Depth" = "Depth"')):
        eq = eq_mgr(a)
        tryp(f"  put Equation({i}) = {text}", lambda i=i, t=text, e=eq: e._oleobj_.Invoke(dispid, 0, pythoncom.DISPATCH_PROPERTYPUT, 0, i, t))
        tryp("    Status", lambda e=eq: e.Status)
        tryp("    EditRebuild3", lambda: model(a).EditRebuild3())
        p("    list", equations(a, eq_mgr(a)), "volume", await volume(a))


def equations(a, eq):
    count = a._attempt(lambda: int(eq.GetCount()), default=None)
    rows = []
    for i in range(count or 0):
        rows.append((i, a._attempt(lambda i=i: eq.Equation(i)), a._attempt(lambda i=i: eq.Value(i)), a._attempt(lambda i=i: eq.GlobalVariable(i))))
    return count, rows


async def case_equations(a):
    await block(a)
    m = model(a)
    eq = tryp("GetEquationMgr", lambda: m.GetEquationMgr())
    if eq is None:
        return
    eq = _sw_type_info.flagged(eq, "IEquationMgr")
    flag(a, eq, "Add3", "Delete", "EvaluateAll", "GetCount", "SetEquationAndConfigurationOption", "Equation", "Value", "GlobalVariable")
    empty = names_variant([])
    p("start", equations(a, eq))
    tryp('  Add3(-1, "Depth" = 25, True, 2, [])', lambda: eq.Add3(-1, '"Depth" = 25', True, 2, empty))
    tryp("  Status", lambda: eq.Status)
    p("  list", equations(a, eq))
    tryp('  Add3(-1, "D1@Boss-Extrude1" = "Depth", True, 2, [])', lambda: eq.Add3(-1, '"D1@Boss-Extrude1" = "Depth"', True, 2, empty))
    tryp("  Status", lambda: eq.Status)
    tryp("  EvaluateAll", lambda: eq.EvaluateAll())
    tryp("  EditRebuild3", lambda: m.EditRebuild3())
    p("  list", equations(a, eq), "volume", await volume(a), "HAND 60000")
    tryp('  SetEquationAndConfigurationOption(0, "Depth" = 30, 2, [])', lambda: eq.SetEquationAndConfigurationOption(0, '"Depth" = 30', 2, empty))
    tryp("  EvaluateAll", lambda: eq.EvaluateAll())
    tryp("  EditRebuild3", lambda: m.EditRebuild3())
    p("  list", equations(a, eq), "volume", await volume(a), "HAND 72000")
    tryp('  Add3(-1, "D9@Nothing" = 5, True, 2, [])', lambda: eq.Add3(-1, '"D9@Nothing" = 5', True, 2, empty))
    tryp("  Status", lambda: eq.Status)
    p("  list after the bad one", equations(a, eq))
    tryp('  Add3(-1, "Bad" = = 5, True, 2, [])', lambda: eq.Add3(-1, '"Bad" = = 5', True, 2, empty))
    tryp("  Status", lambda: eq.Status)
    p("  list after the syntax error", equations(a, eq))
    count, rows = equations(a, eq)
    driver = next((i for i, text, _v, _g in rows if text and "Boss-Extrude1" in text), None)
    tryp(f"  Delete({driver})", lambda: eq.Delete(driver))
    tryp("  EditRebuild3", lambda: m.EditRebuild3())
    p("  list after deleting the driver", equations(a, eq), "volume", await volume(a))
    tryp("  depth now", lambda: dim(a).SystemValue)


async def main(case):
    a = PyWin32Adapter({})
    await a.connect()
    try:
        assert (await a.create_part(template=template())).is_success
        title = a._attempt(lambda: a._get_attr_or_call(a.currentModel, "GetTitle"))
        try:
            await globals()[f"case_{case}"](a)
        finally:
            p("close", title, a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))
    finally:
        await a.disconnect()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(f"usage: probe_configurations.py {{{'|'.join(CASES)}}}")
    sys.path.insert(0, os.path.dirname(__file__))
    asyncio.run(main(sys.argv[1]))
