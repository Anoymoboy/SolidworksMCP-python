"""The on-screen view of a part or assembly (add-set-view).

Measured live on SOLIDWORKS 2025 (``spikes/display/probe_view.py``;
``com-api-pitfalls.md`` #104):

- ``ShowNamedView2("", n)`` leaves ``IModelView.Orientation3`` a fixed
  rotation per standard view (front is the identity). Its third column is
  the direction toward the viewer: top (0, 1, 0), right (1, 0, 0).
- ``IModelView.Scale2`` reads 1.0 after a named view and 4.49 after
  ``ViewZoomtofit2`` on a 40 x 30 x 20 mm block; zooming in raised it to
  7.77 and the fit brought it back to 4.49 exactly.
- ``IModelView.DisplayMode`` takes 1 to 5 (below) and reads them back; 6
  and 7 are ignored.
"""

from __future__ import annotations

from typing import Any

#: ``swStandardViews_e`` for each orientation.
VIEW_CODES = {
    "front": 1,
    "back": 2,
    "left": 3,
    "right": 4,
    "top": 5,
    "bottom": 6,
    "isometric": 7,
    "dimetric": 8,
    "trimetric": 9,
}
#: ``Orientation3`` rotation (row-major) after each standard view, as read.
ROTATIONS = {
    "front": (1, 0, 0, 0, 1, 0, 0, 0, 1),
    "back": (-1, 0, 0, 0, 1, 0, 0, 0, -1),
    "left": (0, 0, -1, 0, 1, 0, 1, 0, 0),
    "right": (0, 0, 1, 0, 1, 0, -1, 0, 0),
    "top": (1, 0, 0, 0, 0, 1, 0, -1, 0),
    "bottom": (1, 0, 0, 0, 0, -1, 0, 1, 0),
    "isometric": (0.7071, -0.4082, 0.5774, 0, 0.8165, 0.5773, -0.7071, -0.4082, 0.5774),
    "dimetric": (0.8844, -0.2404, 0.4, 0, 0.8572, 0.515, -0.4667, -0.4555, 0.7581),
    "trimetric": (0.7071, -0.1894, 0.6813, 0, 0.9634, 0.2679, -0.7071, -0.1894, 0.6813),
}
#: ``swViewDisplayMode_e`` for each display mode.
DISPLAY_MODES = {
    "wireframe": 1,
    "hidden_lines_removed": 2,
    "hidden_lines_visible": 3,
    "shaded": 4,
    "shaded_with_edges": 5,
}
#: How far a rotation entry may be from a standard view's.
ROTATION_TOLERANCE = 0.002

# ---- pure helpers ------------------------------------------------------------------


def view_request(orientation: Any, display_mode: Any) -> dict[str, Any]:
    """The checked orientation and display mode (None keeps the current one).

    Raises:
        ValueError: For an unknown orientation or display mode.
    """
    out: dict[str, Any] = {"orientation": None, "display_mode": None}
    if orientation is not None:
        word = str(orientation).strip().casefold()
        if word not in VIEW_CODES:
            raise ValueError(f"orientation must be one of: {', '.join(VIEW_CODES)}.")
        out["orientation"] = word
    if display_mode is not None:
        word = str(display_mode).strip().casefold().replace(" ", "_")
        if word not in DISPLAY_MODES:
            raise ValueError(
                f"display_mode must be one of: {', '.join(DISPLAY_MODES)}."
            )
        out["display_mode"] = word
    return out


def orientation_name(rotation: Any) -> str | None:
    """The standard view a rotation is, "custom", or None when unread."""
    if not rotation or len(rotation) < 9:
        return None
    values = [float(v) for v in list(rotation)[:9]]
    for name, want in ROTATIONS.items():
        if all(
            abs(v - w) <= ROTATION_TOLERANCE for v, w in zip(values, want, strict=True)
        ):
            return name
    return "custom"


