"""One-off: regenerate create_swept_surface / add_surface_fillet and add the three
new methods in base, circuit breaker and pool (surfacing-benchmark-gaps)."""
from __future__ import annotations
import importlib.util, re
from pathlib import Path

here = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("gen_layers", here / "gen_layers.py")
gen = importlib.util.module_from_spec(spec); spec.loader.exec_module(gen)

for name in ("base.py", "circuit_breaker.py", "connection_pool.py"):
    path = gen.ROOT / name
    text = path.read_text(encoding="utf-8")
    for method in ("create_swept_surface", "add_surface_fillet"):
        start = text.index(f"    async def {method}(")
        end = text.index("    async def ", start + 10)
        text = text[:start] + text[end:]
    path.write_text(text, encoding="utf-8")

gen.PHASES["gaps"] = {
    "create_swept_surface": (
        [
            ("profile", "str", None),
            ("path", "str", None),
            ("guide_curves", "list[str] | None", "None"),
            ("guide_edge_points_mm", "list[list[float]] | None", "None"),
            ("orientation", "str", '"follow_path"'),
        ],
        "Sweep a profile sketch along a path as a surface, optionally along guides.",
    ),
    "add_surface_fillet": (
        [
            ("radius_mm", "float", None),
            ("edge_points_mm", "list[list[float]] | None", "None"),
            ("face1_points_mm", "list[list[float]] | None", "None"),
            ("face2_points_mm", "list[list[float]] | None", "None"),
            ("side_point_mm", "list[float] | None", "None"),
            ("profile", "str", '"circular"'),
            ("rho", "float | None", "None"),
        ],
        "Fillet edges of a surface body, or between two face sets.",
    ),
    "list_edges": (
        [
            ("body", "str | None", "None"),
            ("open_only", "bool", "False"),
            ("samples", "int", "0"),
            ("limit", "int", "200"),
        ],
        "List the edges of the part's solid and surface bodies with their geometry.",
    ),
    "mirror_surface": (
        [
            ("surface_names", "list[str]", None),
            ("mirror_plane", "str", None),
            ("knit", "bool", "True"),
        ],
        "Mirror surface bodies about a plane, knitting the copy on by default.",
    ),
    "trace_sketch_picture": (
        [
            ("sketch_name", "str", None),
            ("side", "str", '"bottom"'),
            ("threshold", "int", "600"),
            ("pixel_box", "list[int] | None", "None"),
            ("max_points", "int", "60"),
            ("picture_index", "int", "0"),
        ],
        "Trace the outline of a sketch picture's ink into points in mm.",
    ),
}
gen.main("gaps")
