r"""Probe: remove a part's material.

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\materials\probe_remove_material.py

A 40 x 30 x 20 mm block in Plain Carbon Steel (187.2 g). Ways to take the
material off, each read back (name and mass): SetMaterialPropertyName2 with
an empty name and library, and with "" library only.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.documentation import _read_material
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
    found = sorted(
        glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT")
    )
    return found[-1] if found else None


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
        flag(a, m, "GetTitle", "ForceRebuild3")
        title = m.GetTitle()
        part = _sw_type_info.flagged(a.currentModel, "IPartDoc")
        flag(a, part, "SetMaterialPropertyName2", "GetMaterialPropertyName2")

        async def state(label):
            mass = await a.get_mass_properties()
            p(
                label,
                _read_material(part, None),
                round(mass.data.mass, 6) if mass.is_success else mass.error,
            )

        for attempt in (
            ("", ""),
            ("SOLIDWORKS Materials", ""),
            ("", "Plain Carbon Steel"),
        ):
            r = await a.set_material("Plain Carbon Steel")
            await state(f"set steel {r.is_success}")
            tryp(
                f"SetMaterialPropertyName2('', {attempt!r})",
                lambda: part.SetMaterialPropertyName2("", attempt[0], attempt[1]),
            )
            m.ForceRebuild3(True)
            await state("  after")
        r = await a.set_material("Plain Carbon Steel")
        cfg = m.ConfigurationManager.ActiveConfiguration.Name
        tryp(f"cfg {cfg} ''", lambda: part.SetMaterialPropertyName2(cfg, "", ""))
        await state("  after cfg")
    finally:
        if title:
            p("close", a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