def toward_viewer(rotation: Any) -> list[float] | None:
    """The rotation's third column: the direction toward the viewer."""
    if not rotation or len(rotation) < 9:
        return None
    values = list(rotation)
    return [round(float(values[i]), 4) + 0.0 for i in (2, 5, 8)]


def mode_name(code: Any) -> str | None:
    """The display mode's name for a ``DisplayMode`` value."""
    return next((n for n, c in DISPLAY_MODES.items() if c == code), None)


def mismatch(request: dict[str, Any], view: dict[str, Any]) -> list[str]:
    """What the view read back does not match from the request."""
    return [
        f"{key} reads {view[key]!r}, not {request[key]!r}"
        for key in ("orientation", "display_mode")
        if request[key] is not None and view[key] != request[key]
    ]


# ---- COM side ---------------------------------------------------------------------


def _docs(adapter: Any) -> tuple[Any, Any]:
    from .com_utils import flag
    from .io import _sw_type_info

    model = _sw_type_info.flagged(adapter.currentModel, "IModelDoc2")
    flag(adapter, model, "ShowNamedView2", "ViewZoomtofit2", "GraphicsRedraw2")
    view = adapter._attempt(lambda: model.ActiveView, default=None)
    if view is None:
        raise RuntimeError("SOLIDWORKS gave no active view for the model.")
    return model, _sw_type_info.flagged(view, "IModelView")


def _read(adapter: Any, view: Any) -> dict[str, Any]:
    from .io import _sw_type_info

    transform = adapter._attempt(lambda: view.Orientation3, default=None)
    rotation = None
    if transform is not None:
        transform = _sw_type_info.flagged(transform, "IMathTransform")
        rotation = adapter._attempt(lambda: list(transform.ArrayData), default=None)
    scale = adapter._attempt(lambda: float(view.Scale2), default=None)
    return {
        "orientation": orientation_name(rotation),
        "toward_viewer": toward_viewer(rotation),
        "scale": None if scale is None else round(scale, 6),
        "display_mode": mode_name(adapter._attempt(lambda: view.DisplayMode)),
    }


def _doc_problem(adapter: Any, operation: str) -> Any:
    from ..base import AdapterResult, AdapterResultStatus
    from .io import _doc_type
    from .simulation import _invalid

    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")
    if _doc_type(adapter) not in (1, 2):
        return _invalid(f"{operation}: the view turns a part or an assembly.")
    return None


class SolidWorksModelViewMixin:
    """Turn, zoom and draw the active part or assembly on screen."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    async def get_view(self) -> Any:
        """See ``SolidWorksAdapter.get_view``."""
        from .com_utils import run_clean

        failure = _doc_problem(self, "get_view")
        if failure:
            return failure
        return run_clean(self, "get_view", lambda: _read(self, _docs(self)[1]))

    async def set_view(
        self,
        orientation: str | None = None,
        zoom_to_fit: bool = True,
        display_mode: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.set_view``."""
        from .com_utils import run_clean
        from .simulation import _invalid

        try:
            request = view_request(orientation, display_mode)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = _doc_problem(self, "set_view")
        if failure:
            return failure

        def _set() -> dict[str, Any]:
            model, view = _docs(self)
            before = _read(self, view)
            if request["orientation"] is not None:
                code = VIEW_CODES[request["orientation"]]
                self._attempt(lambda: model.ShowNamedView2("", code))
            if request["display_mode"] is not None:
                view.DisplayMode = DISPLAY_MODES[request["display_mode"]]
            if zoom_to_fit:
                self._attempt(lambda: model.GraphicsRedraw2())
                self._attempt(lambda: model.ViewZoomtofit2())
            self._attempt(lambda: model.GraphicsRedraw2())
            after = _read(self, view)
            wrong = mismatch(request, after)
            if wrong:
                raise RuntimeError(
                    f"SOLIDWORKS did not set the view: {'; '.join(wrong)}."
                )
            return {**after, "before": before, "zoomed_to_fit": bool(zoom_to_fit)}

        return run_clean(self, "set_view", _set)
