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


# ---- the setup listing (pure) ------------------------------------------------------

#: ``ICWLoadsAndRestraints.Type`` (``swsLoadsAndRestraintsType_e``, and the
#: connector codes read live) to ``(kind, type)``; None types are refined by
#: ``RestraintType`` or ``ForceType``.
ITEM_TYPES: dict[int, tuple[str, str | None]] = {
    1: ("load", "pressure"),
    2: ("fixture", None),
    3: ("load", None),
    4: ("load", "gravity"),
    11: ("load", "remote"),
    13: ("load", "bearing"),
    34: ("connector", "pin"),
    36: ("connector", "bolt"),
}
#: ``swsRestraintType_e`` to the ``fixture_type`` names.
RESTRAINT_NAMES = {0: "fixed", 1: "immovable", 2: "symmetry", 3: "roller", 4: "hinge"}
#: ``swsForceType_e`` to load types (directional and normal are both forces).
FORCE_NAMES = {0: "force", 1: "force", 2: "torque"}
#: Every item kind, in listing order.
ITEM_KINDS = ("fixture", "load", "contact_set", "connector", "mesh_control")


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def classify_item(
    type_code: Any, restraint_type: Any, force_type: Any
) -> tuple[str, str]:
    """``(kind, type)`` of a loads-and-restraints item.

    Unknown codes give ``("other", "type <code>")`` rather than a guess.
    """
    code = _int(type_code)
    kind, name = (
        ITEM_TYPES.get(code, ("other", None)) if code is not None else ("other", None)
    )
    if kind == "fixture":
        sub = _int(restraint_type)
        name = (
            RESTRAINT_NAMES.get(sub, f"restraint {sub}")
            if sub is not None
            else "fixture"
        )
    elif kind == "load" and name is None:
        sub = _int(force_type)
        name = FORCE_NAMES.get(sub, f"force {sub}") if sub is not None else "force"
    elif kind == "other":
        name = f"type {code}"
    return kind, str(name)


def setup_item(
    name: Any, kind: str, item_type: str, entity_count: Any, state: Any
) -> dict[str, Any]:
    """One ``list_study_setup`` entry (``suppressed`` None when unreadable)."""
    code = _int(state)
    return {
        "name": str(name),
        "kind": kind,
        "type": item_type,
        "entity_count": _int(entity_count),
        "suppressed": None if code is None else code == 1,
    }


def kind_counts(items: list[dict[str, Any]]) -> dict[str, int]:
    """How many items of each kind (every kind present, zero when none)."""
    counts = dict.fromkeys(ITEM_KINDS, 0)
    for item in items:
        counts[item["kind"]] = counts.get(item["kind"], 0) + 1
    return counts


def validate_item_name(name: Any) -> str:
    """A study item's name, stripped; raises ``ValueError`` when blank."""
    text = str(name).strip() if isinstance(name, str) else ""
    if not text:
        raise ValueError(
            "name must be a study item's name as list_study_setup gives it "
            f"(got {name!r})."
        )
    return text


def find_item(items: list[dict[str, Any]], name: str, study: str) -> dict[str, Any]:
    """The item named ``name`` (exact first, then ignoring case).

    Raises:
        LookupError: Naming the study's items.
    """
    for item in items:
        if item["name"] == name:
            return item
    for item in items:
        if item["name"].lower() == name.lower():
            return item
    names = ", ".join(item["name"] for item in items) or "none"
    raise LookupError(
        f"Study {study!r} has no item named {name!r} (items: {names}); nothing "
        "was removed."
    )


# ---- the setup listing (COM) -------------------------------------------------------


