"""One-off: register phase 3 in gen_layers.PHASES and run it."""
from __future__ import annotations
import importlib.util, sys
from pathlib import Path

spec = importlib.util.spec_from_file_location("gen_layers", Path(__file__).with_name("gen_layers.py"))
gen = importlib.util.module_from_spec(spec); spec.loader.exec_module(gen)
gen.PHASES["3"] = {
    "move_face": (
        [
            ("face_points_mm", "list[list[float]]", None),
            ("move_type", "str", '"offset"'),
            ("distance_mm", "float | None", "None"),
            ("translate_mm", "list[float] | None", "None"),
            ("origin_mm", "list[float] | None", "None"),
            ("angles_deg", "list[float] | None", "None"),
        ],
        "Offset, translate or rotate faces of a solid or surface body.",
    ),
    "delete_face": (
        [("face_points_mm", "list[list[float]]", None), ("mode", "str", '"delete"')],
        "Delete faces, or delete and patch / fill the gap.",
    ),
    "add_surface_fillet": (
        [
            ("radius_mm", "float", None),
            ("edge_points_mm", "list[list[float]] | None", "None"),
            ("face1_points_mm", "list[list[float]] | None", "None"),
            ("face2_points_mm", "list[list[float]] | None", "None"),
            ("side_point_mm", "list[float] | None", "None"),
        ],
        "Fillet edges of a surface body, or between two face sets.",
    ),
    "cut_with_surface": (
        [("surface_name", "str", None), ("flip", "bool", "False")],
        "Cut the solid bodies with a surface body or plane.",
    ),
}
gen.main("3")
