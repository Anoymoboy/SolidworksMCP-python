"""Override the mass and centre of mass of a part or assembly (add-mass-override).

Measured live on SOLIDWORKS 2025 (``spikes/mass/probe_mass_override.py``;
``com-api-pitfalls.md`` #99): a 40 x 30 x 20 mm block with no material read
24 g, centre (20, 15, 10) mm. ``IMassProperty2.GetOverrideOptions()`` gives
an ``IMassPropertyOverrideOptions``; ``OverrideMass = True`` with
``SetOverrideMassValue(1.234)``, ``OverrideCenterOfMass = True`` with
``SetOverrideCenterOfMassValue(VT_ARRAY | VT_R8 metres, "")`` and
``SetOverrideOptions(options, 1, None)`` (this configuration) made every
later ``CreateMassProperty2`` read 1.234 kg at (10, 20, 30) mm; the volume
is untouched. A plain list for the centre is "Parameter not optional".
Clearing needs the mass value set to 0 before ``OverrideMass = False``
(otherwise the flag reads back True) and a ``ForceRebuild3`` before the
mass properties show the computed values again.
"""

from __future__ import annotations

import math
from typing import Any

#: ``swInConfigurationOpts_e.swThisConfiguration``.
THIS_CONFIGURATION = 1
#: How close a read-back must be to what was set.
_MASS_TOLERANCE_KG = 1e-9
_CENTRE_TOLERANCE_MM = 1e-6

# ---- pure helpers ------------------------------------------------------------------


def override_request(
    mass_kg: Any, center_of_mass_mm: Any, clear: Any
) -> dict[str, Any]:
    """The checked mass (kg), centre (mm) and clear flag.

    Raises:
        ValueError: For a bad value, nothing asked, or clear with values.
    """
    given = mass_kg is not None or center_of_mass_mm is not None
    if clear:
        if given:
            raise ValueError(
                "clear removes both overrides; leave out mass_kg and center_of_mass_mm."
            )
        return {"mass_kg": None, "center_of_mass_mm": None, "clear": True}
    if not given:
        raise ValueError(
            "Give mass_kg, center_of_mass_mm or both, or clear=true to remove "
            "the overrides."
        )
    mass = None
    if mass_kg is not None:
        try:
            mass = float(mass_kg)
        except (TypeError, ValueError):
            mass = -1.0
        if not math.isfinite(mass) or mass <= 0:
            raise ValueError("mass_kg must be a positive number of kilograms.")
    centre = None
    if center_of_mass_mm is not None:
        try:
            centre = [float(c) for c in center_of_mass_mm]
        except (TypeError, ValueError):
            centre = []
        if len(centre) != 3 or not all(math.isfinite(c) for c in centre):
            raise ValueError("center_of_mass_mm must be [x, y, z] in millimetres.")
    return {"mass_kg": mass, "center_of_mass_mm": centre, "clear": False}


def state(
    mass_kg: Any, centre_m: Any, volume_m3: Any, mass_flag: Any, centre_flag: Any
) -> dict[str, Any]:
    """One reading of the mass properties in the tool's units."""
    return {
        "mass_kg": round(float(mass_kg or 0.0), 9),
        "center_of_mass_mm": None
        if not centre_m
        else [round(float(c) * 1000.0, 6) for c in list(centre_m)[:3]],
        "volume_mm3": round(float(volume_m3 or 0.0) * 1e9, 4),
        "mass_overridden": bool(mass_flag),
        "center_of_mass_overridden": bool(centre_flag),
    }


def mismatch(request: dict[str, Any], after: dict[str, Any]) -> str | None:
    """What the read-back got wrong, or ``None`` when it matches the request."""
    if request["clear"]:
        if after["mass_overridden"] or after["center_of_mass_overridden"]:
            return "the overrides are still set"
        return None
    mass = request["mass_kg"]
    if mass is not None and (
        not after["mass_overridden"]
        or abs(after["mass_kg"] - mass) > _MASS_TOLERANCE_KG
    ):
        return f"the mass reads {after['mass_kg']} kg, not {mass}"
    centre = request["center_of_mass_mm"]
    got = after["center_of_mass_mm"] or []
    if centre is not None and (
        not after["center_of_mass_overridden"]
        or len(got) != 3
        or any(
            abs(g - c) > _CENTRE_TOLERANCE_MM for g, c in zip(got, centre, strict=True)
        )
    ):
        return f"the centre of mass reads {got} mm, not {centre}"
    return None