def read_setup(sess: Any, study: Any) -> list[dict[str, Any]]:
    """Every fixture, load, connector, contact set and mesh control of a study.

    Each entry is a :func:`setup_item` plus ``_owner`` (the manager that
    deletes it), dropped before replying.
    """
    from .simulation import _out_int

    items: list[dict[str, Any]] = []
    lbc = sess.flag(study.LoadsAndRestraintsManager, "GetLoadsAndRestraints")
    for i in range(int(sess._try(lambda: lbc.Count, 0) or 0)):
        obj = sess._try(lambda i=i: lbc.GetLoadsAndRestraints(i, _out_int()))
        if obj is None:
            continue
        kind, item_type = classify_item(
            sess._try(lambda o=obj: o.Type),
            sess._try(lambda o=obj: o.RestraintType),
            sess._try(lambda o=obj: o.ForceType),
        )
        entry = setup_item(
            sess._try(lambda o=obj: o.Name, ""),
            kind,
            item_type,
            sess._try(lambda o=obj: o.EntityCount),
            sess._try(lambda o=obj: o.State),
        )
        items.append({**entry, "_owner": "lbc"})
    contacts = sess._try(lambda: study.ContactManager)
    if contacts is not None:
        from .simulation_assembly import contact_type_name

        sess.flag(contacts, "GetContactSetAt")
        for i in range(int(sess._try(lambda: contacts.ContactSetCount, 0) or 0)):
            obj = sess._try(lambda i=i: contacts.GetContactSetAt(i))
            if obj is None:
                continue
            source = _int(sess._try(lambda o=obj: o.SourceEntityCount)) or 0
            target = _int(sess._try(lambda o=obj: o.TargetEntityCount)) or 0
            entry = setup_item(
                sess._try(lambda o=obj: o.ContactName, ""),
                "contact_set",
                contact_type_name(sess._try(lambda o=obj: o.ContactSetType))
                or "contact",
                source + target,
                sess._try(lambda o=obj: o.State),
            )
            items.append({**entry, "_owner": "contacts"})
    mesh = sess.flag(study.Mesh, "GetMeshControlAt")
    for i in range(int(sess._try(lambda: mesh.MeshControlCount, 0) or 0)):
        obj = sess._try(lambda i=i: mesh.GetMeshControlAt(i))
        if obj is None:
            continue
        entry = setup_item(
            sess._try(lambda o=obj: o.Name, ""),
            "mesh_control",
            "mesh_control",
            sess._try(lambda o=obj: o.EntityCount),
            None,  # a live control reads State 1; its meaning is unknown
        )
        items.append({**entry, "_owner": "mesh"})
    return items


def public(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The listing without the internal ``_owner`` keys."""
    return [{k: v for k, v in item.items() if not k.startswith("_")} for item in items]


def delete_item(sess: Any, study: Any, item: dict[str, Any]) -> None:
    """Delete one listed item with its manager's call (they return nothing)."""
    name = item["name"]
    if item["_owner"] == "contacts":
        manager = sess.flag(study.ContactManager, "DeleteContactSet")
        manager.DeleteContactSet(name)
    elif item["_owner"] == "mesh":
        mesh = sess.flag(study.Mesh, "DeleteMeshControl")
        mesh.DeleteMeshControl(name)
    else:
        lbc = sess.flag(study.LoadsAndRestraintsManager, "DeleteLoadsAndRestraints")
        lbc.DeleteLoadsAndRestraints(name)


class SolidWorksSimulationSetupMixin:
    """Listing and removing a study's items (see the module docstring)."""

    currentModel: Any

    async def list_study_setup(self, study: str | None = None) -> Any:
        """See ``SolidWorksAdapter.list_study_setup``."""
        from .simulation_assembly import study_doc_problem

        failure = study_doc_problem(self, "list_study_setup")
        if failure:
            return failure

        def _list(sess: Any) -> dict[str, Any]:
            target = sess.study(study)
            items = public(read_setup(sess, target))
            return {
                "study": str(target.Name),
                "items": items,
                "counts": kind_counts(items),
            }

        return self._sim("list_study_setup", _list)  # type: ignore[attr-defined]

    async def remove_study_item(self, name: str, study: str | None = None) -> Any:
        """See ``SolidWorksAdapter.remove_study_item``."""
        from .simulation import _invalid
        from .simulation_assembly import study_doc_problem

        try:
            wanted = validate_item_name(name)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = study_doc_problem(self, "remove_study_item")
        if failure:
            return failure

        def _remove(sess: Any) -> dict[str, Any]:
            target = sess.study(study)
            study_name = str(target.Name)
            before = read_setup(sess, target)
            item = find_item(before, wanted, study_name)
            had_results = sess._try(lambda: target.Results) is not None
            delete_item(sess, target, item)
            after = read_setup(sess, target)
            if len(after) != len(before) - 1 or any(
                i["name"] == item["name"] and i["_owner"] == item["_owner"]
                for i in after
            ):
                raise RuntimeError(
                    f"SOLIDWORKS did not remove {item['name']!r} from study "
                    f"{study_name!r}."
                )
            left = public(after)
            return {
                "study": study_name,
                "removed": {k: item[k] for k in ("name", "kind", "type")},
                "counts": kind_counts(left),
                "results_stale": had_results,
            }

        return self._sim("remove_study_item", _remove)  # type: ignore[attr-defined]
