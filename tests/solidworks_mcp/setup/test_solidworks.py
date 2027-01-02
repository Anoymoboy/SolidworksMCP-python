"""Tests for reading the installed SolidWorks versions."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.setup.solidworks import installed_versions
from solidworks_mcp.tools import type_library

CLSID = "HKCR"
DLL = r"C:\SW\sldworks.tlb"


class _ComError(Exception):
    """What ``pythoncom`` raises for a missing key or file."""


class _Key(list[str]):
    """An open key: a context manager over its subkeys."""

    def __enter__(self) -> _Key:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None


def _registry(keys: list[str] | None) -> Any:
    """A fake ``winreg`` with these type library versions, and every year's key.

    An uninstall, or just a viewer, leaves ``SOLIDWORKS <year>`` keys behind.
    """

    def open_key(root: str, path: str) -> _Key:
        if root != CLSID:
            return _Key([f"SOLIDWORKS {year}" for year in range(2008, 2027)])
        if keys is None:
            raise OSError("no key")
        return _Key(keys)

    return SimpleNamespace(
        HKEY_LOCAL_MACHINE="HKLM",
        HKEY_CLASSES_ROOT=CLSID,
        OpenKey=open_key,
        QueryInfoKey=lambda key: (len(key), 0, 0),
        EnumKey=lambda key, index: key[index],
    )


def _com(paths: dict[int, str], files: dict[str, int]) -> Any:
    """A fake ``pythoncom``: registered paths, and the version each file holds."""

    def path_of(_guid: str, major: int, _minor: int) -> str:
        if major not in paths:
            raise _ComError("library not registered")
        return paths[major]

    def load(path: str) -> Any:
        if path not in files:
            raise _ComError("cannot open file")
        return SimpleNamespace(GetLibAttr=lambda: ("guid", 0, 3, files[path], 0, 8))

    return SimpleNamespace(
        com_error=_ComError, QueryPathOfRegTypeLib=path_of, LoadTypeLib=load
    )


def test_years_newest_first() -> None:
    registry = _registry(["20.0", "22.0", "1.0", "junk"])
    com = _com({32: "a.tlb", 34: "b.tlb"}, {"a.tlb": 32, "b.tlb": 34})

    assert installed_versions(registry, com) == [2026, 2024]


def test_year_keys_alone_are_no_install() -> None:
    """One PC had keys for 2008 to 2026 and only 2025; setup then chose 2026."""
    only = _com({33: DLL}, {DLL: 33})

    assert installed_versions(_registry(["21.0"]), only) == [2025]
    assert installed_versions(_registry(None), only) == []


def test_a_type_library_that_is_gone_or_another_version_is_left_out() -> None:
    """2026 was uninstalled, 2024 replaced in place by 2025, 2023 has no path."""
    registry = _registry(["22.0", "20.0", "1f.0", "21.0"])
    com = _com({34: r"D:\gone.tlb", 32: DLL, 33: DLL + "\0"}, {DLL: 33})

    assert installed_versions(registry, com) == [2025]


def test_off_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(type_library, "winreg", None)
    assert installed_versions(com=_com({}, {})) == []
    monkeypatch.setattr(type_library, "pythoncom", None)
    assert installed_versions(_registry(["21.0"])) == []


def test_the_real_registry_is_used_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(type_library, "winreg", _registry(["21.0"]))
    monkeypatch.setattr(type_library, "pythoncom", _com({33: DLL}, {DLL: 33}))

    assert installed_versions() == [2025]
