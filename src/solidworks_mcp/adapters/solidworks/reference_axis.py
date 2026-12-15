"""A reference axis anywhere: through a point along a direction, or through two points.

Measured live on SOLIDWORKS 2025 (pitfall #123): ``IModelDoc2.InsertAxis2``
builds an axis from one selected 3D-sketch line (``SelectByID2("Line1@
3DSketch1", "EXTSKETCHSEGMENT", ...)``), the axis lying along the line.
``IRefAxis.GetRefAxisParams`` reads it back as two points in metres. The
sketch can be hidden (``BlankSketch``) and the axis stays.

The module has two halves: pure helpers (the request, the readback check)
and the COM side, which the features mixin's ``create_axis`` calls.
"""

from __future__ import annotations

import math
from typing import Any

#: A principal direction by name.
DIRECTIONS = {"x": (1.0, 0.0, 0.0), "y": (0.0, 1.0, 0.0), "z": (0.0, 0.0, 1.0)}
#: Length (mm) of the sketch line drawn along a direction.
LINE_MM = 50.0
#: How far (mm) the axis read back may sit from a point asked for.
ON_AXIS_MM = 1e-3

# ---- pure helpers ------------------------------------------------------------------


def _point(value: Any, label: str) -> list[float]:
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 3
        or any(
            isinstance(v, bool)
            or not isinstance(v, (int, float))
            or not math.isfinite(v)
            for v in value
        )
    ):
        raise ValueError(f"{label} must be [x, y, z], three numbers.")
    return [float(v) for v in value]


def _unit(vector: list[float], label: str) -> list[float]:
    length = math.sqrt(sum(v * v for v in vector))
    if length < 1e-9:
        raise ValueError(f"{label} must not be zero length.")
    return [v / length for v in vector]


def axis_request(
    reference: Any = None,
    through_mm: Any = None,
    direction: Any = None,
    to_mm: Any = None,
) -> tuple[list[float], list[float]] | None:
    """The axis line's two points (mm), or None for an axis through the origin.

    ``through_mm`` with one of ``reference`` (x, y, z), ``direction`` (a
    vector) or ``to_mm`` (a second point) places the axis anywhere;
    ``reference`` alone keeps the axis through the origin.

    Raises:
        ValueError: For a missing, extra or bad part of the request.
    """
    if through_mm is None:
        if direction is not None or to_mm is not None:
            raise ValueError(
                "direction and to_mm need through_mm: the point the axis passes "
                "through."
            )
        if reference is None or not str(reference).strip():
            raise ValueError(
                "Give reference ('x', 'y' or 'z') for an axis through the origin, "
                "or through_mm with reference, direction or to_mm."
            )
        return None
    start = _point(through_mm, "through_mm")
    given = [
        n
        for n, v in (
            ("reference", reference),
            ("direction", direction),
            ("to_mm", to_mm),
        )
        if v is not None
    ]
    if len(given) != 1:
        raise ValueError(
            "With through_mm give exactly one of reference ('x', 'y' or 'z'), "
            "direction ([dx, dy, dz]) or to_mm (a second point)"
            + (f"; got {', '.join(given)}." if given else ".")
        )
    if to_mm is not None:
        end = _point(to_mm, "to_mm")
        _unit([e - s for s, e in zip(start, end, strict=True)], "to_mm - through_mm")
        return start, end
    if reference is not None:
        key = str(reference).strip().lower().lstrip("+-")
        if key not in DIRECTIONS:
            raise ValueError(
                f"Unknown axis reference {reference!r}. Use one of: x, y, z."
            )
        unit = list(DIRECTIONS[key])
    else:
        unit = _unit(_point(direction, "direction"), "direction")
    return start, [s + LINE_MM * u for s, u in zip(start, unit, strict=True)]


