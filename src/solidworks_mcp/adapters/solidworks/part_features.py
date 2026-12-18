"""Part features: shell, draft and rib (add-part-features).

Measured live on SOLIDWORKS 2025 (``spikes/features/probe_part_features.py``;
``com-api-pitfalls.md`` #58):

* Shell: the faces to remove selected at mark 0, then
  ``IModelDoc2.InsertFeatureShell(thickness_m, outward)``. It returns
  nothing, so the new feature and the volume change are what prove it.
* Draft: the neutral face or plane at mark 1, the faces to draft at mark 2,
  then ``IFeatureManager.InsertMultiFaceDraft(angle_rad, flip, False, 0,
  False, False)``. ``flip`` False widened a block upwards from its bottom
  face; the volume change says which way it went.
* Rib: the sketch selected at mark 0, then ``IFeatureManager.InsertRib(
  both_sides, False, thickness_m, 0, reverse_material, False, False, 0,
  normal_to_sketch, False)``. It returns nothing either.
* Hole Wizard (ISO): the face picked at the first centre with
  ``SelectByID2("", "FACE", x, y, z, ..., mark 0)``, then ``HoleWizard5``.
  A tapped hole needs ``Value1`` (thread depth) and ``Value6`` (drill angle)
  and its cosmetic thread set afterwards with ``ModifyDefinition``; a blind
  simple hole needs ``Value2`` (drill angle). Extra centres are points added
  to the hole's position sketch (its first sub-feature).
* Cosmetic thread: the circular edge at mark 0, then
  ``InsertCosmeticThread3(8, "Machine Threads", size, minor, 0, length, "")``.
* Combine: ``InsertCombineFeature(code, main, bodies)``, 15903 add, 15902
  subtract, 15901 common. Subtract takes the main body and the others;
  add and common need a null main body and every body in the array.
* Split: the plane at mark 1, ``PreSplitBody()`` gives the pieces, then
  ``PostSplitBody2(pieces, False, origins, paths, "")`` with one null origin
  and one empty path per piece (empty arrays split nothing).
* Linear pattern: the seed features at mark 4, direction 1 at mark 1 and
  direction 2 at mark 2, then ``FeatureLinearPattern5`` with ``DName`` empty
  for an edge, the plane's or axis's name otherwise. Patterns of cuts work.
  A reference axis can point the "wrong" way, putting the instances off the
  part: the pattern then changes nothing and ``reverse`` is the fix.

Every feature is judged by what it changed: one that changes neither the
volume nor the body count is deleted and reported as an error.

The module has two halves: pure helpers (validation, payloads; no COM,
unit-tested directly) and the COM side (the mixin).
"""

from __future__ import annotations

import math
from typing import Any

#: The smallest volume change that counts as a change, mm3.
VOLUME_TOLERANCE_MM3 = 1e-3
#: Rib directions: along the sketch plane, or normal to it.
RIB_DIRECTIONS = ("parallel", "normal")
_FACE_MARK, _NEUTRAL_MARK, _DRAFT_MARK = 0, 1, 2
_SEED_MARK, _DIR1_MARK, _DIR2_MARK = 4, 1, 2
#: The most instances one direction may have.
MAX_PATTERN_COUNT = 1000


# ---- pure helpers -----------------------------------------------------------------


def positive(value: Any, label: str) -> float:
    """``value`` as a positive float; raises ``ValueError`` otherwise."""
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise ValueError(f"{label} must be a positive number (got {value!r}).")
    return float(value)


def is_point(item: Any) -> bool:
    """True for an ``[x, y, z]`` list of three finite numbers."""
    return (
        isinstance(item, (list, tuple))
        and len(item) == 3
        and all(
            isinstance(c, (int, float)) and not isinstance(c, bool) and math.isfinite(c)
            for c in item
        )
    )


def face_items(faces: Any, label: str, allow_empty: bool = False) -> list[Any]:
    """Validated face items: ``face_id`` strings or ``[x, y, z]`` mm points.

    Raises:
        ValueError: For a non-list, an empty list (unless allowed) or an item
            that is neither form.
    """
    if faces is None and allow_empty:
        return []
    if not isinstance(faces, (list, tuple)) or (not faces and not allow_empty):
        raise ValueError(
            f"{label} must be a non-empty list of face_ids (from list_faces) or "
            "[x, y, z] points in mm."
        )
    items: list[Any] = []
    for item in faces:
        if isinstance(item, str) and item.strip():
            items.append(item.strip())
        elif is_point(item):
            items.append([float(c) for c in item])
        else:
            raise ValueError(
                f"Face {item!r} in {label} is neither a face_id from list_faces "
                "nor an [x, y, z] point in mm."
            )
    return items


def neutral_reference(value: Any) -> tuple[str, Any]:
    """``("face", item)`` for a face id or point, ``("plane", name)`` otherwise.

    Face ids carry a ``prefix:`` (``pr1:`` live, ``mock:`` in the mock);
    plane names have no colon.

    Raises:
        ValueError: For anything else.
    """
    if is_point(value):
        return "face", [float(c) for c in value]
    if isinstance(value, str) and value.strip():
        text = value.strip()
        return ("face", text) if ":" in text else ("plane", text)
    raise ValueError(
        "neutral must be a planar face (a face_id or an [x, y, z] point in mm) or "
        f"a reference plane's name (got {value!r})."
    )


def normalize_draft_angle(value: Any) -> float:
    """A draft angle in degrees, 0 < angle < 90."""
    angle = positive(value, "angle_deg")
    if angle >= 90:
        raise ValueError(f"angle_deg must be below 90 (got {value!r}).")
    return angle


def normalize_rib_direction(value: Any) -> str:
    """``parallel`` (default) or ``normal``."""
    text = str(value).strip().lower() if value is not None else "parallel"
    if text not in RIB_DIRECTIONS:
        raise ValueError(f"direction must be 'parallel' or 'normal' (got {value!r}).")
    return text


def feature_names(features: Any) -> list[str]:
    """Stripped, non-empty feature names (at least one)."""
    names = (
        [str(n).strip() for n in features if isinstance(n, str) and n.strip()]
        if isinstance(features, (list, tuple))
        else []
    )
    if not names or len(names) != len(features):
        raise ValueError(
            "features must be a non-empty list of feature names as the tree shows "
            f"them, e.g. ['Cut-Extrude1'] (got {features!r})."
        )
    return names


