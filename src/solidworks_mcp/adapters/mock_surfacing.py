"""Mock surfacing: surfaces from sketches, 3D curves, surface edits, listing.

Mirrors ``adapters/solidworks/surfacing.py`` for tests without SolidWorks:
the same input checks and errors, the same payload shape. The mock knows no
sketch geometry, so surface areas are nominal: an extrude or revolve treats
its sketch as a 100 mm open profile (100 mm x depth, or 100 mm x 2*pi*20 mm
x angle/360), every other surface is 1000 mm². Each surface body has one
face and four open edges.

The edits (phase 2) work on those nominal bodies: knit adds the areas into
one body (or a 1000 mm³ solid), thicken makes a solid of area x thickness,
a trim halves its surface, untrim grows a body by ``distance_pct``, extend
adds 10 mm² per mm per edge, and offset copies a 1000 mm² body. Phase 3:
a move-face offset grows those solids 1000 mm³ per mm, delete leaves a
1000 mm² open surface, a fillet merges the surfaces, and a cut halves
the solids. Points on
faces and edges are checked for shape only; the mock has no geometry.

Benchmark gaps: ``list_edges`` gives each mock surface body ``edge_count`` edges,
10 mm long along x, the first ``open_edge_count`` of them open;
``mirror_surface`` doubles the bodies (knitted into one by default);
``trace_sketch_picture`` finds no picture, as the mock has none.
"""

from __future__ import annotations

import math
import uuid
from datetime import datetime
from typing import Any

from .base import AdapterResult, AdapterResultStatus, SolidWorksFeature
from .solidworks.surface_edits import (
    THICKEN_SIDES,
    UNTRIM_EDGES,
    check_choice,
    check_extend,
    check_fill_options,
    check_offset,
    check_percent,
    check_trim,
)
from .solidworks.surface_extras import check_edge_query, check_trace
from .solidworks.surface_faces import DELETE_MODES, check_fillet, check_move
from .solidworks.surface_full import check_cavity, check_ruled
from .solidworks.surfacing import (
    check_boundary,
    check_extrude,
    check_names,
    check_point,
    check_points,
    check_positive,
    check_revolve,
    check_sweep,
    helix_values,
)

#: Nominal open-profile length (mm) the mock gives every sketch.
MOCK_PROFILE_MM = 100.0
#: Nominal area (mm²) of a surface the mock cannot size from its inputs.
MOCK_SURFACE_MM2 = 1000.0


def _error(message: str) -> AdapterResult[Any]:
    return AdapterResult(status=AdapterResultStatus.ERROR, error=message)