def read_back(
    params: Any, start_mm: list[float], end_mm: list[float]
) -> dict[str, Any]:
    """The axis as SOLIDWORKS reads it, checked against the line asked for.

    ``params`` is ``GetRefAxisParams``: two points in metres.

    Raises:
        RuntimeError: When the axis is unreadable or not on the asked line.
    """
    try:
        values = [float(v) * 1000.0 for v in params]
    except (TypeError, ValueError):
        values = []
    if len(values) < 6:
        raise RuntimeError("SOLIDWORKS made the axis but its position can't be read.")
    a, b = values[:3], values[3:6]
    axis = _unit([q - p for p, q in zip(a, b, strict=True)], "axis")
    asked = _unit([e - s for s, e in zip(start_mm, end_mm, strict=True)], "asked")
    parallel = abs(sum(x * y for x, y in zip(axis, asked, strict=True)))
    for point in (start_mm, end_mm):
        offset = [p - q for p, q in zip(point, a, strict=True)]
        along = sum(o * u for o, u in zip(offset, axis, strict=True))
        gap = math.sqrt(max(sum(o * o for o in offset) - along * along, 0.0))
        if gap > ON_AXIS_MM or parallel < 1 - 1e-9:
            raise RuntimeError(
                f"SOLIDWORKS put the axis through {_round(a)} along "
                f"{_round(axis, 6)}, not through {_round(start_mm)} along "
                f"{_round(asked, 6)}."
            )
    return {
        "through_mm": _round(start_mm),
        "direction": _round(asked, 6),
        "start_mm": _round(a),
        "end_mm": _round(b),
    }


def _round(values: list[float], digits: int = 4) -> list[float]:
    return [round(v, digits) + 0.0 for v in values]


# ---- COM side ---------------------------------------------------------------------


async def create_axis_through(
    adapter: Any, start_mm: list[float], end_mm: list[float]
) -> Any:
    """Draw the line in a hidden 3D sketch and build the axis along it."""
    from ..base import AdapterResult, AdapterResultStatus
    from .com_utils import flag

    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")
    opened = await adapter.create_3d_sketch()
    if not opened.is_success:
        return opened
    sketch = str(opened.data)
    line = await adapter.add_3d_line(start_mm, end_mm)
    closed = await adapter.exit_sketch()
    if not line.is_success or not closed.is_success:
        await adapter.delete_feature(sketch)
        return line if not line.is_success else closed
    segment = f"{line.data['segment_name']}@{sketch}"

    def _axis() -> dict[str, Any]:
        from .component_patterns import _null

        model = adapter.currentModel
        flag(
            adapter,
            model,
            "ClearSelection2",
            "InsertAxis2",
            "FeatureByPositionReverse",
            "BlankSketch",
        )
        adapter._attempt(lambda: model.ClearSelection2(True))
        picked = adapter._attempt(
            lambda: model.Extension.SelectByID2(
                segment, "EXTSKETCHSEGMENT", 0, 0, 0, False, 0, _null(), 0
            ),
            default=False,
        )
        if not picked:
            raise RuntimeError(f"SOLIDWORKS did not select {segment} for the axis.")
        adapter._attempt(lambda: model.InsertAxis2(True))
        newest = adapter._attempt(lambda: model.FeatureByPositionReverse(0))
        flag(adapter, newest, "GetTypeName2", "GetSpecificFeature2", "Select2")
        kind = adapter._attempt(lambda: newest.GetTypeName2(), default=None)
        if kind != "RefAxis":
            raise RuntimeError("SOLIDWORKS made no axis from the sketch line.")
        name = str(adapter._attempt(lambda: newest.Name, default="") or "")
        axis = adapter._attempt(lambda: newest.GetSpecificFeature2())
        flag(adapter, axis, "GetRefAxisParams")
        shown = read_back(
            adapter._attempt(lambda: axis.GetRefAxisParams()), start_mm, end_mm
        )
        # The sketch only carries the line: hide it, the axis stays.
        holder = adapter._attempt(lambda: model.FeatureByPositionReverse(1))
        flag(adapter, holder, "Select2")
        adapter._attempt(lambda: model.ClearSelection2(True))
        if adapter._attempt(lambda: holder.Select2(False, 0), default=False):
            adapter._attempt(lambda: model.BlankSketch())
        adapter._attempt(lambda: model.ClearSelection2(True))
        return {"name": name or None, "reference": "line", "sketch": sketch, **shown}

    result = adapter._handle_com_operation("create_axis", _axis)
    if not result.is_success:
        await adapter.delete_feature(sketch)
    return result
