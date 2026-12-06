r"""Probe: can a Flow Simulation project become an external analysis?

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\simulation\probe_flow_external.py <folder>

A 20 mm cube saved into <folder> with an internal_water project (the only
template). The API has no setter for the analysis type, so this exports the
project's parameters (``FDAProject.ExportParametersToFile(path, -1)``),
looks for the analysis type in the XML, flips it to external, and applies
it back (``ApplyParametersFromFile`` / ``ApplyParametersFromFile2``); then
reads the computational domain and ``FDAResultFileInfo``-free settings.
"""

# ruff: noqa: B023 - each lambda runs at once

from __future__ import annotations

import asyncio
import glob
import os
import re
import sys

from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import flow_simulation as fs
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.io import _sw_type_info

call = fs.call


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


async def main(folder):
    os.makedirs(folder, exist_ok=True)
    a = PyWin32Adapter({})
    await a.connect()
    title = None
    try:
        assert (await a.create_part(template=template())).is_success
        model = _sw_type_info.flagged(a.currentModel, "IModelDoc2")
        flag(a, model, "GetTitle")
        assert (await a.create_sketch("Front")).is_success
        assert (await a.add_rectangle(-10, -10, 10, 10)).is_success
        assert (await a.exit_sketch()).is_success
        assert (await a.create_extrusion(ExtrusionParameters(depth=20))).is_success
        assert (await a.save_file(os.path.join(folder, "cube.SLDPRT"))).is_success
        title = model.GetTitle()
        p("project", (await a.create_flow_project("Ext")).data)
        sess = fs.FlowSession(a)
        project = sess.project(None)
        xml = os.path.join(folder, "params.xml")
        tryp("ExportParametersToFile all", lambda: project.ExportParametersToFile(xml, -1))
        text = open(xml, encoding="utf-8", errors="replace").read() if os.path.exists(xml) else ""
        p("xml bytes", len(text))
        p(text[:3000])
        for word in ("roblem", "nternal", "xternal", "Analysis", "analysis"):
            for m in re.finditer(word, text):
                p("hit", word, text[max(0, m.start() - 200): m.end() + 200].replace("\n", " "))
                break
    finally:
        if title and not os.environ.get("KEEP"):
            p("close", title, a._attempt(lambda: a.swApp.CloseDoc(title), default="X"))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
