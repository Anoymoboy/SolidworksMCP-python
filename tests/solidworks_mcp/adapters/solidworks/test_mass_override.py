"""Overriding mass and centre of mass (``mass_override``), pure and over fake COM.

The fakes follow the 2026-12-06 probe (com-api-pitfalls #99): the options
come from ``IMassProperty2.GetOverrideOptions`` and only take effect through
``SetOverrideOptions``; clearing the mass flag needs the value set to 0
first, and the computed values come back after a rebuild.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import io
from solidworks_mcp.adapters.solidworks import mass_override as mo

# ---- pure helpers ------------------------------------------------------------------


def test_override_request() -> None:
    assert mo.override_request(1.25, None, False) == {
        "mass_kg": 1.25,
        "center_of_mass_mm": None,
        "clear": False,
    }
    assert mo.override_request(None, (1, 2, 3), False)["center_of_mass_mm"] == [
        1.0,
        2.0,
        3.0,
    ]
    assert mo.override_request(None, None, True)["clear"] is True
    with pytest.raises(ValueError, match="clear removes both"):
        mo.override_request(1.0, None, True)
    with pytest.raises(ValueError, match="Give mass_kg"):
        mo.override_request(None, None, False)
    for bad in (0, -1, "x", float("nan")):
        with pytest.raises(ValueError, match="mass_kg must be a positive"):
            mo.override_request(bad, None, False)
    for bad in ([1, 2], ["a", 2, 3], [1, 2, float("inf")], 5):
        with pytest.raises(ValueError, match=r"center_of_mass_mm must be \[x"):
            mo.override_request(None, bad, False)


def test_state() -> None:
    assert mo.state(0.024, (0.02, 0.015, 0.01), 2.4e-5, 0, 1) == {
        "mass_kg": 0.024,
        "center_of_mass_mm": [20.0, 15.0, 10.0],
        "volume_mm3": 24000.0,
        "mass_overridden": False,
        "center_of_mass_overridden": True,
    }
    assert mo.state(None, None, None, None, None)["center_of_mass_mm"] is None


def test_mismatch() -> None:
    after = mo.state(1.25, (0.01, 0.02, 0.03), 2.4e-5, True, True)
    asked = mo.override_request(1.25, [10, 20, 30], False)

    assert mo.mismatch(asked, after) is None
    assert "the mass reads 1.25 kg, not 2.0" in (
        mo.mismatch(mo.override_request(2, None, False), after) or ""
    )
    assert "the centre of mass reads" in (
        mo.mismatch(mo.override_request(None, [1, 2, 3], False), after) or ""
    )
    unflagged = mo.state(1.25, (0.01, 0.02, 0.03), 2.4e-5, False, False)
    assert mo.mismatch(mo.override_request(None, [10, 20, 30], False), unflagged)
    assert mo.mismatch(mo.override_request(None, None, True), after) == (
        "the overrides are still set"
    )
    assert mo.mismatch(mo.override_request(None, None, True), unflagged) is None


# ---- fake COM ----------------------------------------------------------------------


class _Doc:
    """The model's stored override, and what the geometry computes."""

    def __init__(self) -> None:
        self.mass: float | None = None
        self.centre: list[float] | None = None
        self.stale_centre: list[float] | None = None  # shown until a rebuild
        self.refuse = False
        self.ignore = False
        self.no_props = False
        self.no_options = False
        self.rebuilds = 0
        self.config_options: list[int] = []


class _Options:
    def __init__(self, doc: _Doc) -> None:
        self.doc = doc
        self.OverrideMass = doc.mass is not None
        self.OverrideCenterOfMass = doc.centre is not None
        self._mass = doc.mass or 0.0
        self._centre = doc.centre

    def SetOverrideMassValue(self, value: float) -> bool:  # noqa: N802
        self._mass = value
        return True

    def SetOverrideCenterOfMassValue(self, value: Any, system: str) -> bool:  # noqa: N802
        assert system == ""
        self._centre = list(value)
        return True