def pattern_count(value: Any, label: str) -> int:
    """A pattern count: a whole number from 2 to ``MAX_PATTERN_COUNT``."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 2:
        raise ValueError(
            f"{label} must be a whole number of at least 2, the seed included "
            f"(got {value!r})."
        )
    if value > MAX_PATTERN_COUNT:
        raise ValueError(f"{label} must be at most {MAX_PATTERN_COUNT} (got {value}).")
    return int(value)


def pattern_direction(value: Any, label: str) -> tuple[str, Any]:
    """``("edge", [x, y, z])`` for a point on an edge, ``("name", text)`` else."""
    if is_point(value):
        return "edge", [float(c) for c in value]
    if isinstance(value, str) and value.strip():
        return "name", value.strip()
    raise ValueError(
        f"{label} must be a point [x, y, z] (mm) on a straight edge, or a "
        f"reference axis's or plane's name (got {value!r})."
    )


def normalize_pattern(
    features: Any,
    direction: Any,
    count: Any,
    spacing_mm: Any,
    direction2: Any = None,
    count2: Any = None,
    spacing2_mm: Any = None,
) -> dict[str, Any]:
    """Check a ``pattern_linear`` request; the second direction all or nothing."""
    request: dict[str, Any] = {
        "features": feature_names(features),
        "direction": pattern_direction(direction, "direction"),
        "count": pattern_count(count, "count"),
        "spacing_mm": positive(spacing_mm, "spacing_mm"),
        "direction2": None,
        "count2": 1,
        "spacing2_mm": None,
    }
    given = [v is not None for v in (direction2, count2, spacing2_mm)]
    if any(given) and not all(given):
        raise ValueError(
            "A second direction needs direction2, count2 and spacing2_mm together."
        )
    if all(given):
        request["direction2"] = pattern_direction(direction2, "direction2")
        request["count2"] = pattern_count(count2, "count2")
        request["spacing2_mm"] = positive(spacing2_mm, "spacing2_mm")
    return request


# ---- holes and threads (pure) ------------------------------------------------------

#: ``swWzdGeneralHoleTypes_e`` for each hole type.
HOLE_TYPES = {"simple": 2, "counterbore": 0, "countersink": 1, "tapped": 4}
#: ``swWzdHoleStandardFastenerTypes_e`` (ISO) for each hole type.
ISO_FASTENERS = {"simple": 143, "counterbore": 139, "countersink": 141, "tapped": 147}
#: ``swWzdHoleStandards_e.swStandardISO``.
ISO_STANDARD = 8
#: The end conditions checked live for each hole type.
HOLE_ENDS = {
    "simple": ("through_all", "blind"),
    "counterbore": ("through_all",),
    "countersink": ("through_all",),
    "tapped": ("blind",),
}
#: ISO metric coarse pitches, mm.
ISO_PITCH = {
    "M1.6": 0.35, "M2": 0.4, "M2.5": 0.45, "M3": 0.5, "M4": 0.7, "M5": 0.8,
    "M6": 1.0, "M8": 1.25, "M10": 1.5, "M12": 1.75, "M14": 2.0, "M16": 2.0,
    "M20": 2.5, "M24": 3.0, "M30": 3.5,
}  # fmt: skip
#: ISO 273 medium clearance holes, mm.
ISO_CLEARANCE = {
    "M1.6": 1.8, "M2": 2.4, "M2.5": 2.9, "M3": 3.4, "M4": 4.5, "M5": 5.5,
    "M6": 6.6, "M8": 9.0, "M10": 11.0, "M12": 13.5, "M14": 15.5, "M16": 17.5,
    "M20": 22.0, "M24": 26.0, "M30": 33.0,
}  # fmt: skip
#: The drill point angle, degrees.
DRILL_ANGLE_DEG = 118.0
#: Most centres one hole call takes.
MAX_HOLE_POINTS = 50


def iso_size(value: Any) -> str:
    """An ISO metric size such as ``M6`` (case and spaces ignored).

    Raises:
        ValueError: Listing the sizes offered.
    """
    text = str(value).strip().upper().replace(" ", "") if value is not None else ""
    if text.startswith("M") and "X" in text:
        text = text.split("X", 1)[0]
    if text not in ISO_PITCH:
        raise ValueError(
            f"size must be an ISO metric size: {', '.join(ISO_PITCH)} (got {value!r})."
        )
    return text


def hole_points(points: Any) -> list[list[float]]:
    """1 to ``MAX_HOLE_POINTS`` hole centres, ``[x, y, z]`` mm."""
    if not isinstance(points, (list, tuple)) or not points:
        raise ValueError(
            "points must be a non-empty list of [x, y, z] hole centres in mm, on "
            "one planar face."
        )
    if len(points) > MAX_HOLE_POINTS:
        raise ValueError(
            f"points takes at most {MAX_HOLE_POINTS} hole centres (got {len(points)})."
        )
    if not all(is_point(pt) for pt in points):
        raise ValueError("Each hole centre must be an [x, y, z] point in mm.")
    return [[float(c) for c in pt] for pt in points]


def normalize_hole(
    points: Any,
    hole_type: Any,
    size: Any,
    diameter_mm: Any,
    end: Any,
    depth_mm: Any,
    thread_depth_mm: Any,
) -> dict[str, Any]:
    """Check an ``add_hole`` request and work out the ``HoleWizard5`` inputs.

    Returns:
        dict: ``points``, ``hole_type``, ``size``, ``end`` and the call's
        ``wizard`` arguments (``type``, ``fastener``, ``size``, ``end``,
        ``diameter_m``, ``depth_m``, ``values``), plus what was asked
        (``diameter_mm``, ``depth_mm``, ``thread_depth_mm``).

    Raises:
        ValueError: With a sentence saying what is wrong.
    """
    kind = str(hole_type).strip().lower() if hole_type is not None else "simple"
    if kind not in HOLE_TYPES:
        raise ValueError(
            f"hole_type must be one of {', '.join(HOLE_TYPES)} (got {hole_type!r})."
        )
    centres = hole_points(points)
    how = str(end).strip().lower() if end is not None else HOLE_ENDS[kind][0]
    if how not in HOLE_ENDS[kind]:
        raise ValueError(
            f"A {kind} hole takes end {' or '.join(repr(e) for e in HOLE_ENDS[kind])} "
            f"(got {end!r})."
        )
    depth = positive(depth_mm, "depth_mm") if how == "blind" else None
    values = [0.0] * 12
    angle = math.radians(DRILL_ANGLE_DEG)
    thread = None
    if kind == "simple":
        if size is not None:
            raise ValueError("A simple hole takes diameter_mm, not size.")
        diameter = positive(diameter_mm, "diameter_mm")
        name = f"Ø{diameter:.1f}"
        label = name
        if how == "blind":
            values[1] = angle
    else:
        if diameter_mm is not None:
            raise ValueError(f"A {kind} hole takes size (e.g. 'M6'), not diameter_mm.")
        label = iso_size(size)
        nominal = float(label[1:])
        if kind == "tapped":
            assert depth is not None
            diameter = nominal - ISO_PITCH[label]
            pitch = ISO_PITCH[label]
            # Live: a thread as deep as the hole built a feature that cut
            # nothing; the probe's 10 mm thread in a 12 mm hole worked.
            thread = (
                positive(thread_depth_mm, "thread_depth_mm")
                if thread_depth_mm is not None
                else round(min(2 * nominal, depth - 2 * pitch), 4)
            )
            if thread >= depth or thread <= 0:
                raise ValueError(
                    f"thread_depth_mm {thread} must be shallower than the hole "
                    f"({depth} mm deep): the tap drill goes past the thread. Give a "
                    "deeper hole or a shorter thread."
                )
            name = f"{label}x{ISO_PITCH[label]:.1f}"
            values[0] = thread / 1000.0
            values[5] = angle
        else:
            diameter = ISO_CLEARANCE[label]
            name = label
    if thread_depth_mm is not None and kind != "tapped":
        raise ValueError("thread_depth_mm applies to a tapped hole.")
    return {
        "points": centres,
        "hole_type": kind,
        "size": label,
        "end": how,
        "diameter_mm": round(diameter, 4),
        "depth_mm": depth,
        "thread_depth_mm": thread,
        "wizard": {
            "type": HOLE_TYPES[kind],
            "fastener": ISO_FASTENERS[kind],
            "size": name,
            "end": 0 if how == "blind" else 1,
            "diameter_m": diameter / 1000.0,
            "depth_m": (depth or 0.0) / 1000.0,
            "values": values,
        },
    }


#: ``IWizardHoleFeatureData2`` lengths read back, as reply keys (mm).
_HOLE_READ_BACK = {
    "ThruHoleDiameter": "diameter_mm",
    "ThruHoleDepth": "depth_mm",
    "TapDrillDiameter": "tap_drill_diameter_mm",
    "TapDrillDepth": "tap_drill_depth_mm",
    "ThreadDiameter": "thread_diameter_mm",
    "ThreadDepth": "thread_depth_mm",
    "CounterBoreDiameter": "counterbore_diameter_mm",
    "CounterBoreDepth": "counterbore_depth_mm",
    "CounterSinkDiameter": "countersink_diameter_mm",
}


def hole_read_back(raw: dict[str, Any]) -> dict[str, Any]:
    """The non-zero lengths SOLIDWORKS holds, in mm, plus angles in degrees."""
    out: dict[str, Any] = {}
    for key, name in _HOLE_READ_BACK.items():
        try:
            value = float(raw.get(key) or 0.0)
        except (TypeError, ValueError):
            continue
        if value > 0:
            out[name] = round(value * 1000.0, 4)
    for key, name in (
        ("CounterSinkAngle", "countersink_angle_deg"),
        ("DrillAngle", "drill_angle_deg"),
    ):
        try:
            value = float(raw.get(key) or 0.0)
        except (TypeError, ValueError):
            continue
        if value > 0:
            out[name] = round(math.degrees(value), 3)
    return out


def thread_minor_mm(size: str) -> float:
    """An ISO thread's basic minor diameter, D - 1.0825 P (mm)."""
    return round(float(size[1:]) - 1.0825 * ISO_PITCH[size], 4)


