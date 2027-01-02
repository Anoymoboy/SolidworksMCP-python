"""Which SolidWorks versions are installed, read from their type libraries.

The keys ``HKLM\\SOFTWARE\\SolidWorks\\SOLIDWORKS <year>`` are no proof: one PC
had them for every year from 2008 to 2026 with only 2025 installed. Each release
registers its type library, and the server reads that one for ``--year``, so a
year counts when its library is there and is that year's.
"""

from __future__ import annotations

from typing import Any


def installed_versions(registry: Any = None, com: Any = None) -> list[int]:
    """List the installed SolidWorks years.

    Args:
        registry: A ``winreg``-like module; defaults to ``winreg`` (tests
            pass a fake).
        com: A ``pythoncom``-like module; defaults to ``pythoncom``.

    Returns:
        The years, newest first; empty off Windows or with no install.
    """
    from ..tools import type_library

    registry = registry if registry is not None else type_library.winreg
    com = com if com is not None else type_library.pythoncom
    if registry is None or com is None:  # not Windows
        return []
    years: set[int] = set()
    for major, minor in type_library.registered_versions(registry):
        # An uninstall can leave the key behind, and a later release can take
        # the folder over: the file itself says which version it is.
        try:
            path = com.QueryPathOfRegTypeLib(
                type_library.SOLIDWORKS_TYPELIB_GUID, major, minor
            )
            found = com.LoadTypeLib(str(path).rstrip("\0")).GetLibAttr()[3]
        except com.com_error:
            continue
        if found == major:
            years.add(type_library.year_of(major))
    return sorted(years, reverse=True)
