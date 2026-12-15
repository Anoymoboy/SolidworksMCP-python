"""Read installed SolidWorks add-ins and manage only the user's startup flag."""

import re
from pathlib import PureWindowsPath
from typing import Any
from urllib.parse import unquote, urlparse

CLSID = r"^\{[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\}$"
_ROOT = r"SOFTWARE\SolidWorks"
_START = _ROOT + "\\AddInsStartup\\"


class AddinRegistry:
    """Use the machine COM registrations, never a caller-supplied DLL."""

    def __init__(self, year: int, executable: str):
        import winreg

        self.reg = winreg
        self.year = year
        path = PureWindowsPath(executable)
        self.folder = path.parent if path.suffix.lower() == ".exe" else path

    def _value(self, root: Any, path: str, name: str = "") -> Any:
        try:
            with self.reg.OpenKey(root, path) as key:
                return self.reg.QueryValueEx(key, name)[0]
        except FileNotFoundError:
            return None

    def installed(self) -> dict[str, tuple[str, str]]:
        """Map canonical CLSIDs to titles and registration keys for this release."""
        entries = {}
        machine = self.reg.HKEY_LOCAL_MACHINE
        for prefix in (_ROOT, rf"{_ROOT}\SOLIDWORKS {self.year}"):
            for group in ("Applications", "AddIns"):
                parent = prefix + "\\" + group
                try:
                    with self.reg.OpenKey(machine, parent) as key:
                        children = [
                            self.reg.EnumKey(key, i)
                            for i in range(self.reg.QueryInfoKey(key)[0])
                        ]
                except FileNotFoundError:
                    continue
                for child in children:
                    path = parent + "\\" + child
                    cid = (
                        child
                        if group == "AddIns"
                        else self._value(machine, path, "CLSID")
                    )
                    if isinstance(cid, str) and re.fullmatch(CLSID, cid):
                        entries[cid.upper()] = (
                            self._value(machine, path, "Title") or child,
                            path,
                        )
        return entries

    def _startup_key(self, cid: str) -> str:
        versioned = rf"{_ROOT}\SOLIDWORKS {self.year}\AddInsStartup\{cid}"
        if self._value(self.reg.HKEY_CURRENT_USER, versioned) is not None:
            return versioned
        return _START + cid

    def startup(self, cid: str, path: str) -> bool:
        """An explicit user choice overrides the machine default."""
        value = self._value(self.reg.HKEY_CURRENT_USER, self._startup_key(cid))
        if value is None:
            value = self._value(self.reg.HKEY_LOCAL_MACHINE, path)
        return value in (1, "1")

    def set_startup(self, cid: str, enabled: bool) -> None:
        with self.reg.CreateKeyEx(
            self.reg.HKEY_CURRENT_USER,
            self._startup_key(cid),
            0,
            self.reg.KEY_SET_VALUE,
        ) as key:
            self.reg.SetValueEx(key, "", 0, self.reg.REG_DWORD, int(enabled))

    def dll(self, cid: str, path: str) -> str:
        machine = self.reg.HKEY_LOCAL_MACHINE
        server = rf"SOFTWARE\Classes\CLSID\{cid}\InprocServer32"
        for key, name in (
            (path, "Path"),
            (path, ""),
            (server, "CodeBase"),
            (server, ""),
        ):
            raw = self._value(machine, key, name)
            if not isinstance(raw, str):
                continue
            raw = raw.strip('"')
            if raw.lower().startswith("file:///"):
                raw = unquote(urlparse(raw).path[1:])
            candidate = PureWindowsPath(raw)
            if (
                candidate.suffix.lower() == ".dll"
                and candidate.name.lower() != "mscoree.dll"
            ):
                return str(self.folder / candidate)
        raise ValueError(f"Add-in {cid} has no registered DLL path")
