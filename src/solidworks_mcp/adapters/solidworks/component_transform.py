"""Place and read back an assembly component's position and rotation.

Checked live on SOLIDWORKS 2025 (COM pitfall #116):

- ``IAssemblyDoc.AddComponent4/5(path, ..., x, y, z)`` puts the centre of the
  part's bounding box at ``(x, y, z)``, not the part's origin: a 40 x 30 x 20
  block drawn from its origin, inserted at (100, 0, 0) mm, had its origin at
  (80, -15, -10).
- ``IComponent2.Transform2`` is a ``MathTransform`` whose ``ArrayData`` holds
  a 3x3 rotation (row by row), a translation in metres and a scale.
  SOLIDWORKS transforms a row vector, ``p' = p R + t``, so the rows of ``R``
  are where the part's X, Y and Z axes point: the usual column-vector
  rotation matrix, transposed.
- Setting ``Transform2`` to an ``IMathUtility.CreateTransform`` result moves
  the component, the fixed first component too. Mates win at the next
  rebuild, so a mated component can end up where its mates hold it.

Rotation angles here are degrees about the assembly's X, then Y, then Z axes
(``R = Rz Ry Rx`` on column vectors).
"""

from __future__ import annotations

import math
from typing import Any

ANCHORS = ("center", "origin")
#: Position tolerance (mm) and rotation tolerance (matrix entries) for
#: "moved as asked".
_POSITION_TOL_MM = 1e-3
_ROTATION_TOL = 1e-6

Matrix = list[list[float]]

# ---- pure helpers ------------------------------------------------------------------


def _clean(value: float, digits: int = 6) -> float:
    """``value`` rounded, without a negative zero."""
    return round(value, digits) + 0.0


def rotation_request(rotation: Any) -> list[float] | None:
    """``[rx, ry, rz]`` in degrees, or ``None`` for no rotation given.

    Raises:
        ValueError: Unless three numbers.
    """
    if rotation is None:
        return None
    if not isinstance(rotation, (list, tuple)) or len(rotation) != 3:
        raise ValueError("rotation must be [rx, ry, rz] in degrees.")
    try:
        return [float(a) for a in rotation]
    except (TypeError, ValueError):
        raise ValueError("rotation must be [rx, ry, rz] in degrees.") from None


def anchor_request(anchor: Any) -> str:
    """The anchor, ``center`` or ``origin`` (case ignored).

    Raises:
        ValueError: For anything else.
    """
    value = str(anchor or "center").strip().lower()
    if value == "centre":
        value = "center"
    if value not in ANCHORS:
        raise ValueError(
            f"anchor must be one of {', '.join(ANCHORS)} (got {anchor!r})."
        )
    return value


def position_request(position: Any) -> list[float] | None:
    """``[x, y, z]`` in mm, or ``None`` to keep the current position.

    Raises:
        ValueError: Unless three numbers.
    """
    if position is None:
        return None
    if not isinstance(position, (list, tuple)) or len(position) != 3:
        raise ValueError("position must be [x, y, z] in mm.")
    try:
        return [float(c) for c in position]
    except (TypeError, ValueError):
        raise ValueError("position must be [x, y, z] in mm.") from None


def rotation_matrix(degrees: list[float]) -> Matrix:
    """``Rz Ry Rx`` (column vectors) for angles in degrees about X, Y, Z."""
    rx, ry, rz = (math.radians(a) for a in degrees)
    cx, sx, cy, sy, cz, sz = (
        math.cos(rx),
        math.sin(rx),
        math.cos(ry),
        math.sin(ry),
        math.cos(rz),
        math.sin(rz),
    )
    return [
        [cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx],
        [sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx],
        [-sy, cy * sx, cy * cx],
    ]


def angles(matrix: Matrix) -> list[float]:
    """``[rx, ry, rz]`` in degrees for a ``Rz Ry Rx`` rotation matrix."""
    sy = max(-1.0, min(1.0, -matrix[2][0]))
    ry = math.asin(sy)
    if abs(math.cos(ry)) > 1e-9:
        rx = math.atan2(matrix[2][1], matrix[2][2])
        rz = math.atan2(matrix[1][0], matrix[0][0])
    else:  # gimbal lock: put it all in rz
        rx = 0.0
        rz = math.atan2(-matrix[0][1], matrix[1][1])
    return [_clean(math.degrees(a)) for a in (rx, ry, rz)]


def apply(matrix: Matrix, point: list[float]) -> list[float]:
    """``matrix`` times the column vector ``point``."""
    return [sum(matrix[i][j] * point[j] for j in range(3)) for i in range(3)]


def to_array(matrix: Matrix, origin_mm: list[float]) -> list[float]:
    """The 16 ``ArrayData`` values for ``matrix`` with the origin at ``origin_mm``."""
    rows = [matrix[j][i] for i in range(3) for j in range(3)]  # transposed
    return [*rows, *(c / 1000.0 for c in origin_mm), 1.0, 0.0, 0.0, 0.0]


