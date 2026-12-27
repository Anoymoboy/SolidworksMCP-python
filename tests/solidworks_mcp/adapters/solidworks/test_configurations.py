"""Configurations and dimensions per configuration (``configurations``), pure and over fake COM.

The fakes follow the 2026-12-04 probe (com-api-pitfalls #59): the new
configuration copies the active one and becomes active unless option 128;
``ShowConfiguration2`` / ``DeleteConfiguration2`` return False when they do
nothing; ``SetSystemValue3`` returns 0 and applies to 1 this, 2 all or 3
the named configurations; a value is read with ``SystemValue`` in the
active configuration.
"""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import configurations as cf
from solidworks_mcp.adapters.solidworks import io

DEPTH = "D1@Boss-Extrude1"

# ---- pure helpers ------------------------------------------------------------------


def test_config_name_and_match() -> None:
    assert cf.config_name(" Long ") == "Long"
    for bad in ("", "  ", None, 3):
        with pytest.raises(ValueError, match="copy_from must be a configuration name"):
            cf.config_name(bad, "copy_from")
    assert cf.match_config("Long", ["Default", "Long"]) == "Long"
    assert cf.match_config("long", ["Default", "Long"]) == "Long"
    assert cf.match_config("Nope", ["Default"]) is None
    assert "the model has: Default, Long" in cf.unknown_config("X", ["Default", "Long"])
    assert "the model has: none" in cf.unknown_config("X", [])


def test_normalize_scope_and_resolve() -> None:
    assert cf.normalize_scope(None) == ("this", [])
    assert cf.normalize_scope(" ALL ") == ("all", [])
    assert cf.normalize_scope("this") == ("this", [])
    assert cf.normalize_scope("Long") == ("named", ["Long"])
    assert cf.normalize_scope(["Long", " Long", "Short"]) == (
        "named",
        ["Long", "Short"],
    )
    for bad in ([], 5, ()):
        with pytest.raises(ValueError, match="'this', 'all' or a list"):
            cf.normalize_scope(bad)
    with pytest.raises(ValueError, match="configurations must be a configuration"):
        cf.normalize_scope(["Long", ""])
    assert cf.resolve_names(["long"], ["Default", "Long"]) == ["Long"]
    with pytest.raises(LookupError, match="No configuration named 'Nope'"):
        cf.resolve_names(["Nope"], ["Default"])


def test_messages_and_values() -> None:
    assert "status 3" in cf.set_status_message(3, DEPTH)
    assert cf.same_value(20.0000000001, 20.0)
    assert not cf.same_value(None, 20.0)
    assert not cf.same_value(20.1, 20.0)


# ---- fake COM ----------------------------------------------------------------------


class _Dim:
    def __init__(self, doc: _Doc) -> None:
        self.doc = doc

    def GetType(self) -> Any:  # noqa: N802
        return self.doc.kind

    @property
    def SystemValue(self) -> float:  # noqa: N802
        if self.doc.unreadable:
            raise RuntimeError("no value")
        return self.doc.values[self.doc.active][DEPTH]

    def SetSystemValue3(self, value: float, which: int, names: Any) -> int:  # noqa: N802
        self.doc.calls.append(("set", value, which, list(names)))
        if self.doc.set_status != 0:
            return self.doc.set_status
        targets = {
            1: [self.doc.active],
            2: list(self.doc.values),
            3: list(names),
        }[which]
        for name in targets:
            if name in self.doc.values and name not in self.doc.stuck:
                self.doc.values[name][DEPTH] = value
        return 0


class _Doc:
    def __init__(self) -> None:
        self.values: dict[str, dict[str, float]] = {"Default": {DEPTH: 0.010}}
        self.active = "Default"
        self.calls: list[Any] = []
        self.set_status = 0
        self.kind: Any = 0  # swDimensionParamType_e: 1 an angle, 2 a count
        self.unreadable = False
        self.stuck: set[str] = set()  # configurations a value never reaches
        self.refuse_add = False
        self.orphan = False  # a derived configuration that loses its parent
        self.refuse_delete = False
        self.refuse_show: set[str] = set()
        self.names_raw: Any = "list"
        self.ConfigurationManager = _Manager(self)

    def GetConfigurationNames(self) -> Any:  # noqa: N802
        if self.names_raw == "list":
            return tuple(self.values)
        return self.names_raw

    def ShowConfiguration2(self, name: str) -> bool:  # noqa: N802
        self.calls.append(("show", name))
        if name not in self.values or name in self.refuse_show:
            return False
        self.active = name
        return True

    def DeleteConfiguration2(self, name: str) -> bool:  # noqa: N802
        self.calls.append(("delete", name))
        if self.refuse_delete or name == self.active or name not in self.values:
            return False
        del self.values[name]
        return True

    def EditRebuild3(self) -> bool:  # noqa: N802
        self.calls.append("rebuild")
        return True

    def Parameter(self, name: str) -> Any:  # noqa: N802
        return _Dim(self) if name == DEPTH else None