# ---- COM side ---------------------------------------------------------------------


def _fresh(adapter: Any, ext: Any) -> Any:
    from .com_utils import flag
    from .io import _sw_type_info

    props = adapter._attempt(lambda: ext.CreateMassProperty2(), default=None)
    if props is None:
        raise RuntimeError("SOLIDWORKS gave no mass properties for the model.")
    props = _sw_type_info.flagged(props, "IMassProperty2")
    flag(adapter, props, "GetOverrideOptions", "SetOverrideOptions")
    return props


def _options(adapter: Any, props: Any) -> Any:
    from .com_utils import flag
    from .io import _sw_type_info

    options = adapter._attempt(lambda: props.GetOverrideOptions(), default=None)
    if options is None:
        raise RuntimeError("SOLIDWORKS gave no mass override options.")
    options = _sw_type_info.flagged(options, "IMassPropertyOverrideOptions")
    flag(adapter, options, "SetOverrideMassValue", "SetOverrideCenterOfMassValue")
    return options


def _read(adapter: Any, ext: Any) -> dict[str, Any]:
    props = _fresh(adapter, ext)
    options = _options(adapter, props)
    return state(
        adapter._attempt(lambda: props.Mass, default=0.0),
        adapter._attempt(lambda: props.CenterOfMass, default=None),
        adapter._attempt(lambda: props.Volume, default=0.0),
        adapter._attempt(lambda: options.OverrideMass, default=False),
        adapter._attempt(lambda: options.OverrideCenterOfMass, default=False),
    )


def _metres(centre_mm: list[float]) -> Any:
    import pythoncom
    import win32com.client as win32

    return win32.VARIANT(
        pythoncom.VT_ARRAY | pythoncom.VT_R8, [c / 1000.0 for c in centre_mm]
    )


class SolidWorksMassOverrideMixin:
    """Override (or clear) the mass and centre of mass of the active model."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    async def override_mass_properties(
        self,
        mass_kg: float | None = None,
        center_of_mass_mm: list[float] | None = None,
        clear: bool = False,
    ) -> Any:
        """See ``SolidWorksAdapter.override_mass_properties``."""
        from ..base import AdapterResult, AdapterResultStatus
        from .com_utils import flag, run_clean
        from .io import _doc_type, _sw_type_info
        from .simulation import _invalid

        try:
            request = override_request(mass_kg, center_of_mass_mm, clear)
        except ValueError as exc:
            return _invalid(str(exc))
        if not self.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if _doc_type(self) not in (1, 2):
            return _invalid(
                "override_mass_properties: mass overrides belong to parts and "
                "assemblies."
            )

        def _override() -> dict[str, Any]:
            model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")
            flag(self, model, "ForceRebuild3")
            ext = model.Extension
            flag(self, ext, "CreateMassProperty2")
            before = _read(self, ext)
            props = _fresh(self, ext)
            options = _options(self, props)
            if request["clear"]:
                # The mass flag only clears once its value is 0 (measured).
                options.SetOverrideMassValue(0.0)
                options.OverrideMass = False
                options.OverrideCenterOfMass = False
            if request["mass_kg"] is not None:
                options.OverrideMass = True
                options.SetOverrideMassValue(request["mass_kg"])
            if request["center_of_mass_mm"] is not None:
                options.OverrideCenterOfMass = True
                options.SetOverrideCenterOfMassValue(
                    _metres(request["center_of_mass_mm"]), ""
                )
            if not props.SetOverrideOptions(options, THIS_CONFIGURATION, None):
                raise RuntimeError("SOLIDWORKS refused the mass override.")
            if request["clear"]:
                self._attempt(lambda: model.ForceRebuild3(True))
            after = _read(self, ext)
            problem = mismatch(request, after)
            if problem:
                raise RuntimeError(
                    f"SOLIDWORKS did not keep the mass override: {problem}."
                )
            return {
                "cleared": request["clear"],
                "configuration": "active",
                "before": before,
                "after": after,
            }

        return run_clean(self, "override_mass_properties", _override)
