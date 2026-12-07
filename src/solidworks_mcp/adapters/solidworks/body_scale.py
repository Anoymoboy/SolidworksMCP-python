"""Scale a part's bodies (add-scale-body).

Measured live on SOLIDWORKS 2025
(``spikes/drawings/probe_table_sheets_scale.py``; ``com-api-pitfalls.md``
#96): a 20 x 10 x 30 mm box (6 000 mm^3),
``IFeatureManager.InsertScale(1, True, 2, 2, 2)`` (about the origin,
uniform) made "Scale1" and 48 000 mm^3 (x8); ``InsertScale(1, False, 1, 2,
3)`` 36 000 (x6). ``swScaleType_e``: 0 about the centroid, 1 about the
origin.
"""

from __future__ import annotations

import math
from typing import Any

#: ``swScaleType_e``.
ABOUT = {"centroid": 0, "origin": 1}

# ---- pure helpers ------------------------------------------------------------------


def scale_request(factor: Any, about: Any) -> dict[str, Any]:
    """The checked factors (one, or [x, y, z]) and centre.

    Raises:
        ValueError: For a bad factor or centre.
    """

    def one(value: Any, label: str) -> float:
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or not 1e-3 <= value <= 1e3
        ):
            raise ValueError(f"{label} must be a number from 0.001 to 1000.")
        return float(value)

    if isinstance(factor, (list, tuple)):
        if len(factor) != 3:
            raise ValueError("factor must be one number or three [x, y, z].")
        factors = [one(v, f"factor[{i}]") for i, v in enumerate(factor)]
    else:
        factors = [one(factor, "factor")] * 3
    key = str(about or "").strip().casefold()
    if key not in ABOUT:
        raise ValueError("about must be 'origin' or 'centroid'.")
    return {"factors": factors, "uniform": len(set(factors)) == 1, "about": key}


class SolidWorksScaleBodyMixin:
    """Scale a part's bodies, checked by the volume."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    async def scale_body(self, factor: Any, about: str = "origin") -> Any:
        """See ``SolidWorksAdapter.scale_body``."""
        from .com_utils import run_clean
        from .io import _doc_type
        from .simulation import _invalid

        try:
            request = scale_request(factor, about)
        except ValueError as exc:
            return _invalid(str(exc))
        if not self.currentModel:
            return _invalid("No active model")
        if _doc_type(self) not in (None, 1):
            return _invalid("scale_body works on a part.")
        before = await self.get_mass_properties()  # type: ignore[attr-defined]
        if not before.is_success:
            return before
        volume = float(before.data.volume)
        if volume <= 0:
            return _invalid("The part has no solid body to scale.")

        def _scale() -> dict[str, Any]:
            from .com_utils import flag
            from .io import _sw_type_info

            model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")
            manager = model.FeatureManager
            flag(self, manager, "InsertScale")
            x, y, z = request["factors"]
            feature = self._attempt(
                lambda: manager.InsertScale(
                    ABOUT[request["about"]], request["uniform"], x, y, z
                )
            )
            if feature is None:
                raise RuntimeError("SOLIDWORKS did not scale the part.")
            return {"feature": str(self._attempt(lambda: feature.Name) or "Scale")}

        made = run_clean(self, "scale_body", _scale)
        if not made.is_success:
            return made
        after = await self.get_mass_properties()  # type: ignore[attr-defined]
        if not after.is_success:
            return after
        ratio = math.prod(request["factors"])
        got = float(after.data.volume)
        from ..base import AdapterResult, AdapterResultStatus

        if abs(got - volume * ratio) > 1e-4 * volume * ratio:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"The part's volume went from {volume:.3f} to {got:.3f} mm^3, "
                f"not x{ratio:g}: the scale did not take (undo it with undo).",
            )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                **made.data,
                "factors": request["factors"],
                "about": request["about"],
                "volume_before_mm3": round(volume, 3),
                "volume_after_mm3": round(got, 3),
                "volume_ratio": round(got / volume, 6),
            },
        )
