"""One-off: mock surfacing for surfacing-benchmark-gaps (sweep guides, fillet profile,
list_edges, mirror_surface, trace_sketch_picture)."""
from pathlib import Path

p = Path("src/solidworks_mcp/adapters/mock_surfacing.py")
t = p.read_text(encoding="utf-8")


def sub(old: str, new: str) -> None:
    global t
    assert old in t, old[:60]
    t = t.replace(old, new, 1)


sub('''the solids. Points on
faces and edges are checked for shape only; the mock has no geometry.
"""''', '''the solids. Points on
faces and edges are checked for shape only; the mock has no geometry.

Benchmark gaps: ``list_edges`` gives each mock surface body ``edge_count`` edges,
10 mm long along x, the first ``open_edge_count`` of them open;
``mirror_surface`` doubles the bodies (knitted into one by default);
``trace_sketch_picture`` finds no picture, as the mock has none.
"""''')
sub('''from .solidworks.surface_faces import DELETE_MODES, check_fillet, check_move
''', '''from .solidworks.surface_extras import check_edge_query, check_trace
from .solidworks.surface_faces import DELETE_MODES, check_fillet, check_move
''')
sub('''    helix_values,
)
''', '''    check_sweep,
    helix_values,
)
''')
sub('''    async def create_swept_surface(
        self, profile: str, path: str
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: sweep a profile along a path as a surface."""
        problem = check_names([profile, path], "profile and path", 2)
        if problem:''', '''    async def create_swept_surface(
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
        if problem:''')
sub('''            "create_swept_surface",
            [profile, path],''', '''            "create_swept_surface",
            [profile, path, *(guide_curves or [])],''')
sub('''        side_point_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: merge the surface bodies into one fillet body, area kept."""
        problem = check_fillet(
            radius_mm, edge_points_mm, face1_points_mm, face2_points_mm, side_point_mm
        )''', '''        side_point_mm: list[float] | None = None,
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
        )''')

t = t.rstrip() + '''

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
        missing = self._sf_mock_missing(surface_names)
        if missing is not None:
            return missing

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
            "mirror_surface", [], "Mirror", "MirrorPattern", _change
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
'''
p.write_text(t, encoding="utf-8")
print("ok")