class _Manager:
    def __init__(self, doc: _Doc) -> None:
        self.doc = doc

    @property
    def ActiveConfiguration(self) -> Any:  # noqa: N802
        return type("Config", (), {"Name": self.doc.active})()

    def AddConfiguration2(
        self, name, comment, alt, options, parent, description, rebuild
    ):  # noqa: N802, ANN001, ANN201
        self.doc.calls.append(("add", name, options, description))
        if self.doc.refuse_add:
            return None
        self.doc.values[name] = dict(self.doc.values[self.doc.active])
        if not options & cf.DONT_ACTIVATE:
            self.doc.active = name
        return _Config(None if self.doc.orphan else parent or None, comment)


class _Config:
    def __init__(self, parent: str | None, comment: str) -> None:
        self.parent, self.Comment = parent, comment

    def IsDerived(self) -> bool:  # noqa: N802
        return self.parent is not None

    def GetParent(self) -> Any:  # noqa: N802
        return type("Config", (), {"Name": self.parent})()


class _Mixin(cf.SolidWorksConfigurationsMixin):
    def __init__(self) -> None:
        self.currentModel = _Doc()

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror the adapter
            return default

    def _handle_com_operation(self, name: str, fn: Any) -> Any:
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
        except Exception as exc:  # noqa: BLE001 - mirror the adapter
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {exc}"
            )


@pytest.fixture
def part(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.simulation._variant",
        lambda kind, value: value,
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)
    return _Mixin()


def test_names_from_any_shape(part: _Mixin) -> None:
    doc = part.currentModel
    doc.names_raw = None
    assert cf.config_names(part) == []
    doc.names_raw = "Default"
    assert cf.config_names(part) == ["Default"]


@pytest.mark.asyncio
async def test_add_copies_and_activates(part: _Mixin) -> None:
    doc = part.currentModel

    long = await part.add_configuration("Long", description="the long one")
    quiet = await part.add_configuration("Quiet", copy_from="default", activate=False)

    assert long.data == {
        "name": "Long",
        "copied_from": "Default",
        "description": "the long one",
        "parent": None,
        "comment": "",
        "configurations": ["Default", "Long"],
        "active": "Long",
    }
    assert quiet.data["copied_from"] == "Default" and quiet.data["active"] == "Long"
    assert ("add", "Quiet", cf.DONT_ACTIVATE, "") in doc.calls
    assert doc.calls[-1] == ("show", "Long")  # back to the one active before


@pytest.mark.asyncio
async def test_add_a_derived_configuration_with_a_comment(part: _Mixin) -> None:
    doc = part.currentModel

    child = await part.add_configuration("Long", derived=True, comment="longer")
    doc.orphan = True
    orphan = await part.add_configuration("Short", copy_from="Default", derived=True)

    assert child.data["parent"] == "Default" and child.data["comment"] == "longer"
    assert "added 'Short' but not as a child of 'Default' (parent None)" in (
        orphan.error or ""
    )


def test_lineage_without_a_parent_name(part: _Mixin) -> None:
    config = _Config("Default", "")
    config.GetParent = lambda: None  # type: ignore[method-assign]

    assert cf.lineage(part, config) == (None, "")


@pytest.mark.asyncio
async def test_add_refusals(part: _Mixin) -> None:
    doc = part.currentModel

    blank = await part.add_configuration("")
    blank_source = await part.add_configuration("X", copy_from=" ")
    exists = await part.add_configuration("default")
    no_source = await part.add_configuration("X", copy_from="Nope")
    doc.refuse_add = True
    refused = await part.add_configuration("X")

    assert "name must be a configuration name" in (blank.error or "")
    assert "copy_from must be" in (blank_source.error or "")
    assert exists.error == (
        "Configuration 'default' already exists; the model has: Default."
    )
    assert (no_source.error or "").startswith("No configuration named 'Nope'")
    assert "did not add configuration 'X'; the model has: Default" in (
        refused.error or ""
    )


