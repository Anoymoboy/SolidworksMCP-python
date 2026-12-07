"""Cut the model on screen with a plane (add-model-section).

Measured live on SOLIDWORKS 2025 (``spikes/display/probe_section_view.py``;
``com-api-pitfalls.md`` #102): ``IModelViewManager.CreateSectionViewData()``
gives an ``ISectionViewData``; ``FirstPlane`` set to a plane feature and
``FirstOffset`` (metres) then ``CreateSectionView(data)`` cut a 40 x 30 x 20
mm block on screen (Right Plane at 20 mm left half of it; Front Plane at 5
mm a 5 mm slab), and ``export_image`` pictures show the cut.
``GetSectionViewData("")`` reads the active section back (plane, offset,
direction) and gives None once ``RemoveSectionView()`` took it off; a view
name gives None, and no argument is "Parameter not optional". The model
itself is not changed.
"""

from __future__ import annotations

import math
from typing import Any

_SHORT_PLANES = {"top": "Top Plane", "front": "Front Plane", "right": "Right Plane"}

# ---- pure helpers ------------------------------------------------------------------


def section_request(plane: Any, offset_mm: Any) -> dict[str, Any]:
    """The checked plane name and offset (mm).

    "Top", "Front" and "Right" (any case) name the standard planes.

    Raises:
        ValueError: For a blank plane or an offset that is not a number.
    """
    if not isinstance(plane, str) or not plane.strip():
        raise ValueError("The section plane is a plane's name, e.g. 'Front Plane'.")
    text = plane.strip()
    try:
        offset = float(offset_mm or 0.0)
    except (TypeError, ValueError):
        offset = math.nan
    if not math.isfinite(offset):
        raise ValueError("The section offset_mm must be a number of millimetres.")
    return {"plane": _SHORT_PLANES.get(text.casefold(), text), "offset_mm": offset}


# ---- COM side ---------------------------------------------------------------------


def _manager(adapter: Any) -> Any:
    from .com_utils import flag
    from .io import _sw_type_info

    model = _sw_type_info.flagged(adapter.currentModel, "IModelDoc2")
    manager = _sw_type_info.flagged(model.ModelViewManager, "IModelViewManager")
    flag(
        adapter,
        manager,
        "CreateSectionViewData",
        "CreateSectionView",
        "GetSectionViewData",
        "RemoveSectionView",
    )
    return manager


def _active(adapter: Any, manager: Any) -> dict[str, Any] | None:
    """The section on screen (plane, offset mm, reverse), or ``None``."""
    from .io import _sw_type_info

    data = adapter._attempt(lambda: manager.GetSectionViewData(""), default=None)
    if data is None:
        return None
    data = _sw_type_info.flagged(data, "ISectionViewData")
    plane = adapter._attempt(lambda: data.FirstPlane, default=None)
    name = (
        adapter._attempt(
            lambda: _sw_type_info.flagged(plane, "IFeature").Name, default=None
        )
        if plane is not None
        else None
    )
    offset = adapter._attempt(lambda: data.FirstOffset, default=None)
    return {
        "plane": str(name) if name else None,
        "offset_mm": None if offset is None else round(float(offset) * 1000.0, 6),
        "reverse": bool(adapter._attempt(lambda: data.FirstReverseDirection)),
    }


def _doc_problem(adapter: Any, operation: str) -> Any:
    from ..base import AdapterResult, AdapterResultStatus
    from .io import _doc_type
    from .simulation import _invalid

    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")
    if _doc_type(adapter) not in (1, 2):
        return _invalid(f"{operation}: a section cut shows a part or an assembly.")
    return None


class SolidWorksModelSectionMixin:
    """Show (or take off) a section cut of the active part or assembly."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    async def set_model_section(
        self, plane: str, offset_mm: float = 0.0, reverse: bool = False
    ) -> Any:
        """See ``SolidWorksAdapter.set_model_section``."""
        from .com_utils import flag, run_clean
        from .simulation import _invalid

        try:
            request = section_request(plane, offset_mm)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = _doc_problem(self, "set_model_section")
        if failure:
            return failure

        def _section() -> dict[str, Any]:
            from .io import _sw_type_info

            model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")
            flag(self, model, "FeatureByName")
            feature = self._attempt(
                lambda: model.FeatureByName(request["plane"]), default=None
            )
            if feature is None:
                raise LookupError(f"No reference plane named {request['plane']!r}.")
            manager = _manager(self)
            replaced = _active(self, manager)
            if replaced is not None:
                self._attempt(lambda: manager.RemoveSectionView())
            data = manager.CreateSectionViewData()
            if data is None:
                raise RuntimeError("SOLIDWORKS gave no section view settings.")
            data = _sw_type_info.flagged(data, "ISectionViewData")
            data.FirstPlane = feature
            data.FirstOffset = request["offset_mm"] / 1000.0
            data.FirstReverseDirection = bool(reverse)
            if not manager.CreateSectionView(data):
                raise RuntimeError(
                    f"SOLIDWORKS did not show the section on {request['plane']}."
                )
            shown = _active(self, manager)
            wanted = {
                "plane": request["plane"],
                "offset_mm": round(request["offset_mm"], 6),
                "reverse": bool(reverse),
            }
            if (
                shown is None
                or shown["plane"] is None
                or any(shown[k] != wanted[k] for k in ("offset_mm", "reverse"))
            ):
                raise RuntimeError(
                    f"SOLIDWORKS did not keep the section: it reads {shown}, "
                    f"not {wanted}."
                )
            return {"section": shown, "replaced": replaced}

        return run_clean(self, "set_model_section", _section)

    async def clear_model_section(self) -> Any:
        """See ``SolidWorksAdapter.clear_model_section``."""
        from .com_utils import run_clean

        failure = _doc_problem(self, "clear_model_section")
        if failure:
            return failure

        def _clear() -> dict[str, Any]:
            manager = _manager(self)
            shown = _active(self, manager)
            if shown is not None:
                self._attempt(lambda: manager.RemoveSectionView())
                if _active(self, manager) is not None:
                    raise RuntimeError("SOLIDWORKS did not take the section off.")
            return {"removed": shown}

        return run_clean(self, "clear_model_section", _clear)