# ---- combining and splitting bodies (pure) -----------------------------------------

#: ``swBodyOperationType_e`` for each operation.
COMBINE_OPERATIONS = {"add": 15903, "subtract": 15902, "common": 15901}


def normalize_combine(operation: Any, bodies: Any, main_body: Any) -> dict[str, Any]:
    """Check a ``combine_bodies`` request.

    Returns:
        dict: ``operation``, ``code``, ``bodies`` (points) and ``main_body``
        (a point, for ``subtract``; None otherwise).

    Raises:
        ValueError: With a sentence saying what is wrong.
    """
    op = str(operation).strip().lower() if operation is not None else ""
    if op not in COMBINE_OPERATIONS:
        raise ValueError(
            f"operation must be one of {', '.join(COMBINE_OPERATIONS)} (got {operation!r})."
        )
    if not isinstance(bodies, (list, tuple)) or not all(is_point(b) for b in bodies):
        raise ValueError(
            "bodies must be a list of [x, y, z] points (mm), one on a face of each body."
        )
    points = [[float(c) for c in b] for b in bodies]
    if op == "subtract":
        if not is_point(main_body):
            raise ValueError(
                "subtract needs main_body: a point (mm) on the body to keep, and "
                "bodies: points on the bodies to take away from it."
            )
        if not points:
            raise ValueError("subtract needs at least one body to take away.")
        main = [float(c) for c in main_body]
    else:
        if main_body is not None:
            raise ValueError(f"main_body applies to subtract; {op} takes only bodies.")
        if len(points) < 2:
            raise ValueError(f"{op} needs at least two bodies.")
        main = None
    return {
        "operation": op,
        "code": COMBINE_OPERATIONS[op],
        "bodies": points,
        "main_body": main,
    }


def plane_name(value: Any) -> str:
    """A reference plane's name, stripped."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            f"plane must be a reference plane's name, e.g. 'Right Plane' (got {value!r})."
        )
    return value.strip()


def check_shell_thickness(thickness_mm: float, box_size_mm: Any) -> None:
    """Refuse a wall at least half the part's smallest size."""
    try:
        smallest = min(float(c) for c in box_size_mm)
    except (TypeError, ValueError):
        return
    if 2 * thickness_mm >= smallest:
        raise ValueError(
            f"thickness_mm {thickness_mm} leaves no hollow: the part is only "
            f"{round(smallest, 3)} mm across at its thinnest. Give a thinner wall."
        )


