"""``flag_methods`` flags an interface's methods on first use, not up front.

Each ``_FlagAsMethod`` is a round trip to SolidWorks (about 2 ms) and an
interface has around 100 methods, so flagging them all cost about 0.2 s per
object; a 21-feature tree walk spent 4.9 of 5.3 s there. A pywin32-style
dispatch (``_FlagAsMethod`` and ``__getattr__`` on its class) now gets a
subclass that flags a pending name when it is first read.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters import sw_type_info

_METHODS = frozenset({"GetNextFeature", "GetTitle", "NotOnThisObject"})


class _Dispatch:
    """Behaves like pywin32's CDispatch for flagging: a name is a method only
    once flagged; otherwise ``__getattr__`` reads it as a property."""

    def __init__(self) -> None:
        self.__dict__["asked"] = []
        self.__dict__["methods"] = set()

    def _FlagAsMethod(self, name: str) -> None:
        self.asked.append(name)
        if name == "NotOnThisObject":
            raise RuntimeError("Unknown name.")
        self.methods.add(name)

    def __getattr__(self, name: str) -> Any:
        if name.startswith("_") and name.endswith("_"):
            raise AttributeError(name)
        if name in self.methods:
            return lambda: f"called {name}"
        return f"property {name}"


@pytest.fixture(autouse=True)
def _loaded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sw_type_info, "_wrapper_module", object())
    monkeypatch.setattr(sw_type_info, "_interface_methods", {"IFeature": _METHODS})
    monkeypatch.setattr(sw_type_info, "_flag_cache", {})


def test_nothing_is_asked_until_a_method_is_read() -> None:
    obj = _Dispatch()

    assert sw_type_info.flag_methods(obj, "IFeature") == len(_METHODS)
    assert obj.asked == []

    assert obj.GetTitle() == "called GetTitle"
    assert obj.GetTitle() == "called GetTitle"
    assert obj.asked == ["GetTitle"]  # once, on first read
    assert isinstance(obj, _Dispatch) and type(obj).__name__ == "_Dispatch"


def test_a_name_that_is_not_on_the_object_reads_as_before() -> None:
    obj = sw_type_info.flagged(_Dispatch(), "IFeature")

    assert obj.NotOnThisObject == "property NotOnThisObject"
    assert obj.Name == "property Name"  # not a method of the interface
    assert obj.asked == ["NotOnThisObject"]


def test_a_second_interface_adds_its_names() -> None:
    obj = _Dispatch()
    sw_type_info.flag_methods(obj, "IFeature")
    sw_type_info._interface_methods["IOther"] = frozenset({"Extra"})

    assert sw_type_info.flag_methods(obj, "IOther") == 1
    assert obj.Extra() == "called Extra"
    assert obj.GetNextFeature() == "called GetNextFeature"


def test_one_subclass_per_dispatch_class() -> None:
    first, second = _Dispatch(), _Dispatch()
    sw_type_info.flag_methods(first, "IFeature")
    sw_type_info.flag_methods(second, "IFeature")

    assert type(first) is type(second)
    assert type(first) is not _Dispatch


def test_an_object_that_cannot_defer_is_flagged_up_front() -> None:
    class _Slotted:
        __slots__ = ("asked", "__weakref__")

        def __init__(self) -> None:
            self.asked: list[str] = []

        def _FlagAsMethod(self, name: str) -> None:
            self.asked.append(name)

        def __getattr__(self, name: str) -> Any:
            raise AttributeError(name)

    obj = _Slotted()
    assert sw_type_info.flag_methods(obj, "IFeature") == len(_METHODS)
    assert sorted(obj.asked) == sorted(_METHODS)
