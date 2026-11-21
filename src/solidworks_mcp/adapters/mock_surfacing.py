"""Mock surfacing: surfaces from sketches, 3D curves, surface body listing.

Mirrors ``adapters/solidworks/surfacing.py`` for tests without SolidWorks:
the same input checks and errors, the same payload shape. The mock knows no
sketch geometry, so surface areas are nominal: an extrude or revolve treats
its sketch as a 100 mm open profile (100 mm x depth, or 100 mm x 2*pi*20 mm
x angle/360), every other surface is 1000 mm². Each surface body has one
face and four open edges.
"""

from __future__ import annotations

import math
import uuid
from datetime import datetime
from typing import Any

from .base import AdapterResult, AdapterResultStatus, SolidWorksFeature
from .solidworks.surfacing import (
    check_extrude,
    check_names,
    check_points,
    check_revolve,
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

    def _sf_mock_feature(self, prefix: str, kind: str) -> str:
        features = self._features  # type: ignore[attr-defined]
        count = sum(1 for f in features.values() if f.name.startswith(prefix)) + 1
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
    ) -> AdapterResult[dict[str, Any]]:
        """Check the part and names, add the feature (and body), report."""
        guard = self._mock_doc_error({"Part"}, operation)  # type: ignore[attr-defined]
        if guard is not None:
            return guard
        if self._current_sketch:  # type: ignore[attr-defined]
            return _error("A sketch is open; close it with exit_sketch first")
        for name in names:
            if not self._sf_mock_known(name):
                return _error(f"No feature named {name!r} in the part")
        feature = self._sf_mock_feature(prefix, kind)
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
                "surface_bodies": [dict(b) for b in self._sf_mock()],
                "solid_bodies": [],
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
        self, profile: str, path: str
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: sweep a profile along a path as a surface."""
        problem = check_names([profile, path], "profile and path", 2)
        if problem:
            return _error(problem)
        if profile == path:
            return _error("The profile and path must be different sketches")
        return self._sf_mock_build(
            "create_swept_surface",
            [profile, path],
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

    async def create_boundary_surface(
        self,
        direction1: list[str],
        direction2: list[str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: a boundary surface between curves."""
        problem = check_names(direction1, "direction1")
        if not problem and direction2:
            problem = check_names(direction2, "direction2")
        if not problem and len(direction1) + len(direction2 or []) < 2:
            problem = "A boundary surface needs at least two curves in all"
        if problem:
            return _error(problem)
        return self._sf_mock_build(
            "create_boundary_surface",
            [*direction1, *(direction2 or [])],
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
                "solid_bodies": [],
            },
        )