def changed(before: dict[str, Any], after: dict[str, Any]) -> bool:
    """True when the volume or the body count moved."""
    count = before.get("body_count") != after.get("body_count")
    v0, v1 = before.get("volume_mm3"), after.get("volume_mm3")
    if v0 is None or v1 is None:
        return count or v0 != v1
    return count or abs(v1 - v0) > VOLUME_TOLERANCE_MM3


def no_change_message(feature: str, hint: str) -> str:
    """The error for a feature SOLIDWORKS built that changed nothing."""
    return (
        f"SOLIDWORKS built {feature} but it changed neither the volume nor the "
        f"body count, so it was deleted. {hint}"
    )


def change_payload(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Volume and body count before and after, for the reply."""
    v0, v1 = before.get("volume_mm3"), after.get("volume_mm3")
    return {
        "volume_before_mm3": v0,
        "volume_after_mm3": v1,
        "volume_delta_mm3": (
            None if v0 is None or v1 is None else round(v1 - v0, 4) + 0.0
        ),
        "body_count_before": before.get("body_count"),
        "body_count_after": after.get("body_count"),
    }


# ---- COM side ---------------------------------------------------------------------


def snapshot(adapter: Any) -> dict[str, Any]:
    """Volume (mm3), solid body count and bounding-box size of the part."""
    from .io import _bodies_volume_mm3, _extreme_point_box, _solid_bodies, _sw_type_info

    part = _sw_type_info.flagged(adapter.currentModel, "IPartDoc")
    bodies = _solid_bodies(adapter, part)
    box = _extreme_point_box(adapter, bodies or []) if bodies else None
    volume = _bodies_volume_mm3(adapter, bodies)
    return {
        "volume_mm3": None if volume is None else round(volume, 4),
        "body_count": None if bodies is None else len(bodies),
        "box_size_mm": box.get("size") if box else None,
    }


def resolve_faces(adapter: Any, items: list[Any]) -> list[Any]:
    """``IFace2`` handles for face ids and points, all or nothing.

    Raises:
        LookupError: Naming the first item that is not a face of the part.
    """
    from .face_selection import FaceEdgeSelector, FaceInspector

    inspector = FaceInspector(adapter)
    selector = FaceEdgeSelector(adapter)
    listed = None
    handles = []
    for item in items:
        if isinstance(item, str):
            handles.append(inspector.resolve(item))
            continue
        if listed is None:
            listed = selector.faces()
        try:
            handles.append(selector.face_at_point(listed, item).handle)
        except LookupError:
            raise LookupError(
                f"Face {item!r} is not a face of the active part (use a face_id "
                "from list_faces or a point on the face, mm)."
            ) from None
    return handles


def select_entities(
    adapter: Any,
    handles: list[Any],
    mark: int,
    append: bool,
    at_mm: list[float] | None = None,
) -> None:
    """Select faces (or edges) under ``mark``, picked at ``at_mm`` when given.

    A selection made from a handle has no pick point, and a feature that
    starts where the entity was picked (a Hole Wizard hole) then starts at
    the model origin's shadow on the face.

    Raises:
        RuntimeError: When one does not select.
    """
    from .com_utils import flag
    from .io import _sw_type_info

    model = _sw_type_info.flagged(adapter.currentModel, "IModelDoc2")
    manager = model.SelectionManager
    flag(adapter, manager, "CreateSelectData")
    data = manager.CreateSelectData()
    data.Mark = mark
    if at_mm is not None:
        data.X, data.Y, data.Z = (c / 1000.0 for c in at_mm)
    for i, handle in enumerate(handles):
        flag(adapter, handle, "Select4")
        if not adapter._attempt(
            lambda h=handle, i=i: h.Select4(append or i > 0, data), default=False
        ):
            adapter._attempt(lambda: model.ClearSelection2(True))
            raise RuntimeError(
                f"Entity {i + 1} of {len(handles)} could not be selected."
            )


def newest_feature(adapter: Any) -> tuple[Any, str | None]:
    """The last feature in the tree and its name."""
    from .io import _sw_type_info

    model = _sw_type_info.flagged(adapter.currentModel, "IModelDoc2")
    feature = adapter._attempt(lambda: model.FeatureByPositionReverse(0))
    name = adapter._attempt(lambda: feature.Name) if feature is not None else None
    return feature, (str(name) if name else None)


def delete_feature(adapter: Any, feature: Any) -> None:
    """Delete a feature (best effort: the error that follows says what happened)."""
    from .io import _sw_type_info

    model = _sw_type_info.flagged(adapter.currentModel, "IModelDoc2")
    adapter._attempt(lambda: model.ClearSelection2(True))
    target = _sw_type_info.flagged(feature, "IFeature")
    if adapter._attempt(lambda: target.Select2(False, 0), default=False):
        adapter._attempt(lambda: model.EditDelete())
        adapter._attempt(lambda: model.EditRebuild3())


def build_feature(adapter: Any, build: Any, hint: str) -> dict[str, Any]:
    """Run ``build`` and judge it by the change it made.

    Returns:
        dict: ``name`` and ``change`` (see :func:`change_payload`), plus
        ``before`` (the snapshot) for the caller's own checks.

    Raises:
        RuntimeError: When no feature appeared, or it changed nothing (it is
            then deleted).
    """
    from .features import _feature_count

    before = snapshot(adapter)
    count_before = _feature_count(adapter)
    build(before)
    feature, name = newest_feature(adapter)
    count_after = _feature_count(adapter)
    if (
        feature is None
        or count_before is None
        or count_after is None
        or count_after <= count_before
    ):
        raise RuntimeError(f"SOLIDWORKS did not build the feature. {hint}")
    after = snapshot(adapter)
    if not changed(before, after):
        delete_feature(adapter, feature)
        raise RuntimeError(no_change_message(name or "the feature", hint))
    return {"name": name, "change": change_payload(before, after), "before": before}


def _select_plane(adapter: Any, name: str, mark: int, append: bool) -> None:
    from .features import _select_named_feature

    if not _select_named_feature(adapter, name, mark, append):
        raise LookupError(f"No reference plane named {name!r}.")


def faces_of_points(adapter: Any, points: list[list[float]]) -> Any:
    """The one planar face all ``points`` lie on.

    Raises:
        LookupError: For a point on no face.
        ValueError: When the points span faces, or the face is not flat.
    """
    from .face_selection import FaceEdgeSelector

    selector = FaceEdgeSelector(adapter)
    listed = selector.faces()
    found = []
    for point in points:
        try:
            found.append(selector.face_at_point(listed, point))
        except LookupError:
            raise LookupError(
                f"Hole centre {point} mm is not on a face of the active part."
            ) from None
    if len({face.index for face in found}) > 1:
        raise ValueError("The hole centres must all lie on one planar face.")
    if not found[0].is_planar:
        raise ValueError("Holes go on a planar face; the centres lie on a curved one.")
    return found[0]


def _to_sketch(adapter: Any, transform: Any, point_mm: list[float]) -> list[float]:
    """A model point (mm) in a sketch's coordinates (m)."""
    from .com_utils import flag
    from .simulation import _variant

    maths = adapter.swApp.GetMathUtility()
    flag(adapter, maths, "CreatePoint")
    created = maths.CreatePoint(_variant("doubles", [c / 1000.0 for c in point_mm]))
    flag(adapter, created, "MultiplyTransform")
    return [float(c) for c in created.MultiplyTransform(transform).ArrayData][:3]


def _to_model(adapter: Any, transform: Any, local: list[float]) -> list[float]:
    """A sketch point (m) back in model coordinates (mm)."""
    from .com_utils import flag
    from .simulation import _variant

    maths = adapter.swApp.GetMathUtility()
    flag(adapter, maths, "CreatePoint")
    flag(adapter, transform, "Inverse")
    created = maths.CreatePoint(_variant("doubles", local))
    flag(adapter, created, "MultiplyTransform")
    back = created.MultiplyTransform(transform.Inverse()).ArrayData
    return [round(float(c) * 1000.0, 4) + 0.0 for c in list(back)[:3]]


def place_hole_points(
    adapter: Any, feature: Any, points: list[list[float]]
) -> list[list[float]]:
    """Set the hole's centres to ``points`` exactly; the centres read back (mm).

    Raises:
        RuntimeError: When the position sketch cannot be read or edited.
    """
    from .com_utils import flag
    from .io import _sw_type_info

    target = _sw_type_info.flagged(feature, "IFeature")
    sub = adapter._attempt(lambda: target.GetFirstSubFeature())
    sketch = (
        adapter._attempt(
            lambda: _sw_type_info.flagged(
                _sw_type_info.flagged(sub, "IFeature").GetSpecificFeature2(), "ISketch"
            )
        )
        if sub is not None
        else None
    )
    existing = (
        adapter._attempt(lambda: list(sketch.GetSketchPoints2() or []), default=[])
        if sketch is not None
        else []
    )
    if sketch is None or not existing:
        raise RuntimeError("The hole's position sketch could not be read.")
    model = _sw_type_info.flagged(adapter.currentModel, "IModelDoc2")
    adapter._attempt(lambda: model.ClearSelection2(True))
    if not adapter._attempt(
        lambda: _sw_type_info.flagged(sub, "IFeature").Select2(False, 0), default=False
    ):
        raise RuntimeError("The hole's position sketch could not be selected.")
    model.EditSketch()
    transform = sketch.ModelToSketchTransform
    manager = _sw_type_info.flagged(model.SketchManager, "ISketchManager")
    flag(adapter, manager, "CreatePoint", "InsertSketch")
    first = _to_sketch(adapter, transform, points[0])
    flag(adapter, existing[0], "SetCoords")
    existing[0].SetCoords(first[0], first[1], 0.0)
    for point in points[1:]:
        local = _to_sketch(adapter, transform, point)
        manager.CreatePoint(local[0], local[1], 0.0)
    manager.InsertSketch(True)
    adapter._attempt(lambda: model.EditRebuild3())
    placed = adapter._attempt(lambda: list(sketch.GetSketchPoints2() or []), default=[])
    return [
        _to_model(adapter, transform, [float(q.X), float(q.Y), 0.0]) for q in placed
    ]


def read_hole(adapter: Any, feature: Any, cosmetic: bool) -> dict[str, Any]:
    """The hole's read-back sizes; a tapped hole's cosmetic thread switched on."""
    from .features import _null_callout
    from .io import _sw_type_info

    target = _sw_type_info.flagged(feature, "IFeature")
    data = adapter._attempt(
        lambda: _sw_type_info.flagged(target.GetDefinition(), "IWizardHoleFeatureData2")
    )
    if data is None:
        return {}
    if cosmetic:
        model = adapter.currentModel
        adapter._attempt(lambda: data.AccessSelections(model, _null_callout()))
        data.CosmeticThreadType = 1  # swCosmeticThreadWithCallout
        if not adapter._attempt(
            lambda: target.ModifyDefinition(data, model, _null_callout()), default=False
        ):
            raise RuntimeError(
                "SOLIDWORKS did not add the tapped hole's cosmetic thread."
            )
        data = _sw_type_info.flagged(target.GetDefinition(), "IWizardHoleFeatureData2")
    keys = [*_HOLE_READ_BACK, "CounterSinkAngle", "DrillAngle", "CosmeticThreadType"]
    raw = {k: adapter._attempt(lambda k=k: getattr(data, k)) for k in keys}
    out = hole_read_back(raw)
    if cosmetic:
        out["cosmetic_thread"] = raw.get("CosmeticThreadType") == 1
    return out


def body_at_point(adapter: Any, point: list[float]) -> tuple[Any, str]:
    """The solid body with a face at ``point`` (mm), and its name.

    Raises:
        LookupError: When the point is on no face of a solid body.
    """
    from .face_selection import FaceEdgeSelector

    selector = FaceEdgeSelector(adapter)
    try:
        face = selector.face_at_point(selector.faces(), point)
    except LookupError:
        raise LookupError(
            f"Body point {point} mm is not on a face of a solid body of the part."
        ) from None
    from .io import _sw_type_info

    body = adapter._attempt(
        lambda: _sw_type_info.flagged(
            _sw_type_info.flagged(face.handle, "IFace2").GetBody(), "IBody2"
        )
    )
    name = adapter._attempt(lambda: body.Name) if body is not None else None
    if body is None or not name:
        raise LookupError(f"The body at {point} mm could not be read.")
    return body, str(name)


def body_volumes(adapter: Any) -> list[dict[str, Any]]:
    """Every solid body's name and volume (mm3)."""
    from .io import _bodies_volume_mm3, _solid_bodies, _sw_type_info

    part = _sw_type_info.flagged(adapter.currentModel, "IPartDoc")
    out = []
    for body in _solid_bodies(adapter, part) or []:
        volume = _bodies_volume_mm3(adapter, [body])
        out.append(
            {
                "name": adapter._attempt(lambda b=body: str(b.Name)),
                "volume_mm3": None if volume is None else round(volume, 4),
            }
        )
    return out


def _select_direction(adapter: Any, kind: str, value: Any, mark: int) -> str:
    """Select a pattern direction under ``mark``; the ``DName`` to pass.

    Raises:
        LookupError: For a point on no edge, or an unknown axis or plane.
        ValueError: For an edge that is not straight.
    """
    from .face_selection import FaceEdgeSelector
    from .features import _select_named_feature
    from .simulation_setup import edge_at_point

    if kind == "edge":
        edge, info = edge_at_point(
            adapter, FaceEdgeSelector(adapter).faces(), value, repr(value)
        )
        if info.get("curve") != "linear":
            raise ValueError(
                f"The edge at {value} mm is {info.get('curve')}, not straight; a "
                "linear pattern runs along a straight edge, an axis or a plane's "
                "normal."
            )
        select_entities(adapter, [edge], mark, True)
        return ""
    if not _select_named_feature(adapter, str(value), mark, True):
        raise LookupError(
            f"No reference axis or plane named {value!r} to pattern along."
        )
    return str(value)


class SolidWorksPartFeaturesMixin:
    """Shell, draft, rib, linear pattern, holes and cosmetic threads."""

    currentModel: Any
    swApp: Any
    _attempt: Any
    _handle_com_operation: Any

    def _part_feature(self, operation: str, fn: Any) -> Any:
        from .simulation import _part_problem

        failure = _part_problem(self, operation)
        if failure:
            return failure
        return self._handle_com_operation(operation, fn)

    async def add_shell(
        self,
        faces_to_remove: list[Any] | None,
        thickness_mm: float,
        outward: bool = False,
    ) -> Any:
        """See ``SolidWorksAdapter.add_shell``."""
        from .simulation import _invalid

        try:
            items = face_items(faces_to_remove, "faces_to_remove", allow_empty=True)
            thickness = positive(thickness_mm, "thickness_mm")
        except ValueError as exc:
            return _invalid(str(exc))

        def _shell() -> dict[str, Any]:
            from .io import _sw_type_info

            handles = resolve_faces(self, items)
            model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")

            def build(before: dict[str, Any]) -> None:
                check_shell_thickness(thickness, before.get("box_size_mm"))
                self._attempt(lambda: model.ClearSelection2(True))
                if handles:
                    select_entities(self, handles, _FACE_MARK, False)
                model.InsertFeatureShell(thickness / 1000.0, bool(outward))
                self._attempt(lambda: model.ClearSelection2(True))

            built = build_feature(
                self,
                build,
                "Check the faces to remove and the thickness.",
            )
            return {
                "name": built["name"],
                "thickness_mm": thickness,
                "outward": bool(outward),
                "faces_removed": len(handles),
                "change": built["change"],
            }

        return self._part_feature("add_shell", _shell)

    async def add_draft(
        self,
        faces: list[Any],
        neutral: Any,
        angle_deg: float,
        reverse: bool = False,
    ) -> Any:
        """See ``SolidWorksAdapter.add_draft``."""
        from .simulation import _invalid

        try:
            items = face_items(faces, "faces")
            kind, reference = neutral_reference(neutral)
            angle = normalize_draft_angle(angle_deg)
        except ValueError as exc:
            return _invalid(str(exc))

        def _draft() -> dict[str, Any]:
            from .com_utils import flag
            from .io import _sw_type_info

            handles = resolve_faces(self, items)
            neutral_face = (
                resolve_faces(self, [reference])[0] if kind == "face" else None
            )
            if neutral_face is not None and any(h == neutral_face for h in handles):
                raise ValueError("The neutral face cannot also be a face to draft.")
            manager = _sw_type_info.flagged(
                self.currentModel.FeatureManager, "IFeatureManager"
            )
            flag(self, manager, "InsertMultiFaceDraft")

            def build(_before: dict[str, Any]) -> None:
                model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")
                self._attempt(lambda: model.ClearSelection2(True))
                if neutral_face is not None:
                    select_entities(self, [neutral_face], _NEUTRAL_MARK, False)
                else:
                    _select_plane(self, str(reference), _NEUTRAL_MARK, False)
                select_entities(self, handles, _DRAFT_MARK, True)
                manager.InsertMultiFaceDraft(
                    math.radians(angle), bool(reverse), False, 0, False, False
                )
                self._attempt(lambda: model.ClearSelection2(True))

            built = build_feature(
                self,
                build,
                "Check the neutral face or plane and the faces to draft.",
            )
            delta = built["change"]["volume_delta_mm3"]
            return {
                "name": built["name"],
                "angle_deg": angle,
                "neutral": reference,
                "reverse": bool(reverse),
                "faces_drafted": len(handles),
                "material": (
                    None if delta is None else ("added" if delta > 0 else "removed")
                ),
                "change": built["change"],
            }

        return self._part_feature("add_draft", _draft)

    async def add_rib(
        self,
        thickness_mm: float,
        both_sides: bool = True,
        direction: str = "parallel",
        reverse_material: bool = False,
        sketch: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_rib``."""
        from .simulation import _invalid

        try:
            thickness = positive(thickness_mm, "thickness_mm")
            how = normalize_rib_direction(direction)
        except ValueError as exc:
            return _invalid(str(exc))

        def _rib() -> dict[str, Any]:
            from .com_utils import flag
            from .features import _profile_feature_names, _select_named_feature
            from .io import _sw_type_info

            names = _profile_feature_names(self)
            wanted = sketch or getattr(self, "_last_sketch_name", None)
            if wanted is None or wanted not in names:
                wanted = sketch if sketch else (names[-1] if names else None)
            if wanted is None or wanted not in names:
                raise LookupError(
                    f"No sketch {sketch!r} for the rib (sketches: "
                    f"{', '.join(names) or 'none'}). Draw the rib's open contour, "
                    "close the sketch, then call add_rib."
                    if sketch
                    else "There is no sketch for the rib: draw its open contour "
                    "(a line across the walls), close the sketch, then call add_rib."
                )
            manager = _sw_type_info.flagged(
                self.currentModel.FeatureManager, "IFeatureManager"
            )
            flag(self, manager, "InsertRib")

            def build(_before: dict[str, Any]) -> None:
                if not _select_named_feature(self, wanted, 0, False):
                    raise RuntimeError(f"The sketch {wanted!r} could not be selected.")
                manager.InsertRib(
                    bool(both_sides), False, thickness / 1000.0, 0,
                    bool(reverse_material), False, False, 0.0, how == "normal", False,
                )  # fmt: skip
                model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")
                self._attempt(lambda: model.ClearSelection2(True))

            built = build_feature(
                self,
                build,
                "A rib needs an open contour that reaches the walls on both ends; "
                "try reverse_material or direction 'normal'.",
            )
            return {
                "name": built["name"],
                "sketch": wanted,
                "thickness_mm": thickness,
                "both_sides": bool(both_sides),
                "direction": how,
                "reverse_material": bool(reverse_material),
                "change": built["change"],
            }

        return self._part_feature("add_rib", _rib)

    async def pattern_linear(
        self,
        features: list[str],
        direction: Any,
        count: int,
        spacing_mm: float,
        reverse: bool = False,
        direction2: Any = None,
        count2: int | None = None,
        spacing2_mm: float | None = None,
        reverse2: bool = False,
    ) -> Any:
        """See ``SolidWorksAdapter.pattern_linear``."""
        from .simulation import _invalid

        try:
            req = normalize_pattern(
                features, direction, count, spacing_mm, direction2, count2, spacing2_mm
            )
        except ValueError as exc:
            return _invalid(str(exc))

        def _pattern() -> dict[str, Any]:
            from .com_utils import flag
            from .features import _select_named_feature
            from .io import _sw_type_info

            manager = _sw_type_info.flagged(
                self.currentModel.FeatureManager, "IFeatureManager"
            )
            flag(self, manager, "FeatureLinearPattern5")
            model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")

            def build(_before: dict[str, Any]) -> None:
                self._attempt(lambda: model.ClearSelection2(True))
                kind1, value1 = req["direction"]
                d1 = _select_direction(self, kind1, value1, _DIR1_MARK)
                d2 = ""
                if req["direction2"] is not None:
                    kind2, value2 = req["direction2"]
                    d2 = _select_direction(self, kind2, value2, _DIR2_MARK)
                for name in req["features"]:
                    if not _select_named_feature(self, name, _SEED_MARK, True):
                        raise LookupError(f"No feature named {name!r} to pattern.")
                spacing2 = req["spacing2_mm"] or 10.0
                manager.FeatureLinearPattern5(
                    req["count"], req["spacing_mm"] / 1000.0,
                    req["count2"], spacing2 / 1000.0,
                    bool(reverse), bool(reverse2), d1, d2,
                    False, False, False, False, False, False, False, False,
                    False, False, 0.0, 0.0, False, False,
                )  # fmt: skip
                self._attempt(lambda: model.ClearSelection2(True))

            built = build_feature(
                self,
                build,
                "If the instances fell off the part, give reverse (or reverse2) "
                "to run the other way; check the spacing fits the part.",
            )
            return {
                "name": built["name"],
                "features": req["features"],
                "instances": req["count"] * req["count2"],
                "count": req["count"],
                "spacing_mm": req["spacing_mm"],
                "reverse": bool(reverse),
                "count2": req["count2"] if req["direction2"] else None,
                "spacing2_mm": req["spacing2_mm"],
                "reverse2": bool(reverse2) if req["direction2"] else None,
                "change": built["change"],
            }

        return self._part_feature("pattern_linear", _pattern)

    async def add_hole(
        self,
        points: list[Any],
        hole_type: str = "simple",
        size: str | None = None,
        diameter_mm: float | None = None,
        end: str | None = None,
        depth_mm: float | None = None,
        thread_depth_mm: float | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_hole``."""
        from .simulation import _invalid

        try:
            req = normalize_hole(
                points, hole_type, size, diameter_mm, end, depth_mm, thread_depth_mm
            )
        except ValueError as exc:
            return _invalid(str(exc))

        def _hole() -> dict[str, Any]:
            from .com_utils import flag
            from .io import _sw_type_info

            face = faces_of_points(self, req["points"])
            manager = _sw_type_info.flagged(
                self.currentModel.FeatureManager, "IFeatureManager"
            )
            flag(self, manager, "HoleWizard5")
            model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")
            wiz = req["wizard"]
            made: dict[str, Any] = {}

            def build(_before: dict[str, Any]) -> None:
                # Select the face found by geometry. SelectByID2 at the centre
                # picks along the view and can land on another face (an arm's
                # end face, so the hole ran down the arm). The pick point is
                # where the wizard starts the hole: without one it starts at
                # the origin's shadow on the face's plane, and can make nothing
                # when that is off the face (COM pitfall #139).
                self._attempt(lambda: model.ClearSelection2(True))
                try:
                    select_entities(
                        self, [face.handle], 0, False, at_mm=req["points"][0]
                    )
                except RuntimeError:
                    raise RuntimeError(
                        "The face under the first hole centre could not be selected."
                    ) from None
                feature = manager.HoleWizard5(
                    wiz["type"], ISO_STANDARD, wiz["fastener"], wiz["size"],
                    wiz["end"], wiz["diameter_m"], wiz["depth_m"], -1.0,
                    *wiz["values"], "", False, True, True, True, True, False,
                )  # fmt: skip
                if feature is None:
                    raise RuntimeError(
                        f"SOLIDWORKS made no {req['size']} {req['hole_type']} hole."
                    )
                made["sizes"] = read_hole(self, feature, req["hole_type"] == "tapped")
                made["centres"] = place_hole_points(self, feature, req["points"])

            built = build_feature(
                self, build, "Check the hole centres lie on the part."
            )
            return {
                "name": built["name"],
                "hole_type": req["hole_type"],
                "size": req["size"],
                "end": req["end"],
                "count": len(made["centres"]),
                "centres_mm": made["centres"],
                "asked": {
                    "diameter_mm": req["diameter_mm"],
                    "depth_mm": req["depth_mm"],
                    "thread_depth_mm": req["thread_depth_mm"],
                },
                "read_back": made["sizes"],
                "change": built["change"],
            }

        return self._part_feature("add_hole", _hole)

    async def add_cosmetic_thread(
        self, edge: list[float], size: str, length_mm: float
    ) -> Any:
        """See ``SolidWorksAdapter.add_cosmetic_thread``."""
        from .simulation import _invalid

        try:
            if not is_point(edge):
                raise ValueError(
                    "edge must be an [x, y, z] point (mm) on a circular edge: a "
                    f"shaft's end or a hole's rim (got {edge!r})."
                )
            label = iso_size(size)
            length = positive(length_mm, "length_mm")
        except ValueError as exc:
            return _invalid(str(exc))

        def _thread() -> dict[str, Any]:
            from .com_utils import flag
            from .face_selection import FaceEdgeSelector
            from .io import _sw_type_info
            from .simulation_setup import edge_at_point

            point = [float(c) for c in edge]
            handle, info = edge_at_point(
                self, FaceEdgeSelector(self).faces(), point, repr(point)
            )
            if info.get("curve") != "circular":
                raise ValueError(
                    f"The edge at {point} mm is {info.get('curve')}; a cosmetic thread "
                    "goes on a circular edge (a shaft's end or a hole's rim)."
                )
            model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")
            self._attempt(lambda: model.ClearSelection2(True))
            select_entities(self, [handle], 0, False)
            manager = _sw_type_info.flagged(
                self.currentModel.FeatureManager, "IFeatureManager"
            )
            flag(self, manager, "InsertCosmeticThread3")
            before = snapshot(self)
            feature = manager.InsertCosmeticThread3(
                ISO_STANDARD, "Machine Threads", label,
                thread_minor_mm(label) / 1000.0, 0, length / 1000.0, "",
            )  # fmt: skip
            self._attempt(lambda: model.ClearSelection2(True))
            if feature is None:
                raise RuntimeError(
                    f"SOLIDWORKS did not add the {label} cosmetic thread; check the "
                    "edge is the rim of a shaft or hole of that size."
                )
            target = _sw_type_info.flagged(feature, "IFeature")
            data = self._attempt(
                lambda: _sw_type_info.flagged(
                    target.GetDefinition(), "ICosmeticThreadFeatureData"
                )
            )

            def read(key: str) -> Any:
                return (
                    self._attempt(lambda: getattr(data, key))
                    if data is not None
                    else None
                )

            depth, minor = read("BlindDepth"), read("Diameter")
            after = snapshot(self)
            return {
                "name": self._attempt(lambda: str(target.Name)),
                "size": label,
                "callout": read("ThreadCallout"),
                "length_mm": None if depth is None else round(float(depth) * 1000.0, 4),
                "minor_diameter_mm": None
                if minor is None
                else round(float(minor) * 1000.0, 4),
                "edge_radius_mm": info.get("radius_mm"),
                "change": change_payload(before, after),
            }

        return self._part_feature("add_cosmetic_thread", _thread)

    async def combine_bodies(
        self,
        operation: str,
        bodies: list[Any],
        main_body: list[float] | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.combine_bodies``."""
        from .simulation import _invalid

        try:
            req = normalize_combine(operation, bodies, main_body)
        except ValueError as exc:
            return _invalid(str(exc))

        def _combine() -> dict[str, Any]:
            from .com_utils import flag
            from .io import _sw_type_info
            from .simulation import _variant

            picked = [body_at_point(self, point) for point in req["bodies"]]
            main = body_at_point(self, req["main_body"]) if req["main_body"] else None
            names = [name for _body, name in picked]
            if len(set(names)) != len(names):
                raise ValueError(
                    f"Two body points name the same body ({', '.join(names)}); give "
                    "one point per body."
                )
            if main is not None and main[1] in names:
                raise ValueError(
                    f"main_body {main[1]!r} is also in bodies; give the bodies to take away."
                )
            manager = _sw_type_info.flagged(
                self.currentModel.FeatureManager, "IFeatureManager"
            )
            flag(self, manager, "InsertCombineFeature")

            def build(_before: dict[str, Any]) -> None:
                tools = _variant("dispatches", [body for body, _name in picked])
                target = main[0] if main is not None else _variant("dispatch", None)
                if manager.InsertCombineFeature(req["code"], target, tools) is None:
                    raise RuntimeError(
                        f"SOLIDWORKS refused to {req['operation']} the bodies; check "
                        "they overlap (common, subtract) or touch (add)."
                    )

            built = build_feature(self, build, "Check the bodies overlap.")
            return {
                "name": built["name"],
                "operation": req["operation"],
                "main_body": main[1] if main is not None else None,
                "bodies": names,
                "bodies_after": body_volumes(self),
                "change": built["change"],
            }

        return self._part_feature("combine_bodies", _combine)

    async def split_body(self, plane: str) -> Any:
        """See ``SolidWorksAdapter.split_body``."""
        from .simulation import _invalid

        try:
            name = plane_name(plane)
        except ValueError as exc:
            return _invalid(str(exc))

        def _split() -> dict[str, Any]:
            from .com_utils import flag
            from .io import _sw_type_info
            from .simulation import _variant

            manager = _sw_type_info.flagged(
                self.currentModel.FeatureManager, "IFeatureManager"
            )
            flag(self, manager, "PreSplitBody", "PostSplitBody2")
            model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")

            def build(_before: dict[str, Any]) -> None:
                self._attempt(lambda: model.ClearSelection2(True))
                _select_plane(self, name, _NEUTRAL_MARK, False)
                pieces = list(manager.PreSplitBody() or [])
                if not pieces:
                    self._attempt(lambda: model.ClearSelection2(True))
                    raise ValueError(
                        f"{name!r} does not cut any solid body of the part."
                    )
                result = manager.PostSplitBody2(
                    _variant("dispatches", pieces),
                    False,
                    _variant("dispatches", [None] * len(pieces)),
                    _variant("strings", [""] * len(pieces)),
                    "",
                )
                self._attempt(lambda: model.ClearSelection2(True))
                if result is None:
                    raise RuntimeError(
                        f"SOLIDWORKS did not split the part with {name!r}."
                    )

            built = build_feature(self, build, f"Check {name!r} passes through a body.")
            return {
                "name": built["name"],
                "plane": name,
                "bodies_after": body_volumes(self),
                "change": built["change"],
            }

        return self._part_feature("split_body", _split)