class MockSurfacingMixin:
    """Mock surfacing tools; mixed into ``MockSolidWorksAdapter``."""

    def _sf_mock(self) -> list[dict[str, Any]]:
        """The active part's surface bodies (created on first use)."""
        store = self.__dict__.setdefault("_sf_mock_bodies", {})
        return store.setdefault(self._mock_doc_key(), [])  # type: ignore[attr-defined]

    def _sf_mock_known(self, name: str) -> bool:
        """A sketch or feature of that name exists."""
        features = {f.name for f in self._features.values()}  # type: ignore[attr-defined]
        return name in self._sketches or name in features  # type: ignore[attr-defined]

    def _sf_mock_solids(self) -> list[dict[str, Any]]:
        """The active part's nominal extrusion and surfacing solids."""
        store = self.__dict__.setdefault("_sf_mock_solid_bodies", {})
        return store.setdefault(self._mock_doc_key(), [])  # type: ignore[attr-defined]

    def _sf_mock_body(self, name: str) -> dict[str, Any] | None:
        return next((b for b in self._sf_mock() if b["name"] == name), None)

    def _sf_mock_missing(self, names: list[str]) -> AdapterResult[Any] | None:
        known = [b["name"] for b in self._sf_mock()]
        for name in names:
            if name not in known:
                return _error(
                    f"No surface body named {name!r}; surface bodies: {known or 'none'}"
                )
        return None

    def _sf_mock_edit(
        self,
        operation: str,
        names: list[str],
        prefix: str,
        kind: str,
        change: Any,
    ) -> AdapterResult[dict[str, Any]]:
        """Run ``change(feature_name)`` on the mock bodies after the checks."""
        guard = self._mock_doc_error({"Part"}, operation)  # type: ignore[attr-defined]
        if guard is not None:
            return guard
        if self._current_sketch:  # type: ignore[attr-defined]
            return _error("A sketch is open; close it with exit_sketch first")
        missing = self._sf_mock_missing(names)
        if missing is not None:
            return missing
        before = {b["name"] for b in self._sf_mock()}
        feature = self._sf_mock_feature(prefix, kind)
        change(feature)
        self._operation_count += 1  # type: ignore[attr-defined]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "feature": feature,
                "feature_type": kind,
                "new_surface_bodies": [
                    dict(b) for b in self._sf_mock() if b["name"] not in before
                ],
                "surface_bodies": [dict(b) for b in self._sf_mock()],
                "solid_bodies": [dict(b) for b in self._sf_mock_solids()],
            },
        )

    def _sf_mock_add(
        self, name: str, area: float, faces: int = 1, open_edges: int = 4
    ) -> None:
        self._sf_mock().append(
            {
                "name": name,
                "face_count": faces,
                "area_mm2": round(area, 4),
                "edge_count": max(open_edges, 4),
                "open_edge_count": open_edges,
                "closed": open_edges == 0,
            }
        )

    def _sf_mock_take(self, names: list[str]) -> list[dict[str, Any]]:
        """Remove and return the named bodies."""
        taken = [b for b in self._sf_mock() if b["name"] in names]
        self._sf_mock()[:] = [b for b in self._sf_mock() if b["name"] not in names]
        return taken

    def _sf_mock_feature(self, prefix: str, kind: str) -> str:
        features = self._features  # type: ignore[attr-defined]
        count = (
            sum(
                1
                for f in features.values()
                if f.name.startswith(prefix) and f.name.removeprefix(prefix).isdigit()
            )
            + 1
        )
        name = f"{prefix}{count}"
        features[f"sf_{uuid.uuid4().hex[:8]}"] = SolidWorksFeature(
            name=name,
            type=kind,
            id=name,
            parameters={},
            properties={"created": datetime.now().isoformat(), "mock": True},
        )
        return name

    def _sf_mock_build(
        self,
        operation: str,
        names: list[str],
        prefix: str,
        kind: str,
        area_mm2: float | None,
        *,
        solid_action: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Check the part and names, add the feature (and body), report."""
        guard = self._mock_doc_error({"Part"}, operation)  # type: ignore[attr-defined]
        if guard is not None:
            return guard
        if self._current_sketch:  # type: ignore[attr-defined]
            return _error("A sketch is open; close it with exit_sketch first")
        solids = self._sf_mock_solids()
        if solid_action == "cut" and not solids:
            return _error("A boundary cut needs an existing solid body")
        for name in names:
            if not self._sf_mock_known(name):
                return _error(f"No feature named {name!r} in the part")
        feature = self._sf_mock_feature(prefix, kind)
        extra = {}
        if solid_action:
            # Nominal geometry: add 1000 mm³ or remove half of each body.
            before = sum(b["volume_mm3"] for b in solids)
            if solid_action == "cut":
                for body in solids:
                    body["volume_mm3"] /= 2
            elif solids:
                solids[0]["volume_mm3"] += 1000.0
            else:
                solids.append({"name": feature, "volume_mm3": 1000.0})
            extra["volume_change_mm3"] = sum(b["volume_mm3"] for b in solids) - before
        new: list[dict[str, Any]] = []
        if area_mm2 is not None:
            body = {
                "name": feature,
                "face_count": 1,
                "area_mm2": round(area_mm2, 4),
                "edge_count": 4,
                "open_edge_count": 4,
                "closed": False,
            }
            self._sf_mock().append(body)
            new.append(dict(body))
        self._operation_count += 1  # type: ignore[attr-defined]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "feature": feature,
                "feature_type": kind,
                "new_surface_bodies": new,
                **extra,
                "surface_bodies": [dict(b) for b in self._sf_mock()],
                "solid_bodies": [dict(b) for b in self._sf_mock_solids()],
            },
        )

    # -- surfaces -------------------------------------------------------

    async def create_extruded_surface(
        self,
        sketch_name: str,
        depth_mm: float,
        end_condition: str = "blind",
        reverse: bool = False,
        depth2_mm: float | None = None,
        cap_ends: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: extrude a sketch as a surface."""
        problem = check_names([sketch_name], "sketch_name") or check_extrude(
            depth_mm, end_condition, depth2_mm
        )
        if problem:
            return _error(problem)
        area = MOCK_PROFILE_MM * (depth_mm + (depth2_mm or 0.0))
        return self._sf_mock_build(
            "create_extruded_surface",
            [sketch_name],
            "Surface-Extrude",
            "ExtruRefSurface",
            area,
        )

    async def create_revolved_surface(
        self,
        sketch_name: str,
        angle_deg: float = 360.0,
        reverse: bool = False,
        mid_plane: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: revolve a sketch as a surface."""
        problem = check_names([sketch_name], "sketch_name") or check_revolve(angle_deg)
        if problem:
            return _error(problem)
        area = MOCK_PROFILE_MM * 2 * math.pi * 20.0 * angle_deg / 360.0
        return self._sf_mock_build(
            "create_revolved_surface",
            [sketch_name],
            "Surface-Revolve",
            "RevolvRefSurf",
            area,
        )

    async def create_planar_surface(
        self,
        sketch_name: str | None = None,
        edge_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: a planar surface from a sketch or edges."""
        if bool(sketch_name) == bool(edge_points_mm):
            return _error("Give either sketch_name or edge_points_mm, not both")
        if edge_points_mm:
            problem = check_points(edge_points_mm, 1, "edge_points_mm")
            if problem:
                return _error(problem)
        return self._sf_mock_build(
            "create_planar_surface",
            [sketch_name] if sketch_name else [],
            "Surface-Plane",
            "PlanarSurface",
            MOCK_SURFACE_MM2,
        )

    async def create_swept_surface(
        self,
        profile: str,
        path: str,
        guide_curves: list[str] | None = None,
        guide_edge_points_mm: list[list[float]] | None = None,
        orientation: str = "follow_path",
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: sweep a profile along a path as a surface."""
        problem = check_names([profile, path], "profile and path", 2) or check_sweep(
            guide_curves, guide_edge_points_mm, orientation
        )
        if problem:
            return _error(problem)
        if profile == path:
            return _error("The profile and path must be different sketches")
        return self._sf_mock_build(
            "create_swept_surface",
            [profile, path, *(guide_curves or [])],
            "Surface-Sweep",
            "SweepRefSurface",
            MOCK_SURFACE_MM2,
        )

    async def create_lofted_surface(
        self,
        profiles: list[str],
        guide_curves: list[str] | None = None,
        closed: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: loft a surface through profiles."""
        problem = check_names(profiles, "profiles", 2)
        if not problem and guide_curves:
            problem = check_names(guide_curves, "guide_curves")
        if problem:
            return _error(problem)
        return self._sf_mock_build(
            "create_lofted_surface",
            [*profiles, *(guide_curves or [])],
            "Surface-Loft",
            "BlendRefSurface",
            MOCK_SURFACE_MM2,
        )

    async def create_boundary_boss(
        self,
        direction1: list[str | list[float]],
        direction2: list[str | list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Build a boundary boss between curves."""
        return self._sf_boundary("boss", direction1, direction2)

    async def create_boundary_cut(
        self,
        direction1: list[str | list[float]],
        direction2: list[str | list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Build a boundary cut between curves."""
        return self._sf_boundary("cut", direction1, direction2)

    async def create_boundary_surface(
        self,
        direction1: list[str | list[float]],
        direction2: list[str | list[float]] | None = None,
        end_conditions: list[str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: a boundary surface between curves (edge points are not checked)."""
        return self._sf_boundary("surface", direction1, direction2, end_conditions)

    def _sf_boundary(
        self,
        kind: str,
        direction1: list[str | list[float]],
        direction2: list[str | list[float]] | None,
        end_conditions: list[str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        problem = check_boundary(direction1, direction2, end_conditions)
        if problem:
            return _error(problem)
        names = [c for c in [*direction1, *(direction2 or [])] if isinstance(c, str)]
        if kind != "surface":
            return self._sf_mock_build(
                f"create_boundary_{kind}",
                names,
                "Boundary" if kind == "boss" else "Boundary-Cut",
                "NetBlend",
                None,
                solid_action=kind,
            )
        return self._sf_mock_build(
            "create_boundary_surface",
            names,
            "Boundary-Surface",
            "NetBlend",
            MOCK_SURFACE_MM2,
        )

    # -- curves ---------------------------------------------------------

    async def create_curve_through_points(
        self, points_mm: list[list[float]], closed: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: a curve through XYZ points."""
        problem = check_points(points_mm, 2, "The curve")
        if not problem and closed and len(points_mm) < 3:
            problem = "A closed curve needs at least 3 points"
        if problem:
            return _error(problem)
        return self._sf_mock_build(
            "create_curve_through_points", [], "Curve", "CurveInFile", None
        )

    async def create_projected_curve(
        self,
        sketch_name: str,
        onto_sketch: str | None = None,
        face_points_mm: list[list[float]] | None = None,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: project a sketch onto a sketch or faces."""
        problem = check_names([sketch_name], "sketch_name")
        if not problem and bool(onto_sketch) == bool(face_points_mm):
            problem = "Give either onto_sketch or face_points_mm, not both"
        if not problem and face_points_mm:
            problem = check_points(face_points_mm, 1, "face_points_mm")
        if problem:
            return _error(problem)
        names = [sketch_name] + ([onto_sketch] if onto_sketch else [])
        return self._sf_mock_build(
            "create_projected_curve", names, "Curve", "RefCurve", None
        )

    async def create_composite_curve(
        self,
        sketch_names: list[str] | None = None,
        edge_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: join segments and edges into one curve."""
        if not sketch_names and not edge_points_mm:
            return _error("Give sketch_names, edge_points_mm or both")
        problem = (
            check_names(sketch_names, "sketch_names") if sketch_names else None
        ) or (
            check_points(edge_points_mm, 1, "edge_points_mm")
            if edge_points_mm
            else None
        )
        if problem:
            return _error(problem)
        return self._sf_mock_build(
            "create_composite_curve",
            list(sketch_names or []),
            "CompCurve",
            "CompositeCurve",
            None,
        )

    async def create_helix(
        self,
        sketch_name: str,
        defined_by: str = "pitch_and_revolutions",
        height_mm: float | None = None,
        pitch_mm: float | None = None,
        revolutions: float | None = None,
        clockwise: bool = False,
        reverse: bool = False,
        start_angle_deg: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: a helix on a circle sketch."""
        problem = check_names([sketch_name], "sketch_name")
        if problem:
            return _error(problem)
        values, problem = helix_values(defined_by, height_mm, pitch_mm, revolutions)
        if problem or values is None:
            return _error(problem or "Bad helix sizes")
        result = self._sf_mock_build(
            "create_helix", [sketch_name], "Helix/Spiral", "Helix", None
        )
        if result.is_success and isinstance(result.data, dict):
            result.data.update(values)
        return result

    async def list_surface_bodies(self) -> AdapterResult[dict[str, Any]]:
        """Mock: the active part's surface bodies."""
        guard = self._mock_doc_error({"Part"}, "list_surface_bodies")  # type: ignore[attr-defined]
        if guard is not None:
            return guard
        bodies = [dict(b) for b in self._sf_mock()]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "surface_bodies": bodies,
                "count": len(bodies),
                "total_area_mm2": round(sum(b["area_mm2"] for b in bodies), 4),
                "solid_bodies": [dict(b) for b in self._sf_mock_solids()],
            },
        )

    # -- edits (phase 2) ------------------------------------------------

    async def knit_surfaces(
        self,
        surface_names: list[str],
        create_solid: bool = False,
        merge_entities: bool = True,
        gap_tolerance_mm: float = 0.0025,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: knit bodies into one (or a nominal solid)."""
        problem = check_names(surface_names, "surface_names", 2) or check_positive(
            gap_tolerance_mm, "gap_tolerance_mm"
        )
        if problem:
            return _error(problem)

        def _change(feature: str) -> None:
            taken = self._sf_mock_take(surface_names)
            if create_solid:
                self._sf_mock_solids().append({"name": feature, "volume_mm3": 1000.0})
                return
            self._sf_mock_add(
                feature,
                sum(b["area_mm2"] for b in taken),
                sum(b["face_count"] for b in taken),
            )

        return self._sf_mock_edit(
            "knit_surfaces", surface_names, "Surface-Knit", "SewRefSurface", _change
        )

    async def create_filled_surface(
        self,
        edge_points_mm: list[list[float]],
        curvature_control: str = "contact",
        optimize_surface: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: a filled patch (curvature control is checked, not modelled)."""
        problem = check_points(
            edge_points_mm, 1, "edge_points_mm"
        ) or check_fill_options(curvature_control, optimize_surface)
        if problem:
            return _error(problem)
        return self._sf_mock_edit(
            "create_filled_surface",
            [],
            "Surface-Fill",
            "FillRefSurface",
            lambda feature: self._sf_mock_add(feature, MOCK_SURFACE_MM2),
        )

    async def thicken_surface(
        self,
        surface_name: str,
        thickness_mm: float,
        side: str = "side1",
        fill_volume: bool = False,
        merge_result: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: a solid of area x thickness (1000 mm³ when filling)."""
        problem = (
            check_names([surface_name], "surface_name")
            or check_choice(side, THICKEN_SIDES, "side")
            or (None if fill_volume else check_positive(thickness_mm, "thickness_mm"))
        )
        if problem:
            return _error(problem)

        def _change(feature: str) -> None:
            (body,) = self._sf_mock_take([surface_name])
            volume = 1000.0 if fill_volume else body["area_mm2"] * thickness_mm
            self._sf_mock_solids().append(
                {"name": feature, "volume_mm3": round(volume, 4)}
            )

        return self._sf_mock_edit(
            "thicken_surface", [surface_name], "Thicken", "Thicken", _change
        )

    async def trim_surface(
        self,
        pieces_mm: list[list[float]],
        trim_tool: str | None = None,
        mutual_surfaces: list[str] | None = None,
        keep_pieces: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: halve the trimmed surface (mutual: the pair, into one body)."""
        problem = check_trim(trim_tool, mutual_surfaces, pieces_mm)
        if problem:
            return _error(problem)
        if trim_tool and not (
            self._sf_mock_body(trim_tool) or self._sf_mock_known(trim_tool)
        ):
            return _error(f"No feature named {trim_tool!r} in the part")
        targets = (
            list(mutual_surfaces or [])
            or [b["name"] for b in self._sf_mock() if b["name"] != trim_tool][:1]
        )
        if not targets:
            return _error("There is no surface for the tool to trim")

        def _change(feature: str) -> None:
            taken = self._sf_mock_take(targets)
            self._sf_mock_add(
                feature, sum(b["area_mm2"] for b in taken) / 2, len(taken), 6
            )

        return self._sf_mock_edit(
            "trim_surface",
            list(mutual_surfaces or []),
            "Surface-Trim",
            "TrimRefSurface",
            _change,
        )

    async def untrim_surface(
        self,
        face_point_mm: list[float],
        edges: str = "all",
        distance_pct: float = 0.0,
        merge_result: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: grow the first surface body by ``distance_pct``."""
        problem = (
            check_point(face_point_mm, "face_point_mm")
            or check_choice(edges, UNTRIM_EDGES, "edges")
            or check_percent(distance_pct)
        )
        if problem:
            return _error(problem)
        if not self._sf_mock():
            return _error("There is no surface to untrim")
        name = self._sf_mock()[0]["name"]

        def _change(feature: str) -> None:
            if merge_result:
                (body,) = self._sf_mock_take([name])
            else:
                body = self._sf_mock()[0]
            self._sf_mock_add(feature, body["area_mm2"] * (1 + distance_pct / 100))

        return self._sf_mock_edit(
            "untrim_surface", [], "Surface-Untrim", "UnTrimRefSurf", _change
        )

    async def extend_surface(
        self,
        distance_mm: float,
        edge_points_mm: list[list[float]] | None = None,
        face_point_mm: list[float] | None = None,
        extend_type: str = "same_surface",
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: add 10 mm² per mm per edge to the first surface body."""
        problem = check_extend(edge_points_mm, face_point_mm, distance_mm, extend_type)
        if problem:
            return _error(problem)
        if not self._sf_mock():
            return _error("There is no surface to extend")
        edges = len(edge_points_mm or []) or 4
        name = self._sf_mock()[0]["name"]

        def _change(feature: str) -> None:
            (body,) = self._sf_mock_take([name])
            self._sf_mock_add(feature, body["area_mm2"] + 10 * distance_mm * edges)

        return self._sf_mock_edit(
            "extend_surface", [], "Surface-Extend", "ExtendRefSurface", _change
        )

    async def offset_surface(
        self,
        face_points_mm: list[list[float]],
        distance_mm: float,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: a new 1000 mm² body."""
        problem = check_points(face_points_mm, 1, "face_points_mm") or check_offset(
            distance_mm
        )
        if problem:
            return _error(problem)
        return self._sf_mock_edit(
            "offset_surface",
            [],
            "Surface-Offset",
            "OffsetRefSuface",
            lambda feature: self._sf_mock_add(feature, MOCK_SURFACE_MM2),
        )

    # -- faces and fillets (phase 3) ------------------------------------

    async def move_face(
        self,
        face_points_mm: list[list[float]],
        move_type: str = "offset",
        distance_mm: float | None = None,
        translate_mm: list[float] | None = None,
        origin_mm: list[float] | None = None,
        angles_deg: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: a Move Face feature; solids made here grow by 1000 mm³ per mm offset."""
        problem = check_points(face_points_mm, 1, "face_points_mm") or check_move(
            move_type, distance_mm, translate_mm, origin_mm, angles_deg
        )
        if problem:
            return _error(problem)

        def _change(feature: str) -> None:
            if move_type == "offset":
                for body in self._sf_mock_solids():
                    body["volume_mm3"] = round(
                        body["volume_mm3"] + 1000 * float(distance_mm or 0), 4
                    )

        return self._sf_mock_edit("move_face", [], "Move Face", "MoveFace", _change)

    async def delete_face(
        self, face_points_mm: list[list[float]], mode: str = "delete"
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: a DeleteFace feature; ``delete`` adds a 1000 mm² open surface."""
        problem = check_points(face_points_mm, 1, "face_points_mm") or check_choice(
            mode, DELETE_MODES, "mode"
        )
        if problem:
            return _error(problem)

        def _change(feature: str) -> None:
            if mode == "delete":
                self._sf_mock_add(feature, MOCK_SURFACE_MM2, 5)

        return self._sf_mock_edit("delete_face", [], "DeleteFace", "DelFace", _change)

    async def add_surface_fillet(
        self,
        radius_mm: float,
        edge_points_mm: list[list[float]] | None = None,
        face1_points_mm: list[list[float]] | None = None,
        face2_points_mm: list[list[float]] | None = None,
        side_point_mm: list[float] | None = None,
        profile: str = "circular",
        rho: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: merge the surface bodies into one fillet body, area kept."""
        problem = check_fillet(
            radius_mm,
            edge_points_mm,
            face1_points_mm,
            face2_points_mm,
            side_point_mm,
            profile,
            rho,
        )
        if problem:
            return _error(problem)
        if not self._sf_mock():
            return _error("There is no surface to fillet")

        def _change(feature: str) -> None:
            taken = self._sf_mock_take([b["name"] for b in self._sf_mock()])
            self._sf_mock_add(feature, sum(b["area_mm2"] for b in taken), 3)

        return self._sf_mock_edit("add_surface_fillet", [], "Fillet", "Fillet", _change)

    async def cut_with_surface(
        self, surface_name: str, flip: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: halve every solid made by the surfacing tools."""
        if not isinstance(surface_name, str) or not surface_name.strip():
            return _error("surface_name needs a surface body or plane name")
        if not (self._sf_mock_body(surface_name) or self._sf_mock_known(surface_name)):
            return _error(f"No feature named {surface_name!r} in the part")
        if not self._sf_mock_solids():
            return _error("The part has no solid body to cut")

        def _change(feature: str) -> None:
            for body in self._sf_mock_solids():
                body["volume_mm3"] = round(body["volume_mm3"] / 2, 4)
                body["name"] = feature

        return self._sf_mock_edit(
            "cut_with_surface", [], "SurfaceCut", "SurfCut", _change
        )

    # -- benchmark gaps ---------------------------------------------------------

    async def list_edges(
        self,
        body: str | None = None,
        open_only: bool = False,
        samples: int = 0,
        limit: int = 200,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: nominal 10 mm edges of the mock surface bodies."""
        problem = check_edge_query(samples, limit)
        if problem:
            return _error(problem)
        guard = self._mock_doc_error({"Part"}, "list_edges")  # type: ignore[attr-defined]
        if guard is not None:
            return guard
        bodies = self._sf_mock()
        if body is not None and self._sf_mock_body(body) is None:
            names = [b["name"] for b in bodies]
            return _error(f"No body named {body!r}; bodies: {names or 'none'}")
        edges: list[dict[str, Any]] = []
        for found in bodies:
            if body is not None and found["name"] != body:
                continue
            for i in range(found["edge_count"]):
                is_open = i < found["open_edge_count"]
                if open_only and not is_open:
                    continue
                entry: dict[str, Any] = {
                    "index": len(edges),
                    "body": found["name"],
                    "body_kind": "surface",
                    "curve": "line",
                    "start_mm": [0.0, float(i), 0.0],
                    "mid_mm": [5.0, float(i), 0.0],
                    "end_mm": [10.0, float(i), 0.0],
                    "length_mm": 10.0,
                    "open": is_open,
                }
                if samples:
                    step = 10.0 / max(samples - 1, 1)
                    entry["samples_mm"] = [
                        [5.0 if samples == 1 else k * step, float(i), 0.0]
                        for k in range(samples)
                    ]
                edges.append(entry)
        returned = edges[:limit]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "edges": returned,
                "edge_count": len(edges),
                "returned": len(returned),
                "truncated": len(edges) > len(returned),
            },
        )

    async def mirror_surface(
        self,
        surface_names: list[str],
        mirror_plane: str,
        knit: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: double the named surface bodies (knitted into one by default)."""
        problem = check_names(surface_names, "surface_names") or check_names(
            [mirror_plane], "mirror_plane"
        )
        if problem:
            return _error(problem)

        def _change(feature: str) -> None:
            if knit:
                taken = self._sf_mock_take(surface_names)
                area = 2 * sum(b["area_mm2"] for b in taken)
                faces = 2 * sum(b["face_count"] for b in taken)
                self._sf_mock_add(feature, area, faces)
                return
            for name in surface_names:
                original = self._sf_mock_body(name) or {}
                self._sf_mock_add(
                    f"{feature}[{name}]",
                    original.get("area_mm2", MOCK_SURFACE_MM2),
                    original.get("face_count", 1),
                )

        return self._sf_mock_edit(
            "mirror_surface", surface_names, "Mirror", "MirrorPattern", _change
        )

    async def trace_sketch_picture(
        self,
        sketch_name: str,
        side: str = "bottom",
        threshold: int = 600,
        pixel_box: list[int] | None = None,
        max_points: int = 60,
        picture_index: int = 0,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: the mock has no sketch pictures."""
        problem = check_names([sketch_name], "sketch_name") or check_trace(
            side, threshold, pixel_box, max_points
        )
        if problem:
            return _error(problem)
        guard = self._mock_doc_error({"Part"}, "trace_sketch_picture")  # type: ignore[attr-defined]
        if guard is not None:
            return guard
        if not self._sf_mock_known(sketch_name):
            return _error(f"No sketch named {sketch_name!r} in the part")
        return _error(
            f"Sketch {sketch_name!r} holds 0 picture(s); no picture_index "
            f"{picture_index}"
        )

    # -- full benchmark gaps ------------------------------------------------------

    async def get_sketch_geometry(
        self, sketch_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: the mock keeps no sketch geometry, so a known sketch reads empty."""
        problem = check_names([sketch_name], "sketch_name")
        if problem:
            return _error(problem)
        guard = self._mock_doc_error({"Part"}, "get_sketch_geometry")  # type: ignore[attr-defined]
        if guard is not None:
            return guard
        if not self._sf_mock_known(sketch_name):
            return _error(f"No sketch named {sketch_name!r} in the part")
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "sketch": sketch_name,
                "is_3d": False,
                "fully_defined": None,
                "plane": {
                    "origin_mm": [0.0, 0.0, 0.0],
                    "x_axis": [1.0, 0.0, 0.0],
                    "y_axis": [0.0, 1.0, 0.0],
                },
                "segments": [],
                "count": 0,
            },
        )

    async def create_ruled_surface(
        self,
        edge_points_mm: list[list[float]],
        ruled_type: str,
        distance_mm: float,
        reference_plane: str | None = None,
        angle_deg: float = 0.0,
        flip: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: a ruled band, 10 mm of edge per point times the distance."""
        problem = check_ruled(
            edge_points_mm, ruled_type, distance_mm, reference_plane, angle_deg
        )
        if problem:
            return _error(problem)
        area = 10.0 * len(edge_points_mm) * distance_mm
        return self._sf_mock_build(
            "create_ruled_surface",
            [],  # planes are not mock features (as in mirror_surface)
            "Ruled Surface",
            "RuledSrfFromEdge",
            area,
        )

    async def delete_hole(
        self, edge_points_mm: list[list[float]]
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: needs a surface body; closes nothing it can measure."""
        problem = check_points(edge_points_mm, 1, "edge_points_mm")
        if problem:
            return _error(problem)
        if not self._sf_mock():
            return _error("The part has no surface body with holes to delete")
        first = self._sf_mock()[0]["name"]

        def _change(feature: str) -> None:
            body = self._sf_mock_take([first])[0]
            self._sf_mock_add(feature, body["area_mm2"], body["face_count"])

        return self._sf_mock_edit("delete_hole", [], "DeleteHole", "DelHole", _change)

    async def measure_cavity_volume(
        self, level_mm: float, axis: str = "y"
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: the mock part has no Shell feature."""
        problem = check_cavity(level_mm, axis)
        if problem:
            return _error(problem)
        guard = self._mock_doc_error({"Part"}, "measure_cavity_volume")  # type: ignore[attr-defined]
        if guard is not None:
            return guard
        return _error("measure_cavity_volume needs exactly one Shell feature; found 0")
