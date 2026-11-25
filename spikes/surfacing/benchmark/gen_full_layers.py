"""One-off: add the surfacing-full-benchmark-gaps methods to base, circuit breaker and pool."""
from __future__ import annotations

import importlib.util
from pathlib import Path

here = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gen_layers", here / "gen_layers.py")
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)

gen.PHASES["full"] = {
    "get_sketch_geometry": (
        [("sketch_name", "str", None)],
        "Read a sketch's plane and segments, in sketch mm and part mm.",
    ),
    "create_ruled_surface": (
        [
            ("edge_points_mm", "list[list[float]]", None),
            ("ruled_type", "str", None),
            ("distance_mm", "float", None),
            ("reference_plane", "str | None", "None"),
            ("angle_deg", "float", "0.0"),
            ("flip", "bool", "False"),
        ],
        "Build a ruled surface from model edges.",
    ),
    "delete_hole": (
        [("edge_points_mm", "list[list[float]]", None)],
        "Close holes in a surface body, picked by an edge of each hole.",
    ),
    "measure_cavity_volume": (
        [("level_mm", "float", None), ("axis", "str", '"y"')],
        "Measure the inside of a shelled part below and above a level.",
    ),
}
gen.main("full")