@pytest.mark.asyncio
async def test_activate(part: _Mixin) -> None:
    doc = part.currentModel
    await part.add_configuration("Long")

    done = await part.activate_configuration("default")
    again = await part.activate_configuration("Default")
    unknown = await part.activate_configuration("Nope")
    blank = await part.activate_configuration("")
    doc.refuse_show.add("Long")
    refused = await part.activate_configuration("Long")

    assert done.data == {
        "name": "Default",
        "previous": "Long",
        "configurations": ["Default", "Long"],
        "active": "Default",
    }
    assert again.data["previous"] == "Default"
    assert "No configuration named 'Nope'" in (unknown.error or "")
    assert "must be a configuration name" in (blank.error or "")
    assert refused.error == "SOLIDWORKS did not activate configuration 'Long'."


@pytest.mark.asyncio
async def test_activate_reads_back(
    part: _Mixin, monkeypatch: pytest.MonkeyPatch
) -> None:
    await part.add_configuration("Long")
    monkeypatch.setattr(
        cf, "show", lambda adapter, name: None
    )  # says yes, does nothing

    result = await part.activate_configuration("Default")

    assert "did not activate configuration 'Default'; 'Long' is active" in (
        result.error or ""
    )


@pytest.mark.asyncio
async def test_delete(part: _Mixin) -> None:
    doc = part.currentModel
    only = await part.delete_configuration("Default")
    await part.add_configuration("Long")

    active = await part.delete_configuration("long")
    unknown = await part.delete_configuration("Nope")
    blank = await part.delete_configuration(" ")
    doc.refuse_delete = True
    refused = await part.delete_configuration("Default")
    doc.refuse_delete = False
    done = await part.delete_configuration("default")

    assert "'Default' is the model's only configuration" in (only.error or "")
    assert "'Long' is active and cannot be deleted" in (active.error or "")
    assert "No configuration named 'Nope'" in (unknown.error or "")
    assert "must be a configuration name" in (blank.error or "")
    assert refused.error == "SOLIDWORKS did not delete configuration 'Default'."
    assert done.data == {
        "name": "Default",
        "configurations": ["Long"],
        "active": "Long",
    }


@pytest.mark.asyncio
async def test_get_in_another_configuration_switches_back(part: _Mixin) -> None:
    doc = part.currentModel
    await part.add_configuration("Long")
    doc.values["Long"][DEPTH] = 0.020

    other = await part.get_dimension_in_configuration(DEPTH, "default")
    here = await part.get_dimension_in_configuration(DEPTH, "Long")

    assert other.data == {
        "name": DEPTH,
        "configuration": "Default",
        "value": 10.0,
        "units": "mm",
        "active": "Long",
    }
    assert here.data["value"] == 20.0
    assert doc.active == "Long"


@pytest.mark.asyncio
async def test_get_refusals(part: _Mixin) -> None:
    doc = part.currentModel

    blank = await part.get_dimension_in_configuration(DEPTH, "")
    unknown = await part.get_dimension_in_configuration(DEPTH, "Nope")
    no_dim = await part.get_dimension_in_configuration("D9@X", "Default")
    doc.unreadable = True
    unread = await part.get_dimension_in_configuration(DEPTH, "Default")

    assert "configuration must be" in (blank.error or "")
    assert "No configuration named 'Nope'" in (unknown.error or "")
    assert (no_dim.error or "").startswith("Dimension 'D9@X' not found")
    assert unread.error == f"Could not read {DEPTH} in 'Default'."


@pytest.mark.asyncio
async def test_set_in_one_configuration(part: _Mixin) -> None:
    doc = part.currentModel
    await part.add_configuration("Long")
    await part.activate_configuration("Default")

    result = await part.set_dimension_in_configurations(DEPTH, 20.0, ["long"])

    assert result.data == {
        "name": DEPTH,
        "value": 20.0,
        "units": "mm",
        "scope": "named",
        "old_value": 10.0,
        "values": {"Long": 20.0},
        "active": "Default",
    }
    assert ("set", 0.02, 3, ["Long"]) in doc.calls
    assert doc.values["Default"][DEPTH] == 0.010 and doc.active == "Default"


@pytest.mark.asyncio
async def test_set_this_and_all(part: _Mixin) -> None:
    doc = part.currentModel
    await part.add_configuration("Long")

    this = await part.set_dimension_in_configurations(DEPTH, 30.0)
    everywhere = await part.set_dimension_in_configurations(DEPTH, 15.0, "all")

    assert this.data["values"] == {"Long": 30.0} and this.data["scope"] == "this"
    assert ("set", 0.03, 1, []) in doc.calls
    assert everywhere.data["values"] == {"Default": 15.0, "Long": 15.0}
    assert doc.active == "Long"


