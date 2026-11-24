"""Surfacing, phase 2: knit, fill, thicken, trim, untrim, extend, offset.

Built on :class:`SurfaceCoreMixin` (``surfacing.py``): each tool selects,
calls SOLIDWORKS, then reports the feature that appeared, since several of
these calls return nothing. Marks and argument lists are from the probes in
``spikes/surfacing/`` (design.md D2, D4-D6):

- knit, fill and thicken read their selection on mark 1; mark 0 builds
  nothing and raises nothing;
- trim: select the tool (or, for a mutual trim, every surface), call
  ``PreTrimSurface``, pick each piece with ``SelectByID2("", "SURFACEBODY",
  x, y, z)`` at a point on it, then ``PostTrimSurface``. The pick is a
  screen pick, so the view is first turned to the standard view facing the
  piece's face; it returns False and still counts. Selecting the bodies
  ``GetPreTrimmedBodies`` returns is ignored, and ``SelectByRay`` picks the
  original body, not the piece;
- knit: ``TryToFormSolid`` is ignored at creation; setting
  ``UseTryToFormSolid`` on the feature data and ``ModifyDefinition`` makes
  the solid;
- untrim, extend and offset read faces or edges on mark 0.
"""

from __future__ import annotations

from typing import Any

from ..base import AdapterResult
from .features import _null_callout
from .surfacing import (
    SurfaceCoreMixin,
    _error,
    _flag,
    check_names,
    check_point,
    check_points,
    check_positive,
)

# ----------------------------------------------------------------------
# Pure helpers (no COM)
# ----------------------------------------------------------------------

#: ``swThickenDirection_e``.
THICKEN_SIDES = {"side1": 0, "side2": 1, "both": 2}

#: ``swFaceUntrimType_e``.
UNTRIM_EDGES = {"all": 0, "internal": 1, "external": 2}

#: ``IModelDoc2.InsertExtendSurface``'s ``ExtendLinear``: True straight out,
#: False along the surface's own shape.
EXTEND_TYPES = {"same_surface": False, "linear": True}


def check_choice(value: Any, choices: dict[str, Any], name: str) -> str | None:
    """A problem unless ``value`` is one of ``choices``."""
    if value not in choices:
        return f"{name} must be one of {sorted(choices)}, got {value!r}"
    return None


def check_percent(value: Any) -> str | None:
    """A problem unless ``value`` is a percentage from 0 to 100."""
    if (
        not isinstance(value, (int, float))
        or isinstance(value, bool)
        or not 0 <= value <= 100
    ):
        return f"distance_pct must be from 0 to 100, got {value!r}"
    return None


def check_offset(distance_mm: Any) -> str | None:
    """A problem unless the offset is 0 (a copy) or more."""
    if (
        not isinstance(distance_mm, (int, float))
        or isinstance(distance_mm, bool)
        or not 0 <= distance_mm < float("inf")
    ):
        return f"distance_mm must be 0 or more, got {distance_mm!r}"
    return None


def check_trim(
    trim_tool: str | None,
    mutual_surfaces: list[str] | None,
    pieces_mm: Any,
) -> str | None:
    """A problem with a trim's tool, surfaces and piece points."""
    if bool(trim_tool) == bool(mutual_surfaces):
        return "Give trim_tool (a standard trim) or mutual_surfaces, not both"
    if mutual_surfaces:
        problem = check_names(mutual_surfaces, "mutual_surfaces", 2)
        if problem:
            return problem
    return check_points(pieces_mm, 1, "pieces_mm")


def check_extend(
    edge_points_mm: Any, face_point_mm: Any, distance_mm: Any, extend_type: Any
) -> str | None:
    """A problem with what an extend acts on, how far, and how."""
    if bool(edge_points_mm) == (face_point_mm is not None):
        return "Give edge_points_mm (those edges) or face_point_mm (all its edges)"
    problem = (
        check_points(edge_points_mm, 1, "edge_points_mm")
        if edge_points_mm
        else check_point(face_point_mm, "face_point_mm")
    )
    return (
        problem
        or check_positive(distance_mm, "distance_mm")
        or check_choice(extend_type, EXTEND_TYPES, "extend_type")
    )


#: ``swStandardViews_e`` looking at a face whose normal is this axis.
FACING_VIEWS = {
    (0, 0, 1): 1,  # front
    (0, 0, -1): 2,  # back
    (-1, 0, 0): 3,  # left
    (1, 0, 0): 4,  # right
    (0, 1, 0): 5,  # top
    (0, -1, 0): 6,  # bottom
}