def from_array(data: Any) -> tuple[Matrix, list[float]]:
    """The rotation matrix and origin (mm) in ``ArrayData``.

    Raises:
        ValueError: When the placement is unreadable.
    """
    try:
        values = [float(v) for v in data]
    except (TypeError, ValueError):
        raise ValueError("The component's placement could not be read.") from None
    if len(values) < 12:
        raise ValueError("The component's placement could not be read.")
    matrix = [[values[j * 3 + i] for j in range(3)] for i in range(3)]
    return matrix, [values[9 + k] * 1000.0 for k in range(3)]


def describe(
    matrix: Matrix, origin_mm: list[float], center_part_mm: list[float] | None
) -> dict[str, Any]:
    """A placement as the tools report it."""
    center = None
    if center_part_mm is not None:
        moved = apply(matrix, center_part_mm)
        center = [_clean(moved[k] + origin_mm[k], 4) for k in range(3)]
    return {
        "origin_mm": [_clean(c, 4) for c in origin_mm],
        "center_mm": center,
        "rotation_deg": angles(matrix),
        "axes": {
            name: [_clean(matrix[k][i]) for k in range(3)]
            for i, name in enumerate(("x", "y", "z"))
        },
    }


def placement(
    target_mm: list[float],
    matrix: Matrix,
    anchor: str,
    center_part_mm: list[float] | None,
) -> list[float]:
    """Where the origin goes so the anchor point lands on ``target_mm``.

    Raises:
        ValueError: When anchoring on the centre and it is unknown.
    """
    if anchor == "origin":
        return list(target_mm)
    if center_part_mm is None:
        raise ValueError(
            "The component's bounding-box centre could not be read; use "
            "anchor 'origin'."
        )
    moved = apply(matrix, center_part_mm)
    return [target_mm[k] - moved[k] for k in range(3)]


def same_place(
    asked: tuple[Matrix, list[float]], got: tuple[Matrix, list[float]]
) -> bool:
    """Whether two placements agree within the tolerances."""
    (m1, o1), (m2, o2) = asked, got
    return all(abs(o1[k] - o2[k]) <= _POSITION_TOL_MM for k in range(3)) and all(
        abs(m1[i][j] - m2[i][j]) <= _ROTATION_TOL for i in range(3) for j in range(3)
    )


# ---- COM side ---------------------------------------------------------------------


def read_placement(adapter: Any, component: Any) -> tuple[Matrix, list[float]]:
    """A component's rotation matrix and origin (mm).

    Raises:
        ValueError: When the placement is unreadable.
    """
    transform = adapter._attempt(lambda: component.Transform2, default=None)
    data = adapter._attempt(lambda: transform.ArrayData, default=None)
    return from_array(data)


def part_center(adapter: Any, component: Any) -> list[float] | None:
    """The centre (mm) of the component's bounding box in its own coordinates."""
    from .com_utils import flag
    from .io import _sw_type_info

    flag(adapter, component, "GetModelDoc2")
    doc = adapter._attempt(lambda: component.GetModelDoc2(), default=None)
    if doc is None:
        return None
    model = _sw_type_info.flagged(doc, "IModelDoc2")
    flag(adapter, model, "GetType")
    kind = adapter._attempt(lambda: model.GetType(), default=None)
    if kind == 1:
        part = _sw_type_info.flagged(doc, "IPartDoc")
        flag(adapter, part, "GetPartBox")
        box = adapter._attempt(lambda: part.GetPartBox(True), default=None)
    elif kind == 2:
        assembly = _sw_type_info.flagged(doc, "IAssemblyDoc")
        flag(adapter, assembly, "GetBox")
        box = adapter._attempt(lambda: assembly.GetBox(0), default=None)
    else:
        return None
    try:
        values = [float(v) for v in box]
    except (TypeError, ValueError):
        return None
    if len(values) < 6:
        return None
    return [(values[k] + values[k + 3]) * 500.0 for k in range(3)]


def write_placement(
    adapter: Any,
    component: Any,
    matrix: Matrix,
    origin_mm: list[float],
    *,
    rebuild: bool = True,
) -> None:
    """Set the component's ``Transform2`` and rebuild the assembly."""
    from .com_utils import flag
    from .io import _sw_type_info
    from .simulation import _variant

    maths = adapter.swApp.GetMathUtility()
    flag(adapter, maths, "CreateTransform")
    transform = maths.CreateTransform(_variant("doubles", to_array(matrix, origin_mm)))
    if transform is None:
        raise RuntimeError("SOLIDWORKS would not make the placement transform.")
    component.Transform2 = transform
    if not rebuild:
        return
    model = _sw_type_info.flagged(adapter.currentModel, "IModelDoc2")
    adapter._attempt(lambda: model.EditRebuild3(), default=None)