@pytest.mark.asyncio
async def test_set_refusals(part: _Mixin) -> None:
    doc = part.currentModel
    await part.add_configuration("Long")

    scope = await part.set_dimension_in_configurations(DEPTH, 1.0, 7)
    unknown = await part.set_dimension_in_configurations(DEPTH, 1.0, ["Nope"])
    no_dim = await part.set_dimension_in_configurations("D9@X", 1.0)
    doc.set_status = 3
    refused = await part.set_dimension_in_configurations(DEPTH, 1.0)
    doc.set_status = 0
    doc.stuck.add("Default")
    driven = await part.set_dimension_in_configurations(DEPTH, 12.0, "all")

    assert "'this', 'all' or a list" in (scope.error or "")
    assert "No configuration named 'Nope'" in (unknown.error or "")
    assert "Dimension 'D9@X' not found" in (no_dim.error or "")
    assert "refused the value for D1@Boss-Extrude1 (status 3)" in (refused.error or "")
    assert "set to 12.0 mm but reads back Default: 10.0" in (driven.error or "")
    assert doc.active == "Long"


@pytest.mark.asyncio
async def test_a_failed_switch_still_returns(part: _Mixin) -> None:
    doc = part.currentModel
    await part.add_configuration("Long")
    doc.refuse_show.add("Default")

    result = await part.get_dimension_in_configuration(DEPTH, "Default")

    assert result.error == "SOLIDWORKS did not activate configuration 'Default'."
    assert doc.active == "Long"


def test_read_in_without_an_active_name(part: _Mixin) -> None:
    assert cf.read_in(part, DEPTH, ["Default"], None) == {"Default": 10.0}


@pytest.mark.asyncio
async def test_configurations_need_a_part(
    part: _Mixin, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 2)
    assembly = await part.add_configuration("Long")
    dims = await part.get_dimension_in_configuration("D1@Boss-Extrude1", "Long")
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 3)
    drawing = await part.add_configuration("Wide")
    part.currentModel = None
    none = await part.activate_configuration("Long")

    assert assembly.is_success  # assemblies have configurations too
    assert "requires an active part document" in (dims.error or "")
    assert "requires an active part or assembly document" in (drawing.error or "")
    assert none.error == "No active model"


def _equation(text: str) -> SimpleNamespace:
    """An ``IEquationMgr`` holding one equation."""
    return SimpleNamespace(
        GetCount=lambda: 1,
        Equation=lambda i: text,
        Value=lambda i: 10.0,
        GlobalVariable=lambda i: False,
    )


@pytest.mark.asyncio
async def test_an_angle_is_degrees_in_every_configuration(part: _Mixin) -> None:
    """``SystemValue`` is in radians for an angle: 360 is not 6283 mm."""
    doc = part.currentModel
    doc.kind = 1
    doc.values["Default"][DEPTH] = 2 * math.pi
    await part.add_configuration("Half")

    read = await part.get_dimension_in_configuration(DEPTH, "Default")
    done = await part.set_dimension_in_configurations(DEPTH, 180.0, ["Half"])

    assert (read.data["value"], read.data["units"]) == (360.0, "deg")
    assert done.data["units"] == "deg" and done.data["old_value"] == 360.0
    assert done.data["values"] == {"Half": 180.0}
    assert doc.values["Half"][DEPTH] == pytest.approx(math.pi)
    assert doc.values["Default"][DEPTH] == pytest.approx(2 * math.pi)


@pytest.mark.asyncio
async def test_a_count_is_a_whole_number(part: _Mixin) -> None:
    doc = part.currentModel
    doc.kind = 2
    doc.values["Default"][DEPTH] = 4.0

    half = await part.set_dimension_in_configurations(DEPTH, 2.5)
    six = await part.set_dimension_in_configurations(DEPTH, 6)

    assert "is a count: give a whole number, not 2.5" in (half.error or "")
    assert six.data["units"] == "count" and six.data["old_value"] == 4.0
    assert doc.values["Default"][DEPTH] == 6.0


def test_a_type_solidworks_does_not_give_is_a_length(part: _Mixin) -> None:
    for kind in (None, -1, "?"):
        part.currentModel.kind = kind
        assert cf.dimension_units(part, _Dim(part.currentModel)) == ("mm", 1000.0)


@pytest.mark.asyncio
async def test_a_refusal_names_the_equation(part: _Mixin) -> None:
    """The caller learns which equation to edit, refused or put back."""
    doc = part.currentModel
    text = f'"{DEPTH}" = "Width" / 2'
    doc.GetEquationMgr = lambda: _equation(text)

    doc.stuck.add("Default")
    kept = await part.set_dimension_in_configurations(DEPTH, 12.0)
    doc.set_status = 3
    refused = await part.set_dimension_in_configurations(DEPTH, 12.0)

    for result in (kept, refused):
        assert f"equation 0 drives it: {text}" in (result.error or "")
        assert "edit_equation" in (result.error or "")
