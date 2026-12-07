"""Wrap a sketch onto a face (add-wrap).

Measured live on SOLIDWORKS 2025 (``spikes/features/probe_wrap.py``,
``probe_flex.py``; ``com-api-pitfalls.md`` #98): a cylinder r 20 mm, a
10 x 10 mm square on Top Plane over it. With the sketch selected under mark
4 and the cylinder face under mark 1, ``IFeatureManager.InsertWrapFeature2(
type, thickness_m, reverse, 0, 10)`` made "Wrap1": type 0 (emboss) added
210.000 mm^3 (hand 10 x 0.5 rad x (22^2 - 20^2) / 2), type 1 (deboss)
removed 190.000, type 2 (scribe) split the face (3 faces to 4); a scribe
with thickness 0 is not built, so it is given 1 mm. Other marks return None. A sketch that does not project onto the face still builds a
feature that changes nothing, so every wrap is judged by what it changed.
"""

from __future__ import annotations

from typing import Any

#: ``swWrapSketchType_e``.
KINDS = {"emboss": 0, "deboss": 1, "scribe": 2}
#: Selection marks InsertWrapFeature2 reads.
SKETCH_MARK = 4
FACE_MARK = 1
#: A scribe ignores the thickness but is not built with 0 (measured live).
_SCRIBE_THICKNESS_MM = 1.0
#: ``Method`` (analytical) and ``MeshFactor`` as the dialog's defaults.
_METHOD, _MESH = 0, 10

# ---- pure helpers ------------------------------------------------------------------


def wrap_request(face: Any, kind: Any, thickness_mm: Any) -> dict[str, Any]:
    """The checked face (a face_id or [x, y, z] mm), kind and thickness.

    Raises:
        ValueError: For a bad face, kind or thickness.
    """
    from .part_features import face_items, positive

    items = face_items([face], "face")
    key = str(kind or "").strip().casefold()
    if key not in KINDS:
        raise ValueError("kind must be 'emboss', 'deboss' or 'scribe'.")
    thickness = 0.0 if key == "scribe" else positive(thickness_mm, "thickness_mm")
    return {"face": items[0], "kind": key, "thickness_mm": thickness}


def wrong_way(kind: str, delta: float | None) -> bool:
    """True when an emboss lost volume or a deboss gained it."""
    if delta is None:
        return False
    return (kind == "emboss" and delta < 0) or (kind == "deboss" and delta > 0)


# ---- COM side ---------------------------------------------------------------------


def _face_count(adapter: Any) -> int:
    from .face_selection import FaceEdgeSelector

    return len(FaceEdgeSelector(adapter).faces())


class SolidWorksWrapMixin:
    """Wrap a closed sketch onto a face: emboss, deboss or scribe."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    async def add_wrap(
        self,
        face: Any,
        kind: str = "emboss",
        thickness_mm: float = 1.0,
        reverse: bool = False,
        sketch: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_wrap``."""
        from .simulation import _invalid, _part_problem

        try:
            request = wrap_request(face, kind, thickness_mm)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = _part_problem(self, "add_wrap")
        if failure:
            return failure

        def _wrap() -> dict[str, Any]:
            from .com_utils import flag
            from .features import _profile_feature_names, _select_named_feature
            from .io import _sw_type_info
            from .part_features import (
                build_feature,
                delete_feature,
                newest_feature,
                resolve_faces,
                select_entities,
            )

            names = _profile_feature_names(self)
            wanted = sketch or getattr(self, "_last_sketch_name", None)
            if wanted not in names:
                if sketch:
                    raise LookupError(
                        f"No sketch {sketch!r} to wrap (sketches: "
                        f"{', '.join(names) or 'none'})."
                    )
                wanted = names[-1] if names else None
            if wanted is None:
                raise LookupError(
                    "There is no sketch to wrap: draw closed contours on a plane "
                    "facing the face, close the sketch, then call add_wrap."
                )
            handles = resolve_faces(self, [request["face"]])
            model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")
            flag(self, model, "ClearSelection2", "ForceRebuild3")
            manager = _sw_type_info.flagged(model.FeatureManager, "IFeatureManager")
            flag(self, manager, "InsertWrapFeature2")
            hint = (
                "The sketch must lie on a plane facing the face, with closed "
                "contours that project onto it; try reverse for the other side."
            )

            def build(_before: dict[str, Any] | None = None) -> None:
                self._attempt(lambda: model.ClearSelection2(True))
                if not _select_named_feature(self, wanted, SKETCH_MARK, False):
                    raise RuntimeError(f"The sketch {wanted!r} could not be selected.")
                select_entities(self, handles, FACE_MARK, True)
                manager.InsertWrapFeature2(
                    KINDS[request["kind"]],
                    (request["thickness_mm"] or _SCRIBE_THICKNESS_MM) / 1000.0,
                    bool(reverse),
                    _METHOD,
                    _MESH,
                )
                self._attempt(lambda: model.ClearSelection2(True))

            out = {
                "sketch": wanted,
                "kind": request["kind"],
                "thickness_mm": request["thickness_mm"],
                "reverse": bool(reverse),
            }
            if request["kind"] == "scribe":
                faces_before = _face_count(self)
                _feature, before_name = newest_feature(self)
                build()
                feature, name = newest_feature(self)
                if feature is None or name == before_name:
                    raise RuntimeError(f"SOLIDWORKS did not build the wrap. {hint}")
                faces_after = _face_count(self)
                if faces_after <= faces_before:
                    delete_feature(self, feature)
                    raise RuntimeError(
                        f"SOLIDWORKS built {name} but it split no face, so it was "
                        f"deleted. {hint}"
                    )
                return {
                    "name": name,
                    **out,
                    "faces_before": faces_before,
                    "faces_after": faces_after,
                }
            built = build_feature(self, build, hint)
            delta = built["change"]["volume_delta_mm3"]
            if wrong_way(request["kind"], delta):
                feature, _name = newest_feature(self)
                delete_feature(self, feature)
                raise RuntimeError(
                    f"The {request['kind']} changed the volume by {delta} mm^3, the "
                    "wrong way, so it was deleted; try reverse."
                )
            return {"name": built["name"], **out, "change": built["change"]}

        return self._handle_com_operation("add_wrap", _wrap)