def facing_view(normal: Any) -> int:
    """The standard view that looks most squarely at a face with ``normal``."""
    try:
        n = [float(v) for v in list(normal)[:3]]
    except (TypeError, ValueError):
        return 7  # isometric
    if len(n) < 3 or not any(n):
        return 7
    axis = max(range(3), key=lambda i: abs(n[i]))
    key = tuple((1 if n[i] > 0 else -1) if i == axis else 0 for i in range(3))
    return FACING_VIEWS[key]  # type: ignore[index]


# ----------------------------------------------------------------------
# COM side
# ----------------------------------------------------------------------


#: ``swContactType_e`` names for a fill's boundary edges. Only ``contact``
#: (with no optimize) can be built: through the API ``InsertFillSurface2``
#: ignores its options and curvature controls, and changing them with
#: ``ModifyDefinition`` loses the fill's body (design.md D5).
FILL_CONTROLS = {"contact": 0, "tangent": 1, "curvature": 2}


def check_fill_options(curvature_control: Any, optimize_surface: Any) -> str | None:
    """A problem with a fill's curvature control or optimize option."""
    if curvature_control not in FILL_CONTROLS:
        return f"curvature_control must be one of {sorted(FILL_CONTROLS)}"
    if curvature_control != "contact" or optimize_surface:
        return (
            "Curvature control other than 'contact', and optimize surface, cannot "
            "be set through the SOLIDWORKS API; build the fill with 'contact', "
            "then edit the Surface-Fill feature in SOLIDWORKS"
        )
    return None


