"""Pick the SolidWorks document named by $SWDOC (window title), else the active one."""
import os

from solidworks_mcp.adapters import sw_type_info as sti


def pick(sw):
    name = os.environ.get("SWDOC")
    if not name:
        return sw.ActiveDoc
    sti.flag_members(sw, "GetDocuments")
    for d in sw.GetDocuments() or ():
        sti.flag_members(d, "GetTitle")
        if d.GetTitle().split(".")[0].lower() == name.lower():
            return d
    raise SystemExit(f"document {name!r} is not open")
