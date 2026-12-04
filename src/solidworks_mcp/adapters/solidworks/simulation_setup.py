"""Simulation setup controls: symmetry fixtures and torques (add-simulation-setup-controls).

Measured live on SOLIDWORKS 2025 (``spikes/simulation/probe_setup_controls.py``;
``com-api-pitfalls.md`` #57):

* A symmetry fixture is ``AddRestraint`` type 2 on planar faces.
* A torque is ``AddForce3(2, 0, 2, ..., TorqueNFVal = T, ..., RefGeom =
  axis)``: ``RefGeom`` must be a reference axis feature (a cylindrical face
  fails with error 10). The value is N·m. A positive torque turns
  right-handed about the axis of the faces' cylinder as ``ISurface.
  CylinderParams`` gives it, a negative one the other way.
* A reference axis through a cylinder: select the face (``Select4``), then
  ``IModelDoc2.InsertAxis2(True)``; the new axis is the last feature.

The module has two halves: pure helpers (validation, axis geometry; no COM,
unit-tested directly) and the COM side (the torque's reference axis).
"""

from __future__ import annotations

import math
from typing import Any

#: Coaxial tolerance for a torque's faces, mm (1e-5 m).
COAXIAL_TOLERANCE_MM = 0.01
#: Parallel tolerance for two axis directions (sine of the angle).
PARALLEL_TOLERANCE = 1e-6

TORQUE_UNITS = "N·m"


# ---- pure helpers -----------------------------------------------------------------


def _unit(vector: Any) -> list[float]:
    values = [float(c) for c in vector]
    length = math.sqrt(sum(c * c for c in values))
    if length == 0:
        raise ValueError("An axis direction is zero.")
    return [c / length for c in values]


def _cross(a: list[float], b: list[float]) -> list[float]:
    return [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]


def _norm(v: list[float]) -> float:
    return math.sqrt(sum(c * c for c in v))


def normalize_axis_name(axis: Any) -> str | None:
    """A reference axis name stripped, or None when not given.

    Raises:
        ValueError: For a blank or non-text name.
    """
    if axis is None:
        return None
    if not isinstance(axis, str) or not axis.strip():
        raise ValueError(
            f"axis must be a reference axis's name, e.g. 'Axis1' (got {axis!r})."
        )
    return axis.strip()


def check_torque_request(kind: str, per_length: bool, axis: str | None) -> None:
    """Refuse options that do not apply to the load type.

    (``normalize_load`` refuses a torque's direction.)

    Raises:
        ValueError: A torque with ``per_length``; ``axis`` on a force or
            pressure.
    """
    if kind != "torque":
        if axis is not None:
            raise ValueError(f"axis applies to a torque; a {kind} does not take it.")
        return
    if per_length:
        raise ValueError("per_length applies to a force along beams, not a torque.")


def torque_axis(faces: list[dict[str, Any]]) -> dict[str, Any]:
    """The common axis of a torque's cylindrical faces.

    Args:
        faces: Face descriptions with ``face_id``, ``surface`` and, for
            cylinders, ``axis_point_mm`` and ``axis``.

    Returns:
        dict: ``axis_point_mm`` and ``axis_direction`` (the first face's).

    Raises:
        ValueError: When a face is not a cylinder, its axis is unreadable, or
            the faces are not coaxial.
    """
    first: dict[str, Any] | None = None
    for face in faces:
        if face.get("surface") != "cylinder":
            raise ValueError(
                f"A torque needs cylindrical faces or axis (a reference axis's "
                f"name), but {face.get('face_id')!r} is a {face.get('surface')}."
            )
        if face.get("axis") is None or face.get("axis_point_mm") is None:
            raise ValueError(
                f"The axis of cylinder {face.get('face_id')!r} could not be read; "
                "give axis (a reference axis's name)."
            )
        if first is None:
            first = face
            continue
        direction = _unit(first["axis"])
        other = _unit(face["axis"])
        offset = [
            b - a
            for a, b in zip(first["axis_point_mm"], face["axis_point_mm"], strict=True)
        ]
        if (
            _norm(_cross(direction, other)) > PARALLEL_TOLERANCE
            or _norm(_cross(direction, offset)) > COAXIAL_TOLERANCE_MM
        ):
            raise ValueError(
                f"The torque's faces are not coaxial: {face.get('face_id')!r} does "
                f"not share the axis of {first.get('face_id')!r}. Give the faces "
                "of one cylinder, or axis."
            )
    if first is None:
        raise ValueError("A torque needs at least one face.")
    return {
        "axis_point_mm": [round(float(c), 4) + 0.0 for c in first["axis_point_mm"]],
        "axis_direction": [round(c, 6) + 0.0 for c in _unit(first["axis"])],
    }