class _Props:
    def __init__(self, doc: _Doc) -> None:
        self.doc = doc

    @property
    def Mass(self) -> float:  # noqa: N802
        return self.doc.mass if self.doc.mass is not None else 0.024

    @property
    def CenterOfMass(self) -> list[float]:  # noqa: N802
        return self.doc.centre or self.doc.stale_centre or [0.02, 0.015, 0.01]

    Volume = 2.4e-5

    def GetOverrideOptions(self) -> Any:  # noqa: N802
        return None if self.doc.no_options else _Options(self.doc)

    def SetOverrideOptions(self, options: _Options, config: int, names: Any) -> bool:  # noqa: N802
        doc = self.doc
        doc.config_options.append(config)
        if doc.refuse:
            return False
        if doc.ignore:
            return True
        # The mass flag only clears with its value at 0 (measured).
        if options.OverrideMass or options._mass:
            doc.mass = options._mass
        else:
            doc.mass = None
        if options.OverrideCenterOfMass:
            doc.centre = options._centre
        elif doc.centre is not None:
            doc.stale_centre, doc.centre = doc.centre, None
        return True


class _Ext:
    def __init__(self, doc: _Doc) -> None:
        self.doc = doc

    def CreateMassProperty2(self) -> Any:  # noqa: N802
        return None if self.doc.no_props else _Props(self.doc)


class _Model:
    def __init__(self, doc: _Doc) -> None:
        self.doc = doc
        self.Extension = _Ext(doc)

    def ForceRebuild3(self, top: bool) -> bool:  # noqa: N802
        self.doc.rebuilds += 1
        self.doc.stale_centre = None
        return True


class _Mixin(mo.SolidWorksMassOverrideMixin):
    def __init__(self, doc: _Doc) -> None:
        self.currentModel = _Model(doc)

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
def doc(monkeypatch: pytest.MonkeyPatch) -> _Doc:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)
    monkeypatch.setattr(mo, "_metres", lambda mm: [c / 1000.0 for c in mm])
    return _Doc()


@pytest.mark.asyncio
async def test_set_then_clear(doc: _Doc) -> None:
    adapter = _Mixin(doc)

    mass = await adapter.override_mass_properties(1.234)
    both = await adapter.override_mass_properties(0.5, [10, 20, 30])
    cleared = await adapter.override_mass_properties(clear=True)

    assert mass.data["before"]["mass_kg"] == 0.024
    assert mass.data["after"]["mass_kg"] == 1.234
    assert mass.data["after"]["mass_overridden"] is True
    assert mass.data["after"]["center_of_mass_overridden"] is False
    assert both.data["after"]["center_of_mass_mm"] == [10.0, 20.0, 30.0]
    assert both.data["after"]["volume_mm3"] == 24000.0
    assert cleared.data["cleared"] is True
    assert cleared.data["after"] == {
        "mass_kg": 0.024,
        "center_of_mass_mm": [20.0, 15.0, 10.0],
        "volume_mm3": 24000.0,
        "mass_overridden": False,
        "center_of_mass_overridden": False,
    }
    assert doc.rebuilds == 1  # only the clear rebuilds
    assert set(doc.config_options) == {mo.THIS_CONFIGURATION}


@pytest.mark.asyncio
async def test_refusals(doc: _Doc, monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = _Mixin(doc)

    nothing = await adapter.override_mass_properties()
    doc.refuse = True
    refused = await adapter.override_mass_properties(1.0)
    doc.refuse, doc.ignore = False, True
    ignored = await adapter.override_mass_properties(1.0)
    doc.ignore, doc.no_options = False, True
    no_options = await adapter.override_mass_properties(1.0)
    doc.no_options, doc.no_props = False, True
    no_props = await adapter.override_mass_properties(1.0)
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 3)
    drawing = await adapter.override_mass_properties(1.0)
    adapter.currentModel = None
    no_model = await adapter.override_mass_properties(1.0)

    assert "Give mass_kg" in (nothing.error or "")
    assert refused.error == "SOLIDWORKS refused the mass override."
    assert "did not keep the mass override: the mass reads 0.024 kg" in (
        ignored.error or ""
    )
    assert no_options.error == "SOLIDWORKS gave no mass override options."
    assert no_props.error == "SOLIDWORKS gave no mass properties for the model."
    assert "mass overrides belong to parts and assemblies" in (drawing.error or "")
    assert no_model.error == "No active model"


def test_metres(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    import types

    pythoncom = types.SimpleNamespace(VT_ARRAY=0x2000, VT_R8=5)
    client = types.SimpleNamespace(VARIANT=lambda kind, value: (kind, value))
    win32com = types.SimpleNamespace(client=client)
    monkeypatch.setitem(sys.modules, "pythoncom", pythoncom)
    monkeypatch.setitem(sys.modules, "win32com", win32com)
    monkeypatch.setitem(sys.modules, "win32com.client", client)

    assert mo._metres([10.0, 20.0, 30.0]) == (0x2005, [0.01, 0.02, 0.03])