class SolidWorksSurfaceEditsMixin(SurfaceCoreMixin):
    """Phase 2 tools: knit, fill, thicken, trim, untrim, extend, offset."""

    def _sf_sheet_body(self, model: Any, name: str) -> Any:
        """The surface body named ``name`` (it carries its feature's name)."""
        bodies = self._sf_bodies(model, 1)
        names = [str(self._attempt(lambda b=b: b.Name) or "") for b in bodies]  # type: ignore[attr-defined]
        for body, body_name in zip(bodies, names, strict=True):
            if body_name == name:
                return body
        raise LookupError(
            f"No surface body named {name!r}; surface bodies: {names or 'none'}"
        )

    def _sf_select_body(self, model: Any, body: Any, mark: int) -> None:
        _flag(body, "Select2")
        data = self._sf_select_data(model, mark)
        if not self._attempt(lambda: body.Select2(True, data), False):  # type: ignore[attr-defined]
            raise RuntimeError("Could not select the surface body")

    def _sf_select_faces(
        self, model: Any, points: list[list[float]], mark: int
    ) -> None:
        for point in points:
            self._sf_select_entity(model, self._sf_pick(model, "face", point), mark)

    def _sf_select_edges(
        self, model: Any, points: list[list[float]], mark: int
    ) -> None:
        for point in points:
            self._sf_select_entity(model, self._sf_pick(model, "edge", point), mark)

    # -- knit, fill, thicken --------------------------------------------

    async def knit_surfaces(
        self,
        surface_names: list[str],
        create_solid: bool = False,
        merge_entities: bool = True,
        gap_tolerance_mm: float = 0.0025,
    ) -> AdapterResult[dict[str, Any]]:
        """Knit surface bodies into one, optionally into a solid; see base."""
        problem = check_names(surface_names, "surface_names", 2) or check_positive(
            gap_tolerance_mm, "gap_tolerance_mm"
        )
        if problem:
            return _error(problem)

        def _act(model: Any) -> str:
            for name in surface_names:
                self._sf_select_body(model, self._sf_sheet_body(model, name), 1)
            tolerance = gap_tolerance_mm / 1000.0
            before = len(self._sf_tree(model))
            _flag(model.FeatureManager, "InsertSewRefSurface").InsertSewRefSurface(
                False,  # UseGapFilters
                bool(create_solid),  # TryToFormSolid (ignored; set below)
                bool(merge_entities),  # MergeEntities
                tolerance,  # KnitTolerance
                tolerance,  # MaxValueForGapRange
            )
            tree = self._sf_tree(model)
            if create_solid and len(tree) > before:
                self._sf_knit_to_solid(model, tree[-1][0])
            needs = (
                " (a solid needs them to close a volume with no gaps)"
                if create_solid
                else " (they must share edges)"
            )
            return f"surfaces {surface_names}{needs}"

        return self._sf_build("knit_surfaces", "knit", _act)

    def _sf_knit_to_solid(self, model: Any, knit_name: str) -> None:
        """Turn on the knit's "create solid", which creation ignores."""
        _flag(model, "FeatureByName")
        feature = _flag(
            model.FeatureByName(knit_name), "GetDefinition", "ModifyDefinition"
        )
        data = _flag(feature.GetDefinition(), "AccessSelections")
        data.AccessSelections(model, _null_callout())
        data.UseTryToFormSolid = True
        if not feature.ModifyDefinition(data, model, _null_callout()):
            raise RuntimeError(
                f"{knit_name} knit the surfaces but could not make a solid; "
                "check list_surface_bodies for open edges"
            )

    async def create_filled_surface(
        self,
        edge_points_mm: list[list[float]],
        curvature_control: str = "contact",
        optimize_surface: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Patch a boundary of edges with a filled surface; see base."""
        problem = check_points(
            edge_points_mm, 1, "edge_points_mm"
        ) or check_fill_options(curvature_control, optimize_surface)
        if problem:
            return _error(problem)

        def _act(model: Any) -> str:
            self._sf_select_edges(model, edge_points_mm, 1)
            _flag(model.FeatureManager, "InsertFillSurface2").InsertFillSurface2(
                1,  # Resolutions
                0,  # Options
                None,  # VPatchBoundaries
                None,  # VCurvatureControlType (contact)
                None,  # VFaces
                None,  # VConstraintCurves
            )
            return f"edges at {edge_points_mm} (they must close a loop)"

        return self._sf_build("create_filled_surface", "filled surface", _act)

    async def thicken_surface(
        self,
        surface_name: str,
        thickness_mm: float,
        side: str = "side1",
        fill_volume: bool = False,
        merge_result: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Thicken a surface body into a solid; see base."""
        problem = (
            check_names([surface_name], "surface_name")
            or check_choice(side, THICKEN_SIDES, "side")
            or (None if fill_volume else check_positive(thickness_mm, "thickness_mm"))
        )
        if problem:
            return _error(problem)

        def _act(model: Any) -> str:
            self._sf_select_body(model, self._sf_sheet_body(model, surface_name), 1)
            _flag(model.FeatureManager, "FeatureBossThicken").FeatureBossThicken(
                (thickness_mm or 0.0) / 1000.0,
                THICKEN_SIDES[side],
                0,  # FaceIndex
                bool(fill_volume),
                bool(merge_result),
                True,  # UseFeatScope
                True,  # UseAutoSelect
            )
            return f"surface {surface_name!r}" + (
                " (fill_volume needs a closed surface body)" if fill_volume else ""
            )

        return self._sf_build("thicken_surface", "thicken", _act)

    # -- trim, untrim ---------------------------------------------------

    async def trim_surface(
        self,
        pieces_mm: list[list[float]],
        trim_tool: str | None = None,
        mutual_surfaces: list[str] | None = None,
        keep_pieces: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Trim surfaces with a tool or against each other; see base."""
        problem = check_trim(trim_tool, mutual_surfaces, pieces_mm)
        if problem:
            return _error(problem)

        def _act(model: Any) -> str:
            # Every pick point must lie on a face before anything is selected.
            views = [
                facing_view(self._sf_normal_at(self._sf_pick(model, "face", p), p))
                for p in pieces_mm
            ]
            if trim_tool:
                self._sf_select_tool(model, trim_tool)
            for name in mutual_surfaces or []:
                self._sf_select_body(model, self._sf_sheet_body(model, name), 0)
            manager = _flag(model.FeatureManager, "PreTrimSurface", "PostTrimSurface")
            if not manager.PreTrimSurface(
                bool(mutual_surfaces), True, False, not keep_pieces
            ):
                raise RuntimeError(
                    "SOLIDWORKS could not prepare the trim; check the tool "
                    "crosses the surfaces"
                )
            extension = _flag(model.Extension, "SelectByID2")
            _flag(model, "ShowNamedView2", "ViewZoomtofit2")
            callout = _null_callout()
            for (x, y, z), view in zip(pieces_mm, views, strict=True):
                # A screen pick: face the piece first. Returns False even
                # when the pick registers.
                model.ShowNamedView2("", view)
                model.ViewZoomtofit2()
                extension.SelectByID2(
                    "",
                    "SURFACEBODY",
                    x / 1000.0,
                    y / 1000.0,
                    z / 1000.0,
                    True,
                    0,
                    callout,
                    0,
                )
            manager.PostTrimSurface(True)
            tool = f"tool {trim_tool!r}" if trim_tool else f"surfaces {mutual_surfaces}"
            verb = "keeping" if keep_pieces else "removing"
            return f"{tool}, {verb} the pieces at {pieces_mm}"

        return self._sf_build("trim_surface", "trim", _act)

    def _sf_normal_at(self, face: Any, point_mm: list[float]) -> Any:
        """The face's surface normal at ``point_mm`` (``EvaluateAtPoint``'s first three)."""
        _flag(face, "GetSurface")
        surface = _flag(self._attempt(lambda: face.GetSurface()), "EvaluateAtPoint")  # type: ignore[attr-defined]
        values = self._attempt(  # type: ignore[attr-defined]
            lambda: surface.EvaluateAtPoint(*(v / 1000.0 for v in point_mm))
        )
        return None if values is None else list(values)[:3]

    def _sf_select_tool(self, model: Any, name: str) -> None:
        """A trim tool: a surface body, or a plane or sketch by name."""
        try:
            body = self._sf_sheet_body(model, name)
        except LookupError:
            self._sf_select_feature(model, name, 0)
            return
        self._sf_select_body(model, body, 0)

    async def untrim_surface(
        self,
        face_point_mm: list[float],
        edges: str = "all",
        distance_pct: float = 0.0,
        merge_result: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Untrim a surface face: close its holes, extend its outer edges; see base."""
        problem = (
            check_point(face_point_mm, "face_point_mm")
            or check_choice(edges, UNTRIM_EDGES, "edges")
            or check_percent(distance_pct)
        )
        if problem:
            return _error(problem)

        def _act(model: Any) -> str:
            self._sf_select_faces(model, [face_point_mm], 0)
            _flag(model.FeatureManager, "InsertUntrimSurface2").InsertUntrimSurface2(
                UNTRIM_EDGES[edges],  # FaceUntrimType
                0,  # EdgeUntrimType: extend edges
                float(distance_pct),  # Distance: % of the natural boundary
                bool(merge_result),  # BMerge
                False,  # BTrimOppositeSide
            )
            hint = (
                "; outer edges grow only with distance_pct above 0"
                if edges != "internal" and not distance_pct
                else ""
            )
            return f"the face at {face_point_mm} ({edges} edges{hint})"

        return self._sf_build("untrim_surface", "untrim", _act)

    # -- extend, offset -------------------------------------------------

    async def extend_surface(
        self,
        distance_mm: float,
        edge_points_mm: list[list[float]] | None = None,
        face_point_mm: list[float] | None = None,
        extend_type: str = "same_surface",
    ) -> AdapterResult[dict[str, Any]]:
        """Extend a surface's edges, or all of a face's edges; see base."""
        problem = check_extend(edge_points_mm, face_point_mm, distance_mm, extend_type)
        if problem:
            return _error(problem)

        def _act(model: Any) -> str:
            if edge_points_mm:
                self._sf_select_edges(model, edge_points_mm, 0)
                used = f"edges at {edge_points_mm}"
            else:
                self._sf_select_faces(model, [face_point_mm or []], 0)
                used = f"every edge of the face at {face_point_mm}"
            _flag(model, "InsertExtendSurface").InsertExtendSurface(
                EXTEND_TYPES[extend_type], 0, distance_mm / 1000.0
            )
            return used

        return self._sf_build("extend_surface", "extended surface", _act)

    async def offset_surface(
        self,
        face_points_mm: list[list[float]],
        distance_mm: float,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Offset faces into a new surface body; see base."""
        problem = check_points(face_points_mm, 1, "face_points_mm") or check_offset(
            distance_mm
        )
        if problem:
            return _error(problem)

        def _act(model: Any) -> str:
            self._sf_select_faces(model, face_points_mm, 0)
            _flag(model, "InsertOffsetSurface").InsertOffsetSurface(
                distance_mm / 1000.0, bool(reverse)
            )
            return f"faces at {face_points_mm}"

        return self._sf_build("offset_surface", "offset surface", _act)
