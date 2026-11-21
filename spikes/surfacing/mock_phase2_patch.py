"""One-off: add the phase 2 mock methods to mock_surfacing.py."""

from __future__ import annotations

from pathlib import Path

PATH = (
    Path(__file__).resolve().parents[2]
    / "src"
    / "solidworks_mcp"
    / "adapters"
    / "mock_surfacing.py"
)

HELPERS = '''    def _sf_mock_solids(self) -> list[dict[str, Any]]:
        """The active part's mock solid bodies made by surfacing tools."""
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

'''

METHODS = '''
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
        self, edge_points_mm: list[list[float]]
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: a filled patch."""
        problem = check_points(edge_points_mm, 1, "edge_points_mm")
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
        targets = list(mutual_surfaces or []) or [
            b["name"] for b in self._sf_mock() if b["name"] != trim_tool
        ][:1]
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
'''


def main() -> None:
    s = PATH.read_text(encoding="utf-8")
    s = s.replace(
        '"""Mock surfacing: surfaces from sketches, 3D curves, surface body listing.',
        '"""Mock surfacing: surfaces from sketches, 3D curves, surface edits, listing.',
    )
    s = s.replace(
        "face and four open edges.\n\"\"\"",
        "face and four open edges.\n\n"
        "The edits (phase 2) work on those nominal bodies: knit adds the areas into\n"
        "one body (or a 1000 mm³ solid), thicken makes a solid of area x thickness,\n"
        "a trim halves its surface, untrim grows a body by ``distance_pct``, extend\n"
        "adds 10 mm² per mm per edge, and offset copies a 1000 mm² body. Points on\n"
        "faces and edges are checked for shape only; the mock has no geometry.\n\"\"\"",
    )
    s = s.replace(
        "from .solidworks.surfacing import (",
        "from .solidworks.surface_edits import (\n"
        "    THICKEN_SIDES,\n    UNTRIM_EDGES,\n    check_choice,\n    check_extend,\n"
        "    check_offset,\n    check_percent,\n    check_trim,\n)\n"
        "from .solidworks.surfacing import (",
    )
    s = s.replace(
        "    check_names,\n    check_points,",
        "    check_names,\n    check_point,\n    check_points,\n    check_positive,",
    )
    s = s.replace(
        "    def _sf_mock_feature(self, prefix: str, kind: str) -> str:",
        HELPERS + "    def _sf_mock_feature(self, prefix: str, kind: str) -> str:",
    )
    s = s.replace('"solid_bodies": [],', '"solid_bodies": [dict(b) for b in self._sf_mock_solids()],')
    PATH.write_text(s + METHODS, encoding="utf-8")


if __name__ == "__main__":
    main()
