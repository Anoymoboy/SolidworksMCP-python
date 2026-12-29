"""Feature selection mixin for PyWin32 SolidWorks operations."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from collections.abc import Callable

from .. import sw_type_info as _sw_type_info
from ..base import AdapterResult, AdapterResultStatus
from .com_utils import run_clean, selection_count
from .face_selection import (
    DEFAULT_FACE_LIMIT,
    FaceEdgeSelector,
    FaceInspector,
    describe_edge,
    normalize_surface_types,
    validate_face_list_query,
    validate_face_query,
)

# swSelectType_e values actually observed on this SW install for the entity
# kinds this method cares about (EDGE=1, FACE=2 confirmed live 2026-09-18 by
# selecting each kind and checking which methods resolve on the returned
# object -- IEdge.GetStartVertex for EDGE, IFace2.GetBox for FACE. VERTEX=3
# is the documented swSelectType_e value but has not been live-verified the
# same way; treat it as a good guess, not a fact, if it ever misbehaves.
_SELECTED_ENTITY_TYPE_NAMES = {1: "EDGE", 2: "FACE", 3: "VERTEX"}


class SolidWorksSelectionMixin:
    """Expose feature-selection and feature-list methods through a mixin."""

    if TYPE_CHECKING:
        # Mixin protocol: declare attributes that must exist on the parent class
        currentModel: Any
        swApp: Any
        _feature_selector: Any

        def _handle_com_operation(
            self, operation_name: str, operation: Callable[..., Any], *args: Any
        ) -> AdapterResult[Any]: ...

        def _attempt(
            self, operation: Callable[[], Any], *, default: Any = None
        ) -> Any: ...

    def _refresh_from_active(self) -> None:
        """Read through ``ActiveDoc``: a fresh handle to the same document.

        Called when the session has no document yet, or from inside an
        operation, where another active document has been refused already.
        """
        sw_app = getattr(self, "swApp", None)
        active_model = getattr(sw_app, "ActiveDoc", None) if sw_app else None
        if active_model is not None:
            self.currentModel = active_model

    async def list_features(
        self, include_suppressed: bool = False, max_assembly_depth: int = 2
    ) -> AdapterResult[list[dict[str, Any]]]:
        if self.currentModel is None:
            self._refresh_from_active()
        if not self.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="No active model",
            )

        def _list() -> Any:
            self._refresh_from_active()
            return self._feature_selector.list_features(
                include_suppressed, max_assembly_depth
            )

        return self._handle_com_operation("list_features", _list)

    @staticmethod
    def _normalize_feature_name(raw_name: str | None) -> str:
        return str(raw_name or "").strip().strip('"').casefold()

    def _build_feature_candidate_names(
        self, feature_name: str, target_doc: Any
    ) -> list[str]:
        return cast(
            list[str],
            self._feature_selector.build_feature_candidate_names(
                feature_name, target_doc
            ),
        )

    def _try_select_by_extension(
        self,
        target_doc: Any,
        candidate_names: list[str],
        feature_name: str,
    ) -> dict[str, Any] | None:
        return cast(
            "dict[str, Any] | None",
            self._feature_selector.try_select_by_extension(
                target_doc, candidate_names, feature_name
            ),
        )

    def _try_select_by_component(
        self,
        target_doc: Any,
        candidate_names: list[str],
        feature_name: str,
    ) -> dict[str, Any] | None:
        return cast(
            "dict[str, Any] | None",
            self._feature_selector.try_select_by_component(
                target_doc, candidate_names, feature_name
            ),
        )

    def _try_select_by_feature_tree(
        self,
        target_doc: Any,
        feature_name: str,
        candidate_names: list[str],
    ) -> dict[str, Any] | None:
        return cast(
            "dict[str, Any] | None",
            self._feature_selector.try_select_by_feature_tree(
                target_doc, feature_name, candidate_names
            ),
        )

    async def select_feature(
        self, feature_name: str, append: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """Select a named feature, sketch, plane or component.

        Args:
            feature_name: Feature name, optionally ``@document`` qualified.
            append: Add to the current selection instead of replacing it.

        Returns:
            AdapterResult[dict[str, Any]]: The selector payload plus
            ``selection_count``. ERROR - never SUCCESS with
            ``selected: False`` - when no strategy could select the name.
        """
        if not self.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )

        def _select() -> dict[str, Any]:
            payload = self._feature_selector.select_feature(feature_name, append)
            if not payload or not payload.get("selected"):
                raise LookupError(
                    f"Feature not found or could not be selected: {feature_name}"
                )
            payload["selection_count"] = selection_count(self, self.currentModel)
            return payload

        return run_clean(self, "select_feature", _select)

    async def select_face_edges(
        self,
        point: list[float] | None = None,
        side: str | None = None,
        plane: str | None = None,
        edge_type: str = "all",
        append: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Multi-select every edge bounding one face of the active part.

        See ``SolidWorksAdapter.select_face_edges`` for the contract; the face
        resolution and selection live in ``face_selection.FaceEdgeSelector``.
        """
        problem = validate_face_query(point, side, plane, edge_type)
        if problem:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)
        if not self.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        from .io import _doc_type

        doc_type = _doc_type(self)
        if doc_type is not None and doc_type != 1:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    "select_face_edges requires an active part document "
                    f"(active document type is {doc_type})."
                ),
            )

        def _select_edges() -> dict[str, Any]:
            selector = FaceEdgeSelector(self)
            faces = selector.resolve(point, side, plane)
            edges = selector.edges(faces, edge_type)
            if not edges:
                kind = "" if edge_type == "all" else f"{edge_type} "
                raise LookupError(
                    f"The selected face has no {kind}edges "
                    f"(face centre {faces[0].describe()['center_mm']} mm)."
                )
            count = selector.select(edges, append)
            described = [f.describe() for f in faces]
            return {
                "face": described[0],
                "faces": described,
                "edge_type": edge_type,
                "edges": [info for _edge, info in edges],
                "selected_edges": len(edges),
                "selection_count": count,
            }

        return run_clean(self, "select_face_edges", _select_edges)

    def _part_problem(self, operation: str) -> AdapterResult[dict[str, Any]] | None:
        """ERROR result when no part is active, else None."""
        if not self.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        from .io import _doc_type

        doc_type = _doc_type(self)
        if doc_type is not None and doc_type != 1:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"{operation} requires an active part document "
                    f"(active document type is {doc_type})."
                ),
            )
        return None

    async def list_faces(
        self,
        surface_type: list[str] | None = None,
        min_area_mm2: float | None = None,
        limit: int = DEFAULT_FACE_LIMIT,
        component: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Describe the faces of the active part's solid bodies (read-only).

        On an assembly, ``component`` names the component whose faces to
        describe, in its own part coordinates. See
        ``SolidWorksAdapter.list_faces`` for the contract; the reads live in
        ``face_selection.FaceInspector``.
        """
        from .simulation_assembly import find_components, is_assembly, study_doc_problem

        types = normalize_surface_types(surface_type)
        problem = validate_face_list_query(types, min_area_mm2, limit)
        if problem:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)
        name = str(component).strip() if component is not None else None
        failure = study_doc_problem(self, "list_faces")
        if failure:
            return failure
        assembly = is_assembly(self)
        if name is not None and not assembly:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="component applies to an assembly; the active document is a "
                "part, so leave it out.",
            )
        if assembly and not name:
            listed = await self.list_components()
            held = ", ".join(listed.data or []) if listed.is_success else "unknown"
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="On an assembly, give component: the instance name of the "
                f"component whose faces to list (the assembly holds: {held}).",
            )

        def _list() -> dict[str, Any]:
            owner = None
            if name is not None:
                owner = (find_components(self, [name])[name], name)
            return FaceInspector(self, owner).list_faces(types, min_area_mm2, limit)

        return run_clean(self, "list_faces", _list)

    async def resolve_face_id(self, face_id: str) -> AdapterResult[dict[str, Any]]:
        """Resolve a ``list_faces`` ``face_id`` to that face's description.

        See ``SolidWorksAdapter.resolve_face_id``. Tools that act on a face
        inside their own COM operation use ``FaceInspector(self).resolve``.
        """
        failure = self._part_problem("resolve_face_id")
        if failure:
            return failure
        return run_clean(
            self, "resolve_face_id", lambda: FaceInspector(self).describe_one(face_id)
        )

    async def get_selected_entities(self) -> AdapterResult[list[dict[str, Any]]]:
        """Report the faces/edges/vertices currently highlighted in the live
        SolidWorks UI, so an agent can see exactly what the user clicked on
        instead of guessing from a screenshot (see com-api-pitfalls.md #21 for
        why a screenshot alone is not reliable proof of document/view state).

        Takes ``swApp.ActiveDoc`` when the session has no document yet, the
        same way ``list_features`` does. When another document is active than
        the one this session works on, the call is refused and names both
        (``document_identity``): the selection lives on the active one.

        Returns:
            AdapterResult[list[dict[str, Any]]]: One entry per selected
            entity, each with at least ``index`` and ``type``
            (``"FACE"``/``"EDGE"``/``"VERTEX"``/``"UNKNOWN(<n>)"``). Faces
            additionally carry ``bounding_box_mm``, ``center_mm``,
            ``area_mm2`` and ``normal`` (when planar). Edges carry
            ``start_mm``/``end_mm`` and a straight-line ``length_mm``
            (the true length of a curved edge will be longer). Vertices
            carry ``point_mm``. In an assembly, an entity on a component also
            carries ``component`` (its name, e.g. ``"block-1"``). Any field
            that fails to resolve is simply
            omitted rather than failing the whole call -- a partial
            description is more useful than none.
        """
        if self.currentModel is None:
            self._refresh_from_active()
        if not self.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )

        def _describe() -> list[dict[str, Any]]:
            self._refresh_from_active()
            model = self.currentModel
            sel_mgr = model.SelectionManager
            self._attempt(
                lambda: _sw_type_info.flag_methods(sel_mgr, "ISelectionMgr"),
                default=0,
            )
            count = (
                self._attempt(lambda: sel_mgr.GetSelectedObjectCount2(-1), default=0)
                or 0
            )

            results: list[dict[str, Any]] = []
            for i in range(1, int(count) + 1):
                raw_type = self._attempt(
                    lambda i=i: sel_mgr.GetSelectedObjectType3(i, -1), default=None
                )
                obj = self._attempt(
                    lambda i=i: sel_mgr.GetSelectedObject6(i, -1), default=None
                )
                if obj is None:
                    continue
                self._attempt(
                    lambda o=obj: _sw_type_info.flag_methods(
                        o, "IFace2", "IEdge", "IVertex"
                    ),
                    default=0,
                )

                type_name = _SELECTED_ENTITY_TYPE_NAMES.get(
                    int(raw_type) if isinstance(raw_type, (int, float)) else -1,
                    f"UNKNOWN({raw_type})",
                )
                entry: dict[str, Any] = {"index": i, "type": type_name}

                if type_name == "FACE":
                    box = self._attempt(lambda o=obj: o.GetBox(), default=None)
                    if box and len(box) == 6:
                        entry["bounding_box_mm"] = {
                            "min": [c * 1000 for c in box[0:3]],
                            "max": [c * 1000 for c in box[3:6]],
                        }
                        entry["center_mm"] = [
                            (box[j] + box[j + 3]) / 2 * 1000 for j in range(3)
                        ]
                    area = self._attempt(lambda o=obj: o.GetArea(), default=None)
                    if area is not None:
                        entry["area_mm2"] = area * 1e6
                    normal = self._attempt(lambda o=obj: o.Normal, default=None)
                    if normal:
                        entry["normal"] = [round(float(n), 6) for n in normal]

                elif type_name == "EDGE":
                    # Shared with select_face_edges: start/end/length plus
                    # curve kind and, for circles, centre/axis/radius.
                    entry.update(describe_edge(self, obj))

                elif type_name == "VERTEX":
                    point = self._attempt(lambda o=obj: o.GetPoint(), default=None)
                    if point:
                        entry["point_mm"] = [c * 1000 for c in point]

                # In an assembly, name the component the entity belongs to.
                component = self._attempt(
                    lambda i=i: sel_mgr.GetSelectedObjectsComponent4(i, -1),
                    default=None,
                )
                name = (
                    self._attempt(lambda c=component: c.Name2, default=None)
                    if component is not None
                    else None
                )
                if name:
                    entry["component"] = str(name)

                results.append(entry)
            return results

        return self._handle_com_operation("get_selected_entities", _describe)
