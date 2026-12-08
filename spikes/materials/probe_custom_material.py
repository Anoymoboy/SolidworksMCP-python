r"""Probe: create a custom material (add-create-material).

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\materials\probe_custom_material.py <folder>

A 40 x 30 x 20 mm block (24 cm^3). Questions: does
SetMaterialPropertyName2 accept a full path to a .sldmat library that is not
in a configured folder; what GetMaterialPropertyName2 then reports as the
database; does SolidWorks re-read the file after it changes (a second
material added, a density edited). Only documents the probe opened are
closed, without saving.
"""

# ruff: noqa: B023

from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "assembly"))

from probe_explode import open_titles, p, template, tryp  # noqa: E402

from solidworks_mcp.adapters.base import ExtrusionParameters  # noqa: E402
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter  # noqa: E402
from solidworks_mcp.adapters.solidworks.documentation import (  # noqa: E402
    _read_material,
)
from solidworks_mcp.adapters.solidworks.io import _sw_type_info  # noqa: E402

HEAD = (
    '<?xml version="1.0" encoding="utf-16"?>\n'
    '<mstns:materials xmlns:mstns="http://www.solidworks.com/sldmaterials" '
    'xmlns:msdata="urn:schemas-microsoft-com:xml-msdata" '
    'xmlns:sldcolorswatch="http://www.solidworks.com/sldcolorswatch" '
    'version="2008.03">\n'
)


def material(name, dens):
    return (
        f'    <material name="{name}" matid="9001">\n'
        "      <physicalproperties>\n"
        '        <EX displayname="Elastic Modulus" value="70000000000" />\n'
        '        <NUXY displayname="Poisson\'s Ratio" value="0.33" />\n'
        f'        <DENS displayname="Density" value="{dens}" />\n'
        '        <SIGYLD displayname="Yield Strength" value="200000000" />\n'
        "      </physicalproperties>\n"
        "    </material>\n"
    )


def write(path, *mats):
    body = HEAD + '  <classification name="Probe">\n' + "".join(mats)
    body += "  </classification>\n</mstns:materials>\n"
    with open(path, "w", encoding="utf-16") as f:
        f.write(body)


async def mass(a, label):
    r = await a.get_mass_properties()
    part = _sw_type_info.flagged(a.currentModel, "IPartDoc")
    name, db = _read_material(part, None)
    m = r.data.mass if r.is_success else r.error
    p(f"[{label}] material", repr(name), "db", repr(db), "mass", m)


async def run(a, folder):
    path = os.path.normpath(os.path.join(folder, "Probe Materials.sldmat"))
    from solidworks_mcp.adapters.solidworks.documentation import (
        material_library_folders,
    )

    p("folders", material_library_folders(a, a.swApp))
    write(path, material("Probe Alloy", 2000))
    assert (await a.create_part(template=template())).is_success
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(0, 0, 40, 30)).is_success
    assert (await a.exit_sketch()).is_success
    assert (await a.create_extrusion(ExtrusionParameters(depth=20))).is_success
    model = a.currentModel
    part = _sw_type_info.flagged(model, "IPartDoc")
    await mass(a, "start")
    r = await a.set_material("AISI 1020")
    p("control set_material AISI 1020", r.status, r.error)
    await mass(a, "control (188.4 g)")
    tryp(
        "raw set AISI 1020 via SOLIDWORKS Materials",
        lambda: part.SetMaterialPropertyName2("", "SOLIDWORKS Materials", "AISI 1020"),
    )
    tryp(
        "raw set AISI 1020 via full path",
        lambda: part.SetMaterialPropertyName2(
            "",
            r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\lang\english\sldmaterials\solidworks materials.sldmat",
            "Alloy Steel",
        ),
    )
    await mass(a, "Alloy Steel via full path (184.8 g)")
    for db in (path, "Probe Materials"):
        tryp(
            f"set via {db!r}",
            lambda: part.SetMaterialPropertyName2("", db, "Probe Alloy"),
        )
        tryp("rebuild", lambda: model.EditRebuild3())
        await mass(a, f"after {db!r}")
    # change the file: density 4000 and a second material
    write(path, material("Probe Alloy", 4000), material("Probe Beta", 3000))
    tryp("set Beta", lambda: part.SetMaterialPropertyName2("", path, "Probe Beta"))
    tryp("rebuild", lambda: model.EditRebuild3())
    await mass(a, "Beta after file edit (want 72 g)")
    tryp(
        "set Alloy again",
        lambda: part.SetMaterialPropertyName2("", path, "Probe Alloy"),
    )
    tryp("rebuild", lambda: model.EditRebuild3())
    await mass(a, "Alloy after edit (96 g if re-read, 48 g if cached)")
    tryp("remove", lambda: part.SetMaterialPropertyName2("", "", ""))
    tryp(
        "set Alloy after remove",
        lambda: part.SetMaterialPropertyName2("", path, "Probe Alloy"),
    )
    tryp("rebuild", lambda: model.EditRebuild3())
    await mass(a, "Alloy after remove+set")
    os.remove(path)
    p("removed", path, os.path.exists(path))
    mpv = a._attempt(lambda: list(model.MaterialPropertyValues), default="X")
    p("MaterialPropertyValues", mpv)


async def main():
    folder = sys.argv[1]
    a = PyWin32Adapter({})
    await a.connect()
    before = set(open_titles(a))
    try:
        await run(a, folder)
    finally:
        for title in open_titles(a):
            if title not in before:
                p(
                    "close",
                    title,
                    a._attempt(lambda t=title: a.swApp.CloseDoc(t), default="X"),
                )
        await a.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