def is_fixed(adapter: Any, component: Any) -> bool | None:
    """Whether the component is fixed in place (``None`` when unreadable)."""
    from .com_utils import flag

    flag(adapter, component, "IsFixed")
    value = adapter._attempt(lambda: component.IsFixed(), default=None)
    return None if value is None else bool(value)


def report(
    adapter: Any, name: str, component: Any, center: list[float] | None
) -> dict[str, Any]:
    """The component's placement, as the tools return it."""
    matrix, origin = read_placement(adapter, component)
    return {
        "component": name,
        **describe(matrix, origin, center),
        "fixed": is_fixed(adapter, component),
    }


def place(
    adapter: Any,
    name: str,
    component: Any,
    position_mm: list[float] | None,
    rotation_deg: list[float] | None,
    anchor: str,
    center: list[float] | None,
) -> dict[str, Any]:
    """Move ``component`` and report where it ended up.

    ``position_mm`` ``None`` keeps the anchor point where it is;
    ``rotation_deg`` ``None`` keeps the rotation.
    """
    before_matrix, before_origin = read_placement(adapter, component)
    before = describe(before_matrix, before_origin, center)
    matrix = before_matrix if rotation_deg is None else rotation_matrix(rotation_deg)
    if position_mm is None:
        key = "center_mm" if anchor == "center" else "origin_mm"
        position_mm = before[key] if before[key] is not None else before_origin
    origin = placement(position_mm, matrix, anchor, center)
    write_placement(adapter, component, matrix, origin)
    after = report(adapter, name, component, center)
    got = read_placement(adapter, component)
    moved = same_place((matrix, origin), got)
    result = {
        **after,
        "anchor": anchor,
        "asked": {
            "position_mm": [_clean(c, 4) for c in position_mm],
            "rotation_deg": None if rotation_deg is None else list(rotation_deg),
        },
        "before": before,
        "moved_as_asked": moved,
    }
    if not moved:
        result["note"] = (
            "The component is not where it was asked to go: its mates hold "
            "it. Delete or edit the mates (list_mates) to move it."
        )
    return result


class SolidWorksComponentTransformMixin:
    """Read and set where an assembly component sits."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    def _component_named(self, name: str) -> tuple[str, Any]:
        """The ``IComponent2`` called ``name`` (case ignored) in the active assembly.

        Raises:
            LookupError: Naming the assembly's components.
        """
        from .component_mass import pick
        from .io import _component_pairs, _sw_type_info

        asm = _sw_type_info.flagged(self.currentModel, "IAssemblyDoc")
        pairs = [(n, c) for n, c in _component_pairs(self, asm) if c is not None]
        real = pick([n for n, _ in pairs], [name])[0]
        return real, _sw_type_info.flagged(dict(pairs)[real], "IComponent2")

    def _assembly_guard(self, tool: str) -> Any:
        """An error result unless an assembly is active."""
        from ..base import AdapterResult, AdapterResultStatus
        from .io import _doc_type
        from .simulation import _invalid

        if not self.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if _doc_type(self) != 2:
            return _invalid(f"{tool} needs an active assembly.")
        return None

    async def get_component_transform(self, component: str) -> Any:
        """See ``SolidWorksAdapter.get_component_transform``."""
        from .com_utils import run_clean
        from .simulation import _invalid

        if not str(component or "").strip():
            return _invalid("component is required.")
        guard = self._assembly_guard("get_component_transform")
        if guard is not None:
            return guard

        def _read() -> dict[str, Any]:
            name, comp = self._component_named(component.strip())
            return report(self, name, comp, part_center(self, comp))

        return run_clean(self, "get_component_transform", _read)

    async def set_component_transform(
        self,
        component: str,
        position_mm: list[float] | None = None,
        rotation_deg: list[float] | None = None,
        anchor: str = "center",
    ) -> Any:
        """See ``SolidWorksAdapter.set_component_transform``."""
        from .com_utils import run_clean
        from .simulation import _invalid

        try:
            position = position_request(position_mm)
            rotation = rotation_request(rotation_deg)
            anchor = anchor_request(anchor)
        except ValueError as exc:
            return _invalid(str(exc))
        if not str(component or "").strip():
            return _invalid("component is required.")
        if position is None and rotation is None:
            return _invalid("Give position_mm, rotation_deg or both.")
        guard = self._assembly_guard("set_component_transform")
        if guard is not None:
            return guard

        def _set() -> dict[str, Any]:
            name, comp = self._component_named(component.strip())
            center = part_center(self, comp)
            return place(self, name, comp, position, rotation, anchor, center)

        return run_clean(self, "set_component_transform", _set)
