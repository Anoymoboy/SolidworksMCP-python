"""One-off: add the phase 3 mock methods to mock_surfacing.py."""

from __future__ import annotations

from pathlib import Path

PATH = (
    Path(__file__).resolve().parents[2]
    / "src"
    / "solidworks_mcp"
    / "adapters"
    / "mock_surfacing.py"
)

METHODS = '''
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
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: merge the surface bodies into one fillet body, area kept."""
        problem = check_fillet(
            radius_mm, edge_points_mm, face1_points_mm, face2_points_mm, side_point_mm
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

        return self._sf_mock_edit("cut_with_surface", [], "SurfaceCut", "SurfCut", _change)
'''


def main() -> None:
    s = PATH.read_text(encoding="utf-8")
    s = s.replace(
        "from .solidworks.surfacing import (",
        "from .solidworks.surface_faces import DELETE_MODES, check_fillet, check_move\n"
        "from .solidworks.surfacing import (",
        1,
    )
    s = s.replace(
        "adds 10 mm² per mm per edge, and offset copies a 1000 mm² body.",
        "adds 10 mm² per mm per edge, and offset copies a 1000 mm² body. Phase 3:\n"
        "a move-face offset grows those solids 1000 mm³ per mm, delete leaves a\n"
        "1000 mm² open surface, a fillet merges the surfaces, and a cut halves\n"
        "the solids.",
    )
    PATH.write_text(s + METHODS, encoding="utf-8")


if __name__ == "__main__":
    main()