def reference_axis_geometry(params: Any) -> dict[str, Any] | None:
    """``axis_point_mm`` and ``axis_direction`` from ``IRefAxis.GetRefAxisParams``.

    The call returns two points in metres (start, end); None when unreadable.
    """
    try:
        values = [float(v) for v in params]
    except (TypeError, ValueError):
        return None
    if len(values) < 6:
        return None
    start, end = values[0:3], values[3:6]
    try:
        direction = _unit([b - a for a, b in zip(start, end, strict=True)])
    except ValueError:
        return None
    return {
        "axis_point_mm": [round(c * 1000.0, 4) + 0.0 for c in start],
        "axis_direction": [round(c, 6) + 0.0 for c in direction],
    }


def torque_payload(
    payload: dict[str, Any], axis_name: str | None, created: bool, geometry: Any
) -> dict[str, Any]:
    """Add the torque's axis to an ``add_load`` reply."""
    geometry = geometry or {}
    payload["axis"] = {
        "name": axis_name,
        "created": created,
        "axis_point_mm": geometry.get("axis_point_mm"),
        "axis_direction": geometry.get("axis_direction"),
        "sense": "right-hand about axis_direction"
        + (" (reversed)" if payload.get("reverse") else ""),
    }
    return payload


# ---- COM side ---------------------------------------------------------------------


def axis_through_face(sess: Any, model: Any, face: Any) -> tuple[Any, str]:
    """Create a reference axis through a cylindrical face; ``(feature, name)``.

    Raises:
        RuntimeError: When the face does not select or no axis appears.
    """
    from .features import _feature_count

    adapter = sess._adapter
    doc = sess.flag(model, "ClearSelection2", "InsertAxis2", "FeatureByPositionReverse")
    manager = sess.flag(doc.SelectionManager, "CreateSelectData")
    before = _feature_count(adapter)
    sess._try(lambda: doc.ClearSelection2(True))
    data = sess._try(lambda: manager.CreateSelectData())
    sess.flag(face, "Select4")
    selected = sess._try(lambda: face.Select4(False, data), False)
    if not selected:
        sess._try(lambda: doc.ClearSelection2(True))
        raise RuntimeError("The torque's cylindrical face could not be selected.")
    sess._try(lambda: doc.InsertAxis2(True))
    sess._try(lambda: doc.ClearSelection2(True))
    after = _feature_count(adapter)
    if before is None or after is None or after <= before:
        raise RuntimeError(
            "SOLIDWORKS did not create a reference axis through the torque's "
            "face; create one (create_axis) and give its name as axis."
        )
    feature = sess._try(lambda: doc.FeatureByPositionReverse(0))
    name = sess._try(lambda: feature.Name) if feature is not None else None
    if feature is None or not name:
        raise RuntimeError("The new reference axis could not be read back.")
    return feature, str(name)


def named_axis(sess: Any, model: Any, name: str) -> tuple[Any, dict[str, Any] | None]:
    """The reference axis feature ``name`` and its geometry (None if unread).

    Raises:
        LookupError: When the model has no reference axis of that name.
    """
    doc = sess.flag(model, "FeatureByName")
    feature = sess._try(lambda: doc.FeatureByName(name))
    kind = (
        sess._try(lambda: sess.flag(feature, "GetTypeName2").GetTypeName2())
        if feature is not None
        else None
    )
    if feature is None or (kind is not None and str(kind) != "RefAxis"):
        raise LookupError(
            f"No reference axis named {name!r}; create one with create_axis or "
            "leave axis out to turn about the faces' cylinder."
        )
    spec = sess._try(
        lambda: sess.flag(feature, "GetSpecificFeature2").GetSpecificFeature2()
    )
    params = (
        sess._try(lambda: sess.flag(spec, "GetRefAxisParams").GetRefAxisParams())
        if spec is not None
        else None
    )
    return feature, reference_axis_geometry(params)
