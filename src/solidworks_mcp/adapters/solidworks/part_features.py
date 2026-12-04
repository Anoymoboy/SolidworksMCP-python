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


def select_entities(adapter: Any, handles: list[Any], mark: int, append: bool) -> None:
    """Select faces (or edges) under ``mark``.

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


class SolidWorksPartFeaturesMixin:
    """Shell, draft and rib on the active part (see the module docstring)."""

    currentModel: Any

    def _part_feature(self, operation: str, fn: Any) -> Any:
        from .simulation import _part_problem

        failure = _part_problem(self, operation)
        if failure:
            return failure
        return self._handle_com_operation(operation, fn)  # type: ignore[attr-defined]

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
                self._attempt(lambda: model.ClearSelection2(True))  # type: ignore[attr-defined]
                if handles:
                    select_entities(self, handles, _FACE_MARK, False)
                model.InsertFeatureShell(thickness / 1000.0, bool(outward))
                self._attempt(lambda: model.ClearSelection2(True))  # type: ignore[attr-defined]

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
                self._attempt(lambda: model.ClearSelection2(True))  # type: ignore[attr-defined]
                if neutral_face is not None:
                    select_entities(self, [neutral_face], _NEUTRAL_MARK, False)
                else:
                    _select_plane(self, str(reference), _NEUTRAL_MARK, False)
                select_entities(self, handles, _DRAFT_MARK, True)
                manager.InsertMultiFaceDraft(
                    math.radians(angle), bool(reverse), False, 0, False, False
                )
                self._attempt(lambda: model.ClearSelection2(True))  # type: ignore[attr-defined]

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
                self._attempt(lambda: model.ClearSelection2(True))  # type: ignore[attr-defined]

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
