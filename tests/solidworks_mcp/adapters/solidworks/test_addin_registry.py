"""In-memory Windows registry fixture. No real keys are opened."""

import sys
from contextlib import nullcontext
from unittest.mock import Mock

import pytest

from solidworks_mcp.adapters.solidworks.addin_registry import AddinRegistry


def test_discovery_and_paths(monkeypatch):
    reg = Mock(HKEY_LOCAL_MACHINE="machine", HKEY_CURRENT_USER="user")
    monkeypatch.setitem(sys.modules, "winreg", reg)
    cid = "{081FC34C-496D-42E2-8A3D-E885172C6BCB}"
    base = r"SOFTWARE\SolidWorks"
    parent = base + r"\AddIns"
    path = parent + "\\" + cid
    applications = base + r"\SOLIDWORKS 2025\Applications"
    server = rf"SOFTWARE\Classes\CLSID\{cid}\InprocServer32"
    keys = {
        parent: [cid, "bad"],
        path: {"Title": "A", "": 1},
        applications: ["Simulation"],
        applications + r"\Simulation": {"CLSID": cid},
        server: {"": r".\tools\a.dll"},
    }

    def open_key(root, key):
        if key not in keys:
            raise FileNotFoundError
        return nullcontext(keys[key])

    def query(key, name):
        if name not in key:
            raise FileNotFoundError
        return key[name], 0

    reg.OpenKey.side_effect = open_key
    reg.QueryInfoKey.side_effect = lambda key: (len(key),)
    reg.EnumKey.side_effect = lambda key, i: key[i]
    reg.QueryValueEx.side_effect = query
    registry = AddinRegistry(2025, r"C:\SW\sldworks.exe")
    assert registry.installed() == {cid: ("Simulation", applications + r"\Simulation")}
    assert registry.startup(cid, path)
    keys[base + "\\AddInsStartup\\" + cid] = {"": 0}
    assert not registry.startup(cid, path)
    reg.CreateKeyEx.return_value = nullcontext("key")
    registry.set_startup(cid, True)
    reg.CreateKeyEx.assert_called_once_with(
        "user", base + "\\AddInsStartup\\" + cid, 0, reg.KEY_SET_VALUE
    )
    reg.SetValueEx.assert_called_once_with("key", "", 0, reg.REG_DWORD, 1)
    override = base + "\\SOLIDWORKS 2025\\AddInsStartup\\" + cid
    keys[override] = {"": 1}
    assert registry.startup(cid, path)
    registry.set_startup(cid, False)
    reg.CreateKeyEx.assert_called_with("user", override, 0, reg.KEY_SET_VALUE)
    assert registry.dll(cid, path) == r"C:\SW\tools\a.dll"
    keys[server] = {"": "mscoree.dll"}
    with pytest.raises(ValueError, match="DLL path"):
        registry.dll(cid, path)
    keys[server]["CodeBase"] = "file:///C:/Test%20Dir/a.dll"
    assert registry.dll(cid, path) == r"C:\Test Dir\a.dll"
    keys[path]["Path"] = r"D:\override.dll"
    assert registry.dll(cid, path) == r"D:\override.dll"
